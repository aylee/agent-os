#!/usr/bin/env python3
"""Small, optional helpers for collision-safe Agent-OS lifecycle evidence."""

from __future__ import annotations

import argparse
import errno
import hashlib
import json
import os
import re
import tempfile
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath
from uuid import UUID, uuid4


OPERATIONS = {
    "create",
    "update",
    "park",
    "block",
    "close",
    "reopen",
    "consume-handoff",
    "reconcile-conflict",
}
OUTCOMES = {"succeeded", "failed", "partial"}


def read_instance_id(root: Path) -> str:
    config = root / "agent-os.yaml"
    if not config.exists():
        raise ValueError("agent-os.yaml is missing")
    in_instance = False
    for line in config.read_text(encoding="utf-8").splitlines():
        if line == "instance:":
            in_instance = True
            continue
        if in_instance and line and not line.startswith("  "):
            in_instance = False
        if in_instance and line.lstrip().startswith("id:"):
            value = line.split(":", 1)[1].strip().strip('"\'')
            if value:
                return value
    raise ValueError("agent-os.yaml has no instance.id")


def read_local_state_key(root: Path) -> str:
    config = root / "agent-os.yaml"
    if not config.exists():
        raise ValueError("agent-os.yaml is missing")
    section: str | None = None
    initialized = True
    configured: str | None = None
    for line in config.read_text(encoding="utf-8").splitlines():
        if line and not line.startswith(" "):
            key, _, value = line.partition(":")
            section = key if not value.strip() else None
            continue
        if section == "instance" and line.lstrip().startswith("initialized:"):
            initialized = line.split(":", 1)[1].strip().lower() == "true"
        if section == "state" and line.lstrip().startswith("local_state_key:"):
            value = line.split(":", 1)[1].strip().strip('"\'')
            if value:
                if not value.replace("-", "").replace("_", "").replace(".", "").isalnum() or value in {".", ".."}:
                    raise ValueError("state.local_state_key must contain only letters, digits, dots, underscores, and hyphens")
                configured = value
    if configured is None:
        configured = read_instance_id(root)
    if not initialized:
        digest = hashlib.sha256(str(root.resolve()).encode("utf-8")).hexdigest()[:16]
        return f"template-{digest}"
    return configured


def local_state_root(root: Path) -> Path:
    explicit = os.environ.get("AGENT_OS_LOCAL_STATE")
    if explicit:
        candidate = Path(explicit).expanduser()
    elif os.name == "nt" and os.environ.get("LOCALAPPDATA"):
        candidate = Path(os.environ["LOCALAPPDATA"]) / "Agent-OS" / read_local_state_key(root)
    else:
        base = Path(os.environ.get("XDG_STATE_HOME", Path.home() / ".local/state"))
        candidate = base / "agent-os" / read_local_state_key(root)
    candidate = candidate.resolve()
    try:
        candidate.relative_to(root.resolve())
    except ValueError:
        return candidate
    raise ValueError("local state must resolve outside the portable Agent-OS root")


def device_id(root: Path) -> str:
    configured = os.environ.get("AGENT_OS_DEVICE_ID")
    if configured:
        return configured
    directory = local_state_root(root)
    directory_existed = directory.exists()
    directory.mkdir(parents=True, exist_ok=True)
    if not directory_existed:
        os.chmod(directory, 0o700)
    elif not directory.is_dir():
        raise ValueError("external local-state path must be a directory")
    path = directory / "device-id"
    if path.is_symlink():
        raise ValueError("external device-id may not be a symlink")
    try:
        value = path.read_text(encoding="utf-8").strip()
        os.chmod(path, 0o600)
        return value
    except FileNotFoundError:
        value = f"device-{uuid4()}"
        try:
            publish_exclusive(path, (value + "\n").encode("utf-8"))
        except FileExistsError:
            return path.read_text(encoding="utf-8").strip()
        return value


def portable_path(value: str) -> str:
    path = PurePosixPath(value)
    if path.is_absolute() or ".." in path.parts or value.startswith("~") or "\\" in value:
        raise ValueError("artifact path must be relative and portable")
    if (
        len(path.parts) != 4
        or path.parts[:2] != ("state", "workstreams")
        or not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", path.parts[2])
        or path.name != "WORKSTREAM.md"
    ):
        raise ValueError("receipt artifact path must name state/workstreams/<slug>/WORKSTREAM.md")
    return path.as_posix()


def portable_handoff_path(value: str, artifact_id: str) -> str:
    path = PurePosixPath(value)
    if path.is_absolute() or ".." in path.parts or value.startswith("~") or "\\" in value:
        raise ValueError("handoff path must be relative and portable")
    if (
        len(path.parts) != 4
        or path.parts[:2] != ("state", "handoffs")
        or path.parts[2] != artifact_id
        or path.suffix != ".md"
    ):
        raise ValueError("handoff path must name state/handoffs/<artifact-id>/<handoff-file>.md")
    return path.as_posix()


