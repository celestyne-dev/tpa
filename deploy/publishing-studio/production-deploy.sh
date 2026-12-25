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
# ---------------------------------------------------------------------------------------
set -Eeuo pipefail
umask 027
die() { echo; echo "STOP: $*" >&2; exit 1; }
step() { echo; echo "=== $*"; }
confirm() {
  local answer
  read -r -p "$1 Type YES to continue: " answer </dev/tty
  [ "$answer" = "YES" ] || die "Cancelled by operator. Nothing after this point was changed."
}
[ "$(id -u)" -eq 0 ] || die "Run as root (sudo -i), so systemd drop-ins and backups can be written."
for tool in git python3 npm node psql pg_dump pg_restore curl tar sha256sum systemctl; do
  command -v "$tool" >/dev/null || die "Missing tool: $tool"
done

unit_dir() { systemctl show -p WorkingDirectory --value "$1" 2>/dev/null || true; }
exec_line() { systemctl cat "$1" 2>/dev/null | grep -E '^ExecStart=.' | tail -1 | cut -d= -f2- || true; }
env_files() { systemctl cat "$1" 2>/dev/null | grep -E '^EnvironmentFile=.' | cut -d= -f2- | sed 's/^-//' || true; }
env_value() { # KEY FILE -> value (last assignment; surrounding quotes removed)
  { grep -E "^[[:space:]]*(export[[:space:]]+)?$1=" "$2" || true; } | tail -1 | cut -d= -f2- \
    | sed -E "s/^[\"'](.*)[\"']$/\1/"
}
pg_url() { echo "$1" | sed -E 's#^postgres(ql)?\+[a-z0-9]+://#postgresql://#; s#^postgres://#postgresql://#'; }

# ---- 1. Discover the live layout from systemd (never assume /var/www/tpa) ---------------
step "1. Discovering the $TARGET layout from systemd"
systemctl cat "$API_UNIT" >/dev/null 2>&1 || die "Unit $API_UNIT not found."
OLD_WD=$(unit_dir "$API_UNIT"); [ -n "$OLD_WD" ] || die "$API_UNIT has no WorkingDirectory."
OLD=$(git -C "$OLD_WD" rev-parse --show-toplevel 2>/dev/null) || die "$OLD_WD is not inside a git checkout."
OTHER_OLD=$(git -C "$(unit_dir "$OTHER_API_UNIT")" rev-parse --show-toplevel 2>/dev/null || true)
[ "$OLD" != "$OTHER_OLD" ] || die "$API_UNIT and $OTHER_API_UNIT run from the same checkout ($OLD). Deploy manually."
mapfile -t ENVFILES < <(env_files "$API_UNIT")
[ "${#ENVFILES[@]}" -eq 1 ] || die "$API_UNIT has ${#ENVFILES[@]} EnvironmentFile lines; expected exactly one."
ENVFILE=${ENVFILES[0]}; [ -f "$ENVFILE" ] || die "Environment file $ENVFILE is missing."
API_EXEC=$(exec_line "$API_UNIT")
OLD_BIN=$(echo "$API_EXEC" | awk '{print $1}' | sed -E 's/^[-@:+!]+//')
OLD_VENV=$(dirname "$(dirname "$OLD_BIN")")
[ -x "$OLD_VENV/bin/python" ] || die "Could not find the virtualenv of $API_UNIT (from $OLD_BIN)."
OWNER=$(stat -c %U "$OLD"); GROUP=$(stat -c %G "$OLD")

# Every tpa-* service that runs from this checkout moves with it (API, workers, timers' services).
UNITS=()
while read -r unit _; do
  case "$unit" in tpa-*.service) ;; *) continue ;; esac
  wd=$(unit_dir "$unit"); ex=$(exec_line "$unit")
  if [[ "$wd" == "$OLD"* || "$ex" == *"$OLD"* || "$ex" == *"$OLD_VENV"* ]]; then UNITS+=("$unit"); fi
