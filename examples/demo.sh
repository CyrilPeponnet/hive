#!/usr/bin/env bash
# An example hive: "Tally", a small invoicing product with four repositories,
# as it looks after a few weeks of a coding agent and a person working on it.
#
# The agent wrote most of it while doing ordinary tasks: a slow endpoint it
# measured, a double receipt it traced, a one-cent bug it fixed. Each changed a
# convention the repositories are based on. The repository the agent was in has
# caught up each time; the others have not, which is what the hive is for.
#
#   examples/demo.sh ~/hive-demo
#   hive --hive ~/hive-demo            # where it stands
#   hive --hive ~/hive-demo serve      # the same, in the browser
set -euo pipefail
DEST="${1:?usage: demo.sh <new-hive-directory>}"
HERE="$(cd "$(dirname "$0")" && pwd)"
export HIVE_HOME="$DEST"
AGENT="claude-code/2.1"

h() { hive "$@" >/dev/null; }
show() { python3 "$HERE/_capture.py" show "$@" </dev/null; }   # a person reads
# at <date> <who>: when the next steps happen, and who takes them
at() {
  export HIVE_NOW="$1T09:00:00Z" GIT_AUTHOR_DATE="$1T09:00:00Z" GIT_COMMITTER_DATE="$1T09:00:00Z"
  export HIVE_TRIGGER="$2"
}
# add <topic/name> <title> [hive add options…]   (text on stdin)
add() { local at="$1" title="$2"; shift 2; h add - "${at%/*}/" --name "${at##*/}" --title "$title" "$@"; }

at 2026-10-01 human:you
hive init >/dev/null

# ── The product and the things it talks to ───────────────────────────────────
h edit tally/ --content - <<'MD'
Invoicing for freelancers and small studios: create invoices, send them, get paid by card.
Four repositories: tally/api/ (FastAPI + Postgres, the only thing that touches the database),
tally/web/ (Next.js dashboard), tally/mobile/ (Expo app) and tally/worker/ (emails, PDFs, Stripe webhooks).
MD

at 2026-10-01 "$AGENT"
add tally/data/postgres "Postgres schema notes" --source "migrations/ and \d+ invoices on staging" <<'MD'
- `invoices(id uuid, account_id, number, status, total_minor bigint, currency char(3), issued_on date, created_at timestamptz)`
- `line_items(id, invoice_id, description, quantity numeric(12,3), unit_price_minor bigint)`
- Index `invoices_account_created_idx (account_id, created_at desc, id desc)`: every list endpoint orders by this.
- The largest account has ~180k invoices; most have under 500.
MD
add tally/payments/stripe "Stripe integration" \
  --source "tally-api/app/payments/stripe_client.py and the Stripe dashboard webhook config" <<'MD'
Pinned API version: `2025-11-20`.

Webhook events we act on:

- `invoice.payment_succeeded`: mark the invoice paid, send the receipt.
- `invoice.payment_failed`: mark it overdue, email the customer.
- `charge.refunded`: reopen the invoice.

Amounts arrive in minor units in `amount_paid`. The event id is `event.id`.
MD

at 2026-10-01 human:you
add tally/data/northwind "Customer: Northwind Studio" --source "Northwind contract, renewal in March" <<'MD'
~180k invoices, 40 seats. Contract renewal in March.

They need: an invoice list that stays fast at their size, and CSV export of a full year.
MD

# ── Conventions every repository follows ─────────────────────────────────────
add tally/contract/errors "API error envelope" <<'MD'
```json
{"error": {"code": "invoice_not_found", "message": "No invoice with that id.", "field": null}}
```

- `code` is snake_case and stable: clients switch on it, never on `message`.
- Validation errors set `field` to the offending JSON path.
- 4xx only for things the caller can fix; anything else is a 500 with `code: internal`.
MD
add tally/contract/auth-sessions "Auth sessions" @security @pinned <<'MD'
- Access token: 15 minutes, `HttpOnly; Secure; SameSite=Lax` cookie named `tally_at`.
- Refresh token: 30 days, rotated on every use; reuse of an old one revokes the whole family.
- Mobile stores the refresh token in the platform keychain, nowhere else.
- A 401 with `code: token_expired` means refresh and retry once. Any other 401 means sign out.
MD
add tally/contract/pagination "List pagination" @pagination --based-on tally/contract/errors <<'MD'
Offset pagination.

- Request: `?page=3&per_page=50` (`per_page` max 100, default 25).
- Response: `{"items": [...], "page": 3, "per_page": 50, "total": 1234}`.
- Clients show page numbers and a total count.
- A page past the end returns an empty `items`, not an error.
MD
add tally/data/timestamps "Dates and times" <<'MD'
- Instants (`created_at`, `paid_at`) are `timestamptz`, sent as ISO 8601 with `Z`.
- `issued_on` and `due_on` are **dates**, not instants: "due 30 June" means 30 June where the
  account is, so they are stored as `date` and never shifted by the viewer's timezone.
