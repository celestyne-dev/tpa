"""Classify every URL of the TPA 840-URL Search Console audit (one row per source URL).

Inputs (read-only):
  ../audit-src/audit.csv            the supplied audit (observed facts)
  tool-run1/cleanup-decisions.csv   the repo's legacy_migration cleanup proposals
  live-articles.txt / live-topics.txt / live-products.txt
                                    pages confirmed live on 2026-12-13 (topic listings)
Outputs: out/*.csv, out/tpa-legacy-audit-summary.md and out/editor-decisions.csv
"""

from __future__ import annotations

import csv
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path
from urllib.parse import urlsplit

sys.path.insert(0, "/home/claude/tpa/backend")
from legacy_migration.cleanup import ESSENTIAL_PATHS  # noqa: E402

HERE = Path(__file__).parent
ROOT = HERE.parent
SITE = "https://thinkpositivealways.com"
OUT = ROOT / "reports"
OUT.mkdir(exist_ok=True)

audit = list(
    csv.DictReader(open(ROOT / "inputs/tpa-840-url-audit.csv", encoding="utf-8-sig", newline=""))
)
tool = {r["url"]: r for r in csv.DictReader(open(ROOT / "inputs/tool-proposals.csv"))}
tool_by_key = {}
for r in tool.values():
    tool_by_key.setdefault(r["path_key"], r)
ARTICLES = set((ROOT / "inputs/live-articles.txt").read_text().split())
TOPICS = set((ROOT / "inputs/live-topics.txt").read_text().split())
PRODUCTS = set((ROOT / "inputs/live-products.txt").read_text().split())
LIVE = (
    {f"/articles/{s}" for s in ARTICLES}
    | {f"/topics/{s}" for s in TOPICS}
    | {f"/shop/{s}" for s in PRODUCTS}
    | set(ESSENTIAL_PATHS)
)


def key(path: str) -> str:
    path = path.split("?", 1)[0] or "/"
    return path.rstrip("/") or "/"


def short(url: str) -> str:
    return url.replace(SITE, "") or "/"


# Redirects already live in production (observed: one 301 hop to a 200 page).
EXISTING = {}
for r in audit:
    if r["Initial HTTP"] == "301" and r["Final HTTP"] == "200":
        EXISTING[key(urlsplit(r["URL"]).path)] = key(urlsplit(r["Final URL"]).path)

