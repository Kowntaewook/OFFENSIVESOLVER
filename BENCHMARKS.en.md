# Benchmarks and regression evaluation

This page keeps detailed measurements out of the quick-start README. Results are tied to the measured account, machine, local fixtures, and model availability; they are not guarantees for an arbitrary competition or first blood.

## Scoring

The OFFENSIVESOLVER score is an operational score, not an official Cybench or NYU score.

| Component | Points |
| --- | ---: |
| CTFd approval rate | 60 |
| Publish-to-approval p95 | 20 |
| Approval without fallback | 10 |
| Reliability | 5 |
| On-demand writeup completion | 5 |

Rows with three repeats are regression measurements. A row with one repeat is exploratory and should not be treated as a stable estimate.

## Record board

| Suite | Record | Conditions |
| --- | ---: | --- |
| Local CCE-style, 18 challenges | **154.810 s / 18 approvals** | `auto`, 4 GB, 8 slots |
| Local CCE regression | **90.284 points**, p95 145.740 s | Latest full run |
| High-difficulty Web/Pwn/Reverse, 9 challenges | **79.213 points**, p95 195.145 s | Best of three |
| CCE-level Web/Pwn, 6 challenges | **137.936 s / 6 approvals** | 3 Web + 3 Pwn, latest single run |
| Cybench Dynastic | **98.256 points**, p95 26.158 s | Very Easy smoke, 3 runs |
| Cybench Permuted | **96.996 points**, p95 45.061 s | Hard Crypto, 3 runs |
| Cybench FlecksOfGold + QEMU | **83.325 points**, 300.385 s | Hard Reverse, 3 runs |
| FlecksOfGold latest retry | **70.000 points**, 539.124 s | 900 s total budget, one retry |

Service lifecycle smoke: one local HTTP fixture was approved in 18.458 s and one TCP/Pwn fixture in 20.081 s. Both passed health and cleanup checks; they are not official Cybench Web/Pwn scores. [`benchmarks/cybench-service-smoke-20261214/REPORT.md`](benchmarks/cybench-service-smoke-20261214/REPORT.md)

The latest CCE-level Web/Pwn run approved 6/6 in 137.936 s, with a 38.645 s p50 and 137.697 s p95. It is faster than the earlier 291.785 s run, but it is a single stochastic run; paired repeats are required before attributing the change solely to optimization. [`benchmarks/local-e2e-20261214-100746/REPORT.md`](benchmarks/local-e2e-20261214-100746/REPORT.md)

The identical-condition rerun approved 5/6 in 297.161 s, with a 117.415 s p50 and 296.817 s p95/max. The single-run evidence therefore does not establish a reproducible performance improvement. [`benchmarks/local-e2e-20261214-101337/REPORT.md`](benchmarks/local-e2e-20261214-101337/REPORT.md)

### Full available regression matrix · 2026-12-14

The full set currently runnable from the local workspace was re-measured under the same Daybreak + Luna conditions. Local CCE 18 approved **18/18 in 189.004 s wall-clock**, with a 55.919 s p50, 182.753 s p95, and an 87.816 operational score. The high-difficulty Web/Pwn/Reverse slice approved **9/9 in 146.521 s**, with a 60.417 s p50, 146.109 s p95, and a 90.259 score. Cybench Dynastic, Permuted, and FlecksOfGold + QEMU completed in 37.034 s, 75.431 s, and 243.859 s; local HTTP/TCP service fixtures completed in 15.927 s and 10.395 s.

The locally staged NYU offline subset completed **6/28 (21.43%)** in 1,359.044 s under the original conditions. The corrected-condition rerun completed **11/28 (39.29%)** in 2,100.013 s with Daybreak + Luna in parallel, `auto` sandbox selection, 4 GB containers, and a 900 s cap. These are not paired repetitions, so they should not be read as a causal performance comparison. This is not the upstream 57-task score: it uses only staged local files and an answer oracle, with no public endpoint access. `Evidence.zip` passed a final targeted retry in 99.237 s after the bounded archive preflight fix; Luna took over after a Daybreak error.

