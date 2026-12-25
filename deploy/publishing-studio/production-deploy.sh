#!/usr/bin/env bash
# =========================================================================================
# TPA Publishing Studio — PRODUCTION deployment (copy and paste as root: sudo -i, then paste).
#
# Run ONLY after the Studio was tested on staging and PR #24 was approved and merged.
# It deploys origin/main and refuses unless main's file tree is exactly the tree that was
# deployed to staging (recorded in /etc/tpa-studio/staging.state). The production checkout
# /var/www/tpa-production-seo-c4a4387 (with its uncommitted site_builder.py fix) is not
# modified: it is the rollback. Same steps as staging otherwise.
# =========================================================================================
TARGET=production
API_UNIT=tpa-production-api
OTHER_API_UNIT=tpa-staging-api
PORT=8101
SITE_DIR=/var/www/tpa-production-site
NEW_PARENT=/var/www
REF=${REF:-origin/main}
EXPECTED_SHA=${EXPECTED_SHA:-}
OLD_REVISION=c3e9a5f17b42
NEW_REVISION=a4d7e2c9b630
PRERENDER_API=http://127.0.0.1:8101/api/v1   # this environment's own API (build + prerender)
PROD_FIX_SHA256=7759c8d5e7e06d3820298cda356402517884bb88f58f20b103e27ff3e34f01ec
extra_checks() {
  [ -f /etc/tpa-studio/staging.state ] || die "No staging deployment record (/etc/tpa-studio/staging.state). Deploy and test staging first."
  STAGING_SHA=$(grep -E '^SHA=' /etc/tpa-studio/staging.state | cut -d= -f2)
  STAGING_TREE=$(grep -E '^TREE=' /etc/tpa-studio/staging.state | cut -d= -f2)
  [ "$(git -C "$OLD" rev-parse "$SHA^{tree}")" = "$STAGING_TREE" ] \
    || die "$REF ($SHA) is not the code tested on staging ($STAGING_SHA). Merge PR #24 only after approval, and deploy nothing else."
  git -C "$OLD" merge-base --is-ancestor "$STAGING_SHA" "$SHA" \
    || die "The staging commit $STAGING_SHA is not part of $REF. Was PR #24 merged?"
  actual=$(sha256sum "$OLD/backend/app/services/site_builder.py" | awk '{print $1}')
  if [ "$actual" != "$PROD_FIX_SHA256" ]; then
    echo "  WARNING: production site_builder.py hash is $actual, not the recorded hotfix."
    confirm "The server-only fix changed since it was verified."
  fi
  grep -q normalise_release_permissions < <(git -C "$OLD" show "$SHA:backend/app/services/site_builder.py") \
    || die "The new code lacks normalise_release_permissions (the committed form of the hotfix)."
  confirm "PRODUCTION: staging was tested and PR #24 approved by the owner?"
}
# ---------------------------------------------------------------------------------------
# Everything below is identical in the staging and production scripts.
# Order: checks → backups → new checkout → migrate → switch backend → health →
# build + prerender with the NEW code against THIS environment's NEW API → atomic release
# (existing publishing pipeline: permission normalisation + symlink rename) → verify.
# Credentials are never printed: database settings go to libpq through PG* variables.
# ---------------------------------------------------------------------------------------
set -Eeuo pipefail
umask 022   # code and releases readable like the old checkout; secrets get 600/700 explicitly
FLASK=${FLASK:-}            # test hook only; normally the new virtualenv's flask
die() { echo; echo "STOP: $*" >&2; exit 1; }
step() { echo; echo "=== $*"; }
confirm() {
  local answer
  read -r -p "$1 Type YES to continue: " answer </dev/tty
  [ "$answer" = "YES" ] || die "Cancelled by operator. Nothing after this point was changed."
}
[ "$(id -u)" -eq 0 ] || die "Run as root (sudo -i), so systemd drop-ins and backups can be written."
for tool in git python3 npm node psql pg_dump pg_restore curl tar sha256sum systemctl runuser; do
  command -v "$tool" >/dev/null || die "Missing tool: $tool"
