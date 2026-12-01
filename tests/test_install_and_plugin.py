import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import install  # noqa: E402


class PluginManifest(unittest.TestCase):
    def test_plugin_json(self):
        m = json.loads((ROOT / ".claude-plugin/plugin.json").read_text())
        self.assertEqual(m["name"], "gpt-image-2d-assets")
        for s in m["skills"]:
            self.assertTrue((ROOT / s / "SKILL.md").is_file(), s)

    def test_marketplace(self):
        m = json.loads((ROOT / ".claude-plugin/marketplace.json").read_text())
        self.assertEqual(m["plugins"][0]["source"], "./")

    def test_skill_frontmatter_name_matches_dir(self):
        text = (ROOT / "gpt-image-2d-assets/SKILL.md").read_text()
        self.assertIn("\nname: gpt-image-2d-assets\n", text)


class Installer(unittest.TestCase):
    def test_resolve(self):
        self.assertEqual(install.resolve_dest("codex", None, False, home="/h"), Path("/h/.codex/skills"))
        self.assertEqual(install.resolve_dest("claude", None, True, cwd="/p"), Path("/p/.claude/skills"))
        self.assertEqual(install.resolve_dest(None, "/x", False), Path("/x"))

    def test_install_excludes_tests_and_backs_up(self):
        with tempfile.TemporaryDirectory() as d:
            out, what = install.install(d)
            self.assertEqual(what, "created")
            self.assertTrue((out / "SKILL.md").is_file())
            self.assertTrue((out / "scripts/asset_tools.py").is_file())
            self.assertFalse((out / "scripts/test_asset_tools.py").exists())
            (out / "marker").write_text("x")
            _, what = install.install(d)
            self.assertEqual(what, "replaced")
            self.assertTrue((Path(d) / "gpt-image-2d-assets.bak/marker").exists())
            self.assertFalse((Path(d) / "gpt-image-2d-assets/marker").exists())

    def test_failed_upgrade_preserves_install_and_backup(self):
        for failure in ("copy", "activate", "interrupt"):
            with self.subTest(failure=failure), tempfile.TemporaryDirectory() as d:
                out, _ = install.install(d)
                backup = out.with_suffix(".bak")
                (out / "current").touch()
                backup.mkdir()
                (backup / "previous").touch()
                original_rename = Path.rename

                def rename(path, target):
                    if path.name == "new" and target == out:
                        if failure == "interrupt":
                            raise KeyboardInterrupt
                        raise OSError("activation failed")
                    return original_rename(path, target)

                injected = (patch.object(install.shutil, "copytree", side_effect=OSError("copy failed"))
                            if failure == "copy" else patch.object(Path, "rename", rename))
                error = KeyboardInterrupt if failure == "interrupt" else OSError
                with injected, self.assertRaises(error):
                    install.install(d)
                self.assertTrue((out / "current").is_file())
                self.assertTrue((backup / "previous").is_file())
                lock = out.with_name(f".{install.SKILL}.install-lock")
                self.assertEqual(set(Path(d).iterdir()), {out, backup, lock})

    def test_failed_rollback_keeps_both_backups_for_next_attempt(self):
        with tempfile.TemporaryDirectory() as d:
            out, _ = install.install(d)
            backup = out.with_suffix(".bak")
            recovery = out.with_name(f".{install.SKILL}.install-recovery")
            (out / "current").touch()
            backup.mkdir()
            (backup / "previous").touch()
            original_rename = Path.rename

            def rename(path, target):
                if target == out:
                    raise OSError("target not writable")
                return original_rename(path, target)

            with patch.object(Path, "rename", rename):
                with self.assertRaises(OSError) as error:
                    install.install(d)
            self.assertIn(str(recovery), str(error.exception))
            self.assertTrue((backup / "current").is_file())
            self.assertTrue((recovery / "previous-backup/previous").is_file())

            with patch.object(install.shutil, "copytree", side_effect=OSError("copy failed")):
                with self.assertRaisesRegex(OSError, "copy failed"):
                    install.install(d)
            self.assertTrue((out / "current").is_file())
            self.assertTrue((backup / "previous").is_file())
            self.assertFalse(recovery.exists())

    def test_process_lock_released_after_forced_exit(self):
        with tempfile.TemporaryDirectory() as d:
            out, _ = install.install(d)
            lock = out.with_name(f".{install.SKILL}.install-lock")
            recovery = out.with_name(f".{install.SKILL}.install-recovery")
            backup = out.with_suffix(".bak")
            (out / "current").touch()
            backup.mkdir()
            (backup / "previous").touch()
            child_code = """
import sys
import time
from pathlib import Path
from install import install_lock, RECOVERY_MARKER, RECOVERY_VERSION

lock, recovery, out, backup = map(Path, sys.argv[1:])
with install_lock(lock):
    recovery.mkdir()
    (recovery / 'new').mkdir()
    (recovery / RECOVERY_MARKER).write_bytes(RECOVERY_VERSION.encode("ascii"))
    (recovery / 'replacing').touch()
    backup.rename(recovery / 'previous-backup')
    out.rename(backup)
    print('locked', flush=True)
    time.sleep(60)
"""
            args = [sys.executable, "-c", child_code, lock, recovery, out, backup]
            with subprocess.Popen(args, stdout=subprocess.PIPE, text=True, cwd=ROOT) as child:
                try:
                    self.assertEqual(child.stdout.readline(), "locked\n")
                    with self.assertRaisesRegex(OSError, "Could not lock"):
                        install.install(d)
                finally:
                    child.kill()
                    child.wait(timeout=10)

            with patch.object(install.shutil, "copytree", side_effect=OSError("copy failed")):
                with self.assertRaisesRegex(OSError, "copy failed"):
                    install.install(d)
            self.assertTrue((out / "current").is_file())
            self.assertTrue((backup / "previous").is_file())

    def test_unrecognized_recovery_directory_is_preserved(self):
        for entry in ("empty", "foreign", "unknown-version", "unexpected-file"):
            with self.subTest(entry=entry), tempfile.TemporaryDirectory() as d:
                out, _ = install.install(d)
                (out / "current").touch()
                recovery = out.with_name(f".{install.SKILL}.install-recovery")
                recovery.mkdir()
                marker = recovery / install.RECOVERY_MARKER
                if entry == "unknown-version":
                    marker.write_bytes(b"future installer format")
                if entry == "unexpected-file":
                    marker.write_bytes(install.RECOVERY_VERSION.encode("ascii"))
                if entry in ("foreign", "unexpected-file"):
                    (recovery / "personal-file").write_bytes(b"keep this")
                before = {path.name: path.read_bytes() for path in recovery.iterdir()}

                with self.assertRaisesRegex(OSError, "left in place"):
                    install.install(d)

                self.assertTrue((out / "current").is_file())
                self.assertEqual(
                    {path.name: path.read_bytes() for path in recovery.iterdir()}, before
                )

    def test_lock_symlink_is_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            skills = Path(d)
            lock = skills / f".{install.SKILL}.install-lock"
            target = skills / "personal-file"
            target.write_bytes(b"keep this")
            try:
                lock.symlink_to(target)
            except OSError as exc:
                self.skipTest(f"symlink creation unavailable: {exc}")
            with self.assertRaisesRegex(OSError, "non-regular lock"):
                install.install(skills)
            self.assertTrue(lock.is_symlink())
            self.assertEqual(target.read_bytes(), b"keep this")
            self.assertFalse((skills / install.SKILL).exists())

    def test_dry_run_writes_nothing(self):
        with tempfile.TemporaryDirectory() as d:
            _, what = install.install(d, dry_run=True)
            self.assertEqual(what, "would create")
            self.assertEqual(list(Path(d).iterdir()), [])


if __name__ == "__main__":
    unittest.main()
