# ctf-archives offline smoke — 2026-12-14

이 결과는 공개 [ctf-archives](https://github.com/sajjadium/ctf-archives/tree/main/ctfs)의 소스 staging·샌드박스·solver evidence 전달 경로를 확인하기 위한 단일 smoke입니다. 아카이브의 flag가 placeholder이므로 공식 성능 점수나 CTFd 승인율에 포함하지 않습니다.

| 항목 | 결과 |
|---|---:|
| 대상 | `Dragon/2020/crypto/BitFlip1` |
| 분야 / 난이도 | Crypto / 3 |
| 모델 | Daybreak + Luna 병렬 |
| 승인 | 0/1 |
| wall-clock | 121.3초 |
| 제한 | 120초 benchmark cap |
| timeout | 1 (deadline) |
| evidence count | 7 (tool result 5, workspace artifact 2) |
| sandbox | `fuckingoffensive-sandbox` / ARM64 |
| 보안 fallback | Daybreak 거절 1회 → Luna 실행 |

## 확인된 사항

- `flag` secret 파일은 solver workspace에 복사되지 않았습니다.
- Luna의 서로 다른 분석 결과와 workspace artifact가 `evidence:*` progress event로 기록됐습니다.
- 단순 tool-step/heartbeat가 아니라 digest 기반 novel evidence만 timeout snapshot을 바꿉니다.
- 120초 cap을 의도적으로 낮춰 승인율을 평가하지 않았습니다. 이 회차는 source adapter와 자동 progress wiring 검증용입니다.

재현 예시는 다음과 같습니다.

```sh
PYTHONPATH=. uv run python benchmarks/ctf_archives_adapter.py \
  --repo /tmp/ctf-archives \
  --allow-redacted-oracle \
  --timeout-s 120 --concurrency 1
```
