"""Read password-manager exports into a list of Entry(name, url, username).

Only three fields are ever kept: the item name, its URLs and its username or email. Passwords, TOTP secrets,
notes, card numbers and custom fields are dropped as each row is read and never stored, logged or written out.

Supported (format id: what to export):
  bitwarden-json   Bitwarden  > Export vault > .json (unencrypted)
  bitwarden-csv    Bitwarden  > Export vault > .csv
  protonpass-zip   Proton Pass > Export > unencrypted .zip
  protonpass-json  the data.json inside that zip
  protonpass-csv   Proton Pass > Export > .csv
  1password-1pux   1Password  > Export > .1pux
  1password-csv    1Password  > Export > .csv
  keeper-json      Keeper     > Export > JSON
  keeper-csv       Keeper     > Export > CSV (no header row)
  nordpass-csv     NordPass   > Export items > .csv
"""
from __future__ import annotations

import csv
import io
import json
import zipfile
from dataclasses import dataclass, field
from pathlib import Path

MAX_EXPORT_BYTES = 200 * 1024 * 1024     # refuse anything bigger: a vault export is never this large
MAX_MEMBER_BYTES = 200 * 1024 * 1024     # same cap on a decompressed zip member (zip-bomb guard)
csv.field_size_limit(10 * 1024 * 1024)


class ExportError(ValueError):
    """The file isn't a supported, unencrypted export."""


@dataclass
class Entry:
    name: str
    urls: list[str] = field(default_factory=list)
    username: str = ""
    source: str = ""          # format id

    def __post_init__(self):
        self.name = (self.name or "").strip()
        self.username = (self.username or "").strip()
        self.urls = [u.strip() for u in dict.fromkeys(self.urls or []) if u and u.strip()]


# ---------------------------------------------------------------- helpers
def _first(row: dict, *keys: str) -> str:
    for k in keys:
        v = row.get(k)
        if v:
            return str(v)
    return ""


def _split_urls(*values: str) -> list[str]:
    out: list[str] = []
    for v in values:
        for part in (v or "").replace("\r", "\n").replace(",", "\n").split("\n"):
            if part.strip():
                out.append(part.strip())
    return out


def _lower_keys(row: dict) -> dict:
    return {(k or "").strip().lower(): v for k, v in row.items()}


def _read_zip_member(zf: zipfile.ZipFile, wanted) -> bytes:
    for info in zf.infolist():
        if wanted(info.filename):
            if info.file_size > MAX_MEMBER_BYTES:
                raise ExportError(f"{info.filename} is too large to be a vault export")
            with zf.open(info) as fh:
                data = fh.read(MAX_MEMBER_BYTES + 1)
            if len(data) > MAX_MEMBER_BYTES:
                raise ExportError(f"{info.filename} is too large to be a vault export")
            return data
    raise ExportError("the archive doesn't contain a vault file")


# ---------------------------------------------------------------- JSON formats
def _bitwarden_json(doc: dict) -> list[Entry]:
    if doc.get("encrypted"):
        raise ExportError("this Bitwarden export is encrypted; export again as unencrypted .json or .csv")
    out = []
    for it in doc.get("items") or []:
        if it.get("type") not in (1, None):          # 1 = login; skip notes, cards, identities
            continue
        login = it.get("login") or {}
        out.append(Entry(it.get("name", ""), [u.get("uri", "") for u in login.get("uris") or []],
                         login.get("username") or "", "bitwarden-json"))
    return out


def _protonpass_json(doc: dict) -> list[Entry]:
    if doc.get("encrypted"):
        raise ExportError("this Proton Pass export is PGP-encrypted; export again without encryption")
    out = []
    for vault in (doc.get("vaults") or {}).values():
        for it in vault.get("items") or []:
            data = it.get("data") or {}
            if data.get("type") != "login":
                continue
            c = data.get("content") or {}
            user = c.get("itemEmail") or c.get("itemUsername") or c.get("username") or ""
            out.append(Entry((data.get("metadata") or {}).get("name", ""), c.get("urls") or [], user, "protonpass-json"))
    return out


def _onepassword_1pux(doc: dict) -> list[Entry]:
    out = []
    for acct in doc.get("accounts") or []:
        for vault in acct.get("vaults") or []:
            for it in vault.get("items") or []:
                if it.get("categoryUuid") not in ("001", None) or it.get("state") == "trashed":
                    continue
                ov = it.get("overview") or {}
                urls = [ov.get("url", "")] + [u.get("url", "") for u in ov.get("urls") or []]
                fields = (it.get("details") or {}).get("loginFields") or []
                user = next((f.get("value", "") for f in fields if f.get("designation") == "username"), "")
                out.append(Entry(ov.get("title", ""), urls, user, "1password-1pux"))
    return out


def _keeper_json(doc: dict) -> list[Entry]:
    out = []
    for r in doc.get("records") or []:
        if r.get("$type") not in (None, "login", "legacy", ""):
            continue
        out.append(Entry(r.get("title", ""), [r.get("login_url", "")], r.get("login", ""), "keeper-json"))
    return out