done < <(systemctl list-unit-files --type=service --no-legend 'tpa-*')
printf '  %-28s %s\n' "Checkout (OLD):" "$OLD" "Commit:" "$(git -C "$OLD" rev-parse HEAD)" \
  "Environment file:" "$ENVFILE" "Virtualenv:" "$OLD_VENV" "Owner:" "$OWNER:$GROUP" \
  "Units moving:" "${UNITS[*]}"
git -C "$OLD" status --short | sed 's/^/  uncommitted: /' || true

DATABASE_URL=$(env_value DATABASE_URL "$ENVFILE"); [ -n "$DATABASE_URL" ] || die "DATABASE_URL not set in $ENVFILE."
OTHER_ENV=$(env_files "$OTHER_API_UNIT" | head -1)
if [ -n "$OTHER_ENV" ] && [ -f "$OTHER_ENV" ]; then
  [ "$(env_value DATABASE_URL "$OTHER_ENV")" != "$DATABASE_URL" ] \
    || die "$TARGET and the other environment use the SAME database. Stopping."
  for key in MEDIA_ROOT PRODUCT_FILES_ROOT PUBLISH_CURRENT_LINK; do
    a=$(env_value "$key" "$ENVFILE"); b=$(env_value "$key" "$OTHER_ENV")
    [ -z "$a" ] || [ "$a" != "$b" ] || die "$key is shared with the other environment ($a)."
  done
fi
PGURL=$(pg_url "$DATABASE_URL")
REVISION=$(psql "$PGURL" -tAc 'SELECT version_num FROM alembic_version' | tr -d '[:space:]')
echo "  Database revision: $REVISION"
[ "$REVISION" = "$OLD_REVISION" ] || [ "$REVISION" = "$NEW_REVISION" ] \
  || die "Database is at $REVISION; expected $OLD_REVISION."
FORMATS=$(env_value RESOURCE_FILE_FORMATS "$ENVFILE")
[ -z "$FORMATS" ] || [[ "$FORMATS" == *mp3* ]] \
  || echo "  NOTE: RESOURCE_FILE_FORMATS=$FORMATS is set explicitly; add ,mp3,m4a to allow audio lessons."

# ---- 2. Target commit -------------------------------------------------------------------
step "2. Fetching $REF"
git -C "$OLD" fetch --quiet origin || die "git fetch failed in $OLD (check the deploy key)."
SHA=$(git -C "$OLD" rev-parse --verify "$REF^{commit}")
echo "  $REF = $SHA  $(git -C "$OLD" log -1 --format=%s "$SHA")"
[ -z "$EXPECTED_SHA" ] || [ "$SHA" = "$EXPECTED_SHA" ] || die "$REF is $SHA, expected $EXPECTED_SHA."
git -C "$OLD" cat-file -e "$SHA:backend/migrations/versions/${NEW_REVISION}_content_imports.py" \
  || die "$SHA does not contain migration $NEW_REVISION."
extra_checks  # environment-specific (defined in the header)
NEW="$NEW_PARENT/tpa-$TARGET-studio-${SHA:0:7}"
[ ! -e "$NEW" ] || die "$NEW already exists. Remove it or deploy another commit."
confirm "Deploy $SHA to $TARGET from a NEW directory $NEW?"

