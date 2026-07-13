#!/usr/bin/env python3
"""Create, verify, and restore checksummed Agent-OS portable backups."""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
import re
import stat
import tarfile
import tempfile
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath
from uuid import uuid4


EXCLUDED_PARTS = {".git", "__pycache__", ".pytest_cache", ".mypy_cache", ".ruff_cache", ".DS_Store"}
EXCLUDED_ROOTS = {"scratch"}
MANIFEST_NAME = "AGENT-OS-BACKUP-MANIFEST.json"
SENSITIVE_FILE = re.compile(
    r"(?:^\.env(?:\..*)?$|\.swp$|~$|\.tmp$|\.partial$|\.pem$|\.p12$|"
    r"(?:^|[-_.])(?:secret|credential|password|private[-_]?key)(?:[-_.]|$))",
    re.IGNORECASE,
)
SENSITIVE_CONTENT = (
    re.compile(rb"-----BEGIN [^-\r\n]+ PRIVATE KEY-----"),
    re.compile(rb"\b(?:sk-[A-Za-z0-9_-]{20,}|gh[opusr]_[A-Za-z0-9_]{20,}|xox[baprs]-[A-Za-z0-9-]{20,}|AKIA[0-9A-Z]{16})\b"),
    re.compile(rb"\beyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\b"),
    re.compile(rb"\b\d{3}-\d{2}-\d{4}\b"),
    re.compile(rb"(?i)\b(?:api[_-]?key|access[_-]?token|password|secret)\s*[:=]\s*['\"]?[A-Za-z0-9_./+=-]{16,}"),
    re.compile(rb"(?:/Users/[A-Za-z0-9._-]+/|[A-Za-z]:[\\/]Users[\\/][^\\/\r\n]+[\\/])"),
    re.compile(rb"(?i)https?://[^\s\"']*[?&](?:token|key|secret|password)="),
)


def fsync_directory(path: Path) -> None:
    try:
        descriptor = os.open(path, os.O_RDONLY)
    except OSError:
        return
    try:
        try:
            os.fsync(descriptor)
        except OSError:
            pass
    finally:
        os.close(descriptor)


def atomic_text(path: Path, content: str, mode: int = 0o600) -> None:
    descriptor, name = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    temporary = Path(name)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
        os.chmod(temporary, mode)
        os.replace(temporary, path)
        fsync_directory(path.parent)
    finally:
        temporary.unlink(missing_ok=True)


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def is_within(child: Path, parent: Path) -> bool:
    try:
        child.resolve().relative_to(parent.resolve())
        return True
    except ValueError:
        return False


def portable_files(root: Path) -> list[Path]:
    files: list[Path] = []
    casefolded: dict[str, str] = {}
    for path in root.rglob("*"):
        relative = path.relative_to(root)
        if not relative.parts:
            continue
        if ".git" in relative.parts:
            continue
        if path.is_symlink():
            raise ValueError(f"portable backups do not follow symlinks: {relative}")
        if relative.parts[0] in EXCLUDED_ROOTS or any(part in EXCLUDED_PARTS for part in relative.parts):
            continue
        if path.is_file():
            normalized = relative.as_posix()
            folded = normalized.casefold()
            if folded in casefolded and casefolded[folded] != normalized:
                raise ValueError(
                    f"portable backup paths collide on a case-insensitive filesystem: "
                    f"{casefolded[folded]} and {normalized}"
                )
            casefolded[folded] = normalized
            reason = sensitive_portable_reason(relative, None)
            if reason:
                raise ValueError(f"refusing sensitive portable backup input {normalized}: {reason}")
            files.append(path)
    return sorted(files, key=lambda path: path.relative_to(root).as_posix())


def sensitive_portable_reason(relative: Path | PurePosixPath, data: bytes | None) -> str | None:
    """Return why a portable file is unsafe, without guessing how to redact it."""

    posix = PurePosixPath(relative.as_posix())
    if SENSITIVE_FILE.search(posix.name):
        return "sensitive filename"
    folded_parts = tuple(part.casefold() for part in posix.parts)
    if folded_parts[:2] == ("memory", "sessions") or "transcripts" in folded_parts:
        return "raw session/transcript paths belong in external local state"
    if data is not None and any(pattern.search(data) for pattern in SENSITIVE_CONTENT):
        return "credential-like or machine-local content"
    return None


