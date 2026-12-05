# Hive cheat sheet

## The model

- **Places are folders.** `trip/kyoto/` holds items; its page (`hive edit trip/ "…"`) says where
  things stand. Shortcuts work (`kyoto/`, `t/k/`); an item with no place goes to `inbox/`.
- **What an item is follows from how you write it.** Nothing to declare.
- **Two links:** `--source` (where it came from) and `--reason` (what it rests on). Both are
  checked: when one changes, what rests on it *may be affected*.
- **Tags group** items across places (`@ask-sam`, `@rail`). `@todo` makes a to-do, `@pinned` pins.
- Name an item by `[id]`, its address, its name, or a few words of it.

| You write | It is |
|---|---|
| Text | a **note** |
| Text `--source X` | a **finding** |
| Text `--reason X` | a **decision** (both links: the reason wins) |
| `@todo` | a **to-do**, whatever its text |
| A to-do closed `--reason X` | **decided**: a decision from then on |
| A to-do closed `--dead-end` | **ruled out**, with why |
| A URL alone | a **source**, to read |
| A URL and text | a source, and a **finding** from it |
| A URL, text and `@todo` | a to-do to read it; closing it with what you found writes the finding |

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
hive move bank trip/                                # an item or a place; ids and links follow
hive tag "rail pass" @ask-sam                       # --remove @ask-sam; @pinned pins
hive done "rail pass" "Single tickets" --reason @rail
hive done nara "No free day" --dead-end
hive drop 4c1e                                      # a commit: git can undo it; --force for a place
```

## Look

```bash
hive                       # home: what needs you, what to continue, what changed lately
hive list trip/            # a place as one page
hive list @todo            # every open to-do; @done, @dead-end, @pinned, @unread, or your tags
hive list trip/ ryokan --since 7d
hive read itinerary --diff # one item: its sources and reasons, whether they changed, what rests on it
hive read "git+file:///Users/you/hive-mika#tokyo/haneda.md"   # an item in another hive
hive context trip/         # what an agent gets first
hive serve trip            # the same pages in the browser, with History and Map
```

## Check

```bash
hive review                          # Needs you, then Tidy up; exit 1 while something needs you
hive review --diff                   # with what changed
hive review itinerary "Sunday start still fits"    # it still holds, recorded with why
```

## Set up

```bash
hive init                  # ~/.hive, or $HIVE_HOME, or --hive PATH
hive use api/              # this folder's work goes to api/ (.hive.yaml); hive use --remove
hive batch -m "together" < commands.txt     # several commands, one commit or none
hive mcp                   # the server agents connect to; --http for a URL
hive mcp --call hive_list place=trip/       # one tool call, from a shell
hive completion zsh
```

## Marks

| Mark | Means |
|---|---|
| `!` | may be affected: something it rests on changed |
| `⏱` | to refresh: past what `--for` said it holds |
| `○` | open to-do |
| `✓` | done |
| `✗` | ruled out |
| `↗` | a source |
| `←` | what it rests on (sources or reasons) · `→` what came of it |

## The agent's tools (MCP)

| Tool | Does |
|---|---|
| `hive_context` | call first: pins, what needs the person, the place |
| `hive_list` | a place, a tag, words, since |
| `hive_read` | one item in full |
| `hive_add` | one thing, in a place, with `source=` or `reason=` |
| `hive_edit` | change an item's text, or a place's page |
| `hive_link` | a source or a reason afterwards |
| `hive_move` | an item or a place to a place |
| `hive_tag` | add or remove tags |
| `hive_done` | close with what came of it; `reason=` decides, `dead_end=true` rules out |
| `hive_drop` | delete (a commit) |
| `hive_review` | what needs review; `item=` `why=` records it still holds |
| `hive_batch` | several commands, one commit |

A list parameter takes the name twice: `source=a source=b`.
