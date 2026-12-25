#!/usr/bin/env bash
# =========================================================================================
# TPA Publishing Studio — ROLLBACK (copy and paste as root). Usage: set TARGET first:
#   TARGET=staging      (or TARGET=production)
# then paste this script. Not run by Claude.
#
# Reads /etc/tpa-studio/$TARGET.state written by the deployment script.
#   1. Code: removes the systemd drop-ins, so every unit runs the OLD checkout again
#      (never modified by the deployment), and restarts the long-running ones.
#   2. Database (optional, asked): the old code ignores the new tables and column, so the
#      migration can stay. If you want it gone: downgrade to c3e9a5f17b42 from the NEW
#      checkout (drops content_imports, product_samples and courses.format: import history,
#      sample records and non-"course" formats are lost; imported drafts stay), or restore
#      the pre-deployment dump (loses everything written since the backup).
#   1b. Website: points current back at the release that was live before the deployment
#      (atomic rename) and checks the public site serves it again.
# =========================================================================================
set -Eeuo pipefail
TARGET=${TARGET:-}
die() { echo; echo "STOP: $*" >&2; exit 1; }
ask() { local a; read -r -p "$1 [yes/NO] " a </dev/tty; [ "$a" = "yes" ]; }
[ "$(id -u)" -eq 0 ] || die "Run as root."
case "$TARGET" in staging | production) ;; *) die "Set TARGET=staging or TARGET=production first." ;; esac
STATE="/etc/tpa-studio/$TARGET.state"
[ -f "$STATE" ] || die "$STATE not found: nothing was deployed by the Studio script here."
val() { grep -E "^$1=" "$STATE" | tail -1 | cut -d= -f2- | sed -E 's/^"(.*)"$/\1/'; }
OLD=$(val OLD); NEW=$(val NEW); B=$(val BACKUP); NEWENV=$(val NEWENV); ENVFILE=$(val ENVFILE)
API_UNIT=$(val API_UNIT); PORT=$(val PORT); SITE_DIR=$(val SITE_DIR); OLD_REVISION=$(val OLD_REVISION)
SITE_URL=$(val SITE_URL); PREV=$(val PREVIOUS_RELEASE)
read -r -a UNITS <<< "$(val UNITS)"
echo "Rolling back $TARGET: $NEW → $OLD (backups in $B)"
[ -d "$OLD" ] || die "The old checkout $OLD is missing."
ask "Proceed with the code rollback for ${UNITS[*]}?" || die "Cancelled."

# ---- 1. Code -----------------------------------------------------------------------------
for unit in "${UNITS[@]}"; do rm -f "/etc/systemd/system/$unit.d/50-publishing-studio.conf"; done
systemctl daemon-reload
for unit in "${UNITS[@]}"; do
  if [ "$(systemctl show -p Type --value "$unit")" != "oneshot" ] && systemctl is-enabled --quiet "$unit"; then
    systemctl restart "$unit"; echo "  restarted $unit"
  fi
done
ok=0
for _ in $(seq 1 30); do
  curl -fsS "http://127.0.0.1:$PORT/api/v1/health" >/dev/null 2>&1 && { ok=1; break; }
  sleep 2
done
[ "$ok" -eq 1 ] && echo "  API health on the old code: OK" || echo "  WARNING: API not healthy yet — check: journalctl -u $API_UNIT -n 80"
for unit in "${UNITS[@]}"; do printf '  %-32s %s\n' "$unit" "$(systemctl is-active "$unit" || true)"; done

# Previous backend configuration: the unit files and environment file were never edited
# (only drop-ins were added); prove the environment file is byte-identical to the backup.
if [ -f "$B/env.sha256" ]; then
  [ "$(sha256sum "$ENVFILE" | awk '{print $1}')" = "$(cat "$B/env.sha256")" ] \
    && echo "  environment file unchanged since the backup" \
    || echo "  WARNING: $ENVFILE differs from $B/env.backup — compare them (values are not shown here)."
fi
for unit in "${UNITS[@]}"; do
  [ ! -e "/etc/systemd/system/$unit.d/50-publishing-studio.conf" ] || die "Drop-in for $unit still present."
done

# ---- 1b. Website: previous release back in place ------------------------------------------
[ -n "$PREV" ] && [ -f "$PREV/index.html" ] || die "Previous release $PREV is missing; pick one in $SITE_DIR/releases."
if [ "$(readlink -f "$SITE_DIR/current")" != "$PREV" ]; then
  ln -sfn "$PREV" "$SITE_DIR/.current.rollback" && mv -T "$SITE_DIR/.current.rollback" "$SITE_DIR/current"
fi
echo "  current → $(readlink -f "$SITE_DIR/current")"
asset=$(grep -oE '/assets/[A-Za-z0-9_.-]+\.js' "$PREV/index.html" | head -1)
if [ -n "$SITE_URL" ] && [ -n "$asset" ]; then
  if grep -qF "$asset" < <(curl -fsS --max-time 20 "$SITE_URL/" || true); then
    echo "  $SITE_URL/ serves the previous release"
  else
    echo "  WARNING: $SITE_URL/ does not reference $asset yet (cache?) — check nginx."
  fi
fi

# ---- 2. Database (optional) --------------------------------------------------------------
# Database settings go to libpq through PG* variables, never on a command line or screen.
URL=$(grep -E '^[[:space:]]*(export[[:space:]]+)?DATABASE_URL=' "$ENVFILE" | tail -1 | cut -d= -f2- \
  | sed -E "s/^[\"'](.*)[\"']$/\1/")
eval "$(URL="$URL" python3 -c '
import os, shlex, urllib.parse as u
p = u.urlsplit(os.environ["URL"]); q = dict(u.parse_qsl(p.query))
vals = {"PGHOST": q.get("host") or (u.unquote(p.hostname) if p.hostname else ""),
        "PGPORT": str(p.port or q.get("port") or ""), "PGUSER": u.unquote(p.username or ""),
        "PGPASSWORD": u.unquote(p.password or ""), "PGDATABASE": p.path.lstrip("/")}
for k, v in vals.items():
    print(f"export {k}={shlex.quote(v)}" if v else f"unset {k}")
')"
unset URL
echo "  Database revision now: $(psql -X -tAc 'SELECT version_num FROM alembic_version' | tr -d '[:space:]')"
if ask "Downgrade the database to $OLD_REVISION (drops the Studio tables and courses.format)?"; then
  # shellcheck disable=SC1090  # discovered at run time
  (cd "$NEW/backend" && set -a && . "$NEWENV" && set +a \
    && FLASK_CONFIG=${FLASK_CONFIG:-production} .venv/bin/flask --app wsgi db downgrade "$OLD_REVISION")
  echo "  Database revision: $(psql -X -tAc 'SELECT version_num FROM alembic_version' | tr -d '[:space:]')"
elif ask "Instead RESTORE the full pre-deployment dump $B/db.dump (loses all changes since)?"; then
  pg_restore --clean --if-exists --no-owner --dbname "$PGDATABASE" "$B/db.dump"
  echo "  Restored $B/db.dump"
fi

echo
echo "Rollback finished. $NEW and $NEWENV were left in place for investigation; remove them"
echo "when no longer needed. Media and product files were never moved; archives are in $B."