def portable_transcripts_disabled(root: Path) -> bool:
    config = root / "agent-os.yaml"
    if not config.is_file() or config.is_symlink():
        return False
    section: str | None = None
    values: list[str] = []
    for raw in config.read_text(encoding="utf-8").splitlines():
        if raw and not raw.startswith(" "):
            key, _, value = raw.partition(":")
            section = key if not value.strip() else None
            continue
        if section == "privacy" and raw.startswith("  "):
            key, _, value = raw.strip().partition(":")
            if key == "portable_transcripts":
                values.append(value.strip().strip("\"'"))
    return values == ["false"]


def snapshot_file(source: Path, destination: Path) -> dict[str, object]:
    """Copy one exact byte snapshot and return metadata for those bytes."""

    destination.parent.mkdir(parents=True, exist_ok=True)
    digest = hashlib.sha256()
    size = 0
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)
    descriptor = os.open(source, flags)
    with os.fdopen(descriptor, "rb") as incoming:
        source_stat = os.fstat(incoming.fileno())
        if not stat.S_ISREG(source_stat.st_mode):
            raise ValueError(f"snapshot source is not a regular file: {source}")
        with destination.open("xb") as outgoing:
            for chunk in iter(lambda: incoming.read(1024 * 1024), b""):
                outgoing.write(chunk)
                digest.update(chunk)
                size += len(chunk)
            outgoing.flush()
            os.fsync(outgoing.fileno())
        final_stat = os.fstat(incoming.fileno())
    path_stat = source.stat(follow_symlinks=False)
    stable_fields = ("st_dev", "st_ino", "st_size", "st_mtime_ns", "st_mode")
    if any(getattr(source_stat, field) != getattr(final_stat, field) for field in stable_fields):
        destination.unlink(missing_ok=True)
        raise ValueError(f"source changed while it was being snapshotted: {source}")
    if any(getattr(source_stat, field) != getattr(path_stat, field) for field in stable_fields):
        destination.unlink(missing_ok=True)
        raise ValueError(f"source was replaced while it was being snapshotted: {source}")
    if size != source_stat.st_size:
        destination.unlink(missing_ok=True)
        raise ValueError(f"source size changed while it was being snapshotted: {source}")
    mode = stat.S_IMODE(source_stat.st_mode) & 0o777
    os.chmod(destination, mode)
    os.utime(destination, ns=(source_stat.st_atime_ns, source_stat.st_mtime_ns))
    return {
        "size": size,
        "sha256": digest.hexdigest(),
        "mode": mode,
        "mtime_ns": source_stat.st_mtime_ns,
    }


def create(root: Path, destination: Path) -> Path:
    root = root.resolve()
    destination = destination.expanduser().resolve()
    if is_within(destination, root):
        raise ValueError("backup destination must be outside the portable Agent-OS root")
    if not portable_transcripts_disabled(root):
        raise ValueError("portable backups require privacy.portable_transcripts: false")
    destination.mkdir(parents=True, exist_ok=True)
    now = datetime.now(timezone.utc).replace(microsecond=0)
    backup_id = str(uuid4())
    archive = destination / f"agent-os-backup-{now.strftime('%Y%m%dT%H%M%SZ')}-{backup_id[:8]}.tar.gz"
    files = portable_files(root)
    with tempfile.TemporaryDirectory(prefix=".agent-os-backup-snapshot-", dir=destination) as snapshot_name:
        snapshot_root = Path(snapshot_name)
        entries: list[dict[str, object]] = []
        for path in files:
            relative = path.relative_to(root)
            metadata = snapshot_file(path, snapshot_root / relative)
            reason = sensitive_portable_reason(relative, (snapshot_root / relative).read_bytes())
            if reason:
                raise ValueError(f"refusing sensitive portable backup input {relative.as_posix()}: {reason}")
            entries.append({"path": relative.as_posix(), **metadata})
        manifest = {
            "schema_version": 1,
            "backup_id": backup_id,
            "created_at": now.isoformat().replace("+00:00", "Z"),
            "source_instance": read_instance_id(root),
            "files": entries,
        }
        with tempfile.NamedTemporaryFile(dir=destination, suffix=".tar.gz", delete=False) as temporary:
            temp_path = Path(temporary.name)
        try:
            with tarfile.open(temp_path, "w:gz") as tar:
                data = json.dumps(manifest, indent=2, sort_keys=True).encode("utf-8") + b"\n"
                info = tarfile.TarInfo(MANIFEST_NAME)
                info.size = len(data)
                info.mtime = int(now.timestamp())
                info.mode = 0o600
                tar.addfile(info, io.BytesIO(data))
                for entry in entries:
                    relative = Path(str(entry["path"]))
                    tar.add(snapshot_root / relative, arcname=relative.as_posix(), recursive=False)
            verify_contents(temp_path)
            os.replace(temp_path, archive)
            fsync_directory(destination)
        finally:
            temp_path.unlink(missing_ok=True)
    checksum = archive.with_suffix(archive.suffix + ".sha256")
    atomic_text(checksum, f"{sha256(archive)}  {archive.name}\n")
    return archive


