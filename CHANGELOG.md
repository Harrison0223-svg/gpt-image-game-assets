# Changelog

All notable changes to this project are documented here.
The format is based on [Keep a Changelog](https://keepachangelog.com/), and this project uses [Semantic Versioning](https://semver.org/).

## [Unreleased]

### Fixed

- Stage skill updates before replacing the installed copy, preserve the previous backup if recovery fails, and recover interrupted updates on the next run.
- Serialize concurrent installer runs for the same destination and preserve unrecognized recovery directories.

## [0.2.0] - 2026-11-05

### Added

- Claude Code plugin manifest and marketplace (`.claude-plugin/`): `/plugin marketplace add Harrison0223-svg/gpt-image-game-assets`.
- `install.py`: stdlib installer for Codex, Claude Code or any skills folder, with `--dry-run`, `--project` and automatic `.bak` backup.
- Offline tests for the manifests and the installer; CI now runs them.

## [0.1.0] - 2026-10-21

### Added

- First standalone release. The `gpt-image-2d-assets` Codex skill, its Python tools and their tests, the docs and the example records were extracted from the author's earlier fork into this dedicated repository for independent maintenance.
- GitHub Actions CI (Python 3.11 / 3.12) running both test files on push and pull request.
- `CONTRIBUTING.md`, `CREDITS.md` and this changelog.

### Notes

- The skill, tools, 24 game-art recipes and demos themselves were originally developed in September 2026; see `CREDITS.md` for provenance.
- Demo images and GIFs are still being migrated into this repository; until then they remain available in the original repository (see the "Demo media" section of the README).
