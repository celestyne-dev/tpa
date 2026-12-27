#!/usr/bin/env bash
# =========================================================================================
# TPA Commerce Studio 2027 (USD-first commerce, promotions) — PRODUCTION deployment
# (run as root on the VPS). Not run by Claude.
#
# Baseline: the backend runs b2d01ac (PR #27) from /var/www/tpa-production-quotes-b2d01ac
# through the Quotes Studio override recorded in /etc/tpa-studio/production.state, and the
# publishing worker builds the frontend of 6f174fd (PR #28) from
# /var/www/tpa-production-frontend-6f174fd through the frontend-only override recorded in
# /etc/tpa-studio/production-frontend.state. Both overrides are read from those records and
# confirmed in systemd, never assumed. The Quotes Studio image worker
# (tpa-production-quote-images.service) also runs from the b2d01ac checkout.
#
# This release adds ONE override per service (API, publishing worker, image worker) whose
# name sorts after every existing one; it resets the environment-file list, so the
# frontend-only override is superseded (not deleted). Rollback removes only these files, so
# the services return to b2d01ac and the worker to the 6f174fd frontend exactly as today.
# The new checkout is cloned from the GitHub remote and pinned to APPROVED_SHA, and the
# deployment scripts inside it must match the SHA-256 checksums in SHA256SUMS.
#
#   APPROVED_SHA=<merged main commit> CONFIRM=yes bash production-deploy.sh
#
# Order: verify commit → verify environment + isolation → backups → new checkout (old ones
# and the live release untouched) → dependencies + compile → additive migration
# (a9e4c7b2d518: promotions tables and two nullable order columns; b3f6d2a8c041: three
# product list columns with an empty-list default; no data changed) →
# switch API, publishing worker and image worker (heartbeat with the new release id) →
# build + prerender with the NEW code against the production API → atomic release →
# public and SEO verification. ANY failure after the switch restores the previous code,
# worker frontend and release automatically. The database is never downgraded. Payment
# settings are never changed: checkout stays in its current mode (test, closed to the
# public) and USD stays unpayable until a Super Admin confirms Paystack enabled it.
# Credentials are never printed: database settings reach libpq through PG* variables.
# =========================================================================================
set -Eeuo pipefail
umask 022
export LC_ALL=C

# ---- Verified production facts (live after PR #27 and PR #28, 2026-12-26) ---------------
TARGET=production
API_UNIT=tpa-production-api.service
WORKER_UNIT=tpa-publish-worker.service
IMG_UNIT=tpa-production-quote-images.service   # existing (PR #27); switched by a drop-in
IMG_MARK="# Quotes Studio image worker: written by production-deploy.sh"
OTHER_API_UNIT=tpa-staging-api.service
EXPECTED_OLD=/var/www/tpa-production-quotes-b2d01ac
EXPECTED_OLD_COMMIT=b2d01ac32482badb6c4366dd03ec3c21e76466ff
EXPECTED_FE=/var/www/tpa-production-frontend-6f174fd
EXPECTED_FE_COMMIT=6f174fd70a7ddc71051173c4ba31cee30a462b7e
FE_MARK="# Frontend-only release: written by deploy/quote-collection-layout/production-deploy.sh"
EXPECTED_DB=tpa_production
EXPECTED_SVC_USER=tpa-staging
PORT=8101
PRERENDER_API=http://127.0.0.1:8101/api/v1
SITE_DIR=/var/www/tpa-production-site
NEW_PARENT=/var/www
OLD_REVISION=d8f3a6b1c274
MID_REVISION=a9e4c7b2d518
NEW_REVISION=b3f6d2a8c041
MIGRATION_FILES="a9e4c7b2d518_commerce_studio_promotions.py b3f6d2a8c041_product_editorial_sections.py"
DROPIN_SUFFIX=-commerce-studio.conf              # name prefix is computed (see step 1)
NEW_PREFIX=tpa-production-commerce
DEPLOY_DIR=deploy/commerce-studio
APPROVED_SHA=${APPROVED_SHA:-}
STATE_DIR=${STATE_DIR:-/etc/tpa-studio}
BACKUP_PARENT=${BACKUP_PARENT:-/var/backups}
UNIT_DIR=${UNIT_DIR:-/etc/systemd/system}
FLASK=${FLASK:-}            # test hook only; normally the new virtualenv's flask
CHECK_SLEEP=${CHECK_SLEEP:-2}

die() { echo; echo "STOP: $*" >&2; exit 1; }
step() { echo; echo "=== $*"; }
confirm() {
  [ "${CONFIRM:-}" = "yes" ] && { echo "  (confirmed by CONFIRM=yes) $1"; return 0; }
  local answer; read -r -p "$1 Type YES to continue: " answer </dev/tty
  [ "$answer" = "YES" ] || die "Cancelled by operator. Nothing after this point was changed."
}
trap '[ "$BASH_SUBSHELL" -ne 0 ] || echo "STOP: failed on line $LINENO before the services were switched; the live backend and site are unchanged." >&2' ERR
[ "$(id -u)" -eq 0 ] || die "Run as root (sudo -i)."
[[ "$APPROVED_SHA" =~ ^[0-9a-f]{40}$ ]] || die "Set APPROVED_SHA to the full 40-character merged commit."
for tool in git python3 npm node psql pg_dump pg_restore curl tar sha256sum systemctl runuser realpath; do
  command -v "$tool" >/dev/null || die "Missing tool: $tool"
done

