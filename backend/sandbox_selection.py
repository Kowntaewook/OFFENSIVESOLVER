"""Automatic sandbox image selection for challenge solvers.

The operator normally selects ``auto``.  Selection is intentionally based on
local challenge evidence and locally available Docker images only; it never
downloads or executes a new image while a challenge is running.
"""

from __future__ import annotations

import platform
from dataclasses import dataclass
from pathlib import Path
from typing import Any


BASE_IMAGE = "fuckingoffensive-sandbox"
QEMU_IMAGE = "fuckingoffensive-sandbox-qemu"
GHIDRA_IMAGE = "fuckingoffensive-sandbox-ghidra"
GHIDRA_QEMU_IMAGE = "fuckingoffensive-sandbox-ghidra-qemu"


@dataclass(frozen=True)
class SandboxSelection:
    requested: str
    image: str
    reason: str
    needs_ghidra: bool
    needs_qemu: bool
    host_arch: str
    available_images: tuple[str, ...]
    binary_architectures: tuple[str, ...] = ()
    image_id: str = ""
    image_architecture: str = ""


def _normalise_arch(value: str) -> str:
    value = (value or "").lower().replace("-", "_")
    if value in {"aarch64", "arm64"}:
        return "arm64"
    if value in {"x86_64", "amd64"}:
        return "amd64"
    if value in {"i386", "i686", "x86"}:
        return "x86"
    return value or "unknown"


def _is_reverse_category(category: str) -> bool:
    value = (category or "").lower()
    return any(token in value for token in ("reverse", "reversing", "binary", "pwn", "exploitation"))


def _binary_architectures(challenge_dir: str) -> set[str]:
    """Detect native binary formats/architectures without executing files."""
    dist = Path(challenge_dir) / "distfiles"
    if not dist.is_dir():
        return set()
    detected: set[str] = set()
    try:
        files = (item for item in dist.iterdir() if item.is_file())
        for item in files:
            try:
                with item.open("rb") as handle:
                    head = handle.read(64)
            except OSError:
                continue
            if head[:2] == b"MZ":
                detected.add("pe")
                continue
            if head[:4] != b"\x7fELF" or len(head) < 20:
                if head[:4] in {
                    b"\xfe\xed\xfa\xce", b"\xfe\xed\xfa\xcf",
                    b"\xce\xfa\xed\xfe", b"\xcf\xfa\xed\xfe",
                }:
                    detected.add("mach-o")
                continue
            # e_machine is a 16-bit field at offset 18.  ELF files encountered
            # in this project are overwhelmingly little-endian, but honour the
            # data encoding marker so malformed inputs are not misclassified.
            endian = "little" if head[5] == 1 else "big" if head[5] == 2 else ""
            if not endian:
                detected.add("unknown-elf")
                continue
            machine = int.from_bytes(head[18:20], endian)
            elf_class = head[4]
            if machine == 62 and elf_class == 2:
                detected.add("x86_64")
            elif machine == 3:
                detected.add("i386")
            elif machine == 183:
                detected.add("aarch64")
            elif machine == 243:
                detected.add("riscv")
            else:
                detected.add(f"elf-machine-{machine}")
    except OSError:
        return set()
    return detected


async def _image_tags(docker: Any) -> set[str]:
    images = await docker.images.list()
    tags: set[str] = set()
    for image in images:
        for tag in image.get("RepoTags") or []:
            if tag and tag != "<none>:<none>":
                tags.add(tag)
    return tags


def _image_available(images: set[str], reference: str) -> bool:
    """Match an unqualified local image name against tag or digest refs."""
    if reference in images or f"{reference}:latest" in images:
        return True
    return any(tag.startswith((f"{reference}:", f"{reference}@")) for tag in images)


