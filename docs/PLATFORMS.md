# Competition platform adapters

OFFENSIVESOLVER selects a platform adapter from the pasted competition URL. The selected adapter owns authentication, challenge discovery, detail and file retrieval, solve status, and flag submission through the shared `ChallengePlatform` contract.

## Included adapters

| Platform | Detection | Connection and challenge operations |
| --- | --- | --- |
| CTFd | Unauthenticated API v1 or challenge-page signature, including custom domains and reverse-proxy mounts | API token, account login, or Chrome session bridge; list, details, files, solve status, and submission |
| DreamHack CTF | Public event metadata at `dreamhack.io/ctf/<id>` | Email/password login or browser session cookies; list, details, downloads, solve status, and submission |

The GUI detects the adapter when the competition URL is checked or leaves the URL field. It renders the authentication fields declared by that adapter and uses the matching client automatically. DreamHack password login first requests its CSRF cookie; if the account needs interactive reCAPTCHA or uses a third-party sign-in, use the session-cookie mode after signing in through the browser. The CLI uses the same URL detector and adapter registry and accepts adapter-specific fields from a local JSON file.

For CTFd, the optional Chrome bridge imports the `session` cookie from the active, signed-in tab after a one-time site permission. See [Chrome CTFd session connection](CHROME_SESSION.md) for setup. It stores the cookie locally and does not read Chrome's cookie database.

## Fail-closed credential handling

URL detection sends only unauthenticated GET requests and does not follow redirects. Account data and flags are supplied to a client only after an adapter positively identifies the URL. Unknown or unsupported sites stop before a platform client is created; their credentials are not sent. Credentials are stored locally with file permissions restricted to the current user and are scoped to the matching platform account boundary. Changing platforms clears the prior platform credentials.

CTFd-compatible instances on custom domains are detected from their API/page signature. Their credential scope includes the reverse-proxy mount path, so separate CTFd instances on one host do not share credentials. DreamHack event URLs normalize to the canonical `https://dreamhack.io/ctf/<id>` origin.

## Automatically discovered adapters

Installed Python packages can register adapters with the `offensivesolver.platforms` entry-point group. The registry loads those adapters at startup, tests their URL matchers before the generic CTFd fallback, and selects the first positive match. No in-app platform selector or manual registry edit is required after the package is installed.

An adapter package can declare its factory like this:

```toml
[project.entry-points."offensivesolver.platforms"]
example_ctf = "example_ctf_adapter:ExampleCTFAdapter"
```

The adapter implements `PlatformAdapter` and returns a `ChallengePlatform` client. Its `detect_url` must use only unauthenticated requests and return `PlatformDetection(..., supported=True)` only for a positively identified site. Define the modes and GUI fields in `auth_fields`, for example:

```python
auth_modes = ("login",)
auth_fields = {
    "login": [
        {"key": "username", "label": "Username", "type": "text", "required": True},
        {"key": "password", "label": "Password", "type": "password", "required": True},
    ],
}
```

The GUI sends the entered values to that selected adapter as a key/value map. The adapter implements the site's login/session rules and response parsing. Credentials are scoped by adapter identity. By default, an installed adapter is scoped to its origin; a multi-tenant adapter can set `PlatformDetection.credential_scope` to a stable, non-secret tenant boundary, which is combined with that origin. An adapter can return an absolute account boundary when its login is shared across hosts. CTFd uses its reverse-proxy mount path, while DreamHack uses its account origin. A site that has no installed adapter cannot be generically scraped or submitted to safely; detection stops without sending its credentials.

For CLI use, put the adapter fields in a local JSON file and pass `--platform-auth-file /path/to/auth.json`. For example, DreamHack session authentication accepts `{"sessionid":"…","csrf_token":"…"}`. The CLI filters this map to the fields declared for the selected auth mode.

## Extension contract

`ChallengePlatform` provides:

- `fetch_challenge_stubs()` and `fetch_all_challenges()`
- `fetch_challenge_by_name()` and `pull_challenge()`
- `fetch_solved_names()` and `submit_flag()`

The current orchestration keys work by challenge name. Adapters must return unique, non-empty names; the runtime rejects ambiguous lists rather than risk submitting a recovered flag to a different challenge with the same title. A future identity-contract migration is needed before same-title challenges can be represented independently.
- `close()`

Keep TLS verification enabled. Constrain downloads to the site's documented file hosts, check redirects, and enforce file-size limits. Add MockTransport tests for detection, credential boundaries, authentication, normalized challenge data, downloads, solve status, and accepted/rejected submissions before shipping an adapter.