done

unit_dir() { systemctl show -p WorkingDirectory --value "$1" 2>/dev/null || true; }
unit_user() { local u; u=$(systemctl show -p User --value "$1" 2>/dev/null || true); echo "${u:-root}"; }
exec_line() { systemctl cat "$1" 2>/dev/null | grep -E '^ExecStart=.' | tail -1 | cut -d= -f2- || true; }
env_files() { systemctl cat "$1" 2>/dev/null | grep -E '^EnvironmentFile=.' | cut -d= -f2- | sed 's/^-//' || true; }
env_value() { # KEY FILE -> value (last assignment; surrounding quotes removed)
  { grep -E "^[[:space:]]*(export[[:space:]]+)?$1=" "$2" || true; } | tail -1 | cut -d= -f2- \
    | sed -E "s/^[\"'](.*)[\"']$/\1/"
}
# Effective path setting: the env file's value, else the application default for that checkout.
eff_path() { # KEY ENVFILE CHECKOUT
  local v; v=$(env_value "$1" "$2")
  if [ -z "$v" ]; then
    case "$1" in
      MEDIA_ROOT) v="$3/backend/instance/media" ;;
      PRODUCT_FILES_ROOT) v="$3/backend/instance/product-files" ;;
      PUBLISH_RELEASES_DIR) v="$3/backend/instance/site/releases" ;;
      PUBLISH_CURRENT_LINK) v="$3/backend/instance/site/current" ;;
      UPLOAD_TEMP_ROOT) v="$3/backend/instance/tmp-uploads" ;;
    esac
  fi
  # The current link is compared as a path (never resolved to the release it points at).
  if [ "$1" = PUBLISH_CURRENT_LINK ]; then realpath -ms "$v"; else realpath -m "$v"; fi
}
# Export PGHOST/PGPORT/PGUSER/PGPASSWORD/PGDATABASE from an env file's DATABASE_URL, silently.
pg_env() {
  local url; url=$(env_value DATABASE_URL "$1"); [ -n "$url" ] || die "DATABASE_URL not set in $1."
  eval "$(URL="$url" python3 -c '
import os, shlex, urllib.parse as u
p = u.urlsplit(os.environ["URL"])
q = dict(u.parse_qsl(p.query))
vals = {"PGHOST": q.get("host") or (u.unquote(p.hostname) if p.hostname else ""),
        "PGPORT": str(p.port or q.get("port") or ""), "PGUSER": u.unquote(p.username or ""),
        "PGPASSWORD": u.unquote(p.password or ""), "PGDATABASE": p.path.lstrip("/")}
for k, v in vals.items():
    print(f"export {k}={shlex.quote(v)}" if v else f"unset {k}")
')"
}
db_identity() { # canonical identity (no credentials): the PostgreSQL server instance, by its
  # start time and port (identical however it is reached: socket, localhost, IP), + database
  ( pg_env "$1"
    psql -X -tAc "SELECT 'server started ' || pg_postmaster_start_time() || ' port ' || current_setting('port') || ' database ' || current_database()" )
}
db_revision() { ( pg_env "$1"; psql -X -tAc 'SELECT version_num FROM alembic_version' | tr -d '[:space:]' ); }
http_code() { local c; c=$(curl -s -o /dev/null -w '%{http_code}' --max-time 20 "$1" || true); echo "${c:-000}"; }
exposed() { # 0 if URL returns 200 with real file content (not the site's HTML 404/fallback page)
  local tmp code; tmp=$(mktemp)
  code=$(curl -s -o "$tmp" -w '%{http_code}' --max-time 20 "$1" || true)
  if [ "$code" = "200" ] && ! grep -qi '<html' < <(head -c 2048 "$tmp"); then rm -f "$tmp"; return 0; fi
  rm -f "$tmp"; return 1
}

