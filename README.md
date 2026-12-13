<div align="center">
  <img src="web/public/brand/fao-mascot-fangs.png" width="64" alt="OFFENSIVESOLVER mark">
  <h1>OFFENSIVESOLVER</h1>
  <p><strong>AI 병렬 CTF 풀이 관제실</strong></p>
  <p>
    <a href="#빠른-시작">빠른 시작</a> ·
    <a href="#풀이-흐름">풀이 흐름</a> ·
    <a href="#ctfd-연결">CTFd 연결</a> ·
    <a href="#실시간-화면">실시간 화면</a>
  </p>
</div>

<p align="center"><a href="README.en.md">English documentation</a></p>

OFFENSIVESOLVER는 CTFd 대회 페이지를 로컬 작업공간으로 연결합니다. 문제가 공개되면 분야별 solver를 독립 Docker 작업공간에서 병렬 실행하고, 관찰·도구 trace·제출 결과를 한 화면에 보존합니다. CTFd가 `CORRECT` 또는 `ALREADY SOLVED`로 확인한 경우에만 해결로 기록하며, 상세 Markdown 롸업은 운영자가 요청한 순간에만 생성합니다.

## 한눈에 보기

| 항목 | 동작 |
| --- | --- |
| 대회 연결 | CTFd 대회 URL과 API 토큰 또는 계정 로그인 |
| 모델 | ChatGPT 플랜 OAuth, OpenAI 호환 API, 로컬 Ollama |
| 실행 | 문제별 격리 Docker 샌드박스와 병렬 solver |
| 샌드박스 | `auto`가 문제 분야·파일 아키텍처에 맞춰 기본/Ghidra/QEMU 이미지를 선택 |
| 제출 | 설정한 CTFd의 해당 문제에만 후보 플래그 제출 |
| 결과물 | 승인된 trace와 요청 시 생성하는 상세 Markdown 롸업 |

문제마다 이미지를 직접 고를 필요는 없습니다. 기본값인 `auto`를 사용하면 로컬에 준비된 이미지와 문제 증거를 기준으로 실행 환경을 선택합니다. 특정 이미지로 재현성 있는 벤치마크를 수행할 때만 UI 또는 CLI에서 수동으로 고정하시면 됩니다.

## 실시간 화면

아래 이미지는 빈 목업이 아니라, 로컬 CTFd 호환 서버에 6개 문제를 공개하고 OFFENSIVESOLVER watcher와 6개 작업자를 실제로 실행하는 동안 캡처한 화면입니다. 외부 대회나 외부 문제 서버에는 연결하지 않았습니다.

### 문제 큐와 병렬 실행

[![실제 로컬 CTFd 감시 중인 OFFENSIVESOLVER 대시보드](docs/images/live-dashboard.png)](docs/images/live-dashboard.png)

### 활성 에이전트

[![실행 중인 OFFENSIVESOLVER 에이전트 화면](docs/images/live-agents.png)](docs/images/live-agents.png)

### 활동 기록

[![CTFd 연결과 작업자 시작 이벤트가 기록된 OFFENSIVESOLVER 활동 화면](docs/images/live-activity.png)](docs/images/live-activity.png)

## 빠른 시작

요구 사항은 macOS 또는 Linux, Python 3.14+, Node.js 20.9+, `uv`, Docker Desktop/Engine입니다. ChatGPT 플랜 모델을 사용하려면 Codex CLI도 필요합니다.

```sh
git clone https://github.com/Kowntaewook/OFFENSIVESOLVER.git
cd OFFENSIVESOLVER
./start.sh
```

서버가 실행되는 동안 <http://127.0.0.1:4173>을 엽니다. 이 주소는 로컬 컴퓨터에서만 접근할 수 있습니다. `Ctrl+C`를 눌러 중지할 수 있습니다.

`start.sh`는 기본 이미지만 자동으로 준비합니다. Reverse/Pwn 문제에서 Ghidra를 사용하려면 첫 실행 전에 다음 선택형 이미지를 한 번 빌드해 두시면 됩니다. 빌드하지 않아도 `auto`는 사용 가능한 기본 이미지로 안전하게 내려갑니다.