def read_instance_id(root: Path) -> str | None:
    config = root / "agent-os.yaml"
    if not config.exists():
        return None
    in_instance = False
    for line in config.read_text(encoding="utf-8").splitlines():
        if line == "instance:":
            in_instance = True
            continue
        if in_instance and line and not line.startswith("  "):
            in_instance = False
        if in_instance and line.lstrip().startswith("id:"):
            return line.split(":", 1)[1].strip().strip('"\'')
    return None


def safe_member(name: str) -> bool:
    path = PurePosixPath(name)
    return bool(path.parts) and path.as_posix() == name and not path.is_absolute() and ".." not in path.parts and "\\" not in name


def read_manifest(archive: Path) -> tuple[dict[str, object], dict[str, tarfile.TarInfo]]:
    with tarfile.open(archive, "r:gz") as tar:
        member_list = tar.getmembers()
        members = {member.name: member for member in member_list}
        if len(members) != len(member_list):
            raise ValueError("archive contains duplicate member names")
        folded_names = [member.name.casefold() for member in member_list]
        if len(folded_names) != len(set(folded_names)):
            raise ValueError("archive contains case-insensitive member collisions")
        if any(not safe_member(name) for name in members):
            raise ValueError("archive contains an unsafe path")
        if any(not member.isfile() for member in members.values()):
            raise ValueError("archive contains a non-regular member")
        member = members.get(MANIFEST_NAME)
        if not member:
            raise ValueError("backup manifest is missing")
        handle = tar.extractfile(member)
        if handle is None:
            raise ValueError("backup manifest is unreadable")
        manifest = json.load(handle)
    return manifest, members


def verify_contents(archive: Path) -> dict[str, object]:
    manifest, members = read_manifest(archive)
    if manifest.get("schema_version") != 1:
        raise ValueError("unsupported backup manifest schema")
    entries = manifest.get("files", [])
    if not isinstance(entries, list):
        raise ValueError("backup manifest files must be a list")
    declared: dict[str, dict[str, object]] = {}
    declared_casefolded: set[str] = set()
    for entry in entries:
        if not isinstance(entry, dict) or not isinstance(entry.get("path"), str) or not safe_member(str(entry["path"])):
            raise ValueError("backup manifest contains an unsafe file entry")
        if not isinstance(entry.get("size"), int) or int(entry["size"]) < 0:
            raise ValueError("backup manifest contains an invalid size")
        if not re.fullmatch(r"[0-9a-f]{64}", str(entry.get("sha256", ""))):
            raise ValueError("backup manifest contains an invalid digest")
        if not isinstance(entry.get("mode"), int) or not 0 <= int(entry["mode"]) <= 0o777:
            raise ValueError("backup manifest contains an invalid mode")
        if not isinstance(entry.get("mtime_ns"), int) or int(entry["mtime_ns"]) < 0:
            raise ValueError("backup manifest contains an invalid mtime")
        entry_path = str(entry["path"])
        if entry_path.casefold() in declared_casefolded:
            raise ValueError("backup manifest contains case-insensitive path collisions")
        declared_casefolded.add(entry_path.casefold())
        declared[entry_path] = entry
    if len(declared) != len(entries):
        raise ValueError("backup manifest contains duplicate paths")
    actual_names = set(members) - {MANIFEST_NAME}
    if set(declared) != actual_names:
        raise ValueError("archive contents do not match backup manifest")
    with tarfile.open(archive, "r:gz") as tar:
        for name, entry in declared.items():
            handle = tar.extractfile(members[name])
            if handle is None:
                raise ValueError(f"archive member is unreadable: {name}")
            digest = hashlib.sha256()
            size = 0
            for chunk in iter(lambda: handle.read(1024 * 1024), b""):
                digest.update(chunk)
                size += len(chunk)
            if digest.hexdigest() != entry["sha256"] or size != entry["size"]:
                raise ValueError(f"archive member failed verification: {name}")
    return manifest


