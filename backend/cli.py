"""Click CLI entry point."""

from __future__ import annotations

import asyncio
import json
import logging
import sys
from pathlib import Path

import click
from rich.console import Console

from backend.config import Settings
from backend.models import DEFAULT_MODELS
from backend.platform_validation import validate_challenge_stubs
from backend.platforms import PlatformDetection, create_platform_client, detect_platform
from backend.platforms.auth import select_platform_auth

console = Console()


def _setup_logging(verbose: bool = False) -> None:
    level = logging.DEBUG if verbose else logging.INFO
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("httpcore").setLevel(logging.WARNING)
    logging.getLogger("botocore").setLevel(logging.WARNING)
    logging.getLogger("urllib3").setLevel(logging.WARNING)
    logging.getLogger("aiodocker").setLevel(logging.WARNING)
    handler = logging.StreamHandler()
    handler.setFormatter(logging.Formatter("[%(asctime)s] %(levelname)-8s %(message)s", datefmt="%X"))
    logging.basicConfig(level=level, handlers=[handler], force=True)


@click.command()
@click.option("--ctfd-url", default=None, help="Competition URL (overrides .env)")
@click.option("--ctfd-token", default=None, help="Platform API token (overrides .env)")
@click.option("--platform-auth-mode", default=None, help="Adapter auth mode; inferred from provided fields when omitted")
@click.option("--platform-auth-file", type=click.Path(path_type=Path, exists=True, dir_okay=False, readable=True), default=None, help="JSON file with adapter-specific credential fields")
@click.option("--image", default="auto", help="Docker sandbox image name or auto")
@click.option("--models", multiple=True, help="Model specs (default: all configured)")
@click.option("--challenge", default=None, help="Solve a single challenge directory")
@click.option("--challenges-dir", default="challenges", help="Directory for challenge files")
@click.option("--no-submit", is_flag=True, help="Dry run — don't submit flags")
@click.option("--coordinator-model", default=None, help="Model for coordinator (default: claude-opus-4-6)")
@click.option("--coordinator", default="claude", type=click.Choice(["claude", "codex"]), help="Coordinator backend")
@click.option("--max-challenges", default=10, type=click.IntRange(min=1, max=48), help="Max challenges solved concurrently")
@click.option("--msg-port", default=0, type=int, help="Operator message port (0 = auto)")
@click.option("-v", "--verbose", is_flag=True, help="Verbose logging")
def main(
    ctfd_url: str | None,
    ctfd_token: str | None,
    platform_auth_mode: str | None,
    platform_auth_file: Path | None,
    image: str,
    models: tuple[str, ...],
    challenge: str | None,
    challenges_dir: str,
    no_submit: bool,
    coordinator_model: str | None,
    coordinator: str,
    max_challenges: int,
    msg_port: int,
    verbose: bool,
) -> None:
    """CTF Agent — multi-model solver swarm.

    Run without --challenge to start the full coordinator (Ctrl+C to stop).
    """
    _setup_logging(verbose)

    settings = Settings(sandbox_image=image)
    if ctfd_url:
        settings.ctfd_url = ctfd_url
    if ctfd_token:
        settings.ctfd_token = ctfd_token
    settings.max_concurrent_challenges = max_challenges

    platform_credentials = {
        "token": settings.ctfd_token,
        "username": settings.ctfd_user,
        "password": settings.ctfd_pass,
    }
    if platform_auth_file:
        try:
            file_credentials = json.loads(platform_auth_file.read_text())
        except (OSError, json.JSONDecodeError) as exc:
            raise click.ClickException("Could not read the platform auth JSON file.") from exc
        if not isinstance(file_credentials, dict) or any(
            not isinstance(key, str) or not isinstance(value, str)
            for key, value in file_credentials.items()
        ):
            raise click.ClickException("Platform auth JSON must be an object containing only string values.")
        platform_credentials.update(file_credentials)

    platform_detection = None
    # A local single-challenge dry run only needs the challenge directory.
    if not (challenge and no_submit):
        platform_detection = asyncio.run(detect_platform(settings.ctfd_url))
        if not platform_detection.supported:
            raise click.ClickException(platform_detection.reason)
        platform_auth_mode, selected_auth = _resolve_platform_auth(
            platform_detection,
            platform_credentials,
            platform_auth_mode,
        )
    else:
        selected_auth = {}

    model_specs = list(models) if models else list(DEFAULT_MODELS)

    console.print("[bold]CTF Agent v2[/bold]")
    console.print(f"  Platform: {settings.ctfd_url}")
    console.print(f"  Models: {', '.join(model_specs)}")
    console.print(f"  Image: {settings.sandbox_image}")
    console.print(f"  Max challenges: {max_challenges}")
    console.print()

    if challenge:
        if platform_detection is None:
            asyncio.run(_run_single(settings, challenge, model_specs, no_submit, max_challenges))
        else:
            asyncio.run(_run_single(settings, challenge, model_specs, no_submit, max_challenges, platform_detection, selected_auth))
    else:
        asyncio.run(_run_coordinator(settings, model_specs, challenges_dir, no_submit, coordinator_model, coordinator, max_challenges, msg_port, platform_detection, selected_auth))


