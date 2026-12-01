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
import sys
from contextlib import contextmanager
from pathlib import Path

SKILL = "gpt-image-2d-assets"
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


@contextmanager
def install_lock(path):
    # Keep the lock file so every process always locks the same inode.
    with path.open("a+b") as handle:
        try:
            if os.name == "nt":
                import msvcrt

                handle.seek(0)
                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            raise OSError(f"Could not lock {path}; another installation may be active: {exc}") from exc
        yield


def check_directory(path):
    if path.is_symlink() or (path.exists() and not path.is_dir()):
        raise OSError(f"Expected a directory or an absent path: {path}")


def recover(out, backup, recovery):
    if not recovery.exists():
        return

    staged = recovery / "new"
    older = recovery / "previous-backup"
    # Activation renames "new" away. With a ready stage still present, undo
    # any completed backup renames before discarding the staged copy.
    if (recovery / "ready").exists() and staged.exists():
        if (recovery / "replacing").exists() and not out.exists():
            backup.rename(out)
        if older.exists():
            older.rename(backup)

    shutil.rmtree(recovery)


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
        staged = recovery / "new"
        try:
            recovery.mkdir()
            shutil.copytree(src, staged, ignore=None if with_tests else IGNORE)
            if not (staged / "SKILL.md").is_file():
                raise OSError("Staged skill is missing SKILL.md")
            if replacing:
                (recovery / "replacing").touch()
            (recovery / "ready").touch()

            if replacing:
                if backup.exists():
                    backup.rename(recovery / "previous-backup")
                out.rename(backup)
            staged.rename(out)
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
            shutil.rmtree(recovery)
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
