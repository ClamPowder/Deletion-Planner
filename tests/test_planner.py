import csv
import io
import json
import os
import stat
import zipfile

import pytest

from deletion_planner import cli, importers, plan, report

SECRETS = ("Hunter2-SECRET", "JBSWY3DPEHPK3PXP", "private note SECRET", "4111111111111111", "cvc-SECRET")
PW, TOTP, NOTE, CARD, CVC = SECRETS


def write(tmp_path, name, data):
    p = tmp_path / name
    p.write_bytes(data if isinstance(data, bytes) else data.encode())
    return p


def zipped(members: dict) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for n, d in members.items():
            z.writestr(n, d)
    return buf.getvalue()


def csv_text(rows):
    buf = io.StringIO()
    csv.writer(buf).writerows(rows)
    return buf.getvalue()


# ---------------------------------------------------------------- one fixture per supported export
def bitwarden_json():
    return json.dumps({"encrypted": False, "items": [
        {"type": 1, "name": "GitHub", "notes": NOTE, "login": {"username": "sample@example.com", "password": PW, "totp": TOTP,
                                                              "uris": [{"uri": "https://github.com/login"}]}},
        {"type": 3, "name": "Visa", "card": {"number": CARD, "code": CVC}},
        {"type": 1, "name": "Router", "login": {"username": "admin", "password": PW, "uris": [{"uri": "http://192.168.1.1"}]}},
    ]})


def bitwarden_csv():
    return csv_text([["folder", "favorite", "type", "name", "notes", "fields", "reprompt", "login_uri", "login_username", "login_password", "login_totp"],
                     ["", "", "login", "Snapchat", NOTE, "", "0", "https://accounts.snapchat.com", "sampleuser", PW, TOTP],
                     ["", "", "note", "Diary", NOTE, "", "0", "", "", "", ""]])


def protonpass_doc():
    return {"encrypted": False, "vaults": {"v1": {"name": "Personal", "items": [
        {"data": {"metadata": {"name": "Reddit", "note": NOTE}, "type": "login",
                  "content": {"itemEmail": "sample@example.com", "password": PW, "totpUri": TOTP, "urls": ["https://www.reddit.com/"]}}},
        {"data": {"metadata": {"name": "Card"}, "type": "creditCard", "content": {"number": CARD, "verificationNumber": CVC}}},
    ]}}}


def protonpass_csv():
    return csv_text([["type", "name", "url", "email", "username", "password", "note", "totp", "createTime", "modifyTime", "vault"],
                     ["login", "Dropbox", "https://www.dropbox.com", "sample@example.com", "", PW, NOTE, TOTP, "1", "1", "Personal"]])


def onepassword_doc():
    return {"accounts": [{"vaults": [{"attrs": {"name": "Private"}, "items": [
        {"categoryUuid": "001", "state": "active", "overview": {"title": "Twitter", "url": "https://twitter.com", "urls": [{"url": "https://x.com"}]},
         "details": {"loginFields": [{"designation": "username", "value": "sampleuser"}, {"designation": "password", "value": PW}],
                     "notesPlain": NOTE}},
        {"categoryUuid": "001", "state": "trashed", "overview": {"title": "Old", "url": "https://old.example.org"}, "details": {}},
        {"categoryUuid": "002", "overview": {"title": "Visa"}, "details": {"sections": [{"fields": [{"value": {"creditCardNumber": CARD}}]}]}},
    ]}]}]}


def onepassword_csv():
    return csv_text([["Title", "Url", "Username", "Password", "OTPAuth", "Favorite", "Archived", "Tags", "Notes"],
                     ["Spotify", "https://www.spotify.com", "sample@example.com", PW, TOTP, "false", "false", "", NOTE]])


def keeper_json():
    return json.dumps({"records": [{"title": "Amazon", "login": "sample@example.com", "password": PW,
                                    "login_url": "https://www.amazon.ca", "notes": NOTE, "$type": "login"}]})


