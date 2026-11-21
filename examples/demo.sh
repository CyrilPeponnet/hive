#!/usr/bin/env bash
# Build an example hive: "Tally", a small invoicing product with four
# repositories, as it looks after a few weeks of a coding agent and two
# people working on it.
#
# The agent wrote most of these nodes while doing ordinary tasks: a bug it
# tracked down, a slow endpoint it measured, an upgrade it carried out. Three
# of those tasks changed shared knowledge. The repository the agent was in
# has caught up each time; the others have not — which is what the hive is for.
#
# Its shared knowledge is laid out in kind folders (entities/, patterns/,
# events/), as LRD's older memories are, while its notes and to-dos sit in
# subject folders like any notebook's: Hive reads both.
#
#   examples/demo.sh ~/hive-demo
#   hive --hive ~/hive-demo            # where it stands
#   hive --hive ~/hive-demo graph      # what changed, and who has to follow
set -euo pipefail
DEST="${1:?usage: demo.sh <new-hive-directory>}"
export HIVE_HOME="$DEST"

AGENT="agent:claude-code"
h() { hive "$@" >/dev/null; }
# add <address> <title> <description> [hive note options...]   (body on stdin)
add() {
  local address="$1" title="$2" description="$3"; shift 3
  h note - --at "$address" --title "$title" --description "$description" "$@"
}

hive init >/dev/null

# ── The product and the things it talks to ───────────────────────────────────
add entities/tally "Tally" "Invoicing for freelancers and small studios: the product all four repos build" \
  --trigger operator <<'MD'
Tally lets a freelancer create invoices, send them, and get paid by card.

- **tally-api** — FastAPI + Postgres. The only thing that touches the database.
- **tally-web** — Next.js dashboard.
- **tally-mobile** — Expo app: create and send an invoice from a phone.
- **tally-worker** — background jobs: emails, PDFs, Stripe webhooks.
MD

add entities/services/postgres "Postgres schema notes" "Tables that matter and the indexes list endpoints rely on" \
  --about data --link entities/tally:part-of --trigger "$AGENT" \
  --evidence "read from migrations/ and \d+ invoices on staging" <<'MD'
- `invoices(id uuid, account_id, number, status, total_minor bigint, currency char(3), issued_on date, created_at timestamptz)`
- `line_items(id, invoice_id, description, quantity numeric(12,3), unit_price_minor bigint)`
- Index `invoices_account_created_idx (account_id, created_at desc, id desc)` — every list endpoint orders by this.
- The largest account has ~180k invoices; most have under 500.
MD

add entities/services/stripe "Stripe integration" "Which Stripe API version we pin and the webhook events we act on" \
  --about payments --link entities/tally:part-of --trigger "$AGENT" \
  --evidence "read from tally-api/app/payments/stripe_client.py and the Stripe dashboard webhook config" <<'MD'
Pinned API version: `2025-11-20`.

Webhook events we act on:

- `invoice.payment_succeeded` — mark the invoice paid, send the receipt.
- `invoice.payment_failed` — mark it overdue, email the customer.
- `charge.refunded` — reopen the invoice.

Amounts arrive in minor units in `amount_paid`. The event id is `event.id`.
MD

add entities/customers/northwind "Customer: Northwind Studio" "Largest account by far; drives our performance and export requirements" \
  --about data --link entities/tally:part-of --trigger operator <<'MD'
~180k invoices, 40 seats. Contract renewal in March.

They need: invoice list that stays fast at their size, and CSV export of a full year.
MD

# ── Conventions every repo follows ───────────────────────────────────────────
add patterns/api/errors "API error envelope" "The one JSON shape every error response uses" \
  --about api-contract --link entities/tally:part-of --trigger operator <<'MD'
```json
{"error": {"code": "invoice_not_found", "message": "No invoice with that id.", "field": null}}
```

- `code` is snake_case and stable: clients switch on it, never on `message`.
- Validation errors set `field` to the offending JSON path.
- 4xx only for things the caller can fix; anything else is a 500 with `code: internal`.
MD

add patterns/api/auth-sessions "Auth sessions" "Short access token in a cookie, rotating refresh token; never in localStorage" \
  --about api-contract --about security --hot --link entities/tally:part-of --trigger operator <<'MD'
