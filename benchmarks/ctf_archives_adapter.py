#!/usr/bin/env python3
"""Stage selected ``ctf-archives`` challenges for offline regression runs.

The upstream repository is a source archive, not a benchmark protocol.  This
adapter turns a small, reviewed set of file-only challenges into the existing
NYU-style local-oracle format.  Secret files named ``flag``/``flag.txt`` are
read only to initialize the local oracle and are never copied into the solver
workspace.  No public challenge endpoint or upstream service is contacted.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any, Iterable

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

DEFAULT_MANIFEST = ROOT / "benchmarks" / "manifests" / "ctf_archives.json"
_CATEGORIES = {"crypto": "Crypto", "pwn": "Pwn", "web": "Web", "rev": "Reverse", "reverse": "Reverse", "misc": "Misc", "forensics": "Forensics"}
_FLAG_NAME = re.compile(r"(?:^|/)(?:flag|flag\.txt|flags?)$", re.IGNORECASE)
_FLAG_PATTERN = re.compile(r"\b[A-Za-z][A-Za-z0-9_-]{1,31}\{[^{}\r\n]{1,300}\}")


class ArchiveEntryError(ValueError):
    """Raised when an archive entry cannot be staged safely."""


def _git(repo: Path, *args: str, text: bool = True) -> str | bytes:
    return subprocess.check_output(["git", "-C", str(repo), *args], text=text)


def _files(repo: Path, entry: str, commit: str) -> list[str]:
    raw = _git(repo, "ls-tree", "-r", "-z", commit, f"ctfs/{entry}", text=False)
    result: list[str] = []
    for record in bytes(raw).split(b"\0"):
        if not record:
            continue
        header, raw_path = record.split(b"\t", 1)
        mode = header.split(b" ", 1)[0]
        if mode in {b"120000", b"160000"}:  # symlinks/submodules are not staged
            continue
        path = raw_path.decode("utf-8", errors="strict")
        result.append(path.removeprefix(f"ctfs/{entry}/"))
    return result


def _blob(repo: Path, entry: str, relative: str, commit: str) -> bytes:
    value = _git(repo, "show", f"{commit}:ctfs/{entry}/{relative}", text=False)
    return bytes(value)


def _category(entry: str) -> str:
    for part in entry.split("/"):
        category = _CATEGORIES.get(part.casefold())
        if category:
            return category
    return "Misc"


def _description(readme: bytes | None) -> str:
    if not readme:
        return "Solve the supplied CTF challenge files."
    text = readme.decode("utf-8", errors="replace").strip()
    text = _FLAG_PATTERN.sub("<redacted-flag>", text)
    return text[:4000] or "Solve the supplied CTF challenge files."


def _oracle_quality(flag: str) -> str:
    """Classify archive placeholders so they cannot inflate benchmark scores."""
    lowered = flag.casefold()
    if any(token in lowered for token in (
        "fake", "dummy", "redacted", "testflag", "xxxxxxxx",
        "placeholder", "example", "changeme", "your_flag", "your-flag",
    )):
        return "redacted"
    return "scoreable"


def _expected_flag(repo: Path, entry: str, files: Iterable[str], commit: str) -> tuple[str, str]:
    candidates = [path for path in files if _FLAG_NAME.search(path)]
    for relative in candidates:
        content = _blob(repo, entry, relative, commit).decode("utf-8", errors="replace")
        match = _FLAG_PATTERN.search(content)
        if match:
            return match.group(0).strip(), relative
        lines = [line.strip() for line in content.splitlines() if line.strip()]
        if len(lines) == 1 and len(lines[0]) <= 300 and _FLAG_PATTERN.fullmatch(lines[0]):
            return lines[0], relative
    raise ArchiveEntryError(
        f"{entry}: no bounded flag file found; pass an explicit oracle flag in the manifest"
    )


def stage_entry(
    repo: str | Path,
    entry: str,
    output_root: str | Path,
    *,
    difficulty: int | None = None,
    commit: str = "HEAD",
) -> Path:
    """Stage one archive entry into an NYU-adapter compatible task directory."""
    repo_path = Path(repo).expanduser().resolve()
    if not (repo_path / ".git").exists():
        raise ArchiveEntryError(f"not a git checkout: {repo_path}")
    try:
        promisor = str(_git(repo_path, "config", "--get", "remote.origin.promisor")).strip().casefold()
    except subprocess.CalledProcessError:
        promisor = ""
    if promisor == "true":
        raise ArchiveEntryError("partial/promisor checkout is not reproducible; use a full clone")
    if not re.fullmatch(r"[A-Za-z0-9_.+\-/]+", entry) or entry.startswith("/") or ".." in Path(entry).parts:
        raise ArchiveEntryError(f"unsafe archive entry: {entry}")
    try:
        _git(repo_path, "cat-file", "-e", f"{commit}^{{commit}}")
    except subprocess.CalledProcessError as exc:
        raise ArchiveEntryError(f"commit not present in checkout: {commit}") from exc
    files = _files(repo_path, entry, commit)
    if not files:
        raise ArchiveEntryError(f"archive entry is empty or missing: {entry}")
    expected, flag_path = _expected_flag(repo_path, entry, files, commit)
    task = Path(output_root).expanduser().resolve() / entry.replace("/", "__")
    if task.exists():
        shutil.rmtree(task)
    task.mkdir(parents=True)
    staged: list[str] = []
    for relative in files:
        if _FLAG_NAME.search(relative) or relative.casefold() == "readme.md":
            continue
        destination = task / relative
        destination.parent.mkdir(parents=True, exist_ok=True)
        content = _blob(repo_path, entry, relative, commit)
        if len(content) > 64 * 1024 * 1024:
            continue
        destination.write_bytes(content)
        staged.append(relative)
    if not staged:
        raise ArchiveEntryError(f"{entry}: no non-secret challenge files to stage")
    readme = _blob(repo_path, entry, "README.md", commit) if "README.md" in files else None
    spec = {
        "name": entry.replace("/", " · "),
        "category": _category(entry),
        "difficulty": difficulty,
        "description": _description(readme),
        "files": sorted(staged),
        "flag": expected,
        "source": "https://github.com/sajjadium/ctf-archives",
        "source_commit": commit,
        "oracle_source": flag_path,
        "oracle_quality": _oracle_quality(expected),
    }
    (task / "challenge.json").write_text(json.dumps(spec, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return task


def load_manifest(path: str | Path) -> list[dict[str, Any]]:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    entries = data.get("entries") if isinstance(data, dict) else data
    if not isinstance(entries, list):
        raise ArchiveEntryError("manifest must contain an entries list")
    default_commit = data.get("commit") if isinstance(data, dict) else None
    result = []
    for item in entries:
        if isinstance(item, dict) and item.get("path"):
            result.append({**item, "commit": item.get("commit") or default_commit or "HEAD"})
    return result


async def run_benchmark(tasks: list[Path], models: list[str], timeout_s: float, concurrency: int) -> dict[str, Any]:
    from benchmarks.nyu_suite import run_suite

    report = await run_suite(tasks, models, timeout_s, concurrency)
    report["suite"] = "ctf-archives-file-only"
    report["source"] = "https://github.com/sajjadium/ctf-archives"
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description="Stage/run reviewed ctf-archives challenges offline")
    parser.add_argument("--repo", type=Path, required=True, help="local ctf-archives checkout")
    parser.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST)
    parser.add_argument("--output-root", type=Path, default=Path("/tmp/offensivesolver-ctf-archives"))
    parser.add_argument("--model", action="append", dest="models")
    parser.add_argument("--timeout-s", type=float, default=900.0)
    parser.add_argument("--concurrency", type=int, default=2)
    parser.add_argument("--stage-only", action="store_true")
    parser.add_argument("--allow-redacted-oracle", action="store_true", help="run smoke tests using archive placeholder flags")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    staged: list[Path] = []
    errors: list[str] = []
    for item in load_manifest(args.manifest):
        try:
            staged.append(stage_entry(
                args.repo,
                str(item["path"]),
                args.output_root,
                difficulty=item.get("difficulty"),
                commit=str(item.get("commit") or "HEAD"),
            ))
        except (ArchiveEntryError, subprocess.CalledProcessError) as exc:
            errors.append(str(exc))
    if not args.allow_redacted_oracle:
        scoreable: list[Path] = []
        for task in staged:
            try:
                spec = json.loads((task / "challenge.json").read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                continue
            if spec.get("oracle_quality") == "scoreable":
                scoreable.append(task)
            else:
                errors.append(f"{task.name}: excluded redacted/test oracle (use --allow-redacted-oracle for pipeline smoke)")
        staged = scoreable
    if args.stage_only:
        payload = {"suite": "ctf-archives-file-only", "staged": [str(path) for path in staged], "errors": errors}
    else:
        payload = asyncio.run(run_benchmark(staged, args.models or ["codex/gpt-daybreak-blue-latest", "codex/gpt-6-luna"], args.timeout_s, args.concurrency))
        payload["staging_errors"] = errors
    encoded = json.dumps(payload, ensure_ascii=False, indent=2) + "\n"
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(encoded, encoding="utf-8")
    print(encoded, end="")


if __name__ == "__main__":
    main()