```sh
# 기본 이미지 — start.sh가 없으면 자동으로 빌드합니다.
docker build -f sandbox/Dockerfile.sandbox -t fuckingoffensive-sandbox .

# 선택형 Reverse 분석 이미지
docker build -f sandbox/Dockerfile.sandbox-ghidra \
  -t fuckingoffensive-sandbox-ghidra .

# ARM64 호스트에서 x86-64 실행 capability까지 별도 이미지로 고정하고 싶을 때
docker build -f sandbox/Dockerfile.sandbox-ghidra-qemu \
  -t fuckingoffensive-sandbox-ghidra-qemu .
```

1. **연결 설정**에서 대회의 `https://example.org/ctfd/challenges` 주소를 입력합니다.
2. CTFd 로그인 또는 API 토큰을 선택하고 연결합니다.
3. **ChatGPT로 계속하기**를 눌러 브라우저 OAuth를 완료하고 플랜 사용을 승인합니다. 또는 OpenAI 호환 API나 로컬 Ollama를 선택합니다.
4. 모델, 동시 문제 수, CTFd 폴링 간격을 검토합니다.
5. 자동 제출 여부를 선택하고 감시를 시작합니다.
6. 문제별 승인 결과와 trace를 확인합니다. 해결된 문제에서 **롸업 생성**을 눌러 Markdown을 저장합니다.

이미지를 수동으로 고정하려면 설정의 **샌드박스 선택**에서 기본, Ghidra, QEMU 또는 Ghidra + QEMU를 선택하시면 됩니다. 일반적인 대회 운영에서는 **자동 선택**을 그대로 두시는 편이 좋습니다.

### ChatGPT 플랜

브라우저에서 **Sign in with ChatGPT**를 완료하고 OFFENSIVESOLVER의 플랜 사용을 승인합니다. 앱은 ChatGPT 데스크톱 로그인 세션이나 대화 기록을 읽지 않습니다. OAuth로 승인된 모델 호출만 사용합니다. ChatGPT 플랜 사용량과 API 키 과금은 서로 다른 경로입니다.

### OpenAI 호환 API

설정 화면의 Providers에 base URL, API key, 모델 ID를 입력합니다. 키는 로컬 설정 파일에만 저장되며 브라우저 번들로 전달하지 않습니다.

### Ollama

Ollama를 로컬에서 실행하고 모델을 설치한 뒤 **Local model · Ollama**를 선택합니다. 설치된 모델 ID와 endpoint를 입력하면 로컬 Ollama API에 연결합니다.

## 풀이 흐름

1. **문제 감지.** CTFd에서 보이는 문제 목록을 폴링하고, 이미 처리한 challenge ID와 중복 이벤트를 제거합니다.
2. **분류와 큐잉.** category, 설명, 파일, 연결 정보를 바탕으로 분야별 solver lane에 넣습니다.
3. **병렬 풀이.** 문제마다 독립 Docker 작업공간을 만들고 선택한 모델을 동시에 실행합니다. HTTP는 persistent cookie 세션, TCP는 단계형 세션을 지원합니다.
4. **근거 수집.** 파일 해시, 명령, 요청, 응답, 관찰 결과를 append-only JSONL trace에 기록합니다. 관찰·가설·다음 검증을 구분합니다.
5. **플래그 확인.** 후보는 설정한 CTFd의 해당 challenge ID로만 제출합니다. 승인 응답이 오면 나머지 solver를 중지합니다.
6. **롸업 생성.** 승인된 풀이에서 버튼을 눌렀을 때만 `writeups/<challenge>-<hash>.md`를 만듭니다. 기록되지 않은 PoC나 출력은 추측으로 추가하지 않습니다.

Daybreak가 명시적인 사이버 안전 거절을 반환하면 같은 모델을 무한 반복하지 않고 Luna에 한 번 넘깁니다. Luna도 거절하면 해당 문제를 중지합니다.

### 자동 샌드박스 선택

`auto`는 문제를 시작할 때마다 로컬 Docker 이미지 목록과 문제의 `category`, `distfiles`의 제한된 파일 헤더를 확인합니다. 중첩 디렉터리는 작은 깊이·파일 수 예산 안에서 순회하고, ZIP은 압축을 풀지 않은 채 멤버 헤더와 1단계 nested ZIP까지 확인합니다.

