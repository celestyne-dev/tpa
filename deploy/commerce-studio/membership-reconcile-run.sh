#!/usr/bin/env bash
# =========================================================================================
# Membership reconciliation: one run (started by tpa-membership-reconcile.service).
# Installed by install-membership-reconcile-timer.sh as
# /usr/local/lib/tpa-studio/membership-reconcile-run.sh. Not run by Claude.
#
# It always runs the code and environment the production API is running right now (read
# from systemd at each run), so a deployment or a rollback needs no change here. It runs
# `flask memberships reconcile` as the API's service user, which:
#   - starts grace periods for unpaid renewals and ends memberships whose grace or
#     cancellation date has passed (time-based; never extends paid access);
#   - confirms cancellations with Paystack, only for memberships of the mode (test or live)
#     of the configured keys, and retries webhooks that arrived early.
# It charges nothing, sends no marketing and never changes payment settings.
# It refuses to run unless the API runs a release that has the mode guard (Commerce Studio).
# =========================================================================================
set -Eeuo pipefail
export LC_ALL=C
API_UNIT=${API_UNIT:-tpa-production-api.service}
REQUIRED_PREFIX=${REQUIRED_PREFIX:-/var/www/tpa-production-commerce-}

die() { echo "membership-reconcile: $*" >&2; exit 1; }
prop() { systemctl show -p "$2" --value "$1" 2>/dev/null || true; }

systemctl is-active --quiet "$API_UNIT" || die "$API_UNIT is not active; nothing was run."
WD=$(prop "$API_UNIT" WorkingDirectory)
[[ "$WD" == "$REQUIRED_PREFIX"*/backend ]] \
  || die "$API_UNIT runs from '$WD', not a Commerce Studio release; nothing was run."
grep -qs "def _same_mode" "$WD/app/services/memberships/lifecycle.py" \
  || die "The running release has no test/live guard for reconciliation; nothing was run."
USER_=$(prop "$API_UNIT" User); [ -n "$USER_" ] && [ "$USER_" != root ] || die "$API_UNIT has no service user."
EXEC=$(systemctl cat "$API_UNIT" | grep -E '^ExecStart=.' | tail -1 | cut -d= -f2-)
BIN=$(awk '{print $1}' <<< "$EXEC" | sed -E 's/^[-@:+!]+//')
FLASK="$(dirname "$BIN")/flask"
[ -x "$FLASK" ] || die "No flask next to $BIN."
# "path (ignore_errors=yes|no)" per file, in systemd's order (optional files may be absent).
mapfile -t FILES < <(prop "$API_UNIT" EnvironmentFiles | grep -oE '[^ ]+ \(ignore_errors=(yes|no)\)')

(
  for entry in "${FILES[@]}"; do
    f=${entry%% *}; f=${f#-}
    if [ -r "$f" ]; then set -a; . "$f"; set +a  # shellcheck disable=SC1090
    elif [[ "$entry" != *"ignore_errors=yes"* ]]; then die "Environment file $f is missing."; fi
  done
  export FLASK_CONFIG=${FLASK_CONFIG:-production}
  cd "$WD" && exec runuser -u "$USER_" -- "$FLASK" --app wsgi memberships reconcile
)