# ---- 1. Discover the live layout and prove the environments are isolated ----------------
step "1. Discovering the $TARGET layout from systemd"
systemctl cat "$API_UNIT" >/dev/null 2>&1 || die "Unit $API_UNIT not found."
OLD_WD=$(unit_dir "$API_UNIT"); [ -n "$OLD_WD" ] || die "$API_UNIT has no WorkingDirectory."
OLD=$(git -C "$OLD_WD" rev-parse --show-toplevel 2>/dev/null) || die "$OLD_WD is not inside a git checkout."
OTHER_WD=$(unit_dir "$OTHER_API_UNIT")
OTHER_OLD=$(git -C "$OTHER_WD" rev-parse --show-toplevel 2>/dev/null || true)
[ "$OLD" != "$OTHER_OLD" ] || die "$API_UNIT and $OTHER_API_UNIT run from the same checkout ($OLD)."
mapfile -t ENVFILES < <(env_files "$API_UNIT")
[ "${#ENVFILES[@]}" -eq 1 ] || die "$API_UNIT has ${#ENVFILES[@]} EnvironmentFile lines; expected exactly one."
ENVFILE=${ENVFILES[0]}; [ -f "$ENVFILE" ] || die "Environment file $ENVFILE is missing."
OTHER_ENV=$(env_files "$OTHER_API_UNIT" | head -1)
[ -n "$OTHER_ENV" ] && [ -f "$OTHER_ENV" ] || die "Cannot read the other environment's file (needed for isolation checks)."
[ "$(realpath "$ENVFILE")" != "$(realpath "$OTHER_ENV")" ] || die "Both environments use the same environment file."
API_EXEC=$(exec_line "$API_UNIT")
OLD_BIN=$(echo "$API_EXEC" | awk '{print $1}' | sed -E 's/^[-@:+!]+//')
OLD_VENV=$(dirname "$(dirname "$OLD_BIN")")
[ -x "$OLD_VENV/bin/python" ] || die "Could not find the virtualenv of $API_UNIT (from $OLD_BIN)."
OWNER=$(stat -c %U "$OLD"); GROUP=$(stat -c %G "$OLD")
SVC_USER=$(unit_user "$API_UNIT")
[[ "$API_EXEC" == *"127.0.0.1:$PORT"* || "$API_EXEC" == *":$PORT "* || "$API_EXEC" == *":$PORT" ]] \
  || die "$API_UNIT does not bind port $PORT (ExecStart: ${API_EXEC%% *} …)."

UNITS=()
while read -r unit _; do
  case "$unit" in tpa-*.service) ;; *) continue ;; esac
  wd=$(unit_dir "$unit"); ex=$(exec_line "$unit")
  if [[ "$wd" == "$OLD"* || "$ex" == *"$OLD"* || "$ex" == *"$OLD_VENV"* ]]; then UNITS+=("$unit"); fi
done < <(systemctl list-unit-files --type=service --no-legend 'tpa-*')
WORKERS=()
for unit in "${UNITS[@]}"; do [[ "$(exec_line "$unit")" == *"publish worker"* ]] && WORKERS+=("$unit"); done
BUILD_USER=$SVC_USER; [ "${#WORKERS[@]}" -eq 0 ] || BUILD_USER=$(unit_user "${WORKERS[0]}")

# Storage and release paths: effective values for both environments, all distinct.
declare -A MINE THEIRS
for key in MEDIA_ROOT PRODUCT_FILES_ROOT PUBLISH_RELEASES_DIR PUBLISH_CURRENT_LINK UPLOAD_TEMP_ROOT; do
  MINE[$key]=$(eff_path "$key" "$ENVFILE" "$OLD"); THEIRS[$key]=$(eff_path "$key" "$OTHER_ENV" "$OTHER_OLD")