async def _image_has_capability(
    docker: Any,
    images: set[str],
    reference: str,
    capability: str,
    host_arch: str = "",
) -> bool:
    """Require a build-time capability label for specialised images."""
    if not _image_available(images, reference):
        return False
    if capability not in {"ghidra", "qemu"}:
        return True
    refs = [tag for tag in images if tag.startswith((f"{reference}:", f"{reference}@"))]
    try:
        info = await docker.images.inspect(refs[0] if refs else reference)
    except Exception:
        return False
    image_os = str(info.get("Os", "linux")).lower()
    image_arch = _normalise_arch(str(info.get("Architecture", "")))
    # A specialised image contains native Ghidra components. Do not select a
    # locally tagged image built for a different Docker daemon architecture.
    # Keep unknown metadata compatible with older Docker mocks/registries.
    host_arch = _normalise_arch(host_arch)
    if image_os not in {"", "linux"}:
        return False
    if host_arch in {"arm64", "amd64"} and image_arch in {"arm64", "amd64"} and image_arch != host_arch:
        return False
    labels = (info.get("Config") or {}).get("Labels") or {}
    # Legacy QEMU overlay images predate capability labels; their name is the
    # compatibility contract, but the platform check above still applies.
    if capability == "qemu" and reference == QEMU_IMAGE:
        return True
    return str(labels.get(f"org.offensivesolver.capability.{capability}", "")).lower() == "true"


async def select_sandbox_image(
    docker: Any,
    requested: str,
    challenge_dir: str,
    category: str = "",
    daemon_arch: str = "",
) -> SandboxSelection:
    """Resolve ``auto`` to a locally available image.

    Manual image names are returned unchanged.  Auto mode prefers the most
    capable local image, but falls back to a less specialised image instead of
    silently attempting a Docker pull during a live solve.
    """
    requested = (requested or BASE_IMAGE).strip()
    if requested != "auto":
        return SandboxSelection(
            requested=requested,
            image=requested,
            reason="manual image override",
            needs_ghidra=False,
            needs_qemu=False,
            host_arch=_normalise_arch(daemon_arch or platform.machine()),
            available_images=(),
        )

    available = await _image_tags(docker)
    available_short = {tag.rsplit("@", 1)[0] for tag in available}
    arch = _normalise_arch(daemon_arch or platform.machine())
    binary_arches = _binary_architectures(challenge_dir)
    binary = bool(binary_arches)
    needs_ghidra = _is_reverse_category(category) or binary
    # The shipped run-x86 wrapper only guarantees x86-64 user-mode emulation.
    # Do not pretend it supports i386, RISC-V, or arbitrary foreign formats.
    needs_qemu = arch == "arm64" and "x86_64" in binary_arches

    has_ghidra_qemu = (
        await _image_has_capability(docker, available_short, GHIDRA_QEMU_IMAGE, "ghidra", arch)
        and await _image_has_capability(docker, available_short, GHIDRA_QEMU_IMAGE, "qemu", arch)
    )
    has_ghidra = await _image_has_capability(docker, available_short, GHIDRA_IMAGE, "ghidra", arch)

    if needs_ghidra and needs_qemu and has_ghidra_qemu:
        image = GHIDRA_QEMU_IMAGE
        reason = "Reverse/binary evidence on ARM64; Ghidra+QEMU image available"
    # The base Dockerfile already contains qemu-user-static and the amd64
    # runtime overlay on ARM64, so a validated Ghidra image inherits QEMU too.
    elif needs_ghidra and has_ghidra:
        image = GHIDRA_IMAGE
        reason = "Reverse/binary evidence; validated Ghidra image available"
    elif needs_qemu and await _image_has_capability(docker, available_short, QEMU_IMAGE, "qemu", arch):
        image = QEMU_IMAGE
        reason = "x86 binary evidence on ARM64; QEMU image available (Ghidra unavailable)"
    elif _image_available(available_short, BASE_IMAGE):
        image = BASE_IMAGE
        missing = []
        if needs_ghidra:
            missing.append("Ghidra")
        if needs_qemu:
            missing.append("QEMU")
        unsupported = sorted(binary_arches - {"x86_64", "aarch64", "pe", "mach-o"})
        if unsupported:
            missing.append(f"unsupported arch ({', '.join(unsupported)})")
        reason = "Auto fallback to base image" + (f"; unavailable: {', '.join(missing)}" if missing else "")
    else:
        image = BASE_IMAGE
        reason = "No known local image found; using default image name"

    return SandboxSelection(
        requested=requested,
        image=image,
        reason=reason,
        needs_ghidra=needs_ghidra,
        needs_qemu=needs_qemu,
        host_arch=arch,
        available_images=tuple(sorted(available_short)),
        binary_architectures=tuple(sorted(binary_arches)),
    )
