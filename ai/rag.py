"""Finds passages in the project's own notes. Search is BM25 in plain Python, so it is free and repeatable."""
from __future__ import annotations

import math
import re
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

DOCS = Path(__file__).resolve().parents[1] / "docs"
FILES = ("methods.md", "data_notes.md")
STOP = set("a an and are as at be by can do does for from how i in is it its me my of on or that the this to was we "
           "what when which who why will with you your".split())


@dataclass(frozen=True)
class Passage:
    title: str
    text: str
    file: str

    @property
    def anchor(self) -> str:
        return re.sub(r"[^a-z0-9 -]", "", self.title.lower()).replace(" ", "-")


def words(text: str) -> list[str]:
    found = re.findall(r"[a-z0-9]+", text.lower().replace("’", "'").replace("'t", "t"))
    return [re.sub(r"(ing|ed|es|s)$", "", w) if len(w) > 4 else w for w in found if w not in STOP]


def passages(folder: Path = DOCS) -> list[Passage]:
    result = []
    for file in FILES:
        for block in re.split(r"^## ", (folder / file).read_text(encoding="utf-8"), flags=re.M)[1:]:
            title, _, text = block.partition("\n")
            result.append(Passage(title.strip(), text.strip(), file))
    return result


class Search:
    def __init__(self, items: list[Passage] | None = None, k1: float = 1.5, b: float = 0.75):
        self.items, self.k1, self.b = items or passages(), k1, b
        # A title says what a passage is about, so it counts three times.
        self.counts = [Counter(words(f"{p.title} " * 3 + p.text)) for p in self.items]
        self.lengths = [sum(c.values()) for c in self.counts]
        self.average = sum(self.lengths) / len(self.lengths)
        self.found_in = Counter(word for c in self.counts for word in c)

    def top(self, question: str, n: int = 4) -> list[Passage]:
        scores = []
        for item, count, length in zip(self.items, self.counts, self.lengths):
            score = 0.0
            for word in set(words(question)):
                if count[word]:
                    rarity = math.log(1 + (len(self.items) - self.found_in[word] + 0.5) / (self.found_in[word] + 0.5))
                    score += rarity * count[word] * (self.k1 + 1) / (
                        count[word] + self.k1 * (1 - self.b + self.b * length / self.average))
            if score:
                scores.append((score, item))
        return [item for _, item in sorted(scores, key=lambda s: -s[0])[:n]]