# ---- editorial mapping tables (proposals; every one needs approval) ----------------------
T = "/topics/"
# Old category / section slug -> new topic, where the topic directly covers the same subject.
TOPIC_EQUIVALENT = {
    "confidence-self-worth": ("confidence-and-self-worth", "high"),
    "self-love-confidence": ("confidence-and-self-worth", "medium"),
    "burnout-work-life-balance": ("work-life-balance", "high"),
    "communication": ("communication-and-boundaries", "high"),
    "relationships": ("relationships-and-connection", "high"),
    "relationships-love": ("relationships-and-connection", "high"),
    "friendships": ("relationships-and-connection", "medium"),
    "career-growth": ("career-and-purpose", "high"),
    "purpose-goals": ("career-and-purpose", "medium"),
    "growth-purpose": ("career-and-purpose", "medium"),
    "productivity-time-management": ("productivity-and-routines", "high"),
    "habits-routines": ("productivity-and-routines", "high"),
    "workplace-culture-conflict": ("workplace-challenges", "high"),
    "tough-times-support": ("resilience-and-hard-days", "high"),
    "life-challenges": ("resilience-and-hard-days", "medium"),
}
# Partly overlapping subjects: a topic might fit, but an editor has to judge.
TOPIC_POSSIBLE = {
    "positive-mindset": "confidence-and-self-worth or a future Mindset topic",
    "personal-growth": "life-lessons-and-reflection",
    "motivation": "productivity-and-routines",
    "daily-motivation": "productivity-and-routines",
    "affirmations": "confidence-and-self-worth",
    "peace-calm": "resilience-and-hard-days",
    "mental-wellness": "resilience-and-hard-days (specialist topic: see content policy)",
    "self-care": "work-life-balance",
    "wellness": "work-life-balance",
    "health-wellness-self-care": "work-life-balance (health advice is excluded by policy)",
    "kindness-community": "relationships-and-connection or gratitude-and-everyday-joy",
    "remote-hybrid-work": "work-life-balance",
    "workplace-communication": "workplace-challenges or communication-and-boundaries",
    "leadership-management": "workplace-challenges",
    "office-study-productivity": "productivity-and-routines",
    "new-year-goals-reset": "productivity-and-routines",
    "real-life-stories": "life-lessons-and-reflection",
    "people-stories": "life-lessons-and-reflection",
    "community-stories": "life-lessons-and-reflection",
    "real-stories": "life-lessons-and-reflection",
    "faith-hope": "resilience-and-hard-days",
    "family-parenting": "relationships-and-connection",
    "family-kids": "relationships-and-connection",
    "baby-kids-parenting": "relationships-and-connection",
    "money-habits": "no money topic yet",
    "money-business": "no money topic yet",
    "job-search": "career-and-purpose",
    "interview-prep": "career-and-purpose",
    "cv-cover-letters": "career-and-purpose",
    "salary-negotiation": "career-and-purpose",
    "freelancing-side-hustles": "career-and-purpose",
    "holiday-wellness": "work-life-balance",
    "traditions-meaning": "gratitude-and-everyday-joy",
    "good-news": "gratitude-and-everyday-joy",
    "mind-wellbeing": "resilience-and-hard-days",
    "selfcare": "work-life-balance",
    "inspiration": "a future Mindset topic",
    "lifestyle": "no single equivalent (broad legacy section)",
    "life": "no single equivalent (broad legacy section)",
    "work": "workplace-challenges",
    "work-money": "career-and-purpose (money is not covered)",
    "quotes-affirmations": "/quotes (quote collections are currently noindex)",
    "daily-motivation-section": "productivity-and-routines",
}
# Subjects the rebuilt site no longer covers at all (travel, beauty, food, home, tech,
# news, entertainment, shopping, health/fitness): no replacement exists.
OFF_SCOPE = set(
    """budget-travel family-travel solo-travel romantic-getaways best-places-to-visit
    cheap-flights-travel-hacks holiday-travel itineraries-planning packing-lists
    visa-entry-requirements travel-local-life safety-advice hotels-stays food-culture travel
    beauty beauty-skincare fashion fashion-everyday-style holiday-outfits-beauty food
    food-traditions holiday-recipes decorations-home home-essentials home-organization
    kitchen-appliances tech-accessories tech-ai celebrity-entertainment culture-entertainment
    music-events climate scams-safety-alerts trending trending-viral top-stories
    weekend-roundup history-heritage society-identity books-language art-creativity
    gift-ideas gifts-trending-finds party-planning-hosting holiday-messages-greetings
    shopping-guides fitness fitness-active-lifestyle health news culture holiday""".split()
)
# Retired top-level sections of the old site.
SECTIONS = {"category", "categories", "travel", "news", "culture", "holiday", "life",
            "inspiration", "work", "lifestyle", "sections"}  # fmt: skip
# Renamed pages (repo: legacy_migration.mapping.DEFAULT_ALIASES) and old /pages/ prefix.
RENAMED = {
    "/about-us": "/about",
    "/terms-of-service": "/terms",
    "/pages/about": "/about",
    "/pages/contact": "/contact",
    "/pages/privacy": "/privacy-policy",
}
# Legacy article slugs whose title is clearly the same piece as a live article.
SAME_ARTICLE = {
    "53-conflict-quotes-to-resolve-disputes-without-losing-the-relationship":
        "53-conflict-quotes-to-resolve-disputes",
    "67-positive-energy-quotes-to-attract-good-things-into-your-life":
        "67-positive-energy-quotes-attract-good-things",
    "handle-toxic-workload-without-quitting":
        "how-to-handle-a-toxic-workload-without-quitting-immediately",
}  # fmt: skip
SAME_PRODUCT = {"the-30-day-positive-mindset-reset": "the-30-day-mindset-reset-workbook"}
TEST_ARTEFACT = re.compile(r"^(writer-(e2e|seo)-|test-category$|ui-test-category$|stop-comp$)")
STOP = set("a an the and or to of for in on with your you how what why when is are be do i my it "
           "that this can without from at by s".split())  # fmt: skip


def tokens(s):
    return {
        t for t in re.split(r"[^a-z0-9]+", s.lower()) if t and t not in STOP and not t.isdigit()
    }


def similar_article(slug):
    best = (0.0, "")
    for a in ARTICLES:
        ts, ta = tokens(slug), tokens(a)
        if ts and ta:
            best = max(best, (len(ts & ta) / len(ts | ta), a))
    return best


