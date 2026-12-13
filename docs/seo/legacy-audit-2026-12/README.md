# Legacy URL audit, December 2026 (840 Search Console URLs)

Prepared 13 December 2026. **Nothing here is approved or applied.** No redirect, 410 rule
or CMS change has been made. The findings are in
[reports/tpa-legacy-audit-summary.md](reports/tpa-legacy-audit-summary.md); the release
steps are in [docs/seo-release-checklist.md](../../seo-release-checklist.md) §6.

| Path | What it is |
|---|---|
| `inputs/tpa-840-url-audit.csv` | The supplied audit, unmodified (840 rows, 840 unique URLs) |
| `inputs/coverage/*.csv` | The same URLs split by Search Console reason, in the format `--coverage-report` reads |
| `inputs/new-site-verified.csv` | Pages confirmed live on 13 December 2026 (`--new-site`) |
| `inputs/live-*.txt` | The live article, topic and product slugs used to verify every target |
| `inputs/tool-proposals.csv` | The repo tool's own first-pass proposal per URL |
| `reports/tpa-all-840-url-decisions.csv` | **A.** One decision per URL (840 rows) |
| `reports/tpa-301-redirect-candidates.csv` | **B.** 79 URLs, 61 rules |
| `reports/tpa-404-410-review.csv` | **C.** 101 genuine 404s and 186 410 candidates |
| `reports/tpa-indexing-review.csv` | **D.** 19 live pages with an indexing issue |
| `reports/tpa-manual-review.csv` | **E.** 159 URLs needing an editorial decision |
| `reports/tpa-legacy-audit-summary.md` | **F.** Totals, patterns, recommendations |
| `reports/editor-decisions.csv` | One row per path for the 232 proposed rules |
| `import/proposed-decisions.csv` | The **import file**: tool format, `decision`/`target` filled, `approved` and `approved_by` blank |
| `import/tool-validation/` | The repo tool's unapproved validation run (0 errors, 0 executable rules) |
| `tools/classify.py`, `tools/validate.py` | Reproduce the reports; 18 checks |

## Reproduce

```bash
A=../docs/seo/legacy-audit-2026-12   # relative to backend/
cd backend
python -m legacy_migration cleanup \
  --coverage-report "Alternate page with proper canonical tag" $A/inputs/coverage/alternate-page-with-proper-canonical-tag.csv \
  --coverage-report "Blocked by robots.txt" $A/inputs/coverage/blocked-by-robots-txt.csv \
  --coverage-report "Crawled - currently not indexed" $A/inputs/coverage/crawled-currently-not-indexed.csv \
  --coverage-report "Discovered - currently not indexed" $A/inputs/coverage/discovered-currently-not-indexed.csv \
  --coverage-report "Duplicate without user-selected canonical" $A/inputs/coverage/duplicate-without-user-selected-canonical.csv \
  --coverage-report "Excluded by ‘noindex’ tag" $A/inputs/coverage/excluded-by-noindex-tag.csv \
  --coverage-report "Not found (404)" $A/inputs/coverage/not-found-404.csv \
  --coverage-report "Page with redirect" $A/inputs/coverage/page-with-redirect.csv \
  --coverage-report "Soft 404" $A/inputs/coverage/soft-404.csv \
  --new-site $A/inputs/new-site-verified.csv \
  --previous $A/import/proposed-decisions.csv \
  --expect-urls 838 --base-url https://thinkpositivealways.com \
  --out /tmp/tpa-legacy-cleanup
cd ..
python3 docs/seo/legacy-audit-2026-12/tools/classify.py   # rewrites reports/ (deterministic)
python3 docs/seo/legacy-audit-2026-12/tools/validate.py   # reads /tmp/tpa-legacy-cleanup
```

The tool merges the two `www.` URLs into their apex URLs, so it counts 838.

## Approving (editor)

1. Open `import/proposed-decisions.csv`. For each row you accept, set `approved` to `yes` and
   `approved_by` to your name. Change `decision` or `target` where you disagree. Manual-review
   URLs have a blank `decision`: fill it in (`REDIRECT_301` with a live `target`,
   `RETIRE_410`, `ALLOW_404` or `KEEP_200`).
2. Re-run the command above with `--gate`. Rules are emitted only for approved rows, and only
   where the target is live and not itself a redirect.
3. Import on **staging**, following the checklist §6.
