"""Turn vault entries into a ranked deletion plan."""
from __future__ import annotations

import ipaddress
import re
from dataclasses import dataclass, field
from importlib import resources
from pathlib import Path

from .importers import Entry
from .lookup import Catalog, host_of

TIERS = {
    "quick": "Quick wins: there's a delete option",
    "email": "Email the company",
    "legal": "Send a privacy-law request",
    "unknown": "Not in the directory: find the delete option yourself",
    "skipped": "Skipped",
}
TIER_ORDER = list(TIERS)
DIFFICULTY_RANK = {"easy": 0, "medium": 1, "hard": 2, "limited": 3, "impossible": 4}

LAWS = {
    "pipeda": ("the Personal Information Protection and Electronic Documents Act (PIPEDA), Principle 4.3.8 "
               "(withdrawal of consent) and 4.5 (retention)", 30),
    "law25": ("Quebec's Act respecting the protection of personal information in the private sector (Law 25), "
              "s. 28 and 28.1", 30),
    "gdpr": ("Article 17 of the General Data Protection Regulation (right to erasure)", 30),
    "ukgdpr": ("Article 17 of the UK GDPR (right to erasure)", 30),
    "ccpa": ("the California Consumer Privacy Act, Cal. Civ. Code § 1798.105 (right to delete)", 45),
}

_APP_SCHEME = re.compile(r"^(androidapp|ios-app|app)://", re.I)


@dataclass
class Item:
    key: str
    name: str
    tier: str
    site: dict | None = None
    hosts: list[str] = field(default_factory=list)
    usernames: list[str] = field(default_factory=list)
    vault_names: list[str] = field(default_factory=list)
    reason: str = ""

    @property
    def count(self) -> int:
        return max(1, len(self.usernames))


def default_catalog() -> Catalog:
    path = resources.files("deletion_planner") / "data" / "accounts.json"
    return Catalog.load(Path(str(path)))


def _is_local(host: str) -> bool:
    if not host or "." not in host:
        return True
    if host.endswith((".local", ".lan", ".home", ".internal", ".localhost", ".arpa", ".test")):
        return True
    try:
        ip = ipaddress.ip_address(host)
        return ip.is_private or ip.is_loopback or ip.is_link_local
    except ValueError:
        return False


def _tier(site: dict) -> str:
    d = site.get("difficulty")
    if d in ("easy", "medium") and site.get("url"):
        return "quick"
    if site.get("email") and d not in ("limited", "impossible"):
        return "email"
    return "legal"


def build(entries: list[Entry], catalog: Catalog | None = None, keep: set[str] | None = None) -> list[Item]:
    catalog = catalog or default_catalog()
    keep = {k.strip().lower() for k in (keep or set()) if k.strip()}
    items: dict[str, Item] = {}

    for e in entries:
        hosts = [host_of(u) for u in e.urls if not _APP_SCHEME.match(u)]
        hosts = [h for h in dict.fromkeys(hosts) if h]
        web = [h for h in hosts if not _is_local(h)]
        site = next((s for s in (catalog.match(h) for h in web) if s), None) or catalog.match(None, name=e.name or None)

        if site:
            key, name = f"site:{site['id']}", site["name"]
        elif web:
            key, name = f"host:{web[0]}", e.name or web[0]
        elif hosts:
            key, name = f"local:{hosts[0]}", e.name or hosts[0]
        else:
            key, name = f"name:{(e.name or '?').lower()}", e.name or "(unnamed item)"

        it = items.get(key)
        if it is None:
            if site:
                tier = _tier(site)
            elif web:
                tier = "unknown"
            else:
                tier = "skipped"
            reason = "" if tier != "skipped" else ("local or private address" if hosts else "no website saved")
            it = items[key] = Item(key, name, tier, site, reason=reason)
        it.hosts = list(dict.fromkeys(it.hosts + web))
        if e.username and e.username not in it.usernames:
            it.usernames.append(e.username)
        if e.name and e.name not in it.vault_names:
            it.vault_names.append(e.name)

    for it in items.values():
        tags = {it.key.split(":", 1)[1], it.name.lower(), *it.hosts, *(it.site or {}).get("domains", [])}
        if tags & keep:
            it.tier, it.reason = "skipped", "on your keep list"

    def rank(it: Item):
        diff = DIFFICULTY_RANK.get((it.site or {}).get("difficulty"), 9)
        return (TIER_ORDER.index(it.tier), diff, -it.count, it.name.lower())

    return sorted(items.values(), key=rank)


def legal_request(it: Item, law: str = "pipeda", full_name: str = "[Your full name]") -> dict:
    law_text, days = LAWS[law]
    who = it.site["name"] if it.site else it.name
    accounts = "\n".join(f"  - {u}" for u in it.usernames) or "  - [the email or username on the account]"
    body = (
        f"To the {who} privacy officer,\n\n"
        f"I am asking you to delete my account and all personal information you hold about me, under {law_text}. "
        f"I also withdraw my consent to any further collection, use or disclosure of my personal information.\n\n"
        f"The account is registered under:\n{accounts}\n\n"
        f"Please confirm in writing within {days} days that the account and its data have been deleted, including "
        f"from backups and from any third parties you shared it with, or tell me which legal obligation requires "
        f"you to keep any of it.\n\n"
        f"Regards,\n{full_name}"
    )
    return {"to": (it.site or {}).get("privacy_email") or (it.site or {}).get("email") or "",
            "subject": f"Account deletion request — {who}", "body": body}
