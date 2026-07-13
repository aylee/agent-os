#!/usr/bin/env python3
"""Export Claude session transcripts to external Agent-OS local state.

Raw transcripts may contain prompts, tool arguments, paths, and secrets. This
helper never writes them into the portable Agent-OS root and retains them for
30 days by default.
"""

from __future__ import annotations

import argparse
import errno
import hashlib
import json
import os
import re
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

from agent_os_state import local_state_root


ROOT = Path(os.environ.get("AGENT_OS_ROOT", Path(__file__).resolve().parents[2])).resolve()
CLAUDE_PROJECTS = Path(os.environ.get("CLAUDE_PROJECTS_DIR", Path.home() / ".claude/projects"))


def timestamp_date(value: str) -> str | None:
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return None
    return parsed.astimezone(timezone.utc).date().isoformat()


def extract_text(content: object) -> str | None:
    if isinstance(content, str):
        value = re.sub(r"<(?:system-reminder|local-command-caveat|task-notification)>.*?</[^>]+>", "", content, flags=re.DOTALL)
        return value.strip() or None
    if not isinstance(content, list):
        return None
    values: list[str] = []
    for item in content:
        if not isinstance(item, dict):
            continue
        if item.get("type") == "text" and item.get("text"):
            value = str(item["text"]).strip()
            if value and not value.startswith("Base directory for this skill:"):
                values.append(value)
        elif item.get("type") == "image":
            values.append("[image]")
    return "\n".join(values) or None


def tool_summary(item: dict[str, object]) -> str:
    name = str(item.get("name", "tool"))
    arguments = item.get("input") if isinstance(item.get("input"), dict) else {}
    if name in {"Read", "Write", "Edit"}:
        path = str(arguments.get("file_path", ""))
        return f"{name} {Path(path).name}" if path else name
    if name in {"Bash", "bash"}:
        return "Shell command executed [arguments retained only in the source runtime transcript]"
    return name


def render(path: Path) -> tuple[str, str, str]:
    date: str | None = None
    topic = "session"
    lines: list[str] = []
    for raw in path.read_text(encoding="utf-8", errors="replace").splitlines():
        try:
            event = json.loads(raw)
        except json.JSONDecodeError:
            continue
        message = event.get("message") if isinstance(event.get("message"), dict) else {}
        role = message.get("role")
        content = message.get("content")
        timestamp = str(event.get("timestamp", ""))
        if date is None and timestamp:
            date = timestamp_date(timestamp)
        if role == "user":
            text = extract_text(content)
            if text:
                if topic == "session":
                    topic = text.splitlines()[0][:120]
                lines.extend((f"## User\n\n{text}", ""))
        elif role == "assistant" and isinstance(content, list):
            for item in content:
                if not isinstance(item, dict):
                    continue
                if item.get("type") == "text" and item.get("text"):
                    lines.extend((f"## Assistant\n\n{str(item['text']).strip()}", ""))
                elif item.get("type") == "tool_use":
                    lines.extend((f"- Tool: {tool_summary(item)}", ""))
    if date is None:
        date = datetime.fromtimestamp(path.stat().st_mtime, timezone.utc).date().isoformat()
    return date, topic, "\n".join(lines).strip()


def known_session_ids(directory: Path) -> set[str]:
    ids: set[str] = set()
    for path in directory.glob("*.md"):
        if path.is_symlink() or not path.is_file():
            continue
        for line in path.read_text(encoding="utf-8", errors="replace").splitlines()[:20]:
            if line.startswith("session_id:"):
                ids.add(line.split(":", 1)[1].strip().strip('"'))
                break
    return ids


def publish(path: Path, content: str) -> None:
    if path.parent.is_symlink():
        raise ValueError("private session directory may not be a symlink")
    path.parent.mkdir(parents=True, exist_ok=True)
    os.chmod(path.parent, 0o700)
    resolved_parent = path.parent.resolve()
    try:
        path.resolve().relative_to(resolved_parent)
    except ValueError as error:
        raise ValueError("session export path escapes its private directory") from error
    if path.is_symlink():
        raise ValueError("session export target may not be a symlink")
    descriptor, name = tempfile.mkstemp(prefix=".session-", suffix=".tmp", dir=path.parent)
    temporary = Path(name)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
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
            descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            try:
                with os.fdopen(descriptor, "w", encoding="utf-8") as target:
                    target.write(content)
                    target.flush()
                    os.fsync(target.fileno())
            except BaseException:
                path.unlink(missing_ok=True)
                raise
        try:
            directory_descriptor = os.open(resolved_parent, os.O_RDONLY)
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


def export(path: Path, repository: str, session_id: str, directory: Path) -> Path | None:
    if path.stat().st_size < 2048:
        return None
    date, topic, body = render(path)
    if not body:
        return None
    opaque_id = hashlib.sha256(session_id.encode("utf-8")).hexdigest()[:20]
    filename = f"{date}-session-{opaque_id}.md"
    directory = directory.expanduser().absolute()
    output = directory / filename
    content = (
        "---\n"
        f"date: {json.dumps(date)}\n"
        f"repo: {json.dumps(repository)}\n"
        f"session_id: {json.dumps(session_id)}\n"
        "type: raw-local-session-export\n"
        "privacy: local-only\n"
        "---\n\n"
        f"# Session: {repository} ({date})\n\n{body}\n"
    )
    try:
        publish(output, content)
    except FileExistsError:
        return None
    return output


def prune(directory: Path, retention_days: int) -> int:
    cutoff = time.time() - retention_days * 86400
    removed = 0
    for path in directory.glob("*.md"):
        if path.stat().st_mtime < cutoff:
            path.unlink()
            removed += 1
    return removed


def project_name(path: Path) -> str:
    value = path.name
    match = re.match(r"^-Users-[^-]+-code-(.+)$", value)
    return match.group(1) if match else value


def export_project(project: Path, directory: Path) -> int:
    existing = known_session_ids(directory)
    count = 0
    for transcript in sorted(project.glob("*.jsonl")):
        if transcript.stem in existing:
            continue
        if export(transcript, project_name(project), transcript.stem, directory):
            count += 1
    return count


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("project", nargs="?", type=Path)
    parser.add_argument("--hook", action="store_true")
    parser.add_argument("--retention-days", type=int, default=30)
    args = parser.parse_args()
    directory = local_state_root(ROOT) / "raw-sessions"
    directory.mkdir(parents=True, exist_ok=True)
    os.chmod(directory, 0o700)
    count = 0
    if args.hook:
        event = json.load(sys.stdin)
        transcript = Path(str(event.get("transcript_path", "")))
        session_id = str(event.get("session_id", ""))
        cwd = str(event.get("cwd", ""))
        if transcript.is_file() and session_id:
            count = int(export(transcript, Path(cwd).name or "unknown", session_id, directory) is not None)
    elif args.project:
        escaped = str(args.project.expanduser().resolve()).replace("/", "-")
        project = CLAUDE_PROJECTS / escaped
        if project.is_dir():
            count = export_project(project, directory)
    elif CLAUDE_PROJECTS.is_dir():
        count = sum(export_project(project, directory) for project in CLAUDE_PROJECTS.iterdir() if project.is_dir())
    removed = prune(directory, args.retention_days)
    print(f"Exported {count} local session(s); pruned {removed}; directory: {directory}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
