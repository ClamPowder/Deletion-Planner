"""Write the plan as a self-contained HTML page, Markdown or CSV."""
from __future__ import annotations

import csv
import html
import io
import re
from datetime import date
from urllib.parse import urlsplit

from .plan import TIERS, Item, legal_request

GENERIC_STEPS = ("Sign in (use 'forgot password' if needed). Look under Settings → Account, Privacy or Security for "
                 "Delete or Close account. Remove what you can first: profile, posts, payment methods, linked apps. "
                 "No option? Find the privacy contact in their privacy policy and send the legal request.")


def mask(u: str) -> str:
    if "@" in u:
        local, dom = u.split("@", 1)
        return (local[:2] + "•" * max(1, len(local) - 2)) + "@" + dom
    return u[:2] + "•" * max(1, len(u) - 2) if len(u) > 2 else "•" * len(u)


def safe_url(u: str | None) -> str:
    if not u:
        return ""
    try:
        parts = urlsplit(u.strip())
    except ValueError:
        return ""
    return u.strip() if parts.scheme in ("http", "https") and parts.netloc else ""


def _users(it: Item, masked: bool) -> list[str]:
    return [mask(u) if masked else u for u in it.usernames]


def _strip_md_links(text: str) -> str:
    return re.sub(r"\[([^\]]+)\]\((https?://[^)\s]+)\)", r"\1 (\2)", text or "")


def summary(items: list[Item]) -> dict:
    out = {t: 0 for t in TIERS}
    for it in items:
        out[it.tier] += 1
    return out


# ---------------------------------------------------------------- Markdown
def to_markdown(items: list[Item], law: str = "pipeda", masked: bool = False) -> str:
    s = summary(items)
    lines = [f"# Deletion plan — {date.today().isoformat()}", "",
             " · ".join(f"{TIERS[t].split(':')[0]}: {n}" for t, n in s.items() if n), ""]
    for tier, title in TIERS.items():
        group = [i for i in items if i.tier == tier]
        if not group:
            continue
        lines += [f"## {title} ({len(group)})", ""]
        for it in group:
            site = it.site or {}
            users = ", ".join(_users(it, masked)) or "—"
            lines.append(f"- [ ] **{it.name}** — {users}")
            if tier == "skipped":
                lines.append(f"  - Skipped: {it.reason}")
                continue
            if safe_url(site.get("url")):
                lines.append(f"  - Delete: {site['url']}")
            if site.get("notes"):
                lines.append(f"  - Notes: {_strip_md_links(site['notes'])}")
            if tier == "email" and site.get("email"):
                lines.append(f"  - Email {site['email']}" + (f", subject \"{site['email_subject']}\"" if site.get("email_subject") else ""))
            if tier == "unknown":
                lines.append(f"  - {GENERIC_STEPS}")
            if tier == "legal":
                req = legal_request(it, law)
                if req["to"]:
                    lines.append(f"  - Privacy contact: {req['to']}")
                lines.append("  - Request (send from the account's email):")
                lines += ["", "    " + req["body"].replace("\n", "\n    "), ""]
        lines.append("")
    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------- CSV
def to_csv(items: list[Item], masked: bool = False) -> str:
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["tier", "name", "accounts", "difficulty", "delete_url", "email", "hosts", "reason"])
    for it in items:
        site = it.site or {}
        row = [it.tier, it.name, "; ".join(_users(it, masked)), site.get("difficulty", ""), safe_url(site.get("url")),
               site.get("email", ""), "; ".join(it.hosts), it.reason]
        # neutralise spreadsheet formulas: a vault item named "=HYPERLINK(...)" must not execute in Excel
        w.writerow([("'" + c) if isinstance(c, str) and c[:1] in ("=", "+", "-", "@", "\t", "\r") else c for c in row])
    return buf.getvalue()


