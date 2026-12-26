#!/usr/bin/env bash
# =========================================================================================
# TPA quote collection layout + responsive header (PR #28) — FRONTEND-ONLY production
# deployment. Run as root on the VPS. Not run by Claude.
#
#   APPROVED_SHA=<merged main commit> CONFIRM=yes bash production-deploy.sh
#
# Baseline: production runs b2d01ac (PR #27) from /var/www/tpa-production-quotes-b2d01ac,
# recorded in /etc/tpa-studio/production.state. This release changes only frontend/ (the
# script checks that the commit differs from b2d01ac in frontend/ and this folder only).
#
# What it changes:
#   * a NEW frontend checkout /var/www/tpa-production-frontend-<sha7> (cloned from the
#     production checkout's own origin, pinned to APPROVED_SHA, scripts checked against
#     SHA256SUMS), dependencies installed and compiled as the service user;
#   * ONE systemd drop-in for the publishing worker only, whose name sorts after every
#     existing one, adding an environment file that points FRONTEND_DIR (and the build
#     output paths) at the new checkout, so every later CMS publish also builds the new
#     frontend; the worker is restarted;
#   * one site build + prerender against the production API, released by the existing
#     publishing pipeline (copy to releases/<id>, atomic rename of current).
# What it does NOT touch: the API service, its code, virtualenv or environment; the
# database (no migration, no dump restore); the quote image worker; media, product files,
# payments, memberships, analytics, privacy, advertising and staging. Old checkout and
# previous release are kept. ANY failure after the switch removes the drop-in, restarts
# the worker and points current back at the previous release automatically.
# SEO safety: before the switch is kept, the <head> (title, meta, canonical, JSON-LD) of
# every page present in both releases, sitemap.xml and robots.txt must be identical.
# Credentials are never printed.
# =========================================================================================
set -Eeuo pipefail
umask 022
export LC_ALL=C

# ---- Verified production facts (live after the PR #27 deployment, 2026-12-26) ----------
API_UNIT=tpa-production-api.service
WORKER_UNIT=tpa-publish-worker.service
IMG_UNIT=tpa-production-quote-images.service
EXPECTED_BACKEND=/var/www/tpa-production-quotes-b2d01ac
EXPECTED_BACKEND_COMMIT=b2d01ac32482badb6c4366dd03ec3c21e76466ff
EXPECTED_SVC_USER=tpa-staging
PRERENDER_API=http://127.0.0.1:8101/api/v1
SITE_DIR=/var/www/tpa-production-site
NEW_PARENT=/var/www
NEW_PREFIX=tpa-production-frontend
DEPLOY_DIR=deploy/quote-collection-layout
DROPIN_SUFFIX=-quote-collection-frontend.conf
MARK="# Frontend-only release: written by $DEPLOY_DIR/production-deploy.sh"
RELEASE_MARKER=collection-newsletter      # a string only the new frontend bundle contains
APPROVED_SHA=${APPROVED_SHA:-}
STATE_DIR=${STATE_DIR:-/etc/tpa-studio}
UNIT_DIR=${UNIT_DIR:-/etc/systemd/system}
BACKUP_PARENT=${BACKUP_PARENT:-/var/backups}
CHECK_SLEEP=${CHECK_SLEEP:-2}

die() { echo; echo "STOP: $*" >&2; exit 1; }
step() { echo; echo "=== $*"; }
confirm() {
  [ "${CONFIRM:-}" = "yes" ] && { echo "  (confirmed by CONFIRM=yes) $1"; return 0; }
  local answer; read -r -p "$1 Type YES to continue: " answer </dev/tty
  [ "$answer" = "YES" ] || die "Cancelled by operator. Nothing after this point was changed."
}
trap '[ "$BASH_SUBSHELL" -ne 0 ] || echo "STOP: failed on line $LINENO before the switch; the live site and services are unchanged." >&2' ERR
[ "$(id -u)" -eq 0 ] || die "Run as root (sudo -i)."
[[ "$APPROVED_SHA" =~ ^[0-9a-f]{40}$ ]] || die "Set APPROVED_SHA to the full 40-character merged commit."
for tool in git python3 npm node curl sha256sum systemctl runuser realpath cmp; do
  command -v "$tool" >/dev/null || die "Missing tool: $tool"