def verify(archive: Path) -> dict[str, object]:
    archive = archive.resolve()
    sidecar = archive.with_suffix(archive.suffix + ".sha256")
    if not sidecar.exists():
        raise ValueError("checksum sidecar is missing")
    fields = sidecar.read_text(encoding="utf-8").split()
    if len(fields) < 2 or fields[1] != archive.name:
        raise ValueError("checksum sidecar is malformed")
    expected = fields[0]
    actual = sha256(archive)
    if actual != expected:
        raise ValueError("archive checksum does not match sidecar")
    return verify_contents(archive)


def restore(archive: Path, destination: Path) -> dict[str, object]:
    archive = archive.resolve()
    requested_destination = destination.expanduser().absolute()
    if requested_destination.is_symlink():
        raise ValueError("restore destination may not be a symlink")
    destination = requested_destination.resolve()
    if destination.exists() and (not destination.is_dir() or any(destination.iterdir())):
        raise ValueError("restore destination must be an empty directory or not exist")
    manifest = verify(archive)
    destination.parent.mkdir(parents=True, exist_ok=True)
    staging = Path(tempfile.mkdtemp(prefix=f".{destination.name}.restore-", dir=destination.parent))
    entries = {str(entry["path"]): entry for entry in manifest["files"]}
    try:
        with tarfile.open(archive, "r:gz") as tar:
            for member in tar.getmembers():
                if member.name == MANIFEST_NAME:
                    continue
                target = staging / member.name
                if not is_within(target, staging):
                    raise ValueError(f"unsafe restore target: {member.name}")
                target.parent.mkdir(parents=True, exist_ok=True)
                handle = tar.extractfile(member)
                if handle is None:
                    raise ValueError(f"archive member is unreadable: {member.name}")
                with tempfile.NamedTemporaryFile(dir=target.parent, delete=False) as temporary:
                    temp_path = Path(temporary.name)
                    for chunk in iter(lambda: handle.read(1024 * 1024), b""):
                        temporary.write(chunk)
                    temporary.flush()
                    os.fsync(temporary.fileno())
                entry = entries[member.name]
                safe_mode = int(entry["mode"])
                os.chmod(temp_path, safe_mode)
                os.replace(temp_path, target)
                mtime_ns = int(entry["mtime_ns"])
                os.utime(target, ns=(mtime_ns, mtime_ns))
        if destination.exists():
            destination.rmdir()
        os.replace(staging, destination)
    finally:
        if staging.exists():
            for path in sorted(staging.rglob("*"), reverse=True):
                if path.is_file():
                    path.unlink()
                elif path.is_dir():
                    path.rmdir()
            staging.rmdir()
    return manifest


def main() -> int:
    parser = argparse.ArgumentParser()
    subparsers = parser.add_subparsers(dest="command", required=True)
    create_parser = subparsers.add_parser("create")
    create_parser.add_argument("--root", type=Path, default=Path.cwd())
    create_parser.add_argument("--destination", type=Path, required=True)
    verify_parser = subparsers.add_parser("verify")
    verify_parser.add_argument("archive", type=Path)
    restore_parser = subparsers.add_parser("restore")
    restore_parser.add_argument("archive", type=Path)
    restore_parser.add_argument("--destination", type=Path, required=True)
    args = parser.parse_args()
    if args.command == "create":
        archive = create(args.root, args.destination)
        print(archive)
    elif args.command == "verify":
        manifest = verify(args.archive)
        print(json.dumps(manifest, indent=2, sort_keys=True))
    else:
        manifest = restore(args.archive, args.destination)
        print(json.dumps(manifest, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