def flat_frontmatter(path: Path) -> dict[str, str]:
    text = path.read_text(encoding="utf-8")
    match = re.match(r"\A---\n(?P<meta>.*?)\n---(?:\n|\Z)", text, re.DOTALL)
    if not match:
        raise ValueError("handoff has malformed frontmatter")
    values: dict[str, str] = {}
    for line in match.group("meta").splitlines():
        item = re.fullmatch(r"(?P<key>[A-Za-z0-9_-]+):\s*(?P<value>.+)", line)
        if not item or item.group("key") in values:
            raise ValueError("handoff has malformed or duplicate frontmatter")
        values[item.group("key")] = item.group("value").strip().strip("\"'")
    return values


def assert_contained_without_symlinks(root: Path, path: Path) -> None:
    root = root.resolve()
    try:
        relative = path.absolute().relative_to(root)
    except ValueError as error:
        raise ValueError("path escapes the Agent-OS root") from error
    cursor = root
    for part in relative.parts:
        cursor = cursor / part
        if cursor.is_symlink():
            raise ValueError(f"portable state path may not traverse a symlink: {cursor}")


def yaml_scalar(value: str) -> str:
    return json.dumps(value, ensure_ascii=False)


def publish_exclusive(path: Path, content: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary_name = tempfile.mkstemp(prefix=".receipt-", suffix=".tmp", dir=path.parent)
    temporary = Path(temporary_name)
    try:
        with os.fdopen(descriptor, "wb") as handle:
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
        try:
            os.link(temporary, path)
        except OSError as error:
            if isinstance(error, FileExistsError):
                raise
            if error.errno not in {errno.ENOTSUP, errno.EOPNOTSUPP, errno.EPERM, errno.EACCES, errno.EXDEV}:
                raise
            exclusive = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            try:
                with os.fdopen(exclusive, "wb") as target:
                    target.write(content)
                    target.flush()
                    os.fsync(target.fileno())
            except BaseException:
                path.unlink(missing_ok=True)
                raise
        try:
            directory_descriptor = os.open(path.parent, os.O_RDONLY)
        except OSError:
            directory_descriptor = None
        if directory_descriptor is not None:
            try:
                try:
                    os.fsync(directory_descriptor)
                except OSError:
                    pass
            finally:
                os.close(directory_descriptor)
    finally:
        temporary.unlink(missing_ok=True)


def create_receipt(
    root: Path,
    *,
    artifact_id: str,
    artifact_path: str,
    operation: str,
    parent_revision: str,
    result_revision: str,
    runtime: str,
    outcome: str,
    event_id: str | None = None,
    occurred_at: datetime | None = None,
    pseudonymous_device_id: str | None = None,
    handoff_id: str | None = None,
    handoff_path: str | None = None,
) -> Path:
    root = root.resolve()
    if operation not in OPERATIONS:
        raise ValueError(f"unsupported operation: {operation}")
    if outcome not in OUTCOMES:
        raise ValueError(f"unsupported outcome: {outcome}")
    artifact_path = portable_path(artifact_path)
    lexical_target = root / artifact_path
    assert_contained_without_symlinks(root, lexical_target)
    target = lexical_target.resolve()
    try:
        target.relative_to(root)
    except ValueError as error:
        raise ValueError("artifact path escapes the Agent-OS root") from error
    if not re.fullmatch(r"ws-[a-z0-9]+(?:-[a-z0-9]+)*", artifact_id):
        raise ValueError("artifact_id must be a stable ws- identifier")
    if not parent_revision.isdigit() or not result_revision.isdigit():
        raise ValueError("receipt revisions must be non-negative integers")
    parent = int(parent_revision)
    result = int(result_revision)
    if operation == "create":
        if outcome == "succeeded":
            allowed = (parent, result) == (0, 1)
        elif outcome == "failed":
            allowed = (parent, result) == (0, 0)
        else:
            allowed = parent == 0 and result in {0, 1}
        if not allowed:
            raise ValueError("create receipt revisions are inconsistent with the outcome")
    elif operation == "consume-handoff":
        if result != parent:
            raise ValueError("consume-handoff receipts do not change the workstream revision")
    elif outcome == "succeeded" and result != parent + 1:
        raise ValueError("successful workstream transitions must increment revision by one")
    elif outcome == "failed" and result != parent:
        raise ValueError("failed transitions must retain the parent revision")
    elif outcome == "partial" and result not in {parent, parent + 1}:
        raise ValueError("partial transitions must retain or increment one revision")
    if outcome == "succeeded":
        if not target.is_file():
            raise ValueError("successful receipts require an existing canonical workstream")
        text = target.read_text(encoding="utf-8")
        id_match = re.search(r"(?m)^id:\s*[\"']?(?P<value>[^\"'\s]+)", text)
        revision_match = re.search(r"(?m)^revision:\s*(?P<value>\d+)\s*$", text)
        if not id_match or id_match.group("value") != artifact_id:
            raise ValueError("receipt artifact_id does not match the canonical workstream")
        if not revision_match or int(revision_match.group("value")) < result:
            raise ValueError("receipt result revision is newer than the canonical workstream")
    elif target.is_file():
        text = target.read_text(encoding="utf-8")
        id_match = re.search(r"(?m)^id:\s*[\"']?(?P<value>[^\"'\s]+)", text)
        if id_match and id_match.group("value") != artifact_id:
            raise ValueError("receipt artifact_id does not match the canonical workstream")
    if operation == "consume-handoff":
        if not handoff_id or not handoff_path:
            raise ValueError("consume-handoff requires exact handoff_id and handoff_path")
        if not re.fullmatch(r"handoff-[0-9a-fA-F-]{36}", handoff_id):
            raise ValueError("handoff_id must start with handoff- and contain a UUID")
        UUID(handoff_id.removeprefix("handoff-"))
        handoff_path = portable_handoff_path(handoff_path, artifact_id)
        lexical_handoff = root / handoff_path
        assert_contained_without_symlinks(root, lexical_handoff)
        if not lexical_handoff.is_file():
            raise ValueError("consume-handoff requires an existing handoff")
        handoff_values = flat_frontmatter(lexical_handoff)
        if handoff_values.get("handoff_id") != handoff_id or handoff_values.get("workstream_id") != artifact_id:
            raise ValueError("handoff_id, handoff_path, and artifact_id must identify the same handoff")
        created_at = handoff_values.get("created_at", "")
        try:
            created = datetime.strptime(created_at, "%Y-%m-%dT%H:%M:%SZ")
        except ValueError as error:
            raise ValueError("handoff created_at must use exact UTC second precision") from error
        expected_name = f"{created.strftime('%Y%m%dT%H%M%SZ')}-{handoff_id}.md"
        if lexical_handoff.name != expected_name:
            raise ValueError("handoff filename must match its created_at and handoff_id")
    elif handoff_id is not None or handoff_path is not None:
        raise ValueError("handoff_id and handoff_path are allowed only for consume-handoff")
    event_id = event_id or f"evt-{uuid4()}"
    if not event_id.startswith("evt-"):
        raise ValueError("event_id must start with evt-")
    UUID(event_id.removeprefix("evt-"))
    occurred_at = occurred_at or datetime.now(timezone.utc).replace(microsecond=0)
    if occurred_at.tzinfo is None:
        raise ValueError("occurred_at must be timezone-aware")
    timestamp = occurred_at.astimezone(timezone.utc)
    if timestamp.microsecond:
        raise ValueError("occurred_at must use exact UTC second precision")
    device = pseudonymous_device_id or device_id(root)
    if not re.fullmatch(r"[A-Za-z0-9._-]{3,128}", device):
        raise ValueError("device_id must be a pseudonymous portable token")
    if not re.fullmatch(r"[A-Za-z0-9._-]{1,64}", runtime):
        raise ValueError("runtime must be a short portable label")
    values = {
        "schema_version": "1",
        "event_id": event_id,
        "artifact_id": artifact_id,
        "artifact_path": artifact_path,
        "operation": operation,
        "parent_revision": parent_revision,
        "result_revision": result_revision,
        "occurred_at": timestamp.isoformat().replace("+00:00", "Z"),
        "runtime": runtime,
        "device_id": device,
        "outcome": outcome,
    }
    if operation == "consume-handoff":
        values["handoff_id"] = str(handoff_id)
        values["handoff_path"] = str(handoff_path)
    content = "---\n" + "".join(f"{key}: {yaml_scalar(value)}\n" for key, value in values.items()) + "---\n"
    directory = root / "state/receipts" / timestamp.strftime("%Y") / timestamp.strftime("%m")
    filename = f"{timestamp.strftime('%Y%m%dT%H%M%SZ')}-{event_id}.md"
    path = directory / filename
    assert_contained_without_symlinks(root, path)
    publish_exclusive(path, content.encode("utf-8"))
    return path


def main() -> int:
    parser = argparse.ArgumentParser()
    subparsers = parser.add_subparsers(dest="command", required=True)
    receipt = subparsers.add_parser("receipt")
    receipt.add_argument("--root", type=Path, default=Path.cwd())
    receipt.add_argument("--artifact-id", required=True)
    receipt.add_argument("--path", required=True)
    receipt.add_argument("--operation", choices=sorted(OPERATIONS), required=True)
    receipt.add_argument("--parent-revision", required=True)
    receipt.add_argument("--result-revision", required=True)
    receipt.add_argument("--runtime", required=True)
    receipt.add_argument("--outcome", choices=sorted(OUTCOMES), required=True)
    receipt.add_argument("--handoff-id")
    receipt.add_argument("--handoff-path")
    args = parser.parse_args()
    path = create_receipt(
        args.root,
        artifact_id=args.artifact_id,
        artifact_path=args.path,
        operation=args.operation,
        parent_revision=args.parent_revision,
        result_revision=args.result_revision,
        runtime=args.runtime,
        outcome=args.outcome,
        handoff_id=args.handoff_id,
        handoff_path=args.handoff_path,
    )
    print(path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
