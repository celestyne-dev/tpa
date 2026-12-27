#!/usr/bin/env bash
# =========================================================================================
# TPA Commerce Studio 2027: READ-ONLY production verification and USD readiness report.
# Run as root on the VPS after production-deploy.sh. Not run by Claude.
#
#   EXPECTED_SHA=<merged commit> bash verify-commerce-studio.sh
#
# Changes nothing: it reads the deployment record, systemd state, git checkouts, public
# pages and the database (SELECT only, in a read-only transaction). No secret is printed:
# database settings reach psql through PG* variables and only the Paystack key's mode
# (test/live) is shown. Exit code 0 when every check passes.
# =========================================================================================
set -Euo pipefail
export LC_ALL=C
STATE=${STATE:-/etc/tpa-studio/production.state}
EXPECTED_REVISION=b3f6d2a8c041
API_UNIT=tpa-production-api.service
WORKER_UNIT=tpa-publish-worker.service
IMG_UNIT=tpa-production-quote-images.service
OTHER_API_UNIT=tpa-staging-api.service
API=http://127.0.0.1:8101/api/v1
FAIL=0
ok() { echo "  OK    $*"; }
bad() { echo "  FAIL  $*"; FAIL=1; }
note() { echo "  NOTE  $*"; }
val() { { grep -E "^$1=" "$STATE" 2>/dev/null || true; } | tail -1 | cut -d= -f2- | sed -E 's/^"(.*)"$/\1/'; }
g() { local d=$1; shift; git -c safe.directory="$d" -c safe.directory="$d/.git" -C "$d" "$@"; }
code() { local c; c=$(curl -s -o /dev/null -w '%{http_code}' --max-time 20 "$@" || true); echo "${c:-000}"; }
prop() { systemctl show -p "$2" --value "$1" 2>/dev/null || true; }
env_files() { prop "$1" EnvironmentFiles | grep -oE '[^ ]+ \(ignore_errors=(yes|no)\)' | awk '{print $1}' | sed 's/^-//' || true; }
env_value() {
  [ -f "$2" ] || return 0
  { grep -E "^[[:space:]]*(export[[:space:]]+)?$1=" "$2" || true; } | tail -1 | cut -d= -f2- \
    | sed -E -e 's/^[[:space:]]+//' -e 's/[[:space:]]+$//' -e "s/^\"(.*)\"$/\1/" -e "s/^'(.*)'$/\1/"
}
unit_value() { # KEY UNIT CHECKOUT
  local v="" f x
  while read -r f; do x=$(env_value "$1" "$f"); [ -z "$x" ] || v=$x; done < <(env_files "$2")
  [ -n "$v" ] || v=$(env_value "$1" "$3/backend/.env")
  echo "$v"
}
pg_env() {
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
sql() { ( pg_env "$DBURL"; PGOPTIONS="-c default_transaction_read_only=on" psql -X -v ON_ERROR_STOP=1 -tA -F ' | ' -c "$1" ) 2>/dev/null | tr -d '\r'; }

[ "$(id -u)" -eq 0 ] || { echo "Run as root (sudo -i)."; exit 2; }
[ -f "$STATE" ] || { echo "No deployment record at $STATE."; exit 2; }
SHA=$(val SHA); NEW=$(val NEW); OLD=$(val OLD); SITE_URL=$(val SITE_URL)
NEW_RELEASE=$(val NEW_RELEASE); PREVIOUS_RELEASE=$(val PREVIOUS_RELEASE); SITE_DIR=$(val SITE_DIR)
EXPECTED_SHA=${EXPECTED_SHA:-$SHA}

echo "== Backend release"
[ "$SHA" = "$EXPECTED_SHA" ] && ok "deployment record is for $EXPECTED_SHA" || bad "record is for '$SHA', expected $EXPECTED_SHA"
[ "$(g "$NEW" rev-parse HEAD 2>/dev/null)" = "$EXPECTED_SHA" ] && ok "$NEW is at ${EXPECTED_SHA:0:12}" || bad "$NEW is not at $EXPECTED_SHA"
g "$NEW" diff --quiet HEAD -- backend frontend deploy 2>/dev/null && ok "$NEW has no local changes" || bad "$NEW has local changes"
( cd "$NEW/deploy/commerce-studio" && sha256sum --quiet -c SHA256SUMS ) >/dev/null 2>&1 && ok "deployment scripts match SHA256SUMS" || bad "deployment scripts do not match SHA256SUMS"
for u in "$API_UNIT" "$WORKER_UNIT" "$IMG_UNIT"; do
  systemctl is-active --quiet "$u" && ok "$u active" || bad "$u not active"
  [[ "$(prop "$u" WorkingDirectory)" == "$NEW"* ]] && ok "$u runs from $NEW" || bad "$u runs from $(prop "$u" WorkingDirectory)"
done
rel=$(curl -fsS --max-time 20 "$API/health" | python3 -c 'import json,sys; print((json.load(sys.stdin).get("data") or {}).get("release",""))' 2>/dev/null || true)
[ "$rel" = "${EXPECTED_SHA:0:12}" ] && ok "API /health reports ${EXPECTED_SHA:0:12}" || bad "API /health reports '$rel'"
[ -n "$OLD" ] && [ -d "$OLD" ] && ok "previous backend kept for rollback: $OLD" || bad "previous backend $OLD missing"

echo "== Frontend release and publishing worker"
FRONTEND_DIR=$(unit_value FRONTEND_DIR "$WORKER_UNIT" "$NEW")
[[ "$FRONTEND_DIR" == "$NEW/frontend" ]] && ok "publishing worker builds the Commerce Studio frontend ($FRONTEND_DIR)" \
  || bad "publishing worker builds '$FRONTEND_DIR' (expected $NEW/frontend): CMS publications would use an old frontend"
REL=$(readlink -f "$SITE_DIR/current")
[ -f "$REL/index.html" ] && ok "live release: $REL" || bad "live release missing ($REL)"
[ "$REL" = "$NEW_RELEASE" ] && ok "live release is the one the deployment made" || note "live release differs from $NEW_RELEASE (normal after a CMS publication)"
for marker in "Commerce Studio" "Quotes Studio" "collection-newsletter"; do
  grep -rqs "$marker" "$REL/assets" && ok "live release contains: $marker" || bad "live release lacks: $marker"
done
for p in shop learning-paths quotes affirmations; do
  [ -f "$REL/$p/index.html" ] && ok "/$p prerendered" || bad "/$p not prerendered"
done
badperm=$(find "$REL" \( -type d ! -perm 755 \) -o \( -type f ! -perm 644 \) 2>/dev/null | head -1)
[ -z "$badperm" ] && ok "release permissions 755/644" || bad "permissions: $badperm"
[ -d "$PREVIOUS_RELEASE" ] && ok "previous release kept: $PREVIOUS_RELEASE" || bad "previous release missing"

echo "== Database (read-only)"
DBURL=$(unit_value DATABASE_URL "$API_UNIT" "$NEW")
[ -n "$DBURL" ] || bad "DATABASE_URL not found for $API_UNIT"
REV=$(sql "SELECT version_num FROM alembic_version")
[ "$REV" = "$EXPECTED_REVISION" ] && ok "database revision $REV" || bad "database revision '$REV' (expected $EXPECTED_REVISION)"
[ "$(sql "SELECT current_database()")" = "tpa_production" ] && ok "connected to tpa_production" || bad "unexpected database"
OTHER_DB=$(unit_value DATABASE_URL "$OTHER_API_UNIT" /nonexistent)
if [ -n "$OTHER_DB" ]; then
  [ "$OTHER_DB" != "$DBURL" ] && ok "staging uses a different database URL (isolated)" || bad "staging and production share a DATABASE_URL"
fi

echo "== Quote image worker"
WUSER=$(prop "$IMG_UNIT" User); WUSER=${WUSER:-root}
WFLASK=$(systemctl cat "$IMG_UNIT" 2>/dev/null | grep -E '^ExecStart=.' | tail -1 | cut -d= -f2- | awk '{print $1}' | sed -E 's/^[-@:+!]+//')
status=$( ( while read -r f; do set -a; . "$f" 2>/dev/null; set +a; done < <(env_files "$IMG_UNIT")
           export FLASK_CONFIG=${FLASK_CONFIG:-production}
           cd "$NEW/backend" && runuser -u "$WUSER" -- "$WFLASK" --app wsgi quotes image-worker-status ) 2>/dev/null | tail -1)
python3 -c 'import json,sys; d=json.loads(sys.argv[1]); sys.exit(0 if d.get("alive") and str(d.get("release","")).startswith(sys.argv[2]) else 1)' "$status" "${EXPECTED_SHA:0:12}" 2>/dev/null \
  && ok "image worker alive with release ${EXPECTED_SHA:0:12}" || bad "image worker heartbeat: ${status:-none}"

echo "== Public site, shop, cart and checkout"
for p in / /articles /quotes /affirmations /courses /learning-paths /shop /cart /checkout /sitemap.xml /robots.txt; do
  c=$(code -L "$SITE_URL$p"); [ "$c" = 200 ] && ok "$p 200" || bad "$p $c"
done
PRODUCT=$(grep -oE "$SITE_URL/shop/[a-z0-9-]+" "$REL/sitemap.xml" 2>/dev/null | grep -vE '/shop/(collections|category)' | head -1)
if [ -n "$PRODUCT" ]; then
  c=$(code -L "$PRODUCT"); [ "$c" = 200 ] && ok "product page $PRODUCT 200" || bad "product page $PRODUCT $c"
  slug=${PRODUCT##*/}
  c=$(code "$SITE_URL/api/v1/shop/products/$slug"); [ "$c" = 200 ] && ok "product API for $slug 200" || bad "product API for $slug $c"
else
  note "no product in the sitemap to check"
fi
for p in /api/v1/products /api/v1/shop/status /api/v1/health; do
  c=$(code "$SITE_URL$p"); [ "$c" = 200 ] && ok "$p 200" || bad "$p $c"
done
c=$(curl -s -o /dev/null -w '%{http_code}' --max-time 20 -H 'Content-Type: application/json' -d '{"items":[],"currency":"USD"}' "$SITE_URL/api/v1/cart/quote" || true)
[[ "$c" == 200 || "$c" == 400 ]] && ok "/api/v1/cart/quote answers ($c)" || bad "/api/v1/cart/quote $c"
SHOP=$(curl -fsS --max-time 20 "$SITE_URL/api/v1/shop/status" 2>/dev/null || true)
OPEN=$(python3 -c 'import json,sys; d=json.loads(sys.argv[1]).get("data") or {}; print(str(d.get("open")).lower(), d.get("mode"), ",".join(d.get("currencies") or []) or "none", ",".join(d.get("unavailable_currencies") or []) or "none")' "$SHOP" 2>/dev/null || echo "unknown")
read -r OPEN_FLAG MODE PAYABLE UNPAYABLE <<< "$OPEN"
[ "$OPEN_FLAG" = false ] && ok "public checkout closed for anonymous visitors (mode $MODE)" || bad "public checkout reported open: $OPEN"
echo "        payable currencies now: $PAYABLE · shown but not payable: $UNPAYABLE"

echo "== Anonymous access protection and private files"
for p in /api/v1/admin/articles /api/v1/admin/users /api/v1/admin/promotions /api/v1/admin/commerce/currency-migration \
         /api/v1/admin/commerce/funnel /api/v1/admin/orders /api/v1/admin/reports/revenue /api/v1/admin/quotes-studio/overview \
         /api/v1/account/library /api/v1/account/orders /api/v1/account/quotes/saved; do
  c=$(code "$SITE_URL$p"); [[ "$c" == 401 || "$c" == 403 ]] && ok "anonymous $p → $c" || bad "anonymous $p → $c"
done
c=$(code "$SITE_URL/api/v1/downloads/not-a-real-token"); [[ "$c" =~ ^4 ]] && ok "download link without a valid token → $c" || bad "download without token → $c"
for p in /.env /backend/.env /backend/.worker.env /frontend/.env /.git/HEAD /redirects.json /prerender-manifest.json; do
  t=$(mktemp); c=$(curl -s -o "$t" -w '%{http_code}' --max-time 20 "$SITE_URL$p" || true)
  if [ "$c" = 200 ] && ! head -c 2048 "$t" | grep -qi '<html'; then bad "$p is publicly readable"; else ok "$p not readable"; fi; rm -f "$t"
done
PF=$(unit_value PRODUCT_FILES_ROOT "$API_UNIT" "$NEW"); PF=${PF:-$NEW/backend/instance/product-files}
case "$(realpath -m "$PF")/" in "$(realpath -m "$SITE_DIR")"/*) bad "private product files are inside the public site directory";; *) ok "private product files are outside the public site ($PF)";; esac

echo "== Payment safety and test/live isolation"
KEYMODE=$(unit_value PAYSTACK_SECRET_KEY "$API_UNIT" "$NEW" | cut -c1-8)
case "$KEYMODE" in sk_test_) KEYMODE=test;; sk_live_) KEYMODE=live;; "") KEYMODE=unset;; *) KEYMODE=unknown;; esac
echo "        Paystack key mode: $KEYMODE (the key itself is not shown)"
[ "$KEYMODE" != live ] && ok "no live Paystack key configured" || note "a live Paystack key is configured"
LIVE_ALLOWED=$(unit_value PAYMENTS_LIVE_ALLOWED "$API_UNIT" "$NEW")
[[ "${LIVE_ALLOWED,,}" != true ]] && ok "live payment activation not allowed (PAYMENTS_LIVE_ALLOWED=${LIVE_ALLOWED:-unset})" || bad "PAYMENTS_LIVE_ALLOWED=true"
BILLING=$(unit_value MEMBERSHIP_BILLING_MODE "$API_UNIT" "$NEW")
echo "        MEMBERSHIP_BILLING_MODE=${BILLING:-unset} (live recurring billing is refused in code)"
SETTING() { sql "SELECT coalesce((SELECT value::text FROM site_settings WHERE key = '$1'), 'unset')"; }
CMODE=$(SETTING payments.checkout_mode)
[[ "$CMODE" != '"live"' ]] && ok "checkout mode: $CMODE" || bad "checkout mode is live"
echo "        payments.currencies: $(SETTING payments.currencies)"
echo "        payments.currency_confirmations: $(SETTING payments.currency_confirmations)"
CEIL=$(unit_value CHARGE_CURRENCIES "$API_UNIT" "$NEW"); echo "        CHARGE_CURRENCIES: ${CEIL:-unset (default USD,KES)}"
LIVE_ORDERS=$(sql "SELECT count(*) FROM orders WHERE mode = 'live'")
echo "        orders by mode: $(sql "SELECT string_agg(mode || '=' || n, ', ') FROM (SELECT mode, count(*) n FROM orders GROUP BY mode) x")"
[ "${LIVE_ORDERS:-0}" = 0 ] && ok "no live orders exist (test mode only so far)" || note "$LIVE_ORDERS live orders exist"
MISMATCH=$(sql "SELECT count(*) FROM payment_attempts a JOIN orders o ON o.id = a.order_id WHERE a.mode <> o.mode")
[ "${MISMATCH:-0}" = 0 ] && ok "no payment attempt has a different mode from its order" || bad "$MISMATCH payment attempts differ in mode from their order"
SUBMIX=$(sql "SELECT count(*) FROM customer_subscriptions s JOIN membership_provider_plans p ON p.id = s.provider_plan_id WHERE s.mode <> p.mode")
[ "${SUBMIX:-0}" = 0 ] && ok "no membership is linked to a plan of the other mode" || bad "$SUBMIX memberships mix test and live"
REALTEST=$(sql "SELECT count(*) FROM orders o JOIN customers c ON c.id = o.customer_id WHERE o.mode = 'test' AND o.status IN ('paid','partially_refunded','refunded') AND NOT c.is_test_account AND NOT o.is_guest")
[ "${REALTEST:-0}" = 0 ] && ok "test payments were made only by test accounts" || note "$REALTEST paid test orders belong to accounts not marked as test (review them)"

echo "== USD catalogue settings and readiness (nothing is changed)"
echo "        shop.primary_currency: $(SETTING shop.primary_currency) (unset = USD default)"
echo "        shop.secondary_currency: $(SETTING shop.secondary_currency) (unset = none)"
PAID_USD="EXISTS (SELECT 1 FROM product_prices u WHERE u.product_id = p.id AND u.currency = 'USD' AND u.kind = 'regular' AND u.is_active)"
echo "        published paid products without a USD price: $(sql "SELECT count(*) FROM products p WHERE p.status = 'published' AND p.pricing_model = 'paid' AND NOT $PAID_USD") of $(sql "SELECT count(*) FROM products p WHERE p.status = 'published' AND p.pricing_model = 'paid'")"
echo "        temporarily unavailable until a USD price is set (on sale, no USD price):"
sql "SELECT '          - ' || p.title || ' [' || p.product_type || ']' FROM products p WHERE p.status = 'published' AND p.pricing_model = 'paid' AND p.sales_status = 'on_sale' AND NOT $PAID_USD ORDER BY p.title" | sed '/^$/d' || true
echo "        published membership plans without an active USD price: $(sql "SELECT count(*) FROM membership_plans m WHERE m.status = 'published' AND NOT EXISTS (SELECT 1 FROM membership_plan_prices x WHERE x.plan_id = m.id AND x.currency = 'USD' AND x.status = 'active')") of $(sql "SELECT count(*) FROM membership_plans WHERE status = 'published'")"
echo "        paid courses without a valid USD purchase price: $(sql "SELECT count(*) FROM courses c LEFT JOIN products p ON p.id = c.product_id WHERE c.status = 'published' AND c.access_type = 'premium' AND (p.id IS NULL OR NOT $PAID_USD)") of $(sql "SELECT count(*) FROM courses WHERE status = 'published' AND access_type = 'premium'")"
echo "        historical KES transactions (kept as they are):"
sql "SELECT '          - ' || o.mode || ' ' || t.kind || ': ' || count(*) || ' (' || to_char(sum(t.amount_minor) / 100.0, 'FM999999990.00') || ' KES)' FROM payment_transactions t JOIN orders o ON o.id = t.order_id WHERE t.currency = 'KES' GROUP BY o.mode, t.kind ORDER BY 1" | sed '/^$/d' || true
echo "        KES orders by status: $(sql "SELECT coalesce(string_agg(status || '=' || n, ', '), 'none') FROM (SELECT status, count(*) n FROM orders WHERE currency = 'KES' GROUP BY status) x")"

echo "== SEO continuity"
for f in sitemap.xml robots.txt; do
  if [ -f "$PREVIOUS_RELEASE/$f" ] && cmp -s "$PREVIOUS_RELEASE/$f" "$REL/$f"; then ok "$f identical to the previous release"
  elif [ "$REL" != "$NEW_RELEASE" ]; then note "$f differs from the pre-deployment release (a CMS publication since is normal)"
  else bad "$f differs from the previous release"; fi
done
for p in / /shop /articles /quotes; do
  html=$(curl -fsS --max-time 20 "$SITE_URL$p" 2>/dev/null || true)
  grep -q 'rel="canonical"' <<< "$html" && grep -q '<title>' <<< "$html" && ok "$p has its title and canonical link" || bad "$p is missing its title or canonical"
done
grep -qi 'aggregateRating' "$REL/shop/index.html" 2>/dev/null && bad "shop page claims ratings" || ok "no rating or review claims in the shop page"

echo
if [ "$FAIL" -eq 0 ]; then echo "ALL CHECKS PASSED (nothing was changed)"; else
  echo "SOME CHECKS FAILED (nothing was changed). Rollback if needed: TARGET=production bash $NEW/deploy/commerce-studio/rollback-commerce-studio.sh"; fi
exit "$FAIL"
