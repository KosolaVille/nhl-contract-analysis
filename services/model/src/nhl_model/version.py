"""Which model made a run: a fingerprint of the model's own code and data files.

`git_sha` cannot answer that, because it changes with every commit, also when only the site
changed. Two runs with the same fingerprint and options differ only in what they read."""

from __future__ import annotations

from hashlib import sha256
from pathlib import Path

SUFFIXES = {".py", ".json"}


def model_version(folder: Path = Path(__file__).parent) -> str:
    """Twelve hex digits over the name and content of every code and data file in the
    package. Line endings are evened out, so a Windows checkout gives the same answer."""
    digest = sha256()
    files = [p for p in folder.rglob("*") if p.is_file() and p.suffix in SUFFIXES]
    for path in sorted(files, key=lambda p: p.relative_to(folder).as_posix()):
        body = path.read_bytes().replace(b"\r\n", b"\n")
        digest.update(f"{path.relative_to(folder).as_posix()}\0{len(body)}\0".encode())
        digest.update(body)
    return digest.hexdigest()[:12]
