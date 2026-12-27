#!/usr/bin/env bash
# =========================================================================================
# Install (or remove) the hourly membership reconciliation timer on PRODUCTION.
# Run as root on the VPS, ONLY after the Commerce Studio release is live and verified.
# Separate from production-deploy.sh on purpose: it changes when memberships move to grace
# or end, so it is its own approval. Not run by Claude.
#
#   CONFIRM=yes bash install-membership-reconcile-timer.sh            # install + first run
#   bash install-membership-reconcile-timer.sh --status               # read-only
#   CONFIRM=yes bash install-membership-reconcile-timer.sh --remove   # stop + delete
#
# Writes only three files, each marked, and never touches the API, workers, the database
# schema, payment settings or any other unit:
#   /usr/local/lib/tpa-studio/membership-reconcile-run.sh
#   /etc/systemd/system/tpa-membership-reconcile.service
#   /etc/systemd/system/tpa-membership-reconcile.timer
# Live recurring billing is not enabled by this (that is Paystack + payment settings).
# =========================================================================================
set -Eeuo pipefail
umask 022
export LC_ALL=C
HERE=$(cd "$(dirname "$0")" && pwd)
UNIT_DIR=${UNIT_DIR:-/etc/systemd/system}
LIB_DIR=${LIB_DIR:-/usr/local/lib/tpa-studio}
NAME=tpa-membership-reconcile
MARK="# Membership reconciliation: written by deploy/commerce-studio/install-membership-reconcile-timer.sh"
API_UNIT=tpa-production-api.service

die() { echo; echo "STOP: $*" >&2; exit 1; }
confirm() {
  [ "${CONFIRM:-}" = "yes" ] && return 0
  local a; read -r -p "$1 Type YES to continue: " a </dev/tty; [ "$a" = "YES" ] || die "Cancelled; nothing changed."
}
ours() { [ ! -e "$1" ] || grep -qsF "$MARK" "$1"; }

case "${1:-}" in
  --status)
    systemctl list-timers "$NAME.timer" --all --no-pager || true
    systemctl status "$NAME.service" --no-pager -n 20 || true
    exit 0 ;;
  --remove)
    [ "$(id -u)" = 0 ] || die "Run as root."
    for f in "$UNIT_DIR/$NAME.service" "$UNIT_DIR/$NAME.timer" "$LIB_DIR/membership-reconcile-run.sh"; do
      ours "$f" || die "$f exists but was not written by this script; nothing changed."
    done
    confirm "Stop and remove the membership reconciliation timer?"
    systemctl disable --now "$NAME.timer" 2>/dev/null || true
    rm -f "$UNIT_DIR/$NAME.service" "$UNIT_DIR/$NAME.timer" "$LIB_DIR/membership-reconcile-run.sh"
    systemctl daemon-reload
    echo "Removed. Memberships still expire on time by themselves; statuses and emails wait for the next manual run."
    exit 0 ;;
  "") ;;
  *) die "Unknown option $1" ;;
esac

[ "$(id -u)" = 0 ] || die "Run as root."
( cd "$HERE" && sha256sum --quiet -c SHA256SUMS ) || die "Deployment scripts do not match SHA256SUMS."
systemctl is-active --quiet "$API_UNIT" || die "$API_UNIT is not active."
WD=$(systemctl show -p WorkingDirectory --value "$API_UNIT")
[[ "$WD" == /var/www/tpa-production-commerce-*/backend ]] \
  || die "Production does not run a Commerce Studio release ($WD). Deploy and verify it first."
for f in "$UNIT_DIR/$NAME.service" "$UNIT_DIR/$NAME.timer" "$LIB_DIR/membership-reconcile-run.sh"; do
  ours "$f" || die "$f exists but was not written by this script; nothing changed."
done
confirm "Install the hourly membership reconciliation timer (first run now)?"

install -d -m 0755 "$LIB_DIR"
{ head -n 1 "$HERE/membership-reconcile-run.sh"; echo "$MARK"; tail -n +2 "$HERE/membership-reconcile-run.sh"; } \
  > "$LIB_DIR/membership-reconcile-run.sh.new"
chmod 0755 "$LIB_DIR/membership-reconcile-run.sh.new"
mv -f "$LIB_DIR/membership-reconcile-run.sh.new" "$LIB_DIR/membership-reconcile-run.sh"
cat > "$UNIT_DIR/$NAME.service" <<UNIT
$MARK
[Unit]
Description=Think Positive Always: reconcile membership subscriptions
After=network-online.target postgresql.service $API_UNIT
Wants=network-online.target

[Service]
Type=oneshot
ExecStart=$LIB_DIR/membership-reconcile-run.sh
TimeoutStartSec=15min
PrivateTmp=true
UNIT
cat > "$UNIT_DIR/$NAME.timer" <<UNIT
$MARK
[Unit]
Description=Run $NAME hourly

[Timer]
OnCalendar=hourly
RandomizedDelaySec=300
Persistent=true

[Install]
WantedBy=timers.target
UNIT
systemctl daemon-reload
echo "First run (output below)…"
if ! systemctl start "$NAME.service"; then
  journalctl -u "$NAME.service" -n 30 --no-pager || true
  die "The first run failed; the timer was NOT enabled. Remove with --remove or fix and rerun."
fi
journalctl -u "$NAME.service" -n 5 --no-pager -o cat | grep -E "^Memberships:" | tail -1 || true
systemctl enable --now "$NAME.timer"
systemctl list-timers "$NAME.timer" --no-pager
echo "Installed. Status: bash $0 --status   Remove: CONFIRM=yes bash $0 --remove"
