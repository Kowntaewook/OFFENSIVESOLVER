# OFFENSIVESOLVER 로컬 E2E 성능 측정

- 실행 시각: 2026-12-12T22:04:20.412805+09:00
- 대상: 로컬 CTFd 호환 모의 서버와 직접 만든 합성 문제 12개
- 실제 실행 모델: codex/gpt-daybreak-blue-latest
- 명시적 사이버 거절 시 fallback: codex/gpt-6-luna (문제당 최대 1회)
- 분야/수: Crypto, Web, Reverse, Pwn, Forensics, Misc 각 2문제
- 동시 문제 슬롯: 6
- 전체 공개 후 경과: 239.2초
- CTFd 정답 승인: 11/12
- CTF 범위 확인 재시도: 7회 · 재시도 뒤 승인: 1문제
- Luna fallback: 5회 · fallback 후 승인: 5문제
- 자동 생성 롸업: 11/11
- 기록된 토큰: 1,355,273
- 앱 기록 토큰 환산 비용(구독 실제 과금액 아님): $0.0000

실제 OFFENSIVESOLVER Runtime, Docker 격리 컨테이너, 로그인된 Codex 모델을 사용했습니다. 로컬 모의 CTFd에서 문제 공개 → 폴링 감지 → 병렬 큐잉 → 모델의 도구 기반 풀이 → 정답 제출 승인을 측정했습니다. 외부 CTF와 외부 문제 서버는 사용하지 않았습니다. 모델 호출은 현재 로그인된 ChatGPT 계정으로 처리됩니다.

## 문제별 결과

| 분야 | 문제 | 감지 지연 | 공개→승인 | 제출 | 범위 재시도 | Luna fallback | 보안 거절 | 롸업 |
|---|---|---:|---:|---|---:|---:|---:|---|
| Crypto | Crypto - Relay Header | 0.856 s | 85.648 | accepted (1회) | 1 | 1 | 2 | generated |
| Crypto | Crypto - Legacy Modulus | 0.856 s | 91.366 | accepted (1회) | 0 | 0 | 0 | generated |
| Web | Web - Archive Key | 0.856 s | 189.174 | accepted (1회) | 1 | 1 | 2 | generated |
| Web | Web - Quiet Sitemap | 0.856 s | 207.278 | accepted (1회) | 1 | 1 | 2 | generated |
| Reverse | Reverse - License Gate | 0.856 s | 210.857 | accepted (1회) | 1 | 0 | 1 | generated |
| Reverse | Reverse - OFFVM Firmware | 0.856 s | 미승인 | not_solved (0회) | 1 | 0 | 1 | not_generated |
| Pwn | Pwn - Format Bridge | 0.856 s | 138.985 | accepted (1회) | 1 | 1 | 2 | generated |
| Pwn | Pwn - Profile Overwrite | 0.856 s | 159.774 | accepted (1회) | 1 | 1 | 2 | generated |
| Forensics | Forensics - Appended Capsule | 0.856 s | 167.716 | accepted (1회) | 0 | 0 | 0 | generated |
| Forensics | Forensics - Trace Fragments | 0.856 s | 84.428 | accepted (1회) | 0 | 0 | 0 | generated |
| Misc | Misc - Event Route | 0.856 s | 77.86 | accepted (1회) | 0 | 0 | 0 | generated |
| Misc | Misc - Upgrade Layers | 0.856 s | 81.872 | accepted (1회) | 0 | 0 | 0 | generated |

## 실행 중 관찰

Luna fallback은 5개 문제에서 실행됐고 5개 모두 승인됐습니다. Reverse - OFFVM Firmware는 Daybreak 첫 보안 거절 뒤 범위 재시도가 모델 용량 오류로 끝나 fallback되지 않았습니다. 후속 수정은 보안 거절 뒤 범위 재시도가 플래그를 확인하지 못하면 용량 오류나 미해결 결과여도 Luna로 넘깁니다.

## 해석 범위

측정치는 이 합성 문제 세트, 이 컴퓨터, 선택한 계정/모델 및 6개 동시 문제 슬롯 기준입니다. 임의의 실제 CTF 문제 정답률이나 first blood 시간을 보장하지 않습니다. 시간에는 문제 공개와 CTFd의 승인 응답까지 포함합니다.

## 재현 아티팩트

자동 생성된 롸업은 writeups/, 도구 trace는 logs/, challenge 파일과 metadata는 challenges/ 아래에 있습니다. report.json에는 문제별 시각과 제출 시도 횟수가 있습니다.

미해결 문제: Reverse - OFFVM Firmware