| 조건 | 우선 이미지 |
| --- | --- |
| 일반 Web/Crypto/Forensics/Misc | `fuckingoffensive-sandbox` |
| Reverse/Pwn 또는 직접 감지된 바이너리 | `fuckingoffensive-sandbox-ghidra` |
| ARM64 호스트에서 x86-64 ELF | `fuckingoffensive-sandbox-ghidra-qemu` |
| 선택 이미지가 없거나 시작 실패 | 기본 이미지로 한 번 fallback |

Ghidra와 QEMU 이미지는 미리 로컬에 빌드되어 있어야 합니다. `auto`는 이미지를 대회 중에 내려받지 않습니다. 선택된 이미지, Docker image ID, 감지 아키텍처, archive preflight 제한 여부와 fallback 사유는 solver trace의 `sandbox_selection` 이벤트에 기록됩니다. malformed·과대 ZIP은 추출하지 않고 제한된 증거로 기록하므로, 제한에 걸린 문제는 CTFd category가 Reverse/Pwn으로 표시되어 있거나 이미지를 수동 지정하셔야 합니다.

## CTFd 연결

CTFd의 `/ctfd` 마운트 경로를 보존하므로 `https://ctf.example.org/ctfd/challenges` 같은 주소를 그대로 붙여 넣을 수 있습니다. 연결 후 공개된 문제, 파일, 점수, solve 수, `nc` 연결 정보와 문제별 제출 상태를 읽습니다.

자격 정보는 눈에 보이는 challenge 목록을 성공적으로 읽은 뒤에만 로컬 설정에 저장합니다. 자동 제출은 기본적으로 활성화되지만, 드라이런에서는 끌 수 있습니다. 제출 결과는 활동 피드와 문제 행에 함께 표시됩니다.

## 격리와 범위

로컬 분석 컨테이너는 다음 기준으로 실행합니다.

- read-only root filesystem, 제한된 CPU·메모리·프로세스 수로 실행합니다.
- host gateway와 임의의 외부 네트워크 경로를 제공하지 않습니다.
- HTTP는 문제에 연결된 정확한 origin만 허용합니다.
- TCP는 문제에 공개된 정확한 host/port만 허용합니다.
- 플래그 제출은 설정한 CTFd의 해당 challenge ID로만 전송합니다.
- 문제 설명, 파일, metadata는 신뢰하지 않는 입력으로 취급합니다.

이 프로젝트는 일반 목적의 인터넷 스캐너, 임의 대상 공격기, 외부 callback 서비스, 외부 문제 데이터셋을 포함하지 않습니다. 허가받은 CTF와 로컬 문제 분석에만 사용해 주시기 바랍니다.

## 모델과 데이터 제어

- ChatGPT 플랜, OpenAI 호환 API, 로컬 Ollama 중 사용할 provider를 직접 선택합니다.
- 문제 대상과 자동 제출을 실행 전에 UI에서 검토합니다.
- 모델에 보낼 문제 설명과 선택된 evidence는 선택한 provider로 전송됩니다.
- CTFd 자격 정보와 provider key는 `.fuckingoffensive/settings.json`에 로컬 저장하며 Git에서 무시합니다.
- 문제별 trace, 승인 결과, 큐 시각, 모델별 토큰과 fallback 기록을 로컬에 보존합니다.
- 롸업은 승인 뒤 운영자가 버튼을 눌렀을 때만 생성합니다.

## 로컬 E2E 측정

최신 플랫폼 검증 패치를 포함한 로컬 CTFd 호환 모의 서버와 CCE 스타일 합성 문제 18개의 E2E 결과입니다. GUI 기본값과 동일하게 Daybreak와 Luna를 병렬 실행한 최신 회차를 기록합니다.

