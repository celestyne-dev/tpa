# TPA legacy URL audit: 840 Search Console URLs

Prepared 13 December 2026 from `UPLOAD_TO_CLAUDE_TPA_840_URLS.csv` (SHA-256 begins `7b5afb04c4b4e869`; the source file is unchanged). **Nothing has been applied.** No redirect, 410 rule or CMS change exists yet. Every 301 and 410 below is a proposal awaiting editorial approval.

## 1. Input validation

| Check | Result |
|---|---|
| Data rows | **840** |
| Unique URLs | **840** (no exact duplicates) |
| Final HTTP status in the audit | 525 × 404, 313 × 200 (10 of them after one redirect hop), 2 not checked |
| Not checked | `http://thinkpositivealways.com/` and `http://www.thinkpositivealways.com/` ("Skipped: not an HTTPS TPA URL") |
| Malformed rows or invalid URLs | none |
| Encoding | valid UTF-8 (with BOM). One URL contains a curly apostrophe (`/articles/galentine’s-day-…`) and is kept verbatim. |
| Near-duplicates (case or trailing slash only) | 39 pairs, decided once per path (one redirect rule covers both spellings) |
| Hosts | 838 on `thinkpositivealways.com`, 2 on `www.` (merged by the repo tool: 838 distinct URLs, 493 paths) |

The summary figures supplied with the audit (840 / 525 / 313 / 2) match the file exactly.

## 2. Evidence used

The decision rows label evidence by kind:

- **observed:** what the audit recorded (status, robots, canonical, sitemap, redirect hops).
- **repo:** repository rules, including the `legacy_migration cleanup` tool's own proposal per URL. These cover renamed-page aliases, removed features (forums), protected application areas and the policy-page draft logic in `frontend/src/pages/policyPages.js`.
- **live set:** pages confirmed live on the public site on 13 December 2026, from the topic listings:
  - 35 articles
  - 10 topics
  - 5 products
  - the site's built-in pages
- **recommendation:** the decision itself, its confidence and the approval it needs.

No destination was invented. Every proposed target is in the verified live set.

## 3. Results (reconciles to 840)

| Decision | URLs | Meaning |
|---|---:|---|
| KEEP | 294 | Live page or intended behaviour; no change |
| 301 REDIRECT CANDIDATE | 79 (61 rules) | A verified equivalent exists; needs approval |
| 404 | 101 | No replacement; a genuine 404 is correct |
| 410 CANDIDATE | 186 (171 rules) | Permanently retired; needs approval |
| INDEXING REVIEW | 19 | Live page with an indexing issue |
| MANUAL REVIEW | 159 | Not enough evidence; needs an editorial decision |
| FETCH ERROR | 2 | Not checked by the audit |
| **Total** | **840** | |

By the reason Search Console recorded:

| Search Console reason | KEEP | 301 | 404 | 410 | Indexing | Manual | Fetch | Total |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Not found (404) | 15 | 46 | 66 | 64 | 0 | 80 | 1 | 272 |
| Soft 404 | 1 | 25 | 1 | 87 | 0 | 56 | 0 | 170 |
| Excluded by 'noindex' tag | 137 | 2 | 0 | 14 | 9 | 3 | 0 | 165 |
| Crawled - currently not indexed | 44 | 5 | 28 | 12 | 1 | 16 | 0 | 106 |
| Page with redirect | 45 | 1 | 4 | 9 | 0 | 3 | 1 | 63 |
| Alternate page with proper canonical tag | 49 | 0 | 0 | 0 | 0 | 1 | 0 | 50 |
| Discovered - currently not indexed | 0 | 0 | 0 | 0 | 9 | 0 | 0 | 9 |
| Blocked by robots.txt | 2 | 0 | 2 | 0 | 0 | 0 | 0 | 4 |
| Duplicate without user-selected canonical | 1 | 0 | 0 | 0 | 0 | 0 | 0 | 1 |

## 4. Patterns and findings

1. **Most exclusions are expected, not defects.**
   - 140 are login, registration, search and account URLs (mostly `/login?next=…` and `/register?next=…`). They are `noindex` by design.
   - 109 are tag and section filters (`/articles?tag=…`), canonicalised to `/articles`.
   - 10 are existing production redirects, each a single hop to a live, self-canonical page.
2. **Many Search Console reasons are out of date.** For example, 15 URLs recorded as "Not found (404)" now answer 200.
3. **Production does not 301 trailing-slash URLs.**
   - 33 slash variants (for example `/articles/x/`, `/newsletter/`, `/contact/`) answer 200 directly, with a canonical to the slashless URL. That is acceptable, because Google consolidates them.
   - The repository's Nginx example 301s them, so **the live Nginx config differs from the repo**. Check it before deployment.
4. **The live 404 page declares `canonical: …/404`** on all 525 missing URLs. PR #19 removes it (merged into this branch, not yet deployed).
5. **Old categories account for most of the remaining work.** There are 94 legacy category slugs under `/category/` and `/categories/`, plus old sections (`/life/`, `/work/`, `/inspiration/`, `/travel/`, `/news/`, `/culture/`, `/holiday/`):
   - 56 URLs map directly to a live topic: 301 candidates.
   - 157 cover subjects the site no longer covers (travel, beauty, food, home, tech, news, entertainment, shopping, health): 410 candidates.
   - 139 overlap only partly with a live topic: manual review.
6. **Old article URLs stay as 404s**, unless the same article is live:
   - 96 legacy article slugs have no live equivalent. Your policy is to publish rewrites at the old slug, so they should stay genuine 404s rather than redirect to a different article.
   - 16 redirect candidates move an article that is already live:
     - 5 have the same slug under `/articles/`
     - 4 match an existing production redirect, so they point straight at its final page
     - 6 are clearly the same article under a shorter slug
     - 1 is a renamed product
