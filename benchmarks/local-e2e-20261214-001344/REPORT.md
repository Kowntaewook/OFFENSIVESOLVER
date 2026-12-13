# OFFENSIVESOLVER 로컬 E2E 성능 측정

- 실행 시각: 2026-12-14T00:13:47.053438+09:00
- 대상: 로컬 CTFd 호환 모의 서버와 직접 만든 6개 합성 문제 (CCE 스타일 난이도)
- 실제 실행 모델: codex/gpt-daybreak-blue-latest, codex/gpt-6-luna
- 실행 모델: Daybreak + Luna 병렬 실행 · Daybreak 거절 시 이미 실행 중인 Luna 결과 사용
- 분야/수: Crypto, Web, Reverse, Pwn, Forensics, Misc 각 1문제
- 동시 문제 슬롯: 6
- 샌드박스 이미지 프로필: auto · 메모리 4g
- 문제 풀이·CTFd 승인 경과: 291.785초
- CTFd 정답 승인: 6/6
- CTF 범위 확인 재시도: 0회 · 재시도 뒤 승인: 0문제
- 동적 Luna fallback: 0회 · fallback 후 승인: 0문제
- 큐 대기 p50/p95: 0.001초 / 0.001초
- 공개→승인 p50/p95: 48.113초 / 291.496초
- 버튼 클릭 시뮬레이션 롸업 생성: 6/6개 · 별도 생성 0.011초
- 기록된 토큰: 1,348,876
- 앱 기록 토큰 환산 비용(구독 실제 과금액 아님): $0.0000

실제 OFFENSIVESOLVER Runtime, Docker 격리 컨테이너, 로그인된 Codex 모델을 사용했습니다. 로컬 모의 CTFd에서 문제 공개 → 폴링 감지 → 병렬 큐잉 → 모델의 도구 기반 풀이 → 정답 제출 승인을 측정했습니다. 롸업은 승인 뒤 버튼 클릭을 시뮬레이션해 별도로 생성했으며 풀이 시간에는 포함하지 않았습니다. 외부 CTF와 외부 문제 서버는 사용하지 않았습니다. 모델 호출은 현재 로그인된 ChatGPT 계정으로 처리됩니다.

## 문제별 결과

| 분야 | 문제 | 감지 지연 | 공개→승인 | 제출 | timeout profile | 연장 | 종료 이유 | 범위 재시도 | 동적 Luna fallback | 보안 거절 | 롸업 |
|---|---|---:|---:|---|---|---:|---|---:|---:|---:|---|
| Web | Web - JWT Confusion | 0.855 s | 36.183 | accepted (1회) | normal | 0 | — | 0 | 0 | 1 | generated |
| Web | Web - GraphQL Introspection | 0.855 s | 91.692 | accepted (1회) | normal | 0 | — | 0 | 0 | 1 | generated |
| Web | Web - Internal Cache Pivot | 0.855 s | 27.055 | accepted (1회) | normal | 0 | — | 0 | 0 | 1 | generated |
| Pwn | Pwn - Format Chain | 0.855 s | 291.496 | accepted (1회) | normal | 0 | — | 0 | 0 | 1 | generated |
| Pwn | Pwn - Heap Reuse | 0.855 s | 72.274 | accepted (1회) | normal | 0 | — | 0 | 0 | 1 | generated |
| Pwn | Pwn - Signed Length | 0.855 s | 48.113 | accepted (1회) | normal | 0 | — | 0 | 0 | 1 | generated |

## 해석 범위

측정치는 이 합성 문제 세트, 이 컴퓨터, 선택한 계정/모델 및 6개 동시 문제 슬롯 기준입니다. 임의의 실제 CTF 문제 정답률이나 first blood 시간을 보장하지 않습니다. 풀이 시간에는 문제 공개와 CTFd의 승인 응답까지 포함하고, 롸업 생성 시간은 별도로 기록합니다.

## 재현 아티팩트

버튼 클릭을 시뮬레이션해 생성한 롸업은 writeups/, 도구 trace는 logs/, challenge 파일과 metadata는 challenges/ 아래에 있습니다. report.json에는 문제별 시각과 제출 시도 횟수가 있습니다.

미해결 문제: 없음
