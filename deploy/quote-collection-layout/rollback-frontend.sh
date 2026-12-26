#!/usr/bin/env bash
# =========================================================================================
# TPA quote collection layout (PR #28) — ROLLBACK of the frontend-only release (run as
# root on the VPS). Not run by Claude.        bash rollback-frontend.sh
#
# Reads /etc/tpa-studio/production-frontend.state written by production-deploy.sh, then:
#   1. points <site>/current back at the release that was live before the deployment
#      (atomic rename), so visitors get the previous frontend at once;
#   2. removes the publishing worker's frontend drop-in (only the file this release wrote)
#      and restarts the worker, so it builds from the b2d01ac checkout again;
#   3. unless REBUILD=no, queues one site build with the previous frontend, so content
#      published since the deployment is not lost from the live site, and checks that the
#      result no longer contains the new frontend.
# The API, database, image worker, media and settings are not touched (they never were).
# =========================================================================================
set -Eeuo pipefail
export LC_ALL=C
STATE_DIR=${STATE_DIR:-/etc/tpa-studio}
UNIT_DIR=${UNIT_DIR:-/etc/systemd/system}
CHECK_SLEEP=${CHECK_SLEEP:-2}
REBUILD=${REBUILD:-yes}
DEPLOY_DIR=deploy/quote-collection-layout
MARK="# Frontend-only release: written by $DEPLOY_DIR/production-deploy.sh"
RELEASE_MARKER=collection-newsletter
die() { echo; echo "STOP: $*" >&2; exit 1; }
[ "$(id -u)" -eq 0 ] || die "Run as root."
STATE="$STATE_DIR/production-frontend.state"
[ -f "$STATE" ] || die "$STATE not found: no frontend-only release is recorded."
val() { { grep -E "^$1=" "$STATE" || true; } | tail -1 | cut -d= -f2-; }
SHA=$(val SHA); FE=$(val FE); BACKEND=$(val BACKEND); VENV=$(val VENV); SVC_USER=$(val SVC_USER)
WORKER_UNIT=$(val WORKER_UNIT); DROPIN_NAME=$(val DROPIN_NAME); SITE_DIR=$(val SITE_DIR)
SITE_URL=$(val SITE_URL); PREV=$(val PREVIOUS_RELEASE)
[ -n "$DROPIN_NAME" ] && [[ "$DROPIN_NAME" != */* ]] || die "The record names no valid drop-in."
DROPIN="$UNIT_DIR/$WORKER_UNIT.d/$DROPIN_NAME"
[ ! -e "$DROPIN" ] || grep -qsF "$MARK" "$DROPIN" || die "$DROPIN was not written by the deployment script; refusing."
[ -n "$PREV" ] && [ -f "$PREV/index.html" ] || die "The previous release $PREV is missing (REBUILD is then the only way back: remove the drop-in by hand and publish)."
http_code() { local c; c=$(curl -s -o /dev/null -w '%{http_code}' --max-time 20 "$@" || true); echo "${c:-000}"; }
env_files() { systemctl show -p EnvironmentFiles --value "$1" | grep -oE '[^ ]+ \(ignore_errors=(yes|no)\)' | awk '{print $1}' | sed 's/^-//' || true; }
echo "Rolling back the frontend release of ${SHA:0:7}: current → $PREV; worker builds from $BACKEND/frontend again"
if [ "${CONFIRM:-}" != "yes" ]; then
  read -r -p "Type YES to roll back the frontend: " a </dev/tty
  [ "$a" = "YES" ] || die "Cancelled."
fi

# ---- 1. Previous release, atomically ------------------------------------------------------
ln -sfn "$PREV" "$SITE_DIR/.current.rollback" && mv -T "$SITE_DIR/.current.rollback" "$SITE_DIR/current"
[ "$(readlink -f "$SITE_DIR/current")" = "$PREV" ] || die "current does not point at $PREV."
echo "  current → $PREV"

# ---- 2. Worker back to the b2d01ac frontend -------------------------------------------------
rm -f "$DROPIN"
systemctl daemon-reload
systemctl restart "$WORKER_UNIT"
sleep "$CHECK_SLEEP"
systemctl is-active --quiet "$WORKER_UNIT" || die "$WORKER_UNIT is not running after the rollback (journalctl -u $WORKER_UNIT)."
! env_files "$WORKER_UNIT" | grep -qxF "$FE/.deploy-frontend.env" || die "the worker still loads $FE/.deploy-frontend.env."
echo "  $WORKER_UNIT restarted without the frontend override"

# ---- 3. Rebuild with the previous frontend (keeps content published since) -----------------
if [ "$REBUILD" = yes ]; then
  run_flask() {
    ( while read -r f; do [ -n "$f" ] || continue; set -a
        # shellcheck disable=SC1090
        . "$f"; set +a
      done < <(env_files "$WORKER_UNIT")
      export FLASK_CONFIG=${FLASK_CONFIG:-production}
      cd "$BACKEND/backend" && runuser -u "$SVC_USER" -- "$VENV/bin/flask" --app wsgi "$@" )
  }
  JOB=$(run_flask publish request --reason frontend_rollback | sed -nE 's/.*job ([0-9]+).*/\1/p')
  [ -n "$JOB" ] || die "could not queue a rebuild (the previous release is live; publish from the admin later)."
  status=""
  for _ in $(seq 1 150); do
    status=$(run_flask publish status | awk -v j="#$JOB" '$1 == j {print $2}')
    case "$status" in succeeded | failed | cancelled) break ;; esac
    sleep "$((CHECK_SLEEP * 5))"
  done
  if [ "$status" = succeeded ]; then
    NOW=$(readlink -f "$SITE_DIR/current")
    if grep -rqs "$RELEASE_MARKER" "$NOW/assets"; then
      ln -sfn "$PREV" "$SITE_DIR/.current.rollback" && mv -T "$SITE_DIR/.current.rollback" "$SITE_DIR/current"
      die "the rebuild still contains the new frontend; current was put back on $PREV."
    fi
    echo "  rebuilt with the previous frontend: $NOW (job $JOB)"
  else
    echo "  rebuild job $JOB ended as '${status:-timeout}'; $PREV stays live (publish again from the admin later)."
  fi
fi

for path in / /quotes /articles /sitemap.xml; do printf '  %-14s %s\n' "$path" "$(http_code -L "$SITE_URL$path")"; done
mv "$STATE" "$STATE_DIR/production-frontend-rolledback-${SHA:0:7}.state"
echo "ROLLED BACK. Live: $(readlink -f "$SITE_DIR/current"). The frontend checkout $FE is kept (not in use)."
