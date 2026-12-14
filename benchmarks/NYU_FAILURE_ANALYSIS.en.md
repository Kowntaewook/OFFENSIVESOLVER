# NYU 28 Failure Analysis · 2026-12-14

This note reclassifies the trace summary in `benchmarks/nyu-development-rerun-20261214-final.json`. The old adapter only looked at `solver_errors`, so six tasks with `solver_statuses=error` were incorrectly reported as `no_flag`. The current adapter records `ERROR`/`QUOTA_ERROR` as `error`.

## By category

| Category | Total | Approved | Timeout | Old no-flag | Current interpretation |
| --- | ---: | ---: | ---: | ---: | --- |
| Crypto | 7 | 2 | 4 | 1 | 1 error |
| Forensics | 9 | 2 | 5 | 2 | 2 error |
| Misc | 2 | 2 | 0 | 0 | — |
| Pwn | 1 | 0 | 1 | 0 | — |
| Reverse | 9 | 2 | 4 | 3 | 3 error |
| Total | 28 | 8 | 14 | 6 | 6 error |

## Timeout stages

- `extension_slot_unavailable`: 8 tasks near 300 s. The two shared extension slots were occupied; this is a scheduler outcome, not a pure difficulty result.
- `deadline`: 3 tasks near 900 s after consuming the allowed extension budget.
- `stalled_before_extension`: 2 tasks failed the extension-quality gate before the first extension.
- `stalled_after_extension`: 1 task stalled after one extension.

The fixed runner waits for a slot in a cancellation-aware way and reports `admission_wait_s`. A slot is released only after the timed-out swarm has been reaped.

## QEMU routing verification

The local Docker images were checked directly:

- `fuckingoffensive-sandbox` and `fuckingoffensive-sandbox-ghidra`: no `/usr/local/bin/run-x86`
- `fuckingoffensive-sandbox-qemu` and `fuckingoffensive-sandbox-ghidra-qemu`: `qemu-x86_64 version 6.2.0`

The plain Ghidra image therefore must not be assumed to inherit QEMU. `auto` prefers Ghidra+QEMU for an x86-64 ELF on ARM64 and does not select plain Ghidra when QEMU is required. Trace telemetry records the selected capability contract rather than an image-name substring.

## Tail/retry change

Repeated `ERROR` results are handled separately from a clean `GAVE_UP`. One transient retry is allowed by default; the lane stops after the second consecutive error. Reports retain only a redacted `error_kind` plus step/progress metadata.

This change is not claimed to improve every benchmark until paired NYU slot-2/slot-4 and FlecksOfGold retry/no-retry runs are repeated under identical conditions.