MD
add tally/data/migrations "Database migrations" --based-on tally/data/postgres <<'MD'
1. **Expand**: add the new column or table, nullable, in its own deploy.
2. **Migrate**: backfill in batches of 5k; write to both shapes.
3. **Contract**: drop the old shape only after a full release with nothing reading it.

`CREATE INDEX` is always `CONCURRENTLY`.
MD

at 2026-10-02 "$AGENT"
add tally/contract/idempotency "Idempotency" @payments @stripe-upgrade --based-on tally/payments/stripe <<'MD'
**Client requests.** Any POST that creates something accepts `Idempotency-Key`. The first
response is stored for 24h and replayed for the same key.

**Stripe webhooks.** Stripe delivers at least once. Before acting on an event, insert
`event.id` into `processed_webhooks`; a unique violation means it was already handled:
return 200 and do nothing. Handlers key off `invoice.payment_succeeded`.
MD
add tally/data/money "Money" @payments @pinned @rounding \
  --source "the cent drift bug: float totals differed from the sum of lines" <<'MD'
- Store and transmit money as an integer count of minor units (`total_minor: 12999`) plus an
  ISO 4217 `currency`. No floats anywhere, including in JSON.
- Arithmetic happens on integers. Convert to a decimal string only to display.
- Never add amounts in different currencies; that is a bug, not a conversion.
MD
add tally/testing/integration "Integration tests" --based-on tally/data/postgres \
  --source "tally-api/tests/conftest.py; a mocked-DB test had passed while the real query failed" <<'MD'
- `pytest` starts Postgres 16 in a container once per session; each test runs in a
  transaction that is rolled back.
- Stripe is `stripe-mock` on port 12111, never the live or test-mode API.
- Run one file: `pytest tests/test_invoices.py -q`. The whole suite takes about 40s.
MD
add tally/ui/tables "List views" @pagination --based-on tally/contract/pagination \
  --source "tally-web/components/DataTable.tsx" <<'MD'
- `DataTable` owns paging: it requests `page` and `per_page` and renders numbered pages
  with the total count in the footer ("1–50 of 1,234").
- Sorting and filters reset to page 1.
- Mobile uses the same hook with `per_page=25` and a "Load more" button.
MD
add tally/ui/money-display "Showing money" @payments @rounding --based-on tally/data/money \
  --source "tally-web/lib/money.ts, tally-mobile/src/lib/money.ts" <<'MD'
`formatMoney(minor, currency, locale)` is the only place an amount becomes text.

- Uses `Intl.NumberFormat(locale, {style: "currency", currency})`.
- Divides by the currency's own exponent (JPY has 0 decimals, KWD has 3), not always 100.
- Line totals shown in the invoice editor are computed client-side for instant feedback.
MD

# ── The four repositories, and what each is based on ─────────────────────────────────────────────────
# Each repository is a folder that uses its topic (hive use), here in a scratch
# directory, since the repositories themselves are not part of the example.
REPOS="$(mktemp -d)"
trap 'rm -rf "$REPOS"' EXIT
repo() {  # repo <name> <its summary> <what it is based on…>
  local name="$1" standing="$2"; shift 2
  mkdir -p "$REPOS/$name"
  (cd "$REPOS/$name" && h use "tally/$name/" && h edit "tally/$name/" "$standing" \
    && h add "tally-$name follows the shared conventions" --name conventions \
       --title "What tally-$name is based on" $(printf -- '--based-on %s ' "$@"))
}
at 2026-10-03 "$AGENT"
repo api "FastAPI service: the only thing that talks to Postgres" \
  tally/contract/errors tally/contract/pagination tally/contract/auth-sessions tally/contract/idempotency \
  tally/data/money tally/data/timestamps tally/data/migrations tally/testing/integration \
  tally/payments/stripe tally/data/postgres
repo web "Next.js dashboard" \
  tally/contract/errors tally/contract/pagination tally/contract/auth-sessions tally/data/money \
  tally/data/timestamps tally/ui/tables tally/ui/money-display
repo mobile "Expo app: invoice from your phone" \
  tally/contract/errors tally/contract/pagination tally/contract/auth-sessions tally/data/money \
  tally/data/timestamps tally/ui/tables tally/ui/money-display
repo worker "Background jobs: email, PDFs, Stripe webhooks" \
  tally/contract/idempotency tally/data/money tally/data/timestamps \
  tally/testing/integration tally/payments/stripe

