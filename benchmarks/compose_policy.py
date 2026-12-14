"""Static safety policy for local-only service Compose fixtures."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml


class ComposePolicyError(ValueError):
    """Raised when a service fixture violates the offline Compose contract."""


_FORBIDDEN_SERVICE_KEYS = {
    "privileged",
    "network_mode",
    "pid",
    "ipc",
    "devices",
    "cap_add",
    "dockerfile",
    "container_name",
    "env_file",
    "secrets",
    "configs",
}


def _under_root(path: Path, root: Path) -> bool:
    try:
        path.resolve().relative_to(root.resolve())
        return True
    except ValueError:
        return False


def _check_ports(service_name: str, ports: Any) -> None:
    if ports is None:
        return
    if not isinstance(ports, list):
        raise ComposePolicyError(f"service {service_name!r} ports must be a list")
    for entry in ports:
        if isinstance(entry, str):
            fields = entry.split(":")
            if len(fields) == 2:
                raise ComposePolicyError(
                    f"service {service_name!r} must bind published ports to 127.0.0.1"
                )
            if len(fields) == 3 and fields[0] not in {"127.0.0.1", "localhost"}:
                raise ComposePolicyError(
                    f"service {service_name!r} has a non-loopback published port"
                )
        elif isinstance(entry, dict):
            if entry.get("host_ip") not in {"127.0.0.1", "localhost"}:
                raise ComposePolicyError(
                    f"service {service_name!r} must bind published ports to loopback"
                )
        else:
            raise ComposePolicyError(f"service {service_name!r} has an invalid port mapping")


def _check_volumes(service_name: str, volumes: Any) -> None:
    if volumes is None:
        return
    if not isinstance(volumes, list):
        raise ComposePolicyError(f"service {service_name!r} volumes must be a list")
    for entry in volumes:
        if isinstance(entry, str):
            source = entry.split(":", 1)[0]
            if source.startswith(("/", "./", "../", "~")):
                raise ComposePolicyError(f"service {service_name!r} has a host bind volume")
        elif isinstance(entry, dict):
            if str(entry.get("type", "volume")) != "volume":
                raise ComposePolicyError(f"service {service_name!r} has a non-named volume")
        else:
            raise ComposePolicyError(f"service {service_name!r} has an invalid volume")


def validate_compose_file(compose_file: str | Path, fixture_root: str | Path | None = None) -> dict[str, Any]:
    """Validate a prebuilt, loopback-only Compose fixture without executing it."""
    path = Path(compose_file).resolve()
    root = Path(fixture_root).resolve() if fixture_root is not None else path.parent
    if not _under_root(path, root) or not path.is_file():
        raise ComposePolicyError("compose file must be a regular file inside the fixture root")
    try:
        document = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    except (OSError, UnicodeDecodeError, yaml.YAMLError) as exc:
        raise ComposePolicyError(f"could not read compose file: {exc}") from exc
    if not isinstance(document, dict) or not isinstance(document.get("services"), dict) or not document["services"]:
        raise ComposePolicyError("compose file must declare at least one service")
    top_networks = document.get("networks") or {}
    if not isinstance(top_networks, dict) or not top_networks:
        raise ComposePolicyError("compose fixture must define an internal network")
    for name, config in top_networks.items():
        if not isinstance(config, dict) or config.get("external"):
            raise ComposePolicyError(f"compose file uses an external or invalid network {name!r}")
        if config.get("internal") is not True:
            raise ComposePolicyError(f"compose network {name!r} must set internal: true")
    internal_networks = set(top_networks)
    for name, service in document["services"].items():
        if not isinstance(service, dict):
            raise ComposePolicyError(f"service {name!r} must be an object")
        forbidden = sorted(key for key in _FORBIDDEN_SERVICE_KEYS if key in service)
        if forbidden:
            raise ComposePolicyError(f"service {name!r} uses forbidden keys: {', '.join(forbidden)}")
        if "build" in service:
            raise ComposePolicyError(f"service {name!r} must use a prebuilt local image")
        if not service.get("image"):
            raise ComposePolicyError(f"service {name!r} must declare a prebuilt image")
        _check_ports(str(name), service.get("ports"))
        _check_volumes(str(name), service.get("volumes"))
        networks = service.get("networks")
        if networks is None:
            raise ComposePolicyError(f"service {name!r} must attach to an internal network explicitly")
        if isinstance(networks, dict):
            network_names = set(networks)
            for net_name, config in networks.items():
                if net_name not in internal_networks:
                    raise ComposePolicyError(f"service {name!r} uses an undeclared network {net_name!r}")
                if isinstance(config, dict) and config.get("external"):
                    raise ComposePolicyError(f"service {name!r} uses external network {net_name!r}")
        elif isinstance(networks, list):
            network_names = set(str(item) for item in networks)
            if not all(name in internal_networks for name in network_names):
                raise ComposePolicyError(f"service {name!r} uses an undeclared network")
        else:
            raise ComposePolicyError(f"service {name!r} networks must be a list or mapping")
        if not network_names:
            raise ComposePolicyError(f"service {name!r} must attach to an internal network")
    return {
        "compose_file": str(path),
        "services": sorted(str(name) for name in document["services"]),
        "loopback_only": True,
        "prebuilt_images_only": True,
    }
