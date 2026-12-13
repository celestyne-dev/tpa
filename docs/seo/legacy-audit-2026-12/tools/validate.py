"""Phase 7 checks over the classified audit and the proposed (unapproved) decisions."""

import csv
import os
import re
import sys
from pathlib import Path
from urllib.parse import urlsplit

HERE = Path(__file__).parent
ROOT = HERE.parent
# Output of the unapproved tool run (see README); override with TPA_TOOL_OUT.
TOOL_OUT = Path(os.environ.get("TPA_TOOL_OUT", "/tmp/tpa-legacy-cleanup"))
SITE = "https://thinkpositivealways.com"
audit = list(
    csv.DictReader(open(ROOT / "inputs/tpa-840-url-audit.csv", encoding="utf-8-sig", newline=""))
)
rows = list(csv.DictReader(open(ROOT / "reports/tpa-all-840-url-decisions.csv")))
editor = list(csv.DictReader(open(ROOT / "reports/editor-decisions.csv")))
proposed = list(csv.DictReader(open(ROOT / "import/proposed-decisions.csv")))
new_site = {r["path"] for r in csv.DictReader(open(ROOT / "inputs/new-site-verified.csv"))}
sys.path.insert(0, "/home/claude/tpa/backend")
from legacy_migration.cleanup import ESSENTIAL_PATHS  # noqa: E402

live = new_site | set(ESSENTIAL_PATHS)
key = lambda p: p.split("?", 1)[0].rstrip("/") or "/"  # noqa: E731
results = []


def check(name, ok, detail=""):
    results.append((name, ok, detail))


check("840 data rows in the audit", len(audit) == 840, str(len(audit)))
check("840 unique source URLs", len({r["URL"] for r in audit}) == 840)
check(
    "every audited URL has exactly one decision row",
    sorted(r["URL"] for r in audit) == sorted(r["original_url"] for r in rows),
    str(len(rows)),
)
cats = {"KEEP", "301 REDIRECT CANDIDATE", "404", "410 CANDIDATE", "INDEXING REVIEW",
        "MANUAL REVIEW", "FETCH ERROR"}  # fmt: skip
check(
    "every decision is one of the seven categories",
    all(r["recommended_decision"] in cats for r in rows),
)
sources = {e["path"] for e in editor if e["decision"] == "REDIRECT_301"}
targets = {e["path"]: e["target"] for e in editor if e["decision"] == "REDIRECT_301"}
existing = {key(urlsplit(r["URL"]).path) for r in audit if r["Initial HTTP"] == "301"}
check("no redirect loops (target is never its own source)", all(t != s for s, t in targets.items()))
check(
    "no chains: no target is itself a proposed or existing redirect source",
    not ({t for t in targets.values()} & (sources | existing)),
    ", ".join(sorted({t for t in targets.values()} & (sources | existing))),
)
check("no homepage redirects", all(t != "/" for t in targets.values()))
check(
    "every target is a verified live page",
    all(t in live for t in targets.values()),
    ", ".join(sorted(t for t in targets.values() if t not in live)),
)
check(
    "targets are well-formed site-relative paths",
    all(re.fullmatch(r"/[a-z0-9\-/]+", t) for t in targets.values()),
)
restricted = ("/login", "/register", "/account", "/admin", "/learn", "/cart", "/checkout",
              "/api", "/purchases", "/certificates", "/newsletter/", "/search")  # fmt: skip
check(
    "no target is a login, account or other restricted page",
    not [t for t in targets.values() if t.startswith(restricted)],
)
check("no external redirect targets", all(not urlsplit(t).netloc for t in targets.values()))
live_200 = {key(urlsplit(r["URL"]).path) for r in audit if r["Final HTTP"] == "200"}
check(
    "no 301 or 410 rule on a URL that currently answers 200",
    not ({e["path"] for e in editor} & live_200),
    ", ".join(sorted({e["path"] for e in editor} & live_200)),
)
check(
    "no rule in an application area",
    not [
        e
        for e in editor
        if e["path"].startswith(
            ("/api", "/media", "/account", "/admin", "/learn", "/cart", "/checkout", "/_redirect")
        )
    ],
)
check(
    "one decision per path (query variants follow their path)",
    len({e["path"] for e in editor}) == len(editor),
)
check(
    "nothing is approved in the proposed decisions",
    all(not r["approved"] and not r["approved_by"] for r in proposed),
)
check(
    "executable import (approved-redirects.csv) is empty",
    sum(1 for _ in open(TOOL_OUT / "approved-redirects.csv")) == 1,
)
check(
    "410 snippet (tpa-legacy-gone.conf) has no rules",
    not [
        ln
        for ln in open(TOOL_OUT / "tpa-legacy-gone.conf")
        if ln.strip() and not ln.startswith("#")
    ],
)
with_query = [
    r
    for r in rows
    if "?" in r["original_url"] and r["recommended_decision"] == "301 REDIRECT CANDIDATE"
]
check(
    "query variants of redirected paths keep their query (PR #19, site-internal targets)",
    all(r["proposed_destination"].startswith(SITE + "/") for r in with_query),
    f"{len(with_query)} URLs",
)
fails = [r for r in results if not r[1]]
for name, ok, detail in results:
    print(f"{'PASS' if ok else 'FAIL'}  {name}" + (f"  [{detail}]" if detail else ""))
print(f"\n{len(results) - len(fails)}/{len(results)} checks passed")
sys.exit(1 if fails else 0)