# ---- 3. Backups ---------------------------------------------------------------------------
step "3. Backups"
STAMP=$(date +%Y%m%d-%H%M%S); B="/var/backups/tpa-studio-$TARGET-$STAMP"; mkdir -p "$B"; chmod 700 "$B"
pg_dump --format=custom --file="$B/db.dump" "$PGURL"
pg_restore --list "$B/db.dump" >/dev/null && echo "  database dump readable: $B/db.dump"
cp -a "$ENVFILE" "$B/env.backup"
git -C "$OLD" rev-parse HEAD > "$B/old-commit.txt"
git -C "$OLD" diff > "$B/uncommitted.diff"
sha256sum "$OLD/backend/app/services/site_builder.py" > "$B/site_builder.sha256"
readlink -f "$SITE_DIR/current" > "$B/current-release.txt" 2>/dev/null || true
for key in MEDIA_ROOT PRODUCT_FILES_ROOT; do
  dir=$(env_value "$key" "$ENVFILE")
  [ -n "$dir" ] || dir="$OLD/backend/instance/$([ "$key" = MEDIA_ROOT ] && echo media || echo product-files)"
  if [ -d "$dir" ]; then
    tar -C "$(dirname "$dir")" -czf "$B/$key.tgz" "$(basename "$dir")" && echo "  $key archived ($dir)"
  fi
done
for unit in "${UNITS[@]}"; do systemctl cat "$unit" > "$B/$unit.unit.txt"; done

# ---- 4. New checkout, dependencies, build -------------------------------------------------
step "4. New checkout in $NEW (the old directory is not modified)"
git clone --quiet --no-hardlinks "$OLD" "$NEW"
git -C "$NEW" checkout --quiet --detach "$SHA"
[ "$(git -C "$NEW" rev-parse HEAD)" = "$SHA" ] || die "Checkout mismatch."
NEW_VENV="$NEW/backend/.venv"
python3 -m venv "$NEW_VENV"
"$NEW_VENV/bin/pip" install --quiet --upgrade pip
"$NEW_VENV/bin/pip" install --quiet -r "$NEW/backend/requirements.txt"
"$NEW_VENV/bin/python" -c "import yaml, pypdf, gunicorn; print('  yaml', yaml.__version__, 'pypdf', pypdf.__version__)"
(cd "$NEW/frontend" && npm ci --no-audit --no-fund --loglevel=error && npm run build --silent) \
  || die "Frontend build failed in $NEW (nothing is switched yet)."
chown -R "$OWNER:$GROUP" "$NEW"

# New environment file: a copy of the live one with code paths moved to $NEW. Data paths
# that defaulted to the OLD checkout are pinned, so files and releases stay where they are.
mkdir -p /etc/tpa-studio; chmod 700 /etc/tpa-studio
NEWENV="/etc/tpa-studio/$TARGET-${SHA:0:7}.env"
cp -a "$ENVFILE" "$NEWENV"; chmod 600 "$NEWENV"
pin() { grep -qE "^[[:space:]]*$1=" "$NEWENV" || echo "$1=$2" >> "$NEWENV"; }
pin MEDIA_ROOT "$OLD/backend/instance/media"
pin PRODUCT_FILES_ROOT "$OLD/backend/instance/product-files"
pin UPLOAD_TEMP_ROOT "$OLD/backend/instance/tmp-uploads"
pin PUBLISH_RELEASES_DIR "$OLD/backend/instance/site/releases"
pin PUBLISH_CURRENT_LINK "$OLD/backend/instance/site/current"
sed -i -E "s#^([[:space:]]*FRONTEND_DIR=).*#\1$NEW/frontend#" "$NEWENV"; pin FRONTEND_DIR "$NEW/frontend"
sed -i -E "s#^([[:space:]]*FRONTEND_BUILD_MANIFEST=).*#\1$NEW/frontend/dist/prerender-manifest.json#" "$NEWENV"
echo "  New environment file: $NEWENV. Lines still pointing into the old checkout (data, kept on purpose):"
grep -n "$OLD" "$NEWENV" | sed -E 's/(PASSWORD|SECRET|KEY|TOKEN)[^=]*=.*/\1…=(hidden)/' | sed 's/^/    /' || true

# Drop-ins: same commands with code paths moved to $NEW. Validated for every unit first.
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
  echo "  $unit → ${bin}"
done

