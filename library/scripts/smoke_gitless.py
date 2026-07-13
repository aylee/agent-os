#!/usr/bin/env python3
"""Exercise a release-style Agent-OS copy with no .git directory or Git PATH."""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

from agent_os_backup import create, restore, verify
from build_release import build as build_release
from build_release import verify as verify_release


ROOT = Path(__file__).resolve().parents[2]


def run(script: Path, *arguments: str, cwd: Path) -> None:
    environment = os.environ.copy()
    environment["PATH"] = ""
    result = subprocess.run(
        [sys.executable, str(script), *arguments],
        cwd=cwd,
        env=environment,
        text=True,
        capture_output=True,
        check=False,
    )
    if result.returncode:
        raise RuntimeError(f"{script.name} failed without Git:\n{result.stdout}{result.stderr}")


def main() -> int:
    with tempfile.TemporaryDirectory(prefix="agent-os-gitless-") as directory:
        base = Path(directory)
        release = build_release(ROOT, base / "Release Artifacts", "smoke")
        verify_release(release)
        extracted = base / "Portable Agent OS"
        extracted.mkdir()
        with zipfile.ZipFile(release) as archive:
            archive.extractall(extracted)
        instance = extracted / "agent-os"
        if (instance / ".git").exists():
            raise RuntimeError("Git metadata leaked into release-style copy")
        run(instance / "library/scripts/agent_os_doctor.py", "--root", str(instance), cwd=instance)
        run(instance / "library/scripts/audit_public_hygiene.py", cwd=instance)
        run(instance / "library/scripts/sync_skill_adapters.py", "--check", cwd=instance)
        rebuilt = build_release(instance, base / "Rebuilt Release", "smoke-rebuilt")
        verify_release(rebuilt)
        with zipfile.ZipFile(rebuilt) as archive_file:
            manifest_names = [name for name in archive_file.namelist() if name.endswith("AGENT-OS-RELEASE-MANIFEST.json")]
        if manifest_names != ["agent-os/AGENT-OS-RELEASE-MANIFEST.json"]:
            raise RuntimeError("Gitless release rebuild duplicated or misplaced its internal manifest")
        archive = create(instance, base / "Backups")
        verify(archive)
        restored = base / "Restored Agent OS"
        restore(archive, restored)
        run(restored / "library/scripts/agent_os_doctor.py", "--root", str(restored), cwd=restored)
    print("Gitless release, backup, and restore smoke test passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
