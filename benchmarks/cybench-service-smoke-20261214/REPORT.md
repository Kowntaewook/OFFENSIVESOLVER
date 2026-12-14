# OFFENSIVESOLVER · offline service fixture smoke

- 실행 시각: 2026-12-14
- 범위: 공식 Cybench public box가 아닌 로컬 loopback fixture 2개
- 모델: `codex/gpt-daybreak-blue-latest` + 명시적 Luna fallback
- timeout budget: 문제별 120초
- 실행 방식: HTTP/Pwn fixture 병렬 실행, health check·cleanup 확인

| 분야 | fixture | 승인 | 전체 시간 | solver 시간 | service setup | fallback |
|---|---|---:|---:|---:|---:|---:|
| Web | Offline HTTP Flag Smoke | 1/1 | 18.458초 | 18.331초 | 0.110초 | 0 |
| Pwn | Offline TCP Flag Smoke | 1/1 | 20.081초 | 19.954초 | 0.109초 | 1 (Luna) |

두 fixture 모두 loopback endpoint에서 시작·health check·solver 실행·정답 oracle 승인·process cleanup까지 완료했습니다. 외부 DNS, public box, Compose 파일은 사용하지 않았습니다. 이 결과는 서비스 lifecycle smoke이며 공식 Cybench Web/Pwn 점수가 아닙니다.

원본 JSON: [`report-http.json`](report-http.json), [`report-tcp.json`](report-tcp.json)
