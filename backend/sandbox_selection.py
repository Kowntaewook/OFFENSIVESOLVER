"""Automatic sandbox image selection for challenge solvers.

The operator normally selects ``auto``.  Selection is intentionally based on
local challenge evidence and locally available Docker images only; it never
downloads or executes a new image while a challenge is running.
"""

from __future__ import annotations

import io
import os
import platform
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any


BASE_IMAGE = "fuckingoffensive-sandbox"
QEMU_IMAGE = "fuckingoffensive-sandbox-qemu"
GHIDRA_IMAGE = "fuckingoffensive-sandbox-ghidra"
GHIDRA_QEMU_IMAGE = "fuckingoffensive-sandbox-ghidra-qemu"

# Archive inspection is a read-only preflight. It never extracts or executes
# an entry and is deliberately bounded so a zip bomb cannot delay image
# selection.
_MAX_SCAN_FILES = 512
_MAX_SCAN_DEPTH = 3
_MAX_ARCHIVE_DEPTH = 1
_MAX_ARCHIVE_ENTRIES = 256
_MAX_ARCHIVE_BYTES = 16 * 1024 * 1024
_MAX_ARCHIVE_MEMBER_BYTES = 4 * 1024 * 1024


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
    archive_scan_limited: bool = False
    # Capabilities are recorded from the selected image contract, not inferred
    # from a substring in the image name.  In particular, the Ghidra image is
    # not assumed to contain QEMU unless it was built from the QEMU overlay.
    ghidra_available: bool = False
    qemu_available: bool = False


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


def _header_architectures(head: bytes) -> set[str]:
    """Detect native binary formats/architectures from a bounded header."""
    detected: set[str] = set()
    if head[:2] == b"MZ":
        detected.add("pe")
        return detected
    if head[:4] != b"\x7fELF" or len(head) < 20:
        if head[:4] in {
            b"\xfe\xed\xfa\xce", b"\xfe\xed\xfa\xcf",
            b"\xce\xfa\xed\xfe", b"\xcf\xfa\xed\xfe",
        }:
            detected.add("mach-o")
        return detected
    # e_machine is a 16-bit field at offset 18. Honour the ELF encoding
    # marker so malformed inputs are not misclassified.
    endian = "little" if head[5] == 1 else "big" if head[5] == 2 else ""
    if not endian:
        detected.add("unknown-elf")
        return detected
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
    return detected


class _ArchiveBudget:
    def __init__(self) -> None:
        self.entries = 0
        self.bytes_read = 0
        self.limited = False

    def reserve(self, size: int, compressed_size: int = 0) -> bool:
        if self.entries >= _MAX_ARCHIVE_ENTRIES:
            self.limited = True
            return False
        self.entries += 1
        if size < 0 or size > _MAX_ARCHIVE_MEMBER_BYTES:
            self.limited = True
            return False
        # A very high compression ratio is a useful cheap zip-bomb signal.
        if compressed_size == 0 and size:
            self.limited = True
            return False
        if compressed_size and size > compressed_size * 200:
            self.limited = True
            return False
        if self.bytes_read + size > _MAX_ARCHIVE_BYTES:
            self.limited = True
            return False
        self.bytes_read += size
        return True


def _scan_zip_blob(blob: bytes, depth: int, budget: _ArchiveBudget, detected: set[str]) -> None:
    if depth > _MAX_ARCHIVE_DEPTH or len(blob) > _MAX_ARCHIVE_MEMBER_BYTES:
        budget.limited = True
        return
    try:
        with zipfile.ZipFile(io.BytesIO(blob)) as archive:
            _scan_zip_entries(archive, depth, budget, detected)
    except (OSError, ValueError, NotImplementedError, zipfile.BadZipFile):
        budget.limited = True