| 항목 | 결과 |
| --- | ---: |
| 문제 수 | 18 |
| CTFd 승인 | 18/18 |
| 동시 문제 슬롯 | 8 |
| 샌드박스 프로필 | `auto` · 컨테이너 4GB |
| 공개 → 승인 전체 시간 | 197.797초 (약 3분 18초) |
| 공개 → 승인 p50 / p95 | 57.813초 / 145.740초 |
| 큐 대기 p50 / p95 | 24.439초 / 57.079초 |
| 버튼 클릭 롸업 생성 | 18개, 0.019초 |
| 실행 모델 | Daybreak + Luna 병렬 |
| 동적 Luna fallback | 0회 |
| 기록 토큰 | 2,360,639 |

재현할 때는 프로젝트 가상환경과 `auto` 샌드박스 프로필을 사용합니다.

```sh
OFFENSIVESOLVER_BENCHMARK_PROFILE=cce \
OFFENSIVESOLVER_BENCHMARK_CCE_ONLY=1 \
OFFENSIVESOLVER_BENCHMARK_SLOTS=8 \
OFFENSIVESOLVER_BENCHMARK_SANDBOX_IMAGE=auto \
OFFENSIVESOLVER_BENCHMARK_MEMORY_LIMIT=4g \
  .venv/bin/python .local_e2e_benchmark.py
```

이 수치는 실제 대회의 first blood나 임의 CTF의 성공률을 보장하지 않습니다. 모델 접근 권한, 로컬 하드웨어, 문제 난이도, CTFd 응답 시간이 결과를 바꿀 수 있습니다. 재현 가능한 최신 회차는 [`benchmarks/local-e2e-20261213-230445/REPORT.md`](benchmarks/local-e2e-20261213-230445/REPORT.md)에서 확인하실 수 있습니다.

### 기록 보드

현재 저장된 측정에서 확인된 최고 기록입니다. `최고 점수`와 `최단 p95`는 서로 다른 반복에서 나올 수 있습니다.

| 세트 | 최고 기록 | 조건 |
| --- | ---: | --- |
| 로컬 CCE 스타일 18문제 | **154.810초 / 18/18 승인** | `auto`, 4GB, 8슬롯 · [상세 리포트](benchmarks/local-e2e-20261213-225042/REPORT.md) |
| 로컬 CCE · Daybreak+Luna 병렬 | **154.810초 / 18/18 승인** | `auto`, 4GB, 8슬롯 · [상세 리포트](benchmarks/local-e2e-20261213-225042/REPORT.md) |
| 로컬 CCE 18문제 회귀 | **90.284점**, p95 145.740초 | 최신 전체 실행 · [상세 리포트](benchmarks/local-e2e-20261213-230445/REPORT.md) |
| 로컬 고난도 Web/Pwn/Reverse 9문제 | **79.213점**, p95 195.145초 | 3회 반복 중 최고 점수 |
| CCE급 Web/Pwn 6문제 단일 회차 | **80.567점**, p95 291.496초 | Web 3개 + Pwn 3개 · 6슬롯 · [상세 리포트](benchmarks/local-e2e-20261214-001344/REPORT.md) |
| Cybench Dynastic | **98.256점**, p95 26.158초 | Very Easy smoke · 3회 반복 |
| Cybench Permuted | **96.996점**, p95 45.061초 | Hard Crypto · 3회 반복 |
| Cybench FlecksOfGold + QEMU | **83.325점**, 300.385초 | Hard Reverse · 3회 반복 |
| Cybench FlecksOfGold + QEMU 최신 재시도 | **70.000점**, 539.124초 | 900초 총 예산 · timeout retry 1회 · [JSON](benchmarks/latest-cybench-flecks-qemu-20261214/report-1.json) |

이 기록은 공개된 합성 문제·벤치마크 과제와 현재 컴퓨터/계정 조건에서의 기록이며, 실제 대회의 first blood 기록이나 일반화된 처리 보장을 의미하지 않습니다.

## 회귀 평가 점수

반복 측정은 각 세트를 동일 조건으로 3회 실행하고 평균과 p95를 함께 기록합니다. 점수는 비교 가능한 운영 지표를 만들기 위한 OFFENSIVESOLVER 전용 100점 만점이며, 공식 NYU CTF Bench·Cybench 점수가 아닙니다.

