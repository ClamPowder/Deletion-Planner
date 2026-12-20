"""Find the deletion entry for a domain, URL or site name. Standard library only; copy it into your project.

    from lookup import Catalog
    cat = Catalog.load("dist/accounts.json")
    cat.match("https://accounts.snapchat.com/x")      # -> {"id": "snapchat", "url": ..., "difficulty": "easy", ...}
    cat.match("protonmail.ch")                         # aliases from overrides.yaml are already in domains
    cat.match(None, name="GitHub")                     # name fallback for username-search results
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from urllib.parse import urlsplit


def host_of(value: str) -> str:
    v = value.strip().lower()
    if "://" not in v:
        v = "//" + v
    host = (urlsplit(v).hostname or "").removeprefix("www.")
    return host


def _name_key(name: str) -> str:
    return re.sub(r"[^a-z0-9]", "", name.lower())


class Catalog:
    def __init__(self, sites: list[dict], meta: dict | None = None):
        self.sites = sites
        self.meta = meta or {}
        self.by_id = {s["id"]: s for s in sites}
        self.by_domain: dict[str, dict] = {}
        self.by_name: dict[str, dict] = {}
        for s in sites:
            for d in s.get("domains", []):
                self.by_domain.setdefault(d, s)
            self.by_name.setdefault(_name_key(s["name"]), s)

    @classmethod
    def load(cls, path: str | Path) -> "Catalog":
        doc = json.loads(Path(path).read_text(encoding="utf-8"))
        return cls(doc["sites"], {k: v for k, v in doc.items() if k != "sites"})

    def match_domain(self, value: str | None) -> dict | None:
        """Longest suffix wins: aws.amazon.com finds 'Amazon AWS' before 'Amazon'. Never matches a bare TLD."""
        if not value:
            return None
        parts = host_of(value).split(".")
        for i in range(len(parts) - 1):
            hit = self.by_domain.get(".".join(parts[i:]))
            if hit:
                return hit
        return None

    def match(self, url_or_domain: str | None, name: str | None = None) -> dict | None:
        hit = self.match_domain(url_or_domain)
        if hit is None and name:
            hit = self.match_domain(name) if "." in name else None
            hit = hit or self.by_name.get(_name_key(name))
        return hit
