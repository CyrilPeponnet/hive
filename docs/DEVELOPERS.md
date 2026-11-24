# Hive for coding agents: research, a feature, a bug fix

A coding agent forgets everything when its session ends, and a team's knowledge is spread across
repositories. Hive is a notebook your agents and you share, outside any one session. With it, an agent:

- **starts each session knowing** what is open, what was decided and what is out of date, instead of
  rediscovering it;
- **writes down what it found and decided**, and how it knows, so the next session builds on it
  rather than redoing the research;
- **records which repository relies on which decision**, so when a decision changes, Hive names
  every repository that has to follow, and shows exactly what changed.

This guide follows a small team, Acme, adding rate limiting to its public API, with two repositories:
`api` and `web`. Every output below is real, from the example that ships with Hive
(`examples/dev.sh`). New to Hive? [The trip guide](GUIDE.md) shows the notebook itself; this one is
about agents and code.

| Chapter | What happens | The agent's tools |
|---|---|---|
| [1. Research](#1-research-leads-to-a-decision) | A question becomes a decision | `hive_about` `hive_note` `hive_save` `hive_search` `hive_done` `hive_todo` · a second source corroborates |
| [2. Build](#2-the-feature-in-two-repositories) | The decision is built in both repositories | `hive_read` `hive_use` · files kept with a note |
| [3. A bug](#3-a-bug-changes-the-decision) | A bug changes the decision | `hive_move` `hive_edit` `hive_status` `hive_confirm` |
| [4. Next session](#4-a-fresh-session-catches-up) | A new session finds out on its own | `hive context` at session start · `hive_about(since=…)` |

> PR numbers, logs and load-test figures are illustrative.

---

## Before you start

```bash
uv tool install --editable ".[mcp]"           # from the hive repository: installs `hive`
hive init                                      # the notebook, in ~/.hive
claude mcp add --scope user hive -- hive mcp   # the agent's tools (any MCP client works)
```

Tie each repository to the hive. Each becomes an item in the hive, with a small `.hive.yaml` in the
repository pointing at it; commit that file with the code.

```bash
mkdir -p ~/acme/api ~/acme/web                 # in real life: your two clones
cd ~/acme/api && hive project init
cd ~/acme/web && hive project init
```
<!-- out: project-api project-web -->
```
✓ This directory is _projects/api (.hive.yaml written)
Next: hive use <address> for each piece of knowledge this project relies on
✓ This directory is _projects/web (.hive.yaml written)
Next: hive use <address> for each piece of knowledge this project relies on
```

Then give every session a head start. A session-start hook that runs `hive context` puts, in front
of the agent, what is out of date for the repository it is in, what is open and what is decided,
in under 4,000 characters: whatever does not fit is named with the command that shows it.
In Claude Code, add this to `.claude/settings.json` in each repository:

```json
{
  "hooks": {
    "SessionStart": [{ "hooks": [{ "type": "command", "command": "hive context" }] }]
  }
}
```

You already keep a fact or two about your stack, such as:

```bash
hive note "The API runs one Redis, shared by every pod; it holds sessions today." \
  --about infra --name redis --evidence "deploy/helm/values.yaml"
```
<!-- out: redis -->
```
✓ Noted [90f7] in #infra
```

---

## 1. Research leads to a decision

5 October. You want the public API rate-limited. File the question, and the one link you have:

```bash
hive todo "Rate-limit the public API: which scheme, how much?" --about rate-limiting
hive save https://datatracker.ietf.org/doc/draft-ietf-httpapi-ratelimit-headers/ --about rate-limiting \
  --title "RateLimit header fields (IETF draft)" --note "What clients should see"
```
<!-- out: question draft -->
```
✓ To do [a91e] in #rate-limiting
✓ Saved [0566] in #rate-limiting
```

The next day, in the api repository, you ask your agent:

> *Research rate limiting for the public API and propose a scheme.*

**It looks before it starts**, and finds your question and your unread link:

<!-- agent: a-about -->
```
hive_about(subject="rate-limiting")
→ # rate-limiting
  To do (1)
  [ ] Rate-limit the public API: which scheme, how much? [a91e]
  Links (1)
  link: RateLimit header fields (IETF draft) <https://datatracker.ietf.org/doc/draft-ietf-httpapi-ratelimit-headers/> UNREAD [0566]
  [id] works wherever an item is asked for · indented = sits under the line above · (agent) = written by an agent
```

**It reads your link and files what it learned under it**, with how it knows. Then it finds a
second source, keeps it, and does the same:

<!-- agent: a-draft a-save a-bucket -->
```
hive_note(under="ratelimit header fields", evidence="the draft, sections 3 and 4",
          text="Every response should carry RateLimit-Policy (the quota and its window) and R…")
→ noted [796a] under RateLimit header fields (IETF draft) [0566]

hive_save(url="https://en.wikipedia.org/wiki/Token_bucket", about="rate-limiting",
          title="Token bucket (Wikipedia)", note="Bursts and a steady rate, in one rule")
→ saved [ee8b] under #rate-limiting

hive_note(under="token bucket", evidence="the article, compared with fixed and sliding windows",
          text="A token bucket allows a burst up to its size, then a steady rate; a fixed win…")
→ noted [3936] under Token bucket (Wikipedia) [ee8b]
```

**A third source says what it already wrote down.** Hive refuses the note, naming the one it
repeats. Written as a corroboration, the source is added to that note instead, and the link is closed
with what came of it:

<!-- agent: a-stripe a-again a-corroborate a-stripe-done -->
```
hive_save(url="https://stripe.com/blog/rate-limiters", about="rate-limiting",
          title="Scaling your API with rate limiters (Stripe)",
          note="How a large API does it in production")
→ saved [4015] under #rate-limiting

hive_note(under="scaling your api",
          evidence="Stripe's post: a token bucket per user, kept in Redis",
          text="A token bucket lets a client burst up to its size, then a steady rate; a fixe…")
→ not written: this looks like [3936] "A token bucket allows a burst up to its size, then a steady rate; a fixed windo…", written 2026-10-06. Add to it (hive_edit item=[3936]), or pass new=true if this says something else. If you found it in another source, pass corroborate=true with your evidence to add it there.

hive_note(under="scaling your api",
          evidence="Stripe's post: a token bucket per user, kept in Redis", corroborate=true,
          text="A token bucket lets a client burst up to its size, then a steady rate; a fixe…")
→ already known as [3936]: your source is added to it (2 sources)

hive_done(item="scaling your api",
          result="Read: Stripe runs a token bucket per user, in Redis, as we would; now a secon…")
→ done [4015]
```

Three links read, two findings: the token bucket one now has two sources, and is written once.

**Before deciding, it checks what is already known** about the stack, and finds your Redis note:

<!-- agent: a-search -->
```
hive_search(query="redis")
→ - The API runs one Redis, shared by every pod; it holds sessions today. #infra [90f7]
  - Scaling your API with rate limiters (Stripe) #rate-limiting [4015]
```

**It writes the decision, saying what it rests on**, answers your question with it, and leaves what
is left to do under the decision:

<!-- agent: a-decision a-done a-todo-api a-todo-web -->
```
hive_note(about="rate-limiting", relies_on="redis",
          evidence="the token bucket and header notes; Redis is already shared by every pod",
          text="Rate limits for the public API …")
→ noted [9914] under #rate-limiting

hive_done(item="rate-limit the public api",
          result="A token bucket per API key, 100 a minute with bursts of 20, kept in Redis: se…")
→ done [a91e]

hive_todo(under="rate limits", text="Build it into the api middleware, with the headers")
→ added [7803] under Rate limits for the public API [9914]

hive_todo(under="rate limits", text="Show requests left on the dashboard's API page")
→ added [ef8f] under Rate limits for the public API [9914]
```

`relies_on` records that the decision rests on the Redis note, as it is now: if that note changes,
the decision is flagged for review. `evidence` is how it knows. A note with neither is shown as
having *no source*: nobody could check it later.

<details>
<summary><b>Typing along without an assistant?</b> Make the same calls yourself.</summary>

`hive mcp --call` runs any of the agent's tools and prints what it would see:

<!-- typealong: a-about a-draft a-save a-bucket a-stripe a-again a-corroborate a-stripe-done a-search a-decision a-done a-todo-api a-todo-web -->
```bash
cd ~/acme/api
hive mcp --call hive_about subject=rate-limiting
hive mcp --call hive_note under="ratelimit header fields" evidence="the draft, sections 3 and 4" \
  text="Every response should carry RateLimit-Policy (the quota and its window) and RateLimit (what is left, and when it resets); a 429 adds Retry-After."
hive mcp --call hive_save url=https://en.wikipedia.org/wiki/Token_bucket about=rate-limiting \
  title="Token bucket (Wikipedia)" note="Bursts and a steady rate, in one rule"
hive mcp --call hive_note under="token bucket" \
  evidence="the article, compared with fixed and sliding windows" \
  text="A token bucket allows a burst up to its size, then a steady rate; a fixed window lets a client send twice its limit across a window boundary."
hive mcp --call hive_save url=https://stripe.com/blog/rate-limiters about=rate-limiting \
  title="Scaling your API with rate limiters (Stripe)" note="How a large API does it in production"
hive mcp --call hive_note under="scaling your api" \
  evidence="Stripe's post: a token bucket per user, kept in Redis" \
  text="A token bucket lets a client burst up to its size, then a steady rate; a fixed window lets it send twice its limit across a window boundary."
hive mcp --call hive_note under="scaling your api" \
  evidence="Stripe's post: a token bucket per user, kept in Redis" corroborate=true \
  text="A token bucket lets a client burst up to its size, then a steady rate; a fixed window lets it send twice its limit across a window boundary."
hive mcp --call hive_done item="scaling your api" \
  result="Read: Stripe runs a token bucket per user, in Redis, as we would; now a second source on the token bucket note."
hive mcp --call hive_search query=redis
hive mcp --call hive_note about=rate-limiting relies_on=redis \
  evidence="the token bucket and header notes; Redis is already shared by every pod" \
  text="Rate limits for the public API

- A token bucket per API key: 100 requests a minute, bursts of up to 20.
- Buckets live in Redis, so every pod sees the same one.
- Every response carries RateLimit-Policy and RateLimit; a 429 carries Retry-After."
hive mcp --call hive_done item="rate-limit the public api" \
  result="A token bucket per API key, 100 a minute with bursts of 20, kept in Redis: see Rate limits."
hive mcp --call hive_todo under="rate limits" \
  text="Build it into the api middleware, with the headers"
hive mcp --call hive_todo under="rate limits" text="Show requests left on the dashboard's API page"
```
</details>

---

## 2. The feature, in two repositories

12 October, a new session in api:

> *Build the rate limiting.*

The session remembers nothing of yesterday's, and does not need to. **It reads the decision:**

<!-- agent: b-read -->
```
hive_read(item="rate limits")
→ [9914]
  #rate-limiting · by agent 2026-10-06
  evidence: the token bucket and header notes; Redis is already shared by every pod
  links: depends-on → The API runs one Redis, shared by every pod; it holds sessi… [90f7] (unchanged since reviewed 2026-10-06 by agent)
  under it (2): Build it into the api middleware, with the headers [7803]; Show requests left on the dashboard's API page [ef8f]

  Rate limits for the public API

  - A token bucket per API key: 100 requests a minute, bursts of up to 20.
  - Buckets live in Redis, so every pod sees the same one.
  - Every response carries RateLimit-Policy and RateLimit; a 429 carries Retry-After.
```

**It records that this repository relies on it**, as it is now:

<!-- agent: b-use:head=1 -->
```
hive_use(item="rate limits")
→ api [be03] now relies on Rate limits for the public API [9914]
  …
```

It builds the middleware and runs a load test. **It keeps the results file with its note**, so the
evidence stays with the claim, and closes the to-do with what came of it:

<!-- agent: b-load b-done -->
```
hive_note(under="build it into the api", evidence="k6 against staging, 10 minutes",
          attach="loadtest.txt",
          text="Load test: 2,000 keys at 100 requests a minute each, no 429s, p99 up 1.8 ms.")
→ noted [312b] under Build it into the api middleware, with the headers [7803]

hive_done(item="build it into the api",
          result="PR #214: token-bucket middleware and the RateLimit headers; deployed 12 Octob…")
→ done [7803]
```

13 October, in web:

> *Show the limits on the dashboard.*

<!-- agent: c-use:head=1 c-done -->
```
hive_use(item="rate limits")
→ web [64e4] now relies on Rate limits for the public API [9914]
  …

hive_done(item="show requests left",
          result="PR #88: the API page shows requests left and when the bucket refills, read fr…")
→ done [ef8f]
```

Two repositories now rely on one decision. Nobody has to remember that; the hive does.

<details>
<summary><b>Typing along?</b> The same calls, with the load-test file to keep.</summary>

```bash
cd ~/acme/api
cat > loadtest.txt <<'EOF'
k6 run loadtest/ratelimit.js — staging, 10 minutes
  keys ................. 2000
  requests ............. 2,000,000 (100/min per key)
  http_req_duration .... p50 4.1ms  p99 11.8ms  (+1.8ms p99 against the baseline)
  status 429 ........... 0
EOF
```

<!-- typealong: b-read b-use b-load b-done c-use c-done -->
```bash
cd ~/acme/api
hive mcp --call hive_read item="rate limits"
hive mcp --call hive_use item="rate limits"
hive mcp --call hive_note under="build it into the api" evidence="k6 against staging, 10 minutes" \
  attach=loadtest.txt \
  text="Load test: 2,000 keys at 100 requests a minute each, no 429s, p99 up 1.8 ms."
hive mcp --call hive_done item="build it into the api" \
  result="PR #214: token-bucket middleware and the RateLimit headers; deployed 12 October."
cd ~/acme/web
hive mcp --call hive_use item="rate limits"
hive mcp --call hive_done item="show requests left" \
  result="PR #88: the API page shows requests left and when the bucket refills, read from the RateLimit header."
```
</details>

---

## 3. A bug changes the decision

3 November. Support forwards a bug, and you file it from the api repository. With no subject given,
it lands in the repository's own, `#api`:

```bash
cd ~/acme/api
hive todo "Bug: Northwind's nightly import fails with 429 after 20 requests"
```
<!-- out: bug -->
```
✓ To do [7fd9] in #api
```

> *Look into the Northwind bug.*

**The agent files the bug with the rate limits, and writes down the cause**, with where it saw it:

<!-- agent: d-move d-cause -->
```
hive_move(item="northwind", about="rate-limiting")
→ moved [7fd9] under #rate-limiting

hive_note(under="northwind", evidence="gateway logs, 3 November, 02:00 to 02:03",
          text="The import sends 60 requests in its first second: a burst of 20 empties the b…")
→ noted [1432] under Bug: Northwind's nightly import fails with 429 after 20 req… [7fd9]
```

The fix belongs in the shared decision, not only in api's code. **So it edits the decision, and Hive
answers with everything that relied on the old version:**

<!-- agent: d-edit -->
```
hive_edit(item="rate limits", evidence="Northwind's import fails at a burst of 20 (see the bug)",
          content="Rate limits for the public API …")
→ updated [9914]; now needs review: api [be03]; web [64e4]
```

**It looks at exactly what changed for this repository, brings api in line, and records that it
did**, with what it checked:

<!-- agent: d-status d-confirm d-done -->
```
hive_status()
→ api [be03] relies on Rate limits for the public API [9914]: changed since reviewed 2026-10-12 by agent
    -- A token bucket per API key: 100 requests a minute, bursts of up to 20.
    +- A token bucket per API key: 100 requests a minute, bursts of up to 60.
    +- Bursts were 20 until 3 November: too small for a batch client starting at full speed.
  1 needs review: something it relies on changed since it was reviewed. Review it, bring it in line, then hive_confirm with evidence of what you checked.

hive_confirm(evidence="Burst set to 60 in config/ratelimit.yaml; the RateLimit-Policy header says so…")
→ recorded: api [be03] reviewed against the current version of Rate limits for the public API [9914]

hive_done(item="northwind",
          result="Burst raised to 60 (PR #231); Northwind's import ran clean on 4 November.")
→ done [7fd9]
```

A review records who looked, when, and at what; it does not prove the code is right. And web still
relies on a burst of 20, which nobody has told it about. `hive read` shows what relies on it:

```bash
hive read rate limits
```
<!-- out: impact:from=Relied:head=3 -->
```
Relied on by:
  ✓ api [be03] — reviewed 2026-11-03 by agent against this version
  ✗ web [64e4] — needs review against this version
…
```

**Last, it says where things stand**, at the top of the subject, so the next session does not have
to piece it together from a dozen items:

<!-- agent: d-summary -->
```
hive_edit(item="#rate-limiting",
          content="Live in api since 12 October: a token bucket per API key, 100 requests a minu…")
→ summary of #rate-limiting updated: it comes first wherever #rate-limiting is shown
```

<details>
<summary><b>Typing along?</b> The agent's calls.</summary>

<!-- typealong: d-move d-cause d-edit d-status d-confirm d-done d-summary -->
```bash
cd ~/acme/api
hive mcp --call hive_move item=northwind about=rate-limiting
hive mcp --call hive_note under=northwind evidence="gateway logs, 3 November, 02:00 to 02:03" \
  text="The import sends 60 requests in its first second: a burst of 20 empties the bucket, and a refill of 100 a minute cannot catch up. The rate is right; the burst is too small for batch clients."
hive mcp --call hive_edit item="rate limits" \
  evidence="Northwind's import fails at a burst of 20 (see the bug)" \
  content="Rate limits for the public API

- A token bucket per API key: 100 requests a minute, bursts of up to 60.
- Bursts were 20 until 3 November: too small for a batch client starting at full speed.
- Buckets live in Redis, so every pod sees the same one.
- Every response carries RateLimit-Policy and RateLimit; a 429 carries Retry-After."
hive mcp --call hive_status
hive mcp --call hive_confirm \
  evidence="Burst set to 60 in config/ratelimit.yaml; the RateLimit-Policy header says so; PR #231"
hive mcp --call hive_done item=northwind \
  result="Burst raised to 60 (PR #231); Northwind's import ran clean on 4 November."
hive mcp --call hive_edit item="#rate-limiting" \
  content="Live in api since 12 October: a token bucket per API key, 100 requests a minute, bursts of up to 60 (20 until 3 November: too small for batch clients). The web dashboard shows what is left (PR #88)."
```
</details>

---

## 4. A fresh session catches up

20 November. Someone opens a session in web for something else entirely. Before the agent reads a
word of the task, the session-start hook has given it this:

```bash
cd ~/acme/web && hive context
```
<!-- out: context-web -->
```
# Hive — the notebook you share with the user and other agent sessions
Before starting on a subject, look at `hive about <subject>`: do not redo what is done or re-read what is read. While working: `hive note` findings, `hive todo` what is left, `hive save` links — each with `--under <the item it came from>`. When you finish: `hive done <words> --result '<what came of it>'`.

## Out of date in this project
web [64e4] relies on Rate limits for the public API [9914]: changed since reviewed 2026-10-13 by agent
1 needs review: something it relies on changed since it was reviewed. Review it, bring it in line, then hive_confirm with evidence of what you checked.

Subjects:
- infra: 1 note
- rate-limiting: 5 notes, 4 done — Live in api since 12 October: a token bucket per API key, 100 requests a minute, bursts of up to 60…
Also: 1 needs review (hive_status lists them).
```

**It catches up first.** Its last session on rate limiting ended on 13 October, so the agent asks
what changed in that subject since:

<!-- agent: e-since -->
```
hive_about(subject="rate-limiting", since="2026-10-14")
→ Changed in #rate-limiting since 2026-10-14: 4
  Added (2)
    [x] Bug: Northwind's nightly import fails with 429 after 20 requests → Burst raised to 60 (PR #231); Northwind's import ran clean on 4 November. #rate-limiting [7fd9] 2026-11-03
    - The import sends 60 requests in its first second: a burst of 20 empties the bucket, and a refill of 100 a minute cannot catch up. The rate is right; the burst… (agent) #rate-limiting [1432] 2026-11-03
  Edited (1)
    - Rate limits for the public API (agent) #rate-limiting [9914] 2026-11-03 (also sourced)
  Summaries (1)
    #rate-limiting 2026-11-03: Live in api since 12 October: a token bucket per API key, 100 requests a minute, bursts of up to 60 (20 until 3 November: too small for batch clients). The web…
```

**It does not need to be told.** It looks at the difference, updates the dashboard's copy, and
records its review:

<!-- agent: e-status e-confirm -->
```
hive_status()
→ web [64e4] relies on Rate limits for the public API [9914]: changed since reviewed 2026-10-13 by agent
    -- A token bucket per API key: 100 requests a minute, bursts of up to 20.
    +- A token bucket per API key: 100 requests a minute, bursts of up to 60.
    +- Bursts were 20 until 3 November: too small for a batch client starting at full speed.
  1 needs review: something it relies on changed since it was reviewed. Review it, bring it in line, then hive_confirm with evidence of what you checked.

hive_confirm(evidence="The API page now says bursts of up to 60; PR #97")
→ recorded: web [64e4] reviewed against the current version of Rate limits for the public API [9914]
```

<details>
<summary><b>Typing along?</b> The agent's calls.</summary>

<!-- typealong: e-since e-status e-confirm -->
```bash
cd ~/acme/web
hive mcp --call hive_about subject=rate-limiting since=2026-10-14
hive mcp --call hive_status
hive mcp --call hive_confirm evidence="The API page now says bursts of up to 60; PR #97"
```
</details>

**Nor does it redo what is done.** Later in the session, asked whether the API page could show how
many requests are left, it files that as a to-do, and is told it was done a month ago, and how:

<!-- agent: e-repeat -->
```
hive_todo(text="Show how many requests are left on the dashboard's API page")
→ not added: this looks like [ef8f] "Show requests left on the dashboard's API page", done 2026-10-13: PR #88: the API page shows requests left and when the bucket refills, read from the RateLimit header. Pass new=true if it needs doing again.
```

<details>
<summary><b>Typing along?</b> The agent's call.</summary>

<!-- typealong: e-repeat -->
```bash
cd ~/acme/web
hive mcp --call hive_todo text="Show how many requests are left on the dashboard's API page"
```
</details>

A to-do already on the list, or a finding someone already wrote down, is refused the same way,
naming the item it repeats, so the session adds to that one instead. `new=true` writes it anyway.

The whole story, in one subject: the links read and what was found in them, the decision and what
was built on it, the bug and its fix, each with its result:

```bash
hive about rate-limiting
hive status --all
```
<!-- out: about status -->
```
rate-limiting
Live in api since 12 October: a token bucket per API key, 100 requests a minute, bursts of up to 60 (20 until 3 November: too small for batch clients). The web dashboard shows what is left (PR #88).
— 2026-11-03 by agent

Links 3
  ↗ RateLimit header fields (IETF draft) read · 1 under it [0566]
    https://datatracker.ietf.org/doc/draft-ietf-httpapi-ratelimit-headers/
    What clients should see
    · Every response should carry RateLimit-Policy (the quota and its window) and RateLimit (what is left, and when it resets); a 429 adds Retry-After. · agent [796a]
  ↗ Scaling your API with rate limiters (Stripe) read · agent [4015]
    https://stripe.com/blog/rate-limiters
    How a large API does it in production
    → Read: Stripe runs a token bucket per user, in Redis, as we would; now a second source on the token bucket note.
  ↗ Token bucket (Wikipedia) read · 1 under it · agent [ee8b]
    https://en.wikipedia.org/wiki/Token_bucket
    Bursts and a steady rate, in one rule
    · A token bucket allows a burst up to its size, then a steady rate; a fixed window lets a client send twice its limit across a window boundary. · 2 sources · agent [3936]

Notes 1
  · Rate limits for the public API · agent [9914]
    ✓ Build it into the api middleware, with the headers · agent [7803]
      → PR #214: token-bucket middleware and the RateLimit headers; deployed 12 October.
      · Load test: 2,000 keys at 100 requests a minute each, no 429s, p99 up 1.8 ms. · 1 file · agent [312b]
    ✓ Show requests left on the dashboard's API page · agent [ef8f]
      → PR #88: the API page shows requests left and when the bucket refills, read from the RateLimit header.

Done 2
  ✓ Bug: Northwind's nightly import fails with 429 after 20 requests [7fd9]
    → Burst raised to 60 (PR #231); Northwind's import ran clean on 4 November.
    · The import sends 60 requests in its first second: a burst of 20 empties the bucket, and a refill of 100 a minute cannot catch up. The rate is right; the burst is too small for batch clients. · agent [1432]
  ✓ Rate-limit the public API: which scheme, how much? [a91e]
    → A token bucket per API key, 100 a minute with bursts of 20, kept in Redis: see Rate limits.

Indented: sits under the item above · [id]: use it in any command

✓ None of the 3 dependencies changed since they were reviewed
  Only recorded dependencies are checked: a basis nobody recorded, or a change nobody wrote
  down, is not seen.
```

### See it

```bash
hive graph
```

The decision on the map, with what it rests on, the two repositories that rely on it and when each
last reviewed it, and the work under it:

![The decision on the map](img/dev-map.png)

---

## What the agent used

| Tool | What for |
|---|---|
| `hive_about(subject, since)` | Look before starting: what is open, unread, known and done; or only what changed since a date |
| `hive_search(query)` · `hive_read(item)` | Find what is already known; read one item in full |
| `hive_save(url, note, title)` | Keep a source |
| `hive_note(text, under, evidence, relies_on, attach, corroborate)` | A finding or a decision: where it came from, how it is known, what it rests on, files kept with it |
| `hive_todo(text, under)` · `hive_done(item, result)` | What is left, and what came of it; a to-do already done is refused, with its result |
| `hive_move(item, about, under)` · `hive_edit(item, content, evidence)` | Fix where an item sits, or what it says |
| `hive_use(item)` · `hive_status()` · `hive_confirm(evidence)` | This repository relies on it; what changed since; reviewed, and how |

And from the terminal: `hive project init` once per repository, `hive context` from a session-start
hook, and `hive about`, `hive read`, `hive status`, `hive graph` to see where things stand.

**Good to know**

- In a repository tied with `hive project init`, `hive_use`, `hive_status` and `hive_confirm` are
  about that repository unless told otherwise (`for_item=`).
- One hive can serve every repository of a team: put it in a git remote and pull and push it like
  any repository.
- An agent working through a shell gets the same compact text from `hive` as from its tools.
- A subject that grew can be folded back to what a reader needs: a note that replaces others
  (`hive_note(replaces=...)`) takes them out of every list and brief, and what relied on them is
  flagged to review against it. `hive usage` shows which items nobody has looked at lately.
- Something that starts agents with a task in hand (a script, a CI job) can pass it:
  `hive context --goal "<the task>"` lists first what the hive knows about it, from any subject.
- `hive status` exits with 1 when something needs review: a CI step or a pre-commit hook can use that.
