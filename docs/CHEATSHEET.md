# Hive cheat sheet

## The model

- **Topics are folders.** `trip/kyoto/` holds items; its page (`hive edit trip/ "…"`) is its
  summary. Shortcuts work (`kyoto/`, `t/k/`); an item with no topic goes to `inbox/`.
- **What an item is follows from how you write it.** Nothing to declare.
- **Two links:** `--source` (where it came from) and `--based-on` (what it follows from). Both
  are tracked: when one changes, what is based on it, its *used by*, is *to review*.
- **Tags group** items across topics (`@ask-sam`, `@rail`). `@todo` makes a to-do, `@pinned` pins.
- Name an item by `[id]`, its address, its name, or a few words of it.

| You write | It is |
|---|---|
| Text | a **note** |
| Text `--source X` | a **finding** |
| Text `--based-on X` | a **decision** (both links: based on wins) |
| `@todo` | a **to-do**, whatever its text |
| A to-do closed `--based-on X` | **decided**: a decision from then on |
| A to-do closed `--ruled-out` | **ruled out**, with why |
| A URL alone | a to-do **to read** it, "Read: …"; closing it with what it said makes it a finding |
| A URL and text | a **finding** from that URL |
| A URL, text and `@todo` | a to-do to read it, saying why |

## Write

```bash
hive add "Gion is busiest 5-7pm" trip/kyoto/ --source japan-guide.com
hive add "Book the ryokan" @todo kyoto/ --based-on "Sam wants a ryokan" --remind 3m
hive add https://smart-ex.jp/en/ getting-around/ --title "smartEX"
hive add - trip/ --name dates --title "Dates and flights" <<'MD'      # a body from stdin
hive add "Rail pass after all" trip/ --based-on new-fares --replaces "no rail pass"
hive add "…" --corroborate --source japan-guide     # your source for something already there
hive edit trip/ "Two weeks in Japan, Apr 3-17"      # the topic's summary
hive edit dates --source "airline email" --content -
hive edit budget --append "Trains: about £600"     # a line added: still to review
hive link itinerary based-on dates                  # afterwards; --remove takes it off
hive move bank trip/                                # an item or a topic; ids and links follow
hive tag "rail pass" @ask-sam                       # --remove @ask-sam; @pinned pins
hive done "rail pass" "Single tickets" --based-on @rail
hive done nara "No free day" --ruled-out
hive delete 4c1e                                    # a commit; --force for a topic
hive undo                                           # your last change back, as a new commit
hive undo 3f2a1c9                                   # that change back
```

## Look

```bash
hive                       # where we are: to review, since you were here, each topic
hive list trip/            # a topic as one page
hive list @todo            # every open to-do; @done, @ruled-out, @pinned, @unread, or your tags
hive list trip/ ryokan --since 7d
hive read itinerary --diff # one item: source, based on, whether they changed, used by
hive read "git+file:///Users/you/hive-mika#tokyo/haneda.md"   # an item in another hive
hive read mika:tokyo/haneda  # the same, once mika is in hive hives
hive context trip/         # what an assistant gets first
hive serve trip            # the same pages in the browser, with History, Focus and the Map
hive serve --install       # keep it running, at login and whenever it stops; --uninstall
hive open trip             # open the browser on the one that runs
```

## Review

```bash
hive review                          # To review, then Clean up; exit 1 while something is to review
hive review --diff                   # with what changed
hive review --elsewhere              # a whole file changed, nothing they name: not to review
hive keep itinerary "Sunday start still fits"      # still true: kept, with what you checked
hive keep itinerary                                # the note is optional
hive keep pricing.py "VAT unchanged"               # every note based on that change, at once
hive keep 13af --snapshot "that run's results"     # it was true then: never flagged again
hive defer permit "council reopens on the 5th"     # not now: back to review in a week (--until 1m)
```

## Set up

```bash
hive init                  # ~/.hive, or $HIVE_HOME, or --hive PATH
hive use api/              # this folder's work goes to api/ (.hive.yaml); hive use --remove
hive about Trips: where, when, bookings. Not work.   # what it is for: assistants read it to pick a hive
hive hives add mika ~/hive-mika             # your hives by name: --hive mika, mika:tokyo/x
hive hives switch mika                      # work in mika from now on
hive sync                  # with its git remote: merge, check, push; --busy, --setup, --check
hive github share you/notes                 # sync through a GitHub App: setup, repos, share, clone; docs/GITHUB.md
hive batch -m "together" < commands.txt     # several commands, one commit or none; --dry-run first
hive mcp                   # the server assistants connect to; --http for a URL
hive mcp --call hive_list topic=trip/       # one tool call, from a shell
hive access invite you --admin --url https://hive.example.com   # then: hive serve --install --public URL
hive access grant trip --group eng --write  # who reaches which hive from outside; or Manage (the cog); docs/OUTSIDE.md
hive tools add files --isolated -- npx -y @modelcontextprotocol/server-filesystem .      # one per person; --shared: one for everyone
hive access grant tools/files alex          # read only: its tools that read; --write: every one; …/TOOL: one more
eval "$(hive completion zsh)"              # in ~/.zshrc: tab completes topics, items, mika:…
```

## Marks

| Mark | Means |
|---|---|
| `!` | to review: its source changed; or after one to review |
| `⏱` | to review: getting old, past what `--remind` said |
| `○` | open to-do |
| `✓` | done |
| `✗` | ruled out |
| `↗` | to read |
| `←` | its source, or what it is based on · `→` what came of it |

## The assistant's tools (MCP)

| Tool | Does |
|---|---|
| `hive_context` | call first: pins, what is to review, the topic; `about=` a question: what the notes say of it; `full=true` all of it |
| `hive_list` | a topic (`topic=`), a tag, words, since; `all=true`, then `page=` |
| `hive_read` | one item in full, or several (a list); `about=` only what it says of some words; in pages when long (`page=`), more with `full=true` |
| `hive_add` | one thing, in a topic, with `source=` (`"run: …"` a measurement) or `based_on=`; `remind=`; `verdict=`, `description=` |
| `hive_edit` | change an item's text, or a topic's summary; `append=` a paragraph; `find=` one passage, `correct=` why; a note to review is kept; `version=`: refused if it changed since read |
| `hive_link` | a source, what it is based on (`rel="based-on"`) or what it cannot hold with (`rel="contradicts"`), a sharper measurement (`rel="refines"`) |
| `hive_move` | an item or a topic to a topic |
| `hive_tag` | add tags, or `remove=true` to take them off |
| `hive_done` | close with what came of it; `based_on=` decides, `ruled_out=true` rules out, `source=` a finding with what was expected |
| `hive_delete` | delete (a commit) |
| `hive_undo` | take back your last change, or `change=` |
| `hive_review` | what is to review, the most urgent first, then what to clean up; `full=true` all of it |
| `hive_keep` | still true: `item=`, `checked=` what you checked; a note that changed: every note based on it; `snapshot=true`: true then |
| `hive_defer` | not now: `item=`, `why=` what it waits for; `until=` 1d, 1w (default), 2w, 1m |
| `hive_batch` | several changes, one commit, all or none: `operations=` (`"as"` names one, `"$name"` uses it); `dry_run=true` first |

In a note's text, `[[3f2a]]` links a note and `[[3f2a|its name|based-on]]` rests yours on it; a plain `[3f2a]` is only
words. With `hive mcp --call`, `format=json` gives the answer as data, and a list parameter takes the name twice:
`source=a source=b`.