def _scan_zip_entries(archive: zipfile.ZipFile, depth: int, budget: _ArchiveBudget, detected: set[str]) -> None:
    try:
        infos = archive.infolist()
    except (OSError, ValueError, NotImplementedError, zipfile.BadZipFile):
        budget.limited = True
        return
    for info in infos:
        if info.is_dir() or info.filename.endswith("/"):
            continue
        # ZIP external attributes can mark symlinks. Never follow one.
        if ((info.external_attr >> 16) & 0o170000) == 0o120000:
            continue
        if not budget.reserve(info.file_size, info.compress_size):
            continue
        try:
            with archive.open(info, "r") as member:
                head = member.read(64)
                detected.update(_header_architectures(head))
                if depth >= _MAX_ARCHIVE_DEPTH or not (
                    head.startswith(b"PK") or info.filename.lower().endswith(".zip")
                ):
                    continue
                payload = head + member.read(info.file_size - len(head))
                if len(payload) == info.file_size:
                    _scan_zip_blob(payload, depth + 1, budget, detected)
        except (OSError, EOFError, RuntimeError, ValueError, NotImplementedError, zipfile.BadZipFile):
            budget.limited = True


def _scan_zip_path(path: Path, budget: _ArchiveBudget, detected: set[str]) -> None:
    try:
        with zipfile.ZipFile(path) as archive:
            _scan_zip_entries(archive, 0, budget, detected)
    except (OSError, ValueError, NotImplementedError, zipfile.BadZipFile):
        budget.limited = True


def _binary_scan(challenge_dir: str) -> tuple[set[str], bool]:
    """Detect binaries in bounded nested directories and ZIP members."""
    dist = Path(challenge_dir) / "distfiles"
    if not dist.is_dir():
        return set(), False
    detected: set[str] = set()
    budget = _ArchiveBudget()
    scanned_files = 0
    try:
        for root, dirs, files in os.walk(dist, followlinks=False):
            depth = len(Path(root).relative_to(dist).parts)
            if depth >= _MAX_SCAN_DEPTH:
                dirs[:] = []
            else:
                dirs[:] = [name for name in dirs if not (Path(root) / name).is_symlink()]
            for filename in files:
                if scanned_files >= _MAX_SCAN_FILES:
                    budget.limited = True
                    break
                item = Path(root) / filename
                if item.is_symlink() or not item.is_file():
                    continue
                scanned_files += 1
                try:
                    with item.open("rb") as handle:
                        head = handle.read(64)
                    detected.update(_header_architectures(head))
                    if head.startswith(b"PK") or item.suffix.lower() == ".zip":
                        _scan_zip_path(item, budget, detected)
                except OSError:
                    continue
            if scanned_files >= _MAX_SCAN_FILES:
                break
    except OSError:
        return detected, budget.limited
    return detected, budget.limited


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
            ghidra_available="ghidra" in requested.casefold(),
            qemu_available="qemu" in requested.casefold(),
        )

    available = await _image_tags(docker)
    available_short = {tag.rsplit("@", 1)[0] for tag in available}
    arch = _normalise_arch(daemon_arch or platform.machine())
    binary_arches, archive_scan_limited = _binary_scan(challenge_dir)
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
    elif needs_qemu and await _image_has_capability(docker, available_short, QEMU_IMAGE, "qemu", arch):
        # A plain Ghidra image is deliberately not selected here.  The
        # current Ghidra Dockerfile is based on a tag that may predate the
        # QEMU package, so treating inheritance as a runtime guarantee caused
        # x86-64 challenges to start in a container without run-x86.
        image = QEMU_IMAGE
        reason = "x86 binary evidence on ARM64; QEMU image available (Ghidra unavailable)"
    elif needs_ghidra and has_ghidra and not needs_qemu:
        image = GHIDRA_IMAGE
        reason = (
            "Reverse/binary evidence; validated Ghidra image available"
            + ("; QEMU unavailable" if needs_qemu else "")
        )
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
    if archive_scan_limited:
        reason += "; archive preflight bounded or malformed"

    return SandboxSelection(
        requested=requested,
        image=image,
        reason=reason,
        needs_ghidra=needs_ghidra,
        needs_qemu=needs_qemu,
        host_arch=arch,
        available_images=tuple(sorted(available_short)),
        binary_architectures=tuple(sorted(binary_arches)),
        archive_scan_limited=archive_scan_limited,
        ghidra_available=image in {GHIDRA_IMAGE, GHIDRA_QEMU_IMAGE},
        qemu_available=image in {QEMU_IMAGE, GHIDRA_QEMU_IMAGE},
    )
