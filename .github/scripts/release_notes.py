"""Notes d'une release GitHub, tirées du <news> d'addon.xml.

Reprend le texte de chaque version publiée depuis le tag précédent (par
exemple 1.22.11 et 1.22.10 pour la release v1.22.11 qui suit v1.22.9),
la plus récente d'abord, puis le lien vers toutes les modifications.

Usage : release_notes.py <tag> <addon.xml>
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
import xml.etree.ElementTree as ET

_VERSION = re.compile(r"(?:^|\s)(\d+\.\d+\.\d+) : ")


def _key(version: str) -> tuple[int, ...]:
    return tuple(int(part) for part in version.split("."))


def news_segments(news: str) -> list[tuple[str, str]]:
    """[(version, texte)] dans l'ordre du <news>."""
    parts = _VERSION.split(news.strip())
    return [(parts[i], parts[i + 1].strip()) for i in range(1, len(parts) - 1, 2)]


def build_notes(tag: str, news: str, previous: str | None, repo: str | None) -> str:
    current = _key(tag.lstrip("v"))
    low = _key(previous.lstrip("v")) if previous else None
    kept = [
        (version, text)
        for version, text in news_segments(news)
        if _key(version) <= current and (low is None or _key(version) > low)
    ]
    if low is None:
        kept = kept[:1]
    kept.sort(key=lambda entry: _key(entry[0]), reverse=True)
    lines: list[str] = []
    for version, text in kept:
        lines += ["### " + version, "", text[:1].upper() + text[1:], ""]
    if previous and repo:
        lines.append(
            "Toutes les modifications : https://github.com/%s/compare/%s...%s"
            % (repo, previous, tag)
        )
    return "\n".join(lines).strip() + "\n"


def previous_tag(tag: str) -> str | None:
    result = subprocess.run(
        ["git", "describe", "--tags", "--abbrev=0", "--match", "v*", tag + "^"],
        capture_output=True,
        text=True,
    )
    return result.stdout.strip() or None


def main() -> None:
    tag, addon_xml = sys.argv[1], sys.argv[2]
    news = ET.parse(addon_xml).getroot().findtext(".//news") or ""
    sys.stdout.write(
        build_notes(tag, news, previous_tag(tag), os.environ.get("GITHUB_REPOSITORY"))
    )


if __name__ == "__main__":
    main()
