"""Print the release notes of a final version: every section its candidates and its own release wrote.

    python scripts/release_notes.py 0.5.0    # the notes GitHub shows for v0.5.0

release-please writes the notes of a release from the commits since the previous tag, and in the
candidate cycle the previous tag of a final release is its last candidate. The notes of 0.5.0 would
therefore list only what changed after 0.5.0-rc3. A release candidate is a release of the same
version: `Release-As: 0.5.0-rc1` cuts `0.5.0-rc1` and the series ends at `0.5.0`, so CHANGELOG.md
carries a heading for each of them. This folds every `X.Y.Z-rcN` section into the `X.Y.Z` entry and
prints that entry for the release workflow, which sets it on a final release. A candidate keeps the
notes release-please wrote, which are what changed since the candidate before it.

It reads CHANGELOG.md alone and needs nothing but Python, because the release workflow runs it on a
checkout of the tag with no environment set up.
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

SOURCE = Path(__file__).resolve().parent.parent / "CHANGELOG.md"

# A heading names a version, optionally a prerelease suffix such as `-rc1`, optionally a compare
# link, and the date it was tagged.
RELEASE_RE = re.compile(
    r"^## \[?(?P<base>\d+\.\d+\.\d+)(?:-[0-9A-Za-z.]+)?\]?(?:\([^)]*\))? \((?P<date>\d{4}-\d{2}-\d{2})\)\s*$"
)
SECTION_RE = re.compile(r"^### (?P<name>.+?)\s*$")

PREAMBLE = ""
"""The key the lines above a release's first `###` heading are collected under."""


class Release:
    """One version of DeckTalk, with every section its releases wrote, newest release first."""

    def __init__(self, base: str, date: str) -> None:
        self.base = base
        self.date = date
        self.sections: dict[str, list[str]] = {}

    def add(self, name: str, lines: list[str]) -> None:
        """Keep these lines under their section, after anything a newer release of this version wrote.

        The blank lines around a chunk are dropped, because two cuts of one version write two
        chunks under one heading and the reader should meet one list rather than two.
        """
        kept = "\n".join(lines).strip("\n")
        self.sections.setdefault(name, [])
        if kept:
            self.sections[name].append(kept)


def parse(text: str) -> list[Release]:
    """Every version in CHANGELOG.md, newest first, with its release candidates folded into it.

    The file is newest first, so a version's own release is read before its candidates and its
    sections come first inside the merged entry.
    """
    releases: list[Release] = []
    by_base: dict[str, Release] = {}
    current: Release | None = None
    section, chunk = PREAMBLE, []
    for line in text.splitlines():
        heading = RELEASE_RE.match(line)
        named = SECTION_RE.match(line)
        if current is not None and (heading or named):
            current.add(section, chunk)
            chunk = []
        if heading:
            base, date = heading["base"], heading["date"]
            if base not in by_base:
                by_base[base] = Release(base, date)
                releases.append(by_base[base])
            current, section = by_base[base], PREAMBLE
        elif named and current is not None:
            section = named["name"]
        elif current is not None:
            chunk.append(line)
    if current is not None:
        current.add(section, chunk)
    return releases


def once(block: str) -> str:
    """A section's lines with each change listed once, however many commits and merges carried it.

    A squash merge and the commit it squashed both reach release-please, so one change can arrive
    twice with two different links. A bullet is the same change when its words before the first link
    are the same, and the first one is kept.
    """
    seen: set[str] = set()
    kept: list[str] = []
    for line in block.splitlines():
        subject = line.split(" ([", 1)[0]
        if line.startswith("* ") and subject in seen:
            continue
        seen.add(subject)
        kept.append(line)
    return "\n".join(kept)


def body(release: Release) -> str:
    """One release's sections as Markdown, with each section named once however many cuts wrote it.

    A section with no line under it is left out, because a name with nothing beneath it tells the
    reader nothing.
    """
    parts: list[str] = []
    for name, lines in release.sections.items():
        block = once("\n".join(lines).strip("\n"))
        if name == PREAMBLE:
            parts.append(block)
        elif block:
            parts.append(f"### {name}\n\n{block}")
    return re.sub(r"\n{3,}", "\n\n", "\n\n".join(part for part in parts if part).strip("\n"))


FINAL = re.compile(r"\d+\.\d+\.\d+")
"""A final version, which is the only kind whose notes this prints."""


def notes(text: str, version: str) -> str:
    """The folded entry of `version` in `text`, with each section under a level-three heading."""
    if not FINAL.fullmatch(version):
        raise SystemExit(f"{version} is a candidate, and a candidate keeps the notes release-please wrote")
    release = next((release for release in parse(text) if release.base == version), None)
    if release is None:
        raise SystemExit(f"CHANGELOG.md has no entry for {version}")
    return body(release) + "\n"


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("version", help="a final version, such as 0.5.0")
    args = ap.parse_args()
    sys.stdout.write(notes(SOURCE.read_text(encoding="utf-8"), args.version.removeprefix("v")))
    return 0


if __name__ == "__main__":
    sys.exit(main())
