# NYU 28 실패 분석 · 2026-12-14

이 문서는 `benchmarks/nyu-development-rerun-20261214-final.json`의 원본 trace 요약을 재분류한 것입니다. 당시 어댑터는 `solver_statuses=error`를 `solver_errors`에 복사하지 않아, 6개 항목을 `no_flag`로 잘못 집계했습니다. 최신 어댑터에서는 `ERROR`/`QUOTA_ERROR`를 `error`로 기록합니다.

## 분야별 결과

| 분야 | 전체 | 승인 | timeout | 당시 no-flag | 현재 해석 |
| --- | ---: | ---: | ---: | ---: | --- |
| Crypto | 7 | 2 | 4 | 1 | 1 error |
| Forensics | 9 | 2 | 5 | 2 | 2 error |
| Misc | 2 | 2 | 0 | 0 | — |
| Pwn | 1 | 0 | 1 | 0 | — |
| Reverse | 9 | 2 | 4 | 3 | 3 error |
| 합계 | 28 | 8 | 14 | 6 | 6 error |

## Timeout 단계

- `extension_slot_unavailable`: 8개, 약 300초. 두 개의 shared extension slot이 이미 사용 중이어서 즉시 종료된 스케줄러 결과입니다. 문제 난이도만으로 해석하지 않습니다.
- `deadline`: 3개, 약 900초. 허용된 확장 예산을 모두 사용했습니다.
- `stalled_before_extension`: 2개. 240초 checkpoint 전후에 extension 품질 조건을 충족하지 못했습니다.
- `stalled_after_extension`: 1개. 한 번 연장된 뒤 새 material progress가 멈췄습니다.

수정 후에는 slot을 짧게 재시도하지 않고 cancellation-aware하게 기다리며, 대기 시간을 `admission_wait_s`로 남깁니다. timeout cleanup이 끝난 뒤에만 slot을 반환합니다.

## QEMU 라우팅 검증

현재 로컬 Docker 이미지에서 직접 확인한 결과:

- `fuckingoffensive-sandbox`와 `fuckingoffensive-sandbox-ghidra`: `/usr/local/bin/run-x86` 없음
- `fuckingoffensive-sandbox-qemu`와 `fuckingoffensive-sandbox-ghidra-qemu`: `qemu-x86_64 version 6.2.0` 확인

따라서 평범한 Ghidra 이미지가 QEMU를 상속한다고 가정하면 안 됩니다. `auto`는 ARM64의 x86-64 ELF에서 Ghidra+QEMU를 우선하고, 해당 이미지가 없을 때 plain Ghidra를 선택하지 않습니다. 선택 trace의 `qemu_available`도 이미지 이름 substring이 아니라 선택 계약에서 기록합니다.

## Tail/retry 변경

반복 `ERROR`는 clean `GAVE_UP`와 다르게 처리합니다. 기본적으로 한 번의 transient retry만 허용하고, 두 번째 연속 오류에서는 해당 모델 lane을 종료합니다. 오류 report에는 원문 대신 `error_kind`와 step/progress 여부만 남겨 provider 응답·토큰·플래그가 섞이지 않게 했습니다.

정량 재측정 전까지는 이 변경이 모든 문제의 평균 시간을 개선한다고 주장하지 않습니다. 다음 회귀에서는 NYU slot 2/4 paired run과 FlecksOfGold retry/no-retry를 동일 조건으로 비교해야 합니다.

