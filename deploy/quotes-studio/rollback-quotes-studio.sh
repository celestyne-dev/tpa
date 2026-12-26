#!/usr/bin/env bash
# =========================================================================================
# TPA Quotes & Daily Inspiration Studio — ROLLBACK of the code and frontend release (run as
# root). It removes only the Quotes Studio override recorded in production.state, so the
# services run f239fc5 again through the Phase 2 override (PREVIOUS_DROPIN, kept).
# Not run by Claude.   TARGET=production bash rollback-quotes-studio.sh
#
# Reads $STATE_DIR/$TARGET.state written by the deployment script, then:
#   0. stops, disables and removes the image worker unit this release created
#      (tpa-production-quote-images.service) — queued jobs stay in the database;
#   1. removes the deployment's systemd drop-ins, so every unit runs the OLD checkout with
#      its ORIGINAL environment files again (they were never edited), and restarts them;
#   2. points <site>/current back at the release that was live before the deployment
#      (atomic rename) and checks the public site serves it.
# The database is NOT touched: the migration is additive and the old code works with it,
# and downgrading or restoring a dump could destroy new production data. If you ever need
# that, the pre-deployment dump is in the backup folder printed below.
# =========================================================================================
set -Eeuo pipefail
export LC_ALL=C
TARGET=${TARGET:-production}
STATE_DIR=${STATE_DIR:-/etc/tpa-studio}
UNIT_DIR=${UNIT_DIR:-/etc/systemd/system}
CHECK_SLEEP=${CHECK_SLEEP:-2}
die() { echo; echo "STOP: $*" >&2; exit 1; }
[ "$(id -u)" -eq 0 ] || die "Run as root."
STATE="$STATE_DIR/$TARGET.state"
[ -f "$STATE" ] || die "$STATE not found: no Studio deployment was recorded for $TARGET."
val() { grep -E "^$1=" "$STATE" | tail -1 | cut -d= -f2- | sed -E 's/^"(.*)"$/\1/'; }
OLD=$(val OLD); NEW=$(val NEW); B=$(val BACKUP); PORT=$(val PORT); SITE_DIR=$(val SITE_DIR)
SITE_URL=$(val SITE_URL); PREV=$(val PREVIOUS_RELEASE); DROPIN_NAME=$(val DROPIN_NAME)
PREVIOUS_DROPIN=$(val PREVIOUS_DROPIN); IMG_UNIT=$(val IMG_UNIT)
IMG_MARK="# Quotes Studio image worker: written by production-deploy.sh"
read -r -a UNITS <<< "$(val UNITS)"
[ -n "$DROPIN_NAME" ] || die "The deployment record has no drop-in name; remove the override by hand."
[ "$DROPIN_NAME" != "$PREVIOUS_DROPIN" ] || die "The record's override equals the previous one; refusing."
if [ -n "$PREVIOUS_DROPIN" ]; then
  for unit in "${UNITS[@]}"; do
    [ ! -d "$UNIT_DIR/$unit.d" ] || [ -f "$UNIT_DIR/$unit.d/$PREVIOUS_DROPIN" ] \
      || die "$unit: the previous override $PREVIOUS_DROPIN is missing; nothing would run the old code."
  done
fi
[ -d "$OLD" ] || die "The old checkout $OLD is missing."
[ -n "$PREV" ] && [ -f "$PREV/index.html" ] || die "The previous release $PREV is missing."
http_code() { local c; c=$(curl -s -o /dev/null -w '%{http_code}' --max-time 20 "$@" || true); echo "${c:-000}"; }
echo "Rolling back $TARGET: $NEW → $OLD; release → $PREV (backups: $B)"
if [ "${CONFIRM:-}" != "yes" ]; then
  read -r -p "Type YES to roll back the code and frontend release: " a </dev/tty
  [ "$a" = "YES" ] || die "Cancelled."
fi