# ---- 5. Database migration (additive) -----------------------------------------------------
step "5. Migration $OLD_REVISION → $NEW_REVISION (additive: two new tables, one new column)"
run_flask() {
  # shellcheck disable=SC1090  # the environment file is discovered at run time
  (cd "$NEW/backend" && set -a && . "$NEWENV" && set +a && FLASK_CONFIG=${FLASK_CONFIG:-production} \
    "$NEW_VENV/bin/flask" --app wsgi "$@")
}
confirm "Apply migration $NEW_REVISION to the $TARGET database?"
run_flask db upgrade
REVISION=$(psql "$PGURL" -tAc 'SELECT version_num FROM alembic_version' | tr -d '[:space:]')
[ "$REVISION" = "$NEW_REVISION" ] || die "Migration did not reach $NEW_REVISION (at $REVISION). Old code is still live and ignores new tables."
psql "$PGURL" -tAc "SELECT 'courses by format: ' || string_agg(format || '=' || n, ', ') FROM (SELECT format, count(*) n FROM courses GROUP BY 1) t"

# ---- 6. Switch --------------------------------------------------------------------------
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
OLD_REVISION=$OLD_REVISION
STATE
chmod 600 "/etc/tpa-studio/$TARGET.state"
for unit in "${UNITS[@]}"; do
  mkdir -p "/etc/systemd/system/$unit.d"
  printf '%s\n' "${DROPIN[$unit]}" > "/etc/systemd/system/$unit.d/50-publishing-studio.conf"
done
systemctl daemon-reload
for unit in "${UNITS[@]}"; do
  if [ "$(systemctl show -p Type --value "$unit")" != "oneshot" ] && systemctl is-active --quiet "$unit"; then
    systemctl restart "$unit"; echo "  restarted $unit"
  fi
done

# ---- 7. Smoke tests (automatic rollback of the code switch if the API is unhealthy) -----
step "7. Smoke tests"
healthy=0
for _ in $(seq 1 30); do
  if curl -fsS "http://127.0.0.1:$PORT/api/v1/health" >/dev/null 2>&1; then healthy=1; break; fi
  sleep 2
done
if [ "$healthy" -ne 1 ]; then
  echo "API unhealthy — restoring the previous code (database stays migrated; old code ignores it)."
  for unit in "${UNITS[@]}"; do rm -f "/etc/systemd/system/$unit.d/50-publishing-studio.conf"; done
  systemctl daemon-reload
  for unit in "${UNITS[@]}"; do
    [ "$(systemctl show -p Type --value "$unit")" = "oneshot" ] || systemctl restart "$unit" || true
  done
  journalctl -u "$API_UNIT" -n 40 --no-pager || true
  die "Deployment rolled back to $OLD. See the log above; backups in $B."
fi
echo "  API health: OK"
SITE_URL=$(env_value SITE_URL "$ENVFILE")
for unit in "${UNITS[@]}"; do printf '  %-32s %s\n' "$unit" "$(systemctl is-active "$unit" || true)"; done
if [ -n "$SITE_URL" ]; then
  for path in / /articles /courses /shop /sitemap.xml; do
    printf '  %-20s %s\n' "$path" "$(curl -s -o /dev/null -w '%{http_code}' "$SITE_URL$path")"
  done
  for path in /redirects.json /prerender-manifest.json; do
    printf '  %-26s %s (expect 403)\n' "$path" "$(curl -s -o /dev/null -w '%{http_code}' "$SITE_URL$path")"
  done
fi
R=$(readlink -f "$SITE_DIR/current" || true)
if [ -n "$R" ]; then
  echo "  live release: $R"
  echo "  directories not 755: $(find "$R" -type d ! -perm 755 | wc -l), files not 644: $(find "$R" -type f ! -perm 644 | wc -l)"
fi
step "Done: $TARGET runs $SHA from $NEW"
echo "State: /etc/tpa-studio/$TARGET.state   Backups: $B   Rollback: rollback-publishing-studio.sh $TARGET"
