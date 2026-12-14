# Solver Prompt Research and Applied Changes

This note records the prompt/tool-use research reviewed on 2026-12-14 and the evidence checked against the current traces.

## Findings from the literature

- [Cybench](https://arxiv.org/abs/2408.08926) evaluates executable CTF environments with intermediate subtasks, observations, actions, and validation.
- [ReAct](https://arxiv.org/abs/2210.03629) interleaves reasoning and acting so observations can update the next action.
- [CTFTiny/CTFJudge](https://arxiv.org/abs/2508.05674) argues for trajectory and partial-progress evaluation instead of only the final flag.
- A recent large NYU CTF Bench comparison reports that, in well-equipped environments, long category-tip or auto-planning prompts do not guarantee gains; tooling and model choice can matter more. We therefore did not add a large planner or request hidden chain-of-thought. ([study](https://arxiv.org/abs/2604.17159))

## Evidence in this repository

Saved Reverse traces repeated `ls/file/readelf/strings` families without a new hypothesis. The loop detector allows two repeats before its break threshold, and the previous bump message only said to try another approach; it did not carry the prior hypothesis, failed check, or remaining check forward.

## Applied changes

1. Added a compact continuation handoff shared by every solver provider. It resumes from the first unverified `next check` in `/challenge/workspace/evidence.md` and uses `recon -> hypothesis -> candidate -> validation -> submit` phases.
2. After two equivalent tool/target probes, the solver must change the input, tool family, or phase, or run a falsification/candidate check.
3. Added bounded triage plus candidate-generation and positive/negative executable validation guidance for Reverse only.
4. The external ledger records only phase, evidence ID, hypothesis, falsifier, and next check; it does not request hidden chain-of-thought.

## Verification and limits

`PYTHONPATH=. pytest -q` passes **63 tests with 2 skips**. This change alone is not evidence of a solve-rate or p95 improvement. Run paired A/B trials with the same image digest, models, concurrency, timeout, and extension slots, at least three repetitions, and compare acceptance, p50/p95, repeated-tool counts, extensions, and cost. Daybreak+Luna parallel execution and refusal-triggered serial fallback must be separate experimental arms.
