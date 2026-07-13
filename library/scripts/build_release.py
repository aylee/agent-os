#!/usr/bin/env python3
"""Build and verify a fail-closed, Gitless Agent-OS release ZIP."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import stat
import subprocess
import sys
import tempfile
import zipfile
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath

from agent_os_backup import atomic_text, fsync_directory, is_within, sha256, snapshot_file


MANIFEST_BASENAME = "AGENT-OS-RELEASE-MANIFEST.json"
MANIFEST = f"agent-os/{MANIFEST_BASENAME}"
ROOT_FILES = {
    ".gitignore",
    "AGENTS.md",
    "Brewfile",
    "CLAUDE.md",
    "LICENSE",
    "README.md",
    "agent-os.yaml",
}
ROOT_PREFIXES = {
    ".agents",
    ".claude",
    "areas",
    "desk",
    "docs",
    "library",
    "memory",
    "state",
}
FORBIDDEN_PARTS = {
    ".git",
    ".ruff_cache",
    ".pytest_cache",
    ".mypy_cache",
    "__pycache__",
    "scratch",
    "local",
    ".agent-os-local",
}
FORBIDDEN_FILE = re.compile(
    r"(?:^\.env(?:\..*)?$|\.swp$|~$|\.tmp$|\.partial$|\.pem$|\.p12$|"
    r"(?:^|[-_.])(?:secret|credential|password|private[-_]?key)(?:[-_.]|$))",
    re.IGNORECASE,
)
SECRET_CONTENT = (
    re.compile(rb"-----BEGIN [^-\r\n]+ PRIVATE KEY-----"),
    re.compile(rb"\b(?:sk-[A-Za-z0-9_-]{20,}|gh[opusr]_[A-Za-z0-9_]{20,}|xox[baprs]-[A-Za-z0-9-]{20,}|AKIA[0-9A-Z]{16})\b"),
    re.compile(rb"\beyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\b"),
    re.compile(rb"\b\d{3}-\d{2}-\d{4}\b"),
    re.compile(rb"(?i)\b(?:api[_-]?key|access[_-]?token|password|secret)\s*[:=]\s*['\"]?[A-Za-z0-9_./+=-]{16,}"),
)


def member_digest(archive: zipfile.ZipFile, name: str) -> tuple[str, int]:
    digest = hashlib.sha256()
    size = 0
    with archive.open(name) as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
            size += len(chunk)
    return digest.hexdigest(), size


def parse_config(root: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    section: str | None = None
    for raw in (root / "agent-os.yaml").read_text(encoding="utf-8").splitlines():
        if not raw.strip() or raw.lstrip().startswith("#"):
            continue
        if not raw.startswith(" "):
            key, _, value = raw.partition(":")
            value = value.strip().strip("\"'")
            section = None if value else key
            if value:
                if key in values:
                    raise ValueError(f"duplicate release configuration field: {key}")
                values[key] = value
        elif section and raw.startswith("  "):
            key, _, value = raw.strip().partition(":")
            flattened = f"{section}.{key}"
            if flattened in values:
                raise ValueError(f"duplicate release configuration field: {flattened}")
            values[flattened] = value.strip().strip("\"'")
    return values


def validate_release_source(root: Path) -> None:
    config = parse_config(root)
    if config.get("distribution.mode") != "template" or config.get("instance.initialized") != "false":
        raise ValueError("public releases may be built only from an uninitialized template instance")
    if config.get("privacy.portable_transcripts") != "false":
        raise ValueError("public releases require privacy.portable_transcripts: false")


def safe_relative(value: str) -> PurePosixPath:
    path = PurePosixPath(value)
    if path.is_absolute() or not path.parts or ".." in path.parts or "\\" in value:
        raise ValueError(f"unsafe release inventory path: {value}")
    if value != path.as_posix() or "." in path.parts:
        raise ValueError(f"release inventory path is not canonical: {value}")
    if path.as_posix() == MANIFEST_BASENAME:
        raise ValueError("the prior internal release manifest is metadata, not release content")
    if any(part in FORBIDDEN_PARTS for part in path.parts):
        raise ValueError(f"path belongs to a cache, private, or local-only surface: {value}")
    if FORBIDDEN_FILE.search(path.name):
        raise ValueError(f"sensitive or temporary filename is forbidden in releases: {value}")
    if path.as_posix() not in ROOT_FILES and path.parts[0] not in ROOT_PREFIXES:
        raise ValueError(f"path is outside the public release allowlist: {value}")
    return path


def git_inventory(root: Path) -> list[str] | None:
    if not (root / ".git").exists():
        return None
    result = subprocess.run(
        ["git", "ls-files", "--cached", "-z"],
        cwd=root,
        check=False,
        capture_output=True,
    )
    if result.returncode != 0:
        raise ValueError("Git inventory failed; refusing to guess public release contents")
    return [item.decode("utf-8") for item in result.stdout.split(b"\0") if item]


def prior_release_inventory(root: Path) -> list[str] | None:
    path = root / MANIFEST_BASENAME
    if not path.exists():
        return None
    manifest = json.loads(path.read_text(encoding="utf-8"))
    if manifest.get("schema_version") != 1 or not isinstance(manifest.get("files"), list):
        raise ValueError("prior release manifest is invalid")
    return [str(entry["path"]) for entry in manifest["files"]]


def release_files(root: Path) -> list[Path]:
    root = root.resolve()
    names = prior_release_inventory(root)
    if names is None:
        names = git_inventory(root)
    if names is None:
        raise ValueError("Gitless release builds require the manifest from a verified Agent-OS release")
    files: list[Path] = []
    relatives: list[PurePosixPath] = []
    seen: set[str] = set()
    seen_casefolded: dict[str, str] = {}
    for value in names:
        if value == MANIFEST_BASENAME:
            continue
        relative = safe_relative(value)
        normalized = relative.as_posix()
        if normalized in seen:
            raise ValueError(f"duplicate release inventory path: {normalized}")
        folded = normalized.casefold()
        if folded in seen_casefolded and seen_casefolded[folded] != normalized:
            raise ValueError(
                f"release inventory paths collide on a case-insensitive filesystem: "
                f"{seen_casefolded[folded]} and {normalized}"
            )
        seen.add(normalized)
        seen_casefolded[folded] = normalized
        relatives.append(relative)
    for relative in relatives:
        normalized = relative.as_posix()
        path = root / relative
        if not path.exists():
            raise ValueError(f"release inventory path is missing: {normalized}")
        if path.is_symlink() or not path.is_file():
            raise ValueError(f"release inventory must contain regular files only: {normalized}")
        try:
            path.resolve().relative_to(root)
        except ValueError as error:
            raise ValueError(f"release inventory escapes the Agent-OS root: {normalized}") from error
        data = path.read_bytes()
        if any(pattern.search(data) for pattern in SECRET_CONTENT):
            raise ValueError(f"credential-like content detected in release input: {normalized}")
        files.append(path)
    required = {"AGENTS.md", "README.md", "agent-os.yaml"}
    missing = required - seen
    if missing:
        raise ValueError(f"release inventory omits required files: {', '.join(sorted(missing))}")
    return sorted(files, key=lambda path: path.relative_to(root).as_posix())


def run_release_gates(root: Path) -> None:
    commands = [
        [sys.executable, str(root / "library/scripts/agent_os_doctor.py"), "--root", str(root), "--strict"],
        [sys.executable, str(root / "library/scripts/audit_public_hygiene.py"), "--root", str(root)],
        [sys.executable, str(root / "library/scripts/sync_skill_adapters.py"), "--root", str(root), "--check"],
    ]
    for command in commands:
        result = subprocess.run(command, cwd=root, text=True, capture_output=True)
        if result.returncode:
            raise ValueError(f"release gate failed: {' '.join(command[1:2])}\n{result.stdout}{result.stderr}")


def build(root: Path, destination: Path, version: str, *, run_gates: bool = True) -> Path:
    root = root.resolve()
    destination = destination.expanduser().resolve()
    if is_within(destination, root):
        raise ValueError("release destination must be outside the Agent-OS root")
    if not version or any(character not in "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789._-" for character in version):
        raise ValueError("version must be a portable filename component")
    validate_release_source(root)
    if run_gates:
        run_release_gates(root)
    files = release_files(root)
    destination.mkdir(parents=True, exist_ok=True)
    output = destination / f"agent-os-{version}.zip"
    sidecar = output.with_suffix(output.suffix + ".sha256")
    if output.exists() or sidecar.exists():
        raise FileExistsError(output)
    now = datetime.now(timezone.utc).replace(microsecond=0)
    with tempfile.TemporaryDirectory(prefix=".agent-os-release-snapshot-", dir=destination) as snapshot_name:
        snapshot_root = Path(snapshot_name)
        entries: list[dict[str, object]] = []
        for path in files:
            relative = path.relative_to(root)
            metadata = snapshot_file(path, snapshot_root / relative)
            entries.append({"path": relative.as_posix(), "size": metadata["size"], "sha256": metadata["sha256"]})
        manifest = {
            "schema_version": 1,
            "name": "agent-os",
            "version": version,
            "created_at": now.isoformat().replace("+00:00", "Z"),
            "files": entries,
        }
        descriptor, temporary_name = tempfile.mkstemp(prefix=".agent-os-release-", suffix=".zip", dir=destination)
        os.close(descriptor)
        temporary = Path(temporary_name)
        try:
            names = [MANIFEST, *(f"agent-os/{entry['path']}" for entry in entries)]
            if len(names) != len(set(names)):
                raise ValueError("release inventory would create duplicate ZIP members")
            with zipfile.ZipFile(temporary, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
                manifest_info = zipfile.ZipInfo(MANIFEST, date_time=now.timetuple()[:6])
                manifest_info.compress_type = zipfile.ZIP_DEFLATED
                manifest_info.external_attr = (stat.S_IFREG | 0o644) << 16
                archive.writestr(manifest_info, json.dumps(manifest, indent=2, sort_keys=True) + "\n")
                for entry in entries:
                    relative = Path(str(entry["path"]))
                    source = snapshot_root / relative
                    source_mode = stat.S_IMODE(source.stat().st_mode)
                    release_mode = 0o755 if source_mode & 0o111 else 0o644
                    info = zipfile.ZipInfo(f"agent-os/{relative.as_posix()}", date_time=now.timetuple()[:6])
                    info.compress_type = zipfile.ZIP_DEFLATED
                    info.external_attr = (stat.S_IFREG | release_mode) << 16
                    archive.writestr(info, source.read_bytes())
            verify_contents(temporary)
            descriptor = os.open(temporary, os.O_RDONLY)
            try:
                os.fsync(descriptor)
            finally:
                os.close(descriptor)
            os.replace(temporary, output)
            os.chmod(output, 0o644)
            fsync_directory(destination)
        finally:
            temporary.unlink(missing_ok=True)
    atomic_text(sidecar, f"{sha256(output)}  {output.name}\n", mode=0o644)
    return output


def verify_contents(path: Path) -> dict[str, object]:
    with zipfile.ZipFile(path) as archive:
        infos = archive.infolist()
        names = [info.filename for info in infos]
        if len(names) != len(set(names)):
            raise ValueError("release ZIP contains duplicate member names")
        if len(names) != len({name.casefold() for name in names}):
            raise ValueError("release ZIP contains case-insensitive member collisions")
        for info in infos:
            name = info.filename
            parsed = PurePosixPath(name)
            unix_mode = (info.external_attr >> 16) & 0xFFFF
            if parsed.as_posix() != name or parsed.is_absolute() or ".." in parsed.parts or not name.startswith("agent-os/"):
                raise ValueError(f"release ZIP contains unsafe member: {name}")
            if stat.S_ISLNK(unix_mode):
                raise ValueError(f"release ZIP contains a symlink: {name}")
            if unix_mode and not stat.S_ISREG(unix_mode):
                raise ValueError(f"release ZIP contains a non-regular member: {name}")
            if unix_mode and (unix_mode & 0o444) != 0o444:
                raise ValueError(f"release ZIP member is not portable-readable: {name}")
        if MANIFEST not in names:
            raise ValueError("release manifest is missing")
        manifest = json.loads(archive.read(MANIFEST))
        if manifest.get("schema_version") != 1:
            raise ValueError("unsupported release manifest schema")
        files = manifest.get("files", [])
        if not isinstance(files, list):
            raise ValueError("release manifest files must be a list")
        for entry in files:
            if not isinstance(entry, dict):
                raise ValueError("release manifest contains an invalid entry")
            safe_relative(str(entry.get("path", "")))
            if not isinstance(entry.get("size"), int) or int(entry["size"]) < 0:
                raise ValueError("release manifest contains an invalid size")
            if not re.fullmatch(r"[0-9a-f]{64}", str(entry.get("sha256", ""))):
                raise ValueError("release manifest contains an invalid digest")
        declared = {f"agent-os/{entry['path']}": entry for entry in files}
        if len(declared) != len(files):
            raise ValueError("release manifest contains duplicate paths")
        if len(declared) != len({name.casefold() for name in declared}):
            raise ValueError("release manifest contains case-insensitive path collisions")
        if set(declared) != set(names) - {MANIFEST}:
            raise ValueError("release contents differ from manifest")
        for name, entry in declared.items():
            digest, size = member_digest(archive, name)
            if digest != entry["sha256"] or size != entry["size"]:
                raise ValueError(f"release member failed verification: {name}")
    return manifest


def verify(path: Path) -> dict[str, object]:
    path = path.resolve()
    sidecar = path.with_suffix(path.suffix + ".sha256")
    fields = sidecar.read_text(encoding="utf-8").split() if sidecar.exists() else []
    if len(fields) < 2 or fields[1] != path.name or fields[0] != sha256(path):
        raise ValueError("release ZIP checksum is missing or invalid")
    return verify_contents(path)


def main() -> int:
    parser = argparse.ArgumentParser()
    subparsers = parser.add_subparsers(dest="command", required=True)
    build_parser = subparsers.add_parser("build")
    build_parser.add_argument("--root", type=Path, default=Path.cwd())
    build_parser.add_argument("--destination", type=Path, required=True)
    build_parser.add_argument("--version", default="v1.0.0")
    verify_parser = subparsers.add_parser("verify")
    verify_parser.add_argument("archive", type=Path)
    args = parser.parse_args()
    if args.command == "build":
        print(build(args.root, args.destination, args.version))
    else:
        print(json.dumps(verify(args.archive), indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
