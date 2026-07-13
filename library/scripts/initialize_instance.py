#!/usr/bin/env python3
"""Preview and apply a deterministic, non-destructive Agent-OS initialization."""

from __future__ import annotations

import argparse
import hashlib
import hmac
import json
import os
import re
import stat
import tempfile
from datetime import date
from pathlib import Path
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError


PLAN_VERSION = 1
SLUG = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
TIMEZONE = re.compile(r"^[A-Za-z0-9._+-]+(?:/[A-Za-z0-9._+-]+)*$")
FULL_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
SENSITIVE = re.compile(
    r"(?:/Users/|(?:^|\s)~/|[A-Za-z]:[\\/]|https?://|-----BEGIN [^-]+ PRIVATE KEY-----|"
    r"\b(?:sk-[A-Za-z0-9_-]{20,}|gh[opusr]_[A-Za-z0-9_]{20,}|xox[baprs]-[A-Za-z0-9-]{20,})\b)",
    re.IGNORECASE,
)


def digest_bytes(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


def current_digest(path: Path) -> str | None:
    if not path.exists():
        return None
    if path.is_symlink() or not path.is_file():
        raise ValueError(f"setup-owned path must be a regular file: {path}")
    return digest_bytes(path.read_bytes())


def slugify(value: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", value.strip().lower()).strip("-")
    if not slug or not SLUG.fullmatch(slug):
        raise ValueError(f"value cannot form a portable slug: {value!r}")
    return slug


def normalize_answers(raw: object) -> dict[str, object]:
    if not isinstance(raw, dict):
        raise ValueError("answers must be a JSON object")
    required = {"instance_name", "profile_name", "owner_display_name", "timezone", "active_projects"}
    unknown = set(raw) - required
    missing = required - set(raw)
    if missing or unknown:
        raise ValueError(f"answers fields mismatch: missing={sorted(missing)}, unknown={sorted(unknown)}")
    values: dict[str, object] = {}
    for field in ("instance_name", "profile_name", "owner_display_name", "timezone"):
        value = raw[field]
        if not isinstance(value, str) or not value.strip() or len(value.strip()) > 120 or any(character in value for character in "\r\n\0"):
            raise ValueError(f"{field} must be one non-empty line of at most 120 characters")
        values[field] = value.strip()
    if not TIMEZONE.fullmatch(str(values["timezone"])):
        raise ValueError("timezone must be a portable IANA-style name such as America/Los_Angeles")
    try:
        ZoneInfo(str(values["timezone"]))
    except ZoneInfoNotFoundError as error:
        raise ValueError(
            "timezone must name an installed IANA time zone; on Windows, install "
            "the Python tzdata package for this interpreter"
        ) from error
    projects = raw["active_projects"]
    if not isinstance(projects, list) or len(projects) > 10:
        raise ValueError("active_projects must be a list of at most 10 projects")
    normalized_projects: list[dict[str, str]] = []
    seen: set[str] = set()
    project_fields = {"slug", "name", "purpose", "started_at"}
    for project in projects:
        if not isinstance(project, dict) or set(project) != project_fields:
            raise ValueError(f"each active project must contain exactly: {', '.join(sorted(project_fields))}")
        non_strings = sorted(field for field in project_fields if not isinstance(project[field], str))
        if non_strings:
            raise ValueError(f"project fields must be strings: {', '.join(non_strings)}")
        slug = project["slug"]
        if not SLUG.fullmatch(slug) or slug in seen:
            raise ValueError(f"project slug is invalid or duplicated: {slug!r}")
        seen.add(slug)
        name = project["name"].strip()
        purpose = project["purpose"].strip()
        started_at = project["started_at"]
        if not name or len(name) > 120 or any(character in name for character in "\r\n\0"):
            raise ValueError(f"project {slug} name must be one line of at most 120 characters")
        if not purpose or len(purpose) > 500 or any(character in purpose for character in "\r\n\0"):
            raise ValueError(f"project {slug} purpose must be one line of 1-500 characters")
        try:
            if not FULL_DATE.fullmatch(started_at):
                raise ValueError
            date.fromisoformat(started_at)
        except ValueError as error:
            raise ValueError(f"project {slug} started_at must be YYYY-MM-DD") from error
        normalized_projects.append({"slug": slug, "name": name, "purpose": purpose, "started_at": started_at})
    values["active_projects"] = sorted(normalized_projects, key=lambda item: item["slug"])
    if SENSITIVE.search(json.dumps(values, ensure_ascii=False)):
        raise ValueError("answers contain a URL, machine path, private-key marker, or credential-like token")
    return values


def render_files(answers: dict[str, object], instance_id: str) -> dict[str, bytes]:
    UUID(instance_id)
    profile_slug = slugify(str(answers["profile_name"]))
    local_key = f"agent-os-{UUID(instance_id).hex[:12]}"
    config = (
        "schema_version: 1\n\n"
        "distribution:\n"
        '  mode: "instance"\n'
        '  demo_snapshot_date: "2026-04-06"\n\n'
        "instance:\n"
        f"  id: {json.dumps(instance_id)}\n"
        f"  name: {json.dumps(str(answers['instance_name']), ensure_ascii=False)}\n"
        f"  profile: {json.dumps(profile_slug)}\n"
        "  initialized: true\n\n"
        "state:\n"
        '  portable_root: "state"\n'
        f"  local_state_key: {json.dumps(local_key)}\n"
        '  writer_mode: "single-active-writer"\n\n'
        "privacy:\n"
        "  portable_transcripts: false\n"
    )
    identity = (
        "# About Me\n\n"
        f"- **Name:** {answers['owner_display_name']}\n"
        f"- **Profile:** {answers['profile_name']}\n"
        f"- **Timezone:** {answers['timezone']}\n\n"
        "## Communication Style\n\n"
        "Write clearly, lead with the outcome, distinguish facts from inference, and ask before destructive or external actions.\n\n"
        "## Working Preferences\n\n"
        "Add durable preferences here. Keep credentials, raw transcripts, private URLs, and machine paths in external local state.\n"
    )
    outputs = {
        "agent-os.yaml": config.encode("utf-8"),
        "library/reference/me.md": identity.encode("utf-8"),
    }
    for project in answers["active_projects"]:
        assert isinstance(project, dict)
        slug = project["slug"]
        name = project["name"]
        purpose = project["purpose"]
        started_at = project["started_at"]
        binder = (
            "---\n"
            "schema_version: 1\n"
            f'id: "binder-{slug}"\n'
            "status: active\n"
            f'started_at: "{started_at}"\n'
            f'workstream: "state/workstreams/{slug}/WORKSTREAM.md"\n'
            "---\n\n"
            f"# {name}\n\n"
            "## Project\n\n"
            f"{name}\n\n"
            "## Purpose\n\n"
            f"{purpose}\n\n"
            "## Durable Context\n\n"
            "None yet.\n\n"
            "## Artifacts\n\n"
            "None yet.\n\n"
            "## Active State\n\n"
            f"Current execution truth lives in `state/workstreams/{slug}/WORKSTREAM.md`.\n"
        )
        workstream = (
            "---\n"
            f'id: "ws-{slug}"\n'
            "status: active\n"
            "revision: 1\n"
            f'created_at: "{started_at}T00:00:00Z"\n'
            f'updated_at: "{started_at}T00:00:00Z"\n'
            f'binder: "desk/{slug}/BINDER.md"\n'
            "plan: null\n"
            "---\n\n"
            f"# {name}\n\n"
            "## Objective\n\n"
            f"{purpose}\n\n"
            "## Current Truth\n\n"
            "The workstream was initialized and is ready to shape.\n\n"
            "## Open Decisions\n\n"
            "None yet.\n\n"
            "## Artifact Index\n\n"
            f"- desk/{slug}/BINDER.md — project identity and durable context\n\n"
            "## Verification\n\n"
            "- Initialization inputs validated.\n\n"
            "## One Next Action\n\n"
            "Shape the first decision-bearing unit of work and update this snapshot.\n"
        )
        outputs[f"desk/{slug}/BINDER.md"] = binder.encode("utf-8")
        outputs[f"state/workstreams/{slug}/WORKSTREAM.md"] = workstream.encode("utf-8")
    return outputs


def safe_destination(root: Path, relative: str) -> Path:
    if relative.startswith(("/", "~")) or "\\" in relative or ".." in Path(relative).parts:
        raise ValueError(f"setup destination is not portable: {relative}")
    root = root.resolve()
    path = root / relative
    cursor = root
    for part in Path(relative).parts:
        cursor = cursor / part
        if cursor.is_symlink():
            raise ValueError(f"setup destination may not traverse a symlink: {relative}")
    try:
        path.resolve().relative_to(root)
    except ValueError as error:
        raise ValueError(f"setup destination escapes the Agent-OS root: {relative}") from error
    return path


def operation_plan(root: Path, outputs: dict[str, bytes]) -> list[dict[str, object]]:
    plan: list[dict[str, object]] = []
    for relative, content in sorted(outputs.items()):
        path = safe_destination(root, relative)
        before = current_digest(path)
        after = digest_bytes(content)
        plan.append({"path": relative, "action": "unchanged" if before == after else ("create" if before is None else "update"), "before_sha256": before, "after_sha256": after})
    return plan


def read_instance_state(root: Path) -> tuple[bool, str | None]:
    path = root / "agent-os.yaml"
    if not path.is_file() or path.is_symlink():
        raise ValueError("agent-os.yaml must be a regular file")
    section: str | None = None
    initialized: bool | None = None
    instance_id: str | None = None
    mode: str | None = None
    for raw in path.read_text(encoding="utf-8").splitlines():
        if raw and not raw.startswith(" "):
            key, _, value = raw.partition(":")
            section = key if not value.strip() else None
            continue
        if section == "instance" and raw.lstrip().startswith("initialized:"):
            initialized = raw.split(":", 1)[1].strip().lower() == "true"
        elif section == "instance" and raw.lstrip().startswith("id:"):
            instance_id = raw.split(":", 1)[1].strip().strip('"\'')
        elif section == "distribution" and raw.lstrip().startswith("mode:"):
            mode = raw.split(":", 1)[1].strip().strip('"\'')
    if initialized is None or mode not in {"template", "instance"} or (mode == "instance") != initialized:
        raise ValueError("agent-os.yaml has an inconsistent initialization state")
    if instance_id:
        UUID(instance_id)
    return initialized, instance_id


def enforce_plan_policy(initialized: bool, operations: list[dict[str, object]]) -> None:
    changed = [operation for operation in operations if operation["action"] != "unchanged"]
    if initialized and changed:
        raise ValueError("initialized instance differs from these answers; initializer refuses to overwrite personalized files")
    allowed_updates = {"agent-os.yaml", "library/reference/me.md"}
    collisions = [
        operation["path"]
        for operation in changed
        if operation["action"] == "update" and operation["path"] not in allowed_updates
    ]
    if collisions:
        raise ValueError(f"initializer refuses to replace existing project files: {', '.join(collisions)}")


def plan_hash(answers: dict[str, object], instance_id: str, operations: list[dict[str, object]]) -> str:
    payload = {"plan_version": PLAN_VERSION, "answers": answers, "instance_id": instance_id, "operations": operations}
    canonical = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(canonical).hexdigest()


def parse_token(token: str) -> tuple[str, str]:
    instance_id, separator, digest = token.partition(".")
    if not separator or not re.fullmatch(r"[0-9a-f]{64}", digest):
        raise ValueError("preview token must be <instance-uuid>.<sha256>")
    UUID(instance_id)
    return instance_id, digest


def atomic_replace(path: Path, content: bytes, *, mode: int = 0o644, mtime_ns: int | None = None) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, name = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    temporary = Path(name)
    try:
        with os.fdopen(descriptor, "wb") as handle:
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
        os.chmod(temporary, mode)
        if mtime_ns is not None:
            os.utime(temporary, ns=(mtime_ns, mtime_ns))
        os.replace(temporary, path)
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


def apply_plan(root: Path, outputs: dict[str, bytes], operations: list[dict[str, object]]) -> None:
    if all(operation["action"] == "unchanged" for operation in operations):
        return
    originals: dict[Path, tuple[bytes, int, int] | None] = {}
    prepared: list[tuple[dict[str, object], Path]] = []
    changed: list[Path] = []
    # Validate the entire preview before the first mutation. A later collision
    # must not leave earlier setup-owned files partially updated.
    for operation in operations:
        if operation["action"] == "unchanged":
            continue
        path = safe_destination(root, str(operation["path"]))
        if current_digest(path) != operation["before_sha256"]:
            raise ValueError(f"setup-owned file changed after preview: {operation['path']}")
        if path.exists():
            metadata = path.stat()
            originals[path] = (path.read_bytes(), stat.S_IMODE(metadata.st_mode), metadata.st_mtime_ns)
        else:
            originals[path] = None
        prepared.append((operation, path))
    try:
        for operation, path in prepared:
            original = originals[path]
            write_mode = original[1] if original is not None else 0o644
            atomic_replace(path, outputs[str(operation["path"])], mode=write_mode)
            changed.append(path)
    except BaseException:
        for path in reversed(changed):
            original = originals[path]
            if original is None:
                path.unlink(missing_ok=True)
            else:
                content, original_mode, original_mtime_ns = original
                atomic_replace(path, content, mode=original_mode, mtime_ns=original_mtime_ns)
        raise


def load_answers(path: Path) -> dict[str, object]:
    return normalize_answers(json.loads(path.read_text(encoding="utf-8")))


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[2])
    parser.add_argument("--answers", type=Path, required=True)
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--preview-token")
    args = parser.parse_args()
    root = args.root.resolve()
    answers = load_answers(args.answers)
    initialized, configured_id = read_instance_state(root)
    if args.apply:
        if not args.preview_token:
            parser.error("--apply requires --preview-token")
        instance_id, expected_hash = parse_token(args.preview_token)
    else:
        if args.preview_token:
            parser.error("--preview-token is valid only with --apply")
        instance_id = configured_id if initialized and configured_id else str(uuid4())
        expected_hash = ""
    outputs = render_files(answers, instance_id)
    operations = operation_plan(root, outputs)
    enforce_plan_policy(initialized, operations)
    actual_hash = plan_hash(answers, instance_id, operations)
    if args.apply:
        if all(operation["action"] == "unchanged" for operation in operations):
            local_key = f"agent-os-{UUID(instance_id).hex[:12]}"
            print(json.dumps({"status": "already-initialized", "instance_id": instance_id, "local_state_key": local_key, "operations": operations}, indent=2))
            return 0
        if not hmac.compare_digest(actual_hash, expected_hash):
            raise ValueError("preview token no longer matches the answers and exact filesystem operations; preview again")
        apply_plan(root, outputs, operations)
        local_key = f"agent-os-{UUID(instance_id).hex[:12]}"
        print(json.dumps({"status": "applied", "instance_id": instance_id, "local_state_key": local_key, "operations": operations}, indent=2))
        return 0
    token = f"{instance_id}.{actual_hash}"
    local_key = f"agent-os-{UUID(instance_id).hex[:12]}"
    print(json.dumps({"status": "preview", "instance_id": instance_id, "local_state_key": local_key, "preview_token": token, "operations": operations}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
