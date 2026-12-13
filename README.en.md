<div align="center">
  <img src="web/public/brand/fao-mascot-fangs.png" width="64" alt="OFFENSIVESOLVER mark">
  <h1>OFFENSIVESOLVER</h1>
  <p><strong>Parallel AI CTF operations console</strong></p>
  <p>
    <a href="#quick-start">Quick start</a> ·
    <a href="#automatic-sandbox-selection">Sandbox selection</a> ·
    <a href="#ctfd-connection">CTFd connection</a> ·
    <a href="#performance">Performance</a>
  </p>
</div>

<p align="center"><a href="README.md">한국어 문서</a></p>

OFFENSIVESOLVER connects a CTFd competition to a local workspace. When challenges become visible, it launches category-aware solvers in isolated Docker workspaces, runs them in parallel, records tool evidence, and submits candidates only to the configured CTFd challenge. Detailed Markdown writeups are generated only when the operator requests them.

## What it does

| Area | Behavior |
| --- | --- |
| Competition intake | CTFd URL plus API token or account login |
| Models | ChatGPT plan OAuth, OpenAI-compatible APIs, or local Ollama |
| Execution | One isolated Docker workspace per solver and challenge |
| Sandbox | `auto` selects the local base, Ghidra, or QEMU-capable image |
| Submission | Candidates are submitted only to the configured CTFd challenge ID |
| Artifacts | Append-only traces, approval results, and on-demand Markdown writeups |

You normally do not need to choose an image for every challenge. Leave the sandbox setting on `auto`; manual image selection remains available for controlled benchmarks and debugging.

## Live UI

These are recordings of a local CTFd-compatible server with six challenges and six active workers. They are not mock screenshots of a static design and do not connect to an external competition.

### Queue and parallel workers

[![OFFENSIVESOLVER dashboard watching a local CTFd instance](docs/images/live-dashboard.png)](docs/images/live-dashboard.png)

### Active agents

[![OFFENSIVESOLVER active agents](docs/images/live-agents.png)](docs/images/live-agents.png)

### Activity log

[![OFFENSIVESOLVER activity feed](docs/images/live-activity.png)](docs/images/live-activity.png)

## Quick start

Requirements: macOS or Linux, Python 3.14+, Node.js 20.9+, `uv`, and Docker Desktop/Engine. ChatGPT plan models also require the Codex CLI.

```sh
git clone https://github.com/Kowntaewook/OFFENSIVESOLVER.git
cd OFFENSIVESOLVER
./start.sh
```

Open <http://127.0.0.1:4173>. The server is loopback-only. Press `Ctrl+C` to stop it.

`start.sh` prepares the base image automatically. Ghidra images are optional but recommended for Reverse and Pwn challenges:

```sh
docker build -f sandbox/Dockerfile.sandbox -t fuckingoffensive-sandbox .
docker build -f sandbox/Dockerfile.sandbox-ghidra \
  -t fuckingoffensive-sandbox-ghidra .
docker build -f sandbox/Dockerfile.sandbox-ghidra-qemu \
  -t fuckingoffensive-sandbox-ghidra-qemu .
```

Then:

1. Open **Connection settings** and enter a competition URL such as `https://example.org/ctfd/challenges`.
2. Choose CTFd API token or account login and connect.
3. Click **Continue with ChatGPT** to complete browser OAuth, or configure an OpenAI-compatible API or local Ollama.
4. Select models and review concurrency, polling, sandbox, and auto-submit settings.
5. Start the watcher and inspect per-challenge approval results and traces.
6. Click **Generate writeup** only for an approved challenge when you want its Markdown file.

### ChatGPT plan

The browser OAuth flow authorizes model calls through the connected ChatGPT plan. The application does not read the ChatGPT desktop session or conversation history. Plan usage and API-key billing are separate paths.

### OpenAI-compatible APIs and Ollama

Enter the provider base URL, API key, and model ID in the UI. Ollama can be pointed at a local endpoint such as `http://127.0.0.1:11434/v1`. Provider keys are stored in the local settings file and are not bundled into the browser client.

## Solver flow

1. **Detect:** poll visible CTFd challenges and deduplicate challenge IDs.
2. **Queue:** use category, metadata, files, and connection details to place each challenge in a solver lane.
3. **Solve in parallel:** create an isolated Docker workspace for each model/challenge pair.
4. **Record evidence:** append tool calls, observations, hypotheses, and validation results to JSONL traces.
5. **Verify:** submit a candidate only to the configured challenge and stop sibling solvers after CTFd approval.
6. **Write up on demand:** create `writeups/<challenge>-<hash>.md` only after the operator clicks the writeup action.

