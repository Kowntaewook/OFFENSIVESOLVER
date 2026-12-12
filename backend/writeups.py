"""Generate evidence-backed Markdown writeups on explicit operator request."""

from __future__ import annotations

import hashlib
import json
import re
import unicodedata
from datetime import datetime
from pathlib import Path
from typing import Any
from urllib.parse import quote

from backend.prompts import ChallengeMeta


def challenge_slug(name: str) -> str:
    ascii_name = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().lower()
    prefix = re.sub(r"[^a-z0-9]+", "-", ascii_name).strip("-")[:48] or "challenge"
    digest = hashlib.sha256(name.encode("utf-8")).hexdigest()[:8]
    return f"{prefix}-{digest}"


def _fence(value: str, language: str = "text") -> str:
    longest = max((len(match.group(0)) for match in re.finditer(r"`+", value)), default=2)
    marker = "`" * max(3, longest + 1)
    return f"{marker}{language}\n{value.rstrip()}\n{marker}"


def _trace_args(value: Any) -> Any:
    if not isinstance(value, str):
        return value
    try:
        return json.loads(value)
    except json.JSONDecodeError:
        return value


def _read_trace(path: str) -> list[dict[str, Any]]:
    events: list[dict[str, Any]] = []
    try:
        for line in Path(path).read_text(encoding="utf-8", errors="replace").splitlines():
            try:
                item = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(item, dict):
                events.append(item)
    except OSError:
        return []
    return events


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _tool_steps(events: list[dict[str, Any]]) -> list[dict[str, Any]]:
    steps: list[dict[str, Any]] = []
    by_key: dict[tuple[Any, str], dict[str, Any]] = {}
    for event in events:
        kind = event.get("type")
        tool = str(event.get("tool") or "")
        key = (event.get("step"), tool)
        if kind == "tool_call":
            step = {
                "step": event.get("step"),
                "tool": tool or "unknown tool",
                "args": _trace_args(event.get("args", "")),
                "result": None,
            }
            steps.append(step)
            by_key[key] = step
        elif kind == "tool_result":
            step = by_key.get(key)
            if step is not None:
                step["result"] = event.get("result", "")
            else:
                steps.append({"step": event.get("step"), "tool": tool or "tool result", "args": None, "result": event.get("result", "")})
    return steps


def _render_step(step: dict[str, Any]) -> str:
    tool = str(step["tool"])
    args = step.get("args")
    result = step.get("result")
    lines = [f"### 단계 {step.get('step', '?')} · `{tool}`", ""]

    command = None
    if isinstance(args, dict):
        command = args.get("command") if tool.lower() in {"bash", "shell"} else None
    if command is not None:
        lines += ["실행한 명령:", "", _fence(str(command), "bash"), ""]
        other_args = {key: value for key, value in args.items() if key not in {"command", "timeout_seconds"}}
        if other_args:
            lines += ["추가 인자:", "", _fence(json.dumps(other_args, ensure_ascii=False, indent=2), "json"), ""]
    elif args is not None:
        lines += ["실제 입력:", "", _fence(json.dumps(args, ensure_ascii=False, indent=2) if isinstance(args, (dict, list)) else str(args), "json"), ""]

    if result is not None:
        lines += ["관찰된 응답:", "", _fence(str(result)), ""]
    else:
        lines += ["응답 기록 없음", ""]
    return "\n".join(lines)


