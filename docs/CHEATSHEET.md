# Hive cheat sheet

## The model

| Thing | What it is | How you make it |
|---|---|---|
| **Item** | A note, a to-do or a link. Named by `[id]`, address, name or a few words. | `hive add` |
| **Topic** | Where an item lives: the tag its folder is named after (`@sources`). | the first tag at `add` |
| **Section** | A tag whose items sit in one topic (`@anthropic` in `@sources`). `list` groups by it. | another tag |
| **Label** | A tag across topics or sections (`@fix`, `@event`): no hub of its own. | another tag |
| **Detail** | What belongs to one item: a lead, a finding, a source for it. | `--under <item>` |
| **Relation** | How two items relate: any word (`covers`). `depends-on` is checked. | `--link` / `hive link` |

**The rule:** first tag = where it lives, the rest = what it is about:
`hive add https://otter.ai "no decisions" @sources @competitor`. Hive works out whether a tag is
a section or a label from where its items are; nobody declares it.

**Where does it go?** Would it still make sense if its parent were gone? Yes: a tag. No: `--under`.
Related to something elsewhere: `--link`. A section is a tag, never a heading note.

## The topic you are on

- `hive edit @idea '…'` or `hive list @idea` puts you on `@idea`.
- Then `hive add` files under it: no tag → the topic; a new tag (`@feature`) → a section of it.
- A tag that is a topic of its own (described, or naming a folder) files the item there instead.
- `--under` always takes the parent's tag. Agents (MCP) always give their tags.

## Start an idea

```bash
hive edit @idea "What it is, in one line"        # describe the topic; you are now on it
hive edit @competitor "What we compare them on"  # what a section is for, shown under its heading
hive list @idea                                  # the outline
```

## Add

```bash
hive add "Extraction: find decisions" @feature --name extraction   # a note in a section
hive add "Can a model do it?" @todo --under extraction              # a lead under it
hive add "They use webhooks" --under otter.ai                       # what you found reading a link
hive add https://otter.ai "no decisions" @competitor --link extraction:covers   # a link, read
hive add https://granola.ai @competitor                             # a link to read later
hive add https://x.com/paper "why: the grant rules changed" @unread # to read later, and why
hive add "Bursts of 20/s" --evidence "load test, 12 May"            # how you know (a file: pinned)
hive add "Plan: ship in May" --link dates:depends-on                # flagged when dates changes
hive add "Never deploy on Friday" @pinned                           # every agent session sees it
hive add - --name budget < budget.md                                # text from a file or stdin
```

A link is named by its address (`otter.ai`); its text is what you found there. More options:
`--title` (another name) · `--description` (the line lists show) · `--attach FILE` ·
`--replaces ITEM` (folds an old one in) · `--new` (write it though it looks like a repeat) ·
`--corroborate` (add your evidence to the one it repeats) · `-e` (in your editor).

## Close

```bash
hive done "can a model" "yes, 0.8 F1 in two papers"      # the last argument: what came of it
hive done "audio input" "every tool exports text" --dead-end   # went nowhere; nobody retries it
hive done 3f2a 9c1d "both booked"                        # several, one result
hive done granola "read; nothing new"                    # a link you read
hive done @this-week "all packed"                        # every open item with the tag
```

## Change

```bash
hive edit dates "Out on 4 April"               # after its name or [id]: the new text
hive edit budget --append "Builder starts in May."
hive edit dates --evidence "airline email"     # give it a source
hive edit 3f2a --under extraction              # under another item (--top: out again)
hive edit 3f2a --under extraction --branch     # with what sits under it
hive edit @models --under inference            # every item with the tag
hive tag 3f2a @competitor @pinned              # give tags
hive tag 3f2a --remove @pinned                 # take one off
hive tag @urgent @this-week                    # every @urgent item also gets @this-week
hive tag competitors --as-section @competitor  # a heading note becomes a section
hive link otter extraction --type covers       # relate two items
hive link plan dates --type depends-on         # plan rests on dates
hive link plan @models --type depends-on       # plan rests on every @models item
hive drop "old idea"                           # remove for good
hive drop @old-tag                             # a tag nothing carries: its description goes too
```

## Look

```bash
hive list                                   # every tag, with what it holds
hive list @idea                             # the topic as an outline
hive list @todo                             # every open to-do; also @unread @done @dead-end @pinned
hive list @idea jira                        # words search, inside the tag
hive list @idea @competitor --against @feature --type covers   # who covers what; the gaps
hive list @idea --since 7d                  # what changed (a date, a span, an item)
hive list --flat                            # every item, one per line (--all: nothing cut)
hive read 3f2a                              # one item in full, with what relies on it
hive read @idea                             # a tag's description
hive serve                                  # in the browser, live: the map, and the whole hive
```

## Check

```bash
hive review                                    # what needs review; exit 1 if anything does
hive review --all --diff                       # the whole hive, with what changed, and what to tidy
hive review plan "replanned to the new dates"  # record that you checked it, and why
hive review plan "dates moved" --on dates      # only its dependency on dates
```

## In the browser (`hive serve`)

The whole hive: each topic a tree in its own colour, its sections hanging from it, its area
around its items. Links across the tree are faint until you point at an item. **Tags** shows or
hides a topic, a section or a label (Outline draws a label across topics); **Re-layout** starts
the drawing again; positions are kept per hive, so a reload changes nothing.

## The tags Hive acts on

| Tag | Rule |
|---|---|
| `@todo` | A to-do. Listed first; closed only by `done`. |
| `@unread` | A link to read later. Cleared by `done`, or by a note under it. |
| `@pinned` | Shown in full to every agent session (5 at most). |
| `@done`, `@dead-end` | Given by `done`, not by `tag`. |
| `@inbox` | Where an item lands with no tag and no topic; it leaves once tagged. |

Every other `@word` is yours: a topic or a section.

## In a list

| Mark | Means |
|---|---|
| `○` `✓` `✗` | open · done · dead end (with `→` what came of it) |
| `↗ otter.ai — …` | a link and what was found there; `unread` if not read yet |
| `·` | a note |
| `→ covers X` / `← covers: Y` | links out / links in |
| `1 open · 2 done · 1 dead end` | the to-dos under an item |
| `(agent)` | written by an agent, not reviewed by a person |
| `needs review` / `no source` | something it rests on changed / nothing says how it is known |

## Set up and upkeep

```bash
hive init                      # create the hive (~/.hive; --hive PATH or HIVE_HOME elsewhere)
hive project init              # tie this directory to an item; its tag is the default here
hive batch -m "why" < cmds.txt # several commands, one commit
hive context                   # what an agent is given at the start of a session
hive usage                     # what was read lately, and what nobody looks at
hive mcp                       # the server agents connect to (--http: by address)
```

## For agents (MCP)

`hive_list` · `hive_read` · `hive_add` · `hive_note` · `hive_todo` · `hive_done` · `hive_tag` ·
`hive_link` · `hive_edit` · `hive_review` · `hive_batch`: the same verbs. Tags are passed as
`tags="@idea @feature"`; `hive_tag(item, as_section="@competitor")` turns a heading into a section.
