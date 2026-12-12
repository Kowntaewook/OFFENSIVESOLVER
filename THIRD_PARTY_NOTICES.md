# Third-party notices

## ARTEX Web

- Source: [BaaRai/ARTEX — web frontend](https://github.com/BaaRai/ARTEX/tree/main/web)
- License: MIT; full source license included in [`LICENSES/ARTEX-Web-MIT.txt`](LICENSES/ARTEX-Web-MIT.txt).
- Copied: selected MIT-licensed Radix/shadcn UI primitives and `use-mobile` / class utility files in `web/src/components/ui`, `web/src/hooks`, and `web/src/lib`.
- The ARTEX product backend and its non-MIT top-level source were not copied.

## CTF Agent

- Source: [verialabs/ctf-agent](https://github.com/verialabs/ctf-agent)
- License: MIT; full source license included in [`LICENSES/CTF-Agent-MIT.txt`](LICENSES/CTF-Agent-MIT.txt).
- Adapted: CTFd polling/client, parallel solver orchestration, coordinator/trace scaffolding, and the disposable Docker analysis image under `backend/` and `sandbox/`.
- Local changes restrict access to the configured challenge, disable general container networking, remove external callback tools and host bridge access, and add local UI/provider support.

## Decepticon

- Reference: [BitterSecurity/Decepticon](https://github.com/BitterSecurity/Decepticon)
- License: Apache-2.0 at the referenced repository.
- No Decepticon source code was copied. Persistent interactive sessions, specialist context, and on-demand worker ideas were independently applied to the CTF-specific workflow.

## Other references

ARTEX/Decepticon visual and workflow references, the user's linked CTF/LLM posts, and TeamH4C's CTF agent articles informed product behavior. No source code or dataset was copied from these links.