def generate_writeup(
    *,
    output_dir: str | Path,
    project_root: str | Path,
    challenge_dir: str | Path,
    meta: ChallengeMeta,
    flag: str,
    method_summary: str,
    submission_message: str,
    ctfd_url: str,
    trace_refs: list[tuple[str, str]],
) -> str:
    """Write and return the project-relative Markdown path for a confirmed solve."""
    root = Path(project_root).resolve()
    out_dir = Path(output_dir).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    slug = challenge_slug(meta.name)
    destination = out_dir / f"{slug}.md"
    challenge_path = Path(challenge_dir).resolve()

    lines = [
        f"# {meta.name}",
        "",
        f"- **분야:** {meta.category or '미분류'}",
        f"- **배점:** {meta.value or '미상'}점",
        f"- **CTFd 상태:** 플래그 제출 승인",
        f"- **CTFd 주소:** {ctfd_url or '로컬 설정에서 확인 불가'}",
        f"- **플래그:** `{flag}`",
        f"- **작성 시각:** {datetime.now().astimezone().strftime('%Y-%m-%d %H:%M:%S %Z')}",
        "",
        "> 이 문서는 CTFd에서 풀이가 승인된 뒤 운영자가 롸업 생성을 요청해 만들어졌습니다. 재현 명령과 응답은 에이전트가 실제로 수행한 도구 기록이며, 아래 모델 작성 설명도 관찰된 근거만 사용하도록 요청했습니다.",
        "",
        "## 문제 설명",
        "",
        meta.description.strip() or "문제 설명이 CTFd에서 제공되지 않았습니다.",
        "",
    ]

    if meta.tags:
        lines += ["## 태그", "", ", ".join(meta.tags), ""]
    if meta.hints:
        lines += ["## 공개 힌트", ""]
        for hint in meta.hints:
            content = hint.get("content") if isinstance(hint, dict) else str(hint)
            if content:
                lines.append(f"- {content}")
        lines.append("")
    if meta.connection_info.strip():
        lines += ["## 공개 서비스 정보", "", _fence(meta.connection_info.strip()), ""]

    lines += ["## 풀이 원리와 단계", ""]
    narrative = method_summary.strip()
    if narrative:
        lines += [narrative[:30000], ""]
        if len(narrative) > 30000:
            lines += ["> 모델 작성 설명이 30,000자를 넘어 뒤쪽을 생략했습니다.", ""]
    else:
        lines += ["모델이 상세 풀이 설명을 남기지 않았습니다. 아래 원본 도구 기록을 기준으로 재구성하세요.", ""]

    lines += [
        "## 재현용 PoC와 실제 도구 기록",
        "",
        "아래에는 각 솔버가 호출한 도구의 입력과 관찰 결과를 실행 순서대로 기록했습니다. 명령은 격리된 풀이 컨테이너에서 실행된 값이며, 서비스 요청은 문제에 공개된 엔드포인트를 사용했습니다. 세션 쿠키나 이전 단계의 파일 상태에 의존하는 요청은 해당 선행 단계를 먼저 재현해야 합니다.",
        "",
    ]

    if trace_refs:
        for model, trace_path in trace_refs:
            events = _read_trace(trace_path)
            steps = _tool_steps(events)
            rel_trace = Path(trace_path)
            try:
                display_trace = rel_trace.resolve().relative_to(root).as_posix()
            except ValueError:
                display_trace = rel_trace.name
            lines += [f"### 솔버: `{model}`", "", f"원본 기록: `{display_trace}`", ""]
            if steps:
                lines.extend(_render_step(step) for step in steps)
            else:
                lines += ["이 솔버의 도구 호출 기록을 읽을 수 없습니다.", ""]
    else:
        lines += ["사용할 수 있는 솔버 trace 파일이 없습니다.", ""]

    dist_dir = challenge_path / "distfiles"
    files = sorted(item for item in dist_dir.iterdir() if item.is_file()) if dist_dir.exists() else []
    lines += ["## 제공 파일", ""]
    if files:
        try:
            challenge_rel = challenge_path.relative_to(root).as_posix()
        except ValueError:
            challenge_rel = ""
        for item in files:
            digest = _sha256_file(item)
            rel = f"../{challenge_rel}/distfiles/{quote(item.name)}" if challenge_rel else ""
            link = f"[{item.name}]({rel})" if rel else f"`{item.name}`"
            lines.append(f"- {link} · {item.stat().st_size} bytes · SHA-256 `{digest}`")
    else:
        lines.append("첨부 파일 없음")
    lines.append("")

    lines += [
        "## 플래그 획득 및 검증",
        "",
        f"1. 솔버가 위 풀이 과정에서 `{flag}`를 복구했습니다.",
        f"2. CTFd 제출 결과: {submission_message or 'CTFd가 해당 플래그를 승인했습니다.'}",
        "3. CTFd 승인 응답을 확인한 뒤 운영자가 생성 버튼을 눌렀을 때 이 문서를 작성했습니다.",
        "",
        "## 재현 한계",
        "",
        "도구 로그에는 각 공급자의 trace 기록 제한이 적용될 수 있습니다. 응답이 생략되었거나 세션 상태에 의존하는 경우, 위 로그는 실행 기록이지 독립 실행을 보장하는 단일 스크립트가 아닙니다. 그런 단계는 솔버 설명의 재현 한계를 확인하고 원본 trace와 첨부 파일을 함께 사용하세요.",
        "",
    ]

    content = "\n".join(lines)
    temp_path = destination.with_suffix(".md.tmp")
    temp_path.write_text(content, encoding="utf-8")
    temp_path.replace(destination)
    return destination.relative_to(root).as_posix()