# ---------------------------------------------------------------- HTML
CSS = """
body{font:15px/1.5 system-ui,sans-serif;max-width:960px;margin:2rem auto;padding:0 1rem;color:#1b1f24;background:#fff}
h1{font-size:1.6rem}h2{margin-top:2rem;font-size:1.15rem;border-bottom:1px solid #ddd;padding-bottom:.3rem}
.kpis{display:flex;gap:.75rem;flex-wrap:wrap}.kpi{border:1px solid #ddd;border-radius:8px;padding:.5rem .9rem}
.kpi b{font-size:1.3rem;display:block}.item{border:1px solid #e3e3e3;border-radius:8px;padding:.7rem .9rem;margin:.6rem 0}
.item h3{margin:0;font-size:1rem;display:flex;gap:.5rem;align-items:center}.muted{color:#5c6670;font-size:.9rem}
.pill{font-size:.75rem;border-radius:99px;padding:.05rem .5rem;background:#eef}.easy{background:#dfd}.medium{background:#ffd}
.hard,.limited{background:#fde}.impossible{background:#fcc}pre{white-space:pre-wrap;background:#f6f8fa;padding:.7rem;border-radius:6px;font-size:.85rem}
a.btn{display:inline-block;margin-top:.4rem;padding:.2rem .7rem;border:1px solid #888;border-radius:6px;text-decoration:none;color:inherit}
input[type=checkbox]{transform:scale(1.2)}
@media (prefers-color-scheme:dark){body{background:#111;color:#e6e6e6}.item,.kpi{border-color:#333}pre{background:#1c1c1c}
.pill{background:#334}.easy{background:#243}.medium{background:#442}.hard,.limited{background:#523}.impossible{background:#622}}
@media print{a.btn{display:none}}
"""


def _link(url: str, text: str) -> str:
    u = safe_url(url)
    return f'<a class="btn" href="{html.escape(u)}" target="_blank" rel="noopener noreferrer">{html.escape(text)}</a>' if u else ""


def to_html(items: list[Item], law: str = "pipeda", masked: bool = False) -> str:
    e = html.escape
    s = summary(items)
    parts = [
        "<!DOCTYPE html><html lang=en><head><meta charset=utf-8>",
        # no scripts, no remote loads: the page can't send anything anywhere
        "<meta http-equiv=\"Content-Security-Policy\" content=\"default-src 'none'; style-src 'unsafe-inline'; img-src 'none'\">",
        "<meta name=referrer content=no-referrer><meta name=viewport content=\"width=device-width,initial-scale=1\">",
        f"<title>Deletion plan</title><style>{CSS}</style></head><body>",
        f"<h1>Deletion plan</h1><p class=muted>Built {date.today().isoformat()} from your password-manager export. "
        "This file lists which accounts you have. Keep it private, and delete the export file now that it's built.</p>",
        "<div class=kpis>" + "".join(f"<div class=kpi><b>{n}</b>{e(TIERS[t].split(':')[0])}</div>" for t, n in s.items() if n)
        + "</div>",
    ]
    for tier, title in TIERS.items():
        group = [i for i in items if i.tier == tier]
        if not group:
            continue
        parts.append(f"<h2>{e(title)} ({len(group)})</h2>")
        for it in group:
            site = it.site or {}
            diff = site.get("difficulty")
            pill = f'<span class="pill {e(diff)}">{e(diff)}</span>' if diff in ("easy", "medium", "hard", "limited", "impossible") else ""
            users = ", ".join(e(u) for u in _users(it, masked)) or "—"
            body = [f"<div class=item><h3><input type=checkbox aria-label=done> {e(it.name)} {pill}</h3>",
                    f"<div class=muted>{users}{' · ' + e(', '.join(it.hosts)) if it.hosts else ''}</div>"]
            if tier == "skipped":
                body.append(f"<div class=muted>Skipped: {e(it.reason)}</div>")
            else:
                if site.get("notes"):
                    body.append(f"<p>{e(_strip_md_links(site['notes']))}</p>")
                body.append(_link(site.get("url"), "Open delete page ↗"))
                if tier == "email" and site.get("email"):
                    body.append(f"<p>Email <b>{e(site['email'])}</b>" +
                                (f" with the subject “{e(site['email_subject'])}”" if site.get("email_subject") else "") + "</p>")
                    if site.get("email_body"):
                        body.append(f"<pre>{e(site['email_body'])}</pre>")
                if tier == "unknown":
                    body.append(f"<p class=muted>{e(GENERIC_STEPS)}</p>")
                if tier == "legal":
                    req = legal_request(it, law)
                    to = f"To: {e(req['to'])}<br>" if req["to"] else "Send to the privacy contact in their privacy policy.<br>"
                    body.append(f"<p class=muted>{to}Subject: {e(req['subject'])}<br>Send it from the account's email "
                                f"address so they can verify it's you.</p><pre>{e(req['body'])}</pre>")
            body.append("</div>")
            parts.append("".join(body))
    parts.append("<p class=muted>Deletion instructions from Account Deletions (built on JustDeleteMe). Not legal advice.</p>"
                 "</body></html>")
    return "\n".join(parts)
