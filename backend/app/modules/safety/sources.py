"""How each interaction source is mapped into the one interaction store (M10, ADR-035).

Every source has a small JSON file in backend/data/source_mappings/, named after the
source. It says:
- source: the name stored on every row ("ddinter");
- licence and attribution, shown in the About screen and THIRD_PARTY_NOTICES.md;
- kinds: which kinds of interaction the source may provide;
- channels: the ways the source can be read, newest and preferred first. For the same
  pair a row from an earlier channel replaces a row from a later one (DDInter: drug
  pages replace the downloaded files);
- severity: the source's own words -> our levels. A word that is not listed stops the
  import: a level is never guessed.

Adding a source later means adding one mapping file and an importer that reads its data
through `load_mapping()`; the check itself does not change.
"""

import json
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from app.modules.safety.models import InteractionKind, Severity

MAPPINGS_DIR = Path(__file__).resolve().parents[3] / "data" / "source_mappings"
_FIELDS = {"source", "title", "licence", "attribution", "kinds", "channels", "severity"}


class MappingError(Exception):
    """A mapping file is malformed, or a source used a word its mapping does not list."""


@dataclass(frozen=True)
class SourceMapping:
    source: str
    title: str
    licence: str
    attribution: str
    kinds: frozenset[str]
    channels: tuple[str, ...]  # preferred first
    severity_words: dict[str, str]

    def severity(self, raw: str) -> str:
        """Our level for the source's own word, compared exactly (after trimming)."""
        try:
            return self.severity_words[raw.strip()]
        except KeyError:
            raise MappingError(
                f"{self.source}: severity {raw!r} is not in its mapping file"
            ) from None

    def check_kind(self, kind: str) -> None:
        if kind not in self.kinds:
            raise MappingError(f"{self.source} does not provide {kind} interactions")

    def replaces(self, channel: str, other: str) -> bool:
        """True when a row read through `channel` replaces one read through `other`."""
        order = self.channels
        if channel not in order or other not in order:
            raise MappingError(f"{self.source}: unknown channel {channel!r} or {other!r}")
        return order.index(channel) < order.index(other)


def parse_mapping(data: dict, name: str) -> SourceMapping:
    """Check one mapping file's content; raise MappingError listing every problem."""
    problems = []
    if set(data) != _FIELDS:
        problems.append(f"fields must be exactly {sorted(_FIELDS)}")
        raise MappingError(f"{name}: " + "; ".join(problems))
    if data["source"] != name:
        problems.append(f"source {data['source']!r} must match the file name")
    if not 1 <= len(data["source"]) <= 20:
        problems.append("source must be 1-20 characters (the database column)")
    kinds = set(data["kinds"])
    if not kinds or not kinds <= set(InteractionKind):
        problems.append(f"kinds must be some of {[k.value for k in InteractionKind]}")
    if not data["channels"] or any(len(c) > 20 for c in data["channels"]):
        problems.append("channels must be 1-20 characters each, at least one")
    words = data["severity"]
    if not words:
        problems.append("severity mapping is empty")
    bad = sorted({level for level in words.values() if level not in set(Severity)})
    if bad:
        problems.append(f"unknown levels {bad}")
    if any(len(word) > 100 for word in words):
        problems.append("a severity word is longer than 100 characters (the database column)")
    if problems:
        raise MappingError(f"{name}: " + "; ".join(problems))
    return SourceMapping(
        source=data["source"],
        title=data["title"],
        licence=data["licence"],
        attribution=data["attribution"],
        kinds=frozenset(kinds),
        channels=tuple(data["channels"]),
        severity_words=dict(words),
    )


@lru_cache
def load_mapping(source: str, folder: Path = MAPPINGS_DIR) -> SourceMapping:
    path = folder / f"{source}.json"
    if not path.is_file():
        raise MappingError(f"No mapping file for source {source!r} ({path})")
    return parse_mapping(json.loads(path.read_text(encoding="utf-8")), source)
