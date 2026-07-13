#!/usr/bin/env python3
"""Generate runtime skill adapters from canonical .agents/skills sources."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import tempfile
from pathlib import Path


FRONTMATTER = re.compile(r"\A---\n(?P<meta>.*?)\n---\n(?P<body>.*)\Z", re.DOTALL)
NAME = re.compile(r"^name:\s*(?P<value>[^\n]+)$", re.MULTILINE)
DESCRIPTION = re.compile(r"^description:\s*(?P<value>[^\n]+)$", re.MULTILINE)
SAFE_SKILL_NAME = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
GENERATED_MARKER = re.compile(
    r"<!-- Generated from \.agents/skills/(?P<name>[a-z0-9-]+)/SKILL\.md; "
    r"source-sha256: (?P<digest>[0-9a-f]{64})\. -->"
)


def atomic_write(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=path.parent, delete=False) as handle:
        handle.write(content)
        handle.flush()
        os.fsync(handle.fileno())
        temporary = Path(handle.name)
    os.chmod(temporary, 0o644)
    temporary.replace(path)


def assert_no_symlink_path(root: Path, path: Path) -> None:
    resolved_root = root.resolve()
    try:
        relative = path.absolute().relative_to(resolved_root)
    except ValueError as error:
        raise ValueError(f"generated path escapes the Agent-OS root: {path}") from error
    cursor = resolved_root
    for part in relative.parts:
        cursor = cursor / part
        if cursor.is_symlink():
            raise ValueError(f"generated path may not traverse a symlink: {cursor}")


def contained_adapter_path(root: Path, name: str) -> Path:
    if not SAFE_SKILL_NAME.fullmatch(name):
        raise ValueError(f"invalid managed skill name: {name!r}")
    skill_root = root / ".claude/skills"
    candidate = skill_root / name / "SKILL.md"
    resolved_root = skill_root.resolve()
    assert_no_symlink_path(root, candidate)
    try:
        resolved_root.relative_to(root.resolve())
    except ValueError as error:
        raise ValueError(".claude/skills resolves outside the Agent-OS root") from error
    try:
        candidate.resolve().relative_to(resolved_root)
    except ValueError as error:
        raise ValueError(f"generated adapter path escapes .claude/skills: {candidate}") from error
    return candidate


def is_managed_adapter(path: Path, name: str, record: dict[str, str] | None) -> bool:
    if not record or not path.is_file() or path.is_symlink():
        return False
    source_digest = record.get("source_sha256", "")
    adapter_digest = record.get("adapter_sha256", "")
    if not re.fullmatch(r"[0-9a-f]{64}", source_digest) or not re.fullmatch(r"[0-9a-f]{64}", adapter_digest):
        return False
    content = path.read_bytes()
    match = GENERATED_MARKER.search(content.decode("utf-8"))
    return bool(
        match
        and match.group("name") == name
        and match.group("digest") == source_digest
        and hashlib.sha256(content).hexdigest() == adapter_digest
    )


def quote(value: str) -> str:
    return json.dumps(value, ensure_ascii=False)


def parse_skill(path: Path) -> tuple[str, str, str]:
    content = path.read_text(encoding="utf-8")
    match = FRONTMATTER.match(content)
    if not match:
        raise ValueError(f"{path}: expected YAML frontmatter")
    metadata = match.group("meta")
    name = NAME.search(metadata)
    description = DESCRIPTION.search(metadata)
    if not name or not description:
        raise ValueError(f"{path}: frontmatter needs name and description")
    extra = [line for line in metadata.splitlines() if line and not line.startswith(("name:", "description:"))]
    if extra:
        raise ValueError(f"{path}: canonical frontmatter has unsupported fields: {extra}")
    return name.group("value").strip(), description.group("value").strip(), match.group("body")


def render_openai(name: str, entry: dict[str, object]) -> str:
    implicit = "true" if entry["invocation"] == "model" else "false"
    return (
        "interface:\n"
        f"  display_name: {quote(str(entry['display_name']))}\n"
        f"  short_description: {quote(str(entry['short_description']))}\n"
        f"  default_prompt: {quote(str(entry['default_prompt']))}\n"
        "policy:\n"
        f"  allow_implicit_invocation: {implicit}\n"
    )


def render_agent_os(name: str, entry: dict[str, object], digest: str) -> str:
    permissions = "\n".join(f"  - {value}" for value in entry.get("permissions", []))
    effects = "\n".join(f"  - {value}" for value in entry.get("effects", []))
    return (
        "schema_version: 1\n"
        f"id: {name}\n"
        f"version: {entry['version']}\n"
        f"invocation: {entry['invocation']}\n"
        f"source: {entry['source']}\n"
        f"source_sha256: {digest}\n"
        "permissions:\n"
        f"{permissions}\n"
        "effects:\n"
        f"{effects}\n"
        f"confirmation: {entry['confirmation']}\n"
    )


def render_claude(name: str, description: str, body: str, invocation: str, digest: str) -> str:
    control = "disable-model-invocation: true\n" if invocation == "user" else ""
    return (
        "---\n"
        f"name: {name}\n"
        f"description: {description}\n"
        f"{control}"
        "---\n"
        f"<!-- Generated from .agents/skills/{name}/SKILL.md; source-sha256: {digest}. -->\n\n"
        f"{body}"
    )


def expected_files(root: Path) -> tuple[dict[Path, str], dict[str, dict[str, str]]]:
    root = root.resolve()
    manifest = json.loads((root / "library/skills/manifest.json").read_text(encoding="utf-8"))
    if manifest.get("schema_version") != 1:
        raise ValueError("unsupported skill manifest schema")
    outputs: dict[Path, str] = {}
    hashes: dict[str, dict[str, str]] = {}
    skills = manifest["skills"]
    source_root = root / ".agents/skills"
    actual: set[str] = set()
    for path in source_root.iterdir():
        if path.is_symlink():
            raise ValueError(f"canonical skill directories may not be symlinks: {path}")
        if path.is_dir() and (path / "SKILL.md").exists():
            actual.add(path.name)
    declared = set(skills)
    if actual != declared:
        raise ValueError(f"skill manifest mismatch: undeclared={sorted(actual - declared)}, missing={sorted(declared - actual)}")
    for skill_name, entry in sorted(skills.items()):
        if not SAFE_SKILL_NAME.fullmatch(skill_name):
            raise ValueError(f"invalid managed skill name: {skill_name!r}")
        if not isinstance(entry, dict) or entry.get("invocation") not in {"model", "user"}:
            raise ValueError(f"{skill_name}: invocation must be model or user")
        for field in ("display_name", "short_description", "default_prompt", "source", "version", "confirmation"):
            if not isinstance(entry.get(field), str) or not entry[field]:
                raise ValueError(f"{skill_name}: manifest field {field} must be a non-empty string")
        for field in ("permissions", "effects"):
            if not isinstance(entry.get(field), list) or not entry[field] or not all(
                isinstance(value, str) and SAFE_SKILL_NAME.fullmatch(value) for value in entry[field]
            ):
                raise ValueError(f"{skill_name}: manifest field {field} must be a non-empty list of portable tokens")
        source = source_root / skill_name / "SKILL.md"
        assert_no_symlink_path(root, source)
        name, description, body = parse_skill(source)
        if name != skill_name:
            raise ValueError(f"{source}: name {name!r} does not match directory")
        digest = hashlib.sha256(source.read_bytes()).hexdigest()
        outputs[source.parent / "agents/openai.yaml"] = render_openai(skill_name, entry)
        outputs[source.parent / "agents/agent-os.yaml"] = render_agent_os(skill_name, entry, digest)
        claude_content = render_claude(
            skill_name, description, body, str(entry["invocation"]), digest
        )
        outputs[root / ".claude/skills" / skill_name / "SKILL.md"] = claude_content
        hashes[skill_name] = {
            "source_sha256": digest,
            "adapter_sha256": hashlib.sha256(claude_content.encode("utf-8")).hexdigest(),
        }
    generated = {"schema_version": 2, "skills": hashes}
    outputs[root / ".claude/skills/.generated.json"] = json.dumps(generated, indent=2, sort_keys=True) + "\n"
    for output in outputs:
        assert_no_symlink_path(root, output)
    return outputs, hashes


def synchronize(root: Path, check: bool) -> int:
    root = root.resolve()
    outputs, hashes = expected_files(root)
    generated_path = root / ".claude/skills/.generated.json"
    assert_no_symlink_path(root, generated_path)
    previous: dict[str, dict[str, str]] = {}
    if generated_path.exists():
        try:
            raw = json.loads(generated_path.read_text(encoding="utf-8"))
            skills = raw.get("skills", {})
            if not isinstance(skills, dict):
                raise ValueError("generated skill registry must map names to source hashes")
            for raw_name, raw_record in skills.items():
                name = str(raw_name)
                if not SAFE_SKILL_NAME.fullmatch(name):
                    raise ValueError("generated skill registry contains an unsafe name")
                if isinstance(raw_record, str):
                    if not re.fullmatch(r"[0-9a-f]{64}", raw_record):
                        raise ValueError("generated skill registry contains an invalid legacy digest")
                    previous[name] = {"source_sha256": raw_record, "adapter_sha256": ""}
                elif isinstance(raw_record, dict):
                    record = {str(key): str(value) for key, value in raw_record.items()}
                    if set(record) != {"source_sha256", "adapter_sha256"} or any(
                        not re.fullmatch(r"[0-9a-f]{64}", value) for value in record.values()
                    ):
                        raise ValueError("generated skill registry contains an invalid ownership record")
                    previous[name] = record
                else:
                    raise ValueError("generated skill registry contains an invalid ownership record")
        except (json.JSONDecodeError, OSError) as error:
            raise ValueError(f"generated skill registry is unreadable: {error}") from error
    differences: list[str] = []
    for path, content in outputs.items():
        if path == generated_path:
            continue
        current = path.read_text(encoding="utf-8") if path.exists() else None
        if current == content:
            continue
        try:
            relative = path.relative_to(root / ".claude/skills")
        except ValueError:
            relative = None
        if relative is not None and path.name == "SKILL.md" and path.exists():
            name = relative.parts[0] if relative.parts else ""
            contained_adapter_path(root, name)
            if not is_managed_adapter(path, name, previous.get(name)):
                raise ValueError(f"refusing to overwrite unowned or modified adapter: {path}")
        differences.append(str(path.relative_to(root)))
        if not check:
            atomic_write(path, content)

    stale = set(previous) - set(hashes)
    for name in sorted(stale):
        stale_file = contained_adapter_path(root, name)
        if stale_file.exists():
            differences.append(str(stale_file.relative_to(root)))
            if not check:
                if not is_managed_adapter(stale_file, name, previous.get(name)):
                    raise ValueError(f"refusing to delete unowned or modified adapter: {stale_file}")
                stale_file.unlink()
                try:
                    stale_file.parent.rmdir()
                except OSError:
                    pass

    registry_content = outputs[generated_path]
    current_registry = generated_path.read_text(encoding="utf-8") if generated_path.exists() else None
    if current_registry != registry_content:
        differences.append(str(generated_path.relative_to(root)))
        if not check:
            atomic_write(generated_path, registry_content)

    if differences:
        action = "would update" if check else "updated"
        print(f"{action} {len(differences)} generated skill adapter(s):")
        for difference in differences:
            print(f"- {difference}")
        return 1 if check else 0
    print("skill adapters are in sync")
    return 0


def adopt_legacy_registry(root: Path) -> int:
    """Explicitly bind a v1 registry to the exact current adapter bytes."""

    root = root.resolve()
    generated_path = root / ".claude/skills/.generated.json"
    assert_no_symlink_path(root, generated_path)
    raw = json.loads(generated_path.read_text(encoding="utf-8"))
    if raw.get("schema_version") != 1 or not isinstance(raw.get("skills"), dict):
        raise ValueError("legacy adoption requires a schema_version 1 generated registry")
    adopted: dict[str, dict[str, str]] = {}
    for raw_name, raw_digest in sorted(raw["skills"].items()):
        name = str(raw_name)
        source_digest = str(raw_digest)
        if not SAFE_SKILL_NAME.fullmatch(name) or not re.fullmatch(r"[0-9a-f]{64}", source_digest):
            raise ValueError("legacy registry contains an unsafe name or digest")
        path = contained_adapter_path(root, name)
        if not path.is_file() or path.is_symlink():
            raise ValueError(f"legacy managed adapter is missing or unsafe: {path}")
        content = path.read_bytes()
        marker = GENERATED_MARKER.search(content.decode("utf-8"))
        if not marker or marker.group("name") != name or marker.group("digest") != source_digest:
            raise ValueError(f"legacy adapter marker does not match registry: {path}")
        adopted[name] = {
            "source_sha256": source_digest,
            "adapter_sha256": hashlib.sha256(content).hexdigest(),
        }
    atomic_write(generated_path, json.dumps({"schema_version": 2, "skills": adopted}, indent=2, sort_keys=True) + "\n")
    print(f"adopted exact bytes for {len(adopted)} legacy generated adapter(s)")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[2])
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--write", action="store_true")
    parser.add_argument("--adopt-legacy-registry", action="store_true")
    args = parser.parse_args()
    if sum((args.check, args.write, args.adopt_legacy_registry)) != 1:
        parser.error("choose exactly one of --check, --write, or --adopt-legacy-registry")
    if args.adopt_legacy_registry:
        return adopt_legacy_registry(args.root.resolve())
    return synchronize(args.root.resolve(), check=args.check)


if __name__ == "__main__":
    raise SystemExit(main())
