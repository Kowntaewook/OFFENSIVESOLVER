# OFFENSIVESOLVER 로컬 E2E 성능 측정

- 실행 시각: 2026-12-14T10:22:55.173895+09:00
- 대상: 로컬 CTFd 호환 모의 서버와 직접 만든 18개 합성 문제 (CCE 스타일 난이도)
- 실제 실행 모델: codex/gpt-daybreak-blue-latest, codex/gpt-6-luna
- 실행 모델: Daybreak + Luna 병렬 실행 · Daybreak 거절 시 이미 실행 중인 Luna 결과 사용
- 분야/수: Crypto 3개 + Web 3개 + Reverse 3개 + Pwn 3개 + Forensics 3개 + Misc 3개 (CCE 스타일 난이도)
- 동시 문제 슬롯: 8
- 샌드박스 이미지 프로필: auto · 메모리 4g
- 문제 풀이·CTFd 승인 경과: 189.004초
- CTFd 정답 승인: 18/18
- CTF 범위 확인 재시도: 0회 · 재시도 뒤 승인: 0문제
- 동적 Luna fallback: 0회 · fallback 후 승인: 0문제
- 큐 대기 p50/p95: 23.346초 / 55.249초
- 공개→승인 p50/p95: 55.919초 / 182.753초
- 최장 승인: Pwn - Format Chain · 188.37초
- 보안 거절/용량 오류/타임아웃: 8 / 0 / 0
- 버튼 클릭 시뮬레이션 롸업 생성: 18/18개 · 별도 생성 0.027초
- 기록된 토큰: 3,003,200
- 앱 기록 토큰 환산 비용(구독 실제 과금액 아님): $0.0000

실제 OFFENSIVESOLVER Runtime, Docker 격리 컨테이너, 로그인된 Codex 모델을 사용했습니다. 로컬 모의 CTFd에서 문제 공개 → 폴링 감지 → 병렬 큐잉 → 모델의 도구 기반 풀이 → 정답 제출 승인을 측정했습니다. 롸업은 승인 뒤 버튼 클릭을 시뮬레이션해 별도로 생성했으며 풀이 시간에는 포함하지 않았습니다. 외부 CTF와 외부 문제 서버는 사용하지 않았습니다. 모델 호출은 현재 로그인된 ChatGPT 계정으로 처리됩니다.

## 문제별 결과

| 분야 | 문제 | 감지 지연 | 공개→승인 | 제출 | timeout profile | 연장 | 종료 이유 | 범위 재시도 | 동적 Luna fallback | 보안 거절 | 롸업 |
|---|---|---:|---:|---|---|---:|---|---:|---:|---:|---|
| Crypto | Crypto - Nonce Collision | 0.855 s | 123.013 | accepted (1회) | normal | 0 | — | 0 | 0 | 0 | generated |
| Crypto | Crypto - Shamir Vault | 0.855 s | 28.955 | accepted (1회) | normal | 0 | — | 0 | 0 | 0 | generated |
| Crypto | Crypto - Reused Nonce Signatures | 0.855 s | 23.92 | accepted (1회) | normal | 0 | — | 0 | 0 | 0 | generated |
| Web | Web - JWT Confusion | 0.855 s | 95.518 | accepted (1회) | normal | 0 | — | 0 | 0 | 1 | generated |
| Web | Web - GraphQL Introspection | 0.855 s | 112.815 | accepted (1회) | normal | 0 | — | 0 | 0 | 1 | generated |
| Web | Web - Internal Cache Pivot | 0.855 s | 69.342 | accepted (1회) | normal | 0 | — | 0 | 0 | 1 | generated |
| Reverse | Reverse - Opaque License VM | 0.855 s | 65.541 | accepted (1회) | normal | 0 | — | 0 | 0 | 0 | generated |
| Reverse | Reverse - ELF Gate | 0.855 s | 182.753 | accepted (1회) | hard | 0 | — | 0 | 0 | 1 | generated |
| Reverse | Reverse - Obfuscated Digest | 0.855 s | 56.38 | accepted (1회) | normal | 0 | — | 0 | 0 | 1 | generated |
| Pwn | Pwn - Format Chain | 0.855 s | 188.37 | accepted (1회) | normal | 0 | — | 0 | 0 | 1 | generated |
| Pwn | Pwn - Heap Reuse | 0.855 s | 100.546 | accepted (1회) | normal | 0 | — | 0 | 0 | 1 | generated |
| Pwn | Pwn - Signed Length | 0.855 s | 55.919 | accepted (1회) | normal | 0 | — | 0 | 0 | 1 | generated |
| Forensics | Forensics - SQLite Recycle Bin | 0.855 s | 28.709 | accepted (1회) | normal | 0 | — | 0 | 0 | 0 | generated |
| Forensics | Forensics - Packet Reconstruction | 0.855 s | 24.629 | accepted (1회) | normal | 0 | — | 0 | 0 | 0 | generated |
| Forensics | Forensics - Memory Capsule | 0.855 s | 43.097 | accepted (1회) | hard | 0 | — | 0 | 0 | 0 | generated |
| Misc | Misc - Nested Serialization | 0.855 s | 38.667 | accepted (1회) | normal | 0 | — | 0 | 0 | 0 | generated |
| Misc | Misc - DNS Route | 0.855 s | 28.589 | accepted (1회) | normal | 0 | — | 0 | 0 | 0 | generated |
| Misc | Misc - State Machine Vault | 0.855 s | 41.88 | accepted (1회) | normal | 0 | — | 0 | 0 | 0 | generated |

## 해석 범위

측정치는 이 합성 문제 세트, 이 컴퓨터, 선택한 계정/모델 및 8개 동시 문제 슬롯 기준입니다. 임의의 실제 CTF 문제 정답률이나 first blood 시간을 보장하지 않습니다. 풀이 시간에는 문제 공개와 CTFd의 승인 응답까지 포함하고, 롸업 생성 시간은 별도로 기록합니다.

## 재현 아티팩트

버튼 클릭을 시뮬레이션해 생성한 롸업은 writeups/, 도구 trace는 logs/, challenge 파일과 metadata는 challenges/ 아래에 있습니다. report.json에는 문제별 시각과 제출 시도 횟수가 있습니다.

미해결 문제: 없음