# Git refuses repositories owned by another user ("dubious ownership"). Trust exactly the
# checkouts involved, per command — never a global safe.directory setting.
gitc() { local d=$1; shift; git -c safe.directory="$d" -c safe.directory="$d/.git" -C "$d" "$@"; }
# The repository root above a directory, found on disk (no git call, so safe.directory is
# always given the root, never a subdirectory such as backend/).
repo_root() {
  local d; d=$(realpath -m "$1")
  while [ "$d" != "/" ]; do
    [ -e "$d/.git" ] && { echo "$d"; return 0; }
    d=$(dirname "$d")
  done
  return 1
}
unit_prop() { systemctl show -p "$2" --value "$1" 2>/dev/null || true; }
unit_user() { local u; u=$(unit_prop "$1" User); echo "${u:-root}"; }
unit_group() { local g; g=$(unit_prop "$1" Group); [ -n "$g" ] && echo "$g" || id -gn "$(unit_user "$1")"; }
exec_line() { systemctl cat "$1" 2>/dev/null | grep -E '^ExecStart=.' | tail -1 | cut -d= -f2- || true; }
# Effective EnvironmentFiles in systemd's order (after every drop-in and reset), one per line.
env_files() { unit_prop "$1" EnvironmentFiles | grep -oE '[^ ]+ \(ignore_errors=(yes|no)\)' | awk '{print $1}' | sed 's/^-//' || true; }
env_value() { # KEY FILE -> last value: quoted values kept verbatim (quotes removed),
  # unquoted values trimmed of surrounding whitespace (as systemd and python-dotenv do)
  [ -f "$2" ] || return 0
  { grep -E "^[[:space:]]*(export[[:space:]]+)?$1=" "$2" || true; } | tail -1 | cut -d= -f2- \
    | sed -E -e 's/^[[:space:]]+//' -e 's/[[:space:]]+$//' -e "s/^\"(.*)\"$/\1/" -e "s/^'(.*)'$/\1/"
}
# Effective value of KEY for a unit: systemd files (later wins), else backend/.env (wsgi.py
# loads it without overriding), else the application default inside that checkout.
unit_value() { # KEY UNIT CHECKOUT
  local v="" f x
  while read -r f; do x=$(env_value "$1" "$f"); [ -z "$x" ] || v=$x; done < <(env_files "$2")
  [ -n "$v" ] || v=$(env_value "$1" "$3/backend/.env")
  if [ -z "$v" ]; then
    case "$1" in
      MEDIA_ROOT) v="$3/backend/instance/media" ;;
      PRODUCT_FILES_ROOT) v="$3/backend/instance/product-files" ;;
      PUBLISH_RELEASES_DIR) v="$3/backend/instance/site/releases" ;;
      PUBLISH_CURRENT_LINK) v="$3/backend/instance/site/current" ;;
      UPLOAD_TEMP_ROOT) v="$3/backend/instance/tmp-uploads" ;;
    esac
  fi
  echo "$v"
}
norm() { if [ "$1" = PUBLISH_CURRENT_LINK ]; then realpath -ms "$2"; else realpath -m "$2"; fi; }
pg_env() { # export PG* from a DATABASE_URL value, silently
  [ -n "$1" ] || die "DATABASE_URL is not set."
  eval "$(URL="$1" python3 -c '
import os, shlex, urllib.parse as u
p = u.urlsplit(os.environ["URL"]); q = dict(u.parse_qsl(p.query))
vals = {"PGHOST": q.get("host") or (u.unquote(p.hostname) if p.hostname else ""),
        "PGPORT": str(p.port or q.get("port") or ""), "PGUSER": u.unquote(p.username or ""),
        "PGPASSWORD": u.unquote(p.password or ""), "PGDATABASE": p.path.lstrip("/")}
for k, v in vals.items():
    print(f"export {k}={shlex.quote(v)}" if v else f"unset {k}")
')"
}
db_sql() { ( pg_env "$1"; psql -X -v ON_ERROR_STOP=1 -tAc "$2" ) | tr -d '\r'; }
db_identity() { db_sql "$1" "SELECT 'server started ' || pg_postmaster_start_time() || ' port ' || current_setting('port') || ' database ' || current_database()"; }
http_code() { local c; c=$(curl -s -o /dev/null -w '%{http_code}' --max-time 20 "$@" || true); echo "${c:-000}"; }
exposed() { # 0 if URL returns 200 with real file content (not an HTML 404/fallback page)
  local tmp code; tmp=$(mktemp)
  code=$(curl -s -o "$tmp" -w '%{http_code}' --max-time 20 "$1" || true)
  if [ "$code" = "200" ] && ! grep -qi '<html' < <(head -c 2048 "$tmp"); then rm -f "$tmp"; return 0; fi
  rm -f "$tmp"; return 1
}
ROUTES=(/ /articles /quotes /courses /shop /sitemap.xml /robots.txt /api/v1/health)
PROTECTED=(/redirects.json /prerender-manifest.json /.env /backend/.env /backend/.worker.env /frontend/.env /.git/HEAD)
ADMIN_PROBES=(/api/v1/admin/articles /api/v1/admin/users)   # exist before and after
check_public() { # SITE_URL ASSET -> prints table, returns 1 on the first problem (in $PROBLEM)
  PROBLEM=""
  local body path code
  body=$(curl -fsS --max-time 20 "$1/" || true)
  [[ "$body" == *"$2"* ]] || { PROBLEM="$1/ is not serving the expected release ($2 missing)"; return 1; }
  for path in "${ROUTES[@]}"; do
    code=$(http_code -L "$1$path"); printf '  %-28s %s\n' "$path" "$code"
    [ "$code" = 200 ] || { PROBLEM="$path answered HTTP $code"; return 1; }
  done
  for path in "${PROTECTED[@]}"; do
    printf '  %-28s %s (must not be readable)\n' "$path" "$(http_code "$1$path")"
    ! exposed "$1$path" || { PROBLEM="$path is publicly readable"; return 1; }
  done
  for path in "${ADMIN_PROBES[@]}"; do
    code=$(http_code "$1$path"); printf '  %-28s %s (anonymous: must be 401/403)\n' "$path" "$code"
    [[ "$code" == 401 || "$code" == 403 ]] || { PROBLEM="anonymous $path answered HTTP $code"; return 1; }
  done
}
release_asset() { grep -oE '/assets/[A-Za-z0-9_.-]+\.js' "$1/index.html" | head -1; }
# SEO guard: every page in both releases keeps its title, meta tags, canonical/alternate
# links and JSON-LD; sitemap.xml and robots.txt are identical. The only expected changes
# (USD-first) are product and course "offers", which follow the prices shown: they
# are compared separately and listed, never silently. The build id meta tag is ignored.
seo_diff() { # OLD_RELEASE NEW_RELEASE -> prints differences, exit 1 on any unexpected one
  python3 - "$1" "$2" <<'PY'
import json, pathlib, re, sys
old, new = map(pathlib.Path, sys.argv[1:3])
tag = re.compile(r'<title>.*?</title>|<meta\s[^>]*>|<link\s[^>]*\brel="(?:canonical|alternate|prev|next)"[^>]*>', re.S)
ld = re.compile(r'<script\s[^>]*type="application/ld\+json"[^>]*>(.*?)</script>', re.S)
build = re.compile(r'<meta\s+name="tpa-build"')
def strip_offers(node):
    if isinstance(node, list):
        return [strip_offers(n) for n in node]
    if isinstance(node, dict):
        return {k: strip_offers(v) for k, v in node.items() if k != "offers"}
    return node
def offers(node, out):
    if isinstance(node, list):
        for n in node: offers(n, out)
    elif isinstance(node, dict):
        if "offers" in node:
            out.append(json.dumps(node["offers"], sort_keys=True))
        for v in node.values(): offers(v, out)
def read(p):
    doc = p.read_text(encoding="utf-8", errors="replace")
    head = [m for m in tag.findall(doc.split("</head>")[0]) if not build.match(m)]
    data, off = [], []
    for raw in ld.findall(doc):
        try:
            obj = json.loads(raw)
        except ValueError:
            data.append(raw); continue
        data.append(json.dumps(strip_offers(obj), sort_keys=True)); offers(obj, off)
    return head, data, off
bad, changed_offers, pages = [], [], 0
for f in sorted(old.rglob("index.html")):
    g = new / f.relative_to(old)
    page = "/" + str(f.parent.relative_to(old)).replace(".", "").strip("/")
    if not g.is_file():
        bad.append(f"missing in new release: {page}"); continue
    pages += 1
    (h1, d1, o1), (h2, d2, o2) = read(f), read(g)
    if h1 != h2 or d1 != d2:
        bad.append(f"head or structured data differs: {page}")
    elif o1 != o2:
        changed_offers.append(page)
for name in ("sitemap.xml", "robots.txt"):
    a, b = old / name, new / name
    if a.is_file() and (not b.is_file() or a.read_bytes() != b.read_bytes()):
        bad.append(f"{name} differs")
print(f"  compared SEO tags and structured data of {pages} pages, sitemap.xml and robots.txt")
for page in changed_offers[:20]:
    print(f"  note: offer changed (USD-first prices): {page}")
for line in bad[:15]:
    print("  " + line)
sys.exit(1 if bad else 0)
PY
}

