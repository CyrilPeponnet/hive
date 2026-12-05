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

## Next: what people see

> Status: decided, not built (December 2026). Decided one part at a time, going through an
> outside review of Hive's UX. Little in how an item is stored changes: places become folders of
> their own (a place's page is the folder's `README.md`), so sections and labels are no longer
> inferred; `--for` writes OKF's `stale_after`, with the duration in `x-hive-for`; a folder on disk
> can name a place in `.hive.yaml`.

### What Hive is for

> Resume a line of work: see what you believe and why, what is left to do and what was ruled
> out, and be warned when something underneath changes.

Every part of the UX is measured against that sentence. Hive should not ask people to build a
knowledge graph: it builds the graph from the work they are already doing, and uses it at the
moments when where something came from, and whether it changed, matter. Today the UX asks people
to reason in the structures Hive needs internally: the first tag decides the folder, a tag turns
into a topic, a section or a label depending on where its items sit, an item can sit under
another for three different reasons. All of that goes, or goes underneath.

### Places and tags

An item lives in **one place** and carries **any number of tags**. Only places have a page.

- **A place is a folder**, shown and typed as a path: `trip`, `trip/kyoto`,
  `ideas/meeting-decisions/extraction`. The top of a path is a line of work (*Japan trip*, *14
  Maple Street*, *the meeting-decisions product*), never a subject; the folders below it are its
  parts (Kyoto, the roof, a feature, the competitors). A place has a page: its own "where things
  stand", what lives in it, and its parts. A part of a line of work is a place if things go inside
  it; something that states, does or points at something is an item.
- **A tag is an `@word`**: `@sam`, `@urgent`, `@food`. It is a filter: `hive list @sam` shows
  everything carrying it, across places. A tag has no page and no description; it exists while
  an item carries it. Of Hive's own tags, people type two: **`@todo`** (something to do) and
  **`@pinned`** (always shown to agents), in any combination. The states are set by Hive,
  through commands, and can be filtered by but not typed: `@done` and `@dead-end` by `hive done`
  (with what came of it, or why), `@unread` by adding a link with nothing said about it. Typing
  one says so: "@done is set by hive done, with what came of it". So no combination of tags is
  ever refused.
- **An item is a file**: a note, a to-do or a link. It never holds other items. A
  folder and an item never share an address.

Things in the world (a person, a competitor) are tags, or their own item: Sam is `@sam`; Otter's
page is its source, `otter.ai`, with the findings that came from it under it. Something that needs its own "where things stand" is a place (`competitors/otter/`).

This replaces the first-tag rule, sections and labels as inferred roles, the 80% rule,
`--as-section`, and tag descriptions: the tags described today were topics, and become the
descriptions of places. An item that belongs to two parts lives in one and carries the other as
a tag (`trip/kyoto @food`).

### The kinds, as people see them

| Kind | Typed as | Shown as |
|---|---|---|
| Note | `hive add "…"` | A **finding** with `--source`; a **decision** with `--reason`; a note otherwise |
| To-do | `@todo` | An **open question** when its text ends with "?"; **decided** when closed with `--reason`; a to-do otherwise |
| Link | A URL | A **source**: to read, or read. It never holds a claim |

**A source never holds a claim.** What you write is always a note; a URL is always a source.
Given both, Hive makes both, the finding with the page as its source: `hive add https://otter.ai "Otter lists action
items, not decisions" competitors/` saves the source `otter.ai` (if it is new) and the finding,
from it. A URL alone is a source to read; it stops being one when a finding comes from it, or
when it is closed (`hive done granola "nothing new"`). Lists show a source with its findings
under it. So a decision rests on the claim, not on a whole page, and when a page changes, Hive
knows which findings came from it: those are what is proposed for re-checking. When a word after
`--reason` matches both a source and a finding, the finding is taken, and the line says so: a
decision rests on claims.

What an item is follows from how it is justified: a source makes it a finding, a reason makes it a
decision. A note that rests on other notes without being a choice ("Total budget £4,200", for
the hotels and the flights) is a conclusion, shown with the decisions: a decision about what is
true. A to-do that follows from a plan stays a to-do.