- Access token: 15 minutes, `HttpOnly; Secure; SameSite=Lax` cookie named `tally_at`.
- Refresh token: 30 days, rotated on every use; reuse of an old one revokes the whole family.
- Mobile stores the refresh token in the platform keychain, nowhere else.
- A 401 with `code: token_expired` means refresh and retry once. Any other 401 means sign out.
MD

add patterns/api/pagination "List pagination" "How every list endpoint pages its results" \
  --about api-contract --link entities/tally:part-of --depends-on patterns/api/errors --trigger operator <<'MD'
Offset pagination.

- Request: `?page=3&per_page=50` (`per_page` max 100, default 25).
- Response: `{"items": [...], "page": 3, "per_page": 50, "total": 1234}`.
- Clients show page numbers and a total count.
- A page past the end returns an empty `items`, not an error.
MD

add patterns/api/idempotency "Idempotency" "Retried requests and replayed webhooks must not act twice" \
  --about api-contract --about payments --link entities/tally:part-of \
  --depends-on entities/services/stripe --trigger "$AGENT" \
  --evidence "written while fixing the duplicate receipt incident" <<'MD'
**Client requests.** Any POST that creates something accepts `Idempotency-Key`. The first
response is stored for 24h and replayed for the same key.

**Stripe webhooks.** Stripe delivers at least once. Before acting on an event, insert
`event.id` into `processed_webhooks`; a unique violation means it was already handled —
return 200 and do nothing. Handlers key off `invoice.payment_succeeded`.
MD

add patterns/data/money "Money" "Amounts are integers in minor units with a currency code; never floats" \
  --about data --about payments --hot --link entities/tally:part-of --trigger "$AGENT" \
  --evidence "written after the cent drift bug: float totals differed from the sum of lines" <<'MD'
- Store and transmit money as an integer count of minor units (`total_minor: 12999`) plus an
  ISO 4217 `currency`. No floats anywhere, including in JSON.
- Arithmetic happens on integers. Convert to a decimal string only to display.
- Never add amounts in different currencies; that is a bug, not a conversion.
MD

add patterns/data/timestamps "Dates and times" "Instants in UTC; invoice dates are calendar dates in the account's timezone" \
  --about data --link entities/tally:part-of --trigger operator <<'MD'
- Instants (`created_at`, `paid_at`) are `timestamptz`, sent as ISO 8601 with `Z`.
- `issued_on` and `due_on` are **dates**, not instants: "due 30 June" means 30 June where the
  account is, so they are stored as `date` and never shifted by the viewer's timezone.
MD

add patterns/data/migrations "Database migrations" "Expand, migrate, contract: never a breaking schema change in one deploy" \
  --about data --link entities/tally:part-of --depends-on entities/services/postgres --trigger operator <<'MD'
1. **Expand** — add the new column or table, nullable, in its own deploy.
2. **Migrate** — backfill in batches of 5k; write to both shapes.
3. **Contract** — drop the old shape only after a full release with nothing reading it.

`CREATE INDEX` is always `CONCURRENTLY`.
MD

add patterns/testing/integration "Integration tests" "API tests run against a real Postgres and stripe-mock; the database is never mocked" \
  --about testing --link entities/tally:part-of --depends-on entities/services/postgres --trigger "$AGENT" \
  --evidence "tally-api/tests/conftest.py; a mocked-DB test had passed while the real query failed" <<'MD'
- `pytest` starts Postgres 16 in a container once per session; each test runs in a
  transaction that is rolled back.
- Stripe is `stripe-mock` on port 12111, never the live or test-mode API.
- Run one file: `pytest tests/test_invoices.py -q`. The whole suite takes about 40s.
MD

add patterns/ui/tables "List views" "How tables of invoices, clients and payments load and page" \
  --about ui --link entities/tally:part-of --depends-on patterns/api/pagination --trigger "$AGENT" \
  --evidence "tally-web/components/DataTable.tsx" <<'MD'
- `DataTable` owns paging: it requests `page` and `per_page` and renders numbered pages
  with the total count in the footer ("1–50 of 1,234").
- Sorting and filters reset to page 1.
- Mobile uses the same hook with `per_page=25` and a "Load more" button.
MD

add patterns/ui/money-display "Showing money" "Format amounts with Intl.NumberFormat from minor units; never divide by 100 by hand" \
  --about ui --about payments --link entities/tally:part-of --depends-on patterns/data/money --trigger "$AGENT" \
  --evidence "tally-web/lib/money.ts, tally-mobile/src/lib/money.ts" <<'MD'
