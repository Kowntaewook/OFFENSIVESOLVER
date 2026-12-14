<div align="center">
  <img src="web/public/brand/fao-mascot-fangs.png" width="64" alt="OFFENSIVESOLVER mark">
  <h1>OFFENSIVESOLVER</h1>
  <p><strong>Parallel AI CTF operations console</strong></p>
  <p>
    <a href="#quick-start">Quick start</a> ·
    <a href="#core-capabilities">Core capabilities</a> ·
    <a href="BENCHMARKS.en.md">Benchmarks</a> ·
    <a href="DESIGN.en.md">Design</a>
  </p>
</div>

<p align="center"><a href="README.md">한국어 문서</a></p>

OFFENSIVESOLVER connects a CTFd competition to a local workspace and runs category-aware solvers in isolated Docker workspaces. It preserves approved flags and evidence traces, and generates a detailed Markdown writeup only when the operator requests it.

## Core capabilities

- **CTFd connection:** accepts a `/ctfd/challenges` URL, API token, or account login.
- **Parallel solving:** one isolated workspace per challenge with category lanes.
- **Model selection:** ChatGPT plan OAuth, OpenAI-compatible APIs, or local Ollama.
- **Automatic sandboxes:** `auto` selects the base, Ghidra, or QEMU-capable image from category, file headers, and architecture.
- **Approval-focused records:** submissions target only the configured challenge ID and count as solved only after `CORRECT` or `ALREADY SOLVED`.
- **On-demand writeups:** approved observations, commands, PoC steps, and flag derivation are saved as `writeups/*.md`.

## Live UI

These captures show six challenges and six workers running against a local CTFd-compatible server. No external competition was used.

[![Live dashboard](docs/images/live-dashboard.png)](docs/images/live-dashboard.png)

[![Active agents](docs/images/live-agents.png)](docs/images/live-agents.png)

[![Activity feed](docs/images/live-activity.png)](docs/images/live-activity.png)

## Quick start

Requirements: macOS or Linux, Python 3.14+, Node.js 20.9+, `uv`, and Docker Desktop/Engine.

```sh
git clone https://github.com/Kowntaewook/OFFENSIVESOLVER.git
cd OFFENSIVESOLVER
./start.sh
```

Open <http://127.0.0.1:4173> and:

1. Enter a CTFd URL such as `https://example.org/ctfd/challenges`.
2. Connect with a CTFd login or API token.
3. Complete **Continue with ChatGPT** OAuth, or choose an OpenAI-compatible API/Ollama.
4. Review models, concurrency, sandbox, and auto-submit settings, then start watching.
5. Click **Generate writeup** for an approved challenge when you want its Markdown file.

`auto` is the default sandbox. Build specialized images in advance when you work on Reverse/Pwn binaries:

```sh
docker build -f sandbox/Dockerfile.sandbox -t fuckingoffensive-sandbox .
docker build -f sandbox/Dockerfile.sandbox-ghidra -t fuckingoffensive-sandbox-ghidra .
docker build -f sandbox/Dockerfile.sandbox-ghidra-qemu -t fuckingoffensive-sandbox-ghidra-qemu .
```

## Operational scope and safety

Containers use a read-only root filesystem, bounded CPU/memory/process limits, and no general external network. HTTP/TCP requests are limited to the exact endpoint published by the challenge, and submissions target only the configured CTFd challenge ID. Challenge descriptions, files, and metadata are treated as untrusted input.

Use this project for authorized CTFs and local challenge analysis. It is not a general-purpose internet scanner, arbitrary-target attack tool, or callback service.

## Models and data

The UI controls the provider and the evidence sent to it. Credentials and provider keys stay in `.fuckingoffensive/settings.json`, which is ignored by Git. ChatGPT plan OAuth authorizes model calls only; it does not read desktop conversations. An explicit Daybreak cyber-safety refusal is handed to Luna once instead of repeating the same refusal; if Luna also refuses, that challenge stops.

## Performance and design documents

- [Benchmarks and regression evaluation](BENCHMARKS.en.md): CCE-style, high-difficulty Web/Pwn/Reverse, and Cybench measurements with limitations
- [Architecture and operating design](DESIGN.en.md): queueing, timeout, sandbox selection, service fixtures, traces, and writeup boundaries

The repository also includes a guarded [`ctf-archives` staging adapter](benchmarks/ctf_archives_adapter.py). It keeps upstream secret/placeholder flag files out of solver workspaces and excludes redacted oracles from scored results; use it for source and staging preflight rather than claiming an upstream solve rate.

The latest local CCE-style 18-challenge run achieved 18/18 approvals in 395.235 seconds wall-clock, with a 333.039-second p95. The high-difficulty Web/Pwn/Reverse slice achieved 9/9 in 195.147 seconds, with a 194.589-second p95. The NYU development file-only 28-task subset achieved 8/28; conditions and failure types are recorded in the benchmark document.

## Development validation

```sh
uv sync
PYTHONPATH=. uv run pytest -q
PYTHONPATH=. uv run python -m compileall -q backend benchmarks .local_e2e_benchmark.py
git diff --check
(cd web && npm run build)
```

The project is organized as `backend/` (CTFd, providers, swarm, API), `sandbox/` (analysis images), `web/` (local operations UI), and `benchmarks/` (measurement reports).

## Sources and licenses

Some UI primitives are used under the MIT license from [ARTEX Web](https://github.com/BaaRai/ARTEX), and parts of the solver/toolset follow [CTF Agent](https://github.com/verialabs/ctf-agent). License texts are preserved in [`LICENSES/`](LICENSES/). The workflow was informed by [Decepticon](https://github.com/BitterSecurity/Decepticon) and public H4C articles.
