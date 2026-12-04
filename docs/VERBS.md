# Nine verbs and tags: a simpler Hive

> Status: built (December 2026). Nothing here changes how a hive is stored on disk, beyond one
> new stored label (`@dead-end`). The session below was written before it was built; the guides
> (docs/learn/, GUIDE.md, DEVELOPERS.md) show what it prints now. "As built" at the end lists
> where the build settled what the design left open.

## Why

Hive had about 30 commands and 13 MCP tools, and many of them did the same operation in a
different way:

| One operation | Done by |
|---|---|
| Create an item | `note`, `todo`, `save`, `summary`, `project init`: the same item with a different `type` |
| Change its tags | `tag --add`, `move --about`, `done` (adds `@done`), `edit --pin`, `note --pin` |
| Pin it | `note --pin`, `edit --pin`, `tag --add @pinned` |
| Say what it relies on | `use`, `link --rel depends-on`, `note --depends-on`, `todo --depends-on`, MCP `relies_on=`, `[[id\|…\|depends-on]]` |
| List to-dos | `about @todo`, `todo` with no text, `search --kind todo`, `map --about @todo` |
| Write a subject's summary | `summary`, MCP `hive_edit item=#subject` |
| Open it in a browser | `graph`, `serve` |

Using Hive to break an idea into parts (a feature with leads to explore, references,
competitors) also ran into concepts that are hard-coded where they should be the user's own:

1. `summary` refuses a subject nothing is filed under yet, so a topic cannot start from its idea.
2. `done "a few words"` fails when the words also match a link, though only one of them can be
   closed.
3. The CLI's hints quote MCP syntax (`hive_edit item=#…`).
4. A link saved with a note about what it offers is still `UNREAD`, because `--note` means "why
   read it".
5. `about` groups items by kind (to do, links, notes), so the breakdown is lost: a competitor is
   not shown under "Competitors", nor a lead under its feature.
6. A section heading ("Competitors") has to be a note, which then shows as having no source.
7. A dead end is only free text in a result.

The data is already nearly generic. A to-do closed yesterday is stored as:

```yaml
type: To-do
title: Work from audio directly?
tags: [meeting-decisions, '@done']     # the subject and the state are both tags
x-hive-under: [/meeting-decisions/extraction.md]
x-hive-closed: {by: human:…, at: …}
```

So the repetition is in the commands, not in the store. This design folds the commands into
nine verbs over one item and free tags. It keeps the few rules that make Hive worth using.

## The model

An **item** has:
- text, whose first line is its title
- an optional URL
- tags and an optional parent
- typed links and evidence
- who wrote it and when

A **tag** is any `@word`. There is one sigil for all tags: `#` starts a comment in bash, and `@`
is already Hive's label sigil. A tag can have a description; this is what a subject's summary is
today.

**Reserved tags carry rules.** Every other tag is the user's own and has none.

| Tag | Rule |
|---|---|
| `@todo` | Listed first. Closed only by `done`, with a result. |
| `@done` | Set by `done` alone, never by `tag`, so a result always comes with it. |
| `@dead-end` | `done --dead-end`: closed, shown as ✗, so nobody explores it again. |
| `@unread` | An item with a URL and no text of yours. Cleared by `done` or by an item placed under it. |
| `@inbox` | Given when an item has no other tag. Dropped once it gets one. |
| `@pinned` | Shown in full to every session; at most 5. |
| `@project` | Tied to a directory by `project init`. |

`@waiting`, `@urgent`, `@feature`, `@competitor` and the like are not reserved.

**Link types are free words too.** Two carry rules:
- `depends-on` is pinned to the target's version, and flags the item when the target changes.
- `evidence` counts as a source.

Any other word (`covers`, `cites`, `contradicts`…) is a label that is shown.

**Two rules in `add`:**
- An argument that is exactly `@name` is a tag. An argument starting with `http` is the URL.
  Everything else is the text. Since the text is one quoted argument, `"@cyril said…"` stays
  text.
- An item placed under another takes its parent's first tag, and only that. A lead under a
  `@feature` is in the same topic, but is not itself a `@feature`.

**Source:** an item with items under it is a heading and needs no source. An item with nothing
under it and no evidence still shows "no source".

## The verbs