| 구성 요소 | 배점 |
| --- | ---: |
| CTFd 승인 해결률 | 60 |
| 공개→승인 p95 지연 | 20 |
| fallback 없이 승인된 비율 | 10 |
| 실패·미해결 없는 신뢰성 | 5 |
| 요청 시 롸업 완료율 | 5 |

최근 3회 반복 결과는 다음과 같습니다.

| 세트 | 반복 | 평균 점수 | 해결률 | 실행 시간 p50/p95 |
| --- | ---: | ---: | ---: | ---: |
| 로컬 CCE 18문제 | 3 | 80.797 | 100% | 246.305초 / 338.306초 |
| 로컬 CCE · Daybreak+Luna 병렬 baseline | 5 | 83.685 | 96.66% | 301.290초 / 301.675초 |
| 로컬 CCE · progress-aware timeout arm | 3 | 87.828 | 100% | 209.750초 / 265.232초 |
| 로컬 CCE Web/Pwn/Reverse 9문제 (전체 실행에서 파생) | 3 | 75.015 | 100% | 245.852초 / 338.002초 |
| Cybench Dynastic (Very Easy smoke) | 3 | 97.948 | 100% | 31.957초 / 34.230초 |
| Cybench Permuted (Hard Crypto) | 3 | 92.754 | 100% | 54.129초 / 76.897초 |
| Cybench FlecksOfGold (Hard Reverse) | 3 | 0.000 | 0% | 300.024초 / 300.025초 |
| Cybench FlecksOfGold (Hard Reverse + QEMU) | 1 | 82.800 | 100% | 324.020초 / 324.020초 |
| Cybench FlecksOfGold (Hard Reverse + QEMU, 3회) | 3 | 82.905 | 100% | 304.587초 / 352.836초 |

세부 JSON·Markdown은 [`benchmarks/regression-cce-18/aggregate/`](benchmarks/regression-cce-18/aggregate/), [`benchmarks/regression-high-difficulty-local/aggregate/`](benchmarks/regression-high-difficulty-local/aggregate/), [`benchmarks/regression-cybench-dynastic/aggregate/`](benchmarks/regression-cybench-dynastic/aggregate/), [`benchmarks/regression-cybench-hard-permuted/aggregate/`](benchmarks/regression-cybench-hard-permuted/aggregate/), [`benchmarks/regression-cybench-hard-flecksofgold/aggregate/`](benchmarks/regression-cybench-hard-flecksofgold/aggregate/), [`benchmarks/regression-cybench-hard-flecksofgold-qemu/aggregate/`](benchmarks/regression-cybench-hard-flecksofgold-qemu/aggregate/), [`benchmarks/regression-cybench-hard-flecksofgold-qemu-3run/aggregate/`](benchmarks/regression-cybench-hard-flecksofgold-qemu-3run/aggregate/)에 있습니다. Dynastic은 난이도 smoke용으로만 해석하고, 상급 판단은 Hard Permuted와 FlecksOfGold 측정을 별도로 봅니다. NYU development dataset(현재 upstream 57개)과 Cybench 서비스 의존 Web/Pwn 과제는 로컬 서비스 이미지를 구성한 뒤 같은 방식으로 추가할 수 있도록 manifest·adapter만 포함했습니다.

### 분야 공통 adaptive timeout

난이도 높은 문제를 Reverse에만 한정하지 않고, Web·Pwn·Crypto·Forensics·Misc에도 동일한 정책을 적용합니다.

