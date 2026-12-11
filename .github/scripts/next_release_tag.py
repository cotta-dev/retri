#!/usr/bin/env python3
"""Select a release tag from local Git tags without changing the repository."""

import argparse
import re
import subprocess
import sys


VERSION = re.compile(r"v(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)")


def next_tag(refs, bump, run_id=None):
    """Reuse this run's annotated tag, or increment the highest stable version."""
    versions = []
    retry_tags = []
    for ref in refs.splitlines():
        tag, object_type, subject = ref.split("\t", 2)
        match = VERSION.fullmatch(tag)
        if not match:
            continue
        versions.append(tuple(int(part) for part in match.groups()))
        if run_id and object_type == "tag" and subject == f"retri-release-run:{run_id}":
            retry_tags.append(tag)
    if len(retry_tags) > 1:
        raise ValueError("Multiple release tags belong to this workflow run; inspect them manually.")
    if retry_tags:
        return retry_tags[0]
    major, minor, patch = max(versions, default=(0, 0, 0))
    if bump == "major":
        major, minor, patch = major + 1, 0, 0
    elif bump == "minor":
        minor, patch = minor + 1, 0
    elif bump == "patch":
        patch += 1
    else:
        raise ValueError("bump must be patch, minor, or major")
    return f"v{major}.{minor}.{patch}"


def main():
    parser = argparse.ArgumentParser(
        description=__doc__,
        epilog=(
            "Examples: python3 .github/scripts/next_release_tag.py patch; "
            "python3 .github/scripts/next_release_tag.py minor --run-id 123. "
            "Requires Python 3 and Git, and read access to a local repository. "
            "Prints one tag; does not write tags, contact remote hosts, or publish releases. "
            "With no stable tags, uses v0.0.0 as the base."
        ),
    )
    parser.add_argument("bump", choices=("patch", "minor", "major"), help="version component to increment")
    parser.add_argument("--run-id", help="reuse an annotated tag for this Actions run (default: no reuse)")
    args = parser.parse_args()
    if args.run_id is not None and not re.fullmatch(r"[1-9][0-9]*", args.run_id):
        parser.error("--run-id must be a positive integer")
    try:
        refs = subprocess.run(
            ["git", "for-each-ref", "--format=%(refname:strip=2)%09%(objecttype)%09%(contents:subject)", "refs/tags/v*"],
            check=True, capture_output=True, text=True, timeout=30,
        ).stdout
        print(next_tag(refs, args.bump, args.run_id))
    except (OSError, subprocess.SubprocessError, ValueError) as exc:
        print(f"Cannot select release tag: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