done

# Trust exactly the checkouts involved, per command — never a global safe.directory.
gitc() { local d=$1; shift; git -c safe.directory="$d" -c safe.directory="$d/.git" -C "$d" "$@"; }
repo_root() {
  local d; d=$(realpath -m "$1")
  while [ "$d" != "/" ]; do [ -e "$d/.git" ] && { echo "$d"; return 0; }; d=$(dirname "$d"); done
  return 1
}
unit_prop() { systemctl show -p "$2" --value "$1" 2>/dev/null || true; }
unit_user() { local u; u=$(unit_prop "$1" User); echo "${u:-root}"; }
unit_group() { local g; g=$(unit_prop "$1" Group); [ -n "$g" ] && echo "$g" || id -gn "$(unit_user "$1")"; }
exec_line() { systemctl cat "$1" 2>/dev/null | grep -E '^ExecStart=.' | tail -1 | cut -d= -f2- || true; }
env_files() { unit_prop "$1" EnvironmentFiles | grep -oE '[^ ]+ \(ignore_errors=(yes|no)\)' | awk '{print $1}' | sed 's/^-//' || true; }
env_value() {
  [ -f "$2" ] || return 0
  { grep -E "^[[:space:]]*(export[[:space:]]+)?$1=" "$2" || true; } | tail -1 | cut -d= -f2- \
    | sed -E -e 's/^[[:space:]]+//' -e 's/[[:space:]]+$//' -e "s/^\"(.*)\"$/\1/" -e "s/^'(.*)'$/\1/"
}
unit_value() { # KEY UNIT CHECKOUT: systemd files (later wins), else backend/.env, else default
  local v="" f x
  while read -r f; do x=$(env_value "$1" "$f"); [ -z "$x" ] || v=$x; done < <(env_files "$2")
  [ -n "$v" ] || v=$(env_value "$1" "$3/backend/.env")
  if [ -z "$v" ]; then
    case "$1" in
      FRONTEND_DIR) v="$3/frontend" ;;
      PUBLISH_RELEASES_DIR) v="$3/backend/instance/site/releases" ;;
      PUBLISH_CURRENT_LINK) v="$3/backend/instance/site/current" ;;
    esac
  fi
  echo "$v"
}
dropins() {
  for dir in "$UNIT_DIR" /run/systemd/system /usr/lib/systemd/system /lib/systemd/system; do
    for f in "$dir/$1.d"/*.conf; do [ -e "$f" ] && basename "$f"; done
  done | sort -u
}
http_code() { local c; c=$(curl -s -o /dev/null -w '%{http_code}' --max-time 20 "$@" || true); echo "${c:-000}"; }
exposed() {
  local tmp code; tmp=$(mktemp)
  code=$(curl -s -o "$tmp" -w '%{http_code}' --max-time 20 "$1" || true)
  if [ "$code" = "200" ] && ! grep -qi '<html' < <(head -c 2048 "$tmp"); then rm -f "$tmp"; return 0; fi
  rm -f "$tmp"; return 1
}
health_release() { curl -fsS --max-time 20 "$PRERENDER_API/health" | python3 -c 'import json,sys; print((json.load(sys.stdin).get("data") or {}).get("release",""))' 2>/dev/null || true; }
ROUTES=(/ /articles /quotes /affirmations /courses /shop /sitemap.xml /robots.txt /api/v1/health)
PROTECTED=(/redirects.json /prerender-manifest.json /.env /backend/.env /backend/.worker.env /frontend/.env /.git/HEAD)
check_public() { # SITE_URL ASSET -> 1 on the first problem (in $PROBLEM)
  PROBLEM=""
  local body path code
  body=$(curl -fsS --max-time 20 "$1/" || true)
  [[ "$body" == *"$2"* ]] || { PROBLEM="$1/ is not serving the expected release ($2 missing)"; return 1; }
  for path in "${ROUTES[@]}"; do
    code=$(http_code -L "$1$path"); printf '  %-28s %s\n' "$path" "$code"
    [ "$code" = 200 ] || { PROBLEM="$path answered HTTP $code"; return 1; }
  done
  for path in "${PROTECTED[@]}"; do
    ! exposed "$1$path" || { PROBLEM="$path is publicly readable"; return 1; }
  done
  for path in /api/v1/admin/articles /api/v1/admin/quotes-studio/overview /api/v1/account/quotes/saved; do
    code=$(http_code "$1$path")
    [[ "$code" == 401 || "$code" == 403 ]] || { PROBLEM="anonymous $path answered HTTP $code"; return 1; }
  done
  echo "  protected files not readable; admin and account APIs refuse anonymous visitors"
}
release_asset() { grep -oE '/assets/[A-Za-z0-9_.-]+\.js' "$1/index.html" | head -1; }
# SEO guard: identical <head> SEO tags on every page in both releases, sitemap and robots.
seo_diff() { # OLD_RELEASE NEW_RELEASE -> prints differences, exit 1 if any
  python3 - "$1" "$2" <<'PY'
import pathlib, re, sys
old, new = map(pathlib.Path, sys.argv[1:3])
tag = re.compile(r'<title>.*?</title>|<meta\s[^>]*>|<link\s[^>]*\brel="(?:canonical|alternate|prev|next)"[^>]*>', re.S)
ld = re.compile(r'<script\s[^>]*type="application/ld\+json"[^>]*>.*?</script>', re.S)  # anywhere
build = re.compile(r'<meta\s+name="tpa-build"')  # the build id, expected to change
def head(p):
    doc = p.read_text(encoding="utf-8", errors="replace")
    return [m for m in tag.findall(doc.split("</head>")[0]) if not build.match(m)] + ld.findall(doc)
bad, pages = [], 0
for f in sorted(old.rglob("index.html")):
    g = new / f.relative_to(old)
    if not g.is_file():
        bad.append(f"missing in new release: /{f.parent.relative_to(old)}"); continue
    pages += 1
    if head(f) != head(g):
        bad.append(f"head differs: /{f.parent.relative_to(old)}")
for name in ("sitemap.xml", "robots.txt"):
    a, b = old / name, new / name
    if a.is_file() and (not b.is_file() or a.read_bytes() != b.read_bytes()):
        bad.append(f"{name} differs")
print(f"  compared SEO head tags of {pages} pages, sitemap.xml and robots.txt")
for line in bad[:15]: print("  " + line)
sys.exit(1 if bad else 0)
PY
}

# ---- 1. Production environment (read-only) --------------------------------------------
step "1. Verifying the production environment"
for u in "$API_UNIT" "$WORKER_UNIT" "$IMG_UNIT"; do
  systemctl cat "$u" >/dev/null 2>&1 || die "$u not found."
  systemctl is-active --quiet "$u" || die "$u is not active."
done
BACKEND=$(repo_root "$(unit_prop "$API_UNIT" WorkingDirectory)") || die "$API_UNIT does not run from a git checkout."
[ "$BACKEND" = "$EXPECTED_BACKEND" ] || die "$API_UNIT runs from $BACKEND, expected $EXPECTED_BACKEND."
[ "$(repo_root "$(unit_prop "$WORKER_UNIT" WorkingDirectory)" || true)" = "$BACKEND" ] || die "$WORKER_UNIT does not run from $BACKEND."
[ "$(gitc "$BACKEND" rev-parse HEAD)" = "$EXPECTED_BACKEND_COMMIT" ] || die "$BACKEND is not at $EXPECTED_BACKEND_COMMIT."
[ "$(health_release)" = "${EXPECTED_BACKEND_COMMIT:0:12}" ] || die "/health does not report ${EXPECTED_BACKEND_COMMIT:0:12}."
SVC_USER=$(unit_user "$WORKER_UNIT"); SVC_GROUP=$(unit_group "$WORKER_UNIT")
[ "$SVC_USER" = "$EXPECTED_SVC_USER" ] || die "$WORKER_UNIT does not run as $EXPECTED_SVC_USER."
PSTATE="$STATE_DIR/production.state"
[ -f "$PSTATE" ] || die "No deployment record at $PSTATE."
pval() { { grep -E "^$1=" "$PSTATE" || true; } | tail -1 | cut -d= -f2- | sed -E 's/^"(.*)"$/\1/'; }
[ "$(pval NEW)" = "$BACKEND" ] && [ "$(pval SHA)" = "$EXPECTED_BACKEND_COMMIT" ] || die "$PSTATE does not describe $BACKEND @ $EXPECTED_BACKEND_COMMIT."
FSTATE="$STATE_DIR/production-frontend.state"
[ ! -f "$FSTATE" ] || die "$FSTATE exists: a frontend-only release is already deployed (roll it back first)."
for name in $(dropins "$WORKER_UNIT"); do
  ! grep -qsF "$MARK" "$UNIT_DIR/$WORKER_UNIT.d/$name" || die "$WORKER_UNIT already has a drop-in from this script ($name)."
done
CUR_FE=$(realpath -m "$(unit_value FRONTEND_DIR "$WORKER_UNIT" "$BACKEND")")
[ "$CUR_FE" = "$BACKEND/frontend" ] || die "The worker builds from $CUR_FE, expected $BACKEND/frontend."
[ "$(realpath -ms "$(unit_value PUBLISH_CURRENT_LINK "$WORKER_UNIT" "$BACKEND")")" = "$(realpath -ms "$SITE_DIR/current")" ] || die "PUBLISH_CURRENT_LINK is not $SITE_DIR/current."
[ "$(realpath -m "$(unit_value PUBLISH_RELEASES_DIR "$WORKER_UNIT" "$BACKEND")")" = "$(realpath -m "$SITE_DIR/releases")" ] || die "PUBLISH_RELEASES_DIR is not $SITE_DIR/releases."
CURRENT_RELEASE=$(readlink -f "$SITE_DIR/current" || true)
[[ "$CURRENT_RELEASE" == "$(realpath -m "$SITE_DIR/releases")"/* && -f "$CURRENT_RELEASE/index.html" ]] || die "$SITE_DIR/current is not a release."
[ -z "${EXPECTED_RELEASE:-}" ] || [ "$CURRENT_RELEASE" = "$(realpath -m "$EXPECTED_RELEASE")" ] \
  || die "The live release is $CURRENT_RELEASE, not EXPECTED_RELEASE=$EXPECTED_RELEASE."
! grep -rqs "$RELEASE_MARKER" "$CURRENT_RELEASE/assets" || die "The live release already contains the new frontend."
API_BIN=$(awk '{print $1}' <<< "$(exec_line "$API_UNIT")" | sed -E 's/^[-@:+!]+//')
VENV=$(dirname "$(dirname "$API_BIN")")
[ -x "$VENV/bin/flask" ] || die "Could not find the production virtualenv ($VENV)."
SITE_URL=$(unit_value SITE_URL "$API_UNIT" "$BACKEND"); SITE_URL=${SITE_URL%/}
[ -n "$SITE_URL" ] || die "SITE_URL is not set."
FREE_MB=$(df -Pm "$NEW_PARENT" | awk 'NR==2 {print $4}')
[ "${FREE_MB:-0}" -gt 2048 ] || die "Less than 2 GB free in $NEW_PARENT."
IMG_BEFORE=$(unit_prop "$IMG_UNIT" ExecMainStartTimestamp)
API_BEFORE=$(unit_prop "$API_UNIT" ExecMainStartTimestamp)
OLD_ASSET=$(release_asset "$CURRENT_RELEASE")
printf '  %-18s %s\n' "Backend:" "$BACKEND @ ${EXPECTED_BACKEND_COMMIT:0:7} (API, worker and image worker active; not changed)" \
  "Worker builds:" "$CUR_FE as $SVC_USER" "Live release:" "$CURRENT_RELEASE" "Site:" "$SITE_URL" "Free space:" "${FREE_MB} MB"
check_public "$SITE_URL" "$OLD_ASSET" || die "Pre-check of the live site failed: $PROBLEM (nothing was changed)."

# ---- 2. Approved commit ---------------------------------------------------------------
step "2. Cloning and verifying the approved commit $APPROVED_SHA"
SHA=$APPROVED_SHA
FE="$NEW_PARENT/$NEW_PREFIX-${SHA:0:7}"
[ ! -e "$FE" ] || die "$FE already exists. Remove it (it is not live) and run again."
ORIGIN_URL=$(gitc "$BACKEND" remote get-url origin)
OWNER=$(stat -c %U "$BACKEND")
clone_failed() { rm -rf "$FE"; die "$1 (the new checkout was removed; nothing else changed)"; }
mkdir "$FE" && chown "$OWNER" "$FE"
if ! runuser -u "$OWNER" -- git clone --quiet --no-checkout "$ORIGIN_URL" "$FE" 2>/dev/null; then
  rm -rf "$FE" && mkdir "$FE"
  git clone --quiet --no-checkout "$ORIGIN_URL" "$FE" || clone_failed "Cloning the production origin failed."
fi
gitc "$FE" cat-file -e "$SHA^{commit}" 2>/dev/null || clone_failed "$SHA is not in the remote repository."
gitc "$FE" merge-base --is-ancestor "$SHA" origin/main || clone_failed "$SHA is not on origin/main."
gitc "$FE" merge-base --is-ancestor "$EXPECTED_BACKEND_COMMIT" "$SHA" || clone_failed "$SHA does not contain the production commit."
OUTSIDE=$(gitc "$FE" diff --name-only "$EXPECTED_BACKEND_COMMIT" "$SHA" | grep -vE "^(frontend/|$DEPLOY_DIR/)" || true)
[ -z "$OUTSIDE" ] || clone_failed "$SHA changes files outside frontend/ and $DEPLOY_DIR/: $(head -3 <<< "$OUTSIDE" | tr '\n' ' ')"
if gitc "$FE" diff --name-only "$EXPECTED_BACKEND_COMMIT" "$SHA" | grep -qE '^frontend/(package\.json|package-lock\.json)$'; then
  clone_failed "$SHA changes frontend dependencies; this script expects none."
fi
gitc "$FE" -c advice.detachedHead=false checkout --quiet --detach "$SHA"
[ "$(gitc "$FE" rev-parse HEAD)" = "$SHA" ] && gitc "$FE" diff --quiet HEAD || clone_failed "Checkout mismatch."
( cd "$FE/$DEPLOY_DIR" && sha256sum --quiet -c SHA256SUMS ) || clone_failed "Deployment scripts do not match SHA256SUMS."
cmp -s "${BASH_SOURCE[0]}" "$FE/$DEPLOY_DIR/production-deploy.sh" || clone_failed "This script differs from $DEPLOY_DIR/production-deploy.sh in $SHA."
echo "  $(gitc "$FE" log -1 --format='%h %s' "$SHA"); only frontend/ and $DEPLOY_DIR/ differ from ${EXPECTED_BACKEND_COMMIT:0:7}"
confirm "Release the new frontend ($SHA) on PRODUCTION ($SITE_URL)? The backend is not changed."

# ---- 3. Records -----------------------------------------------------------------------
step "3. Recording the current state"
B="$BACKUP_PARENT/tpa-frontend-production-$(date +%Y%m%d-%H%M%S)"; mkdir -p "$B"; chmod 700 "$B"
systemctl cat "$WORKER_UNIT" > "$B/$WORKER_UNIT.txt"
echo "$CURRENT_RELEASE" > "$B/current-release.txt"
cp -a "$PSTATE" "$B/"
echo "  worker unit definition and live release path saved in $B (no database change, so no dump)"

# ---- 4. Prepare the frontend checkout -------------------------------------------------
step "4. Preparing $FE (the live checkout and release are not modified)"
for f in "$BACKEND"/frontend/.env*; do
  [ -f "$f" ] || continue
  case "$f" in *.example) continue ;; esac
  gitc "$BACKEND" ls-files --error-unmatch "${f#"$BACKEND"/}" >/dev/null 2>&1 && continue
  cp -a "$f" "$FE/${f#"$BACKEND"/}"; echo "  kept ${f#"$BACKEND"/} (values not shown)"
done
chown -R "$SVC_USER:$SVC_GROUP" "$FE"
runuser -u "$SVC_USER" -- bash -c 'export npm_config_cache="$1/.npm-cache"; cd "$1/frontend" && npm ci --no-audit --no-fund --loglevel=error \
  && npm run build:client --silent && npm run build:ssr --silent && rm -rf dist .ssr' _ "$FE" \
  || die "Frontend install or compile failed (nothing was switched)."
runuser -u "$SVC_USER" -- test -w "$FE/frontend" || die "$SVC_USER cannot write $FE/frontend."
ENVF="$FE/.deploy-frontend.env"
{
  echo "# Written by $DEPLOY_DIR/production-deploy.sh for $SHA (paths only, no secrets)"
  echo "FRONTEND_DIR=$FE/frontend"
  echo "FRONTEND_BUILD_MANIFEST=$FE/frontend/dist/prerender-manifest.json"
  echo "PUBLISH_DIST_DIR=$FE/frontend/dist"
} > "$ENVF"
chown "$SVC_USER:$SVC_GROUP" "$ENVF"; chmod 640 "$ENVF"
longest=0
while read -r name; do run=${name%%[!z]*}; [ "${#run}" -le "$longest" ] || longest=${#run}; done < <(dropins "$WORKER_UNIT")
DROPIN_NAME="$(printf 'z%.0s' $(seq 1 $((longest + 1))))$DROPIN_SUFFIX"
[ "${#DROPIN_NAME}" -le 200 ] || die "Override names are too long to sort after."
while read -r name; do [[ "$name" < "$DROPIN_NAME" ]] || die "'$name' would not sort before '$DROPIN_NAME'."; done < <(dropins "$WORKER_UNIT")
DROPIN_BODY="$MARK for $SHA
[Service]
EnvironmentFile=$ENVF
ReadWritePaths=-$FE/frontend"
echo "  worker override: $DROPIN_NAME (adds $ENVF; sorts after every existing override)"

run_flask() { # ARGS…: production code, the worker's current environment, as the service user
  ( while read -r f; do [ -n "$f" ] || continue; set -a
      # shellcheck disable=SC1090
      . "$f"; set +a
    done < <(env_files "$WORKER_UNIT")
    export FLASK_CONFIG=${FLASK_CONFIG:-production}
    cd "$BACKEND/backend" && runuser -u "$SVC_USER" -- "$VENV/bin/flask" --app wsgi "$@" )
}

# ---- 5. Switch the publishing worker (automatic restore from here on) ------------------
step "5. Pointing the publishing worker at the new frontend"
mkdir -p "$STATE_DIR"; chmod 700 "$STATE_DIR"
cat > "$FSTATE" <<STATE
SHA=$SHA
FE=$FE
BACKEND=$BACKEND
VENV=$VENV
SVC_USER=$SVC_USER
WORKER_UNIT=$WORKER_UNIT
DROPIN_NAME=$DROPIN_NAME
SITE_DIR=$SITE_DIR
SITE_URL=$SITE_URL
PREVIOUS_RELEASE=$CURRENT_RELEASE
BACKUP=$B
STATE
chmod 600 "$FSTATE"
REVERTING=0
revert() {
  [ "$BASH_SUBSHELL" -eq 0 ] || exit 1
  [ "$REVERTING" -eq 0 ] || exit 1
  REVERTING=1; trap - ERR; set +e
  echo; echo "!!! $1"; echo "!!! Restoring the previous worker settings and release $CURRENT_RELEASE."
  rm -f "$UNIT_DIR/$WORKER_UNIT.d/$DROPIN_NAME"
  systemctl daemon-reload; systemctl restart "$WORKER_UNIT"
  if [ "$(readlink -f "$SITE_DIR/current")" != "$CURRENT_RELEASE" ]; then
    ln -sfn "$CURRENT_RELEASE" "$SITE_DIR/.current.revert" && mv -T "$SITE_DIR/.current.revert" "$SITE_DIR/current"
  fi
  echo "  current → $(readlink -f "$SITE_DIR/current"); worker $(systemctl is-active "$WORKER_UNIT"), building from $(unit_value FRONTEND_DIR "$WORKER_UNIT" "$BACKEND")"
  mv "$FSTATE" "$STATE_DIR/production-frontend-failed-${SHA:0:7}.state"
  die "Deployment failed and was rolled back: $1. The backend was never changed. New checkout kept: $FE."
}
trap 'revert "unexpected error on line $LINENO"' ERR
mkdir -p "$UNIT_DIR/$WORKER_UNIT.d"
printf '%s\n' "$DROPIN_BODY" > "$UNIT_DIR/$WORKER_UNIT.d/$DROPIN_NAME"; chmod 644 "$UNIT_DIR/$WORKER_UNIT.d/$DROPIN_NAME"
systemctl daemon-reload
systemctl restart "$WORKER_UNIT"
[ "$(env_files "$WORKER_UNIT" | tail -1)" = "$ENVF" ] || revert "the worker override is not effective"
[ "$(realpath -m "$(unit_value FRONTEND_DIR "$WORKER_UNIT" "$BACKEND")")" = "$FE/frontend" ] || revert "the worker does not build from $FE/frontend"
sleep "$CHECK_SLEEP"; systemctl is-active --quiet "$WORKER_UNIT" || revert "$WORKER_UNIT is not running"
echo "  $WORKER_UNIT restarted; builds from $FE/frontend"

# ---- 6. Build + prerender + atomic release (existing publishing pipeline) --------------
step "6. Building and releasing the site (production API $PRERENDER_API)"
JOB=$(run_flask publish request --reason frontend_deploy | sed -nE 's/.*job ([0-9]+).*/\1/p')
[ -n "$JOB" ] || revert "could not queue a site build"
status=""
for _ in $(seq 1 150); do  # up to ~25 minutes
  systemctl is-active --quiet "$WORKER_UNIT" || revert "$WORKER_UNIT stopped during the build"
  status=$(run_flask publish status | awk -v j="#$JOB" '$1 == j {print $2}')
  case "$status" in succeeded | failed | cancelled) break ;; esac
  sleep "$((CHECK_SLEEP * 5))"
