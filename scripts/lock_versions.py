#!/usr/bin/env python3

from __future__ import annotations

import re
import sys
from pathlib import Path


DISPLAY_NAMES = {
    "mojo": "Mojo",
    "max": "MAX",
    "modular": "Modular",
    "mojo-compiler": "Mojo compiler",
}


def usage() -> None:
    print(
        "usage:\n"
        "  lock_versions.py LOCKFILE PACKAGE...\n"
        "  lock_versions.py --markdown OLD_LOCK NEW_LOCK PACKAGE...\n"
        "  lock_versions.py --title OLD_LOCK NEW_LOCK PACKAGE...",
        file=sys.stderr,
    )
    raise SystemExit(2)


def display_name(package: str) -> str:
    return DISPLAY_NAMES.get(package, package)


def extract_versions(lockfile: Path, packages: list[str]) -> dict[str, str]:
    text = lockfile.read_text(errors="replace")
    lines = text.splitlines()

    return {
        package: find_package_version(text, lines, package) or "unknown"
        for package in packages
    }


def find_package_version(text: str, lines: list[str], package: str) -> str | None:
    return (
        find_conda_url_version(text, package)
        or find_dependency_pin_version(lines, package)
        or find_name_version_block(lines, package)
    )


def find_conda_url_version(text: str, package: str) -> str | None:
    # Matches Pixi lockfile package URLs like:
    #
    # https://conda.modular.com/max-nightly/linux-64/mojo-1.0.0b2.dev2026060806-release.conda
    # https://conda.modular.com/max-nightly/linux-64/max-26.4.0.dev2026060806-3.14release.conda
    #
    # Conda package filename shape:
    #   {name}-{version}-{build}.conda
    #
    # Version starts with a digit, which avoids confusing package-name hyphens
    # like "mojo-compiler".

    pattern = re.compile(
        rf"/{re.escape(package)}-"
        rf"(?P<version>[0-9][A-Za-z0-9_.!+]*?)"
        rf"-[^/\s]+\.conda"
    )

    matches = list(pattern.finditer(text))
    if not matches:
        return None

    # Prefer the last concrete package occurrence. In pixi.lock this is usually
    # the actual package record, not only the environment solve list.
    return matches[-1].group("version")


def find_dependency_pin_version(lines: list[str], package: str) -> str | None:
    # Matches dependency pins like:
    #
    # - mojo-compiler ==1.0.0b2.dev2026060806
    # - max-core ==26.4.0.dev2026060806

    pattern = re.compile(
        rf"^\s*-\s*{re.escape(package)}\s*==\s*(?P<version>[^\s]+)\s*$"
    )

    for line in lines:
        match = pattern.match(line)
        if match:
            return match.group("version")

    return None


def find_name_version_block(lines: list[str], package: str) -> str | None:
    # Fallback for other lockfile shapes:
    #
    # name = "mojo"
    # version = "..."
    #
    # or:
    #
    # - name: mojo
    #   version: ...

    name_patterns = [
        re.compile(rf'^\s*name\s*=\s*"{re.escape(package)}"\s*$'),
        re.compile(rf"^\s*name\s*=\s*'{re.escape(package)}'\s*$"),
        re.compile(rf"^\s*-?\s*name\s*:\s*{re.escape(package)}\s*$"),
        re.compile(rf'^\s*-?\s*name\s*:\s*"{re.escape(package)}"\s*$'),
        re.compile(rf"^\s*-?\s*name\s*:\s*'{re.escape(package)}'\s*$"),
    ]

    version_patterns = [
        re.compile(r'^\s*version\s*=\s*"([^"]+)"\s*$'),
        re.compile(r"^\s*version\s*=\s*'([^']+)'\s*$"),
        re.compile(r"^\s*version\s*:\s*([^\s#]+)\s*$"),
        re.compile(r'^\s*version\s*:\s*"([^"]+)"\s*$'),
        re.compile(r"^\s*version\s*:\s*'([^']+)'\s*$"),
    ]

    for i, line in enumerate(lines):
        if not any(pattern.match(line) for pattern in name_patterns):
            continue

        for candidate in lines[i : min(len(lines), i + 30)]:
            for pattern in version_patterns:
                match = pattern.match(candidate)
                if match:
                    return match.group(1)

    return None


def print_plain(lockfile: Path, packages: list[str]) -> None:
    versions = extract_versions(lockfile, packages)

    for package in packages:
        print(f"{package}: {versions[package]}")


def print_markdown(old_lock: Path, new_lock: Path, packages: list[str]) -> None:
    old = extract_versions(old_lock, packages)
    new = extract_versions(new_lock, packages)

    print("## Version changes")
    print()
    print("| Package | Old | New |")
    print("|---|---:|---:|")
    for package in packages:
        print(
            f"| `{display_name(package)}` | "
            f"`{old[package]}` | "
            f"`{new[package]}` |"
        )


def print_title(old_lock: Path, new_lock: Path, packages: list[str]) -> None:
    new = extract_versions(new_lock, packages)

    parts = []
    for package in packages:
        parts.append(f"{display_name(package)} {new[package]}")

    print("[Deps] Pin lockfiles to " + ", ".join(parts))


def main() -> None:
    args = sys.argv[1:]

    if not args:
        usage()

    mode = "plain"

    if args[0] in {"--markdown", "--title"}:
        mode = args.pop(0)

    if mode == "plain":
        if len(args) < 2:
            usage()

        lockfile = Path(args[0])
        packages = args[1:]
        print_plain(lockfile, packages)
        return

    if len(args) < 3:
        usage()

    old_lock = Path(args[0])
    new_lock = Path(args[1])
    packages = args[2:]

    if mode == "--markdown":
        print_markdown(old_lock, new_lock, packages)
        return

    if mode == "--title":
        print_title(old_lock, new_lock, packages)
        return

    usage()


if __name__ == "__main__":
    main()