# ---- 0. Background image worker (new in this release) ----------------------------------
if [ -n "$IMG_UNIT" ]; then
  if [ -f "$UNIT_DIR/$IMG_UNIT" ] && ! grep -qsF "$IMG_MARK" "$UNIT_DIR/$IMG_UNIT"; then
    die "$UNIT_DIR/$IMG_UNIT was not written by the deployment script; refusing to remove it."
  fi
  systemctl disable --now "$IMG_UNIT" >/dev/null 2>&1 || true
  rm -f "$UNIT_DIR/$IMG_UNIT"
  systemctl daemon-reload
  systemctl reset-failed "$IMG_UNIT" >/dev/null 2>&1 || true
  if systemctl is-active --quiet "$IMG_UNIT"; then die "$IMG_UNIT is still running."; fi
  echo "  $IMG_UNIT stopped and removed (image jobs wait in the database)"
fi

# ---- 1. Backend -------------------------------------------------------------------------
for unit in "${UNITS[@]}"; do
  rm -f "$UNIT_DIR/$unit.d/$DROPIN_NAME"  # only this release's override; earlier ones stay
done
systemctl daemon-reload
for unit in "${UNITS[@]}"; do
  wd=$(systemctl show -p WorkingDirectory --value "$unit")
  [[ -z "$wd" || "$wd" != "$NEW"* ]] || die "$unit still points at $NEW after removing the drop-in."
  [[ -z "$wd" || "$wd" == "$OLD"* ]] || echo "  WARNING: $unit now runs from $wd (expected $OLD)."
  if [ "$(systemctl show -p Type --value "$unit")" != oneshot ] && systemctl is-enabled --quiet "$unit"; then
    systemctl restart "$unit"; echo "  restarted $unit (from ${wd:-default directory})"
  fi
done
ok=0
for _ in $(seq 1 30); do
  [ "$(http_code "http://127.0.0.1:$PORT/api/v1/health")" = 200 ] && { ok=1; break; }
  sleep "$CHECK_SLEEP"
done
if [ "$ok" -eq 1 ]; then echo "  API healthy on the old code"; else echo "  WARNING: API not healthy yet — journalctl -u ${UNITS[0]} -n 80"; fi
if [ -f "$B/env.sha256" ]; then
  changed=0
  while read -r sum path; do
    live="/${path#./}"; [ -f "$live" ] || continue
    [ "$(sha256sum "$live" | awk '{print $1}')" = "$sum" ] || { echo "  WARNING: $live changed since the backup"; changed=1; }
  done < "$B/env.sha256"
  [ "$changed" -eq 1 ] || echo "  original environment files unchanged since the backup"
fi

# ---- 2. Frontend release -----------------------------------------------------------------
if [ "$(readlink -f "$SITE_DIR/current")" != "$PREV" ]; then
  ln -sfn "$PREV" "$SITE_DIR/.current.rollback" && mv -T "$SITE_DIR/.current.rollback" "$SITE_DIR/current"
fi
echo "  current → $(readlink -f "$SITE_DIR/current")"
asset=$(grep -oE '/assets/[A-Za-z0-9_.-]+\.js' "$PREV/index.html" | head -1)
if grep -qF "$asset" < <(curl -fsS --max-time 20 "$SITE_URL/" || true); then
  echo "  $SITE_URL/ serves the previous release"
else
  echo "  WARNING: $SITE_URL/ does not reference $asset — check nginx."
fi
for unit in "${UNITS[@]}"; do printf '  %-32s %s\n' "$unit" "$(systemctl is-active "$unit" || true)"; done
# The deployment record goes back to the one in effect before this release, so a corrected
# release can be deployed later with the same script (this record is kept beside it).
SHA=$(val SHA); BEFORE="$STATE_DIR/$TARGET-before-${SHA:0:7}.state"
if [ -n "$SHA" ] && [ -f "$BEFORE" ]; then
  mv "$STATE" "$STATE_DIR/$TARGET-rolled-back-${SHA:0:7}.state" && cp -a "$BEFORE" "$STATE"
  echo "  deployment record restored from $(basename "$BEFORE") (rolled-back record kept)"
fi
echo
echo "Rollback finished. The database was not changed. $NEW is kept for investigation."