# ── 1. A slow endpoint ───────────────────────────────────────────────────────
# The agent measures it, the team decides, the agent changes the API and the
# convention. The web and mobile apps still page the old way.
at 2026-11-04 human:you
h add https://use-the-index-luke.com/no-offset "Why keyset pagination stays fast: read before we decide" \
  @todo @pagination tally/contract/ --name read-keyset

at 2026-11-04 "$AGENT"
h add "Measure the invoice list endpoint at Northwind's size" @todo @pagination tally/contract/ --name measure
add tally/contract/invoice-list-slow "Invoice list is slow for large accounts" @pagination \
  --source tally/data/postgres --source "EXPLAIN ANALYZE on staging, account with 180k invoices, page 3000" <<'MD'
Task: "the invoice list feels slow for Northwind".

- `OFFSET 149950 LIMIT 50` scans and discards 150k index entries: 840ms p95.
- The same query with a keyset condition on `(created_at, id)` uses the existing index: 9ms.
- `SELECT count(*)` for the footer total costs another 120ms on its own.

Offset pagination cannot be made fast here. Keyset (cursor) pagination can, with the index
we already have.
MD
h done tally/contract/measure "840ms p95 with OFFSET, 9ms with a keyset condition on the existing index"
h done tally/contract/read-keyset "Keyset pagination needs a unique, indexed sort key. Ours is (created_at, id), which invoices_account_created_idx already covers: no new index."

at 2026-11-05 human:you
add tally/contract/cursor-pagination "Move list endpoints to cursor pagination" @pagination \
  --based-on tally/contract/invoice-list-slow <<'MD'
Decided in review of the finding.

- All list endpoints move to cursors. No more `total`: nobody could say what it was for at 180k rows.
- The API keeps accepting `page` for one release, then returns `code: pagination_unsupported`.
- Web and mobile have to change their table components.
MD

at 2026-11-06 "$AGENT"
h edit tally/contract/pagination --source tally/contract/cursor-pagination \
  --source "measured 840ms -> 9ms on the 180k-invoice account" --content - <<'MD'
Cursor pagination.

- Request: `?limit=50&cursor=<opaque>` (`limit` max 100, default 25). No cursor means the first page.
- Response: `{"items": [...], "next_cursor": "..." | null}`. `null` means there is no more.
- There is **no total count** and no page numbers: clients show "Load more" or infinite scroll.
- A cursor is opaque and expires after 24h; an expired or malformed one is a 400 with
  `code: invalid_cursor`: start again from the first page.
- `page` and `per_page` are accepted until release 2.9, then rejected with
  `code: pagination_unsupported`.
MD
h add "Move all six list endpoints in tally-api to cursors" @todo @pagination tally/api/ --name cursors \
  --based-on tally/contract/cursor-pagination
h done tally/api/cursors "tally-api PR #212 merged; 14 pagination tests pass"
h add "A cursor is base64 of (created_at, id) signed with the API key id. Do not parse it in a client: the format will change when we add sort options." \
  tally/api/ @pagination --source "tally-api/app/pagination.py"
h add "Return an approximate total from pg_class.reltuples" @todo @pagination tally/api/ --name approx-total
h done tally/api/approx-total "Off by up to 30% on small accounts (12 accounts on staging): there is no total." --ruled-out
(cd "$REPOS/api" && h keep tally/api/conventions "tally-api PR #212: keyset queries on all 6 list endpoints; tests/test_pagination.py 14 passed")
h add "Move the DataTable to cursors: drop page numbers and the total" @todo @pagination tally/web/ \
  --based-on tally/contract/pagination
h add "Move the list hook to cursors" @todo @pagination tally/mobile/ --based-on tally/contract/pagination

# ── 2. A double receipt ──────────────────────────────────────────────────────
# The agent traces it to a replayed webhook, then, a few days later, upgrades
# Stripe, which renames the event the handlers key off. The API is done; the
# worker and the idempotency note are not.
at 2026-11-12 "$AGENT"
add tally/payments/duplicate-receipt "A customer received two receipts for one payment" @stripe-upgrade \
  --source "worker logs 2026-11-12 09:14-09:16 UTC; Stripe event evt_1QK…7f delivered twice" <<'MD'
The worker took 11s to render a PDF inside the webhook handler. Stripe timed out at 10s and
retried; both deliveries marked the invoice paid and both sent a receipt.

Fixed by recording `event.id` before acting (the idempotency convention) and moving PDF
rendering out of the handler.
MD

at 2026-11-17 "$AGENT"
h add "Upgrade tally-api to Stripe API 2026-09-30" @todo @stripe-upgrade tally/api/ --name stripe-upgrade
add tally/payments/stripe-renamed "Stripe 2026-09-30 renamed the paid event" @stripe-upgrade \
  --source "Stripe upgrade guide for 2026-09-30" <<'MD'
Stripe is retiring the version we pinned. Upgrading changes two things we rely on:

