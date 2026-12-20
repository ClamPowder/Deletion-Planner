"""deletion-planner EXPORT [-o plan.html] [--keep keep.txt] [--law pipeda] [--mask]"""
from __future__ import annotations

import argparse
import os
import sys
import zipfile
from pathlib import Path

from . import importers, plan, report


def write_private(path: Path, text: str) -> None:
    """Create the file owner-only (0600) before any content is written to it."""
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8", newline="") as fh:
        fh.write(text)
    try:
        os.chmod(path, 0o600)      # O_CREAT's mode is ignored when the file already existed
    except OSError:
        pass


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="deletion-planner", description=__doc__.split("\n")[0])
    ap.add_argument("export", type=Path, help="password-manager export (.json, .csv, .zip or .1pux)")
    ap.add_argument("-o", "--out", type=Path, help="output file: .html (default), .md or .csv")
    ap.add_argument("--format", choices=importers.FORMATS, help="skip auto-detection")
    ap.add_argument("--keep", type=Path, help="text file of sites to leave alone, one name or domain per line")
    ap.add_argument("--law", choices=sorted(plan.LAWS), default="pipeda", help="law cited in requests (default pipeda)")
    ap.add_argument("--mask", action="store_true", help="partly hide usernames and emails in the output")
    ap.add_argument("--catalog", type=Path, help="a newer Account Deletions dist/accounts.json")
    a = ap.parse_args(argv)

    try:
        entries = importers.load(a.export, a.format)
    except RecursionError:
        print("error: the file is nested too deeply to be a vault export", file=sys.stderr)
        return 2
    except (ValueError, OSError, zipfile.BadZipFile) as err:      # ExportError is a ValueError
        print(f"error: {err}", file=sys.stderr)
        return 2
    keep = set(a.keep.read_text(encoding="utf-8").splitlines()) if a.keep else set()
    catalog = plan.Catalog.load(a.catalog) if a.catalog else None
    items = plan.build(entries, catalog, keep)

    out = a.out or a.export.with_name("deletion-plan.html")
    if out.resolve() == a.export.resolve():
        print("error: output would overwrite the export", file=sys.stderr)
        return 2
    ext = out.suffix.lower()
    text = (report.to_csv(items, a.mask) if ext == ".csv" else
            report.to_markdown(items, a.law, a.mask) if ext == ".md" else report.to_html(items, a.law, a.mask))
    write_private(out, text)

    s = report.summary(items)
    print(f"{len(entries)} vault items → {len(items)} sites: " +
          ", ".join(f"{n} {plan.TIERS[t].split(':')[0].lower()}" for t, n in s.items() if n))
    print(f"wrote {out}")
    print("Your export holds every password in plain text. Delete it now (and empty the trash).")
    return 0
