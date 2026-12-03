#!/usr/bin/env bash
# The example behind docs/DEVELOPERS.md: a small team adds rate limiting to its
# public API, with a coding agent doing most of the work.
#
# Two repositories, api and web, share one hive. You file a question and a link;
# the agent researches, decides, builds it in both repositories. A customer's
# import breaks; the agent finds why and changes the shared decision, and the
# hive says which repository has to follow, until a later session catches up.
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
# at <date> <who>: when the next steps happen, and who takes them
at() {
  export HIVE_NOW="$1T09:00:00Z" GIT_AUTHOR_DATE="$1T09:00:00Z" GIT_COMMITTER_DATE="$1T09:00:00Z"
  export HIVE_TRIGGER="$2"
}

# ── Before you start: the hive, and the two repositories tied to it ──────────
at 2026-10-05 you
hive init >/dev/null
cd "$DEST/api" && do_ project-api project init
cd "$DEST/web" && do_ project-web project init
cd "$DEST"
do_ redis add "The API runs one Redis, shared by every pod; it holds sessions today." @infra \
  --name redis --evidence "deploy/helm/values.yaml"

# ── 1. Research leads to a decision ──────────────────────────────────────────
do_ question add "Rate-limit the public API: which scheme, how much?" @todo @rate-limiting
do_ draft add https://datatracker.ietf.org/doc/draft-ietf-httpapi-ratelimit-headers/ "What clients should see" \
  @rate-limiting @unread --title "RateLimit header fields (IETF draft)"

# In the api repository: "Research rate limiting for the public API and propose a scheme."
at 2026-10-06 agent
cd "$DEST/api"
agent a-about hive_list tags=@rate-limiting
agent a-draft hive_note under="ratelimit header fields" evidence="the draft, sections 3 and 4" \
  text="Every response should carry RateLimit-Policy (the quota and its window) and RateLimit (what is left, and when it resets); a 429 adds Retry-After."
agent a-save hive_add url="https://en.wikipedia.org/wiki/Token_bucket" tags="@rate-limiting @unread" \
  title="Token bucket (Wikipedia)" text="Bursts and a steady rate, in one rule"
agent a-bucket hive_note under="token bucket" evidence="the article, compared with fixed and sliding windows" \
  text="A token bucket allows a burst up to its size, then a steady rate; a fixed window lets a client send twice its limit across a window boundary."
agent a-stripe hive_add url="https://stripe.com/blog/rate-limiters" tags="@rate-limiting @unread" \
  title="Scaling your API with rate limiters (Stripe)" text="How a large API does it in production"
AGAIN="A token bucket lets a client burst up to its size, then a steady rate; a fixed window lets it send twice its limit across a window boundary."
agent a-again hive_note under="scaling your api" evidence="Stripe's post: a token bucket per user, kept in Redis" text="$AGAIN"
agent a-corroborate hive_note under="scaling your api" evidence="Stripe's post: a token bucket per user, kept in Redis" \
  corroborate=true text="$AGAIN"
agent a-stripe-done hive_done item="scaling your api" \
  result="Read: Stripe runs a token bucket per user, in Redis, as we would; now a second source on the token bucket note."
agent a-search hive_list words="redis"
agent a-decision hive_note tags=@rate-limiting relies_on="redis" \
  evidence="the token bucket and header notes; Redis is already shared by every pod" text="$(cat <<'MD'
Rate limits for the public API

- A token bucket per API key: 100 requests a minute, bursts of up to 20.
- Buckets live in Redis, so every pod sees the same one.
- Every response carries RateLimit-Policy and RateLimit; a 429 carries Retry-After.
MD
)"
agent a-done hive_done item="rate-limit the public api" \
  result="A token bucket per API key, 100 a minute with bursts of 20, kept in Redis: see Rate limits."
agent a-todo-api hive_todo under="rate limits" text="Build it into the api middleware, with the headers"
agent a-todo-web hive_todo under="rate limits" text="Show requests left on the dashboard's API page"