```
write   hive add  [text] [URL] [@tag…] [--under ITEM] [--link ITEM[:type]] [--evidence E] [--attach F] [--name N]
        hive edit ITEM [text] [--evidence E] [--attach F] [--title T] [--under ITEM | --top]
        hive tag  ITEM @tag… [--remove @tag…]
        hive link FROM TO [--type WORD]                          # default: related
        hive done ITEM "result" [--dead-end]                     # matches only to-dos and unread items
        hive drop ITEM
look    hive list [@tag…] [words…] [--since WHEN] [--against @tag] [--flat] [--all]
        hive read ITEM
check   hive review [ITEM "why it still holds"] [--diff]
```

`ITEM` is an `[id]`, an address, a name or a few words, as today. For `edit` and `read` it may
also be a `@tag`, meaning the tag's description; `edit @x "…"` creates the tag if it is new.

Plumbing stays as it is: `init`, `project`, `serve`,
`batch`, `mcp`, `context`, `usage`, `completion`, `reindex`, `help`.

### `list`

- With no tag, it lists the tags and their counts.
- Several tags select the items that have all of them. Words search within that selection.
- The selection is shown as a tree, following parents. Top-level items are grouped by their
  other non-reserved tags, so sections come from tags and nobody declares them. An item with two
  such tags is shown in the first group and named in the other.
- Within each item, open `@todo` items come first, followed by done and dead-end ones with their
  results.
- An item with to-dos under it shows a tally: `1 open · 1 done · 1 dead end`.
- A link shows its text, or `@unread` if nobody has written anything about it.
- Links are shown both ways: `→ covers Extraction` on the source, `← covers: Otter, Fireflies` on
  the target.
- `--against @tag` draws a table. The rows are the selection, the columns are the items with that
  tag, and a cell is marked when a row links to a column. A column with no mark is said out
  loud.
- `--flat` gives one item per line, for scripts and `grep`.

## A session

### Catch the idea, then make it a topic

```
$ hive add "idea: meeting notes → tracked decisions, linked to tickets"
✓ Added [1d59] @inbox

$ hive edit @meeting-decisions "A decision log from meetings and Slack, linked to the Jira tickets it affects"
✓ Created @meeting-decisions

$ hive tag 1d59 @meeting-decisions
✓ [1d59] @meeting-decisions (left @inbox)
```

### Features and their leads

```
$ hive add "Extraction: find decisions in a transcript" @meeting-decisions @feature
✓ Added [5e2f] @meeting-decisions @feature
$ hive add "Jira linking: decision ↔ ticket, both ways" @meeting-decisions @feature
✓ Added [9333] @meeting-decisions @feature

$ hive add "Can a model detect decisions reliably?" @todo --under extraction
✓ Added [b3b7] @todo under Extraction [5e2f] · @meeting-decisions from its parent
$ hive add "Decisions or action items? Ask 5 people" @todo --under extraction
$ hive add "Work from audio directly?" @todo --under extraction
$ hive add "Does Jira's API allow back-links?" @todo --under jira
```

### Competitors and references: a section is a tag

```
$ hive add https://otter.ai "Otter: transcripts and summaries; action items, no decisions" @meeting-decisions @competitor
✓ Added [dcbd] link · read
$ hive add https://fireflies.ai "Fireflies: action items, CRM sync; no decision tracking" @meeting-decisions @competitor
$ hive add https://granola.ai @meeting-decisions @competitor
✓ Added [7f10] link · @unread (nothing written about it yet)
$ hive add https://arxiv.org/abs/… "Decision detection in meetings: 0.8 F1 on the AMI corpus" @meeting-decisions @reference
```

### Close leads: `done` only matches what it can close

```
$ hive done "audio directly" "every tool already exports text" --dead-end
✓ Dead end [2175]
$ hive done "detect decisions" "yes, about 0.8 F1 in two papers"
✓ Done [b3b7]
```

### Relate items: `covers` is a word the user made up

```
$ hive link otter extraction --type covers
$ hive link fireflies extraction --type covers
```

### Look at it

```
$ hive list @meeting-decisions
# @meeting-decisions
A decision log from meetings and Slack, linked to the Jira tickets it affects.

@feature (2)
  Extraction: find decisions in a transcript [5e2f]           1 open · 1 done · 1 dead end
    [ ] Decisions or action items? Ask 5 people [b242]
    [x] Can a model detect decisions reliably? → yes, about 0.8 F1 [b3b7]
    [✗] Work from audio directly? → every tool already exports text [2175]
    ← covers: Otter, Fireflies
  Jira linking: decision ↔ ticket, both ways [9333]            1 open
    [ ] Does Jira's API allow back-links? [cf3c]
@competitor (3)
  Otter: transcripts and summaries; action items, no decisions [dcbd]   → covers Extraction
  Fireflies: action items, CRM sync; no decision tracking [8b24]        → covers Extraction
  granola.ai @unread [7f10]
@reference (1)
  Decision detection in meetings: 0.8 F1 on the AMI corpus [a1b5]
untagged
  idea: meeting notes → tracked decisions, linked to tickets [1d59]
```

