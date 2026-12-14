# 아키텍처와 운영 설계

프론트엔드 색상·타이포그래피·컴포넌트 토큰은 [DESIGN_SYSTEM.md](DESIGN_SYSTEM.md)에 별도로 보존합니다.

## 실행 흐름

```text
CTFd poller → challenge normalizer → category/artefact router
           → bounded queue → isolated solver workspace
           → evidence trace → scoped CTFd submit → approved writeup
```

문제 ID와 공개 상태를 기준으로 이벤트를 중복 제거하고, 각 문제를 독립 workspace에 넣습니다. solver는 관찰·가설·검증 결과를 JSONL trace에 추가하며, 승인된 challenge만 완료 상태가 됩니다.

## 모델 라우팅

Daybreak와 Luna는 같은 문제에 병렬로 실행할 수 있습니다. Daybreak가 명시적인 사이버 안전 거절을 반환하면 동일 요청을 반복하지 않고 Luna에 한 번 넘깁니다. Luna도 거절하면 중지합니다. 이 fallback은 문제의 전체 시간 예산 안에서만 수행됩니다.

## 샌드박스 선택

`auto`는 로컬 Docker 이미지, CTFd category, 제한된 파일 헤더, 작은 nested-directory/ZIP preflight를 확인합니다.

| 증거 | 우선 이미지 |
| --- | --- |
| Web/Crypto/Forensics/Misc | 기본 sandbox |
| Reverse/Pwn 또는 바이너리 | Ghidra sandbox |
| ARM64 호스트의 x86-64 ELF | Ghidra + QEMU sandbox (QEMU capability가 확인된 경우) |

archive는 추출·실행하지 않고 멤버 헤더만 예산 안에서 확인합니다. 전문 이미지가 없으면 기본 이미지로 한 번만 fallback하며, 선택 결과와 사유를 trace에 기록합니다.

## timeout과 long lane

모든 분야에 `normal` 300→900초, `hard` 300→900초, `extreme` 기본 300→1,200초 상한을 적용합니다. `normal`/`hard`가 900초에 도달해도 새 finding·검증 결과·승인 플래그 같은 관찰 가능한 progress가 이어지면 extreme 상한까지 300초 단위로 자동 승격합니다. `challenge_timeout_extreme_s` 설정으로 최대 10,800초까지 올릴 수 있지만, 정체된 작업에는 추가 예산을 부여하지 않습니다. 240초는 progress 관찰 지점이며 자동 연장을 직접 발동하지 않습니다. Daybreak/Luna와 sandbox 재시도는 같은 문제 예산을 공유합니다.

progress extension은 live coordinator와 offline batch가 공유 admission gate를 사용합니다. 기본 `challenge_timeout_extension_slots`는 2개이며, 진행 중인 task는 hard deadline·stall 예산 안에서 slot을 cancellation-aware하게 기다립니다. timeout cleanup이 끝난 뒤에만 slot을 반환하며 대기 시간은 `admission_wait_s`로 기록합니다.

plain Ghidra 이미지는 QEMU를 자동 상속한다고 가정하지 않습니다. ARM64에서 x86-64 ELF를 실행하려면 `fuckingoffensive-sandbox-qemu` 또는 `fuckingoffensive-sandbox-ghidra-qemu`의 capability가 필요합니다.

오래 걸리는 문제는 long lane으로 보내며 전체 슬롯의 약 25%만 사용합니다. 한 문제의 tail이 새 문제의 시작을 막지 않도록 하는 구조입니다.

## 서비스 fixture 경계

서비스형 benchmark는 `benchmarks/service_runtime.py`의 loopback fixture를 사용합니다. `cybench_adapter.py --allow-local-service`를 명시해야 하며 fixture metadata에 선언된 로컬 command만 실행합니다. health check가 성공한 뒤에만 solver를 시작하고, 종료 시 process group을 정리합니다. 외부 endpoint나 검증되지 않은 Compose를 자동으로 시작하지 않습니다.

배치 benchmark는 전역 `cwd`를 바꾸지 않고 task별 trace 디렉터리를 주입하므로 여러 NYU 작업을 병렬로 실행해도 로그·workspace 경로가 섞이지 않습니다. NYU `box`가 있는 항목은 명시적 local service fixture가 없으면 `skipped`로 기록합니다.

## 데이터와 보안

- 컨테이너 root filesystem은 read-only이며 CPU·메모리·프로세스 수가 제한됩니다.
- 일반 외부 네트워크는 차단하고, 문제에 게시된 정확한 HTTP/TCP endpoint만 허용합니다.
- CTFd 제출은 설정된 challenge ID에 한정합니다.
- 문제 설명, 파일명, archive, metadata는 신뢰하지 않는 입력으로 처리합니다.
- provider key와 CTFd 자격 정보는 로컬 설정에만 보관합니다.

## trace와 롸업

trace에는 파일 해시, 명령, 요청·응답, 관찰, 가설, 검증 결과, 모델/fallback 이벤트를 남깁니다. 승인 전에는 해결로 표시하지 않으며, 롸업은 운영자가 버튼을 누른 뒤 승인된 trace에서만 생성합니다. 생성물에는 재현 가능한 PoC와 플래그 획득 경로를 포함하되, trace에 없는 추측을 사실처럼 추가하지 않습니다.

## 현재 한계

현재 Cybench Web/Pwn 표는 외부 서비스가 아닌 로컬 합성 fixture입니다. NYU development는 upstream 57개 중 provenance를 고정한 file-only 28-task subset을 offline adapter로 측정했으며, 최신 원본 회차는 8/28 승인·14 timeout·6 no-flag였지만 6개는 양 모델 `ERROR` 상태로 최신 기준 solver error로 재분류됩니다. 이는 공식 NYU 점수가 아니며, public box가 있는 항목은 local service fixture 없이는 실행하지 않습니다. QEMU 측정은 sandbox 이미지와 호스트 아키텍처의 영향을 받으므로 report에 조건을 함께 기록해야 합니다. 로컬 E2E benchmark harness의 외부 deadline 기본값은 task hard cap과 경합하지 않도록 1,200초이며 `OFFENSIVESOLVER_BENCHMARK_DEADLINE_S`로 조정할 수 있습니다.