# ── 2. The feature, in two repositories ──────────────────────────────────────
# In the api repository: "Build the rate limiting."
at 2026-10-12 agent
cd "$DEST/api"
agent b-read hive_read item="rate limits"
agent b-use hive_link to="rate limits" type=depends-on
cat > loadtest.txt <<'TXT'
k6 run loadtest/ratelimit.js — staging, 10 minutes
  keys ................. 2000
  requests ............. 2,000,000 (100/min per key)
  http_req_duration .... p50 4.1ms  p99 11.8ms  (+1.8ms p99 against the baseline)
  status 429 ........... 0
TXT
agent b-load hive_note under="build it into the api" evidence="k6 against staging, 10 minutes" attach=loadtest.txt \
  text="Load test: 2,000 keys at 100 requests a minute each, no 429s, p99 up 1.8 ms."
agent b-done hive_done item="build it into the api" \
  result="PR #214: token-bucket middleware and the RateLimit headers; deployed 12 October."

# In the web repository: "Show the limits on the dashboard."
at 2026-10-13 agent
cd "$DEST/web"
agent c-use hive_link to="rate limits" type=depends-on
agent c-done hive_done item="show requests left" \
  result="PR #88: the API page shows requests left and when the bucket refills, read from the RateLimit header."

# ── 3. A bug changes the decision ────────────────────────────────────────────
at 2026-11-03 you
cd "$DEST/api"
do_ bug add "Bug: Northwind's nightly import fails with 429 after 20 requests" @todo

# Still in api: "Look into the Northwind bug."
at 2026-11-03 agent
agent d-move hive_tag item="northwind" tags=@rate-limiting remove=@api
agent d-cause hive_note under="northwind" evidence="gateway logs, 3 November, 02:00 to 02:03" \
  text="The import sends 60 requests in its first second: a burst of 20 empties the bucket, and a refill of 100 a minute cannot catch up. The rate is right; the burst is too small for batch clients."
agent d-edit hive_edit item="rate limits" evidence="Northwind's import fails at a burst of 20 (see the bug)" content="$(cat <<'MD'
Rate limits for the public API

- A token bucket per API key: 100 requests a minute, bursts of up to 60.
- Bursts were 20 until 3 November: too small for a batch client starting at full speed.
- Buckets live in Redis, so every pod sees the same one.
- Every response carries RateLimit-Policy and RateLimit; a 429 carries Retry-After.
MD
)"
agent d-status hive_review
agent d-confirm hive_review why="Burst set to 60 in config/ratelimit.yaml; the RateLimit-Policy header says so; PR #231"
agent d-done hive_done item="northwind" result="Burst raised to 60 (PR #231); Northwind's import ran clean on 4 November."
agent d-summary hive_edit item="@rate-limiting" content="Live in api since 12 October: a token bucket per API key, 100 requests a minute, bursts of up to 60 (20 until 3 November: too small for batch clients). The web dashboard shows what is left (PR #88)."

at 2026-11-04 you
show impact read rate limits

# ── 4. A fresh session catches up ────────────────────────────────────────────
# A new session in the web repository, two weeks later
at 2026-11-20 agent
cd "$DEST/web"
seen context-web context
agent e-since hive_list tags=@rate-limiting since="2026-10-14"
agent e-status hive_review
agent e-confirm hive_review why="The API page now says bursts of up to 60; PR #97"
# Later in the session: "Can the API page show how many requests are left?"
agent e-repeat hive_todo text="Show how many requests are left on the dashboard's API page"

at 2026-11-20 you
cd "$DEST"
show about list @rate-limiting
show status review --all

unset HIVE_NOW GIT_AUTHOR_DATE GIT_COMMITTER_DATE HIVE_TRIGGER
echo "Example hive created at $DEST/hive, with the repositories $DEST/api and $DEST/web"