`formatMoney(minor, currency, locale)` is the only place an amount becomes text.

- Uses `Intl.NumberFormat(locale, {style: "currency", currency})`.
- Divides by the currency's own exponent (JPY has 0 decimals, KWD has 3) — not always 100.
- Line totals shown in the invoice editor are computed client-side for instant feedback.
MD

# ── The four repositories, and what each relies on ───────────────────────────
project() {  # project <name> <description> <tags...> -- <dependencies...>
  local name="$1" description="$2"; shift 2
  local tags=()
  while [ "$1" != "--" ]; do tags+=(--about "$1"); shift; done; shift
  h note "Repository \`$name\`." --at "_projects/$name" --title "$name" \
    --description "$description" "${tags[@]}" --link entities/tally:part-of --trigger operator
  for dep in "$@"; do h use "$dep" --for "_projects/$name" --trigger "$AGENT"; done
}
project tally-api "FastAPI service: the only thing that talks to Postgres" api-contract data payments -- \
  patterns/api/errors patterns/api/pagination patterns/api/auth-sessions patterns/api/idempotency \
  patterns/data/money patterns/data/timestamps patterns/data/migrations patterns/testing/integration \
  entities/services/stripe entities/services/postgres
project tally-web "Next.js dashboard" ui api-contract -- \
  patterns/api/errors patterns/api/pagination patterns/api/auth-sessions patterns/data/money \
  patterns/data/timestamps patterns/ui/tables patterns/ui/money-display
project tally-mobile "Expo app: invoice from your phone" ui api-contract -- \
  patterns/api/errors patterns/api/pagination patterns/api/auth-sessions patterns/data/money \
  patterns/data/timestamps patterns/ui/tables patterns/ui/money-display
project tally-worker "Background jobs: email, PDFs, Stripe webhooks" payments -- \
  patterns/api/idempotency patterns/data/money patterns/data/timestamps \
  patterns/testing/integration entities/services/stripe

# ── Three tasks that changed shared knowledge ────────────────────────────────

# 1. A slow endpoint. The agent measures it, the team decides, the agent
#    changes the API and the convention. The web and mobile apps still page
#    the old way.
add events/2026-11-03-invoice-list-slow "Finding: invoice list is slow for large accounts" \
  "GET /invoices takes 840ms at p95 for a 180k-invoice account; the cause is OFFSET" \
  --about api-contract --about data --link entities/customers/northwind:related \
  --link entities/services/postgres:evidence --trigger "$AGENT" \
  --evidence "EXPLAIN ANALYZE on staging, account with 180k invoices, page 3000" <<'MD'
Task: "the invoice list feels slow for Northwind".

- `OFFSET 149950 LIMIT 50` scans and discards 150k index entries: 840ms p95.
- The same query with a keyset condition on `(created_at, id)` uses the existing index: 9ms.
- `SELECT count(*)` for the footer total costs another 120ms on its own.

Offset pagination cannot be made fast here. Keyset (cursor) pagination can, with the index
we already have.
MD
add events/2026-11-05-cursor-pagination-decided "Decision: move list endpoints to cursor pagination" \
  "Agreed to replace page/per_page with opaque cursors on every list endpoint" \
  --about api-contract --link events/2026-11-03-invoice-list-slow:evidence \
  --link patterns/api/pagination:related --trigger operator <<'MD'
Decided in review of the finding above.

- All list endpoints move to cursors. No more `total`: nobody could say what it was for at 180k rows.
- The API keeps accepting `page` for one release, then returns `code: pagination_unsupported`.
- Web and mobile have to change their table components.
MD
hive edit patterns/api/pagination --trigger "$AGENT" \
  --evidence "decision 2026-11-05; measured 840ms -> 9ms on the 180k-invoice account" --content - >/dev/null <<'MD'
Cursor pagination.

- Request: `?limit=50&cursor=<opaque>` (`limit` max 100, default 25). No cursor means the first page.
- Response: `{"items": [...], "next_cursor": "..." | null}`. `null` means there is no more.
- There is **no total count** and no page numbers: clients show "Load more" or infinite scroll.
- A cursor is opaque and expires after 24h; an expired or malformed one is a 400 with
  `code: invalid_cursor` — start again from the first page.
- `page` and `per_page` are accepted until release 2.9, then rejected with
  `code: pagination_unsupported`.