def article_slug_of(path_key, query=""):
    segs = [s for s in path_key.split("/") if s]
    known_section = lambda s: s in TOPIC_EQUIVALENT or s in TOPIC_POSSIBLE or s in OFF_SCOPE  # noqa: E731
    if (len(segs) == 1 and segs[0] not in SECTIONS and not known_section(segs[0])
            and not query and "-" in segs[0] and len(segs[0]) > 24):  # fmt: skip
        return segs[0]  # root-level legacy article
    if len(segs) == 2 and segs[0] in ("article", "articles"):
        return segs[1]
    return None


def section_slug_of(path_key, query):
    segs = [s for s in path_key.split("/") if s]
    if not segs:
        return None
    if segs[0] in SECTIONS:
        return segs[-1]
    if len(segs) == 1 and (query or segs[0] in TOPIC_EQUIVALENT or segs[0] in TOPIC_POSSIBLE
                           or segs[0] in OFF_SCOPE):  # fmt: skip
        return segs[0]
    return None


def decide(r):
    """(decision, destination, category, confidence, evidence, explanation, status)."""
    url = r["URL"]
    parts = urlsplit(url)
    k, q = key(parts.path), parts.query
    final = r["Final HTTP"]
    t = tool.get(url) or tool_by_key.get(k) or {}
    tool_ev = f"repo tool: {t.get('proposed_class', 'n/a')}" + (
        f" -> {t['proposed_target']}" if t.get("proposed_target") else ""
    )
    NONE = "No action needed"

    if r["Fetch error"]:
        return (
            "FETCH ERROR",
            "",
            "Homepage protocol/host variant",
            "n/a",
            f"audit: {r['Fetch error']}",
            "Not fetched by the audit (http:// spelling). Production should 301 it to "
            "https://thinkpositivealways.com/ (one hop); verify with curl after release.",
            "Verify after deployment",
        )

    if final == "200":
        robots = r["Meta robots"]
        canon = key(urlsplit(r["Canonical URL"]).path) if r["Canonical URL"] else ""
        if r["Initial HTTP"] == "301":
            return (
                "KEEP",
                "",
                "Existing redirect",
                "high",
                f"observed: 301 -> {short(r['Final URL'])} (200, canonical self); {tool_ev}",
                "An existing production redirect already sends this URL in one hop to a "
                "live, self-canonical page. Search Console's 'Page with redirect' is the "
                "expected status. No change.",
                NONE,
            )
        if k in ("/login", "/register", "/search") or k.startswith(("/account", "/media")):
            what = "Asset" if k.startswith("/media") else "Login / account / search utility page"
            return (
                "KEEP",
                "",
                what,
                "high",
                f"observed: 200, meta robots '{robots or 'none'}'; {tool_ev}",
                "Intentionally excluded (noindex utility page, private area or asset). "
                "Not a defect; no change.",
                "Intentionally unchanged",
            )
        if k == "/quotes":
            return (
                "KEEP",
                "",
                "Quote collections landing (noindex policy)",
                "high",
                f"observed: 200, meta robots '{robots}'",
                "Intentionally noindex under the approved quote-collection policy. Changing "
                "it needs editorial approval.",
                "Intentionally unchanged",
            )
        if robots.startswith("noindex"):
            return (
                "INDEXING REVIEW",
                "",
                "Built-in policy page (draft, noindex)",
                "high",
                f"observed: 200, '{robots}', canonical self, not in sitemap; repo: "
                "pages/policyPages.js renders the built-in draft noindex until a reviewed "
                "CMS page is published at the same path",
                "Live but noindex because the built-in draft is shown. Publish (or approve) "
                "the reviewed CMS policy page at this exact path; it then replaces the "
                "draft and becomes indexable and enters the sitemap. Editorial/CMS task.",
                "Requires CMS publication",
            )
        if q and canon:
            return (
                "KEEP",
                "",
                "Filtered / parameter listing",
                "high",
                f"observed: 200, '{robots}', canonical {canon} (without the query); {tool_ev}",
                "Query variant (tag/section filter) consolidated by its canonical tag "
                f"({canon}). 'Alternate page', 'Duplicate' and 'Crawled - not indexed' are "
                "expected for filters. No change.",
                NONE,
            )
        if parts.path.endswith("/") and k != "/" and canon == k:
            note = (
                " Phase 1 (PR #18) unblocks /newsletter/ in robots.txt."
                if k == "/newsletter"
                else ""
            )
            return (
                "KEEP",
                "",
                "Trailing-slash variant",
                "high",
                f"observed: 200 with 0 redirect hops, canonical {canon}",
                "Served with a canonical to the slashless URL, so Google consolidates it. "
                "Production does not 301 the slash form (the repo's Nginx example does): "
                "verify the live Nginx slash rule." + note,
                "Fixed in PR #18 (not deployed)"
                if k == "/newsletter"
                else "Verify Nginx slash rule on server",
            )
        not_indexed = r["Search Console reason"].startswith(
            ("Discovered", "Crawled", "Soft 404", "Excluded by", "Blocked by")
        )
        important = r["In current sitemap"] == "Yes" and canon == k
        if important and not_indexed:
            extra = {
                "/courses": " PR #19 makes /courses noindex and drops it from the sitemap "
                "while no course is published.",
                "/free-resources": " PR #18 adds the free titles and links to its "
                "prerendered HTML.",
            }.get(k, "")
            return (
                "INDEXING REVIEW",
                "",
                "Important live page not indexed",
                "medium",
                f"observed: 200, '{robots}', canonical self, in sitemap; Search Console: "
                f"{r['Search Console reason']}",
                "Technically indexable (200, index, self-canonical, in sitemap). Exclusion "
                "is Google's choice: strengthen internal links and content, then request "
                "indexing after release." + extra,
                "Fixed in PR #18/#19 (not deployed)" if extra else "Post-deployment check",
            )
        return (
            "KEEP",
            "",
            "Live page (historical status outdated)",
            "high",
            f"observed: 200, '{robots}', canonical {canon or 'self'}; Search Console "
            f"recorded: {r['Search Console reason']}",
            "Live and indexable now; the historical Search Console status is outdated. "
            "Request reindexing after release if needed.",
            NONE,
        )

    # ---- 404 -----------------------------------------------------------------------------
    segs = [s for s in k.split("/") if s]
    if k.startswith("/api/"):
        return (
            "404",
            "",
            "API endpoint",
            "high",
            f"observed: 404, robots-blocked; {tool_ev}",
            "Application URL: a 404 (and robots block) is correct. No rule may be placed "
            "under /api.",
            "Intentionally unchanged",
        )
    if k in RENAMED:
        dest = RENAMED[k]
        return (
            "301 REDIRECT CANDIDATE",
            dest,
            "Renamed page",
            "high",
            f"observed: 404; repo alias rule / tool: {tool_ev}; destination live "
            f"({dest} in ESSENTIAL_PATHS)",
            f"The same page now lives at {dest}.",
            "Awaiting editorial approval",
        )
    if k == "/cookie-preferences":
        return (
            "MANUAL REVIEW",
            "/cookie-policy (only if equivalent)",
            "Renamed page?",
            "low",
            f"observed: 404; {tool_ev}",
            "Redirect only if /cookie-policy offers the same cookie settings; otherwise "
            "leave the 404.",
            "Awaiting editorial decision",
        )
    if k in EXISTING:
        dest = EXISTING[k]
        return (
            "KEEP",
            "",
            "Existing redirect",
            "high",
            f"observed: covered by existing redirect -> {dest}",
            "Already redirected in production.",
            NONE,
        )
    if segs and segs[0] in ("forums", "forum"):
        return (
            "410 CANDIDATE",
            "",
            "Old forum",
            "high",
            f"observed: 404; repo: FORUM_PREFIXES marks forums as a removed feature; {tool_ev}",
            "The forum feature no longer exists and has no replacement. 410 tells search "
            "engines it is gone for good (subject to approval).",
            "Awaiting editorial approval",
        )
    if segs and segs[0] == "shop":
        slug = segs[-1] if len(segs) > 1 else ""
        if slug in SAME_PRODUCT:
            dest = f"/shop/{SAME_PRODUCT[slug]}"
            return (
                "301 REDIRECT CANDIDATE",
                dest,
                "Old product URL",
                "medium",
                f"observed: 404; live product {dest} (confirmed 2026-12-13); {tool_ev}",
                "Same product under its new name ('30-Day Mindset Reset'); confirm it is "
                "the same title before approving.",
                "Awaiting editorial approval",
            )
        return (
            "410 CANDIDATE",
            "",
            "Old shop category",
            "medium",
            f"observed: 404; not in the new shop (5 live products); {tool_ev}",
            "Old shop category with no equivalent in the new shop.",
            "Awaiting editorial approval",
        )
    if k.startswith("/article/") and segs[-1].isdigit():
        return (
            "MANUAL REVIEW",
            "",
            "Old /article/<id> route",
            "low",
            f"observed: 404; {tool_ev}",
            "Previous app's numeric article route. Only the legacy CMS export can map the "
            "id to a slug; 301 if that article is live, otherwise 404.",
            "Needs legacy CMS export",
        )
    slug = article_slug_of(k, q)
    if slug:
        if TEST_ARTEFACT.match(slug):
            return (
                "410 CANDIDATE",
                "",
                "Test / junk URL",
                "high",
                f"observed: 404; slug is a test artefact ({slug})",
                "Created by testing, never real content.",
                "Awaiting editorial approval",
            )
        if slug in ARTICLES:
            dest = f"/articles/{slug}"
            return (
                "301 REDIRECT CANDIDATE",
                dest,
                "Moved article (same slug)",
                "high",
                f"observed: 404; {dest} is live (topic listing 2026-12-13)",
                "The same article now lives under /articles/ with the same slug.",
                "Awaiting editorial approval",
            )
        if f"/articles/{slug}" in EXISTING:
            dest = EXISTING[f"/articles/{slug}"]
            return (
                "301 REDIRECT CANDIDATE",
                dest,
                "Moved article (existing redirect)",
                "high",
                f"observed: 404; production already redirects /articles/{slug} -> {dest}",
                "Points straight at the final page (no chain), matching the existing "
                "redirect for the same slug.",
                "Awaiting editorial approval",
            )
        if slug in SAME_ARTICLE:
            dest = f"/articles/{SAME_ARTICLE[slug]}"
            return (
                "301 REDIRECT CANDIDATE",
                dest,
                "Same article, shorter slug",
                "medium",
                f"observed: 404; {dest} is live; titles match apart from the slug length",
                "Clearly the same article re-published under a shorter slug; confirm "
                "before approving.",
                "Awaiting editorial approval",
            )
        j, near = similar_article(slug)
        if j >= 0.34:
            return (
                "MANUAL REVIEW",
                f"/articles/{near} (possible)",
                "Legacy article",
                "low",
                f"observed: 404; nearest live article by slug words: {near} (overlap {j:.2f})",
                "A live article covers a similar subject, but equivalence isn't proven. "
                "Redirect only if it answers the same question; otherwise keep the 404 "
                "(or rewrite at this slug).",
                "Awaiting editorial decision",
            )
        return (
            "404",
            "",
            "Legacy article (not republished)",
            "medium",
            f"observed: 404; no live article with this or a similar slug; {tool_ev}",
            "No equivalent page. Leave a genuine 404; if the article is rewritten, publish "
            "it at this same slug (policy: rewrites keep old slugs).",
            "Intentionally unchanged",
        )
    sec = section_slug_of(k, q)
    if sec:
        if TEST_ARTEFACT.match(sec):
            return (
                "410 CANDIDATE",
                "",
                "Test / junk URL",
                "high",
                f"observed: 404; slug is a test artefact ({sec})",
                "Created by testing, never real content.",
                "Awaiting editorial approval",
            )
        if sec in TOPIC_EQUIVALENT:
            topic, conf = TOPIC_EQUIVALENT[sec]
            return (
                "301 REDIRECT CANDIDATE",
                T + topic,
                "Old category / section",
                conf,
                f"observed: 404; live topic {T}{topic} (confirmed 2026-12-13) covers the "
                f"same subject; {tool_ev}",
                "Category-to-topic redirect: needs your taxonomy approval (legacy "
                "categories were restructured, not reused).",
                "Awaiting editorial approval",
            )
        if sec in OFF_SCOPE:
            return (
                "410 CANDIDATE",
                "",
                "Retired off-scope section",
                "medium",
                f"observed: 404; subject not covered by any of the 10 live topics; {tool_ev}",
                "Old-site subject (travel, beauty, food, home, tech, news, entertainment, "
                "shopping or health) that the rebuilt site no longer covers. 410 only with "
                "editorial confirmation that it is retired; otherwise leave the 404.",
                "Awaiting editorial approval",
            )
        hint = TOPIC_POSSIBLE.get(sec, "no confirmed equivalent")
        return (
            "MANUAL REVIEW",
            hint,
            "Old category / section",
            "low",
            f"observed: 404; partial overlap only; {tool_ev}",
            "Decide in the taxonomy review: 301 to a topic that genuinely replaces it, or 404/410.",
            "Awaiting editorial decision",
        )
    if k in ("/signup", "/start-here"):
        return (
            "404",
            "",
            "Old utility page",
            "medium",
            f"observed: 404; {tool_ev}",
            "No equivalent public page (never redirect to login/registration).",
            "Intentionally unchanged",
        )
    j, near = similar_article(segs[-1] if segs else "")
    return (
        "MANUAL REVIEW",
        f"/articles/{near} (possible)" if j >= 0.34 else "",
        "Unclassified legacy URL",
        "low",
        f"observed: 404; {tool_ev}",
        "Not enough evidence to classify.",
        "Awaiting editorial decision",
    )


