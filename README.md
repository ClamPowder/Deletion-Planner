# Deletion Planner

Your password manager already knows every account you've ever made. Deletion Planner reads its export and gives you a ranked to-do list: which accounts you can delete with one click, which need an email, and which need a privacy-law request (drafted for you).

**It runs entirely on your machine.** No network requests, no telemetry, no dependencies outside the Python standard library.

## Supported exports

| Password manager | Export as | Notes |
|---|---|---|
| Bitwarden | `.json` or `.csv` (unencrypted) | Encrypted `.json` is refused |
| Proton Pass | `.zip` or `.csv` (unencrypted) | PGP-encrypted exports are refused |
| 1Password | `.1pux` or `.csv` | Trashed items are ignored |
| Keeper | `.json` or `.csv` | |
| NordPass | `.csv` | |

The format is detected automatically; `--format` overrides it.

## Run it

```bash
git clone https://github.com/ClamPowder/Deletion-Planner.git && cd Deletion-Planner
python -m deletion_planner ~/Downloads/vault-export.json            # → deletion-plan.html next to the export
python -m deletion_planner vault.1pux -o plan.md --law law25 --mask
```

Python 3.10+. Or `pip install .` and run `deletion-planner`.

| Option | |
|---|---|
| `-o plan.html` / `.md` / `.csv` | Output file and format (HTML by default) |
| `--keep keep.txt` | Sites to leave alone, one name or domain per line |
| `--law` | Law cited in requests: `pipeda` (default), `law25`, `gdpr`, `ukgdpr`, `ccpa` |
| `--mask` | Partly hide usernames and emails, e.g. for a screenshot |
| `--catalog` | A newer `dist/accounts.json` from Account Deletions |

## What you get

Sites are grouped and ranked, with the easiest first:

1. **Quick wins.** There's a delete option; the plan links straight to it.
2. **Email the company.** The address and wording come from the directory.
3. **Privacy-law request.** No self-serve deletion, so you get a request letter citing the law you picked, listing the usernames you have there.
4. **Not in the directory.** Generic steps for finding the delete option yourself.
5. **Skipped.** Router and local addresses, items with no website, and anything on your keep list.

Several logins on one site are grouped into one task. Deletion instructions come from [Account Deletions](https://github.com/ClamPowder/Account-Deletions) (2,700+ sites, built on JustDeleteMe); a copy ships with the tool and a weekly workflow keeps it current.

## Handling your export safely

An unencrypted export is every password you own in one plain-text file.

- **Only three fields are read:** item name, URLs and username/email. Passwords, TOTP secrets, notes, cards and custom fields are dropped as each row is parsed, and the tests check that none of them reach any output.
- **The plan is written owner-only** (`0600`), and it never overwrites the export.
- **The HTML plan has no scripts and a CSP that blocks all loads,** so opening it can't send anything anywhere. CSV output is protected against spreadsheet formula injection.
- **Delete the export as soon as the plan is built**, and empty the trash. Keep the plan private too: it's a list of your accounts.
- Exports go to `~/Downloads` by default. Don't export into a synced folder (OneDrive, iCloud Drive, Dropbox).

## Development

```bash
pip install pytest && python -m pytest -q
```

Tests build a synthetic export for every supported format; never commit a real one (`.gitignore` blocks the usual names).

## License

MIT. Not legal advice.