done
for a in "${!MINE[@]}"; do for b in "${!THEIRS[@]}"; do
  x=${MINE[$a]}; y=${THEIRS[$b]}
  [[ "$x" != "$y" && "$x/" != "$y/"* && "$y/" != "$x/"* ]] || die "$a ($x) overlaps the other environment's $b ($y)."
done; done
[ "${MINE[PUBLISH_CURRENT_LINK]}" = "$(realpath -ms "$SITE_DIR/current")" ] \
  || die "PUBLISH_CURRENT_LINK is ${MINE[PUBLISH_CURRENT_LINK]}, but this environment is served from $SITE_DIR/current."
[ "${MINE[PUBLISH_RELEASES_DIR]}" = "$(realpath -m "$SITE_DIR/releases")" ] \
  || die "PUBLISH_RELEASES_DIR is ${MINE[PUBLISH_RELEASES_DIR]}, expected $SITE_DIR/releases."
CURRENT_RELEASE=$(readlink -f "$SITE_DIR/current" || true)
[[ -n "$CURRENT_RELEASE" && "$CURRENT_RELEASE" == "$(realpath -m "$SITE_DIR/releases")"/* && -f "$CURRENT_RELEASE/index.html" ]] \
  || die "$SITE_DIR/current does not point at a release under $SITE_DIR/releases."
for key in MEDIA_ROOT PRODUCT_FILES_ROOT; do [ -d "${MINE[$key]}" ] || die "$key ${MINE[$key]} does not exist."; done
[[ "${MINE[PRODUCT_FILES_ROOT]}/" != "$(realpath -m "$SITE_DIR")/"* && "${MINE[PRODUCT_FILES_ROOT]}/" != "${MINE[MEDIA_ROOT]}/public/"* ]] \
  || die "PRODUCT_FILES_ROOT is inside a public directory."
if command -v nginx >/dev/null; then
  while read -r root; do
    root=$(realpath -m "${root%;}")
    [[ "${MINE[PRODUCT_FILES_ROOT]}/" != "$root/"* ]] || die "PRODUCT_FILES_ROOT is under the nginx root $root."
  done < <(nginx -T 2>/dev/null | grep -E '^[[:space:]]*root[[:space:]]' | awk '{print $2}' | sort -u)
fi
runuser -u "$BUILD_USER" -- test -w "$SITE_DIR/releases" || die "$BUILD_USER cannot write $SITE_DIR/releases."

MY_DB=$(db_identity "$ENVFILE"); OTHER_DB=$(db_identity "$OTHER_ENV")
[ -n "$MY_DB" ] && [ -n "$OTHER_DB" ] || die "Could not identify both databases."
[ "$MY_DB" != "$OTHER_DB" ] || die "Both environments resolve to the SAME database ($MY_DB)."
SITE_URL=$(env_value SITE_URL "$ENVFILE"); OTHER_SITE_URL=$(env_value SITE_URL "$OTHER_ENV")
[ -n "$SITE_URL" ] && [ "$SITE_URL" != "$OTHER_SITE_URL" ] || die "SITE_URL is missing or equal to the other environment's."
REVISION=$(db_revision "$ENVFILE")
printf '  %-24s %s\n' "Checkout (OLD):" "$OLD" "Commit:" "$(git -C "$OLD" rev-parse HEAD)" \
  "Environment file:" "$ENVFILE" "Owner / service user:" "$OWNER:$GROUP / $SVC_USER (builds: $BUILD_USER)" \
  "Units moving:" "${UNITS[*]}" "Database:" "$MY_DB (other: $OTHER_DB)" "Revision:" "$REVISION" \
  "Site:" "$SITE_URL → $CURRENT_RELEASE" "Media:" "${MINE[MEDIA_ROOT]}" "Product files:" "${MINE[PRODUCT_FILES_ROOT]}"
git -C "$OLD" status --short | sed 's/^/  uncommitted (kept): /' || true
[ "$REVISION" = "$OLD_REVISION" ] || [ "$REVISION" = "$NEW_REVISION" ] || die "Database is at $REVISION; expected $OLD_REVISION."
FORMATS=$(env_value RESOURCE_FILE_FORMATS "$ENVFILE")
[ -z "$FORMATS" ] || [[ "$FORMATS" == *mp3* ]] \
  || echo "  NOTE: RESOURCE_FILE_FORMATS is set explicitly without mp3/m4a; audio lessons stay unavailable until you add them."

# ---- 2. Target commit -------------------------------------------------------------------
step "2. Fetching $REF"
git -C "$OLD" fetch --quiet origin || die "git fetch failed in $OLD (check the deploy key)."
SHA=$(git -C "$OLD" rev-parse --verify "$REF^{commit}")
echo "  $REF = $SHA  $(git -C "$OLD" log -1 --format=%s "$SHA")"
[ -z "$EXPECTED_SHA" ] || [ "$SHA" = "$EXPECTED_SHA" ] || die "$REF is $SHA, expected $EXPECTED_SHA."
git -C "$OLD" cat-file -e "$SHA:backend/migrations/versions/${NEW_REVISION}_content_imports.py" \
  || die "$SHA does not contain migration $NEW_REVISION."
git -C "$OLD" cat-file -e "$SHA:frontend/src/admin/pages/studio/StudioPage.jsx" || die "$SHA has no Publishing Studio."
extra_checks  # environment-specific (defined in the header)
NEW="$NEW_PARENT/tpa-$TARGET-studio-${SHA:0:7}"
[ ! -e "$NEW" ] || die "$NEW already exists. Remove it or deploy another commit."
confirm "Deploy $SHA to $TARGET from a NEW directory $NEW?"

# ---- 3. Backups ---------------------------------------------------------------------------
step "3. Backups"
STAMP=$(date +%Y%m%d-%H%M%S); B="/var/backups/tpa-studio-$TARGET-$STAMP"; mkdir -p "$B"; chmod 700 "$B"
( pg_env "$ENVFILE"; pg_dump --format=custom --file="$B/db.dump" )
pg_restore --list "$B/db.dump" >/dev/null && echo "  database dump readable: $B/db.dump"
cp -a "$ENVFILE" "$B/env.backup"; sha256sum "$ENVFILE" | awk '{print $1}' > "$B/env.sha256"
git -C "$OLD" rev-parse HEAD > "$B/old-commit.txt"
git -C "$OLD" diff > "$B/uncommitted.diff"
sha256sum "$OLD/backend/app/services/site_builder.py" > "$B/site_builder.sha256"
echo "$CURRENT_RELEASE" > "$B/current-release.txt"
for key in MEDIA_ROOT PRODUCT_FILES_ROOT; do
  dir=${MINE[$key]}; tar -C "$(dirname "$dir")" -czf "$B/$key.tgz" "$(basename "$dir")" && echo "  $key archived"
done
for unit in "${UNITS[@]}"; do systemctl cat "$unit" > "$B/$unit.unit.txt"; done

# ---- 4. New checkout, dependencies, compile check -----------------------------------------
step "4. New checkout in $NEW (the old directory is not modified)"
git clone --quiet --no-hardlinks "$OLD" "$NEW"
git -C "$NEW" checkout --quiet --detach "$SHA"
[ "$(git -C "$NEW" rev-parse HEAD)" = "$SHA" ] || die "Checkout mismatch."
# Environment-specific frontend settings that live outside git (VITE_SITE_URL, indexing…).
for f in "$OLD"/frontend/.env "$OLD"/frontend/.env.*; do
  [ -f "$f" ] || continue
  case "$f" in *.example) continue ;; esac
  git -C "$OLD" ls-files --error-unmatch "${f#"$OLD"/}" >/dev/null 2>&1 && continue
  cp -a "$f" "$NEW/frontend/"; echo "  kept frontend setting file $(basename "$f") (values not shown)"
done
NEW_VENV="$NEW/backend/.venv"
python3 -m venv "$NEW_VENV"
"$NEW_VENV/bin/pip" install --quiet --upgrade pip
"$NEW_VENV/bin/pip" install --quiet -r "$NEW/backend/requirements.txt"
"$NEW_VENV/bin/python" -c "import yaml, pypdf, gunicorn; print('  yaml', yaml.__version__, 'pypdf', pypdf.__version__)"
# Compile only (no prerender): prerendering needs the NEW API, which is not running yet.
(cd "$NEW/frontend" && npm ci --no-audit --no-fund --loglevel=error \
  && npm run build:client --silent && npm run build:ssr --silent && rm -rf dist .ssr) \
  || die "Frontend compile failed in $NEW (nothing is switched yet)."
chown -R "$OWNER:$GROUP" "$NEW"

mkdir -p /etc/tpa-studio; chmod 700 /etc/tpa-studio
NEWENV="/etc/tpa-studio/$TARGET-${SHA:0:7}.env"
cp -a "$ENVFILE" "$NEWENV"; chmod 600 "$NEWENV"
setenv() { # KEY VALUE: replace or append in the new env file
  if grep -qE "^[[:space:]]*(export[[:space:]]+)?$1=" "$NEWENV"; then
    sed -i -E "s#^([[:space:]]*(export[[:space:]]+)?$1=).*#\1$2#" "$NEWENV"
  else echo "$1=$2" >> "$NEWENV"; fi
}
for key in MEDIA_ROOT PRODUCT_FILES_ROOT PUBLISH_RELEASES_DIR PUBLISH_CURRENT_LINK UPLOAD_TEMP_ROOT; do
  setenv "$key" "${MINE[$key]}"  # data stays exactly where it is
done
setenv FRONTEND_DIR "$NEW/frontend"
setenv FRONTEND_BUILD_MANIFEST "$NEW/frontend/dist/prerender-manifest.json"
setenv PUBLISH_API_URL "$PRERENDER_API"   # this environment's own API, never the other one
echo "  New environment file $NEWENV (mode 600). Changed keys: FRONTEND_DIR FRONTEND_BUILD_MANIFEST PUBLISH_API_URL; data paths pinned."

declare -A DROPIN
for unit in "${UNITS[@]}"; do
  ex=$(exec_line "$unit"); wd=$(unit_dir "$unit")
  new_ex=${ex//$OLD_VENV/$NEW_VENV}; new_ex=${new_ex//$OLD/$NEW}
  bin=$(echo "$new_ex" | awk '{print $1}' | sed -E 's/^[-@:+!]+//')
  [ -x "$bin" ] || die "$unit: $bin does not exist in the new checkout."
  for word in $new_ex; do
    if [[ "$word" == "$NEW"/* && ! -e "$word" ]]; then die "$unit: $word does not exist in the new checkout."; fi
  done
  body="[Service]"
  [ -z "$wd" ] || body+=$'\n'"WorkingDirectory=${wd//$OLD/$NEW}"
  if [ "$(env_files "$unit" | head -1)" = "$ENVFILE" ]; then
    body+=$'\nEnvironmentFile=\nEnvironmentFile='"$NEWENV"
  fi
  while read -r rw; do
    for path in $rw; do [[ "$path" == "$OLD"* ]] && body+=$'\n'"ReadWritePaths=-${path//$OLD/$NEW}"; done
  done < <(systemctl cat "$unit" | grep -E '^ReadWritePaths=' | cut -d= -f2-)
  body+=$'\nExecStart=\nExecStart='"$new_ex"
  DROPIN[$unit]=$body
  echo "  $unit → ${bin} (User=$(unit_user "$unit") unchanged)"
done

# ---- 5. Database migration (additive; the old code keeps working on the new schema) ------
step "5. Migration $OLD_REVISION → $NEW_REVISION (additive: two new tables, one new column)"
run_flask() { # USER ARGS…: the NEW code with the NEW environment, run as the service user
  local user=$1; shift
  ( set -a
    # shellcheck disable=SC1090  # the environment file is discovered at run time
    . "$NEWENV"
    set +a
    export FLASK_CONFIG=${FLASK_CONFIG:-production}
    cd "$NEW/backend" && runuser -u "$user" -- "${FLASK:-$NEW_VENV/bin/flask}" --app wsgi "$@" )
}
confirm "Apply migration $NEW_REVISION to the $TARGET database ($MY_DB)?"
run_flask "$SVC_USER" db upgrade
REVISION=$(db_revision "$ENVFILE")
[ "$REVISION" = "$NEW_REVISION" ] || die "Migration did not reach $NEW_REVISION (at $REVISION). Old code is still live and is compatible."

# ---- 6. Switch the backend ------------------------------------------------------------
step "6. Switching ${UNITS[*]} to $NEW"
cat > "/etc/tpa-studio/$TARGET.state" <<STATE
TARGET=$TARGET
OLD=$OLD
NEW=$NEW
SHA=$SHA
TREE=$(git -C "$NEW" rev-parse "$SHA^{tree}")
BACKUP=$B
NEWENV=$NEWENV
ENVFILE=$ENVFILE
UNITS="${UNITS[*]}"
API_UNIT=$API_UNIT
PORT=$PORT
SITE_DIR=$SITE_DIR
SITE_URL=$SITE_URL
PREVIOUS_RELEASE=$CURRENT_RELEASE
OLD_REVISION=$OLD_REVISION
STATE
chmod 600 "/etc/tpa-studio/$TARGET.state"
restart_units() {
  systemctl daemon-reload
  for unit in "${UNITS[@]}"; do
    if [ "$(systemctl show -p Type --value "$unit")" != "oneshot" ] && systemctl is-enabled --quiet "$unit"; then
      systemctl restart "$unit"; echo "  restarted $unit"
    fi
  done
}
revert() { # back to the old code and the previous release; the migrated schema stays (compatible)
  echo; echo "!!! $1 — reverting $TARGET to $OLD and $CURRENT_RELEASE"
  for unit in "${UNITS[@]}"; do rm -f "/etc/systemd/system/$unit.d/50-publishing-studio.conf"; done
  restart_units || true
  if [ "$(readlink -f "$SITE_DIR/current")" != "$CURRENT_RELEASE" ]; then
    ln -sfn "$CURRENT_RELEASE" "$SITE_DIR/.current.revert" && mv -T "$SITE_DIR/.current.revert" "$SITE_DIR/current"
  fi
  journalctl -u "$API_UNIT" -n 30 --no-pager 2>/dev/null | sed -E 's/(password|secret|token|key)=[^ ]*/\1=…/Ig' || true
  die "Deployment reverted: $1. Backups in $B; new checkout kept in $NEW for investigation."
}
for unit in "${UNITS[@]}"; do
  mkdir -p "/etc/systemd/system/$unit.d"
  printf '%s\n' "${DROPIN[$unit]}" > "/etc/systemd/system/$unit.d/50-publishing-studio.conf"
done
restart_units
healthy=0
for _ in $(seq 1 30); do
  [ "$(http_code "$PRERENDER_API/health")" = "200" ] && { healthy=1; break; }
  sleep 2
done
[ "$healthy" -eq 1 ] || revert "the new API did not become healthy on port $PORT"
code=$(http_code "$PRERENDER_API/admin/imports/kinds")
[[ "$code" == 401 || "$code" == 403 ]] || revert "the new API has no Publishing Studio endpoint (HTTP $code)"
echo "  New API healthy on $PRERENDER_API, Studio endpoint present (HTTP $code without sign-in)."

# ---- 7. Frontend release: build + prerender against the NEW API, atomic switch ----------
step "7. Building and releasing the new frontend through the publishing pipeline"
JOB=$(run_flask "$BUILD_USER" publish request --reason studio_deploy | sed -nE 's/.*job ([0-9]+).*/\1/p')
[ -n "$JOB" ] || revert "could not queue a site build"
echo "  queued build job $JOB (prerender API: $PRERENDER_API)"
status=""; release=""
for _ in $(seq 1 120); do  # up to ~20 minutes
  active=0; for w in "${WORKERS[@]}"; do systemctl is-active --quiet "$w" && active=1; done
  [ "$active" -eq 1 ] || run_flask "$BUILD_USER" publish worker --once --no-scheduler >/dev/null || true
  line=$(run_flask "$BUILD_USER" publish status | grep -E "^#${JOB}[[:space:]]" || true)
  status=$(echo "$line" | awk '{print $2}'); release=$(echo "$line" | sed -nE 's/.*release=([^ ]+).*/\1/p')
  case "$status" in succeeded | failed | cancelled) break ;; esac
  sleep 10