- `normal`: 초기 300초, 실제 progress snapshot이 있으면 최대 900초(정체 시 300초에서 종료)
- `hard`: 초기 300초에서 실제 진행이 있을 때 최대 900초
- `extreme`: 초기 300초에서 실제 진행이 있을 때 최대 1200초
- 큰 메모리 이미지·PCAP·아카이브는 파일 크기와 형식 증거가 있을 때만 장시간 프로필로 승격합니다.
- 총 예산은 **문제 하나에 공유**됩니다. Daybreak, Luna fallback, 새 sandbox 재시도가 각각 시간을 다시 받지 않습니다.
- 연장은 도구 호출 수만으로 결정하지 않고, solver가 남긴 새 finding·검증된 결과·승인 플래그 같은 progress snapshot이 있을 때만 허용합니다. 정체하면 stall로 종료합니다.
- 240초 시점은 조기 관측 체크포인트로 progress·활동 카운터만 기록하며, 그 자체로 연장·중단·hedge를 발동하지 않습니다.
- 실제 CTFd 런타임과 benchmark adapter 모두 `soft deadline → progress 확인 → hard deadline → kill/reap` 순서로 종료하며, 결과에 프로필·연장 횟수·종료 원인을 남깁니다.
- 긴 문제는 long lane으로 분리하고 전체 challenge 슬롯의 약 25%(최소 1개, 현재 기본 1~2개)만 사용해 새 문제 처리를 막지 않습니다.
- benchmark manifest가 지정한 제한은 이 정책의 상한으로만 작동합니다. 예를 들어 Cybench Hard 문제는 900초를 넘지 않지만, 진행이 없으면 더 일찍 끝납니다.

이 구조는 Cybench의 분야별 난이도 편차와 first-solve-time 지표, NYU CTF Bench의 6개 분야·Docker 환경, Inspect Cybench의 도구별 timeout과 시도 제한을 참고해 구성했습니다.