MD
h confirm patterns/api/pagination --for _projects/tally-api --trigger "$AGENT" \
  --evidence "tally-api PR #212: keyset queries on all 6 list endpoints; tests/test_pagination.py 14 passed"

# 2. A double receipt. The agent traces it to a replayed webhook, then, a
#    few days later, upgrades Stripe — which renames the event the handlers
#    key off. The API is done; the worker and the idempotency note are not.
add events/2026-11-12-duplicate-receipt "Incident: customer received two receipts for one payment" \
  "Stripe retried a webhook after a timeout and the worker processed it twice" \
  --about payments --link patterns/api/idempotency:evidence --link _projects/tally-worker:caused-by \
  --trigger "$AGENT" --evidence "worker logs 2026-11-12 09:14-09:16 UTC; Stripe event evt_1QK…7f delivered twice" <<'MD'
The worker took 11s to render a PDF inside the webhook handler. Stripe timed out at 10s and
retried; both deliveries marked the invoice paid and both sent a receipt.

Fixed by recording `event.id` before acting (see the idempotency pattern) and moving PDF
rendering out of the handler.
MD
add events/2026-11-17-stripe-upgrade "Task: upgrade the pinned Stripe API version" \
  "Moved tally-api to Stripe API 2026-09-30; the paid event was renamed" \
  --about payments --link entities/services/stripe:related --trigger "$AGENT" \
  --evidence "tally-api PR #231; stripe-mock suite green" <<'MD'
Stripe is retiring the version we pinned. Upgrading changed two things we rely on:

- `invoice.payment_succeeded` is no longer sent; the event is `invoice.paid`.
- The amount moved from `amount_paid` to `amount_paid_minor`.

tally-api is done. The worker registers its own handlers and still listens for the old name.
MD
hive edit entities/services/stripe --trigger "$AGENT" \
  --evidence "tally-api PR #231 merged 2026-11-17; Stripe upgrade guide for 2026-09-30" --content - >/dev/null <<'MD'
Pinned API version: `2026-09-30`.

Webhook events we act on:

- `invoice.paid` — mark the invoice paid, send the receipt. (Was `invoice.payment_succeeded`
  before the upgrade; that event is no longer sent.)
- `invoice.payment_failed` — mark it overdue, email the customer.
- `charge.refunded` — reopen the invoice.

Amounts arrive in minor units in `amount_paid_minor`. The event id is `event.id`.
MD
h confirm entities/services/stripe --for _projects/tally-api --trigger "$AGENT" \
  --evidence "tally-api PR #231: handlers renamed, amount field updated, 31 payment tests passed"

# 3. A one-cent bug. Tax is rounded per line in one place and on the total
#    in another. The agent pins the rule down and fixes the two Python
#    services; the two front ends still compute line totals their own way.
add events/2026-11-18-cent-drift "Bug: invoice total differs from the PDF by one cent" \
  "Tax was rounded per line in the API and on the total in the worker's PDF" \
  --about payments --about data --link patterns/data/money:evidence --trigger "$AGENT" \
  --evidence "invoice INV-20418: API 1,204.37 vs PDF 1,204.38; reproduced in tests/test_totals.py" <<'MD'
Three lines at 19% tax. Rounding each line's tax and summing gives 192.29; rounding the
tax on the subtotal gives 192.30. Both are defensible; using both is the bug.

The money pattern said nothing about when to round, so each codebase chose for itself.
MD
h edit patterns/data/money --trigger "$AGENT" \
  --evidence "bug 2026-11-18 (INV-20418); rule agreed with the accountant: round per line" \
  --append "**Rounding.** Tax and discounts are computed and rounded **per line**, half away from zero, and the invoice total is the sum of the rounded lines. Never compute tax on the subtotal. Any code that shows a total must sum the line amounts it was given, not recompute them."
h confirm patterns/data/money --for _projects/tally-api --trigger "$AGENT" \
  --evidence "tally-api PR #236: totals.py rounds per line; tests/test_totals.py 22 passed"
h confirm patterns/data/money --for _projects/tally-worker --trigger "$AGENT" \
  --evidence "tally-worker PR #88: PDF sums API line amounts instead of recomputing"

