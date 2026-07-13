#!/usr/bin/env python3
"""Validate a portable Agent-OS instance without Git or third-party packages."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath
from urllib.parse import unquote
from uuid import UUID


FRONTMATTER = re.compile(r"\A---\n(?P<meta>.*?)\n---(?:\n(?P<body>.*))?\Z", re.DOTALL)
MARKDOWN_LINK = re.compile(r"\[[^\]]+\]\((?P<target>[^)]+)\)")
KEY_VALUE = re.compile(r"^(?P<key>[A-Za-z0-9_-]+):\s*(?P<value>.*)$")
CONFLICT_NAME = re.compile(r"conflicted copy|conflict copy|\.sync-conflict", re.IGNORECASE)
PARTIAL_NAME = re.compile(r"(?:^|[.])(tmp|partial|part)$", re.IGNORECASE)
NULL_VALUES = {"", "null", "None", "~"}
RECEIPT_OPERATIONS = {"create", "update", "park", "block", "close", "reopen", "consume-handoff", "reconcile-conflict"}
OUTCOMES = {"succeeded", "failed", "partial"}
PORTABLE_TOKEN = re.compile(r"^[A-Za-z0-9._-]+$")
WORKSTREAM_ID = re.compile(r"^ws-[a-z0-9]+(?:-[a-z0-9]+)*$")
BINDER_ID = re.compile(r"^binder-[a-z0-9]+(?:-[a-z0-9]+)*$")
EVENT_ID = re.compile(
    r"^evt-[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$",
    re.IGNORECASE,
)
HANDOFF_ID = re.compile(
    r"^handoff-[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$",
    re.IGNORECASE,
)
UTC_TIMESTAMP = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")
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


@dataclass(frozen=True)
class Finding:
    severity: str
    code: str
    path: str
    message: str


def relative(path: Path, root: Path) -> str:
    try:
        return path.resolve().relative_to(root.resolve()).as_posix()
    except ValueError:
        return str(path)


def parse_frontmatter(path: Path) -> tuple[dict[str, str], str]:
    content = path.read_text(encoding="utf-8")
    match = FRONTMATTER.match(content)
    if not match:
        return {}, content
    values: dict[str, str] = {}
    for line in match.group("meta").splitlines():
        parsed = KEY_VALUE.match(line)
        if parsed:
            values[parsed.group("key")] = parsed.group("value").strip().strip('"\'')
    return values, match.group("body") or ""


def exact_frontmatter_issues(path: Path, expected: set[str]) -> list[str]:
    """Validate the deliberately small flat frontmatter schema used by v1."""

    content = path.read_text(encoding="utf-8")
    match = FRONTMATTER.match(content)
    if not match:
        return ["missing or malformed YAML frontmatter delimiters"]
    seen: set[str] = set()
    issues: list[str] = []
    for number, line in enumerate(match.group("meta").splitlines(), start=2):
        parsed = KEY_VALUE.fullmatch(line)
        if not parsed or line[:1].isspace():
            issues.append(f"malformed flat frontmatter at line {number}")
            continue
        key = parsed.group("key")
        raw_value = parsed.group("value").strip()
        if key in seen:
            issues.append(f"duplicate frontmatter field: {key}")
        seen.add(key)
        if not raw_value:
            issues.append(f"frontmatter field has no scalar value: {key}")
        elif raw_value[0] in "\"'" and (len(raw_value) < 2 or raw_value[-1] != raw_value[0]):
            issues.append(f"frontmatter field has an unterminated quoted scalar: {key}")
        elif raw_value[-1:] in "\"'" and raw_value[:1] not in "\"'":
            issues.append(f"frontmatter field has a malformed quoted scalar: {key}")
    missing = expected - seen
    unknown = seen - expected
    if missing:
        issues.append(f"missing frontmatter fields: {', '.join(sorted(missing))}")
    if unknown:
        issues.append(f"unknown frontmatter fields: {', '.join(sorted(unknown))}")
    return issues


def check_exact_frontmatter(
    root: Path,
    findings: list[Finding],
    path: Path,
    expected: set[str],
    *,
    code: str,
) -> None:
    for issue in exact_frontmatter_issues(path, expected):
        add(findings, root, "error", code, path, issue)


def add(findings: list[Finding], root: Path, severity: str, code: str, path: Path, message: str) -> None:
    findings.append(Finding(severity, code, relative(path, root), message))


def parse_utc_timestamp(value: str) -> datetime | None:
    if not UTC_TIMESTAMP.fullmatch(value):
        return None
    try:
        parsed = datetime.fromisoformat(value.removesuffix("Z") + "+00:00")
    except ValueError:
        return None
    return parsed if parsed.tzinfo == timezone.utc else None


def portable_metadata_target(root: Path, value: str, *, must_exist: bool = True) -> Path | None:
    if value in NULL_VALUES:
        return None
    if "\\" in value or value.startswith("~"):
        raise ValueError("path must use workspace-relative POSIX syntax")
    parsed = PurePosixPath(value)
    if parsed.is_absolute() or ".." in parsed.parts or not parsed.parts:
        raise ValueError("path must be workspace-relative and may not traverse parents")
    candidate = (root / Path(*parsed.parts)).resolve()
    try:
        candidate.relative_to(root.resolve())
    except ValueError as error:
        raise ValueError("path escapes the Agent-OS root") from error
    if must_exist and not candidate.exists():
        raise FileNotFoundError(value)
    return candidate


def markdown_reference_target(root: Path, source: Path, value: str) -> Path:
    if "\\" in value or value.startswith(("/", "~")) or re.match(r"^[A-Za-z]:", value):
        raise ValueError("local Markdown reference must be relative")
    candidate = (source.parent / unquote(value)).resolve()
    try:
        candidate.relative_to(root.resolve())
    except ValueError as error:
        raise ValueError("Markdown reference escapes the Agent-OS root") from error
    return candidate


def sections(body: str) -> dict[str, str]:
    matches = list(re.finditer(r"^##\s+(.+?)\s*$", body, re.MULTILINE))
    result: dict[str, str] = {}
    for index, match in enumerate(matches):
        end = matches[index + 1].start() if index + 1 < len(matches) else len(body)
        result[match.group(1)] = body[match.end():end].strip()
    return result


def yaml_list(text: str, key: str) -> list[str] | None:
    match = re.search(rf"(?m)^{re.escape(key)}:\s*\n(?P<body>(?:  - [^\n]+\n?)*)", text)
    if not match:
        return None
    return [line.removeprefix("  - ").strip() for line in match.group("body").splitlines()]


def yaml_scalar_value(text: str, key: str) -> str | None:
    match = re.search(rf"(?m)^{re.escape(key)}:\s*(?P<value>[^\n]+)\s*$", text)
    return match.group("value").strip().strip('"\'') if match else None


def contains_private_path_or_secret(text: str) -> bool:
    return bool(
        re.search(
            r"(?:/Users/|(?:^|\s)~/|[A-Za-z]:[\\/]|https?://[^\s]*(?:token|key|secret)=|"
            r"-----BEGIN [^-]+ PRIVATE KEY-----)",
            text,
            re.IGNORECASE,
        )
    )


def valid_portable_token(value: str, *, prefix: str | None = None) -> bool:
    if not (1 <= len(value) <= 128) or not PORTABLE_TOKEN.fullmatch(value) or value in {".", ".."}:
        return False
    return prefix is None or value.startswith(prefix)


def validate_relative_reference(
    root: Path,
    findings: list[Finding],
    source: Path,
    value: str,
    *,
    code: str,
    required_prefix: tuple[str, ...] | None = None,
    must_exist: bool = True,
) -> Path | None:
    try:
        target = portable_metadata_target(root, value, must_exist=must_exist)
    except (ValueError, FileNotFoundError) as error:
        add(findings, root, "error", code, source, f"invalid path {value!r}: {error}")
        return None
    if target is None:
        return None
    if required_prefix is not None:
        relative_parts = target.relative_to(root.resolve()).parts
        if relative_parts[: len(required_prefix)] != required_prefix:
            add(findings, root, "error", code, source, f"path must begin with {'/'.join(required_prefix)}/")
            return None
    return target


def check_required(root: Path, findings: list[Finding]) -> None:
    required = [
        "AGENTS.md",
        "agent-os.yaml",
        "docs/agent-guide.md",
        "docs/state-protocol.md",
        "docs/generic-agent-guide.md",
        "library/guides/cloud-sync.md",
        "library/guides/backup-and-restore.md",
        "library/skills/manifest.json",
        "library/skills/evals.json",
        "library/scripts/agent_os_backup.py",
        "library/scripts/agent_os_state.py",
        "library/scripts/build_release.py",
        "library/scripts/initialize_instance.py",
        "library/scripts/smoke_gitless.py",
        "library/scripts/sync_skill_adapters.py",
    ]
    for name in required:
        path = root / name
        if not path.exists():
            add(findings, root, "error", "required.missing", path, "required Agent-OS file is missing")


def check_portable_tree(root: Path, findings: list[Finding]) -> None:
    """Reject unsafe portable entries even when no current document links to them."""

    ignored_parts = {".git", "__pycache__", ".pytest_cache", ".mypy_cache", ".ruff_cache", ".DS_Store"}
    for path in root.rglob("*"):
        relative_path = path.relative_to(root)
        if ".git" in relative_path.parts:
            continue
        if path.is_symlink():
            add(findings, root, "error", "portable.symlink", path, "portable Agent-OS trees may not contain symlinks")
            continue
        if relative_path.parts and relative_path.parts[0] == "scratch":
            continue
        if any(part in ignored_parts for part in relative_path.parts):
            continue
        if not path.is_file():
            continue
        folded_parts = tuple(part.casefold() for part in relative_path.parts)
        if SENSITIVE_FILE.search(path.name):
            add(findings, root, "error", "privacy.sensitive-file", path, "sensitive filenames belong in external local state")
            continue
        if folded_parts[:2] == ("memory", "sessions") or "transcripts" in folded_parts:
            add(findings, root, "error", "privacy.raw-transcript-path", path, "raw session and transcript files belong in external local state")
            continue
        try:
            data = path.read_bytes()
        except OSError as error:
            add(findings, root, "error", "portable.unreadable", path, f"portable file is unreadable: {error}")
            continue
        if any(pattern.search(data) for pattern in SENSITIVE_CONTENT):
            add(findings, root, "error", "privacy.sensitive-content", path, "credential-like or machine-local content belongs in external local state")


def parse_instance_config(path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    section: str | None = None
    for raw in path.read_text(encoding="utf-8").splitlines():
        if not raw.strip() or raw.lstrip().startswith("#"):
            continue
        if not raw.startswith(" "):
            parsed = KEY_VALUE.match(raw)
            if not parsed:
                continue
            key, value = parsed.group("key"), parsed.group("value").strip().strip('"\'')
            if value:
                if key in values:
                    raise ValueError(f"duplicate configuration field: {key}")
                values[key] = value
                section = None
            else:
                section = key
        elif section and raw.startswith("  "):
            parsed = KEY_VALUE.match(raw.strip())
            if parsed:
                key = f"{section}.{parsed.group('key')}"
                if key in values:
                    raise ValueError(f"duplicate configuration field: {key}")
                values[key] = parsed.group("value").strip().strip('"\'')
    return values


def check_instance(root: Path, findings: list[Finding]) -> None:
    path = root / "agent-os.yaml"
    if not path.exists():
        return
    try:
        values = parse_instance_config(path)
    except ValueError as error:
        add(findings, root, "error", "instance.config", path, str(error))
        return
    required = {
        "schema_version",
        "distribution.mode",
        "distribution.demo_snapshot_date",
        "instance.id",
        "instance.name",
        "instance.profile",
        "instance.initialized",
        "state.portable_root",
        "state.local_state_key",
        "state.writer_mode",
        "privacy.portable_transcripts",
    }
    missing = required - set(values)
    if missing:
        add(findings, root, "error", "instance.schema", path, f"missing fields: {', '.join(sorted(missing))}")
        return
    unknown = set(values) - required
    if unknown:
        add(findings, root, "error", "instance.schema", path, f"unknown fields: {', '.join(sorted(unknown))}")
        return
    if values["schema_version"] != "1":
        add(findings, root, "error", "instance.schema-version", path, "unsupported schema_version; expected 1")
    try:
        UUID(values["instance.id"])
    except ValueError:
        add(findings, root, "error", "instance.id", path, "instance.id must be a UUID")
    if values["state.portable_root"] != "state":
        add(findings, root, "error", "instance.portable-root", path, "state.portable_root must be state in schema v1")
    if values["state.writer_mode"] != "single-active-writer":
        add(findings, root, "error", "instance.writer-mode", path, "schema v1 supports only single-active-writer")
    key = values["state.local_state_key"]
    if not re.fullmatch(r"[A-Za-z0-9._-]+", key) or key in {".", ".."}:
        add(findings, root, "error", "instance.local-state-key", path, "local-state key must be one portable path component")
    if values["privacy.portable_transcripts"] != "false":
        add(findings, root, "error", "instance.privacy-flag", path, "schema v1 requires privacy.portable_transcripts: false")
    if values["instance.initialized"] not in {"true", "false"}:
        add(findings, root, "error", "instance.initialized", path, "instance.initialized must be true or false")
    mode = values["distribution.mode"]
    if mode not in {"template", "instance"}:
        add(findings, root, "error", "instance.distribution-mode", path, "distribution.mode must be template or instance")
    if (mode == "template") != (values["instance.initialized"] == "false"):
        add(findings, root, "error", "instance.initialization-state", path, "template mode must be uninitialized; instance mode must be initialized")
    try:
        datetime.strptime(values["distribution.demo_snapshot_date"], "%Y-%m-%d")
    except ValueError:
        add(findings, root, "error", "instance.demo-date", path, "distribution.demo_snapshot_date must be YYYY-MM-DD")


def check_markdown_links(root: Path, findings: list[Finding]) -> None:
    ignored = {".git", "__pycache__", ".pytest_cache", ".mypy_cache", ".ruff_cache"}
    files = [
        path for path in root.rglob("*.md")
        if not any(part in ignored for part in path.relative_to(root).parts)
    ]
    for path in files:
        text = path.read_text(encoding="utf-8")
        text = re.sub(r"```.*?```|~~~.*?~~~", "", text, flags=re.DOTALL)
        for match in MARKDOWN_LINK.finditer(text):
            target = match.group("target").split("#", 1)[0]
            if not target or target.startswith(("http://", "https://", "mailto:", "#")):
                continue
            if any(token in target for token in ("{", "}", "<", ">")):
                continue
            if "library/templates" in path.as_posix() and target.strip().lower() in {"url", "path", "path or url"}:
                continue
            try:
                destination = markdown_reference_target(root, path, target)
            except ValueError as error:
                add(findings, root, "error", "reference.nonportable", path, f"{target}: {error}")
                continue
            if not destination.exists():
                add(findings, root, "error", "reference.missing", path, f"relative reference does not exist: {target}")


def check_skills(root: Path, findings: list[Finding]) -> None:
    manifest_path = root / "library/skills/manifest.json"
    if not manifest_path.exists():
        return
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as error:
        add(findings, root, "error", "skills.manifest-json", manifest_path, str(error))
        return
    if manifest.get("schema_version") != 1 or not isinstance(manifest.get("skills"), dict):
        add(findings, root, "error", "skills.manifest-schema", manifest_path, "manifest must use schema_version 1 and a skills object")
        return
    skills = manifest["skills"]
    canonical_root = root / ".agents/skills"
    actual = {
        path.name for path in canonical_root.iterdir()
        if path.is_dir() and (path / "SKILL.md").exists()
    } if canonical_root.exists() else set()
    if actual != set(skills):
        add(
            findings,
            root,
            "error",
            "skills.manifest-set",
            manifest_path,
            f"canonical/manifest mismatch: undeclared={sorted(actual - set(skills))}, missing={sorted(set(skills) - actual)}",
        )
    description_budget = 0
    for name, entry in skills.items():
        if not isinstance(entry, dict) or not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", name):
            add(findings, root, "error", "skills.manifest-entry", manifest_path, f"invalid skill entry: {name!r}")
            continue
        if entry.get("invocation") not in {"model", "user"}:
            add(findings, root, "error", "skills.invocation", manifest_path, f"{name} invocation must be model or user")
        for field in ("permissions", "effects"):
            values = entry.get(field)
            if not isinstance(values, list) or not values or not all(isinstance(value, str) and PORTABLE_TOKEN.fullmatch(value) for value in values):
                add(findings, root, "error", f"skills.{field}", manifest_path, f"{name} {field} must be portable tokens")
        if not valid_portable_token(str(entry.get("confirmation", ""))):
            add(findings, root, "error", "skills.confirmation", manifest_path, f"{name} confirmation must be a portable token")
        source = root / ".agents/skills" / name / "SKILL.md"
        if not source.exists():
            add(findings, root, "error", "skills.source-missing", source, "declared canonical skill is missing")
            continue
        check_exact_frontmatter(
            root,
            findings,
            source,
            {"name", "description"},
            code="skills.frontmatter-schema",
        )
        metadata, _ = parse_frontmatter(source)
        digest = hashlib.sha256(source.read_bytes()).hexdigest()
        if metadata.get("name") != name:
            add(findings, root, "error", "skills.name", source, "frontmatter name must equal directory and manifest name")
        description = metadata.get("description", "")
        description_budget += len(name) + len(description)
        if len(description) < 40:
            add(findings, root, "warning", "skills.description-short", source, "description may not provide enough trigger context")
        openai = source.parent / "agents/openai.yaml"
        neutral = source.parent / "agents/agent-os.yaml"
        claude = root / ".claude/skills" / name / "SKILL.md"
        for generated in (openai, neutral, claude):
            if not generated.exists():
                add(findings, root, "error", "skills.adapter-missing", generated, "generated skill adapter is missing")
        if openai.exists():
            openai_text = openai.read_text(encoding="utf-8")
            expected = str(entry.get("invocation")) == "model"
            actual = "allow_implicit_invocation: true" in openai_text
            if expected != actual:
                add(findings, root, "error", "skills.codex-invocation", openai, "Codex implicit invocation disagrees with manifest")
            if f"${name}" not in openai_text:
                add(findings, root, "error", "skills.default-prompt", openai, "default prompt must reference the exact skill name")
            if str(entry.get("default_prompt")) not in openai_text:
                add(findings, root, "error", "skills.default-prompt", openai, "generated default prompt differs from the manifest")
        if claude.exists():
            claude_text = claude.read_text(encoding="utf-8")
            user_only = "disable-model-invocation: true" in claude_text.split("---", 2)[1]
            if user_only != (entry.get("invocation") == "user"):
                add(findings, root, "error", "skills.claude-invocation", claude, "Claude invocation control disagrees with manifest")
            if f"source-sha256: {digest}" not in claude_text:
                add(findings, root, "error", "skills.claude-drift", claude, "Claude adapter source hash is stale")
        if neutral.exists():
            neutral_text = neutral.read_text(encoding="utf-8")
            if f"source_sha256: {digest}" not in neutral_text:
                add(findings, root, "error", "skills.metadata-drift", neutral, "neutral skill metadata source hash is stale")
            if yaml_list(neutral_text, "permissions") != entry.get("permissions"):
                add(findings, root, "error", "skills.metadata-permissions", neutral, "neutral permissions differ from the manifest")
            if yaml_list(neutral_text, "effects") != entry.get("effects"):
                add(findings, root, "error", "skills.metadata-effects", neutral, "neutral effects differ from the manifest")
            if yaml_scalar_value(neutral_text, "confirmation") != entry.get("confirmation"):
                add(findings, root, "error", "skills.metadata-confirmation", neutral, "neutral confirmation differs from the manifest")
    if description_budget > 4000:
        add(
            findings,
            root,
            "warning",
            "skills.discovery-budget",
            manifest_path,
            f"managed skill names and descriptions use {description_budget} characters; target is <= 4000",
        )
    generated = root / ".claude/skills/.generated.json"
    if generated.exists():
        try:
            registry = json.loads(generated.read_text(encoding="utf-8"))
            if registry.get("schema_version") != 2 or not isinstance(registry.get("skills"), dict):
                raise ValueError("generated registry must use schema_version 2")
            names = set(registry["skills"])
            if names != set(skills):
                add(findings, root, "error", "skills.generated-set", generated, "generated Claude skill set differs from manifest")
            for name, record in registry["skills"].items():
                if not isinstance(record, dict) or set(record) != {"source_sha256", "adapter_sha256"}:
                    raise ValueError(f"invalid ownership record for {name}")
                source = root / ".agents/skills" / name / "SKILL.md"
                adapter = root / ".claude/skills" / name / "SKILL.md"
                if not source.is_file() or not adapter.is_file():
                    continue
                if record["source_sha256"] != hashlib.sha256(source.read_bytes()).hexdigest():
                    add(findings, root, "error", "skills.generated-source-digest", generated, f"source ownership digest is stale for {name}")
                if record["adapter_sha256"] != hashlib.sha256(adapter.read_bytes()).hexdigest():
                    add(findings, root, "error", "skills.generated-adapter-digest", generated, f"adapter was modified outside the generator: {name}")
        except (json.JSONDecodeError, ValueError) as error:
            add(findings, root, "error", "skills.generated-json", generated, str(error))


def check_skill_evals(root: Path, findings: list[Finding]) -> None:
    manifest_path = root / "library/skills/manifest.json"
    evals_path = root / "library/skills/evals.json"
    if not manifest_path.exists() or not evals_path.exists():
        return
    try:
        skills = json.loads(manifest_path.read_text(encoding="utf-8"))["skills"]
        cases = json.loads(evals_path.read_text(encoding="utf-8"))["cases"]
    except (json.JSONDecodeError, KeyError, TypeError) as error:
        add(findings, root, "error", "skills.eval-json", evals_path, str(error))
        return
    ids: set[str] = set()
    coverage: dict[str, set[str]] = {name: set() for name in skills}
    for case in cases:
        case_id = case.get("id")
        name = case.get("expected_skill")
        mode = case.get("mode")
        if not case_id or case_id in ids:
            add(findings, root, "error", "skills.eval-id", evals_path, f"missing or duplicate eval id: {case_id}")
        ids.add(case_id)
        if name not in skills:
            add(findings, root, "error", "skills.eval-skill", evals_path, f"eval references undeclared skill: {name}")
            continue
        if mode not in {"invoke", "do-not-invoke", "explicit"}:
            add(findings, root, "error", "skills.eval-mode", evals_path, f"unsupported eval mode for {case_id}: {mode}")
        coverage[name].add(mode)
        if not case.get("prompt") or not case.get("assertions"):
            add(findings, root, "error", "skills.eval-content", evals_path, f"eval needs a prompt and assertions: {case_id}")
    for name, entry in skills.items():
        required_modes = {"invoke", "do-not-invoke"} if entry.get("invocation") == "model" else {"explicit", "do-not-invoke"}
        missing = required_modes - coverage[name]
        if missing:
            add(findings, root, "error", "skills.eval-coverage", evals_path, f"{name} lacks eval modes: {', '.join(sorted(missing))}")


def check_workstreams(root: Path, findings: list[Finding]) -> None:
    workstreams = root / "state/workstreams"
    if not workstreams.exists():
        return
    seen: dict[str, Path] = {}
    required = {"id", "status", "revision", "created_at", "updated_at", "binder", "plan"}
    required_sections = ["Objective", "Current Truth", "Open Decisions", "Artifact Index", "Verification", "One Next Action"]
    for candidate in workstreams.rglob("*"):
        if not candidate.is_file() and not candidate.is_symlink():
            continue
        relative_candidate = candidate.relative_to(workstreams)
        if relative_candidate == Path("README.md"):
            continue
        canonical = (
            len(relative_candidate.parts) == 2
            and relative_candidate.name == "WORKSTREAM.md"
            and re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", relative_candidate.parts[0])
        )
        if canonical:
            continue
        if CONFLICT_NAME.search(candidate.name) or candidate.name.casefold().startswith("workstream"):
            add(findings, root, "error", "cloud.workstream-duplicate", candidate, "possible provider-created workstream duplicate must be preserved and reconciled")
        else:
            add(findings, root, "error", "state.unexpected-workstream-file", candidate, "only state/workstreams/README.md and <slug>/WORKSTREAM.md are allowed")
    for path in workstreams.rglob("WORKSTREAM.md"):
        relative_workstream = path.relative_to(root)
        if len(relative_workstream.parts) != 4 or relative_workstream.parts[:2] != ("state", "workstreams"):
            add(findings, root, "error", "state.workstream-path", path, "workstream must live at state/workstreams/<slug>/WORKSTREAM.md")
        check_exact_frontmatter(root, findings, path, required, code="state.workstream-frontmatter")
        metadata, body = parse_frontmatter(path)
        missing = required - set(metadata)
        if missing:
            add(findings, root, "error", "state.workstream-schema", path, f"missing fields: {', '.join(sorted(missing))}")
        artifact_id = metadata.get("id")
        if artifact_id:
            if not WORKSTREAM_ID.fullmatch(artifact_id):
                add(findings, root, "error", "state.workstream-id", path, "id must be a stable ws- identifier independent of its folder name")
            if artifact_id in seen:
                add(findings, root, "error", "state.duplicate-id", path, f"duplicate ID also used by {relative(seen[artifact_id], root)}")
            seen[artifact_id] = path
        if metadata.get("status") and metadata["status"] not in {"active", "parked", "blocked", "closed"}:
            add(findings, root, "error", "state.workstream-status", path, "status must be active, parked, blocked, or closed")
        revision = metadata.get("revision", "")
        if not revision.isdigit() or int(revision) < 1:
            add(findings, root, "error", "state.workstream-revision", path, "revision must be a positive integer")
        created = parse_utc_timestamp(metadata.get("created_at", ""))
        updated = parse_utc_timestamp(metadata.get("updated_at", ""))
        if created is None or updated is None:
            add(findings, root, "error", "state.workstream-time", path, "created_at and updated_at must be UTC RFC 3339 timestamps")
        elif created > updated:
            add(findings, root, "error", "state.workstream-time-order", path, "created_at may not be later than updated_at")
        for field in ("binder", "plan"):
            value = metadata.get(field, "")
            try:
                portable_metadata_target(root, value)
            except (ValueError, FileNotFoundError) as error:
                add(findings, root, "error", f"state.{field}-link", path, f"invalid {field} path {value!r}: {error}")
        words = len(re.findall(r"\b\w+\b", body))
        if words > 2000:
            add(findings, root, "warning", "state.workstream-size", path, f"workstream has {words} words; warning threshold is 2000")
        headings = re.findall(r"^##\s+(.+?)\s*$", body, re.MULTILINE)
        if headings != required_sections:
            add(findings, root, "error", "state.workstream-sections", path, f"required section order is: {', '.join(required_sections)}")
            continue
        content = sections(body)
        for name in required_sections:
            if not content.get(name):
                add(findings, root, "error", "state.workstream-empty-section", path, f"section must not be empty: {name}")
        next_action = content.get("One Next Action", "").strip()
        if len(next_action) > 500 or len(re.findall(r"(?m)^\s*(?:[-*]|\d+[.)])\s+", next_action)) > 1:
            add(findings, root, "error", "state.next-action-cardinality", path, "One Next Action must contain one concise action, not a list")
        if metadata.get("status") == "closed":
            if next_action != "None — closed.":
                add(findings, root, "error", "state.closed-sentinel", path, "closed workstreams must use exactly: None — closed.")
        elif next_action.lower().startswith("none"):
            add(findings, root, "error", "state.next-action-missing", path, "non-closed workstreams require one executable next action")
        for line in content.get("Artifact Index", "").splitlines():
            match = re.match(r"^\s*-\s+`?(?P<target>[^`\s]+)`?\s+(?:—|--|-)", line)
            if not match:
                continue
            value = match.group("target")
            try:
                portable_metadata_target(root, value)
            except (ValueError, FileNotFoundError) as error:
                add(findings, root, "error", "state.artifact-link", path, f"invalid artifact reference {value!r}: {error}")


def check_binders(root: Path, findings: list[Finding]) -> None:
    desk = root / "desk"
    if not desk.exists():
        return
    required = {"schema_version", "id", "status", "started_at", "workstream"}
    required_sections = ["Project", "Purpose", "Durable Context", "Artifacts", "Active State"]
    seen: dict[str, Path] = {}
    for path in desk.rglob("BINDER.md"):
        check_exact_frontmatter(root, findings, path, required, code="binder.frontmatter-schema")
        metadata, body = parse_frontmatter(path)
        missing = required - set(metadata)
        if missing:
            add(findings, root, "error", "binder.schema", path, f"missing fields: {', '.join(sorted(missing))}")
        expected_id = f"binder-{path.parent.name}"
        binder_id = metadata.get("id", "")
        if binder_id != expected_id or not BINDER_ID.fullmatch(binder_id):
            add(findings, root, "error", "binder.id", path, f"id must be {expected_id}")
        elif binder_id in seen:
            add(findings, root, "error", "binder.duplicate-id", path, f"duplicate ID also used by {relative(seen[binder_id], root)}")
        else:
            seen[binder_id] = path
        if metadata.get("schema_version") != "1":
            add(findings, root, "error", "binder.schema-version", path, "schema_version must be 1")
        status = metadata.get("status", "")
        if status not in {"active", "parked", "closed"}:
            add(findings, root, "error", "binder.status", path, "status must be active, parked, or closed")
        try:
            datetime.strptime(metadata.get("started_at", ""), "%Y-%m-%d")
        except ValueError:
            add(findings, root, "error", "binder.started-at", path, "started_at must be YYYY-MM-DD")
        workstream_value = metadata.get("workstream", "")
        workstream = validate_relative_reference(
            root,
            findings,
            path,
            workstream_value,
            code="binder.workstream-link",
            required_prefix=("state", "workstreams"),
        )
        if status in {"active", "parked"} and workstream is None:
            add(findings, root, "error", "binder.workstream-required", path, "active and parked binders require a workstream")
        if status == "closed" and workstream is not None:
            add(findings, root, "error", "binder.closed-workstream", path, "closed binders use workstream: null")
        if workstream is not None:
            relative_workstream = workstream.relative_to(root.resolve())
            if len(relative_workstream.parts) != 4 or relative_workstream.parts[:2] != ("state", "workstreams") or workstream.name != "WORKSTREAM.md" or not workstream.is_file():
                add(findings, root, "error", "binder.workstream-link", path, "workstream must name a WORKSTREAM.md file")
                continue
            workstream_metadata, _ = parse_frontmatter(workstream)
            expected_binder = path.relative_to(root).as_posix()
            if workstream_metadata.get("binder") != expected_binder:
                add(findings, root, "error", "binder.workstream-backlink", path, "linked workstream must point back to this binder")
        headings = re.findall(r"^##\s+(.+?)\s*$", body, re.MULTILINE)
        if headings != required_sections:
            add(findings, root, "error", "binder.sections", path, f"required section order is: {', '.join(required_sections)}")
            continue
        content = sections(body)
        for name in required_sections:
            if not content.get(name):
                add(findings, root, "error", "binder.empty-section", path, f"section must not be empty: {name}")
        for line in content.get("Artifacts", "").splitlines():
            match = re.match(r"^\s*-\s+`(?P<target>[^`]+)`\s+(?:—|--|-)", line)
            if not match:
                continue
            value = match.group("target")
            try:
                destination = markdown_reference_target(root, path, value)
            except ValueError as error:
                add(findings, root, "error", "binder.artifact-link", path, f"invalid artifact path {value!r}: {error}")
                continue
            if not destination.exists() or not destination.is_file():
                add(findings, root, "error", "binder.artifact-link", path, f"artifact does not exist: {value}")


def check_receipts(root: Path, findings: list[Finding]) -> None:
    receipts = root / "state/receipts"
    if not receipts.exists():
        return
    required = {
        "schema_version",
        "event_id",
        "artifact_id",
        "artifact_path",
        "operation",
        "parent_revision",
        "result_revision",
        "occurred_at",
        "runtime",
        "device_id",
        "outcome",
    }
    seen: dict[str, Path] = {}
    for path in receipts.rglob("*.md"):
        if path.name.lower() == "readme.md" or path.name.startswith("_"):
            continue
        metadata, body = parse_frontmatter(path)
        operation = metadata.get("operation", "")
        expected_fields = set(required)
        if operation == "consume-handoff":
            expected_fields.update({"handoff_id", "handoff_path"})
        check_exact_frontmatter(root, findings, path, expected_fields, code="state.receipt-frontmatter")
        missing = required - set(metadata)
        if missing:
            add(findings, root, "error", "state.receipt-schema", path, f"missing fields: {', '.join(sorted(missing))}")
        if metadata.get("schema_version") != "1":
            add(findings, root, "error", "state.receipt-schema-version", path, "schema_version must be 1")
        event_id = metadata.get("event_id", "")
        if event_id:
            if not EVENT_ID.fullmatch(event_id):
                add(findings, root, "error", "state.receipt-event-id", path, "event_id must be evt- followed by a UUID")
            else:
                try:
                    UUID(event_id.removeprefix("evt-"))
                except ValueError:
                    add(findings, root, "error", "state.receipt-event-id", path, "event_id UUID is invalid")
            if event_id in seen:
                add(findings, root, "error", "state.duplicate-event", path, f"duplicate event also used by {relative(seen[event_id], root)}")
            seen[event_id] = path
        artifact_id = metadata.get("artifact_id", "")
        if not WORKSTREAM_ID.fullmatch(artifact_id):
            add(findings, root, "error", "state.receipt-artifact-id", path, "artifact_id must be a stable ws- identifier")
        artifact_value = metadata.get("artifact_path", "")
        outcome = metadata.get("outcome", "")
        artifact_may_be_absent = operation == "create" and outcome in {"failed", "partial"}
        artifact = validate_relative_reference(
            root,
            findings,
            path,
            artifact_value,
            code="state.receipt-artifact-path",
            required_prefix=("state", "workstreams"),
            must_exist=not artifact_may_be_absent,
        )
        if artifact is not None:
            relative_artifact = artifact.relative_to(root.resolve())
            if len(relative_artifact.parts) != 4 or relative_artifact.parts[:2] != ("state", "workstreams") or relative_artifact.name != "WORKSTREAM.md":
                add(findings, root, "error", "state.receipt-artifact-path", path, "artifact path must name state/workstreams/<slug>/WORKSTREAM.md")
            elif artifact.is_file():
                workstream_metadata, _ = parse_frontmatter(artifact)
                if workstream_metadata.get("id") != artifact_id:
                    add(findings, root, "error", "state.receipt-artifact-id", path, "artifact_id must match the canonical workstream, independent of its folder name")
        if operation not in RECEIPT_OPERATIONS:
            add(findings, root, "error", "state.receipt-operation", path, f"unsupported operation: {operation}")
        parent_value = metadata.get("parent_revision", "")
        result_value = metadata.get("result_revision", "")
        parent = int(parent_value) if parent_value.isdigit() else None
        result = int(result_value) if result_value.isdigit() else None
        if parent is None or result is None:
            add(findings, root, "error", "state.receipt-revision", path, "parent_revision and result_revision must be non-negative integers")
        if outcome not in OUTCOMES:
            add(findings, root, "error", "state.receipt-outcome", path, "outcome must be succeeded, failed, or partial")
        if parent is not None and result is not None and operation in RECEIPT_OPERATIONS and outcome in OUTCOMES:
            if operation == "create":
                if outcome == "succeeded":
                    allowed = (parent, result) == (0, 1)
                elif outcome == "failed":
                    allowed = (parent, result) == (0, 0)
                else:
                    allowed = parent == 0 and result in {0, 1}
            elif operation == "consume-handoff":
                allowed = result == parent
            elif outcome == "succeeded":
                allowed = result == parent + 1
            elif outcome == "failed":
                allowed = result == parent
            else:
                allowed = result in {parent, parent + 1}
            if not allowed:
                add(findings, root, "error", "state.receipt-transition", path, "revision transition is inconsistent with operation and outcome")
            if outcome == "succeeded" and artifact is not None:
                workstream_metadata, _ = parse_frontmatter(artifact)
                current = workstream_metadata.get("revision", "")
                if current.isdigit() and int(current) < result:
                    add(findings, root, "error", "state.receipt-future-revision", path, "receipt result revision is newer than the canonical workstream")
        if operation == "consume-handoff":
            handoff_id = metadata.get("handoff_id", "")
            handoff_value = metadata.get("handoff_path", "")
            if not HANDOFF_ID.fullmatch(handoff_id):
                add(findings, root, "error", "state.receipt-handoff-id", path, "consume-handoff requires handoff_id followed by a UUID")
            handoff = validate_relative_reference(
                root,
                findings,
                path,
                handoff_value,
                code="state.receipt-handoff-path",
                required_prefix=("state", "handoffs"),
            )
            if handoff is not None:
                handoff_relative = handoff.relative_to(root.resolve())
                if (
                    len(handoff_relative.parts) != 4
                    or handoff_relative.parts[:2] != ("state", "handoffs")
                    or handoff_relative.parent.name != artifact_id
                    or not handoff.is_file()
                ):
                    add(findings, root, "error", "state.receipt-handoff-path", path, "handoff_path must name a handoff beneath state/handoffs/<artifact-id>/")
                else:
                    handoff_metadata, _ = parse_frontmatter(handoff)
                    if handoff_metadata.get("handoff_id") != handoff_id or handoff_metadata.get("workstream_id") != artifact_id:
                        add(findings, root, "error", "state.receipt-handoff-match", path, "handoff_id, handoff_path, and artifact_id must identify the same handoff")
        occurred_value = metadata.get("occurred_at", "")
        occurred = parse_utc_timestamp(occurred_value)
        if occurred is None:
            add(findings, root, "error", "state.receipt-time", path, "occurred_at must be a UTC RFC 3339 timestamp")
        else:
            expected_parent = Path(occurred.strftime("%Y"), occurred.strftime("%m"))
            actual_parent = path.parent.relative_to(receipts)
            expected_name = f"{occurred.strftime('%Y%m%dT%H%M%SZ')}-{event_id}.md"
            if actual_parent != expected_parent or path.name != expected_name:
                add(findings, root, "error", "state.receipt-filename", path, "receipt directory and filename must match occurred_at and event_id")
        runtime = metadata.get("runtime", "")
        device = metadata.get("device_id", "")
        if not valid_portable_token(runtime):
            add(findings, root, "error", "state.receipt-runtime", path, "runtime must be a short portable token")
        if not valid_portable_token(device, prefix="device-"):
            add(findings, root, "error", "state.receipt-device", path, "device_id must be a pseudonymous device- token")
        if len(body.strip()) > 800:
            add(findings, root, "warning", "state.receipt-body", path, "receipt body is unusually large; receipts are evidence, not snapshots")
        if contains_private_path_or_secret(body):
            add(findings, root, "error", "privacy.receipt-content", path, "receipt contains a machine path or credential-like content")


def check_handoffs(root: Path, findings: list[Finding]) -> None:
    handoffs = root / "state/handoffs"
    if not handoffs.exists():
        return
    workstream_revisions: dict[str, int] = {}
    for workstream in (root / "state/workstreams").rglob("WORKSTREAM.md") if (root / "state/workstreams").exists() else []:
        metadata, _ = parse_frontmatter(workstream)
        if metadata.get("id") and metadata.get("revision", "").isdigit():
            workstream_revisions[metadata["id"]] = int(metadata["revision"])
    required = {
        "schema_version",
        "handoff_id",
        "workstream_id",
        "base_revision",
        "created_at",
        "created_by_runtime",
        "target",
    }
    required_sections = [
        "Boundary",
        "Base Snapshot",
        "Boundary Delta",
        "Artifact References",
        "Risks and Approvals",
        "Suggested Skills",
        "Receiver First Action",
    ]
    seen: dict[str, Path] = {}
    for path in handoffs.rglob("*.md"):
        if path.name.lower() == "readme.md" or path.name.startswith("_"):
            continue
        check_exact_frontmatter(root, findings, path, required, code="state.handoff-frontmatter")
        metadata, body = parse_frontmatter(path)
        missing = required - set(metadata)
        if missing:
            add(findings, root, "error", "state.handoff-schema", path, f"missing fields: {', '.join(sorted(missing))}")
        if metadata.get("schema_version") != "1":
            add(findings, root, "error", "state.handoff-schema-version", path, "schema_version must be 1")
        handoff_id = metadata.get("handoff_id", "")
        if handoff_id:
            if not HANDOFF_ID.fullmatch(handoff_id):
                add(findings, root, "error", "state.handoff-id", path, "handoff_id must be handoff- followed by a UUID")
            if handoff_id in seen:
                add(findings, root, "error", "state.duplicate-handoff", path, f"duplicate handoff also used by {relative(seen[handoff_id], root)}")
            seen[handoff_id] = path
        base = metadata.get("base_revision", "")
        workstream_id = metadata.get("workstream_id", "")
        if not WORKSTREAM_ID.fullmatch(workstream_id):
            add(findings, root, "error", "state.handoff-workstream", path, "workstream_id must be a stable ws- identifier")
        elif workstream_id not in workstream_revisions:
            add(findings, root, "error", "state.handoff-orphan", path, "handoff references no canonical workstream")
        if not base.isdigit() or int(base) < 1:
            add(findings, root, "error", "state.handoff-revision", path, "base_revision must be a positive integer")
        elif workstream_id in workstream_revisions:
            if int(base) > workstream_revisions[workstream_id]:
                add(findings, root, "error", "state.future-handoff", path, "handoff base revision is newer than the current workstream")
            elif int(base) < workstream_revisions[workstream_id]:
                add(findings, root, "warning", "state.stale-handoff", path, "handoff is historical because its base revision is older than current state")
        created_value = metadata.get("created_at", "")
        created = parse_utc_timestamp(created_value)
        if created is None:
            add(findings, root, "error", "state.handoff-time", path, "created_at must be a UTC RFC 3339 timestamp")
        else:
            expected_parent = handoffs / workstream_id
            expected_name = f"{created.strftime('%Y%m%dT%H%M%SZ')}-{handoff_id}.md"
            if path.parent != expected_parent or path.name != expected_name:
                add(findings, root, "error", "state.handoff-filename", path, "handoff directory and filename must match workstream_id, created_at, and handoff_id")
        for field in ("created_by_runtime", "target"):
            if not valid_portable_token(metadata.get(field, "")):
                add(findings, root, "error", f"state.handoff-{field}", path, f"{field} must be a short portable token")
        headings = re.findall(r"^##\s+(.+?)\s*$", body, re.MULTILINE)
        if headings != required_sections:
            add(findings, root, "error", "state.handoff-sections", path, f"required section order is: {', '.join(required_sections)}")
            continue
        content = sections(body)
        for name in required_sections:
            if not content.get(name):
                add(findings, root, "error", "state.handoff-empty-section", path, f"section must not be empty: {name}")
        base_snapshot = content.get("Base Snapshot", "")
        if workstream_id not in base_snapshot or (base.isdigit() and f"revision {base}" not in base_snapshot.lower()):
            add(findings, root, "error", "state.handoff-base-snapshot", path, "Base Snapshot must name the workstream ID and exact base revision")
        first_action = content.get("Receiver First Action", "")
        if len(first_action) > 500 or len(re.findall(r"(?m)^\s*(?:[-*]|\d+[.)])\s+", first_action)) > 1:
            add(findings, root, "error", "state.handoff-first-action", path, "Receiver First Action must contain one concise action")
        for line in content.get("Artifact References", "").splitlines():
            match = re.match(r"^\s*-\s+`?(?P<target>[^`\s]+)`?\s+(?:—|--|-)", line)
            if not match:
                continue
            value = match.group("target")
            try:
                portable_metadata_target(root, value)
            except (ValueError, FileNotFoundError) as error:
                add(findings, root, "error", "state.handoff-artifact-link", path, f"invalid artifact reference {value!r}: {error}")
        if contains_private_path_or_secret(body):
            add(findings, root, "error", "privacy.handoff-content", path, "handoff contains a machine path or credential-like URL")


def check_conflicts(root: Path, findings: list[Finding]) -> None:
    ignored = {".git", "__pycache__", ".pytest_cache"}
    for path in root.rglob("*"):
        if any(part in ignored for part in path.parts):
            continue
        if CONFLICT_NAME.search(path.name):
            add(findings, root, "error", "cloud.conflicted-copy", path, "cloud provider conflict copy requires manual reconciliation")
        elif path.is_file() and PARTIAL_NAME.search(path.name):
            add(findings, root, "warning", "write.partial", path, "partial or temporary file may indicate an interrupted write")


def check_privacy(root: Path, findings: list[Finding]) -> None:
    roots = [
        root / ".agents",
        root / ".claude",
        root / "areas",
        root / "desk",
        root / "docs",
        root / "library",
        root / "memory",
        root / "state",
        root / "AGENTS.md",
        root / "README.md",
        root / "agent-os.yaml",
    ]
    allowed_legacy = {root / "library/guides/migrating-from-work-os.md"}
    validator_sources = {
        root / "library/scripts/agent_os_doctor.py",
        root / "library/scripts/audit_public_hygiene.py",
    }
    patterns = {
        "privacy.absolute-user": re.compile(r"/Users/[A-Za-z0-9._-]+/"),
        "privacy.personal-email": re.compile(r"\balex@mainstay\.io\b", re.IGNORECASE),
        "identity.legacy-name": re.compile(r"\bwork-os\b", re.IGNORECASE),
        "identity.legacy-state": re.compile(r"\bcc_state\b"),
    }
    files: list[Path] = []
    for candidate in roots:
        if candidate.is_file():
            files.append(candidate)
        elif candidate.exists():
            files.extend(path for path in candidate.rglob("*") if path.is_file() and ".git" not in path.parts)
    for path in files:
        if path.suffix not in {"", ".md", ".py", ".sh", ".json", ".yaml", ".yml", ".toml"}:
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            continue
        for code, pattern in patterns.items():
            if code.startswith("identity.legacy") and path in allowed_legacy:
                continue
            if code == "privacy.absolute-user" and (path in validator_sources or "tests" in path.parts):
                continue
            offending = [
                line
                for line in text.splitlines()
                if pattern.search(line) and "migrating-from-work-os.md" not in line
            ]
            if offending:
                add(findings, root, "error", code, path, f"forbidden portable content matched {pattern.pattern}")
    config = root / "agent-os.yaml"
    if config.exists():
        try:
            values = parse_instance_config(config)
        except ValueError:
            return
        if values.get("privacy.portable_transcripts") == "false":
            portable_sessions = root / "memory/sessions"
            if portable_sessions.exists() and any(path.is_file() for path in portable_sessions.rglob("*")):
                add(findings, root, "error", "privacy.portable-transcripts", portable_sessions, "portable transcripts are disabled but memory/sessions contains files")


def check_local_boundary(root: Path, findings: list[Finding]) -> None:
    configured = os.environ.get("AGENT_OS_LOCAL_STATE")
    if not configured:
        return
    local = Path(configured).expanduser().resolve()
    try:
        local.relative_to(root.resolve())
    except ValueError:
        return
    add(findings, root, "error", "privacy.local-inside-portable", local, "local state must resolve outside the portable Agent-OS root")


def run(root: Path) -> list[Finding]:
    findings: list[Finding] = []
    check_required(root, findings)
    check_portable_tree(root, findings)
    check_instance(root, findings)
    check_markdown_links(root, findings)
    check_skills(root, findings)
    check_skill_evals(root, findings)
    check_workstreams(root, findings)
    check_binders(root, findings)
    check_receipts(root, findings)
    check_handoffs(root, findings)
    check_conflicts(root, findings)
    check_privacy(root, findings)
    check_local_boundary(root, findings)
    return sorted(findings, key=lambda item: (item.severity != "error", item.code, item.path))


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, default=Path.cwd())
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--strict", action="store_true", help="treat warnings as failures")
    args = parser.parse_args()
    root = args.root.resolve()
    findings = run(root)
    if args.json:
        print(json.dumps({"root": str(root), "findings": [asdict(item) for item in findings]}, indent=2))
    elif findings:
        for item in findings:
            print(f"{item.severity.upper():7} {item.code:30} {item.path}: {item.message}")
        errors = sum(item.severity == "error" for item in findings)
        warnings = sum(item.severity == "warning" for item in findings)
        print(f"\n{errors} error(s), {warnings} warning(s)")
    else:
        print("Agent-OS doctor: healthy")
    return 1 if any(item.severity == "error" or (args.strict and item.severity == "warning") for item in findings) else 0


if __name__ == "__main__":
    sys.exit(main())
