#!/usr/bin/env python3
"""Build release archives for macOS, Linux, and Windows in dist/."""
from pathlib import Path
import shutil
import tarfile
import zipfile

ROOT = Path(__file__).resolve().parent.parent
DIST = ROOT / "dist"
VERSION = "1.0.1"
NAME = "qpick-agentic-ticketing"

COMMON_FILES = [
    "README.md",
    "LICENSE",
    "requirements.txt",
    "pyproject.toml",
    "AGENTS.md",
    "qpick",
    "qproject.py",
    "qui.py",
    "qhelper.py",
    "qartifacts.py",
    "qlimits.py",
    "qcredentials.py",
    "qresearch.py",
    "qssh.py",
    "qshare.py",
    "qledger.py",
    "qcode",
    "qdeadline",
    "qdemo",
    "qexec",
    "qfan3060",
    "qkill",
    "qmerge",
    "qsend",
    "qstream",
    "qtick",
    "qtrace",
    "qtunnel",
    "qwork",
    "claude-statusline",
]

TOOL_FILES = [
    "tools/check.py",
    "tools/smoke.py",
]


def stage(target_dir: Path, extra_files: list[str]):
    if target_dir.exists():
        shutil.rmtree(target_dir)
    target_dir.mkdir(parents=True)
    for rel in COMMON_FILES + TOOL_FILES + extra_files:
        src = ROOT / rel
        if not src.exists():
            continue
        dst = target_dir / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)


def build_tar(stage_dir: Path, archive_path: Path):
    with tarfile.open(archive_path, "w:gz") as tf:
        tf.add(stage_dir, arcname=stage_dir.name)


def build_zip(stage_dir: Path, archive_path: Path):
    with zipfile.ZipFile(archive_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for path in sorted(stage_dir.rglob("*")):
            if path.is_file():
                zf.write(path, path.relative_to(stage_dir.parent))


def main():
    DIST.mkdir(parents=True, exist_ok=True)
    build_root = ROOT / "build" / "release"
    build_root.mkdir(parents=True, exist_ok=True)

    mac_stage = build_root / f"{NAME}-{VERSION}-macos"
    stage(mac_stage, ["install.sh"])
    build_tar(mac_stage, DIST / f"{NAME}-{VERSION}-macos.tar.gz")

    linux_stage = build_root / f"{NAME}-{VERSION}-linux"
    stage(linux_stage, ["install.sh"])
    build_tar(linux_stage, DIST / f"{NAME}-{VERSION}-linux.tar.gz")

    win_stage = build_root / f"{NAME}-{VERSION}-windows"
    stage(win_stage, ["install.ps1", "qpick.bat"])
    build_zip(win_stage, DIST / f"{NAME}-{VERSION}-windows.zip")

    for item in sorted(DIST.iterdir()):
        print(f"{item.name} ({item.stat().st_size} bytes)")


if __name__ == "__main__":
    main()