# ---- 1. Production environment -------------------------------------------------------
step "1. Verifying the production environment"
systemctl cat "$API_UNIT" >/dev/null 2>&1 || die "$API_UNIT not found."
systemctl cat "$WORKER_UNIT" >/dev/null 2>&1 || die "$WORKER_UNIT not found."
OLD=$(repo_root "$(unit_prop "$API_UNIT" WorkingDirectory)") \
  || die "$API_UNIT's WorkingDirectory is not inside a git checkout."
[ "$OLD" = "$EXPECTED_OLD" ] || die "$API_UNIT runs from $OLD, expected $EXPECTED_OLD."
WOLD=$(repo_root "$(unit_prop "$WORKER_UNIT" WorkingDirectory)" || true)
[ "$WOLD" = "$OLD" ] || die "$WORKER_UNIT runs from '$WOLD', not $OLD."
[ "$(gitc "$OLD" rev-parse HEAD)" = "$EXPECTED_OLD_COMMIT" ] || die "$OLD is not at $EXPECTED_OLD_COMMIT."
SVC_USER=$(unit_user "$API_UNIT"); SVC_GROUP=$(unit_group "$API_UNIT")
[ "$SVC_USER" = "$EXPECTED_SVC_USER" ] && [ "$(unit_user "$WORKER_UNIT")" = "$EXPECTED_SVC_USER" ] \
  || die "Services do not run as $EXPECTED_SVC_USER."
for u in "$API_UNIT" "$WORKER_UNIT"; do systemctl is-active --quiet "$u" || die "$u is not active."; done
grep -qsF "$IMG_MARK" "$UNIT_DIR/$IMG_UNIT" || die "$IMG_UNIT is missing or was not written by the Quotes Studio deployment."
systemctl is-active --quiet "$IMG_UNIT" || die "$IMG_UNIT is not active."
API_EXEC=$(exec_line "$API_UNIT")
[[ "$API_EXEC" == *":$PORT"* ]] || die "$API_UNIT does not bind port $PORT."
OLD_BIN=$(awk '{print $1}' <<< "$API_EXEC" | sed -E 's/^[-@:+!]+//')
OLD_VENV=$(dirname "$(dirname "$OLD_BIN")")
[ -x "$OLD_VENV/bin/python" ] || die "Could not find the virtualenv of $API_UNIT."
[ "$(curl -fsS -o /dev/null -w '%{http_code}' "$PRERENDER_API/health" || true)" = 200 ] || die "Production API is not healthy now."
gitc "$OLD" diff --quiet HEAD -- backend frontend deploy \
  || confirm "WARNING: tracked files in $OLD differ from $EXPECTED_OLD_COMMIT (saved to the backup)."

# The override in effect (Quotes Studio): named by the deployment record, confirmed in systemd.
PHASE1_STATE="$STATE_DIR/production.state"
[ -f "$PHASE1_STATE" ] || die "No previous deployment record at $PHASE1_STATE."
state_val() { { grep -E "^$1=" "$PHASE1_STATE" || true; } | tail -1 | cut -d= -f2- | sed -E 's/^"(.*)"$/\1/'; }
PREVIOUS_DROPIN=$(state_val DROPIN_NAME)
[ -n "$PREVIOUS_DROPIN" ] && [[ "$PREVIOUS_DROPIN" == *.conf && "$PREVIOUS_DROPIN" != */* ]] \
  || die "The previous deployment record names no valid override (DROPIN_NAME)."
[ "$(state_val NEW)" = "$OLD" ] || die "The previous deployment record says production runs from '$(state_val NEW)', systemd says $OLD."
[ "$(state_val SHA)" = "$EXPECTED_OLD_COMMIT" ] || die "The previous deployment record is for $(state_val SHA), not $EXPECTED_OLD_COMMIT."
dropins() { # every drop-in file name of a unit, in systemd's order (C sort)
  # Always succeeds: with pipefail, a directory without drop-ins must not end the listing
  # (a failed listing inside "< <(…)" would silently stop at the first unit).
  for dir in "$UNIT_DIR" /run/systemd/system /usr/lib/systemd/system /lib/systemd/system; do
    for f in "$dir/$1.d"/*.conf; do if [ -e "$f" ]; then basename "$f"; fi; done
  done | sort -u
}
# The frontend-only override (PR #28) on the publishing worker, from its own record.
FE_STATE="$STATE_DIR/production-frontend.state"
[ -f "$FE_STATE" ] || die "No frontend-only deployment record at $FE_STATE."
fe_val() { { grep -E "^$1=" "$FE_STATE" || true; } | tail -1 | cut -d= -f2-; }
FE_DROPIN=$(fe_val DROPIN_NAME)
[ "$(fe_val SHA)" = "$EXPECTED_FE_COMMIT" ] && [ "$(fe_val FE)" = "$EXPECTED_FE" ] \
  || die "$FE_STATE does not describe $EXPECTED_FE @ $EXPECTED_FE_COMMIT."
[ -n "$FE_DROPIN" ] && [[ "$FE_DROPIN" == *.conf && "$FE_DROPIN" != */* ]] || die "$FE_STATE names no valid override."
grep -qsF "$FE_MARK" "$UNIT_DIR/$WORKER_UNIT.d/$FE_DROPIN" || die "$WORKER_UNIT has no frontend override $FE_DROPIN."
[ "$(gitc "$EXPECTED_FE" rev-parse HEAD)" = "$EXPECTED_FE_COMMIT" ] || die "$EXPECTED_FE is not at $EXPECTED_FE_COMMIT."
for unit in "$API_UNIT" "$WORKER_UNIT"; do
  f="$UNIT_DIR/$unit.d/$PREVIOUS_DROPIN"
  [ -f "$f" ] || die "$unit has no previous override $f."
  grep -qxF "WorkingDirectory=$(unit_prop "$unit" WorkingDirectory)" "$f" \
    || die "$unit: the effective WorkingDirectory does not come from $PREVIOUS_DROPIN."
