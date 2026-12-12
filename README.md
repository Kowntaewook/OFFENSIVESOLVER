# OFFENSIVESOLVER

로컬에서 실행하는 병렬 CTF 풀이 관제실.

CTFd 문제 페이지를 연결하면 공개된 문제를 감지하고, 분야별 에이전트 작업공간을 동시에 띄워 풀이·검증·플래그 제출까지 수행한다. CTFd가 승인한 풀이 기록만 근거로 버튼을 눌렀을 때 Markdown 롸업을 만든다.

> 이 프로젝트는 허가된 CTF/CTFd 인스턴스와 로컬 문제 분석을 위한 도구다. 임의의 인터넷 대상을 스캔하거나 공격하는 기능은 포함하지 않는다.

## 왜 만들었나

새 문제가 공개되는 순간 사람이 문제를 분류하고, 파일을 내려받고, 적절한 도구를 고르고, 플래그를 제출하는 흐름은 느리다. OFFENSIVESOLVER는 이 흐름을 하나의 로컬 런타임으로 묶는다.

```text
CTFd 공개
   ↓
감지 · 중복 제거 · 분야 분류
   ↓
독립 Docker 작업공간에서 병렬 풀이
   ↓
증거 확인 · CTFd 승인 제출
   ↓
필요할 때만 상세 Markdown 롸업 생성
```

## 지금 들어 있는 것

- CTFd URL 또는 `/ctfd/challenges` URL을 붙여 넣는 간단한 연결 흐름
- CTFd 로그인 또는 API 토큰 인증
- ChatGPT 플랜 OAuth 연결, OpenAI 호환 API, Ollama 지원
- Crypto / Web / Reverse / Pwn / Forensics / Misc 분야별 프롬프트와 도구
- 문제별 Docker 격리 작업공간과 병렬 모델 레이스
- persistent HTTP 쿠키 세션과 단계형 TCP 세션
- CTFd `CORRECT` 응답을 기준으로 한 승인 확인과 중복 제출 방지
- Daybreak 범위 거절 시 한 번만 Luna로 넘기는 명시적 fallback
- 실시간 활동 피드, 에이전트별 trace, 수동 가이드, 선택형 coordinator
- 승인된 풀이에서만 생성하는 재현 가능한 `.md` 롸업
- 감지 지연, 큐 대기, 문제별 승인 시간, 모델별 토큰을 남기는 로컬 벤치마크

## 빠르게 시작하기

### 요구 사항

