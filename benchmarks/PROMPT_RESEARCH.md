# Solver 프롬프트 연구 및 반영

2026-12-14 기준으로 CTF 에이전트 프롬프트·도구 사용 연구를 검토하고, 현재 저장소의 trace와 대조했습니다.

## 연구에서 확인한 점

- [Cybench](https://arxiv.org/abs/2408.08926)는 문제를 작은 subtask와 실행 환경으로 나누고, 관찰·행동·검증을 반복하는 평가 구조를 사용합니다.
- [ReAct](https://arxiv.org/abs/2210.03629)는 추론과 행동을 교차시켜 관찰 결과에 따라 계획을 갱신하는 방식을 제시합니다.
- [CTFTiny/CTFJudge](https://arxiv.org/abs/2508.05674)는 단순 최종 플래그 외에 부분 진행과 궤적을 평가해야 한다고 봅니다.
- 최신 NYU CTF Bench 대규모 비교는 도구가 충분한 환경에서 긴 category-tip 프롬프트나 auto-planning이 성능을 보장하지 않으며, 환경·모델 선택이 더 큰 요인일 수 있음을 보고합니다. 따라서 이 프로젝트에는 큰 planner나 숨은 CoT 요구를 추가하지 않았습니다. ([연구](https://arxiv.org/abs/2604.17159))

## 현재 trace에 근거한 결함

저장된 Reverse trace에서 `ls/file/readelf/strings` 계열 명령이 새 가설 없이 반복됐습니다. 기존 loop detector의 break 임계치에 도달하기 전에는 두 번 반복이 허용됐고, bump 메시지는 “다른 접근을 시도하라”뿐이라 이전 가설·실패한 검사·남은 검사가 전달되지 않았습니다.

## 반영한 변경

1. 모든 solver provider가 공유하는 compact continuation handoff를 추가했습니다. `/challenge/workspace/evidence.md`의 첫 미검증 `next check`부터 재개하고, `recon → hypothesis → candidate → validation → submit` 단계로 진행하도록 했습니다.
2. 같은 tool/target 조합을 두 번 반복하면 입력·도구 계열·phase를 바꾸거나 falsification/candidate 검사를 하도록 했습니다.
3. Reverse에만 bounded triage와 후보 생성·양/음성 실행 검증 규칙을 추가했습니다. 후보가 생긴 뒤에는 광범위한 reconnaissance를 계속하지 않습니다.
4. 외부 ledger에는 phase, evidence ID, 가설, falsifier, next check만 쓰도록 했습니다. 숨은 chain-of-thought를 요구하지 않습니다.

## 검증과 한계

`PYTHONPATH=. pytest -q` 결과는 **63 passed, 2 skipped**입니다. 이번 변경만으로 solve-rate나 p95 개선을 주장하지는 않습니다. 모델 응답 편차가 크므로 동일 이미지·모델·동시성·timeout을 고정한 paired A/B를 각 3회 이상 실행해 승인율, p50/p95, 반복 도구 호출, extension 수, 비용을 비교해야 합니다. 특히 Daybreak+Luna 병렬 실행과 거절 후 serial fallback은 별도 실험군으로 분리해야 합니다.

## 현재 프롬프트 3회 추가 측정

동일한 CCE Web/Reverse/Pwn 9개, Daybreak+Luna 병렬, 6슬롯, `fuckingoffensive-sandbox`, 1GB 조건에서 실행했습니다.

| 구분 | 승인 | wall | 개별 문제 p50 | 개별 문제 p95 |
| --- | ---: | ---: | ---: | ---: |
| 기준선 이전 프롬프트 (1회) | 9/9 | 195.147초 | 49.889초 | 194.589초 |
| 현재 프롬프트 평균 (3회) | 9/9 각 | 175.775초 | 55.709초 | 175.255초 |

현재 3회의 개별 score는 91.509, 83.406, 90.034점(평균 88.316점)이었습니다. 즉, 해결률은 유지되고 평균 tail은 약 9.9% 단축되었지만, p50은 기준선보다 늘었고 한 회차는 249.539초까지 능숙했습니다. 따라서 현재 결과는 **tail 개선 신호이지 완료된 인과적 증거는 아닙니다**. 상세 raw report는 `benchmarks/local-e2e-20261214-210906/`, `211130/`, `211548/` 에 있습니다.