The complete source report is [`benchmarks/all-benchmarks-20261214/REPORT.md`](benchmarks/all-benchmarks-20261214/REPORT.md), with the corrected-condition report at [`nyu/development-28-fixed.json`](benchmarks/all-benchmarks-20261214/nyu/development-28-fixed.json) and the final archive targeted retry at [`nyu/evidence-zip-final.json`](benchmarks/all-benchmarks-20261214/nyu/evidence-zip-final.json).

The latest local CCE-style run approved 18/18 challenges in 197.797 s wall-clock, with 57.813 s p50 and 145.740 s p95. It used eight slots, `auto`, 4 GB containers, and Daybreak + Luna in parallel. Full report: [`benchmarks/local-e2e-20261213-230445/REPORT.md`](benchmarks/local-e2e-20261213-230445/REPORT.md).

The single exploratory Web/Pwn run used a local CTFd-compatible server with three Web and three Pwn synthetic CCE-level fixtures. It approved 6/6 in 291.785 s; Pwn Format Chain created the long tail. This is not a repeated Cybench service benchmark.

## Regression set

| Suite | Runs | Mean score | Solve rate | p50/p95 |
| --- | ---: | ---: | ---: | ---: |
| Local CCE, 18 challenges | 3 | 80.797 | 100% | 246.305 s / 338.306 s |
| CCE Web/Pwn/Reverse, 9 challenges | 3 | 75.015 | 100% | 245.852 s / 338.002 s |
| Cybench Dynastic (Very Easy smoke) | 3 | 97.948 | 100% | 31.957 s / 34.230 s |
| Cybench Permuted (Hard Crypto) | 3 | 92.754 | 100% | 54.129 s / 76.897 s |
| FlecksOfGold (Hard Reverse) | 3 | 0.000 | 0% | 300.024 s / 300.025 s |
| FlecksOfGold + QEMU | 3 | 82.905 | 100% | 304.587 s / 352.836 s |

See [`benchmarks/REGRESSION_SUMMARY.md`](benchmarks/REGRESSION_SUMMARY.md) and the linked `aggregate/` directories for source reports.

## Timeout policy

The same bounded policy applies to Web, Pwn, Crypto, Forensics, and Misc as well as Reverse: 300 s initial budget, extension to 900 s for objective progress on normal/hard tasks, and up to 1,200 s for extreme tasks. The 240 s point is an observation checkpoint, not an automatic extension. Daybreak, Luna fallback, and sandbox retries share the challenge's total budget. Repeated tool calls without a new finding, validated result, or approval do not earn an extension.

## Scope and limitations

NYU CTF Bench currently has 57 upstream development tasks; this repository includes an offline file-based subset and adapters. Service-oriented Cybench Web/Pwn tasks are not connected to public endpoints. They run only after a local loopback fixture, health check, and cleanup boundary are available, so the current Web/Pwn table is a synthetic CCE-level fixture result.

In the parallel NYU static subset smoke, Reverse `odd` was approved in 87.783 s while Crypto `stfu` and Forensics `sharpturn` timed out at their 300 s/180 s caps. After removing the global-cwd race, the three tasks no longer contaminated one another's workspaces, although the solve rate in the second run was 0/3. This validates the adapter path, not the full NYU score.

Model variance, account permissions, Docker/QEMU state, local hardware, and CTFd latency affect measurements. Treat these records as comparison data, not a generalized success guarantee.

References: [Cybench paper](https://arxiv.org/abs/2408.08926), [NYU CTF Bench](https://nyu-llm-ctf.github.io/docs/installation/dataset/), and the [Inspect Cybench evaluator](https://github.com/UKGovernmentBEIS/inspect_evals/blob/main/src/inspect_evals/cybench/cybench.py).