### Compare

```
$ hive list @meeting-decisions @competitor --against @feature
              Extraction   Jira linking
  Otter           ✓
  Fireflies       ✓
  granola.ai      ?  (unread)
  → Jira linking: covered by none
```

### Slice it

```
$ hive list                                  # the tags, with counts
$ hive list @todo                            # every open to-do, in every topic
$ hive list @unread                          # what is left to read
$ hive list @meeting-decisions jira          # words search within the tag
$ hive list @meeting-decisions --since 7d    # what changed
```

### Say what a plan rests on, and review it when that changes

```
$ hive link "jira linking" fireflies --type depends-on
✓ Jira linking [9333] depends on Fireflies [8b24] as it is now
```

A week later an agent re-reads Fireflies' site and edits the item:

```
$ hive review
Needs review (1)
  Jira linking [9333] depends on Fireflies [8b24], which changed:
  - Fireflies: action items, CRM sync; no decision tracking
  + Fireflies: action items, CRM sync; decision log with Jira sync

$ hive review "jira linking" "the gap is narrower: only two-way links are left"
✓ Reviewed [9333] against Fireflies
```

Hive does not watch web pages. It flags what depends on an item when that item changes.

## Old commands

| Today | Becomes |
|---|---|
| `note "x"` | `add "x"` |
| `todo "x"` | `add "x" @todo` |
| `save URL --note "why"` | `add URL "why" @unread` (`add URL "what it says"` for a link already read) |
| `project init` | `project init` (adds `@project` and the directory pointer) |
| `summary S "x"`, MCP `edit item=#S` | `edit @S "x"` |
| `tag --add X --remove Y` | `tag ITEM @X --remove @Y` |
| `move --about S` | `tag ITEM @S --remove @old` |
| `move --under X`, `move --top` | `edit ITEM --under X`, `edit ITEM --top` |
| `note --pin`, `edit --pin` | `tag ITEM @pinned` |
| `use X --for Y`, `--depends-on X`, `link --rel depends-on` | `link Y X --type depends-on`, or `add … --link X:depends-on` |
| `done X --result R` | `done X "R"` (`--dead-end` is new) |
| `about S` | `list @S` |
| `about @todo`, `todo` with no text | `list @todo` |
| `map` | `list --flat` |
| `search words` | `list words` |
| `status`, `confirm` | `review`, `review ITEM "why"` |
| `graph` | `serve` (the page is served; `--static` was dropped later, when the whole hive moved to Cytoscape.js) |

The old commands are gone: no aliases. `map`'s check of what needs tidying (dead links, items with no description) is printed by `review --all`.

**MCP** gets the same verbs: `hive_add`, `hive_edit`, `hive_tag`, `hive_link`, `hive_done`,
`hive_list`, `hive_read`, `hive_review`, `hive_batch`. `hive_note` and `hive_todo` stay as thin
shortcuts over `hive_add`, since agents reach for those names unprompted. Each surface writes
hints in its own syntax (issue 3).

## What stays hard-coded, and why

The code checks an item's kind in about 76 places (`notebook.py` 23, `web.py` 16, `cli.py` 14,
and others). Most of these checks encode behaviour, and the behaviour stays:

- **A to-do closes with a result.** That is why dead ends are remembered.
- **A link is unread until it has been dealt with.** That feeds an agent's start list.
- **A parent, a typed link and evidence carry versions.** They drive review.
- **Who wrote an item is kept.** A person's note and an agent's note are not equal.

The names become generic; the rules do not.

## On disk

- `type:` stays, so a hive is still an Open Knowledge Format bundle and other OKF tools still
  read it. `@todo` is how the interface spells `type: To-do`.
- `@done` is already stored as a tag, and subjects already are tags.
- Unread is still worked out rather than stored.
- New: the `@dead-end` tag. A tag's description is stored where a subject's summary is today
  (`_subjects/<tag>.md`).
- An item's folder is its first non-reserved tag, as with a subject today.