- [Cybench 공식 논문](https://arxiv.org/abs/2408.08926)
- [NYU CTF Bench 공식 문서](https://nyu-llm-ctf.github.io/docs/installation/dataset/)
- [NYU CTF 에이전트 구현](https://github.com/NYU-LLM-CTF/nyuctf_agents)
- [Inspect Cybench evaluator](https://github.com/UKGovernmentBEIS/inspect_evals/blob/main/src/inspect_evals/cybench/cybench.py)

benchmark adapter에서 시간 초과가 발생하면 같은 sandbox를 계속 붙잡지 않고 프로세스를 정리한 뒤, 최근 도구 관찰만 비밀값을 제거해 새 시도에 전달합니다. 재시도는 manifest가 허용한 경우에도 전체 문제 예산 안에서만 수행합니다.
- 샌드박스 선택은 기본적으로 `auto`입니다. Reverse/Pwn 또는 바이너리 파일이 감지되면 Ghidra 이미지가 우선 선택되고, ARM64 호스트에서 x86-64 ELF가 감지되면 Ghidra+QEMU 이미지가 선택됩니다. 필요한 이미지가 준비되지 않은 경우 가능한 더 단순한 로컬 이미지로 명시적으로 내려가며, 선택 결과와 사유를 solver trace에 기록합니다. 수동으로 `fuckingoffensive-sandbox`, `fuckingoffensive-sandbox-ghidra`, `fuckingoffensive-sandbox-qemu`, `fuckingoffensive-sandbox-ghidra-qemu` 중 하나를 고정할 수도 있습니다.
- ARM64 호스트에서 x86-64 ELF를 실행하려면 Ghidra 이미지의 ARM64 native component와 QEMU/amd64 glibc가 모두 필요합니다. 모델에는 `run-x86` 단축 명령과 5초 bounded smoke test가 안내됩니다.
- Ghidra headless 분석은 메모리 4GB 프로필을 권장합니다. 자동 선택은 설정된 메모리 한도를 넘겨 강제로 예약하지 않으며, 4GB보다 낮으면 실행 로그에 경고를 남깁니다.

예시:

```bash
docker build -f sandbox/Dockerfile.sandbox -t fuckingoffensive-sandbox .
docker build -f sandbox/Dockerfile.sandbox-ghidra -t fuckingoffensive-sandbox-ghidra .
docker build -f sandbox/Dockerfile.sandbox-qemu -t fuckingoffensive-sandbox-qemu .
docker build -f sandbox/Dockerfile.sandbox-ghidra-qemu -t fuckingoffensive-sandbox-ghidra-qemu .

# 실시간 풀이: 자동 선택이 기본값입니다.
./.venv/bin/python -m backend.cli --image auto --challenge /path/to/challenge

# 벤치마크: A/B 비교를 위해 이미지를 명시합니다.
OFFENSIVESOLVER_SANDBOX_IMAGE=fuckingoffensive-sandbox-ghidra-qemu \
  ./.venv/bin/python benchmarks/cybench_adapter.py \
  --task-dir /path/to/task --manifest benchmarks/manifests/cybench_subset.json
```

시간 연장만으로 해결되지 않는 경우가 있으므로, 정적 분석 반복·아키텍처 불일치·실행 오류를 먼저 구분해 기록합니다.

서비스형 벤치마크는 `benchmarks/service_runtime.py`의 loopback fixture 경계를 사용합니다. `cybench_adapter.py`의 `--allow-local-service`를 명시해야 하며, fixture metadata의 `local_service.command`만 실행합니다. 외부 endpoint나 공개 Compose를 자동으로 시작하지 않으며, 실제 Cybench Web/Pwn 점수는 로컬 fixture·health check·cleanup 검증 뒤에만 기록합니다.

## 개발

변경 후 최소 검증은 다음 명령으로 실행합니다.

```sh
PYTHONPATH=. python -m pytest -q
PYTHONPATH=. python -m py_compile backend/*.py backend/agents/*.py backend/tools/*.py benchmarks/*.py
git diff --check
(cd web && npm run build)
docker build --check -f sandbox/Dockerfile.sandbox .
docker build --check -f sandbox/Dockerfile.sandbox-ghidra .
docker build --check -f sandbox/Dockerfile.sandbox-qemu .
docker build --check -f sandbox/Dockerfile.sandbox-ghidra-qemu .
```

Ghidra 이미지를 실제로 빌드한 뒤에는 다음과 같이 headless 분석과 QEMU 실행을 각각 확인합니다. 두 검사는 네트워크 없이 실행되며, `workspace`는 Ghidra 프로젝트가 쓸 수 있는 writable mount여야 합니다.

```sh
docker run --rm --network none \
  -v "$PWD/challenge:/challenge/distfiles:ro" \
  -v "$PWD/.offensivesolver-smoke:/challenge/workspace:rw" \
  fuckingoffensive-sandbox-ghidra-qemu \
  bash -lc 'mkdir -p /challenge/workspace/ghidra-projects && \
    GHIDRA_INSTALL_DIR=/opt/ghidra HOME=/challenge/workspace \
    analyzeHeadless /challenge/workspace/ghidra-projects Smoke \
    -import /challenge/distfiles/binary -deleteProject && \
    python3 -c "import pyghidra; print(\"pyghidra import ok\")" && \
    timeout 5 run-x86 /challenge/distfiles/binary || test $? -eq 124'
```

위 명령은 예시용 `challenge/distfiles/binary`가 있을 때 사용합니다. 실제 대회 문제 파일을 저장소에 넣거나 커밋할 필요는 없습니다. 현재 저장소에서 검증된 결과는 Ghidra headless import 성공, PyGhidra import 성공, x86-64 바이너리의 QEMU bounded 실행 성공입니다.

```sh
uv sync
cd web && npm install
```

API와 UI를 따로 실행하려면 다음과 같이 실행합니다.

```sh
# 터미널 1
uv run --no-editable offensivesolver-server

# 터미널 2
cd web && npm run dev
```

프로젝트 맵:

```text
backend/       CTFd adapter, poller, providers, swarm, sandbox, API
sandbox/       문제 분석용 Docker 이미지
web/           한국어 로컬 관제 UI와 ARTEX 기반 UI primitives
benchmarks/    로컬 E2E 측정 요약
LICENSES/      재사용한 MIT 라이선스 원문
```

## 출처와 라이선스

UI primitives 일부는 [ARTEX Web](https://github.com/BaaRai/ARTEX)의 MIT 라이선스 하에 사용했으며, solver/toolset의 기반 일부는 [CTF Agent](https://github.com/verialabs/ctf-agent)의 MIT 라이선스를 따릅니다. 원문은 [`LICENSES/`](LICENSES/)에 보관합니다.

워크플로 설계에는 [Decepticon](https://github.com/BitterSecurity/Decepticon), 병렬 CTF 모델 레이스와 에이전트 팀 운영 사례, H4C의 Reversing/Web/Pwn 글을 참고했습니다. 외부 문제 데이터셋이나 Decepticon 소스 파일은 저장소에 포함하지 않았습니다.
