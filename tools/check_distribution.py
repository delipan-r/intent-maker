from __future__ import annotations

import argparse
from pathlib import Path, PurePosixPath
import re
import tarfile
import zipfile


FORBIDDEN_DIRECTORIES = {".itirf", "domains", "fixtures", "frameworks", "policies"}
FORBIDDEN_FILES = {
    "audit.jsonl",
    "feedback.json",
    "manifest.json",
    "policy.json",
    "reviews.json",
}
SECRET_PATTERNS = (
    re.compile(rb"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----"),
    re.compile(rb"AKIA[0-9A-Z]{16}"),
    re.compile(rb"sk-[A-Za-z0-9]{20,}"),
    re.compile(rb"gh[pousr]_[A-Za-z0-9]{30,}"),
    re.compile(rb"xox[baprs]-[A-Za-z0-9-]{20,}"),
    re.compile(rb"AIza[0-9A-Za-z_-]{35}"),
)


def forbidden_entry(name: str) -> bool:
    path = PurePosixPath(name)
    parts = set(path.parts)
    return (
        bool(parts & FORBIDDEN_DIRECTORIES)
        or path.name in FORBIDDEN_FILES
        or path.suffix.casefold() in {".db", ".sqlite", ".sqlite3"}
    )


def inspect_wheel(path: Path) -> None:
    with zipfile.ZipFile(path) as archive:
        forbidden = sorted(name for name in archive.namelist() if forbidden_entry(name))
        secret_entries = sorted(
            name
            for name in archive.namelist()
            if not name.endswith("/")
            and any(pattern.search(archive.read(name)) for pattern in SECRET_PATTERNS)
        )
    if forbidden:
        raise ValueError(
            f"distribution contains private deployment data: {', '.join(forbidden)}"
        )
    if secret_entries:
        raise ValueError(
            f"distribution contains possible secret material: {', '.join(secret_entries)}"
        )


def inspect_sdist(path: Path) -> None:
    with tarfile.open(path, "r:gz") as archive:
        files = tuple(member for member in archive.getmembers() if member.isfile())
        forbidden = sorted(member.name for member in files if forbidden_entry(member.name))
        secret_entries = []
        for member in files:
            stream = archive.extractfile(member)
            content = stream.read() if stream is not None else b""
            if any(pattern.search(content) for pattern in SECRET_PATTERNS):
                secret_entries.append(member.name)
    if forbidden:
        raise ValueError(
            f"distribution contains private deployment data: {', '.join(forbidden)}"
        )
    if secret_entries:
        raise ValueError(
            "distribution contains possible secret material: "
            + ", ".join(sorted(secret_entries))
        )


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("distributions", nargs="+", type=Path)
    arguments = parser.parse_args()
    for distribution in arguments.distributions:
        if distribution.name.endswith(".whl"):
            inspect_wheel(distribution)
        elif distribution.name.endswith(".tar.gz"):
            inspect_sdist(distribution)
        else:
            raise ValueError(f"unsupported distribution: {distribution}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())