7. **Nine policy pages and `/quotes` are `noindex`.**
   - The eight policy pages (`/cookie-policy`, `/refund-policy`, `/accessibility` and others) show the built-in **draft**, which is `noindex` until a reviewed CMS page is published at the same address. The fix is a CMS publication, not a code change.
   - `/quotes` follows the approved quote-collection policy and is unchanged.
8. **Eleven important pages are technically indexable but not yet indexed:**
   - `/about`
   - `/shop`
   - `/free-resources`
   - `/courses`
   - `/partner-with-us`
   - `/affiliate-disclosure`
   - four product pages
   - one article

   Each answers 200, is `index`, self-canonical and in the sitemap. Indexing is Google's decision; the levers are internal links, content and requesting indexing after release.

## 5. Proposed 301 redirects (61 rules covering 79 URLs; none approved)

| Group | Rules | Examples |
|---|---:|---|
| Renamed pages | 5 | `/about-us` → `/about`; `/terms-of-service` → `/terms`; `/pages/about` → `/about`; `/pages/contact` → `/contact`; `/pages/privacy` → `/privacy-policy` |
| Moved articles (same slug) | 5 | `/article/time-blocking-for-real-life` → `/articles/time-blocking-for-real-life`; `/micro-breaks-at-work-prevent-burnout` → `/articles/micro-breaks-at-work-prevent-burnout` |
| Same target as an existing redirect | 4 | `/article/10-minute-daily-check-in` → `/articles/the-10-minute-morning-motivation-routine` |
| Same article, shorter slug | 6 | `/articles/53-conflict-quotes-to-resolve-disputes-without-losing-the-relationship` → `/articles/53-conflict-quotes-to-resolve-disputes` |
| Renamed product | 1 | `/shop/the-30-day-positive-mindset-reset` → `/shop/the-30-day-mindset-reset-workbook` |
| Category to topic | 40 | `/category/confidence-self-worth` → `/topics/confidence-and-self-worth`; `/relationships` → `/topics/relationships-and-connection`; `/growth-purpose` → `/topics/career-and-purpose` |

Confidence: 53 URLs high, 26 medium. Medium means confirm the content matches before approving. Category-to-topic rules need your taxonomy approval, because legacy categories were restructured rather than reused.

## 6. 404 and 410

- **404 (101):** 96 legacy articles with no live equivalent, 3 old utility pages (for example `/signup`, which must never redirect to registration) and 2 API endpoints. No action is needed; a genuine 404 is correct.
- **410 candidates (186 URLs, 171 rules):**
  - 157 URLs on retired off-scope sections
  - 17 old forum URLs (the feature was removed, per the repo's `FORUM_PREFIXES`)
  - 7 test artefacts (`/articles/writer-e2e-…`, `/inspiration/test-category`)
  - 5 old shop categories

  A 410 tells search engines the page is gone for good. Approve only where the subject is permanently retired; otherwise leave the 404, which is also correct.

## 7. Manual review (159) and missing evidence

- **139 category or section URLs** with only partial overlap, for example:
  - `/category/positive-mindset`
  - `/category/personal-growth`
  - `/category/mental-wellness`
  - `/work-money`
  - `/category/job-search`

  The "proposed destination" column gives the nearest topic as a hint, not a recommendation.
- **11 legacy articles** with a similar but unproven live article, for example `/articles/the-resilience-reset-what-to-do-when-life-feels-heavy` and `/articles/when-life-feels-heavy-how-to-keep-going`.
- **7 old `/article/<id>` routes** (`/article/36`, `/article/86` to `/article/96`). Only the legacy CMS export can map the ids to slugs.
- **2 `/cookie-preferences` URLs:** redirect only if `/cookie-policy` offers the same cookie settings.

Without live CMS or server access, I can't confirm:

- which policy pages have a reviewed CMS version
- the `/article/<id>` mappings
- whether the live Nginx has a slash rule
- the two unchecked `http://` URLs (should be one 301 hop to `https://`)

## 8. Validation

**Repo tool, as proposed (unapproved):**

- `python -m legacy_migration cleanup … --previous proposed-decisions.csv --expect-urls 838`
- Result: 0 errors; 265 "awaiting approval" warnings
- Executable redirects: 0; 410 rules: 0

**Repo tool, with approval simulated** (throwaway; `approved_by=SIMULATION-NOT-APPROVED`, not shipped):

- 61 redirect rules and 342 Nginx 410 rules: 0 errors
- 410 snippet verified
- "Ready for staging: no", correctly, while manual-review rows remain

**Scripted checks (`validate.py`): 18 of 18 passed.** They cover:

- all 840 URLs accounted for, with one decision each
- no duplicates, loops or chains
- no homepage, login or restricted targets, and no external targets
- every target verified live
- no rule on a URL that answers 200, or in an application area
- nothing approved
- query strings kept for site-internal targets (PR #19)

No code defect was found that needs a change. The two technical findings (slash redirects and the 404 canonical) are a server configuration check and a fix already in PR #19.

## 9. Recommended order

1. Approve the high-confidence renamed-page and moved-article redirects (21 rules).
2. Make the taxonomy decision for categories:
   - approve or adjust the 40 category-to-topic rules
   - decide the 139 partial-overlap categories (301 to a topic, or 404/410)
3. Confirm retirement of off-scope sections and forums (410), or leave them as 404s.
4. Publish the reviewed CMS policy pages, which clears 8 "Excluded by noindex" pages.
5. Check the live Nginx slash rule, then deploy PR #18 and PR #19.
6. After release, request indexing for the 11 important pages and resubmit the sitemap.
