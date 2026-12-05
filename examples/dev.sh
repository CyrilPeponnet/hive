#!/usr/bin/env bash
# The example behind docs/DEVELOPERS.md: a small team adds rate limiting to its
# public API, with a coding agent doing most of the work.
#
# Two repositories, api and web, share one hive; each folder sends its work to
# its own place (hive use). You file a choice to make and a link; the agent researches,
# decides, builds it in both repositories. A customer's import breaks; the agent
# finds why and changes the shared decision and the code, and the hive says what
# in the other repository has to follow, until a later session catches up.
#
# PR numbers, logs and load-test figures are illustrative.
#
#   examples/dev.sh ~/acme          # the hive in ~/acme/hive, the repositories in ~/acme/api and ~/acme/web
#   hive --hive ~/acme/hive serve
#
# With HIVE_GUIDE_OUT=<file> it records what each step printed; docs/build_guide.py
# uses that to write the guide's output blocks.
set -euo pipefail
DEST="${1:?usage: dev.sh <new-directory>}"
HERE="$(cd "$(dirname "$0")" && pwd)"
mkdir -p "$DEST/api" "$DEST/web"
DEST="$(cd "$DEST" && pwd)"
export HIVE_HOME="$DEST/hive"

do_() { python3 "$HERE/_capture.py" do "$@"; }                 # a person writes
show() { python3 "$HERE/_capture.py" show "$@" </dev/null; }   # a person reads
seen() { python3 "$HERE/_capture.py" seen "$@" </dev/null; }   # an agent reads, through the CLI
agent() { python3 "$HERE/_capture.py" agent "$@" </dev/null; } # an agent calls one of its tools
refused() { python3 "$HERE/_capture.py" agent! "$@" </dev/null; } # an agent call Hive refuses
# at <date> <who>: when the next steps happen, and who takes them
at() {
  export HIVE_NOW="$1T09:00:00Z" GIT_AUTHOR_DATE="$1T09:00:00Z" GIT_COMMITTER_DATE="$1T09:00:00Z"
  export HIVE_TRIGGER="$2"
}
# commit <message>: the code changes in this repository
commit() { git -c user.name=dev -c user.email=dev@example.com commit -qam "$1"; }

# ── Before you start: the hive, and the two repositories tied to it ──────────
at 2026-10-05 human:you
hive init >/dev/null
cd "$DEST/api"
git init -q && mkdir -p deploy/helm config loadtest
cat > deploy/helm/values.yaml <<'YAML'
redis:
  enabled: true
  replicas: 1          # one Redis, shared by every pod
  usedFor: [sessions]
YAML
git add . && commit "api: helm values"
do_ use-api use api/
cd "$DEST/web"
git init -q && mkdir -p src
echo "export const ApiPage = () => null;" > src/ApiPage.tsx
git add . && commit "web: the API page"
do_ use-web use web/
cd "$DEST/api"
do_ redis add "The API runs one Redis, shared by every pod; it holds sessions today." \
  --name redis --source deploy/helm/values.yaml

# ── 1. Research leads to a decision ──────────────────────────────────────────
cd "$DEST"
do_ question add "Rate-limit the public API: which scheme, how much?" @todo rate-limits/
do_ draft add https://datatracker.ietf.org/doc/draft-ietf-httpapi-ratelimit-headers/ rate-limits/ \
  --title "RateLimit header fields (IETF draft)"

# In the api repository: "Research rate limiting for the public API and propose a scheme."
at 2026-10-06 claude-code/2.1
cd "$DEST/api"
agent a-about hive_list place=rate-limits/
agent a-draft hive_add place=rate-limits/ source="ratelimit header fields" \
  text="Every response should carry RateLimit-Policy (the quota and its window) and RateLimit (what is left, and when it resets); a 429 adds Retry-After."
agent a-save hive_add place=rate-limits/ url="https://en.wikipedia.org/wiki/Token_bucket" title="Token bucket (Wikipedia)"
agent a-bucket hive_add place=rate-limits/ source="token bucket" \
  text="A token bucket allows a burst up to its size, then a steady rate; a fixed window lets a client send twice its limit across a window boundary."
agent a-stripe hive_add place=rate-limits/ url="https://stripe.com/blog/rate-limiters" \
  title="Scaling your API with rate limiters (Stripe)"
AGAIN="A token bucket lets a client burst up to its size, then a steady rate; a fixed window lets it send twice its limit across a window boundary."
refused a-again hive_add place=rate-limits/ source="scaling your api" text="$AGAIN"
agent a-corroborate hive_add source="scaling your api" corroborate=true text="$AGAIN"
agent a-stripe-done hive_done item="scaling your api" \
  result="Read: Stripe runs a token bucket per user, in Redis, as we would; now a second source on the token bucket note."
agent a-search hive_list words=redis
agent a-decision hive_add place=rate-limits/ name=rate-limits title="Rate limits" \
  reason="token bucket allows" reason="every response should carry" reason=redis text="$(cat <<'MD'
Rate limits for the public API

- A token bucket per API key: 100 requests a minute, bursts of up to 20.
- Buckets live in Redis, so every pod sees the same one.
- Every response carries RateLimit-Policy and RateLimit; a 429 carries Retry-After.
MD
)"
agent a-done hive_done item="rate-limit the public api" reason="rate limits" \
  result="A token bucket per API key, kept in Redis; the numbers are in Rate limits."
