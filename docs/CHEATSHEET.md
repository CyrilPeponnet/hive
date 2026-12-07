# Hive cheat sheet

## The model

- **Topics are folders.** `trip/kyoto/` holds items; its page (`hive edit trip/ "…"`) says where
  things stand. Shortcuts work (`kyoto/`, `t/k/`); an item with no topic goes to `inbox/`.
- **What an item is follows from how you write it.** Nothing to declare.
- **Two links:** `--source` (shown *from*: where it came from) and `--reason` (shown *because*:
  why). Both are checked: when one changes, what is *used in* it is *to check*.
- **Tags group** items across topics (`@ask-sam`, `@rail`). `@todo` makes a to-do, `@pinned` pins.
- Name an item by `[id]`, its address, its name, or a few words of it.

| You write | It is |
|---|---|
| Text | a **note** |
| Text `--source X` | a **finding** |
| Text `--reason X` | a **decision** (both links: the reason wins) |
| `@todo` | a **to-do**, whatever its text |
| A to-do closed `--reason X` | **decided**: a decision from then on |
| A to-do closed `--ruled-out` | **ruled out**, with why |
| A URL alone | a to-do **to read** it, "Read: …"; closing it with what it said makes it a finding |
| A URL and text | a **finding** from that URL |
| A URL, text and `@todo` | a to-do to read it, saying why |

## Write

```bash
hive add "Gion is busiest 5-7pm" trip/kyoto/ --source japan-guide.com
hive add "Book the ryokan" @todo kyoto/ --reason "Sam wants a ryokan" --for 3m
hive add https://smart-ex.jp/en/ getting-around/ --title "smartEX"
hive add - trip/ --name dates --title "Dates and flights" <<'MD'      # a body from stdin
hive add "Rail pass after all" trip/ --reason new-fares --replaces "no rail pass"
hive add "…" --corroborate --source japan-guide     # your source for something already there
hive edit trip/ "Two weeks in Japan, Apr 3-17"      # where things stand
hive edit dates --source "airline email" --content -
hive edit budget --append "Trains: about £600"
hive link itinerary reason dates                    # afterwards; --remove takes it off
hive move bank trip/                                # an item or a topic; ids and links follow
hive tag "rail pass" @ask-sam                       # --remove @ask-sam; @pinned pins
hive done "rail pass" "Single tickets" --reason @rail
hive done nara "No free day" --ruled-out
hive drop 4c1e                                      # a commit: git can undo it; --force for a topic
```

## Look

```bash
hive                       # home: what needs you, what to continue, what changed lately
hive list trip/            # a topic as one page
hive list @todo            # every open to-do; @done, @ruled-out, @pinned, @unread, or your tags
hive list trip/ ryokan --since 7d
hive read itinerary --diff # one item: from, because, whether they changed, where it is used
hive read "git+file:///Users/you/hive-mika#tokyo/haneda.md"   # an item in another hive
hive read mika:tokyo/haneda  # the same, once mika is in hive hives
hive context trip/         # what an agent gets first
hive serve trip            # the same pages in the browser, with History, Around it and Everything
hive serve --install       # keep it running, at login and whenever it stops; --uninstall
hive open trip             # open the browser on the one that runs
```

## Check

```bash
hive check                           # Needs you, then Tidy up; exit 1 while something needs you
hive check --diff                    # with what changed
hive check --elsewhere               # a whole file changed, nothing they name: not in Needs you
hive check itinerary "Sunday start still fits"     # checked, recorded with why
hive check pricing.py "VAT unchanged"              # every item resting on that change, at once
hive check 13af --record "that run's results"      # a record of what was: stops flagging
```

## Set up

```bash
hive init                  # ~/.hive, or $HIVE_HOME, or --hive PATH
hive use api/              # this folder's work goes to api/ (.hive.yaml); hive use --remove
hive hives add mika ~/hive-mika             # your hives by name: --hive mika, mika:tokyo/x
hive batch -m "together" < commands.txt     # several commands, one commit or none
hive mcp                   # the server agents connect to; --http for a URL
hive mcp --call hive_list topic=trip/       # one tool call, from a shell
eval "$(hive completion zsh)"              # in ~/.zshrc: tab completes topics, items, mika:…
```

## Marks

| Mark | Means |
|---|---|
| `!` | to check: something it rests on changed; or waits on one to check |
| `⏱` | to refresh: past what `--for` said it holds |
| `○` | open to-do |
| `✓` | done |
| `✗` | ruled out |
| `↗` | to read |
| `←` | where it came from, or why · `→` what came of it |

## The agent's tools (MCP)

| Tool | Does |
|---|---|
| `hive_context` | call first: pins, what needs the person, the topic |
| `hive_list` | a topic (`topic=`), a tag, words, since |
| `hive_read` | one item in full |
| `hive_add` | one thing, in a topic, with `source=` or `reason=` |
| `hive_edit` | change an item's text, or a topic's page |
| `hive_link` | a source or a reason afterwards |
| `hive_move` | an item or a topic to a topic |
| `hive_tag` | add or remove tags |
| `hive_done` | close with what came of it; `reason=` decides, `ruled_out=true` rules out |
| `hive_drop` | delete (a commit) |
| `hive_check` | what needs checking; `item=` `why=` records that you checked |
| `hive_batch` | several commands, one commit |

A list parameter takes the name twice: `source=a source=b`.
