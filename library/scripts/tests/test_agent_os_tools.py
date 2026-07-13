from __future__ import annotations

import importlib.util
import io
import json
import os
import stat
import subprocess
import sys
import tarfile
import tempfile
import unittest
import zipfile
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4


ROOT = Path(__file__).resolve().parents[3]


def load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


sync = load("sync_skill_adapters", ROOT / "library/scripts/sync_skill_adapters.py")
doctor = load("agent_os_doctor", ROOT / "library/scripts/agent_os_doctor.py")
backup = load("agent_os_backup", ROOT / "library/scripts/agent_os_backup.py")
state = load("agent_os_state", ROOT / "library/scripts/agent_os_state.py")
session_export = load("export_session", ROOT / "library/scripts/export-session.py")
release = load("build_release", ROOT / "library/scripts/build_release.py")
initialize = load("initialize_instance", ROOT / "library/scripts/initialize_instance.py")


def skill_fixture(root: Path) -> None:
    source = root / ".agents/skills/example"
    source.mkdir(parents=True)
    (source / "SKILL.md").write_text(
        "---\nname: example\ndescription: Use when an example workflow is explicitly requested by the user.\n---\n\n# Example\n",
        encoding="utf-8",
    )
    manifest = {
        "schema_version": 1,
        "skills": {
            "example": {
                "invocation": "model",
                "display_name": "Example",
                "short_description": "Run an example",
                "default_prompt": "Use $example for this example.",
                "source": "test",
                "version": "1.0.0",
                "permissions": ["read-files"],
                "effects": ["workspace-read"],
                "confirmation": "not-required",
            }
        },
    }
    path = root / "library/skills/manifest.json"
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps(manifest), encoding="utf-8")


def write_workstream(
    root: Path,
    *,
    revision: int = 200,
    identifier: str = "ws-test",
    slug: str = "test",
) -> Path:
    path = root / f"state/workstreams/{slug}/WORKSTREAM.md"
    path.parent.mkdir(parents=True)
    path.write_text(
        "---\n"
        f'id: "{identifier}"\n'
        "status: active\n"
        f"revision: {revision}\n"
        'created_at: "2026-01-01T00:00:00Z"\n'
        'updated_at: "2026-07-13T12:00:00Z"\n'
        "binder: null\n"
        "plan: null\n"
        "---\n\n"
        "# Test\n\n"
        "## Objective\n\nTest.\n\n"
        "## Current Truth\n\nReady.\n\n"
        "## Open Decisions\n\nNone.\n\n"
        "## Artifact Index\n\nNone.\n\n"
        "## Verification\n\nVerified.\n\n"
        "## One Next Action\n\nContinue the test.\n",
        encoding="utf-8",
    )
    return path


def write_handoff(root: Path, *, workstream_id: str = "ws-test") -> tuple[Path, str]:
    handoff_id = f"handoff-{uuid4()}"
    created = "2026-07-13T11:00:00Z"
    path = root / f"state/handoffs/{workstream_id}/20260713T110000Z-{handoff_id}.md"
    path.parent.mkdir(parents=True)
    path.write_text(
        "---\n"
        "schema_version: 1\n"
        f'handoff_id: "{handoff_id}"\n'
        f'workstream_id: "{workstream_id}"\n'
        "base_revision: 2\n"
        f'created_at: "{created}"\n'
        'created_by_runtime: "test"\n'
        'target: "any"\n'
        "---\n\n"
        "# Handoff\n\n"
        "## Boundary\n\nTest boundary.\n\n"
        f"## Base Snapshot\n\n- `{workstream_id}` at revision 2\n\n"
        "## Boundary Delta\n\nNone.\n\n"
        "## Artifact References\n\nNone.\n\n"
        "## Risks and Approvals\n\nNone.\n\n"
        "## Suggested Skills\n\nNone.\n\n"
        "## Receiver First Action\n\nRead the workstream.\n",
        encoding="utf-8",
    )
    return path, handoff_id