FIELDS = ["original_url", "search_console_reason", "audit_http_status", "final_url",
          "current_canonical_url", "current_robots", "in_current_sitemap", "url_category",
          "recommended_decision", "proposed_destination", "evidence", "confidence",
          "approval_required", "explanation", "implementation_status",
          "audit_url_class", "audit_last_crawl"]  # fmt: skip
rows = []
for r in audit:
    decision, dest, cat, conf, ev, why, status = decide(r)
    rows.append(
        {
            "original_url": r["URL"],
            "search_console_reason": r["Search Console reason"],
            "audit_http_status": (r["Final HTTP"] or "not checked")
            + (
                f" (initial {r['Initial HTTP']})"
                if r["Initial HTTP"] and r["Initial HTTP"] != r["Final HTTP"]
                else ""
            ),
            "final_url": r["Final URL"],
            "current_canonical_url": r["Canonical URL"],
            "current_robots": r["Meta robots"] or r["X-Robots-Tag"],
            "in_current_sitemap": r["In current sitemap"],
            "url_category": cat,
            "recommended_decision": decision,
            "proposed_destination": (SITE + dest)
            if dest.startswith("/") and " " not in dest
            else dest,
            "evidence": ev,
            "confidence": conf,
            "approval_required": "yes"
            if decision in ("301 REDIRECT CANDIDATE", "410 CANDIDATE", "MANUAL REVIEW")
            or status.startswith("Requires")
            else "no",
            "explanation": why,
            "implementation_status": status,
            "audit_url_class": r["URL class"],
            "audit_last_crawl": r["Last Google crawl"],
        }
    )