done
[ "$(dropins "$API_UNIT" | tail -1)" = "$PREVIOUS_DROPIN" ] \
  || die "$API_UNIT: override '$(dropins "$API_UNIT" | tail -1)' sorts after $PREVIOUS_DROPIN; unexpected layout."
[ "$(dropins "$WORKER_UNIT" | tail -1)" = "$FE_DROPIN" ] \
  || die "$WORKER_UNIT: override '$(dropins "$WORKER_UNIT" | tail -1)' sorts after $FE_DROPIN; unexpected layout."
echo "  Overrides in effect: $PREVIOUS_DROPIN (backend), $FE_DROPIN (worker frontend)"

# Every tpa-* service that runs from this checkout moves with it.
UNITS=()
while read -r unit _; do
  case "$unit" in tpa-*.service) ;; *) continue ;; esac
  wd=$(unit_prop "$unit" WorkingDirectory); ex=$(exec_line "$unit")
  if [[ "$wd" == "$OLD"* || "$ex" == *"$OLD"* ]]; then UNITS+=("$unit"); fi
done < <(systemctl list-unit-files --type=service --no-legend 'tpa-*')
[[ " ${UNITS[*]} " == *" $API_UNIT "* && " ${UNITS[*]} " == *" $WORKER_UNIT "* ]] || die "Unit discovery failed (${UNITS[*]})."
# New override name: one more leading "z" than the longest run in any existing override of
# these units, so it sorts after all of them (checked, C collation).
longest=0
while read -r name; do
  run=${name%%[!z]*}; [ "${#run}" -le "$longest" ] || longest=${#run}
done < <(for unit in "${UNITS[@]}"; do dropins "$unit"; done)
DROPIN_NAME="$(printf 'z%.0s' $(seq 1 $((longest + 1))))$DROPIN_SUFFIX"
[ "${#DROPIN_NAME}" -le 200 ] || die "Override names are too long to sort after."
for unit in "${UNITS[@]}"; do
  while read -r name; do
    [[ "$name" < "$DROPIN_NAME" ]] || die "$unit: '$name' would not sort before '$DROPIN_NAME'."
  done < <(dropins "$unit")
done
echo "  New override: $DROPIN_NAME (${#DROPIN_NAME} characters, sorts after every existing one)"

# Isolation from staging: database server identity, storage and release paths.
OTHER=$(repo_root "$(unit_prop "$OTHER_API_UNIT" WorkingDirectory)" || true)
[ -n "$OTHER" ] && [ "$OTHER" != "$OLD" ] || die "Cannot locate a separate staging checkout."
MY_DBURL=$(unit_value DATABASE_URL "$API_UNIT" "$OLD")
[ "$(unit_value DATABASE_URL "$WORKER_UNIT" "$OLD")" = "$MY_DBURL" ] || die "API and worker use different databases."
OTHER_DBURL=$(unit_value DATABASE_URL "$OTHER_API_UNIT" "$OTHER")
MY_DB=$(db_identity "$MY_DBURL"); OTHER_DB=$(db_identity "$OTHER_DBURL")
[ -n "$MY_DB" ] && [ -n "$OTHER_DB" ] && [ "$MY_DB" != "$OTHER_DB" ] || die "Production and staging resolve to the same database (or one is unreachable)."
[ "$(db_sql "$MY_DBURL" 'SELECT current_database()')" = "$EXPECTED_DB" ] || die "Production database is not $EXPECTED_DB."
REVISION=$(db_sql "$MY_DBURL" 'SELECT version_num FROM alembic_version')
case "$REVISION" in "$OLD_REVISION"|"$MID_REVISION"|"$NEW_REVISION") ;; *) die "Database is at $REVISION; expected $OLD_REVISION." ;; esac
declare -A PATHS
for key in MEDIA_ROOT PRODUCT_FILES_ROOT PUBLISH_RELEASES_DIR PUBLISH_CURRENT_LINK UPLOAD_TEMP_ROOT; do
  a=$(norm "$key" "$(unit_value "$key" "$API_UNIT" "$OLD")"); w=$(norm "$key" "$(unit_value "$key" "$WORKER_UNIT" "$OLD")")
  [ "$a" = "$w" ] || die "$key differs between API ($a) and worker ($w)."
  PATHS[$key]=$a
  for okey in MEDIA_ROOT PRODUCT_FILES_ROOT PUBLISH_RELEASES_DIR PUBLISH_CURRENT_LINK UPLOAD_TEMP_ROOT; do
    o=$(norm "$okey" "$(unit_value "$okey" "$OTHER_API_UNIT" "$OTHER")")
    [[ "$a" != "$o" && "$a/" != "$o/"* && "$o/" != "$a/"* ]] || die "$key ($a) overlaps staging's $okey ($o)."
  done