agent a-todo-api hive_add tags=@todo reason="rate limits" text="Build it into the api middleware, with the headers"
agent a-todo-web hive_add place=web/ tags=@todo reason="rate limits" text="Show requests left on the dashboard's API page"

# ── 2. The feature, in two repositories ──────────────────────────────────────
# In the api repository: "Build the rate limiting."
at 2026-10-12 claude-code/2.1
cd "$DEST/api"
agent b-read hive_read item="rate limits"
cat > config/ratelimit.yaml <<'YAML'
per: api_key
rate: 100/min
burst: 20
store: redis
YAML
cat > loadtest/ratelimit.txt <<'TXT'
k6 run loadtest/ratelimit.js — staging, 10 minutes
  keys ................. 2000
  requests ............. 2,000,000 (100/min per key)
  http_req_duration .... p50 4.1ms  p99 11.8ms  (+1.8ms p99 against the baseline)
  status 429 ........... 0
TXT
git add . && commit "Rate limiting middleware (#214)"
agent b-config hive_add reason="rate limits" source=config/ratelimit.yaml \
  text="The middleware reads its limits from config/ratelimit.yaml: 100 a minute per API key, bursts of 20, buckets in Redis."
agent b-load hive_add source=loadtest/ratelimit.txt \
  text="Load test: 2,000 keys at 100 requests a minute each, no 429s, p99 up 1.8 ms."
agent b-done hive_done item="build it into the api" \
  result="PR #214: token-bucket middleware and the RateLimit headers; deployed 12 October."

# In the web repository: "Show the limits on the dashboard."
at 2026-10-13 claude-code/2.1
cd "$DEST/web"
cat > src/ApiPage.tsx <<'TSX'
// Requests left, from the RateLimit header; the policy says bursts of up to 20
export const ApiPage = ({ headers }) => <Quota left={headers.ratelimit} burst={20} />;
TSX
commit "API page: requests left (#88)"
agent c-page hive_add reason="rate limits" source=src/ApiPage.tsx \
  text="The API page shows requests left from the RateLimit header, and says bursts of up to 20."
agent c-done hive_done item="show requests left" \
  result="PR #88: the API page shows requests left and when the bucket refills."

# ── 3. A bug changes the decision ────────────────────────────────────────────
at 2026-11-03 human:you
cd "$DEST/api"
do_ bug add "Bug: Northwind's nightly import fails with 429 after 20 requests" @todo

# Still in api: "Look into the Northwind bug."
at 2026-11-03 claude-code/2.1
agent d-move hive_move item=northwind to=rate-limits/
agent d-cause hive_add place=rate-limits/ source="gateway logs, 3 November, 02:00 to 02:03" \
  text="The Northwind import sends 60 requests in its first second: a burst of 20 empties the bucket, and a refill of 100 a minute cannot catch up. The rate is right; the burst is too small for batch clients."
agent d-edit hive_edit item="rate limits" source="northwind import sends 60" text="$(cat <<'MD'
Rate limits for the public API

- A token bucket per API key: 100 requests a minute, bursts of up to 60.
- Bursts were 20 until 3 November: too small for a batch client starting at full speed.
- Buckets live in Redis, so every pod sees the same one.
- Every response carries RateLimit-Policy and RateLimit; a 429 carries Retry-After.
MD
)"
sed -i.bak 's/^burst: 20/burst: 60/' config/ratelimit.yaml && rm config/ratelimit.yaml.bak
commit "Burst 60 for batch clients (#231)"
agent d-status hive_review
agent d-fix hive_edit item="middleware reads its limits" \
  text="The middleware reads its limits from config/ratelimit.yaml: 100 a minute per API key, bursts of 60, buckets in Redis."
agent d-confirm hive_review item="middleware reads its limits" why="Burst set to 60 in config/ratelimit.yaml; the RateLimit-Policy header says so; PR #231"
agent d-done hive_done item=northwind result="Burst raised to 60 (PR #231); Northwind's import ran clean on 4 November."
agent d-summary hive_edit item=rate-limits/ text="Live in api since 12 October: a token bucket per API key, 100 requests a minute, bursts of up to 60 (20 until 3 November: too small for batch clients). The web dashboard shows what is left (PR #88)."

at 2026-11-04 human:you
show impact read "rate limits"

# ── 4. A fresh session catches up ────────────────────────────────────────────
# A new session in the web repository, two weeks later
at 2026-11-20 claude-code/2.1
cd "$DEST/web"
seen context-web context
agent e-since hive_list place=rate-limits/ since=2026-10-14
agent e-status hive_review diff=true
sed -i.bak 's/burst={20}/burst={60}/; s/up to 20/up to 60/' src/ApiPage.tsx && rm src/ApiPage.tsx.bak
commit "API page: bursts of up to 60 (#97)"
agent e-fix hive_edit item="api page shows requests left" \
  text="The API page shows requests left from the RateLimit header, and says bursts of up to 60."
agent e-confirm hive_review item="api page shows requests left" why="The API page now says bursts of up to 60; PR #97"
agent e-scheme hive_review item="rate-limit the public api" why="Still a token bucket per key in Redis; only the burst moved"
# Later in the session: "Can the API page show how many requests are left?"
refused e-repeat hive_add tags=@todo text="Show how many requests are left on the dashboard's API page"

at 2026-11-20 human:you
cd "$DEST"
show about list rate-limits/
show status review

unset HIVE_NOW GIT_AUTHOR_DATE GIT_COMMITTER_DATE HIVE_TRIGGER
echo "Example hive created at $DEST/hive, with the repositories $DEST/api and $DEST/web"