done
[ "$status" = succeeded ] || revert "site build job $JOB ended as '${status:-timeout}'"
NEW_RELEASE=$(readlink -f "$SITE_DIR/current")
[[ "$NEW_RELEASE" != "$CURRENT_RELEASE" && "$NEW_RELEASE" == "$(realpath -m "$SITE_DIR/releases")"/* ]] || revert "current was not switched to a new release"
echo "NEW_RELEASE=$NEW_RELEASE" >> "$FSTATE"
echo "  released $NEW_RELEASE (job $JOB)"

# ---- 7. Verification -------------------------------------------------------------------
step "7. Verifying the release and $SITE_URL"
grep -rqs "$RELEASE_MARKER" "$NEW_RELEASE/assets" || revert "the new release was not built from the new frontend"
bad=$(find "$NEW_RELEASE" \( -type d ! -perm 755 \) -o \( -type f ! -perm 644 \) | head -3)
[ -z "$bad" ] || revert "release permissions are not 755/644 ($bad)"
for f in index.html 404.html sitemap.xml quotes/index.html affirmations/index.html; do
  [ -f "$NEW_RELEASE/$f" ] || revert "$f is missing from the new release"
done
seo_diff "$CURRENT_RELEASE" "$NEW_RELEASE" || revert "SEO head tags, sitemap or robots.txt changed"
check_public "$SITE_URL" "$(release_asset "$NEW_RELEASE")" || revert "$PROBLEM"
[ "$(health_release)" = "${EXPECTED_BACKEND_COMMIT:0:12}" ] || revert "/health no longer reports ${EXPECTED_BACKEND_COMMIT:0:12}"
[ "$(unit_prop "$API_UNIT" ExecMainStartTimestamp)" = "$API_BEFORE" ] || revert "$API_UNIT was restarted (it must not be)"
[ "$(unit_prop "$IMG_UNIT" ExecMainStartTimestamp)" = "$IMG_BEFORE" ] && systemctl is-active --quiet "$IMG_UNIT" \
  || revert "$IMG_UNIT was restarted or stopped (it must not be)"
trap - ERR
step "SUCCESS: $SITE_URL serves $NEW_RELEASE, built from $SHA"
echo "Backend unchanged: $BACKEND @ ${EXPECTED_BACKEND_COMMIT:0:7}; API and image worker were not restarted."
echo "Previous release kept: $CURRENT_RELEASE. Record: $FSTATE"
echo "Rollback: bash $FE/$DEPLOY_DIR/rollback-frontend.sh"