done
[ "${PATHS[PUBLISH_CURRENT_LINK]}" = "$(realpath -ms "$SITE_DIR/current")" ] || die "PUBLISH_CURRENT_LINK is not $SITE_DIR/current."
[ "${PATHS[PUBLISH_RELEASES_DIR]}" = "$(realpath -m "$SITE_DIR/releases")" ] || die "PUBLISH_RELEASES_DIR is not $SITE_DIR/releases."
CURRENT_RELEASE=$(readlink -f "$SITE_DIR/current" || true)
[[ "$CURRENT_RELEASE" == "$(realpath -m "$SITE_DIR/releases")"/* && -f "$CURRENT_RELEASE/index.html" ]] || die "$SITE_DIR/current is not a release."
# Optional pin: EXPECTED_RELEASE=<release dir> stops the deployment if the site was rebuilt
# since you checked (any publish makes a new release, so this is not required by default).
[ -z "${EXPECTED_RELEASE:-}" ] || [ "$CURRENT_RELEASE" = "$(realpath -m "$EXPECTED_RELEASE")" ] \
  || die "The live release is $CURRENT_RELEASE, not EXPECTED_RELEASE=$EXPECTED_RELEASE."
for key in MEDIA_ROOT PRODUCT_FILES_ROOT; do [ -d "${PATHS[$key]}" ] || die "$key ${PATHS[$key]} is missing."; done
[[ "${PATHS[PRODUCT_FILES_ROOT]}/" != "$(realpath -m "$SITE_DIR")/"* && "${PATHS[PRODUCT_FILES_ROOT]}/" != "${PATHS[MEDIA_ROOT]}/public/"* ]] \
  || die "Product files are inside a public directory."
if command -v nginx >/dev/null; then
  while read -r root; do
    root=$(realpath -m "${root%;}")
    [[ "${PATHS[PRODUCT_FILES_ROOT]}/" != "$root/"* ]] || die "Product files are under the nginx root $root."
  done < <(nginx -T 2>/dev/null | grep -E '^[[:space:]]*root[[:space:]]' | awk '{print $2}' | sort -u)
fi
runuser -u "$SVC_USER" -- test -w "$SITE_DIR/releases" || die "$SVC_USER cannot write $SITE_DIR/releases."
SITE_URL=$(unit_value SITE_URL "$API_UNIT" "$OLD"); SITE_URL=${SITE_URL%/}
[ -n "$SITE_URL" ] || die "SITE_URL is not set."
OLD_ASSET=$(release_asset "$CURRENT_RELEASE")
FREE_MB=$(df -Pm "$NEW_PARENT" | awk 'NR==2 {print $4}')
[ "${FREE_MB:-0}" -gt 4096 ] || die "Less than 4 GB free in $NEW_PARENT."
printf '  %-22s %s\n' "Checkout:" "$OLD @ $EXPECTED_OLD_COMMIT" "Services:" "${UNITS[*]} as $SVC_USER:$SVC_GROUP" \
  "API env files:" "$(env_files "$API_UNIT" | tr '\n' ' ')" "Worker env files:" "$(env_files "$WORKER_UNIT" | tr '\n' ' ')" \
  "Database:" "$MY_DB (rev $REVISION)" "Staging database:" "$OTHER_DB" \
  "Live release:" "$CURRENT_RELEASE" "Site:" "$SITE_URL" "Free space:" "${FREE_MB} MB"
# Prove the public checks work against the CURRENT site before changing anything.
check_public "$SITE_URL" "$OLD_ASSET" || die "Pre-check of the live site failed: $PROBLEM (nothing was changed)."

# ---- 2. Approved commit ---------------------------------------------------------------
step "2. Cloning the GitHub remote and verifying the approved commit $APPROVED_SHA"
SHA=$APPROVED_SHA
NEW="$NEW_PARENT/$NEW_PREFIX-${SHA:0:7}"
[ ! -e "$NEW" ] || die "$NEW already exists. Remove it (it is not live) and run again."
OWNER=$(stat -c %U "$OLD")
ORIGIN_URL=$(gitc "$OLD" remote get-url origin)  # read only: the old checkout is not changed
[ -n "$ORIGIN_URL" ] || die "The production checkout has no origin remote."
clone_failed() { rm -rf "$NEW"; die "$1 (the new checkout was removed; nothing else changed)"; }
# As the checkout's owner first (its GitHub credentials), else as root.
mkdir "$NEW" && chown "$OWNER" "$NEW"
if ! runuser -u "$OWNER" -- git clone --quiet --no-checkout "$ORIGIN_URL" "$NEW" 2>/dev/null; then
  rm -rf "$NEW" && mkdir "$NEW"
  git clone --quiet --no-checkout "$ORIGIN_URL" "$NEW" || clone_failed "Cloning $ORIGIN_URL failed."
fi
gitc "$NEW" cat-file -e "$SHA^{commit}" 2>/dev/null || clone_failed "$SHA is not in the remote repository."
gitc "$NEW" merge-base --is-ancestor "$SHA" origin/main || clone_failed "$SHA is not on origin/main."
gitc "$NEW" merge-base --is-ancestor "$EXPECTED_OLD_COMMIT" "$SHA" || clone_failed "$SHA does not contain the production commit."
gitc "$NEW" merge-base --is-ancestor "$EXPECTED_FE_COMMIT" "$SHA" || clone_failed "$SHA does not contain the live frontend commit $EXPECTED_FE_COMMIT."
for mf in $MIGRATION_FILES; do
  gitc "$NEW" cat-file -e "$SHA:backend/migrations/versions/$mf" || clone_failed "Migration $mf missing."
done
gitc "$NEW" cat-file -e "$SHA:backend/app/services/commerce/promotions.py" || clone_failed "Promotions missing."
gitc "$NEW" cat-file -e "$SHA:backend/app/commerce/currency_policy.py" || clone_failed "Currency policy missing."
gitc "$NEW" cat-file -e "$SHA:frontend/src/admin/pages/commerceStudio/CommerceStudioShell.jsx" || clone_failed "Commerce Studio missing."
gitc "$NEW" cat-file -e "$SHA:frontend/src/admin/pages/quotesStudio/QuotesStudioShell.jsx" || clone_failed "Quotes Studio missing."
gitc "$NEW" cat-file -e "$SHA:frontend/src/components/quotes/CollectionContents.jsx" || clone_failed "Quote collection layout missing."
gitc "$NEW" -c advice.detachedHead=false checkout --quiet --detach "$SHA"
[ "$(gitc "$NEW" rev-parse HEAD)" = "$SHA" ] && gitc "$NEW" diff --quiet HEAD || clone_failed "Checkout mismatch."
# The reviewed deployment scripts: the copy in the approved commit must match the checksums
# committed beside it, and this running script must be that same file.
( cd "$NEW/$DEPLOY_DIR" && sha256sum --quiet -c SHA256SUMS ) || clone_failed "Deployment scripts do not match SHA256SUMS."
cmp -s "${BASH_SOURCE[0]}" "$NEW/$DEPLOY_DIR/production-deploy.sh" \
  || clone_failed "This script differs from $DEPLOY_DIR/production-deploy.sh in $SHA."
echo "  $(gitc "$NEW" log -1 --format='%h %s' "$SHA") (cloned from the remote into $NEW; scripts match SHA256SUMS)"
# USD-first notice: products priced only in KES show "price coming soon" until a USD price is
# set in Commerce Studio › Currency (nothing is converted automatically).
KES_ONLY=$(db_sql "$MY_DBURL" "SELECT count(DISTINCT p.id) FROM products p JOIN product_prices k ON k.product_id = p.id AND k.currency = 'KES' AND k.kind = 'regular' AND k.is_active WHERE p.status <> 'archived' AND NOT EXISTS (SELECT 1 FROM product_prices u WHERE u.product_id = p.id AND u.currency = 'USD' AND u.kind = 'regular' AND u.is_active)")
MODE_BEFORE=$(db_sql "$MY_DBURL" "SELECT coalesce((SELECT value::text FROM site_settings WHERE key = 'payments.checkout_mode'), 'unset')")
echo "  Products priced only in KES (need a USD price after this release): ${KES_ONLY:-0}"
echo "  Checkout mode (unchanged by this release): $MODE_BEFORE"
CURRENCIES_BEFORE=$(db_sql "$MY_DBURL" "SELECT coalesce((SELECT value::text FROM site_settings WHERE key = 'payments.currencies'), 'unset')")
echo "  Payment currencies setting (unchanged by this release): $CURRENCIES_BEFORE"
public_open() { curl -fsS --max-time 20 "$SITE_URL/api/v1/shop/status" | python3 -c 'import json,sys; print(str((json.load(sys.stdin).get("data") or {}).get("open")).lower())' 2>/dev/null || echo unknown; }
OPEN_BEFORE=$(public_open)
echo "  Public checkout open for anonymous visitors: $OPEN_BEFORE"
[ "$OPEN_BEFORE" = false ] || confirm "WARNING: public checkout is not reported closed ($OPEN_BEFORE)."
confirm "Deploy $SHA to PRODUCTION ($SITE_URL)?"

# ---- 3. Backups ---------------------------------------------------------------------------
step "3. Backups"
B="$BACKUP_PARENT/tpa-studio-production-$(date +%Y%m%d-%H%M%S)"; mkdir -p "$B"; chmod 700 "$B"
( pg_env "$MY_DBURL"; pg_dump --format=custom --file="$B/db.dump" )
pg_restore --list "$B/db.dump" >/dev/null || die "The database backup is not readable."
echo "  database: $B/db.dump ($(du -h "$B/db.dump" | cut -f1)), verified readable"
mkdir -p "$B/env" "$B/units"
for f in "$OLD"/backend/.env* $(env_files "$API_UNIT") $(env_files "$WORKER_UNIT"); do
  [ -f "$f" ] && cp -a --parents "$f" "$B/env/" 2>/dev/null || true
done
(cd "$B/env" && find . -type f -exec sha256sum {} + > ../env.sha256)
for unit in "${UNITS[@]}"; do systemctl cat "$unit" > "$B/units/$unit.txt"; done
gitc "$OLD" diff > "$B/uncommitted.diff"; echo "$EXPECTED_OLD_COMMIT" > "$B/old-commit.txt"
echo "$CURRENT_RELEASE" > "$B/current-release.txt"
for key in MEDIA_ROOT PRODUCT_FILES_ROOT; do
  tar -C "$(dirname "${PATHS[$key]}")" -czf "$B/$key.tgz" "$(basename "${PATHS[$key]}")"
  tar -tzf "$B/$key.tgz" >/dev/null && echo "  $key archived and verified"
done
echo "  environment files, unit definitions, uncommitted diff and live release path saved (values not shown)"

# ---- 4. New checkout, dependencies, compile -----------------------------------------------
step "4. Preparing $NEW (old checkout and live release are not modified)"
# Untracked settings files (API .env, worker .worker.env, frontend .env*) are copied with
# their owner and mode, so every variable and secret is preserved exactly.
for f in "$OLD"/backend/.env* "$OLD"/backend/.*.env "$OLD"/backend/.flaskenv "$OLD"/frontend/.env*; do
  [ -f "$f" ] || continue
  case "$f" in *.example | */.deploy-*.env) continue ;; esac  # .deploy-*: rewritten below
  gitc "$OLD" ls-files --error-unmatch "${f#"$OLD"/}" >/dev/null 2>&1 && continue
  cp -a "$f" "$NEW/${f#"$OLD"/}"; echo "  kept ${f#"$OLD"/} (values not shown)"
done
NEW_VENV="$NEW/backend/.venv"
python3 -m venv "$NEW_VENV"
"$NEW_VENV/bin/pip" install --quiet --upgrade pip
"$NEW_VENV/bin/pip" install --quiet -r "$NEW/backend/requirements.txt"
"$NEW_VENV/bin/python" -c "import yaml, pypdf, gunicorn, flask, PIL.features as f; assert f.check('webp') and f.check('freetype2')" || die "Python dependencies incomplete (Pillow needs WebP and FreeType)."
mkdir -p "$NEW/backend/instance"
chown -R "$SVC_USER:$SVC_GROUP" "$NEW"
# The frontend is installed and compiled AS the service user, so the worker can rebuild it.
runuser -u "$SVC_USER" -- bash -c 'export npm_config_cache="$1/.npm-cache"; cd "$1/frontend" && npm ci --no-audit --no-fund --loglevel=error \
  && npm run build:client --silent && npm run build:ssr --silent && rm -rf dist .ssr' _ "$NEW" \
  || die "Frontend compile failed (nothing was switched)."
runuser -u "$SVC_USER" -- test -w "$NEW/frontend" || die "$SVC_USER cannot write $NEW/frontend."
runuser -u "$SVC_USER" -- test -w "$NEW/backend/instance" || die "$SVC_USER cannot write $NEW/backend/instance."

# Per-unit environment: the unit's own files in the same order (moved into $NEW when they
# lived in the old checkout), then a small overrides file with the new code paths, the
# production prerender API and the data paths exactly as they are today.
declare -A DROPIN ENVLIST
for unit in "${UNITS[@]}"; do
  list=()
  while read -r f; do
    [ -n "$f" ] || continue
    case "$(basename "$f")" in .deploy-*.env) continue ;; esac  # replaced by this release's own
    # (this also drops the frontend-only override's .deploy-frontend.env: FRONTEND_DIR below)
    if [[ "$f" == "$OLD"/* ]]; then
      nf="$NEW/${f#"$OLD"/}"; [ -f "$nf" ] || cp -a "$f" "$nf"; list+=("$nf")
    else list+=("$f"); fi
  done < <(env_files "$unit")
  ov="$NEW/backend/.deploy-${unit%.service}.env"
  {
    echo "# Written by production-deploy.sh for $SHA (paths and release id only, no secrets)"
    for key in MEDIA_ROOT PRODUCT_FILES_ROOT PUBLISH_RELEASES_DIR PUBLISH_CURRENT_LINK UPLOAD_TEMP_ROOT; do
      echo "$key=${PATHS[$key]}"
    done
    echo "FRONTEND_DIR=$NEW/frontend"
    echo "FRONTEND_BUILD_MANIFEST=$NEW/frontend/dist/prerender-manifest.json"
    echo "PUBLISH_API_URL=$PRERENDER_API"
    echo "TPA_RELEASE=${SHA:0:12}"   # reported by /api/v1/health
  } > "$ov"
  chown "$SVC_USER:$SVC_GROUP" "$ov"; chmod 640 "$ov"
  list+=("$ov"); ENVLIST[$unit]=$(printf '%s\n' "${list[@]}")
  ex=$(exec_line "$unit"); wd=$(unit_prop "$unit" WorkingDirectory)
  new_ex=${ex//$OLD_VENV/$NEW_VENV}; new_ex=${new_ex//$OLD/$NEW}
  bin=$(awk '{print $1}' <<< "$new_ex" | sed -E 's/^[-@:+!]+//')
  [ -x "$bin" ] || die "$unit: $bin does not exist in the new checkout."
  for word in $new_ex; do [[ "$word" != "$NEW"/* || -e "$word" ]] || die "$unit: $word is missing in the new checkout."; done
  body=$'[Service]\nWorkingDirectory='"${wd//$OLD/$NEW}"$'\nEnvironmentFile='
  for f in "${list[@]}"; do body+=$'\nEnvironmentFile='"$f"; done
  while read -r rw; do
    for p in $rw; do p=${p#-}; [[ "$p" == "$OLD"* ]] && body+=$'\n'"ReadWritePaths=-${p//$OLD/$NEW}"; done
  done < <(systemctl cat "$unit" | grep -E '^ReadWritePaths=' | cut -d= -f2- || true)
  body+=$'\nExecStart=\nExecStart='"$new_ex"
  DROPIN[$unit]=$body
  echo "  $unit → $bin  (env: $(tr '\n' ' ' <<< "${ENVLIST[$unit]}"))"
done
for dir in "$UNIT_DIR" /run/systemd/system; do
  for unit in "${UNITS[@]}"; do
    for f in "$dir/$unit.d"/*.conf; do
      [ -e "$f" ] || continue
      [[ "$(basename "$f")" < "$DROPIN_NAME" || "$(basename "$f")" == "$DROPIN_NAME" ]] || die "Override $f would sort after $DROPIN_NAME."
    done
  done
done

run_flask() { # USER ARGS…: new code, the worker's new environment, as the service user
  local user=$1; shift
  ( while read -r f; do
      set -a
      # shellcheck disable=SC1090  # discovered at run time
      . "$f"
      set +a
    done <<< "${ENVLIST[$WORKER_UNIT]}"
    export FLASK_CONFIG=${FLASK_CONFIG:-production}
    cd "$NEW/backend" && runuser -u "$user" -- "${FLASK:-$NEW_VENV/bin/flask}" --app wsgi "$@" )
}

# The image worker writes graphics into MEDIA_ROOT (private job files, and the public Media
# Library files of saved graphics): check that the service user can, with the new code.
run_flask "$SVC_USER" quotes image-worker --check >/dev/null \
  || die "$SVC_USER cannot write media storage under ${PATHS[MEDIA_ROOT]} (nothing was switched)."
echo "  media storage writable by $SVC_USER: ${PATHS[MEDIA_ROOT]}"


# ---- 5. Migration (additive) --------------------------------------------------------------
step "5. Migration $OLD_REVISION → $NEW_REVISION (promotion tables, product list columns; no data changed)"
run_flask "$SVC_USER" db upgrade
[ "$(db_sql "$MY_DBURL" 'SELECT version_num FROM alembic_version')" = "$NEW_REVISION" ] || die "Migration did not reach $NEW_REVISION; the old code is still live and compatible."
echo "  database at $NEW_REVISION"

# ---- 6. Switch services (automatic restore from here on) -------------------------------
step "6. Switching ${UNITS[*]} to $NEW"
mkdir -p "$STATE_DIR"; chmod 700 "$STATE_DIR"
# Keep the PR #27 deployment record (its rollback information) instead of overwriting it;
# a failed or rolled-back deployment puts it back.
[ ! -f "$STATE_DIR/production.state" ] || cp -a "$STATE_DIR/production.state" "$STATE_DIR/production-before-${SHA:0:7}.state"
cat > "$STATE_DIR/production.state" <<STATE
TARGET=production
OLD=$OLD
NEW=$NEW
SHA=$SHA
BACKUP=$B
UNITS="${UNITS[*]}"
DROPIN_NAME=$DROPIN_NAME
PREVIOUS_DROPIN=$PREVIOUS_DROPIN
PREVIOUS_SHA=$EXPECTED_OLD_COMMIT
API_UNIT=$API_UNIT
PORT=$PORT
SITE_DIR=$SITE_DIR
SITE_URL=$SITE_URL
PREVIOUS_RELEASE=$CURRENT_RELEASE
FE_DROPIN=$FE_DROPIN
FE=$EXPECTED_FE
STATE
chmod 600 "$STATE_DIR/production.state"
restart_units() {
  systemctl daemon-reload
  for unit in "${UNITS[@]}"; do
    if [ "$(unit_prop "$unit" Type)" != oneshot ] && systemctl is-enabled --quiet "$unit"; then systemctl restart "$unit"; fi
  done
}
REVERTING=0
revert() {
  # In a subshell or command substitution: just fail, the main shell restores.
  [ "$BASH_SUBSHELL" -eq 0 ] || exit 1
  [ "$REVERTING" -eq 0 ] || exit 1
  REVERTING=1; trap - ERR; set +e
  echo; echo "!!! $1"
  echo "!!! Restoring the previous backend ($OLD), worker frontend ($EXPECTED_FE) and release ($CURRENT_RELEASE)."
  for unit in "${UNITS[@]}"; do rm -f "$UNIT_DIR/$unit.d/$DROPIN_NAME"; done
  restart_units
  if [ "$(readlink -f "$SITE_DIR/current")" != "$CURRENT_RELEASE" ]; then
    ln -sfn "$CURRENT_RELEASE" "$SITE_DIR/.current.revert" && mv -T "$SITE_DIR/.current.revert" "$SITE_DIR/current"
  fi
  for _ in $(seq 1 30); do [ "$(http_code "$PRERENDER_API/health")" = 200 ] && break; sleep "$CHECK_SLEEP"; done
  echo "  API health after restore: $(http_code "$PRERENDER_API/health"); current → $(readlink -f "$SITE_DIR/current")"
  for unit in "${UNITS[@]}"; do
    echo "  $unit: $(systemctl is-active "$unit") from $(unit_prop "$unit" WorkingDirectory) (override $PREVIOUS_DROPIN kept)"
  done
  echo "  The database stays at $NEW_REVISION (additive; the old code ignores the new tables)."
  if [ -f "$STATE_DIR/production-before-${SHA:0:7}.state" ]; then  # the record matches what runs
    mv "$STATE_DIR/production.state" "$STATE_DIR/production-failed-${SHA:0:7}.state"
    cp -a "$STATE_DIR/production-before-${SHA:0:7}.state" "$STATE_DIR/production.state"
  fi
  die "Deployment failed and was rolled back: $1. Backups: $B. New checkout kept: $NEW."
}
trap 'revert "unexpected error on line $LINENO"' ERR
for unit in "${UNITS[@]}"; do
  mkdir -p "$UNIT_DIR/$unit.d"
  printf '%s\n' "${DROPIN[$unit]}" > "$UNIT_DIR/$unit.d/$DROPIN_NAME"
done
restart_units
for unit in "${UNITS[@]}"; do
  [[ "$(unit_prop "$unit" WorkingDirectory)" != "$OLD"* ]] || revert "$unit still uses the old working directory"
  [[ "$(exec_line "$unit")" != *"$OLD/"* && "$(exec_line "$unit")" != *"$OLD_VENV"* ]] || revert "$unit still starts the old code"
  [ "$(env_files "$unit" | tail -1)" = "$NEW/backend/.deploy-${unit%.service}.env" ] || revert "$unit environment override not effective"
done
for unit in "$API_UNIT" "$WORKER_UNIT"; do sleep "$CHECK_SLEEP"; systemctl is-active --quiet "$unit" || revert "$unit is not running"; done
ok=0; for _ in $(seq 1 30); do [ "$(http_code "$PRERENDER_API/health")" = 200 ] && { ok=1; break; }; sleep "$CHECK_SLEEP"; done
[ "$ok" -eq 1 ] || revert "the new API did not become healthy"
release=$(curl -fsS --max-time 20 "$PRERENDER_API/health" | python3 -c 'import json,sys; print((json.load(sys.stdin).get("data") or {}).get("release",""))' || true)
[ "$release" = "${SHA:0:12}" ] || revert "/health reports release '$release', expected ${SHA:0:12}"
for probe in admin/imports/kinds admin/quotes-studio/overview admin/promotions admin/commerce/currency-migration; do
  code=$(http_code "$PRERENDER_API/$probe")
  [[ "$code" == 401 || "$code" == 403 ]] || revert "new API endpoint /$probe missing or open (HTTP $code)"
done
[ "$(http_code "$PRERENDER_API/learning-paths")" = 200 ] || revert "public learning paths API not answering"
curl -fsS --max-time 20 "$PRERENDER_API/shop/status" | grep -q '"unavailable_currencies"' \
  || revert "the shop status API does not report currency availability (new code not serving?)"
[ "$(http_code "$PRERENDER_API/quote-library/home/quotes")" = 200 ] || revert "public quote library API not answering"
[ "$(http_code "$PRERENDER_API/quote-library/daily")" = 200 ] || revert "daily inspiration API not answering"
echo "  API healthy on the new code (release ${SHA:0:12}); Commerce and Quotes Studio endpoints present"
[ "$(realpath -m "$(unit_value FRONTEND_DIR "$WORKER_UNIT" "$NEW")")" = "$NEW/frontend" ] \
  || revert "the publishing worker does not build the new frontend"
alive=0
for _ in $(seq 1 30); do
  systemctl is-active --quiet "$IMG_UNIT" || revert "$IMG_UNIT stopped (see: journalctl -u $IMG_UNIT)"
  # Alive, and it is THIS release's worker (not a stale heartbeat).
  run_flask "$SVC_USER" quotes image-worker-status 2>/dev/null | tail -1 | python3 -c \
    'import json,sys; d=json.load(sys.stdin); sys.exit(0 if d["alive"] and d["release"] == sys.argv[1] else 1)' \
    "${SHA:0:12}" && { alive=1; break; }
  sleep "$CHECK_SLEEP"
done
[ "$alive" -eq 1 ] || revert "$IMG_UNIT runs but never reported a heartbeat from ${SHA:0:12}"
echo "  $IMG_UNIT running the new code (heartbeat with release ${SHA:0:12})"

# ---- 7. Frontend: build + prerender against the production API, atomic release ---------
step "7. Building and releasing the frontend (production API $PRERENDER_API)"
JOB=$(run_flask "$SVC_USER" publish request --reason commerce_studio_deploy | sed -nE 's/.*job ([0-9]+).*/\1/p')
[ -n "$JOB" ] || revert "could not queue a site build"
status=""
for _ in $(seq 1 150); do  # the running worker (new code) normally takes it; up to ~25 min
  systemctl is-active --quiet "$WORKER_UNIT" || run_flask "$SVC_USER" publish worker --once --no-scheduler >/dev/null || true
  status=$(run_flask "$SVC_USER" publish status | awk -v j="#$JOB" '$1 == j {print $2}')
  case "$status" in succeeded | failed | cancelled) break ;; esac
  sleep "$((CHECK_SLEEP * 5))"
done
[ "$status" = succeeded ] || revert "site build job $JOB ended as '${status:-timeout}'"
NEW_RELEASE=$(readlink -f "$SITE_DIR/current")
[[ "$NEW_RELEASE" != "$CURRENT_RELEASE" && "$NEW_RELEASE" == "$(realpath -m "$SITE_DIR/releases")"/* ]] || revert "current was not switched to a new release"
echo "NEW_RELEASE=$NEW_RELEASE" >> "$STATE_DIR/production.state"
echo "  released $NEW_RELEASE (job $JOB)"

# ---- 8. Public verification ------------------------------------------------------------
step "8. Verifying $SITE_URL"
bad=$(find "$NEW_RELEASE" \( -type d ! -perm 755 \) -o \( -type f ! -perm 644 \) | head -3)
[ -z "$bad" ] || revert "release permissions are not 755/644 ($bad)"
NEW_ASSET=$(release_asset "$NEW_RELEASE"); [ -n "$NEW_ASSET" ] || revert "new release has no script"
grep -rqs "Commerce Studio" "$NEW_RELEASE/assets" || revert "new release lacks Commerce Studio"
grep -rqs "Quotes Studio" "$NEW_RELEASE/assets" || revert "new release lacks the Quotes Studio"
grep -rqs "collection-newsletter" "$NEW_RELEASE/assets" || revert "new release lacks the quote collection layout"
[ -f "$NEW_RELEASE/learning-paths/index.html" ] || revert "the /learning-paths page was not prerendered"
[ -f "$NEW_RELEASE/shop/index.html" ] || revert "the /shop page was not prerendered"
[ -f "$NEW_RELEASE/quotes/index.html" ] || revert "the /quotes page was not prerendered"
[ -f "$NEW_RELEASE/affirmations/index.html" ] || revert "the /affirmations page was not prerendered"
seo_diff "$CURRENT_RELEASE" "$NEW_RELEASE" || revert "SEO head tags, sitemap or robots.txt changed"
check_public "$SITE_URL" "$NEW_ASSET" || revert "$PROBLEM"
[ "$(db_sql "$MY_DBURL" "SELECT coalesce((SELECT value::text FROM site_settings WHERE key = 'payments.checkout_mode'), 'unset')")" = "$MODE_BEFORE" ] \
  || revert "the checkout mode changed during the deployment"
[ "$(db_sql "$MY_DBURL" "SELECT coalesce((SELECT value::text FROM site_settings WHERE key = 'payments.currencies'), 'unset')")" = "$CURRENCIES_BEFORE" ] \
  || revert "the payment currencies setting changed during the deployment"
[ "$(public_open)" = "$OPEN_BEFORE" ] || revert "public checkout availability changed during the deployment"
echo "  checkout mode, payment currencies and public checkout ($OPEN_BEFORE) unchanged"
for path in /learning-paths /affirmations; do
  [ "$(http_code -L "$SITE_URL$path")" = 200 ] || revert "$path is not served"
done
for probe in /api/v1/admin/imports/kinds /api/v1/admin/quotes-studio/overview /api/v1/admin/promotions /api/v1/admin/commerce/currency-migration /api/v1/admin/commerce/funnel /api/v1/account/library /api/v1/account/quotes/saved; do
  code=$(http_code "$SITE_URL$probe")
  printf '  %-36s %s (anonymous: must be 401/403)\n' "$probe" "$code"
  [[ "$code" == 401 || "$code" == 403 ]] || revert "$probe answered HTTP $code to an anonymous visitor"
done
trap - ERR
for unit in "${UNITS[@]}"; do printf '  %-36s %s\n' "$unit" "$(systemctl is-active "$unit")"; done
systemctl is-active --quiet "$IMG_UNIT" || revert "$IMG_UNIT stopped during the deployment"
step "SUCCESS: production runs $SHA from $NEW and serves $NEW_RELEASE"
echo "Previous backend kept: $OLD. Previous release kept: $CURRENT_RELEASE. Backups: $B"
echo "Rollback (code + release only): TARGET=production bash $NEW/$DEPLOY_DIR/rollback-commerce-studio.sh"
