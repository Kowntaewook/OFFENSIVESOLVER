<div align="center">
  <img src="web/public/brand/fao-mascot-fangs.png" width="64" alt="OFFENSIVESOLVER mark">
  <h1>OFFENSIVESOLVER</h1>
  <p><strong>AI 병렬 CTF 풀이 관제실</strong></p>
  <p>
    <a href="#빠른-시작">빠른 시작</a> ·
    <a href="#핵심-기능">핵심 기능</a> ·
    <a href="BENCHMARKS.md">벤치마크</a> ·
    <a href="DESIGN.md">설계</a>
  </p>
</div>

<p align="center"><a href="README.en.md">English documentation</a></p>

OFFENSIVESOLVER는 CTFd 대회를 로컬 작업공간에 연결하고, 공개된 문제를 격리된 Docker 작업공간에서 병렬로 분석하는 개인용 CTF 솔버입니다. 승인된 플래그와 trace를 보존하며, 상세 Markdown 롸업은 운영자가 요청했을 때만 생성합니다.

## 핵심 기능

- **CTFd 연결:** `/ctfd/challenges` 주소, API 토큰 또는 계정 로그인을 지원합니다.
- **병렬 solver:** 문제별 독립 작업공간과 분야별 lane으로 동시 실행합니다.
- **모델 선택:** ChatGPT 플랜 OAuth, OpenAI 호환 API, 로컬 Ollama를 선택할 수 있습니다.
- **자동 샌드박스:** `auto`가 category·파일 헤더·아키텍처를 보고 기본/Ghidra/QEMU 이미지를 고릅니다.
- **승인 중심 기록:** 설정된 CTFd의 해당 challenge에만 제출하고, `CORRECT` 또는 `ALREADY SOLVED`일 때 해결로 기록합니다.
- **온디맨드 롸업:** 승인된 풀이의 관찰·명령·PoC·플래그 획득 과정을 `writeups/*.md`로 저장합니다.

## 실시간 화면

아래는 로컬 CTFd 호환 서버에서 6개 문제와 6개 worker를 실제로 실행한 화면입니다. 외부 대회에는 연결하지 않았습니다.

[![실제 로컬 CTFd 감시 중인 대시보드](docs/images/live-dashboard.png)](docs/images/live-dashboard.png)

[![실행 중인 에이전트](docs/images/live-agents.png)](docs/images/live-agents.png)

[![활동 기록](docs/images/live-activity.png)](docs/images/live-activity.png)

## 빠른 시작

macOS 또는 Linux, Python 3.14+, Node.js 20.9+, `uv`, Docker Desktop/Engine이 필요합니다.

```sh
git clone https://github.com/Kowntaewook/OFFENSIVESOLVER.git
cd OFFENSIVESOLVER
./start.sh
```

브라우저에서 <http://127.0.0.1:4173>을 열고 다음 순서로 설정합니다.

1. CTFd 대회 URL(예: `https://example.org/ctfd/challenges`)을 입력합니다.
2. CTFd 계정 로그인 또는 API 토큰으로 연결합니다.
3. **ChatGPT로 계속하기**를 눌러 OAuth를 완료하거나 OpenAI 호환 API/Ollama를 선택합니다.
4. 모델, 동시 문제 수, 샌드박스, 자동 제출을 검토하고 감시를 시작합니다.
5. 승인된 문제에서 **롸업 생성**을 눌러 Markdown을 저장합니다.

`auto`가 기본 샌드박스입니다. Reverse/Pwn 또는 바이너리 문제를 위한 이미지를 미리 빌드하려면 다음을 실행합니다.

```sh
docker build -f sandbox/Dockerfile.sandbox -t fuckingoffensive-sandbox .
docker build -f sandbox/Dockerfile.sandbox-ghidra -t fuckingoffensive-sandbox-ghidra .
docker build -f sandbox/Dockerfile.sandbox-ghidra-qemu -t fuckingoffensive-sandbox-ghidra-qemu .
```

## 운영 범위와 안전 경계

컨테이너는 read-only root filesystem, 제한된 CPU·메모리·프로세스 수, 일반 외부 네트워크 차단으로 실행됩니다. HTTP/TCP는 문제에 게시된 정확한 endpoint만 사용하며, 제출은 설정된 CTFd의 해당 challenge ID로만 전송합니다. 문제 설명·파일·metadata는 신뢰하지 않는 입력으로 취급합니다.

이 프로젝트는 허가받은 CTF와 로컬 문제 분석을 위한 도구입니다. 일반 목적의 인터넷 스캐너, 임의 대상 공격기, callback 서비스로 사용하지 마십시오.

## 모델과 데이터

모델 provider와 전송할 문제 evidence는 UI에서 직접 선택합니다. 자격 정보와 provider key는 `.fuckingoffensive/settings.json`에 로컬 저장되고 Git에서 무시됩니다. ChatGPT 플랜 OAuth는 승인된 모델 호출만 사용하며 데스크톱 대화 기록을 읽지 않습니다. Daybreak의 명시적 사이버 안전 거절은 같은 거절을 반복하지 않고 Luna에 한 번 전달하며, Luna도 거절하면 해당 문제를 중지합니다.

## 성능과 설계 문서

- [벤치마크·회귀 평가](BENCHMARKS.md): CCE 스타일 18문제, 고난도 Web/Pwn/Reverse, Cybench 측정과 한계
- [아키텍처·운영 설계](DESIGN.md): queue, timeout, sandbox 선택, 서비스 fixture, trace와 롸업 경계

공개 [`ctf-archives`](https://github.com/sajjadium/ctf-archives/tree/main/ctfs) 소스를 오프라인 fixture로 변환하는 [`ctf_archives_adapter.py`](benchmarks/ctf_archives_adapter.py)도 제공합니다. placeholder/비밀 flag 파일은 solver에 노출하지 않으며, redacted oracle은 점수에서 자동 제외합니다.

최신 로컬 CCE 스타일 18문제 회차는 18/18 승인, 395.235초 wall-clock, 공개→승인 p95 333.039초였습니다. 고난도 Web/Pwn/Reverse 9문제는 9/9 승인, 195.147초 wall-clock, p95 194.589초였습니다. NYU development file-only 28개는 8/28 승인됐으며, 전체 조건과 실패 유형은 벤치마크 문서에서 확인할 수 있습니다.

## 개발 검증

```sh
uv sync
PYTHONPATH=. uv run pytest -q
PYTHONPATH=. uv run python -m compileall -q backend benchmarks .local_e2e_benchmark.py
git diff --check
(cd web && npm run build)
```

프로젝트 구조는 `backend/`(CTFd·provider·swarm·API), `sandbox/`(분석 이미지), `web/`(로컬 관제 UI), `benchmarks/`(측정 보고서)로 나뉩니다.

## 출처와 라이선스

UI primitives 일부는 [ARTEX Web](https://github.com/BaaRai/ARTEX)의 MIT 라이선스 하에 사용했으며, solver/toolset의 일부는 [CTF Agent](https://github.com/verialabs/ctf-agent)의 MIT 라이선스를 따릅니다. 관련 원문은 [`LICENSES/`](LICENSES/)에 보관합니다. 워크플로 설계에는 [Decepticon](https://github.com/BitterSecurity/Decepticon)과 H4C의 공개 글을 참고했습니다.