- `invoice.payment_succeeded` is no longer sent; the event is `invoice.paid`.
- The amount moved from `amount_paid` to `amount_paid_minor`.
MD
h edit tally/payments/stripe --source tally/payments/stripe-renamed --source "tally-api PR #231 merged 2026-11-17" \
  --content - <<'MD'
Pinned API version: `2026-09-30`.

Webhook events we act on:

- `invoice.paid`: mark the invoice paid, send the receipt. (Was `invoice.payment_succeeded`
  before the upgrade; that event is no longer sent.)
- `invoice.payment_failed`: mark it overdue, email the customer.
- `charge.refunded`: reopen the invoice.

Amounts arrive in minor units in `amount_paid_minor`. The event id is `event.id`.
MD
h done tally/api/stripe-upgrade "tally-api PR #231 merged; 31 payment tests pass on stripe-mock"
(cd "$REPOS/api" && h keep tally/api/conventions "tally-api PR #231: handlers renamed, amount field updated, 31 payment tests passed")
h add "stripe-mock does not send the renamed event unless started with the new API version flag; the worker tests pass against the old name by accident." \
  tally/worker/ @stripe-upgrade --source "tally-worker: pytest tests/test_webhooks.py with and without STRIPE_API_VERSION"
h add "Rename the webhook handlers to invoice.paid" @todo @stripe-upgrade tally/worker/ --based-on tally/payments/stripe
h add "Update the idempotency note: handlers key off invoice.paid now" @todo @stripe-upgrade tally/contract/ \
  --based-on tally/payments/stripe

# ── 3. A one-cent bug ────────────────────────────────────────────────────────
# Tax is rounded per line in one place and on the total in another. The agent
# pins the rule down and fixes the two Python services; the two front ends still
# compute line totals their own way.
at 2026-11-18 "$AGENT"
add tally/payments/cent-drift "Invoice total differs from the PDF by one cent" @rounding \
  --source "invoice INV-20418: API 1,204.37 vs PDF 1,204.38; reproduced in tests/test_totals.py" <<'MD'
Three lines at 19% tax. Rounding each line's tax and summing gives 192.29; rounding the
tax on the subtotal gives 192.30. Both are defensible; using both is the bug.

The money convention said nothing about when to round, so each codebase chose for itself.
MD
h add "Fix tax rounding in tally-api and the worker PDF" @todo @rounding tally/api/ --name rounding \
  --based-on tally/payments/cent-drift
h edit tally/data/money --source tally/payments/cent-drift --source "rule agreed with the accountant: round per line" \
  --append "**Rounding.** Tax and discounts are computed and rounded **per line**, half away from zero, and the invoice total is the sum of the rounded lines. Never compute tax on the subtotal. Any code that shows a total must sum the line amounts it was given, not recompute them."
h done tally/api/rounding "Both round per line now; INV-20418 matches to the cent (PRs #236 and #88)"
(cd "$REPOS/api" && h keep tally/api/conventions "tally-api PR #236: totals.py rounds per line; tests/test_totals.py 22 passed")
(cd "$REPOS/worker" && h keep tally/worker/conventions "tally-worker PR #88: PDF sums API line amounts instead of recomputing")
add tally/web/editor-totals "The invoice editor can disagree with the saved invoice by a cent" @rounding \
  --source "tally-web/components/InvoiceEditor.tsx, lineTotal()" <<'MD'
The web invoice editor computes line totals client-side for instant feedback, so it can
disagree with the saved invoice by a cent until reload.
MD
h add "Make the invoice editor sum line amounts from the API instead of recomputing" @todo @rounding tally/web/ \
  --based-on tally/web/editor-totals --based-on tally/data/money

# ── 4. What is left: a person's reading list and the next feature ────────────
at 2026-11-20 human:you
h tag tally/data/northwind @csv-export
h add "Northwind wants a full-year CSV export: about 60k rows. It has to stream; building it in memory will not fit the 512MB API containers." \
  tally/data/ @csv-export --source tally/data/northwind
h add https://www.postgresql.org/docs/current/sql-copy.html "COPY … TO STDOUT WITH CSV could stream straight from the database" \
  @todo @csv-export tally/data/
h add https://www.rfc-editor.org/rfc/rfc4180 "Quoting and line-ending rules: Excel disagrees on some" \
  @todo @csv-export @reading tally/data/
h add https://docs.stripe.com/upgrades --title "Stripe API upgrades" tally/payments/
h add "Export through the API, or a worker job that emails a link?" @todo @csv-export tally/data/

show home
show review review
show topic list @pagination
show web list tally/web/

unset HIVE_NOW GIT_AUTHOR_DATE GIT_COMMITTER_DATE HIVE_TRIGGER
echo "Example hive created at $DEST"