def keeper_csv():
    return csv_text([["Personal", "LinkedIn", "sample@example.com", PW, "https://www.linkedin.com", NOTE, "", "TFC:Keeper", TOTP]])


def nordpass_csv():
    return csv_text([["name", "url", "additional_urls", "username", "password", "note", "cardholdername", "cardnumber", "cvc",
                      "pin", "expirydate", "zipcode", "folder", "full_name", "phone_number", "email", "address1", "type"],
                     ["Netflix", "https://www.netflix.com", "", "sample@example.com", PW, NOTE, "", "", "", "", "", "", "", "", "", "", "", "password"],
                     ["Visa", "", "", "", "", "", "Sample Person", CARD, CVC, "1234", "12/30", "", "", "", "", "", "", "credit_card"]])


CASES = [
    ("bitwarden.json", bitwarden_json, "bitwarden-json", "github"),
    ("bitwarden.csv", bitwarden_csv, "bitwarden-csv", "snapchat"),
    ("proton.zip", lambda: zipped({"Proton Pass/data.json": json.dumps(protonpass_doc())}), "protonpass-zip", "reddit"),
    ("proton.json", lambda: json.dumps(protonpass_doc()), "protonpass-json", "reddit"),
    ("proton.csv", protonpass_csv, "protonpass-csv", "dropbox"),
    ("vault.1pux", lambda: zipped({"export.data": json.dumps(onepassword_doc()), "export.attributes": "{}"}), "1password-1pux", "x"),
    ("1password.csv", onepassword_csv, "1password-csv", "spotify"),
    ("keeper.json", keeper_json, "keeper-json", "amazon-audible"),
    ("keeper.csv", keeper_csv, "keeper-csv", "linkedin"),
    ("nordpass.csv", nordpass_csv, "nordpass-csv", "netflix"),
]


@pytest.mark.parametrize("fname,make,fmt,site", CASES, ids=[c[2] for c in CASES])
def test_each_format_imports_and_matches(tmp_path, fname, make, fmt, site):
    entries = importers.load(write(tmp_path, fname, make()))
    assert entries and all(e.source == fmt for e in entries)
    items = plan.build(entries)
    keys = {i.key for i in items}
    assert f"site:{site}" in keys, keys
    for e in entries:                                   # nothing but name / urls / username survives
        assert set(vars(e)) == {"name", "urls", "username", "source"}


@pytest.mark.parametrize("fname,make,fmt,site", CASES, ids=[c[2] for c in CASES])
@pytest.mark.parametrize("ext", [".html", ".md", ".csv"])
def test_no_secret_reaches_any_output(tmp_path, fname, make, fmt, site, ext):
    exp = write(tmp_path, fname, make())
    out = tmp_path / f"plan{ext}"
    assert cli.main([str(exp), "-o", str(out)]) == 0
    text = out.read_text()
    for s in SECRETS:
        assert s not in text
    if os.name == "posix":
        assert stat.S_IMODE(out.stat().st_mode) == 0o600


def test_cards_notes_and_trashed_items_are_dropped(tmp_path):
    names = {e.name for e in importers.load(write(tmp_path, "v.1pux", zipped({"export.data": json.dumps(onepassword_doc())})))}
    assert names == {"Twitter"}
    names = {e.name for e in importers.load(write(tmp_path, "n.csv", nordpass_csv()))}
    assert names == {"Netflix"}


def test_local_addresses_are_skipped(tmp_path):
    items = plan.build(importers.load(write(tmp_path, "b.json", bitwarden_json())))
    router = next(i for i in items if i.name == "Router")
    assert router.tier == "skipped" and "local" in router.reason


