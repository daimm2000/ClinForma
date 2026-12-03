"""Specialist profiles: one Markdown file per specialist in ``prompts/profiles/`` (front matter + notes).

Adding or removing a specialist means adding or removing a profile file (brief §4.2). The fixed workflow
runs every profile, in file-name order.
"""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache

import yaml

from clinforma.prompts import PROMPT_DIR


@dataclass(frozen=True)
class Profile:
    name: str
    title: str
    domain: str
    notes: str

    @property
    def role(self) -> str:
        return f"specialist:{self.name}"


@lru_cache(maxsize=1)
def load_profiles() -> dict[str, Profile]:
    out = {}
    for p in sorted((PROMPT_DIR / "profiles").glob("*.md")):
        text = p.read_text(encoding="utf-8")
        if not text.startswith("---"):
            raise ValueError(f"{p.name}: missing front matter")
        _, fm, body = text.split("---", 2)
        meta = yaml.safe_load(fm)
        for k in ("name", "title", "domain"):
            if not meta.get(k):
                raise ValueError(f"{p.name}: front matter needs '{k}'")
        if meta["name"] != p.stem:
            raise ValueError(f"{p.name}: name must equal the file name")
        out[meta["name"]] = Profile(meta["name"], meta["title"], " ".join(str(meta["domain"]).split()), body.strip())
    return out


def roster_text(profiles: dict[str, Profile]) -> str:
    return "\n".join(f"- `{p.name}` ({p.title}): {p.domain}" for p in profiles.values())