States, shown in plain words: done (with what came of it), ruled out (with why), to read, may be
affected, to refresh, pinned. People never need sections, parents, `depends-on`,
`evidence` or typed links.

### Places over time

- **Renaming or moving a place** is `move`, with a place on both sides: `hive move trip/kyoto/
  trip/kansai/` takes everything inside along, sub-places included; ids stay, links follow.
- **Merging** is moving into a place that exists: `hive move trip/osaka/ trip/kansai/`. The
  target keeps its "where things stand"; the other's becomes a note in the merged place, so
  nothing is lost.
- **Deleting** is `drop`. A place holding items is refused ("move them first, or --force to drop
  them too"); an empty one goes. A place emptied by moves stays while it has a "where things
  stand"; only a person removes it.
- **"Where things stand" is the folder's `README.md`** (`trip/kyoto/README.md`): browsing the
  folder on GitHub shows the place's page, and moving the folder moves it. It replaces
  `_subjects/`.
- **A link to a place points at its "where things stand"**, never at its contents: `--reason
  trip/kyoto/` rests on Kyoto's current answer, so editing that answer may affect it, and
  changes to the items inside do not.

### Reading the arguments

The shell removes quotes before Hive sees them, so Hive reads each argument by what it contains:

| Argument | It is |
|---|---|
| Contains a space: `"Call the bank"` | Text |
| Starts with `@`: `@sam` | A tag (or one of Hive's words) |
| A URL | A source |
| Ends with `/`: `trip/kyoto/`, `t/k/`, `kyoto/` | A place |
| Anything else: `ryokan`, `Milk` | Text: plain words are joined into the text |

**Finding things.** A place or an item is found by its full path, by the start of each part
(`t/k/` is `trip/kyoto/`), by its last part alone (`kyoto/`), by its id, or, for an item, by a
word of its name. One match: it is used. Several: refused, listing them. Hive never guesses
between two. Scripts and `hive batch` should use full paths, since a shortcut that is unique today
may not be tomorrow.

**Plain words are text**, joined with any quoted text: `hive add Milk @todo` is the to-do "Milk",
`hive add Call the bank @todo` is "Call the bank". A word in `add` is never looked up as an item;
items are named only after `--source`, `--reason` and `--replaces`, and in the other verbs. A
name there that matches nothing is refused, with the near matches (`kyto`: did you mean
`kyoto/`?).

**Only `add` reads by content.** The other verbs take positions: `done ITEM result`, `edit ITEM
text`, `move ITEM where`, `link ITEM source|reason ITEM…`. After the item, words are text: `hive
done 4c1e yes` closes it with "yes".

**Places are slugs.** A place is created from what was typed, made into a slug and announced
(`"Day 2/"` becomes `day-2/`), so a path never holds a space and the space rule stays clean.

**A new source needs `https://`.** A bare `otter.ai` only matches a source that exists, by its
name; `node.js` and `config.py` stay words.

**Questions go in quotes.** zsh expands `?` before Hive sees it (`Why not Osaka?` fails with "no
matches found"); the guides say so, since Hive cannot.

**New places** are created by a trailing slash and announced. A new place whose name is nearly
that of an existing one is refused instead (`extration/`: did you mean `extraction/`?).

**Where it came from, and why.** Two kinds of link, two words:

- **source**: where you got it (you read it, quoted it, measured it);
- **reason**: why you think or do it (you concluded or chose because of it).

Three rules:

1. **A page, a file or a person is always a source**, whichever word is used; Hive says so.
2. **A note can be either**: you say whether you took from it or reasoned from it. Mika's note on
   the airport bus can be the source of a finding ("no bus after we land") or the reason for a
   plan ("take a taxi").
3. **What an item is follows**: with a reason, a decision (or a conclusion, "Total budget £4,200",
   shown with the decisions); with only a source, a finding; with neither, a note. Both: the
   reason wins.

They chain: a page is the source of a finding, and the finding is the reason for a decision. When
the page changes, the finding may be wrong, and the decision may be affected. Underneath:

| Said | Stored as | Hive does |
|---|---|---|
| source: a file | `sources`, with its sha | Flags the item when the file changes or goes missing |
| source: a page, a person, a measurement | `sources`, as text or URL | Nothing to check exactly; `--for` says how long it holds |
| source: a note | `sources`, pinned | Flags the item when the note changes |
| reason | A pinned link (`depends-on`) | Flags the item, and on through what rests on it |

Refused, in one line each: an open to-do as a reason (close it first), and a loop (an item
resting on itself through others). A place can be a reason or a source: it means its "where
things stand", not what is inside it.

Everything else that connects items today lands on these two, or is not a link. `--evidence`,
a file, a note under a link, `--corroborate`, an item in another hive used as a source:
**source**. `depends-on`, a project relying on knowledge, a to-do that follows from a plan, the
answer to a question: **reason**. `covers` and other words of one's own: a **tag**. Replacing is
an operation, a new version of the same thing, not a link. A mention in the text (`[[ffcb]]`) is
a clickable reference, with no meaning and no checks; `hive read` shows it both ways ("mentioned
in: ryokan with an onsen"), which is all `related` ever gave. Today's `answers` goes: a question is
answered by closing it `--reason` of the findings that answer it.

**Links are always written out; tags group.** One tool per job: a place says where an item
lives, a tag what goes with it, `--source` and `--reason` where it came from and why. There is
no attaching: a plain word in `add` is never looked up as an item, there are no steps and no
`under`. Work toward a question is grouped by a tag:

```
hive add "Heat pump or a new gas boiler?" @todo @boiler house/heating/
hive add "Grant pays £7,500" house/heating/ @boiler --source gov-grant
hive add "Survey says 7.2 kW minimum" house/heating/ @boiler --source survey.pdf
hive add "Get three installer quotes" @todo house/heating/ @boiler
hive list @boiler                      # the question, what is known, what is left
hive done boiler "Heat pump, GreenHeat" --reason @boiler
  ✓ Decided … reasons: Grant pays £7,500 [a1], Survey says 7.2 kW [b2], 3 quotes compared [c3]
```

**A tag never links anything.** It gathers items for display (`hive list @boiler`) and for
operations (`hive tag`, `move`, `drop`, `--reason` on a tag). `--reason @boiler` expands, at that
moment, to the notes carrying the tag (to-dos and sources skipped), and the line lists them; the
links are stored to those items, never to the tag, so tagging or untagging later changes no
reason. A follow-up says so (`hive add "Book GreenHeat" @todo --reason heat-pump`); a big piece
of work is a place. Sources add up:Sources add up: a second source keeps the first (today it replaces it),
and a URL given as a source is saved as a source of its own, so it can be checked. A person
counts as a source (`--source "Sam, 1 Dec"`); a note with none is just a note, flagged only when
something rests on it or an agent wrote it.

**Reading later is a to-do.** "Read this before the redesign" is a task, with the page as its
source:

| You type | You get |
|---|---|
| A URL alone | A source, to read |
| A URL and text | A **finding** from it |
| A URL, text and `@todo` | A **to-do** to read it, saying why (`"Read before the redesign" @todo`) |

Closing that to-do with what was found writes the finding, from the page. Text next to a URL is always a
finding, and the line says so ("Finding … from japan-guide"): a note on why to read a page is a
to-do (`"Read it: everyone recommends it" @todo`), or the URL goes alone.

**Replacing.** The new item must be of the same kind as what it replaces, and give its own links:

| Replaced | By | Which must give |
|---|---|---|
| A decision | A decision | `--reason` |
| A finding | A finding | `--source` |
| A note | A note | Nothing |

A to-do is edited or closed, never replaced. Forgetting the links is refused, listing the old
ones so any that still apply can be given again; the wrong kind is refused too. Several items of
the same kind can be replaced at once (three quotes by one summary). The replaced item leaves
the lists and stays readable, marked as replaced by the new one; what rested on it may be
affected until reviewed against the new one.

### The verbs

```
write   hive add   [text] [URL] [place/] [@tag…] [--source …] [--reason …] [--replaces …] [--for 3m|ever]
        hive edit  ITEM text [--source …] | place/ "where things stand"
        hive link  ITEM source|reason ITEM… [--remove]
        hive move  ITEM place/ | place/ place/
        hive tag   ITEM @tag… [--remove @tag…]
        hive done  ITEM "result" [--reason …] [--replaces …] [--dead-end]
        hive drop  ITEM | place/ [--force]
look    hive       (the home)
        hive list  [place/] [@tag…] [words…] [--since WHEN] [--all]
        hive read  ITEM | place/
        hive context [place/] [--about "words"] [--budget N]
check   hive review [ITEM "why it still holds"] [--diff]
folder  hive use   [place/] [--remove]
```

Plumbing, for scripts and the guides, never needed to use Hive: `--name`, `--title`,
`--description`, `--content`, `--append`, `-` (text from stdin), `--new`, `--force`.

Each write verb has one job: `add` creates, with its relations; `edit` changes text (an item's, or
a place's "where things stand"; `--source` records why the text changed, since sources add up,
while new reasons make a new decision); `link` relates, afterwards, with the relation in the middle
(`hive link d4e5 reason 8a1b`); `move` changes where an item lives (and files the inbox: `hive move e6f7 m-d/`); `tag` only adds and removes tags, never
moves, never sets a state. `done` closes, and with `--reason` decides a question. Every verb
that takes an item also takes a `@tag`, for each item carrying it (`hive move @kyoto
trip/kyoto/`). `edit --under`, `edit --top`, `edit --evidence` and `link --type` go. Plumbing
stays as it is.

### No hidden state

There is no current topic. An item with no place goes to **`inbox`**, and the line says so with
the command that moves it; from a folder set with `hive use`, it goes to that folder's place,
and the line says so too. Plain `hive` shows what is in the inbox, and filing it (by hand, or by
an assistant: "file my inbox") is where capture without filing happens. Agents always give a
place, or work from a folder set with `hive use`.

### Folders: `hive use`

A folder on disk can name a place, as `go work use` writes `go.work`: `hive use house/roof/`
writes `.hive.yaml` in the current folder. It replaces projects (`hive project init`,
`_projects/`, the `Project` type).

```
~/code/billing $ hive use dev/billing/
  → this folder uses dev/billing/ (.hive.yaml)
~/code/billing $ hive add "Retries back off with jitter" --source src/retry.py:10-30
  ✓ … in dev/billing/ (from .hive.yaml)
~/code/billing $ hive add "Buy milk" @todo home/        → home/: a place given always wins
~ $ hive add "Call the bank" @todo                      → inbox: no .hive.yaml here
```

- **It only fills in a missing place.** A place given (full path or shortcut) wins from
  anywhere; reading (`list`, `read`) does not depend on the folder at all. The hive stays one
  notebook in `~/.hive`; the folder need not be a repository (a folder of quotes for the house
  works the same, and the files cited from it are sources tracked by sha).
- **The nearest `.hive.yaml` wins**, like `.gitignore`: a monorepo has one per part. Two folders
  can use the same place (a backend and a frontend).
- **Stored by the place's id**, so `move` and renames do not break it; committed with the
  repository, since it names a place, never a path on disk.
- **What the code rests on is the place's reasons**: `hive link dev/billing/ reason
  api/retry-policy`; `hive review` from that folder shows the place first when the policy changes.
- **Agents** started in the folder take its place by default, and `hive context` starts there.
- `hive use` alone says which place this folder uses; `hive use --remove` removes the file.
  Lists mark the place "used by ~/code/billing".

### Decisions

A note written `--reason` of other items is a decision (agents: `reason=`); there is no
`@decision` tag, and a decision cannot lack its reasons, since they are what make it one. Hive
never picks the reasons itself: a wrong one gives false alarms, or no alarm where one was
trusted. A reason given as text (`--reason "Sam wants a ryokan"`, a space, so text) is written as
a note in the same place, with no source yet, and the decision rests on it: one command, and the
reason is an item that can get a source, change, and flag the decision. Written without reasons,
a note that reads like a choice stays a note, and an assistant may
suggest what it rests on.

**Changing your mind is a new decision** that `--replaces` the old one, with its own reasons:
`hive add "Rail pass after all" trip/ --reason new-fares --replaces "no rail pass"`. The page shows the current decision,
with the one it replaced and why that was taken, so nobody argues the old choice again; what
followed from the old decision may be affected. Editing a decision is for its wording only.
Unsure again: an open question, while the decision stands; closing it `--reason … --replaces`
the old decision decides it again.

**An undecided choice is an open question**: a to-do whose text ends with "?". While it is open,
the leaning is the place's "where things stand" ("Leaning no: roof risk and commute outweigh the
price"). Closing it with `--reason` decides it, in the same item: `hive done "14 maple" "No: offer
on 8 Oak Lane instead" --reason roof-work commute` shows "Decided: Should we buy 14 Maple
Street? → No…". No tentative state: undecided is a question still open.

**Decision factors are reasons.** What a choice weighed is what it was taken `--reason` of. To
compare options, give each its place and each factor a tag: `hive list house/ @roof` shows the
roof of every house, grouped by place. No scored fields: they are a schema, and go stale on
their own. `--against` goes: a grid of options and factors is asked of an assistant ("compare
the hotels on price and location"), and may come back one day as a view in the browser.

**A plan is a decision.** The to-dos that follow from it are taken `--reason` of it, so when the
plan changes they may be affected too. Anyone who wants plans grouped apart tags them `@plan`
themselves, an ordinary tag. In the trip guide, the three items tagged `@trip @plan` become
`trip/ --reason …`, and `@fact` goes: a note with a source is a finding.

### What people see

Plain `hive`, and the first page of `hive serve`, is the home:

```
$ hive
Needs you
  ! Decided: no rail pass may be affected · smartex.jp/fares changed
  ⏱ "Sam prefers a ryokan" is to refresh · 3 months old
  ○ 3 in inbox

Continue
  trip            Two weeks in Japan, Apr 3–17          2 open questions · 1 may be affected
  house           Leaning no on 14 Maple Street         waiting on roofer quote
  ideas/m-d       Build extraction first                1 source to read

Recent
  2h  Added "Single tickets save ¥29k each" in trip/getting-around
  1d  Done "Can a model detect decisions reliably?"
```

- **Needs you**: what may be affected, with what changed; what is to refresh; what is in the inbox.
- **Continue**: each line of work with its "where things stand" and counts of what is open.
- **Recent**: what changed lately, whoever changed it.
- **Search** gives each match with what it is and where it lives: "Finding · house/14-maple ·
  source: survey.pdf".

A place is one page, the same in the terminal and the browser, in the order `hive list` gives
(see *Agents*): where things stand, what needs you, what is open, what was done, decisions with
why they were taken, findings with where they came from, sources to read, what was ruled out,
and its parts, each with its own where things stand. In the browser, **History** and **Map** are tabs on
it; the graph is no longer the first thing shown. The words people read are "source", "reason",
"may be affected", "ruled out"; never section, label, parent or `depends-on`.

When an assistant writes, Hive's answer says where it saved and where it came from ("Saved in
trip/getting-around · source: smartex.jp/fares"), and what may now be affected only when the change
touches something a decision rests on. Hive does not guess meaning.

### A session

```
$ hive edit ideas/meeting-decisions/ "Is a decision log worth building? Exploring extraction first."
✓ New place ideas/meeting-decisions/, with where things stand

$ hive add "Can a model detect decisions reliably?" i/m/extraction/ @todo
✓ New place ideas/meeting-decisions/extraction/
✓ Added to-do "Can a model detect decisions reliably?" [b3b7] in …/extraction/

$ hive add https://arxiv.org/abs/2403.01234 "Decision detection in meetings: 0.81 F1 on AMI" extraction/
✓ Source arxiv.org/abs/2403.01234 [9e41] in …/extraction/
✓ Finding "Decision detection in meetings: 0.81 F1 on AMI" [c2d8] · source: arxiv.org/abs/2403.01234

$ hive done detect "yes, about 0.8 F1 in two papers" --reason c2d8
✓ Decided "Can a model detect decisions reliably?" [b3b7] → yes, about 0.8 F1 in two papers

$ hive add "Build extraction first; Jira linking second" meeting-decisions/ --reason detect otter
✓ Decision [d4e5] in ideas/meeting-decisions/ · reason: detect decisions [b3b7], Otter lists action items, not decisions [8a1b]

$ hive add "Ask Mira if her team logs decisions"
✓ Added "Ask Mira if her team logs decisions" [e6f7] in inbox · move it: hive move e6f7 m-d/
```

### When something changes

- **Two levels**, in plain words: **may be affected** (it rests on what changed) and **may be
  affected, further down** (it rests on something that may itself be affected). Both are built
  today, as "needs review" and "basis needs review".
- **Propose, never rewrite.** When a source changes, the old finding stays as it is; a new one is
  proposed next to it, and the decisions resting on the old one may be affected until someone
  accepts or dismisses it. This is review as it works today, applied to sources that check
  themselves.
- **Three answers** to "may be affected", each shown with the flag, along with what changed and
  through which item: **it still holds** (`hive review d4e5 "still ¥25k cheaper"`: recorded as
  checked, with why), **it changes** (a new decision `--replaces` it), or **unsure again** (an
  open question, closed `--reason … --replaces` it once decided).
- **"Not relevant" in one step**: dismissing a change that does not matter is a short form of
  `hive review <item> "…"`, which already records that someone looked.
- **Shelf life**: `--for` sets OKF's `stale_after`; past it the item is **to refresh**. See below.

### Sources that check themselves

Hive knows a source changed in only two ways: it can compare the content exactly, or time passes.

| Source | Example | How a change is known |
|---|---|---|
| A file, in a repository or not | `--source src/pricing.py:14-20`, `--source ~/Docs/quote.pdf` | **Exact**: its sha (of the lines, when given). Changed or missing is spotted at once; a file outside a repository is stored home-relative (`~/…`, never an absolute path) and is "can't check here" on other machines |
| A note in this hive | `--source 7305` | **Exact**: its version |
| An item in another hive | `--source https://…/hive/7305` | **Exact**: fetched and compared |
| A web page, a page behind a login | `--source https://otter.ai/pricing` | **Time**: pages change all the time in ways that do not matter |
| A person, a meeting, a measurement | `--source "Sam, 1 Dec"` | **Time** |

- **`--attach` goes.** A file is a source: Hive keeps its sha, never a copy, so a file that
  changed or went missing shows at once. Outside a repository there is no diff, only the fact.
- **`--for` says how long an item holds**: `--for 2h`, `3d`, `1w`, `3m` (months), `1y`, or
  `--for ever`. It is written as OKF's `stale_after` (§5.5), an absolute instant: now plus the
  duration. **The default is forever**: no `stale_after`, as the spec asks ("do not invent one").
  ```
  hive add "Sam prefers a ryokan" trip/ --source "Sam" --for 3m
  hive add "The ferry runs every 20 min" trip/ --source https://… --for 1w
  hive add "Build is green on main" dev/ --for 2h
  ```
- **Stale is a state of the item**, not a task: past `stale_after` it shows in *Needs you* and
  `hive review` as **to refresh**, with what rests on it. Whoever refreshes it, a person or an
  agent, answers like any change: still holds (a new `stale_after`, from the duration kept in
  `x-hive-for`),
  changes, or unsure again. Stale means "check again", not "false".
- **No saved page text.** The finding already records what the page said; to recheck a page, an
  assistant re-reads it and asks whether it still says that. Pages it cannot read are "can't
  check", never "changed".
- Exact sources need no `--for`; one can still be given (a file that is right today but should be
  looked at again in a year).

### Context and pins

**`hive usage` goes.** Hive keeps recording reads (`hive context` ranks by them). What was read
lately is *Recent* and *Continue* on the home; what nobody has read in 90 days is in the tidy-up
list of `hive review`; `hive read` shows one line on each item: "read 6 times, last 2 days ago".

**Pins are hive-wide, with no limit.** A pin is a rule or a fact that holds everywhere ("metric
units", "the repo uses uv"); the state of one line of work is its place's "where things stand",
not a pin. The five-pin limit goes. So that no pin is ever dropped unseen, `hive context` shows
pins in full while they fit, the agent's own line of work first, then the most recently changed;
the rest as one line each, and says so ("12 pinned: 7 in full, 5 as titles"). The tidy-up list
of `hive review` says when pins no longer fit in full: a nudge, never a refusal.

**`hive context [place/]`** is what an agent gets at the start of a session: for the place given,
else the folder's (`hive use`), else the home. It is, in order: how to use Hive (a few lines),
the pins, what is about `--about "words"`, the place as `hive list` shows it, and *Elsewhere*.
The budget is **16,000 characters** by default (about 4k tokens; 4,000 was a guess, and cut what
an agent needs to resume), set per call with `--budget` and per hive with `context_budget` in its
config. **It is cut from the bottom**, except what is never cut (the pins, where things stand,
what needs you, ruled out), and every cut part is named with the command that shows it.

- **`--about "words"`** (today's `--goal`) adds the items most about those words, from any
  place: the one answer to "the note was filed somewhere else". It matches words, not meaning
  (Hive has no model), ranked by matches and reads. The old `--about`, a topic given by flag,
  goes with topics; words that are exactly a place's name are pointed at it ("trip is a place:
  hive context trip/").
- **Elsewhere** is one line, counts only, for the other lines of work ("trip/: 1 needs you ·
  house/: 2 open → hive context trip/"): what needs the person reaches them through whichever
  agent they are talking to, without the details pulling that agent off its work. It is cut first.
- **Recently done** is the place's *Done* group, so it is always there; "where things stand"
  shows its age ("3 weeks ago, 6 changes since"), so an agent can offer to update it.

### Who infers what

| Who | Does what | Examples |
|---|---|---|
| **Hive guesses**, says so in one line, one command to undo | Mechanical rules, always the same answer | What `--reason @tag` expands to, listed; a place from a unique shortcut; finding or note (has it a source?); open question or to-do (does its text end with "?"); what may be affected |
| **An assistant suggests**, a person accepts | Judgement about meaning | Where an inbox item belongs; which tags; a decision's likely reasons; "6 things tagged @otter: make it a place?"; two notes that may say the same thing |
| **Only a person** | What changes what we believe | Accepting a changed source; replacing findings; closing a question as a decision; choosing a decision's reasons; merging duplicates; dismissing a change |

Hive never interprets meaning: it has no model. What needs understanding comes from an assistant,
as a proposal; what changes what we believe is confirmed by a person.

### Agents

Agents use the same model as people: places, tags, the kinds, source and reason, and the
same words in what Hive answers. Their instructions are the cheat sheet; nothing is translated
between what an agent writes and what a person reads. `hive_context` comes first, so an agent
with no session-start hook still gets what needs the person and the pins; Hive's instructions
say to call it first, instead of `hive_list`. Twelve tools, one per verb: `hive_context`,
`hive_list`, `hive_read`, `hive_add`, `hive_edit`, `hive_link`, `hive_move` (new: filing the
inbox is an assistant's job), `hive_tag`, `hive_done`, `hive_drop` (new: agents drop anything, as
people do; every drop is a commit saying who, so it can be undone), `hive_review` and
`hive_batch`. `hive_about` goes, covered by `hive_context` and `hive_list`; `hive use` has no
tool, since it writes a file in the person's folder. One tool per verb: `hive_note` and
`hive_todo`, shortcuts for `hive_add`, go.

What agents get on top is three rules, since they write the most:

- **a place is required**: an item with no place, outside a folder set with `hive use`, is
  refused. An agent can always pick one; the inbox is for people's quick capture;
- **no source is flagged**, as today: a flag, not a refusal, since an agent sometimes knows;
- **not reviewed by a person is marked** (OKF's `verified`): people see it, other agents take
  the item as information, not fact.

The last two show as one line on the item: "by claude-code, not reviewed · no source". Repeats,
near-miss place names and drops follow the rules everyone follows; *Recent* shows every change,
drops included, with who made it.

Each tool's description is short and written for an agent: what it is for, when to use it, what
is required, and what is refused. Agents write tags in plain words (`@roof`, `@sam`): a tag has no
description, so its meaning is the word and the items carrying it.

```
hive_context Call it first. What is pinned, what needs you, the place as hive_list shows it,
             and the other lines of work in one line. place="trip/" (default: the
             folder's), about="words" adds what is about them from any place.

hive_list    place="trip/": where things stand, needs you, open, done, decided, found, to read,
             ruled out, parts. tags="@sam" filters; tags="@todo" every open to-do; words=, since=.
             Nothing: the home. all=true: every line, where a group is cut.

hive_add     Write one thing, in a place (required). Text: a note. url: a source. tags="@todo": a
             to-do. source=: where it came from (page, file, person): a finding. reason=: the
             items it rests on: a decision. replaces=: a new version of the same kind, with its
             own links. for="3m": how long it holds. A repeat is refused: corroborate=true adds
             your source to it instead.

hive_done    Close a to-do or a source with what came of it. reason=: decides a question.
             replaces=: the decision it supersedes. dead_end=true: ruled out, say why.

hive_review  What may be affected, and what changed. With item= and why=: record that you checked it.
```

**What `hive_list` returns** is the outline a person sees, as compact text with ids, in this
order: where things stand (with its age), needs you, open, done (newest first: recently done),
decided, found, to read, ruled out, parts. What to act on comes first, since people and agents
mostly open a place to carry on; a cut drops the history, not the work. **Where things stand,
needs you and ruled out are never cut**: retrying a dead end is the
commonest waste, and its lines are short. **What an item rests on is shown inline**, its reasons or its
sources, up to two then "+N" (`Decided  Ryokan Kikunoya [d4e5] ← ¥15k cheaper [8a1b], near Gion
[9c3d]`): why, without a second call. **Each group shows about 10 lines, newest first**, then "+30 more:
hive list trip/kyoto/ --all" (`all=true` for an agent); the tidy-up list of `hive review` names a
place whose groups keep overflowing ("trip/kyoto/: 40 findings, consider parts"). **Parts show their "where things stand"**, one line each with
counts (`kyoto/  Ryokan booked; Nara undecided  (12, 1 needs you)`), so one list answers where the
whole line of work stands; what needs you in a part also goes up to the parent's *Needs you*, one
line each, so nothing urgent hides in a sub-folder. **Filters stay as they are**, now with a place: tags (all of them),
words, `--since` (`7d`, a date, an item), all combinable (`hive list trip/ @sam --since 7d`). **With
no place**, it is the home in text, the same as plain `hive` and `hive context` with no place:
*Needs you* on top, then each line of work with its "where things stand" and counts. **Agents
and people get the same text**: same words, order and ids, with colour and alignment only in a
terminal, so a person and an agent talking about a list see the same thing, and there is one
output to keep right. `--json` is for scripts, not agents: a full dump for tools, not a second
view.

### What does not change

The files, stable ids and links that follow a move, git and the reason in every commit, who
wrote what (a person, or an agent by name), `depends-on` pins and review through what rests on
them, evidence files with line ranges and headings, review records, dead ends, refused repeats,
`--corroborate` and `--replaces`, `@unread`, `@pinned`, `hive context` (now per place), links into other hives,
`--in-repo`, `hive batch`, bulk changes on a tag, and the guides
checked against their examples. Scripts and agents keep the full precision; people stop needing it. (The review's keep, hide or
remove table agrees with all of this, with two differences: tags stay visible, since they are
now plain filters, and sections are removed rather than hidden.)

### Existing hives

No migration in Hive. Few hives exist, and the examples are rebuilt from their scripts; the rest
are moved once by a script or an assistant, outside Hive: sections and "part of" notes become
sub-places, "Decided: …" notes and `@plan` items get their reasons as `--reason`, `@fact` and tag descriptions go,
`@inbox` becomes the place `inbox`, and a link with text becomes a source with a finding from
it. Regrouping subjects into a line of work (the trip's seven
topics into one) is judgement, so an assistant proposes it.

### Order

1. **Build it**: places and the new reading of arguments, `--source` and `--reason`, the states
   set only by commands, the inbox, `hive use`, `hive context` per place, and the agent tools and
   checks.
2. **The home and the place page**, in the terminal and the browser.
3. **The guides and examples rewritten.** The first test: if a guide still has to explain how
   Hive stores things, the abstraction is leaking.
4. **A week of real use**: Hive itself, and one line of work that is not code.
5. **Then sources that check themselves**: `--for`, *to refresh* in *Needs you*, and an
   assistant re-reading a page against its findings.

Judged by the review's three tests: capture without filing (how often did something land in the
wrong place?), resume without reconstructing (was the place page opened before deciding?), and
see the impact of a changed source without reading a graph.