def test_ranking_and_grouping():
    E = importers.Entry
    items = plan.build([E("GitHub", ["https://github.com"], "a@x.org"), E("GitHub work", ["https://github.com/login"], "b@x.org"),
                        E("Mystery", ["https://no-such-site-xyz.example"], "c"), E("Note", [], "")])
    gh = next(i for i in items if "github" in i.key)
    assert gh.usernames == ["a@x.org", "b@x.org"] and gh.tier == "quick"
    tiers = [i.tier for i in items]
    assert tiers == sorted(tiers, key=plan.TIER_ORDER.index)
    assert next(i for i in items if i.name == "Mystery").tier == "unknown"


def test_keep_list(tmp_path):
    E = importers.Entry
    items = plan.build([E("GitHub", ["https://github.com"], "a")], keep={"github.com"})
    assert items[0].tier == "skipped" and items[0].reason == "on your keep list"


@pytest.mark.parametrize("doc,msg", [
    ({"encrypted": True, "items": []}, "encrypted"),
    ({"encrypted": True, "vaults": {}}, "encrypted"),
])
def test_encrypted_exports_are_refused(tmp_path, doc, msg):
    with pytest.raises(importers.ExportError, match=msg):
        importers.load(write(tmp_path, "e.json", json.dumps(doc)))


def test_pgp_and_garbage_are_refused(tmp_path):
    with pytest.raises(importers.ExportError):
        importers.load(write(tmp_path, "e.pgp", "-----BEGIN PGP MESSAGE-----\nabc"))
    with pytest.raises(importers.ExportError):
        importers.load(write(tmp_path, "e.csv", "just,three,cols\n1,2,3\n"))
    assert cli.main([str(write(tmp_path, "x.json", "{nope"))]) == 2


def test_zip_bomb_guard(tmp_path, monkeypatch):
    monkeypatch.setattr(importers, "MAX_MEMBER_BYTES", 1000)
    data = zipped({"export.data": json.dumps(onepassword_doc()) + " " * 5000})
    with pytest.raises(importers.ExportError, match="too large"):
        importers.load(write(tmp_path, "big.1pux", data))


def test_html_is_escaped_and_inert(tmp_path):
    E = importers.Entry
    evil = '<script>alert(1)</script>'
    items = plan.build([E(evil, ["https://evil-unknown-host.example/" + evil], evil),
                        E("x", ["javascript:alert(1)"], "y")])
    page = report.to_html(items)
    assert "<script>" not in page and "javascript:" not in page.split("</style>", 1)[1].replace("javascript:alert(1)", "")
    assert "default-src 'none'" in page


def test_csv_formula_injection_is_neutralised():
    E = importers.Entry
    out = report.to_csv(plan.build([E('=HYPERLINK("http://x","y")', ["https://unknown-host-abc.example"], "+cmd")]))
    row = list(csv.reader(io.StringIO(out)))[1]
    assert row[1].startswith("'=") and row[2].startswith("'+")


def test_legal_request_names_accounts_and_law():
    E = importers.Entry
    it = plan.build([E("Unknown", ["https://unknown-host-def.example"], "me@example.com")])[0]
    r = plan.legal_request(it, "law25")
    assert "me@example.com" in r["body"] and "Law 25" in r["body"]


def test_output_never_overwrites_export(tmp_path):
    p = write(tmp_path, "b.json", bitwarden_json())
    assert cli.main([str(p), "-o", str(p)]) == 2
    assert json.loads(p.read_text())["items"]


def test_mask():
    assert report.mask("sample@example.com") == "sa••••@example.com"
    assert report.mask("ab") == "••"


def test_hostile_inputs_fail_cleanly(tmp_path):
    deep = "{" + '"a":[' * 100000 + "]" * 100000 + "}"
    assert cli.main([str(write(tmp_path, "deep.json", deep))]) == 2
    bad_zip = zipped({"export.data": "{not json"})
    assert cli.main([str(write(tmp_path, "bad.1pux", bad_zip))]) == 2
    assert cli.main([str(tmp_path / "missing.json")]) == 2
