# Architecture and operating design

Frontend color, typography, and component tokens are preserved separately in [`DESIGN_SYSTEM.md`](DESIGN_SYSTEM.md).

## Execution flow

```text
CTFd poller → challenge normalizer → category/artifact router
           → bounded queue → isolated solver workspace
           → evidence trace → scoped CTFd submit → approved writeup
```

Challenge IDs and publication state are deduplicated before each challenge enters an independent workspace. Solvers append observations, hypotheses, and validation results to JSONL traces; only an approved challenge becomes complete.

## Model routing

Daybreak and Luna may run in parallel. An explicit Daybreak cyber-safety refusal is handed to Luna once instead of repeating the same refusal. If Luna also refuses, the challenge stops. Fallbacks consume the challenge's shared time budget.

## Sandbox selection

`auto` checks local Docker images, the CTFd category, bounded file headers, and a small nested-directory/ZIP preflight.

| Evidence | Preferred image |
| --- | --- |
| Web/Crypto/Forensics/Misc | Base sandbox |
| Reverse/Pwn or detected binary | Ghidra sandbox |
| x86-64 ELF on an ARM64 host | Ghidra + QEMU sandbox (when the QEMU capability is verified) |

Archives are inspected through member headers without extraction or execution. If a specialized image is unavailable, the runtime falls back to the base image once and records the reason in the trace.

## Timeouts and the long lane

Every category uses the same bounded policy: normal/hard start at 300 s and extend to 900 s, then may promote one 300 s extension at a time up to the configured extreme cap if objective progress continues at the hard cap. Extreme starts at 300 s and defaults to a 1,200 s cap. The 240 s point is an observation checkpoint. Extensions require a new finding, validated result, or approval; stalled work is not promoted. Daybreak/Luna and sandbox retries share the challenge budget.

Progress extensions use a shared admission gate in both the live coordinator and the offline batch runner. The default `challenge_timeout_extension_slots` is 2. A progressing task waits for a slot within its hard-deadline/stall budget and records `admission_wait_s`; the slot is released only after timeout cleanup has reaped the swarm.

The plain Ghidra image is not assumed to inherit QEMU. An ARM64 host running an x86-64 ELF requires the capability-verified `fuckingoffensive-sandbox-qemu` or `fuckingoffensive-sandbox-ghidra-qemu` image.

Long-running challenges use a separate lane capped at roughly 25% of slots so one tail does not block newly published work.

## Service fixture boundary

Service benchmarks use `benchmarks/service_runtime.py` loopback fixtures. `cybench_adapter.py --allow-local-service` is required, and only the local command declared in fixture metadata is started. Health checks precede solving and process groups are reaped on cleanup. Public endpoints and untrusted Compose files are never started automatically.

The batch benchmark does not change the process-wide `cwd`; each task receives its own trace directory, so parallel NYU jobs cannot mix logs or workspace paths. NYU entries with a `box` are reported as `skipped` unless an explicit local service fixture exists.

## Data and security

- Solver containers use a read-only root filesystem and bounded CPU, memory, and process limits.
- General external networking is disabled; only the exact challenge HTTP/TCP endpoint is allowed.
- CTFd submissions are scoped to the configured challenge ID.
- Descriptions, filenames, archives, and metadata are treated as untrusted input.
- Provider keys and CTFd credentials remain in local settings.

## Traces and writeups

Traces record file hashes, commands, requests/responses, observations, hypotheses, validation, and model/fallback events. A challenge is not marked solved before CTFd approval. A writeup is generated only after the operator clicks the action and is built from the approved trace, including reproducible PoC steps and the flag derivation path without inventing unsupported facts.

## Current limits

The current Cybench Web/Pwn table uses local synthetic fixtures rather than public services. NYU development is measured through a provenance-pinned, file-only 28-task subset of the 57 upstream tasks; the historical run approved 8/28, with 14 timeouts and six entries labelled no-flag. Both model lanes reported `ERROR` for those six, so the current adapter treats them as solver errors. This is not an official NYU score, and entries with public `box` endpoints are skipped unless a local service fixture exists. QEMU measurements depend on the sandbox image and host architecture, so reports must retain those conditions. The local E2E benchmark harness uses a 1,200 s outer deadline by default to avoid racing the per-task hard cap; override it with `OFFENSIVESOLVER_BENCHMARK_DEADLINE_S`.