# ---------------------------------------------------------------- CSV formats
def _csv_rows(text: str) -> tuple[list[str], list[list[str]]]:
    rows = list(csv.reader(io.StringIO(text)))
    rows = [r for r in rows if any(c.strip() for c in r)]
    if not rows:
        raise ExportError("the file is empty")
    return rows[0], rows[1:]


def _detect_csv(header: list[str]) -> str:
    h = {c.strip().lower() for c in header}
    if {"login_uri", "login_username"} <= h:
        return "bitwarden-csv"
    if {"vault", "email", "username", "url"} <= h and ("createtime" in h or "totp" in h):
        return "protonpass-csv"
    if {"cardholdername", "url", "username"} <= h or {"additional_urls", "username"} <= h:
        return "nordpass-csv"
    if {"title", "username"} <= h and ("url" in h or "urls" in h):
        return "1password-csv"
    if {"name", "url", "username"} <= h or {"title", "url", "username"} <= h:
        return "generic-csv"
    if len(header) >= 5:
        return "keeper-csv"                       # Keeper exports have no header row
    raise ExportError("unrecognised CSV: no name/url/username columns")


def _from_csv(text: str, fmt: str | None = None) -> list[Entry]:
    header, body = _csv_rows(text)
    fmt = fmt or _detect_csv(header)
    out: list[Entry] = []
    if fmt == "keeper-csv":
        # Folder, Title, Login, Password, Website Address, Notes, Shared Folder, custom fields...
        for r in [header, *body] if not _looks_like_header(header) else body:
            r = r + [""] * (5 - len(r))
            out.append(Entry(r[1], [r[4]], r[2], fmt))
        return out
    for raw in body:
        row = _lower_keys(dict(zip(header, raw)))
        if fmt == "bitwarden-csv":
            if row.get("type", "login") not in ("login", ""):
                continue
            out.append(Entry(row.get("name", ""), _split_urls(row.get("login_uri", "")), row.get("login_username", ""), fmt))
        elif fmt == "protonpass-csv":
            if row.get("type", "login") not in ("login", ""):
                continue
            out.append(Entry(row.get("name", ""), _split_urls(row.get("url", "")),
                             _first(row, "email", "username"), fmt))
        elif fmt == "nordpass-csv":
            if row.get("type", "password") not in ("password", "login", ""):
                continue
            out.append(Entry(row.get("name", ""), _split_urls(row.get("url", ""), row.get("additional_urls", "")),
                             _first(row, "username", "email"), fmt))
        elif fmt == "1password-csv":
            out.append(Entry(row.get("title", ""), _split_urls(_first(row, "url", "urls")), row.get("username", ""), fmt))
        else:
            out.append(Entry(_first(row, "name", "title"), _split_urls(_first(row, "url", "website", "login_uri")),
                             _first(row, "username", "email", "login"), fmt))
    return out


def _looks_like_header(row: list[str]) -> bool:
    return {c.strip().lower() for c in row} & {"title", "login", "password", "website address", "folder"} >= {"title", "password"}


# ---------------------------------------------------------------- entry point
def load(path: str | Path, fmt: str | None = None) -> list[Entry]:
    p = Path(path)
    size = p.stat().st_size
    if size > MAX_EXPORT_BYTES:
        raise ExportError("file is too large to be a vault export")
    raw = p.read_bytes()

    if zipfile.is_zipfile(io.BytesIO(raw)):
        with zipfile.ZipFile(io.BytesIO(raw)) as zf:
            names = [i.filename for i in zf.infolist()]
            if any(n.endswith("export.data") for n in names) or fmt == "1password-1pux":
                return _onepassword_1pux(json.loads(_read_zip_member(zf, lambda n: n.endswith("export.data"))))
            if any(n.endswith("data.json") for n in names):
                doc = json.loads(_read_zip_member(zf, lambda n: n.endswith("data.json")))
                return [Entry(e.name, e.urls, e.username, "protonpass-zip") for e in _protonpass_json(doc)]
            if any(n.endswith((".pgp", ".gpg")) for n in names):
                raise ExportError("this export is encrypted; export again without encryption")
        raise ExportError("unrecognised archive")

    text = raw.decode("utf-8-sig", errors="replace")
    stripped = text.lstrip()
    if stripped.startswith("-----BEGIN PGP"):
        raise ExportError("this export is PGP-encrypted; export again without encryption")
    if stripped.startswith("{"):
        try:
            doc = json.loads(text)
        except ValueError as e:
            raise ExportError(f"not valid JSON: {e}") from None
        if fmt == "bitwarden-json" or "items" in doc and "vaults" not in doc and "accounts" not in doc:
            return _bitwarden_json(doc)
        if fmt == "protonpass-json" or isinstance(doc.get("vaults"), dict):
            return _protonpass_json(doc)
        if fmt == "1password-1pux" or "accounts" in doc:
            return _onepassword_1pux(doc)
        if fmt == "keeper-json" or "records" in doc:
            return _keeper_json(doc)
        raise ExportError("unrecognised JSON export")
    return _from_csv(text, fmt if fmt and fmt.endswith("-csv") else None)


FORMATS = ("bitwarden-json", "bitwarden-csv", "protonpass-zip", "protonpass-json", "protonpass-csv",
           "1password-1pux", "1password-csv", "keeper-json", "keeper-csv", "nordpass-csv")