def _resolve_platform_auth(
    detection: PlatformDetection,
    credentials: dict[str, str],
    requested_mode: str | None = None,
) -> tuple[str, dict[str, str]]:
    modes = detection.auth_modes or ("none",)
    mode = requested_mode
    if mode is None:
        for candidate_mode in modes:
            fields = (detection.auth_fields or {}).get(candidate_mode)
            if candidate_mode == "none" or fields is not None and all(
                field.get("required", True) is False or credentials.get(str(field.get("key", "")))
                for field in fields
            ):
                mode = candidate_mode
                break
        if mode is None and len(modes) == 1:
            mode = modes[0]
    if mode not in modes:
        raise click.ClickException(
            f"{detection.display_name} requires an auth mode from: {', '.join(modes)}."
        )
    fields = (detection.auth_fields or {}).get(mode)
    if mode != "none" and fields is None:
        raise click.ClickException(f"{detection.display_name} does not define CLI auth fields for '{mode}'.")
    missing = [
        str(field.get("key", "")) for field in (fields or [])
        if field.get("required", True) and not credentials.get(str(field.get("key", "")))
    ]
    if missing:
        raise click.ClickException(f"Provide the authentication fields required by {detection.display_name}.")
    return mode, select_platform_auth(detection, mode, credentials)


async def _run_single(
    settings: Settings,
    challenge_dir: str,
    model_specs: list[str],
    no_submit: bool,
    max_challenges: int,
    platform_detection: PlatformDetection | None = None,
    platform_auth: dict[str, str] | None = None,
) -> None:
    """Run a single challenge with a swarm."""
    from backend.agents.swarm import ChallengeSwarm
    from backend.cost_tracker import CostTracker
    from backend.ctfd import CTFdClient
    from backend.prompts import ChallengeMeta
    from backend.sandbox import cleanup_orphan_containers, configure_semaphore

    max_containers = max_challenges * len(model_specs)
    configure_semaphore(max_containers)
    await cleanup_orphan_containers(protect_running=True)

    challenge_path = Path(challenge_dir)
    meta_path = challenge_path / "metadata.yml"
    if not meta_path.exists():
        console.print(f"[red]No metadata.yml found in {challenge_dir}[/red]")
        sys.exit(1)

    meta = ChallengeMeta.from_yaml(meta_path)
    console.print(f"[bold]Challenge:[/bold] {meta.name} ({meta.category}, {meta.value} pts)")

    ctfd = (
        create_platform_client(
            platform_detection,
            platform_auth if platform_auth is not None else {"token": settings.ctfd_token, "username": settings.ctfd_user, "password": settings.ctfd_pass},
        )
        if platform_detection and platform_detection.supported
        else CTFdClient(
            base_url=settings.ctfd_url,
            token=settings.ctfd_token,
            username=settings.ctfd_user,
            password=settings.ctfd_pass,
        )
    )
    cost_tracker = CostTracker()

    swarm = ChallengeSwarm(
        challenge_dir=str(challenge_path),
        meta=meta,
        ctfd=ctfd,
        cost_tracker=cost_tracker,
        settings=settings,
        model_specs=model_specs,
        no_submit=no_submit,
    )

    try:
        if platform_detection and not no_submit:
            try:
                validate_challenge_stubs(await ctfd.fetch_challenge_stubs())
            except Exception as exc:
                raise click.ClickException(f"Could not authenticate to {platform_detection.display_name}: {exc}") from exc
        result = await swarm.run()
        from backend.solver_base import FLAG_FOUND
        if result and result.status == FLAG_FOUND:
            console.print(f"\n[bold green]FLAG FOUND:[/bold green] {result.flag}")
        else:
            console.print("\n[bold red]No flag found.[/bold red]")

        console.print("\n[bold]Cost Summary:[/bold]")
        for agent_name in cost_tracker.by_agent:
            console.print(f"  {agent_name}: {cost_tracker.format_usage(agent_name)}")
        console.print(f"  [bold]Total: ${cost_tracker.total_cost_usd:.2f}[/bold]")
    finally:
        await ctfd.close()