- macOS 또는 Linux
- Python 3.14+
- Node.js 20.9+
- [`uv`](https://docs.astral.sh/uv/)
- Docker Desktop 또는 Docker Engine
- ChatGPT 플랜 모델을 쓸 경우 Codex CLI

### 실행

```sh
git clone https://github.com/Kowntaewook/OFFENSIVESOLVER.git
cd OFFENSIVESOLVER
./start.sh
```

처음 실행할 때 Python/웹 의존성과 분석용 Docker 이미지를 준비한다. 이후에는 준비된 환경을 재사용한다.

- 웹 UI: <http://127.0.0.1:4173>
- 로컬 API: `127.0.0.1:8788` (loopback 전용)

## 첫 설정

1. **연결 설정**에서 대회의 `https://example.org/ctfd/challenges` 주소를 붙여 넣는다. `/ctfd` 마운트 경로는 보존하고 마지막 페이지 경로는 정규화한다.
2. CTFd 로그인 또는 API 토큰을 선택하고 인증한다. 눈에 보이는 문제 목록을 읽은 뒤에만 자격 정보를 로컬 설정에 저장한다.
3. **ChatGPT로 계속하기**를 눌러 브라우저 OAuth를 완료하고 ChatGPT 플랜 사용을 명시적으로 승인한다. 모델 선택기에서 Daybreak, Terra, Luna 또는 연결된 모델을 고른다.
4. 필요하면 **Providers**에서 OpenAI 호환 API나 Ollama endpoint를 추가한다.
5. 동시 문제 수와 CTFd 폴링 간격을 설정한다. 자동 제출은 기본 활성화이며, 드라이런에서는 끌 수 있다.
6. 감시를 시작한다. 새 문제가 CTFd에 공개되면 자동으로 큐에 들어간다.

ChatGPT OAuth는 ChatGPT 앱의 로그인 세션이나 대화 기록을 읽는 기능이 아니다. 선택한 계정의 승인된 모델 호출만 사용한다. ChatGPT 플랜 사용량과 API 키 과금은 서로 다른 경로다.

## 풀이 런타임

각 문제는 독립된 작업공간에서 실행된다. 에이전트는 문제 설명과 파일을 신뢰하지 않는 입력으로 취급하고, 관찰 결과와 가설을 분리해 기록한다. 플래그 후보는 CTFd에 제출해 `CORRECT` 또는 `ALREADY SOLVED`가 확인될 때만 성공으로 표시한다.

네트워크 도구의 범위도 문제별로 제한된다.

- HTTP: 연결된 CTFd 문제 정보에 있는 정확한 origin만 허용
- TCP: 문제에 공개된 정확한 host/port만 허용
- 컨테이너: read-only rootfs, 제한된 CPU/메모리/프로세스, host gateway 없음
- 제출: 설정한 CTFd의 해당 challenge ID로만 전송

Daybreak가 명시적인 사이버 안전 거절을 반환하면 같은 모델을 무한 반복하지 않고 Luna에 한 번 넘긴다. Luna도 거절하면 해당 문제를 중지한다.

## 롸업

풀이 중에는 속도를 위해 Markdown 파일을 만들지 않는다. CTFd 승인 뒤 문제 행의 **롸업 생성** 버튼을 눌렀을 때만 `writeups/<challenge>-<hash>.md`가 생성된다.

생성되는 문서에는 다음이 포함된다.

- 취약점 또는 문제 핵심의 원인
- 파일/서비스에서 플래그까지의 시간순 풀이
- 실제로 실행한 명령, 요청, payload와 관찰된 응답
- 재현 가능한 PoC와 필요한 전제 조건
- CTFd의 승인 결과와 플래그
- 추적에 기록되지 않은 내용은 추측으로 채우지 않았다는 표시

## 로컬 E2E 벤치마크

최근 수정본에서 로컬 CTFd 호환 모의 서버와 CCE 스타일 합성 문제 18개를 실행했다.

| 항목 | 결과 |
| --- | ---: |
| 문제 수 | 18 |
| CTFd 승인 | 18/18 |
| 동시 문제 슬롯 | 8 |
| 문제 공개 → 승인 전체 시간 | 343.033초 (약 5분 43초) |
| 공개 → 승인 p50 / p95 | 123.037초 / 234.147초 |
| 버튼 클릭 롸업 생성 | 18개, 0.028초 |
| Luna fallback | 10회 |

이 수치는 실제 대회의 first blood나 임의 CTF의 성공률 보장이 아니다. 문제 난이도, 모델 접근 권한, 로컬 하드웨어, CTFd 응답 시간이 결과를 크게 바꾼다. 재현 자료는 [`benchmarks/local-e2e-20261213-003120/REPORT.md`](benchmarks/local-e2e-20261213-003120/REPORT.md)에 있다.

## 개발

```sh
uv sync
cd web && npm install
```

터미널을 두 개 열어 API와 웹 UI를 각각 실행할 수도 있다.

```sh
# 터미널 1
uv run --no-editable offensivesolver-server

# 터미널 2
cd web && npm run dev
```

주요 디렉터리:

```text
backend/       CTFd adapter, poller, provider, swarm, sandbox, API
sandbox/       문제 분석용 Docker 이미지
web/           한국어 UI와 ARTEX 기반 UI primitives
benchmarks/    로컬 E2E 측정 결과
LICENSES/      재사용한 MIT 라이선스 원문
```

## 출처와 라이선스

UI primitives 일부는 [ARTEX Web](https://github.com/BaaRai/ARTEX)의 MIT 라이선스 하에 사용했고, solver/toolset의 기반 일부는 [CTF Agent](https://github.com/verialabs/ctf-agent)의 MIT 라이선스를 따랐다. 원문은 [`LICENSES/`](LICENSES/)에 보관했다.

워크플로 설계에는 [Decepticon](https://github.com/BitterSecurity/Decepticon), 병렬 CTF 모델 레이스와 에이전트 팀 운영 사례, H4C의 Reversing/Web/Pwn 글을 참고했다. 외부 문제 데이터셋이나 Decepticon 소스 파일은 저장소에 포함하지 않았다.

## 상태

현재 버전은 개인용 로컬 실행을 우선한다. 계정 연결, 실전 CTF 대상의 권한 확인, 모델별 사용량과 제출 로그를 실행 전에 검토할 것을 권장한다.