If Daybreak returns an explicit cyber-safety refusal, the runtime makes one Luna attempt instead of retrying the same refusal indefinitely. If Luna also refuses, that challenge is stopped.

## Automatic sandbox selection

`auto` inspects locally available Docker images, the CTFd category, and bounded file headers in `distfiles` before a solver starts. It also walks a small nested-directory budget and scans ZIP members (including one nested ZIP level) without extracting or executing them.

| Evidence | Preferred image |
| --- | --- |
| Web, Crypto, Forensics, or Misc | `fuckingoffensive-sandbox` |
| Reverse/Pwn category or a detected binary | `fuckingoffensive-sandbox-ghidra` |
| ARM64 host with an x86-64 ELF | `fuckingoffensive-sandbox-ghidra-qemu` |
| Missing or failed specialized image | One fallback to the base image |

Images are built locally in advance; `auto` does not pull images during a live solve. The solver trace records the selected image, image ID, detected architecture, archive-preflight limit state, and fallback reason. Malformed or over-budget archives are never extracted and are recorded as bounded preflight evidence.

Ghidra headless analysis is recommended with a 4 GB container profile. The runtime does not silently reserve extra memory; it logs a warning when a Ghidra image is configured below 4 GB.

## CTFd connection

The `/ctfd` mount is preserved, so a URL such as `https://ctf.example.org/ctfd/challenges` can be pasted directly. After connecting, the application reads visible challenges, files, values, solve counts, published `nc` details, and per-challenge submission status.

Credentials are stored locally only after the challenge list has been read successfully. Auto-submit is enabled by default and can be disabled for a dry run.

## Isolation and scope

Solver containers use a read-only root filesystem, bounded CPU/memory/process limits, and no general network access. HTTP and TCP requests are routed only through the exact origin and endpoint published for the challenge. Challenge descriptions, files, filenames, and metadata are treated as untrusted input.

This project is intended for authorized CTFs and local challenge analysis. It is not a general-purpose internet scanner, arbitrary-target attack tool, callback service, or external challenge dataset.

## Performance

The latest local CTFd-compatible E2E run used 18 synthetic CCE-style challenges, eight concurrent slots, ChatGPT Daybreak and Luna in parallel, and the `auto` sandbox profile with 4 GB containers.

| Metric | Result |
| --- | ---: |
| CTFd approvals | 18/18 |
| Wall-clock solve time | 197.797 s |
| Publish → approval p50 / p95 | 57.813 s / 145.740 s |
| Queue wait p50 / p95 | 24.439 s / 57.079 s |
| Execution models | Daybreak + Luna in parallel |
| Dynamic Luna fallback | 0 |
| On-demand writeups | 18/18 in 0.019 s |

Full report: [`benchmarks/local-e2e-20261213-230445/REPORT.md`](benchmarks/local-e2e-20261213-230445/REPORT.md).

### Record board

| Suite | Best recorded result | Conditions |
| --- | ---: | --- |
| Local CCE-style 18 challenges | **154.810 s / 18 approvals** | `auto`, 4 GB, 8 slots |
| Local CCE · Daybreak+Luna parallel | **154.810 s / 18 approvals** | `auto`, 4 GB, 8 slots |
| Local CCE regression | **90.284 points**, p95 145.740 s | Latest full run |
| Local high-difficulty Web/Pwn/Reverse | **79.213 points**, p95 195.145 s | Best of 3 runs |
| CCE-level Web/Pwn, 6 challenges | **80.567 points**, p95 291.496 s | 3 Web + 3 Pwn, 6 slots, single run |
| Cybench Dynastic | **98.256 points**, p95 26.158 s | Very Easy smoke, 3 runs |
| Cybench Permuted | **96.996 points**, p95 45.061 s | Hard Crypto, 3 runs |
| Cybench FlecksOfGold + QEMU | **83.325 points**, 300.385 s | Hard Reverse, 3 runs |
| Cybench FlecksOfGold + QEMU latest retry | **70.000 points**, 539.124 s | 900 s total budget, one timeout retry |