async def _run_coordinator(
    settings: Settings,
    model_specs: list[str],
    challenges_dir: str,
    no_submit: bool,
    coordinator_model: str | None,
    coordinator_backend: str,
    max_challenges: int,
    msg_port: int = 0,
    platform_detection: PlatformDetection | None = None,
    platform_auth: dict[str, str] | None = None,
) -> None:
    """Run the full coordinator (continuous until Ctrl+C)."""
    from backend.sandbox import cleanup_orphan_containers, configure_semaphore

    max_containers = max_challenges * len(model_specs)
    configure_semaphore(max_containers)
    await cleanup_orphan_containers(protect_running=True)
    console.print(f"[bold]Starting coordinator ({coordinator_backend}, Ctrl+C to stop)...[/bold]\n")

    if platform_detection is None or not platform_detection.supported:
        raise click.ClickException("A supported competition platform must be detected before starting the coordinator.")
    platform_client = create_platform_client(
        platform_detection,
        platform_auth if platform_auth is not None else {"token": settings.ctfd_token, "username": settings.ctfd_user, "password": settings.ctfd_pass},
    )
    try:
        visible = await platform_client.fetch_challenge_stubs()
        validate_challenge_stubs(visible)
    except Exception as exc:
        await platform_client.close()
        raise click.ClickException(
            f"Could not connect to {platform_detection.display_name}; the coordinator was not started: {exc}"
        ) from exc
    console.print(f"  {platform_detection.display_name}: {len(visible)} visible challenges")

    try:
        if coordinator_backend == "codex":
            from backend.agents.codex_coordinator import run_codex_coordinator
            results = await run_codex_coordinator(
                settings=settings,
                model_specs=model_specs,
                challenges_root=challenges_dir,
                no_submit=no_submit,
                coordinator_model=coordinator_model,
                msg_port=msg_port,
                platform_client=platform_client,
            )
        else:
            from backend.agents.claude_coordinator import run_claude_coordinator
            results = await run_claude_coordinator(
                settings=settings,
                model_specs=model_specs,
                challenges_root=challenges_dir,
                no_submit=no_submit,
                coordinator_model=coordinator_model,
                msg_port=msg_port,
                platform_client=platform_client,
            )
    except Exception:
        await platform_client.close()
        raise

    console.print("\n[bold]Final Results:[/bold]")
    for challenge, data in results.get("results", {}).items():
        console.print(f"  {challenge}: {data.get('flag', 'no flag')}")
    console.print(f"\n[bold]Total cost: ${results.get('total_cost_usd', 0):.2f}[/bold]")


@click.command()
@click.argument("message")
@click.option("--port", default=9400, type=int, help="Coordinator message port")
@click.option("--host", default="127.0.0.1", help="Coordinator host")
def msg(message: str, port: int, host: str) -> None:
    """Send a message to the running coordinator."""
    import json
    import urllib.request

    body = json.dumps({"message": message}).encode()
    req = urllib.request.Request(
        f"http://{host}:{port}/msg",
        data=body,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=5) as resp:
            data = json.loads(resp.read())
            console.print(f"[green]Sent:[/green] {data.get('queued', message[:200])}")
    except Exception as e:
        console.print(f"[red]Failed:[/red] {e}")
        console.print("Is the coordinator running?")
        sys.exit(1)


if __name__ == "__main__":
    main()
