"""Fixed paths and validated version for isolated GitHub Actions jobs."""
import os
from pathlib import Path
import re

VERSION_PATTERN = re.compile(
    r"(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)"
    r"(?:-[0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*)?"
)


def runner_temp():
    """Only the GitHub runner's own temporary directory supplies the root."""
    root = Path(os.environ["RUNNER_TEMP"])
    if not root.is_absolute() or not root.is_dir():
        raise ValueError("Invalid runner temporary directory")
    return root.resolve(strict=True)


def checkout_version():
    """Read the fixed checkout file, never a caller-selected filename."""
    path = Path("VERSION")
    if path.is_symlink() or not path.is_file():
        raise ValueError("Invalid VERSION file")
    version = path.read_text(encoding="utf-8").rstrip("\n")
    if len(version) > 127 or not VERSION_PATTERN.fullmatch(version):
        raise ValueError("Invalid release version")
    if "-" in version and any(re.fullmatch(r"0[0-9]+", item)
                             for item in version.split("-", 1)[1].split(".")):
        raise ValueError("Invalid numeric prerelease identifier")
    return version


def ordinary_directory(path):
    """Reject directory symlinks at the boundaries of each handoff."""
    path = Path(path)
    if path.is_symlink() or not path.is_dir():
        raise ValueError("Missing or invalid directory")
    return path


def ordinary_file(path):
    """Reject symlinks and special files before opening a handoff file."""
    path = Path(path)
    if path.is_symlink() or not path.is_file():
        raise ValueError(f"Missing or invalid file: {path.name}")
    return path