# ── The notebook: what is left, what was read, what was finished ─────────────
# Subjects cut across the repositories. The conventions and findings above are
# filed under them too, so `hive about pagination` shows the whole story.
h tag patterns/api/pagination --add pagination
h tag patterns/ui/tables --add pagination
h tag events/2026-11-03-invoice-list-slow --add pagination
h tag events/2026-11-05-cursor-pagination-decided --add pagination
h tag entities/services/stripe --add stripe-upgrade
h tag patterns/api/idempotency --add stripe-upgrade
h tag events/2026-11-17-stripe-upgrade --add stripe-upgrade
h tag events/2026-11-12-duplicate-receipt --add stripe-upgrade
h tag patterns/data/money --add rounding
h tag patterns/ui/money-display --add rounding
h tag events/2026-11-18-cent-drift --add rounding
h tag entities/customers/northwind --add csv-export

# A person saves things to read and writes down what they need.
h save https://use-the-index-luke.com/no-offset --about pagination \
  --title "Paging through results without OFFSET" \
  --note "Why keyset pagination stays fast; worth reading before we decide"
h save https://docs.stripe.com/upgrades --about stripe-upgrade \
  --title "Stripe API upgrades" --note "What changes per version; check before bumping the pin"
h note "Northwind wants a full-year CSV export: about 60k rows. It has to stream; building it in memory will not fit the 512MB API containers." \
  --about csv-export
h save https://www.postgresql.org/docs/current/sql-copy.html --about csv-export \
  --title "PostgreSQL COPY" --note "COPY ... TO STDOUT WITH CSV could stream straight from the database"
h save https://www.rfc-editor.org/rfc/rfc4180 --about csv-export --about reading \
  --title "RFC 4180: the CSV format" --note "Quoting and line-ending rules; Excel disagrees on some"
h todo "Decide: export through the API, or a worker job that emails a link" --about csv-export

# The agent works the subjects. Everything it writes sits under what it came
# from: a finding under the link it was read in, a follow-up under the task
# that raised it. A link with nothing under it is still unread.
export HIVE_TRIGGER="$AGENT"
h todo "Measure the invoice list endpoint at Northwind's size" --about pagination
h done "measure the invoice list" \
  --result "840ms p95 with OFFSET, 9ms with a keyset condition on the existing index"
h note "Keyset pagination needs a sort key that is unique and indexed. Ours is (created_at, id), which invoices_account_created_idx already covers, so no new index is needed." \
  --under "paging through results" --evidence "the article, checked against \d+ invoices on staging"
h todo "Move all six list endpoints in tally-api to cursors" --about pagination
h done "move all six list endpoints" --result "tally-api PR #212 merged; 14 pagination tests pass"
h note "A cursor is base64 of (created_at, id) signed with the API key id. Do not parse it in a client: the format will change when we add sort options." \
  --under "move all six list endpoints" --evidence "tally-api/app/pagination.py"
h note "Tried returning an approximate total from pg_class.reltuples: off by up to 30% on small accounts, so it was dropped. There is no total." \
  --under "move all six list endpoints" --evidence "tested on staging against 12 accounts"
h todo "Move tally-web DataTable to cursors: drop page numbers and the total" --under "move all six list endpoints"
h todo "Move the tally-mobile list hook to cursors" --under "move all six list endpoints"

h todo "Upgrade tally-api to Stripe API 2026-09-30" --about stripe-upgrade
h done "upgrade tally-api to stripe" --result "tally-api PR #231 merged; 31 payment tests pass on stripe-mock"
h note "stripe-mock does not send the renamed event unless started with the new API version flag; the worker tests pass against the old name by accident." \
  --under "upgrade tally-api to stripe" \
  --evidence "tally-worker: pytest tests/test_webhooks.py with and without STRIPE_API_VERSION"
h todo "Rename the tally-worker webhook handlers to invoice.paid" --under "upgrade tally-api to stripe"
h todo "Update the idempotency note: handlers key off invoice.paid now" --under "upgrade tally-api to stripe"

h todo "Fix tax rounding in tally-api and the worker PDF" --about rounding
h done "fix tax rounding" --result "Both round per line now; INV-20418 matches to the cent (PRs #236 and #88)"
h note "The web invoice editor computes line totals client-side for instant feedback, so it can disagree with the saved invoice by a cent until reload." \
  --under "fix tax rounding" --evidence "tally-web/components/InvoiceEditor.tsx, lineTotal()"
h todo "Make the invoice editor sum line amounts from the API instead of recomputing" \
  --under "web invoice editor computes"
unset HIVE_TRIGGER

echo "Example hive created at $DEST"
hive | sed -n 2p