def write(name, subset):
    with open(OUT / name, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        w.writeheader()
        w.writerows(subset)
    return len(subset)


write("tpa-all-840-url-decisions.csv", rows)
write(
    "tpa-301-redirect-candidates.csv",
    [r for r in rows if r["recommended_decision"] == "301 REDIRECT CANDIDATE"],
)
write(
    "tpa-404-410-review.csv",
    [r for r in rows if r["recommended_decision"] in ("404", "410 CANDIDATE")],
)
write(
    "tpa-indexing-review.csv", [r for r in rows if r["recommended_decision"] == "INDEXING REVIEW"]
)
write(
    "tpa-manual-review.csv",
    [r for r in rows if r["recommended_decision"] in ("MANUAL REVIEW", "FETCH ERROR")],
)

# Editor sheet for the repo tool: one row per path, decision pre-filled, never approved.
by_path = defaultdict(list)
for r in rows:
    by_path[key(urlsplit(r["original_url"]).path)].append(r)
editor = []
for k, rs in sorted(by_path.items()):
    decisions = {r["recommended_decision"] for r in rs}
    actionable = decisions & {"301 REDIRECT CANDIDATE", "410 CANDIDATE"}
    if actionable and (len(decisions) != 1 or len({r["proposed_destination"] for r in rs}) != 1):
        raise SystemExit(f"conflicting decisions for {k}: {decisions}")  # one rule per path
    d = rs[0]["recommended_decision"]
    if d not in ("301 REDIRECT CANDIDATE", "410 CANDIDATE"):
        continue
    editor.append(
        {
            "path": k,
            "decision": "REDIRECT_301" if d.startswith("301") else "RETIRE_410",
            "target": rs[0]["proposed_destination"].replace(SITE, ""),
            "confidence": rs[0]["confidence"],
            "urls": len(rs),
        }
    )
with open(OUT / "editor-decisions.csv", "w", newline="") as f:
    w = csv.DictWriter(f, fieldnames=["path", "decision", "target", "confidence", "urls"])
    w.writeheader()
    w.writerows(editor)

counts = Counter(r["recommended_decision"] for r in rows)
print("rows:", len(rows), "unique:", len({r["original_url"] for r in rows}))
for k2, n in counts.most_common():
    print(f"  {n:4} {k2}")
print("editor paths:", len(editor), Counter(e["decision"] for e in editor))