class SkillAdapterTests(unittest.TestCase):
    def test_repository_adapters_are_current(self) -> None:
        self.assertEqual(sync.synchronize(ROOT, check=True), 0)

    def test_modified_managed_adapter_is_never_overwritten_or_deleted(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            skill_fixture(root)
            self.assertEqual(sync.synchronize(root, check=False), 0)
            adapter = root / ".claude/skills/example/SKILL.md"
            adapter.write_text(adapter.read_text(encoding="utf-8") + "\nuser customization\n", encoding="utf-8")
            source = root / ".agents/skills/example/SKILL.md"
            source.write_text(source.read_text(encoding="utf-8") + "\nChanged source.\n", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "modified adapter"):
                sync.synchronize(root, check=False)
            source.unlink()
            (root / "library/skills/manifest.json").write_text(
                json.dumps({"schema_version": 1, "skills": {}}), encoding="utf-8"
            )
            with self.assertRaisesRegex(ValueError, "modified adapter"):
                sync.synchronize(root, check=False)
            self.assertIn("user customization", adapter.read_text(encoding="utf-8"))

    def test_unowned_adapter_and_manifest_traversal_are_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            skill_fixture(root)
            adapter = root / ".claude/skills/example/SKILL.md"
            adapter.parent.mkdir(parents=True)
            adapter.write_text("unowned", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "unowned"):
                sync.synchronize(root, check=False)
            manifest = json.loads((root / "library/skills/manifest.json").read_text(encoding="utf-8"))
            manifest["skills"]["../escape"] = manifest["skills"].pop("example")
            (root / "library/skills/manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
            with self.assertRaises(ValueError):
                sync.expected_files(root)

    def test_generated_metadata_symlink_escape_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            root = base / "root"
            root.mkdir()
            skill_fixture(root)
            outside = base / "outside"
            outside.mkdir()
            agents = root / ".agents/skills/example/agents"
            agents.symlink_to(outside, target_is_directory=True)
            with self.assertRaisesRegex(ValueError, "symlink"):
                sync.expected_files(root)
            self.assertFalse((outside / "openai.yaml").exists())

    def test_invocation_controls_match_manifest(self) -> None:
        manifest = json.loads((ROOT / "library/skills/manifest.json").read_text(encoding="utf-8"))["skills"]
        for name, entry in manifest.items():
            openai = (ROOT / ".agents/skills" / name / "agents/openai.yaml").read_text(encoding="utf-8")
            claude = (ROOT / ".claude/skills" / name / "SKILL.md").read_text(encoding="utf-8")
            self.assertEqual("allow_implicit_invocation: true" in openai, entry["invocation"] == "model")
            self.assertEqual("disable-model-invocation: true" in claude.split("---", 2)[1], entry["invocation"] == "user")
            self.assertIn(f"${name}", openai)

    def test_generated_files_are_portable_readable(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "generated.yaml"
            sync.atomic_write(path, "value: true\n")
            self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o644)


class DoctorTests(unittest.TestCase):
    def test_missing_reference_and_escape_are_reported(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            path = root / "desk/example/note.md"
            path.parent.mkdir(parents=True)
            path.write_text("[Missing](missing.md)\n[Escape](../../../outside.md)\n", encoding="utf-8")
            findings: list = []
            doctor.check_markdown_links(root, findings)
            self.assertEqual({"reference.missing", "reference.nonportable"}, {item.code for item in findings})

    def test_invalid_handoff_revision_does_not_crash(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            handoff = root / "state/handoffs/ws-test/bad.md"
            handoff.parent.mkdir(parents=True)
            handoff.write_text("---\nbase_revision: nope\n---\n", encoding="utf-8")
            findings: list = []
            doctor.check_handoffs(root, findings)
            self.assertIn("state.handoff-revision", {item.code for item in findings})

    def test_invalid_next_action_and_missing_artifact_are_reported(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            path = write_workstream(root, revision=2)
            text = path.read_text(encoding="utf-8").replace(
                "None.\n\n## Verification",
                "- missing.md — absent artifact\n\n## Verification",
            ).replace(
                "Continue the test.",
                "- Do the first thing.\n- Do the second thing.",
            )
            path.write_text(text, encoding="utf-8")
            findings: list = []
            doctor.check_workstreams(root, findings)
            codes = {item.code for item in findings}
            self.assertIn("state.next-action-cardinality", codes)
            self.assertIn("state.artifact-link", codes)

    def test_receipt_filename_and_transition_are_validated(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            write_workstream(root, revision=1)
            receipt = root / "state/receipts/2026/04/wrong.md"
            receipt.parent.mkdir(parents=True)
            receipt.write_text(
                "---\n"
                "schema_version: 1\n"
                f'event_id: "evt-{uuid4()}"\n'
                'artifact_id: "ws-test"\n'
                'artifact_path: "state/workstreams/test/WORKSTREAM.md"\n'
                "operation: update\nparent_revision: 1\nresult_revision: 9\n"
                'occurred_at: "2026-04-06T00:00:00Z"\n'
                'runtime: "generic"\ndevice_id: "device-demo"\noutcome: succeeded\n'
                "---\n",
                encoding="utf-8",
            )
            findings: list = []
            doctor.check_receipts(root, findings)
            codes = {item.code for item in findings}
            self.assertIn("state.receipt-filename", codes)
            self.assertIn("state.receipt-transition", codes)
            self.assertIn("state.receipt-future-revision", codes)

    def test_local_state_inside_portable_root_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            with patch.dict(os.environ, {"AGENT_OS_LOCAL_STATE": str(root / ".local")}):
                findings: list = []
                doctor.check_local_boundary(root, findings)
            self.assertEqual([item.code for item in findings], ["privacy.local-inside-portable"])

    def test_conflicted_copy_is_preserved_and_reported(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            conflict = root / "state/workstreams/plan (device conflicted copy).md"
            conflict.parent.mkdir(parents=True)
            conflict.write_text("keep both", encoding="utf-8")
            findings: list = []
            doctor.check_conflicts(root, findings)
            self.assertEqual([item.code for item in findings], ["cloud.conflicted-copy"])
            self.assertTrue(conflict.exists())

    def test_portable_tree_rejects_unlinked_symlinks_sensitive_files_and_content(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            root = base / "root"
            root.mkdir()
            (root / ".env").write_text("not-even-needed", encoding="utf-8")
            private = root / "desk/private.md"
            private.parent.mkdir()
            private.write_text("sk-" + "a" * 24, encoding="utf-8")
            outside = base / "outside"
            outside.write_text("outside", encoding="utf-8")
            (root / "unlinked").symlink_to(outside)
            (root / "scratch").mkdir()
            (root / "scratch/cache-link").symlink_to(outside)
            findings: list = []
            doctor.check_portable_tree(root, findings)
            self.assertEqual(
                {"portable.symlink", "privacy.sensitive-file", "privacy.sensitive-content"},
                {item.code for item in findings},
            )
            self.assertEqual(sum(item.code == "portable.symlink" for item in findings), 2)

    def test_frontmatter_is_closed_and_timestamps_use_exact_seconds(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            path = write_workstream(root, revision=2)
            text = path.read_text(encoding="utf-8")
            text = text.replace(
                "revision: 2\n",
                "revision: 2\nrevision: 3\nsession_note: nope\n  malformed\n",
            ).replace("2026-01-01T00:00:00Z", "2026-01-01T00:00:00.123Z")
            path.write_text(text, encoding="utf-8")
            findings: list = []
            doctor.check_workstreams(root, findings)
            schema_messages = [item.message for item in findings if item.code == "state.workstream-frontmatter"]
            self.assertTrue(any("duplicate" in message for message in schema_messages))
            self.assertTrue(any("unknown" in message for message in schema_messages))
            self.assertTrue(any("malformed" in message for message in schema_messages))
            self.assertIn("state.workstream-time", {item.code for item in findings})

    def test_workstream_ids_are_path_independent_and_extra_files_are_detected(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            write_workstream(root, identifier="ws-stable-identity", slug="renamed-folder")
            folder = root / "state/workstreams/renamed-folder"
            (folder / "notes.md").write_text("unexpected", encoding="utf-8")
            (folder / "WORKSTREAM (device conflicted copy).md").write_text("preserve", encoding="utf-8")
            findings: list = []
            doctor.check_workstreams(root, findings)
            codes = {item.code for item in findings}
            self.assertNotIn("state.workstream-id", codes)
            self.assertIn("state.unexpected-workstream-file", codes)
            self.assertIn("cloud.workstream-duplicate", codes)

    def test_instance_requires_portable_transcripts_false(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            config = root / "agent-os.yaml"
            config.write_text(
                "schema_version: 1\ndistribution:\n  mode: template\n  demo_snapshot_date: 2026-04-06\n"
                f"instance:\n  id: {uuid4()}\n  name: Test\n  profile: test\n  initialized: false\n"
                "state:\n  portable_root: state\n  local_state_key: test\n  writer_mode: single-active-writer\n"
                "privacy:\n  portable_transcripts: true\n",
                encoding="utf-8",
            )
            findings: list = []
            doctor.check_instance(root, findings)
            self.assertIn("instance.privacy-flag", {item.code for item in findings})
            config.write_text(config.read_text(encoding="utf-8") + "privacy:\n  portable_transcripts: false\n", encoding="utf-8")
            findings = []
            doctor.check_instance(root, findings)
            self.assertIn("instance.config", {item.code for item in findings})
            config.write_text(
                "schema_version: 1\nfuture_extension: surprise\ndistribution:\n  mode: template\n  demo_snapshot_date: 2026-04-06\n"
                f"instance:\n  id: {uuid4()}\n  name: Test\n  profile: test\n  initialized: false\n  mystery: nope\n"
                "state:\n  portable_root: state\n  local_state_key: test\n  writer_mode: single-active-writer\n"
                "privacy:\n  portable_transcripts: false\n",
                encoding="utf-8",
            )
            findings = []
            doctor.check_instance(root, findings)
            self.assertTrue(any(item.code == "instance.schema" and "unknown fields" in item.message for item in findings))


class BackupTests(unittest.TestCase):
    def test_backup_restore_preserves_bytes_mode_mtime_and_excludes_local_files(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            root = base / "My Agent OS"
            root.mkdir()
            (root / "agent-os.yaml").write_text(
                "schema_version: 1\ninstance:\n  id: test-instance\nstate:\n  local_state_key: test-local\n"
                "privacy:\n  portable_transcripts: false\n",
                encoding="utf-8",
            )
            artifact = root / "desk/example/tool.sh"
            artifact.parent.mkdir(parents=True)
            artifact.write_bytes(b"#!/bin/sh\nprintf test\n")
            os.chmod(artifact, 0o751)
            expected_mtime = 1_700_000_000_123_456_789
            os.utime(artifact, ns=(expected_mtime, expected_mtime))
            private = root / ".git/config"
            private.parent.mkdir(parents=True)
            private.write_text("not portable\n", encoding="utf-8")
            cache = root / ".ruff_cache/data"
            cache.parent.mkdir()
            cache.write_text("not portable\n", encoding="utf-8")

            archive = backup.create(root, base / "Backups Outside")
            manifest = backup.verify(archive)
            restore = base / "Restored Agent OS"
            backup.restore(archive, restore)
            restored = restore / "desk/example/tool.sh"

            self.assertEqual(manifest["source_instance"], "test-instance")
            self.assertRegex(manifest["created_at"], r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")
            self.assertEqual(restored.read_bytes(), artifact.read_bytes())
            self.assertEqual(stat.S_IMODE(restored.stat().st_mode), 0o751)
            self.assertEqual(restored.stat().st_mtime_ns, expected_mtime)
            self.assertFalse((restore / ".git/config").exists())
            self.assertFalse((restore / ".ruff_cache/data").exists())

    def test_backup_destination_and_symlinks_are_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / "root"
            root.mkdir()
            with self.assertRaisesRegex(ValueError, "outside"):
                backup.create(root, root / "backups")
            target = Path(directory) / "target"
            target.write_text("private", encoding="utf-8")
            (root / "link").symlink_to(target)
            with self.assertRaisesRegex(ValueError, "symlink"):
                backup.portable_files(root)
            (root / "link").unlink()
            (root / "scratch").mkdir()
            (root / "scratch/cache-link").symlink_to(target)
            with self.assertRaisesRegex(ValueError, "symlink"):
                backup.portable_files(root)

    def test_backup_fails_closed_on_privacy_flag_sensitive_inputs_and_transcripts(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            root = base / "root"
            root.mkdir()
            (root / "agent-os.yaml").write_text("privacy:\n  portable_transcripts: true\n", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "portable_transcripts"):
                backup.create(root, base / "backups")
            (root / "agent-os.yaml").write_text(
                "privacy:\n  portable_transcripts: false\n  portable_transcripts: false\n",
                encoding="utf-8",
            )
            with self.assertRaisesRegex(ValueError, "portable_transcripts"):
                backup.create(root, base / "backups")
            (root / "agent-os.yaml").write_text("privacy:\n  portable_transcripts: false\n", encoding="utf-8")
            sensitive = root / "desk/note.md"
            sensitive.parent.mkdir(parents=True)
            sensitive.write_text("sk-" + "a" * 24, encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "sensitive"):
                backup.create(root, base / "backups")
            sensitive.write_text("safe", encoding="utf-8")
            transcript = root / "memory/sessions/raw.jsonl"
            transcript.parent.mkdir(parents=True)
            transcript.write_text("raw", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "session/transcript"):
                backup.portable_files(root)

    def test_backup_archive_rejects_case_insensitive_member_collisions(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            archive = Path(directory) / "collision.tar.gz"
            with tarfile.open(archive, "w:gz") as bundle:
                for name in ("Foo.md", "foo.md"):
                    data = b"same"
                    info = tarfile.TarInfo(name)
                    info.size = len(data)
                    bundle.addfile(info, io.BytesIO(data))
            with self.assertRaisesRegex(ValueError, "case-insensitive"):
                backup.read_manifest(archive)


class ReleaseTests(unittest.TestCase):
    def make_source(self, base: Path) -> Path:
        root = base / "source"
        root.mkdir()
        files = {
            "AGENTS.md": b"portable\n",
            "README.md": b"read me\n",
            "agent-os.yaml": (
                b"schema_version: 1\ndistribution:\n  mode: template\n"
                b"instance:\n  initialized: false\nprivacy:\n  portable_transcripts: false\n"
            ),
        }
        for name, content in files.items():
            (root / name).write_bytes(content)
        manifest = {
            "schema_version": 1,
            "files": [
                {"path": name, "size": len(content), "sha256": backup.sha256(root / name)}
                for name, content in files.items()
            ],
        }
        (root / release.MANIFEST_BASENAME).write_text(json.dumps(manifest), encoding="utf-8")
        return root

    def test_release_is_fail_closed_gitless_and_poison_files_are_excluded(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            root = self.make_source(base)
            poison = "API_" + "KEY=poison-value-that-must-never-ship\n"
            (root / ".env").write_text(poison, encoding="utf-8")
            cache = root / ".ruff_cache/data"
            cache.parent.mkdir()
            cache.write_text("poison", encoding="utf-8")
            archive = release.build(root, base / "release output", "v-test", run_gates=False)
            manifest = release.verify(archive)
            with zipfile.ZipFile(archive) as bundle:
                names = bundle.namelist()
            self.assertEqual(manifest["version"], "v-test")
            self.assertRegex(manifest["created_at"], r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")
            self.assertIn("agent-os/AGENTS.md", names)
            self.assertNotIn("agent-os/.env", names)
            self.assertFalse(any("ruff_cache" in name for name in names))

    def test_release_inventory_rejects_sensitive_names_and_contents(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = self.make_source(Path(directory))
            manifest_path = root / release.MANIFEST_BASENAME
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            (root / ".env").write_text("secret", encoding="utf-8")
            manifest["files"].append({"path": ".env", "size": 6, "sha256": "0" * 64})
            manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "forbidden"):
                release.release_files(root)
            manifest["files"] = [entry for entry in manifest["files"] if entry["path"] != ".env"]
            manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
            key_marker = "-----BEGIN TEST " + "PRIVATE KEY-----\n"
            (root / "README.md").write_text(key_marker, encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "credential-like"):
                release.release_files(root)

    def test_release_requires_transcript_privacy_and_rejects_casefold_collisions(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = self.make_source(Path(directory))
            config = root / "agent-os.yaml"
            config.write_text(config.read_text(encoding="utf-8").replace("portable_transcripts: false", "portable_transcripts: true"), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "portable_transcripts"):
                release.validate_release_source(root)
            config.write_text(config.read_text(encoding="utf-8").replace("portable_transcripts: true", "portable_transcripts: false"), encoding="utf-8")
            config.write_text(config.read_text(encoding="utf-8") + "privacy:\n  portable_transcripts: false\n", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "duplicate"):
                release.validate_release_source(root)
            config.write_text(config.read_text(encoding="utf-8").rsplit("privacy:\n  portable_transcripts: false\n", 1)[0], encoding="utf-8")
            manifest_path = root / release.MANIFEST_BASENAME
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            manifest["files"].extend(
                [
                    {"path": "docs/Guide.md", "size": 0, "sha256": "0" * 64},
                    {"path": "docs/guide.md", "size": 0, "sha256": "0" * 64},
                ]
            )
            manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "case-insensitive"):
                release.release_files(root)

    def test_release_normalizes_adapter_modes_and_verify_rejects_casefold_zip(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            root = self.make_source(base)
            adapter = root / ".agents/skills/demo/agents/agent-os.yaml"
            adapter.parent.mkdir(parents=True)
            adapter.write_text("schema_version: 1\n", encoding="utf-8")
            os.chmod(adapter, 0o600)
            manifest_path = root / release.MANIFEST_BASENAME
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            manifest["files"].append(
                {"path": adapter.relative_to(root).as_posix(), "size": adapter.stat().st_size, "sha256": backup.sha256(adapter)}
            )
            manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
            archive = release.build(root, base / "output", "v-mode", run_gates=False)
            with zipfile.ZipFile(archive) as bundle:
                info = bundle.getinfo("agent-os/.agents/skills/demo/agents/agent-os.yaml")
                self.assertEqual((info.external_attr >> 16) & 0o777, 0o644)

            collision = base / "collision.zip"
            with zipfile.ZipFile(collision, "w") as bundle:
                bundle.writestr("agent-os/Foo.md", "a")
                bundle.writestr("agent-os/foo.md", "b")
            with self.assertRaisesRegex(ValueError, "case-insensitive"):
                release.verify_contents(collision)


class ReceiptWriterTests(unittest.TestCase):
    def test_concurrent_receipts_are_unique_complete_and_cloud_fallback_works(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            root = base / "portable"
            root.mkdir()
            write_workstream(root)
            when = datetime(2026, 7, 13, 12, 0, tzinfo=timezone.utc)

            def write(index: int) -> Path:
                return state.create_receipt(
                    root,
                    artifact_id="ws-test",
                    artifact_path="state/workstreams/test/WORKSTREAM.md",
                    operation="update",
                    parent_revision=str(index),
                    result_revision=str(index + 1),
                    runtime="test",
                    outcome="succeeded",
                    event_id=f"evt-{uuid4()}",
                    occurred_at=when,
                    pseudonymous_device_id="device-test",
                )

            with ThreadPoolExecutor(max_workers=16) as executor:
                paths = list(executor.map(write, range(100)))
            self.assertEqual(len(set(paths)), 100)
            self.assertFalse(list((root / "state/receipts").rglob("*.tmp")))
            with patch.object(state.os, "link", side_effect=OSError(getattr(os, "ENOTSUP", 45), "unsupported")):
                fallback = write(101)
            self.assertTrue(fallback.is_file())

    def test_duplicate_event_never_overwrites_and_non_workstream_path_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            write_workstream(root, revision=2)
            event = f"evt-{uuid4()}"
            arguments = dict(
                artifact_id="ws-test",
                artifact_path="state/workstreams/test/WORKSTREAM.md",
                operation="update",
                parent_revision="1",
                result_revision="2",
                runtime="test",
                outcome="succeeded",
                event_id=event,
                occurred_at=datetime(2026, 7, 13, 12, 0, tzinfo=timezone.utc),
                pseudonymous_device_id="device-test",
            )
            path = state.create_receipt(root, **arguments)
            original = path.read_bytes()
            with self.assertRaises(FileExistsError):
                state.create_receipt(root, **arguments)
            self.assertEqual(path.read_bytes(), original)
            arguments["artifact_path"] = "desk/example/BINDER.md"
            with self.assertRaisesRegex(ValueError, "workstreams"):
                state.create_receipt(root, **arguments)

    def test_stable_id_may_differ_from_folder_and_consume_names_exact_handoff(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            write_workstream(root, revision=2, identifier="ws-stable-identity", slug="renamed-folder")
            handoff, handoff_id = write_handoff(root, workstream_id="ws-stable-identity")
            receipt = state.create_receipt(
                root,
                artifact_id="ws-stable-identity",
                artifact_path="state/workstreams/renamed-folder/WORKSTREAM.md",
                operation="consume-handoff",
                parent_revision="2",
                result_revision="2",
                runtime="test",
                outcome="succeeded",
                occurred_at=datetime(2026, 7, 13, 12, 0, tzinfo=timezone.utc),
                pseudonymous_device_id="device-test",
                handoff_id=handoff_id,
                handoff_path=handoff.relative_to(root).as_posix(),
            )
            text = receipt.read_text(encoding="utf-8")
            self.assertIn(f'handoff_id: "{handoff_id}"', text)
            self.assertIn(f'handoff_path: "{handoff.relative_to(root).as_posix()}"', text)
            findings: list = []
            doctor.check_receipts(root, findings)
            self.assertEqual(findings, [])
            with self.assertRaisesRegex(ValueError, "exact handoff_id"):
                state.create_receipt(
                    root,
                    artifact_id="ws-stable-identity",
                    artifact_path="state/workstreams/renamed-folder/WORKSTREAM.md",
                    operation="consume-handoff",
                    parent_revision="2",
                    result_revision="2",
                    runtime="test",
                    outcome="succeeded",
                    occurred_at=datetime(2026, 7, 13, 12, 1, tzinfo=timezone.utc),
                    pseudonymous_device_id="device-test",
                )

    def test_failed_create_is_zero_to_zero_and_subseconds_are_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            receipt = state.create_receipt(
                root,
                artifact_id="ws-stable-identity",
                artifact_path="state/workstreams/future-folder/WORKSTREAM.md",
                operation="create",
                parent_revision="0",
                result_revision="0",
                runtime="test",
                outcome="failed",
                occurred_at=datetime(2026, 7, 13, 12, 0, tzinfo=timezone.utc),
                pseudonymous_device_id="device-test",
            )
            findings: list = []
            doctor.check_receipts(root, findings)
            self.assertEqual(findings, [])
            with self.assertRaisesRegex(ValueError, "inconsistent"):
                state.create_receipt(
                    root,
                    artifact_id="ws-stable-identity",
                    artifact_path="state/workstreams/future-folder/WORKSTREAM.md",
                    operation="create",
                    parent_revision="0",
                    result_revision="1",
                    runtime="test",
                    outcome="failed",
                    occurred_at=datetime(2026, 7, 13, 12, 1, tzinfo=timezone.utc),
                    pseudonymous_device_id="device-test",
                )
            with self.assertRaisesRegex(ValueError, "second precision"):
                state.create_receipt(
                    root,
                    artifact_id="ws-stable-identity",
                    artifact_path="state/workstreams/future-folder/WORKSTREAM.md",
                    operation="create",
                    parent_revision="0",
                    result_revision="0",
                    runtime="test",
                    outcome="failed",
                    occurred_at=datetime(2026, 7, 13, 12, 2, 0, 1, tzinfo=timezone.utc),
                    pseudonymous_device_id="device-test",
                )

    def test_device_id_preserves_preexisting_external_directory_mode(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            root = base / "portable"
            root.mkdir()
            external = base / "shared-parent"
            external.mkdir()
            os.chmod(external, 0o755)
            with patch.dict(os.environ, {"AGENT_OS_LOCAL_STATE": str(external)}, clear=False):
                value = state.device_id(root)
            self.assertTrue(value.startswith("device-"))
            self.assertEqual(stat.S_IMODE(external.stat().st_mode), 0o755)


class InitializerTests(unittest.TestCase):
    def answers(self) -> dict[str, object]:
        return {
            "instance_name": "Test OS",
            "profile_name": "Product Work",
            "owner_display_name": "Test Person",
            "timezone": "America/Los_Angeles",
            "active_projects": [
                {"slug": "new-project", "name": "New Project", "purpose": "Prove deterministic setup.", "started_at": "2026-07-13"}
            ],
        }

    def root(self, base: Path) -> Path:
        root = base / "root"
        (root / "library/reference").mkdir(parents=True)
        (root / "agent-os.yaml").write_text(
            "schema_version: 1\ndistribution:\n  mode: template\ninstance:\n"
            f'  id: "{uuid4()}"\n  initialized: false\n',
            encoding="utf-8",
        )
        (root / "library/reference/me.md").write_text("template\n", encoding="utf-8")
        return root

    def test_started_at_requires_an_exact_real_full_date(self) -> None:
        for invalid in ("2026-7-1", "2026-07-1", "2026-7-01", "2026-02-30"):
            with self.subTest(invalid=invalid):
                answers = self.answers()
                answers["active_projects"][0]["started_at"] = invalid
                with self.assertRaisesRegex(ValueError, "started_at must be YYYY-MM-DD"):
                    initialize.normalize_answers(answers)

    def test_missing_iana_database_points_windows_users_to_tzdata(self) -> None:
        with patch.object(initialize, "ZoneInfo", side_effect=initialize.ZoneInfoNotFoundError("missing")):
            with self.assertRaisesRegex(ValueError, "tzdata"):
                initialize.normalize_answers(self.answers())
        self.assertIn("py -m pip install tzdata", (ROOT / "docs/setup-contract.md").read_text(encoding="utf-8"))

    def test_project_fields_must_be_json_strings(self) -> None:
        for field, invalid in (("slug", 123), ("name", 123), ("purpose", None), ("started_at", 20260713)):
            with self.subTest(field=field):
                answers = self.answers()
                answers["active_projects"][0][field] = invalid
                with self.assertRaisesRegex(ValueError, "project fields must be strings"):
                    initialize.normalize_answers(answers)

    def test_apply_is_bound_to_preview_and_idempotent(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = self.root(Path(directory))
            answers = initialize.normalize_answers(self.answers())
            instance_id = str(uuid4())
            outputs = initialize.render_files(answers, instance_id)
            operations = initialize.operation_plan(root, outputs)
            initialize.enforce_plan_policy(False, operations)
            token_hash = initialize.plan_hash(answers, instance_id, operations)
            initialize.apply_plan(root, outputs, operations)
            initialized, configured = initialize.read_instance_state(root)
            self.assertTrue(initialized)
            self.assertEqual(configured, instance_id)
            second = initialize.operation_plan(root, outputs)
            initialize.enforce_plan_policy(True, second)
            self.assertTrue(all(item["action"] == "unchanged" for item in second))
            self.assertRegex(token_hash, r"^[0-9a-f]{64}$")

    def test_apply_preflights_every_path_and_preserves_existing_modes(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = self.root(Path(directory))
            identity = root / "library/reference/me.md"
            os.chmod(identity, 0o600)
            answers = initialize.normalize_answers(self.answers())
            outputs = initialize.render_files(answers, str(uuid4()))
            operations = initialize.operation_plan(root, outputs)
            original_config = (root / "agent-os.yaml").read_bytes()
            original_identity = identity.read_bytes()
            identity.write_text("changed after preview\n", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "changed after preview"):
                initialize.apply_plan(root, outputs, operations)
            self.assertEqual((root / "agent-os.yaml").read_bytes(), original_config)
            self.assertEqual(identity.read_text(encoding="utf-8"), "changed after preview\n")

            identity.write_bytes(original_identity)
            os.chmod(identity, 0o600)
            operations = initialize.operation_plan(root, outputs)
            initialize.apply_plan(root, outputs, operations)
            self.assertEqual(stat.S_IMODE(identity.stat().st_mode), 0o600)

    def test_cli_preview_apply_and_same_token_rerun(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            root = self.root(base)
            original = (root / "agent-os.yaml").read_bytes()
            answers_path = base / "answers.json"
            answers_path.write_text(json.dumps(self.answers()), encoding="utf-8")
            command = [
                sys.executable,
                str(ROOT / "library/scripts/initialize_instance.py"),
                "--root",
                str(root),
                "--answers",
                str(answers_path),
            ]
            preview = subprocess.run(command, check=True, text=True, capture_output=True)
            payload = json.loads(preview.stdout)
            self.assertEqual((root / "agent-os.yaml").read_bytes(), original)
            self.assertTrue(payload["local_state_key"].startswith("agent-os-"))
            applied = subprocess.run(
                [*command, "--apply", "--preview-token", payload["preview_token"]],
                check=True,
                text=True,
                capture_output=True,
            )
            self.assertEqual(json.loads(applied.stdout)["status"], "applied")
            rerun = subprocess.run(
                [*command, "--apply", "--preview-token", payload["preview_token"]],
                check=True,
                text=True,
                capture_output=True,
            )
            self.assertEqual(json.loads(rerun.stdout)["status"], "already-initialized")

    def test_project_collision_and_initialized_divergence_are_refused(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = self.root(Path(directory))
            collision = root / "desk/new-project/BINDER.md"
            collision.parent.mkdir(parents=True)
            collision.write_text("existing", encoding="utf-8")
            answers = initialize.normalize_answers(self.answers())
            outputs = initialize.render_files(answers, str(uuid4()))
            with self.assertRaisesRegex(ValueError, "project files"):
                initialize.enforce_plan_policy(False, initialize.operation_plan(root, outputs))


class SessionExportTests(unittest.TestCase):
    def test_raw_session_export_is_opaque_private_external_and_deduplicated(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            transcript = base / "source.jsonl"
            topic = "Confidential acquisition code name Heron"
            messages = [
                {"timestamp": "2026-07-13T12:00:00Z", "message": {"role": "user", "content": (topic + " ") * 100}},
                {"timestamp": "2026-07-13T12:01:00Z", "message": {"role": "assistant", "content": [{"type": "text", "text": "This remains machine-local. " * 100}]}},
            ]
            transcript.write_text("\n".join(json.dumps(message) for message in messages), encoding="utf-8")
            external = (base / "external raw sessions").resolve()
            path = session_export.export(transcript, "example", "session-1234567890", external)
            self.assertIsNotNone(path)
            assert path is not None
            self.assertTrue(path.is_relative_to(external))
            self.assertNotIn("Heron", path.name)
            self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)
            self.assertEqual(stat.S_IMODE(external.stat().st_mode), 0o700)
            self.assertIn("privacy: local-only", path.read_text(encoding="utf-8"))
            self.assertIsNone(session_export.export(transcript, "example", "session-1234567890", external))


if __name__ == "__main__":
    unittest.main()
