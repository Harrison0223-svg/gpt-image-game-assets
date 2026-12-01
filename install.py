#!/usr/bin/env python3
"""Install the gpt-image-2d-assets skill into Codex, Claude Code or another agent's skills folder.

    python install.py --target codex            # ~/.codex/skills
    python install.py --target claude           # ~/.claude/skills
    python install.py --target claude --project # ./.claude/skills
    python install.py --dest /some/skills/dir
    python install.py --target codex --dry-run
"""
import argparse
import os
import shutil
import stat
import sys
import tempfile
from contextlib import contextmanager
from pathlib import Path

SKILL = "gpt-image-2d-assets"
RECOVERY_MARKER = "installer-version"
RECOVERY_VERSION = "gpt-image-2d-assets installer recovery v1"
HERE = Path(__file__).resolve().parent
TARGETS = {"codex": ".codex/skills", "claude": ".claude/skills", "agents": ".agents/skills"}
IGNORE = shutil.ignore_patterns("__pycache__", "*.pyc", "test_*.py")


def resolve_dest(target, dest, project, home=None, cwd=None):
    if dest:
        return Path(dest).expanduser()
    if not target:
        raise SystemExit("error: pass --target {codex,claude,agents} or --dest PATH")
    base = Path(cwd or Path.cwd()) if project else Path(home or Path.home())
    return base / TARGETS[target]


def path_status(path):
    try:
        return path.lstat()
    except FileNotFoundError:
        return None


def is_link(status):
    return stat.S_ISLNK(status.st_mode) or bool(
        getattr(status, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
    )


@contextmanager
def install_lock(path):
    # Keep the lock file so every process always locks the same inode.
    status = path_status(path)
    if status and (is_link(status) or not stat.S_ISREG(status.st_mode)):
        raise OSError(f"Refusing to use a non-regular lock file: {path}")
    flags = os.O_CREAT | os.O_RDWR | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
    with os.fdopen(os.open(path, flags, 0o600), "r+b") as handle:
        current = path.lstat()
        if is_link(current) or not stat.S_ISREG(current.st_mode) or not os.path.samestat(
            current, os.fstat(handle.fileno())
        ):
            raise OSError(f"Lock path changed while opening it: {path}")
        try:
            if os.name == "nt":
                import msvcrt

                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            raise OSError(f"Could not lock {path}; another installation may be active: {exc}") from exc
        yield


def check_directory(path):
    status = path_status(path)
    if status and (is_link(status) or not stat.S_ISDIR(status.st_mode)):
        raise OSError(f"Expected a directory or an absent path: {path}")


def remove_recovery(recovery):
    # Retire the marked directory before deleting it. An interruption during
    # cleanup leaves only scratch files, never a partly deleted journal.
    with tempfile.TemporaryDirectory(prefix=f".{SKILL}-", dir=recovery.parent) as work:
        recovery.rename(Path(work) / "retired")


def recover(out, backup, recovery):
    if not recovery.exists():
        return

    marker = recovery / RECOVERY_MARKER
    status = path_status(marker)
    if (
        status is None
        or is_link(status)
        or not stat.S_ISREG(status.st_mode)
        or status.st_size != len(RECOVERY_VERSION)
        or marker.read_bytes() != RECOVERY_VERSION.encode("ascii")
    ):
        raise OSError(f"Unrecognized recovery directory, left in place: {recovery}")

    staged = recovery / "new"
    older = recovery / "previous-backup"
    replacing = recovery / "replacing"
    if {item.name for item in recovery.iterdir()} - {RECOVERY_MARKER, staged.name, older.name, replacing.name}:
        raise OSError(f"Unexpected contents in recovery directory, left in place: {recovery}")
    for path in (staged, older):
        check_directory(path)
    status = path_status(replacing)
    if status and (is_link(status) or not stat.S_ISREG(status.st_mode) or status.st_size != 0):
        raise OSError(f"Unrecognized replacement marker, left in place: {replacing}")

    # Activation renames "new" away. If it still exists, undo the backup moves.
    if staged.exists():
        if status and not out.exists():
            backup.rename(out)
        if older.exists():
            older.rename(backup)

    remove_recovery(recovery)


def install(skills_dir, dry_run=False, with_tests=False):
    src = HERE / SKILL
    if not (src / "SKILL.md").is_file():
        raise SystemExit("error: %s/SKILL.md not found next to install.py" % SKILL)
    out = Path(skills_dir) / SKILL
    if dry_run:
        return out, "would replace" if out.exists() else "would create"

    out.parent.mkdir(parents=True, exist_ok=True)
    backup = out.with_name(SKILL + ".bak")
    recovery = out.with_name(f".{SKILL}.install-recovery")
    with install_lock(out.with_name(f".{SKILL}.install-lock")):
        for path in (out, backup, recovery):
            check_directory(path)
        try:
            recover(out, backup, recovery)
        except OSError as exc:
            raise OSError(f"Could not recover {out}; inspect {recovery} and {backup}: {exc}") from exc

        replacing = out.exists()
        with tempfile.TemporaryDirectory(prefix=f".{SKILL}-", dir=out.parent) as work:
            prepared = Path(work) / "prepared"
            prepared.mkdir()
            shutil.copytree(src, prepared / "new", ignore=None if with_tests else IGNORE)
            if not (prepared / "new" / "SKILL.md").is_file():
                raise OSError("Staged skill is missing SKILL.md")
            if replacing:
                (prepared / "replacing").touch()
            (prepared / RECOVERY_MARKER).write_bytes(RECOVERY_VERSION.encode("ascii"))
            prepared.rename(recovery)

        try:
            if replacing:
                if backup.exists():
                    backup.rename(recovery / "previous-backup")
                out.rename(backup)
            (recovery / "new").rename(out)
        except (OSError, KeyboardInterrupt) as exc:
            try:
                recover(out, backup, recovery)
            except (OSError, KeyboardInterrupt) as rollback:
                raise OSError(
                    f"Installation of {out} failed ({exc!r}) and could not be restored. "
                    f"Inspect {recovery} and {backup}: {rollback!r}"
                ) from rollback
            raise

        try:
            remove_recovery(recovery)
        except OSError as exc:
            print(f"warning: {out} is installed; leftover recovery data at {recovery}: {exc}", file=sys.stderr)

    return out, "replaced" if replacing else "created"


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--target", choices=sorted(TARGETS))
    p.add_argument("--dest", help="skills directory to install into")
    p.add_argument("--project", action="store_true", help="install under the current directory instead of $HOME")
    p.add_argument("--dry-run", action="store_true")
    p.add_argument("--with-tests", action="store_true", help="also copy test_*.py")
    a = p.parse_args(argv)
    skills_dir = resolve_dest(a.target, a.dest, a.project)
    out, what = install(skills_dir, a.dry_run, a.with_tests)
    print("%s: %s" % (what, out))
    try:
        import PIL  # noqa: F401
    except ImportError:
        print("note: the tools need Pillow: python -m pip install Pillow")
    return 0


if __name__ == "__main__":
    sys.exit(main())