These are records for the published synthetic/benchmark tasks under the measured account and machine. They are not guarantees for an arbitrary live competition or first blood.

Service-oriented benchmarks use the loopback fixture boundary in `benchmarks/service_runtime.py`. `cybench_adapter.py --allow-local-service` is an explicit opt-in and only starts `local_service.command` from fixture metadata. Public endpoints and unpinned Compose files are not started automatically; Cybench Web/Pwn scores are recorded only after local health and cleanup checks exist.

The latest CCE regression arms were 5 baseline repeats (mean 83.685 points, 96.66% solve rate) and 3 progress-aware timeout repeats (mean 87.828 points, 100% solve rate). They use the same Daybreak+Luna parallel model condition; the difference is stochastic and is not attributed to timeout policy alone.

### Difficulty-aware adaptive timeouts

Long budgets are not limited to Reverse. Web, Pwn, Crypto, Forensics, and Misc challenges use the same bounded policy:

- `normal`: 300 s initial; with a meaningful progress snapshot it may extend to 900 s (a stalled task still ends at 300 s).
- `hard`: starts at 300 s and may extend to 900 s only when objective progress is observed.
- `extreme`: starts at 300 s and may extend to 1,200 s.
- Large memory images, PCAPs, and archives are promoted only when local artifact evidence supports it.
- The budget is shared by the entire challenge, including Daybreak, Luna fallback, and a fresh sandbox retry. It is not multiplied per model.
- Extensions require progress snapshots such as a new solver finding, validated result, or confirmed flag. Repeated tool calls alone do not earn more time.
- At 240 s the runtime records an observation checkpoint (progress/activity counters only); it does not itself trigger an extension, stop, or hedge.
- Live CTFd runs and benchmark adapters follow `soft deadline → progress check → hard deadline → kill/reap`, and record the profile, extensions, and termination reason.
- Long challenges use a separate lane capped at roughly 25% of challenge slots (at least one, one or two by default), so newly published challenges continue to start.

This design was informed by the large first-solve-time spread in the [Cybench paper](https://arxiv.org/abs/2408.08926), the six-category Dockerized structure of [NYU CTF Bench](https://nyu-llm-ctf.github.io/docs/installation/dataset/), the [NYU CTF agent implementation](https://github.com/NYU-LLM-CTF/nyuctf_agents), and the independent tool timeouts and attempt limits in the [Inspect Cybench evaluator](https://github.com/UKGovernmentBEIS/inspect_evals/blob/main/src/inspect_evals/cybench/cybench.py).

### Reproduce the local E2E run

```sh
OFFENSIVESOLVER_BENCHMARK_PROFILE=cce \
OFFENSIVESOLVER_BENCHMARK_CCE_ONLY=1 \
OFFENSIVESOLVER_BENCHMARK_SLOTS=8 \
OFFENSIVESOLVER_BENCHMARK_SANDBOX_IMAGE=auto \
OFFENSIVESOLVER_BENCHMARK_MEMORY_LIMIT=4g \
  .venv/bin/python .local_e2e_benchmark.py
```

## Development and validation

```sh
uv sync
cd web && npm install
```

Useful checks after a change:

```sh
PYTHONPATH=. python -m pytest -q
PYTHONPATH=. python -m py_compile backend/*.py backend/agents/*.py backend/tools/*.py benchmarks/*.py
git diff --check
(cd web && npm run build)
docker build --check -f sandbox/Dockerfile.sandbox .
docker build --check -f sandbox/Dockerfile.sandbox-ghidra .
docker build --check -f sandbox/Dockerfile.sandbox-ghidra-qemu .
```

Project map:

```text
backend/       CTFd adapter, poller, providers, swarm, sandbox, API
sandbox/       Docker images for local challenge analysis
web/           Korean/English local operations UI and ARTEX-based primitives
benchmarks/    Local E2E and regression reports
LICENSES/      Reused MIT license texts
```

## Sources and licenses

Some UI primitives are used under the MIT license from [ARTEX Web](https://github.com/BaaRai/ARTEX), and parts of the solver/toolset are based on [CTF Agent](https://github.com/verialabs/ctf-agent). The license texts are preserved in [`LICENSES/`](LICENSES/).

The workflow was informed by [Decepticon](https://github.com/BitterSecurity/Decepticon), parallel CTF model-race examples, and H4C reversing/web/pwn writeups. External challenge datasets and Decepticon source files are not included in this repository.