done
[ "$status" = "succeeded" ] || revert "site build job $JOB ended as '${status:-unknown}'"
NEW_RELEASE=$(readlink -f "$SITE_DIR/current")
[ "$NEW_RELEASE" != "$CURRENT_RELEASE" ] && [[ "$NEW_RELEASE" == "$(realpath -m "$SITE_DIR/releases")"/* ]] \
  || revert "the build succeeded but $SITE_DIR/current was not switched to a new release"
echo "PREVIOUS_RELEASE_CHECK=$CURRENT_RELEASE" >> "/etc/tpa-studio/$TARGET.state"
echo "NEW_RELEASE=$NEW_RELEASE" >> "/etc/tpa-studio/$TARGET.state"
echo "  released $NEW_RELEASE (job $JOB, release ${release:-?})"

# ---- 8. Verify what the public actually receives ---------------------------------------
step "8. Verifying $SITE_URL"
bad=$(find "$NEW_RELEASE" \( -type d ! -perm 755 \) -o \( -type f ! -perm 644 \) | head -3)
[ -z "$bad" ] || revert "release permissions are not 755/644 (e.g. $bad)"
asset=$(grep -oE '/assets/[A-Za-z0-9_.-]+\.js' "$NEW_RELEASE/index.html" | head -1)
[ -n "$asset" ] || revert "the new release has no script reference"
grep -rqs "Publishing Studio" "$NEW_RELEASE/assets" || revert "the new release does not contain the Publishing Studio"
served=$(curl -fsS --max-time 20 "$SITE_URL/" || true)
[[ "$served" == *"$asset"* ]] || revert "$SITE_URL/ is not serving the new release ($asset missing)"
for path in / /articles /courses /shop /sitemap.xml /robots.txt /api/v1/health; do
  code=$(http_code "$SITE_URL$path"); printf '  %-24s %s\n' "$path" "$code"
  [ "$code" = "200" ] || revert "$path answered HTTP $code"
done
for path in /redirects.json /prerender-manifest.json /.env /backend/.env /.git/HEAD /frontend/.env; do
  printf '  %-24s %s (must not be readable)\n' "$path" "$(http_code "$SITE_URL$path")"
  ! exposed "$SITE_URL$path" || revert "$path is publicly readable"
done
code=$(http_code "$SITE_URL/api/v1/admin/imports/kinds")
[[ "$code" == 401 || "$code" == 403 ]] || revert "the Studio API answers HTTP $code to anonymous visitors"
for unit in "${UNITS[@]}"; do printf '  %-32s %s\n' "$unit" "$(systemctl is-active "$unit" || true)"; done
step "Done: $TARGET runs $SHA from $NEW and serves $NEW_RELEASE"
echo "State: /etc/tpa-studio/$TARGET.state   Backups: $B   Rollback: TARGET=$TARGET + rollback-publishing-studio.sh"