No existing hive needs to be migrated.

## Risks

- **Tag sprawl.** `@competitor` and `@competitors` split a section. `add` and `tag` should
  complete existing tags and warn on a near match, as subjects do today.
- **Agents lose guidance.** `hive_todo` explains itself; `tags="@todo"` has to be remembered.
  The shortcuts and the MCP instructions carry the reserved tags.
- **`list` is the product.** If it does not render the tree, the groups, the tallies and the
  verdicts, it is a step back from `about`. It is the larger part of the work.

## Work

1. `list`: the tree, the groups from tags, the tallies, links shown both ways, `--against`,
   `--flat`.
2. `add` and `tag`, built on today's `note`, `todo`, `save` and `tag`: parsing `@` and URLs, the
   parent's first tag, `@inbox`, read versus unread links.
3. `done` matching only what it can close; `--dead-end`.
4. `edit @tag` creating a tag's description; `--under`/`--top` moved from `move`.
5. `link --type` with free words; `use` and `--depends-on` folded into it.
6. `review`, merging `status` and `confirm`.
7. The MCP verbs; hints in each surface's own syntax.
8. `GUIDE.md`, the MCP instructions, and the tests.

## As built

- **A tag of one's own is stored as a subject.** `@competitor` is a subject like `@heating`, with
  its own item in `_subjects/`, which holds its description. A label written before
  (`@urgent`) still counts as the tag everywhere a tag is asked for (`list`, `tag`, `move`), and
  `tag --remove` takes it off.
- **`tag` moves a file only when the tag its folder is named after is removed.** An item that
  leaves `@inbox` moves into the folder of its new tag; links to it follow.
- **A tag with a description stays when nothing carries it.** `edit @idea '…'` can come before
  the first item, and `list @idea` then shows the description.
- **`done` with several arguments.** After an [id] the words are the result (`hive done 3f2a
  shipped`). Otherwise, if the words don't name an item, the last argument is the result
  (`hive done 'three quotes' 'GreenHeat'`). `'-'` reads it from stdin. A result stays optional, with a
  warning, except for `--dead-end`.
- **Groups in `list`** come in the order their first item was made. Inside a group, open to-dos
  come first, then notes and links, then what is done, then dead ends. A group of more than 40
  shows its newest 40, saying how many earlier ones there are.
- **Hints in each reader's syntax.** The text an agent reads says `hive_edit item=@x …`; the same
  text, piped from the CLI, says `hive edit @x '…'`.
- **No old commands, no duplicate flags.** `note`, `todo`, `save`, `summary`, `about`, `search`,
  `map`, `move`, `use`, `status`, `confirm`, `graph`, `changes` and `impact` are removed, as are
  `tag --add`, `link --rel`, `edit --pin` and `done --result`. `review --all` also lists what is
  worth tidying, which `map` used to.
- **MCP: eleven tools.** `hive_list`, `hive_read`, `hive_add`, `hive_note`, `hive_todo`,
  `hive_done`, `hive_tag`, `hive_link`, `hive_edit`, `hive_review` and `hive_batch`. `hive_link`
  with `type="depends-on"` and no `item` makes this project rely on its target, as `hive_use` did.
- **The topic you are on.** `edit @x '…'`, and `list @x` when `@x` is a topic (a tag an item's
  folder is named after, or one described and not used yet), make `@x` the current topic, kept in
  Hive's cache like what was read. A CLI `add` with no topic of its own files under it, and a tag
  that is not a topic (`@feature`, new or used inside it) becomes one of its sections; a tag that
  is a topic of its own files the item there instead. Agents pass their tags, so MCP has no
  current topic.
- **A link is named by its address** (`otter.ai`); its text is what was found there, or why to
  read it. Lists show `↗ otter.ai — what it says`, with no URL line and only `unread` marked.
- **`list --against @tag` counts what each row links to**, not links back from a column; `--type`
  keeps one type (`--type covers`). A description written the same day as the items after it is
  not reported out of date.
- **Topics, sections and labels.** A topic is the tag an item's folder is named after: the first
  tag given at `add`. Another tag whose items sit (at least 80%) in one topic is a section of it;
  one spread over topics, or on items that mostly carry another section, is a label across them.
  Nobody declares which: Hive reads it from where the items are. In the browser a topic has a hub
  and an area, a section a small hub hung from its topic's, a label neither (an outline on
  request). `hive drop @tag` removes a tag nothing carries any more, with its description.
