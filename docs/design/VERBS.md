# Nine verbs and tags: a simpler Hive

> Status: built (December 2026), then replaced by "Next: what people see" below: topics as
> folders, sources and what an item is based on instead of typed links. **"Words", right below, is
> the one reference for what things are called**, in the page, the commands, the agents' tools, the
> code and the stored keys; where any later section uses another word, Words wins. The sections from
> "Why" up to "Next" are the earlier design, kept for its reasoning, in the words of their time; the
> guides show what Hive prints now.

## Words

One word per concept, the same in the page, the CLI, the MCP tools, the code and Hive's own stored
keys. No old names are kept: no aliases, and no readers of the old keys (a hive written before is
moved over once by `scripts/migrate_vocabulary.py`).

| Concept | Word | Page | CLI | MCP | Code | Stored |
|---|---|---|---|---|---|---|
| Where it came from | source | Source | `--source` | `source=` | `sources` | `sources` |
| What it follows from | based on | Based on | `--based-on` | `based_on=` | `based_on` | `x-hive-based-on`; a `based-on` link |
| What follows from it | used by | Used by | "Used by" in `hive read` | the same, in `hive_read` | `used_by` | — |
| The list to look at | to review | To review | `hive review` | `hive_review` | `review` | — |
| Why: a source changed | source changed | Source changed | "source changed: X" | the same | `changed` | — |
| Why: time ran out | getting old | Getting old | "getting old: written 3 months ago" | the same | `old` | — |
| When to ask again | remind | Remind me in… | `--remind 3m` | `remind=` | `remind` | `x-hive-remind`, `x-hive-remind-at` |
| Based on one to review | after | After X | "after X" | the same | `after` | — |
| An agent's note nobody looked at | new | New from claude-code | "New from claude-code" | the same | `new` | — |
| Still true | keep | Keep · Keep all | `hive keep ITEM ["note"]` | `hive_keep(item, note)` | `keep()` | `verified` |
| Not true any more | update | Update | `hive edit` (on a note to review, it also keeps it) | `hive_edit` (the same) | `edit()` | — |
| Not now: it waits | defer | Later… | `hive defer ITEM "why" [--until 1w]` | `hive_defer(item, why, until)` | `deferred` | `x-hive-deferred` |
| True then, not now | snapshot | It was true then | `hive keep ITEM --snapshot` | `hive_keep(…, snapshot=true)` | `snapshot` | `x-hive-snapshot` |
| A new version | replace | Write a new version | `--replaces` | `replaces=` | `replaces` | `superseded_by` |
| Remove | delete | Delete | `hive delete` | `hive_delete` | `delete()` | — |
| Take a change back | undo | Undo | `hive undo [CHANGE]` | `hive_undo` | `undo()` | a new commit that reverts it |
| No source | source unknown | Source unknown | "source unknown · 1 note based on it" | the same | `unknown_source` | — |
| Housekeeping | clean up | Clean up | under To review in `hive review` | the same, in `hive_review` | `cleanup` | — |
| A topic's few lines | summary | Summary | `hive edit topic/ "…"` | `hive_edit(item="topic/")` | `summary` | the topic's `README.md` |

The same everywhere, as they were: topic, note, finding, decision, to-do, done, ruled out, pinned,
tag, move, link, edit.

- **Stored keys.** Hive's own `x-hive-*` keys follow the words. The file format's standard keys
  stay as the format names them: `type`, `sources`, `resource`, `generated`, `tags`, `verified`,
  `superseded_by`, `okf_version`.
- **The terminal says what the page says**: "To review · 2", "All up to date", "pricing.py
  changed · 2 notes based on it", "source changed: src/pricing.py", "getting old: written 3 months
  ago", "after X", "Clean up", "source unknown · 1 note based on it", "Pinned: every
  agent sees these".
- **Agents read the same words**: `hive context` and the MCP instructions say `source=`,
  `based_on=`, `hive_review`, `hive_keep`, to review.
- **Undo** takes back the caller's last change to the hive, or the `CHANGE` given (a commit of the
  hive), as a new commit, with the `pin:` commit that followed it. It is refused, naming the change
  in the way, while a later change holds one of its files. The page's toasts undo through it: Keep,
  Keep all, Update, Delete, the snapshot, and tag, move, link, edit and add.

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

> Status: built (December 2026), on top of the sections above, which it replaces where they
> differ. It is written in the words of its time (place, reason, `--for`, `hive review` for what is
> now `hive keep`, `drop`); "Vocabulary" at the end renamed some of them, and [Words](#words) at
> the top names all of them now: a place is a topic, a reason is what a note is based on
> (`--based-on`), `--for` is `--remind` (stored as `x-hive-remind` and `x-hive-remind-at`), Needs
> you is To review, to check is source changed, to refresh is getting old, Tidy up is Clean up,
> "where things stand" is a topic's summary, `drop` is `delete`. Little in how an item is stored
> changed: topics are folders of their own (a topic's page is the folder's `README.md`), and a
> folder on disk can name a topic in `.hive.yaml`. "As built" at the end of this section lists
> where the build differs.

### What Hive is for

> Resume a line of work: see what you believe and why, what is left to do and what was ruled
> out, and be warned when something underneath changes.

Every part of the UX is measured against that sentence. Hive should not ask people to build a
knowledge graph: it builds the graph from the work they are already doing, and uses it at the
moments when where something came from, and whether it changed, matter. Today the UX asks people
to reason in the structures Hive needs internally: the first tag decides the folder, a tag turns
into a topic, a section or a label depending on where its items sit, an item can sit under
another for three different reasons. All of that goes, or goes underneath.

### The model on one page

| Concept | What it is | Example |
|---|---|---|
| **Topic** (was place) | Where an item lives: a folder. The top is a line of work; only topics have a page | `trip/`, `trip/kyoto/` |
| **Tag** | A group: for display and for operations, never a link | `@sam`, `@boiler` |
| **Item** | One file: a note or a to-do | `[4c1e]` |
| **source** | Where an item came from | `--source japan-guide` |
| **reason** | Why it is thought or done | `--reason dates` |
| **States** | Set by commands, never typed | done, ruled out, to read, to check, waits on, to refresh |

One tool per job: a place says where, a tag what goes together, `--source` and `--reason` where
from and why. Hive applies fixed rules and says what it did; an assistant suggests; a person
confirms what changes what we believe.

### Places

- **A place is a folder**, shown and typed as a path ending in `/`. The top of a path is a line
  of work (*Japan trip*, *14 Maple Street*, *the meeting-decisions product*), never a subject;
  the folders below are its parts (Kyoto, the roof, a feature, the competitors). A part is a
  place if things go inside it; something that states, does or points at something is an item.
  A folder and an item never share an address.
- **A place has a page**: its "where things stand", stored as the folder's `README.md` (browsing
  the folder on GitHub shows it; moving the folder moves it). It replaces `_subjects/` and tag
  descriptions.
- **New places** are created by typing one, made into a slug and announced (`"Day 2/"` becomes
  `day-2/`). A name close to an existing one is refused (`extration/`: did you mean
  `extraction/`?).
- **Renaming, moving and merging** are `move`, with a place on both sides: `hive move trip/kyoto/
  trip/kansai/` takes everything along; ids stay, links follow. Moving into a place that exists
  merges: the target keeps its "where things stand", the other's becomes a note in it.
- **Deleting** is `drop`. A place holding items is refused ("move them first, or --force"); an
  empty one goes. A place emptied by moves stays while it has a "where things stand".
- **A link to a place means its "where things stand"**, never its contents: `--reason
  trip/kyoto/` rests on Kyoto's current answer.
- **The inbox** is the place `inbox`: where an item goes when no place is given.

Things in the world are tags, items or places: Sam is `@sam`; Otter's page is a source, with the
findings that came from it; a competitor that needs its own "where things stand" is a place
(`competitors/otter/`). An item that belongs to two parts lives in one and carries the other as
a tag (`trip/kyoto/ @food`): it shows on its own place's page, and `hive list @food` gathers the
rest. A note that mixes parts ("okonomiyaki in Hiroshima, kaiseki in Kyoto") is better split.

### Tags

- **A tag is a group, never a link.** It gathers items for display (`hive list @boiler`) and for
  operations: every verb that takes an item also takes a tag, for each item carrying it (`hive
  move @kyoto trip/kyoto/`, `hive tag @ask-sam --remove @ask-sam`). A tag has no page and no
  description; it exists while an item carries it.
- **`--reason @boiler`** expands, at that moment, to the notes carrying the tag (to-dos and
  sources skipped), and the line lists them. The links are stored to those items, never to the
  tag: tagging or untagging later changes no reason.
- **Hive's own tags.** People type two, in any combination: **`@todo`** (something to do) and
  **`@pinned`** (always shown to agents). The states are set through commands, filtered by but
  never typed: `@done`, `@dead-end` and `@decided` by `hive done`, `@unread` by saving a URL alone. Typing one
  says so ("@done is set by hive done, with what came of it"), so no combination is ever refused.

Work toward a choice is grouped by a tag:

```
hive add "Heat pump or a new gas boiler?" @todo @boiler house/heating/
hive add "Grant pays £7,500" house/heating/ @boiler --source gov-grant
hive add "Survey says 7.2 kW minimum" house/heating/ @boiler --source survey.pdf
hive add "Get three installer quotes" @todo house/heating/ @boiler
hive list @boiler                      # the choice, what is known, what is left
hive done boiler "Heat pump, GreenHeat" --reason @boiler
  ✓ Decided … reasons: Grant pays £7,500 [a1], Survey says 7.2 kW [b2], 3 quotes compared [c3]
```

### Items, and what they are

What an item is follows from how it is written; it is never declared.

| You write | It is |
|---|---|
| Text | A **note** |
| Text and `--source` | A **finding** |
| Text and `--reason` | A **decision**, listed under *Decided*, choice or conclusion alike ("Total budget £4,200 ← hotels, flights"): Hive cannot tell them apart; both links: the reason wins |
| `@todo` | A **to-do**, whatever its text ("Nara or Uji?" included) |
| A to-do closed with `--reason` | **Decided** ("Decided: Should we buy 14 Maple Street? → No…"): it counts as a decision everywhere, so it can replace one and be replaced by one |
| A to-do closed without `--reason` | **Done**, even one that rested on something from the start: listed under *Done* |
| A URL alone | A **to-do to read it** ("Read: …", see Vocabulary) |
| A URL and text | A **finding** from it |
| A URL, text and `@todo` | A **to-do** to read it, saying why (`"Read before the redesign" @todo`) |

- **A source never holds a claim.** What you write is always a note; a URL is always a source.
  So a decision rests on a claim, not on a page, and when a page changes Hive knows which
  findings came from it. Text next to a URL is always a finding, and the line says so ("Finding
  … from japan-guide"): a note on why to read a page is a to-do, or the URL goes alone.
- **A source stops being "to read"** when a finding comes from it, or when it is closed (`hive
  done granola "nothing new"`). Closing a to-do to read it with what was found writes the
  finding, from the page.
- **States, in plain words**: done (with what came of it), ruled out (with why), to read, may be
  affected, to refresh, pinned. People never need sections, parents, `depends-on`, `evidence` or
  typed links.

### Source and reason

Two kinds of link, two words:

- **source**: where you got it (you read it, quoted it, measured it);
- **reason**: why you think or do it (you concluded or chose because of it).

1. **A page, a file or a person is always a source**, whichever word is used; Hive says so.
2. **A note can be either**: Mika's note on the airport bus can be the source of a finding ("no
   bus after we land") or the reason for a plan ("take a taxi").
3. **They chain**: a page is the source of a finding, the finding the reason for a decision. When
   the page changes, the finding may be wrong, and the decision may be affected.

**Reading what follows `--source` and `--reason`**, one value after another (`--source smartex
"japan rail pass"`): a URL is a page; an existing path is a file; words that match exactly one
item are that item; anything else is text: a person or a measurement for `--source`, a new note
for `--reason` (written in the same place, with no source yet, so it can get one, change, and
flag what rests on it). The line always says which it took ("source: 'a colleague' (text)"). A
word matching both a source and a finding after `--reason` takes the finding: a decision rests on
claims.

- **Sources add up**: a second source keeps the first (today it replaces it); a URL given as a
  source is saved as a source of its own, so it can be checked.
- **Refused**, in one line each: an open to-do as a reason (close it first), and a loop (an item
  resting on itself through others).
- **Mentions** (`[[ffcb]]` in the text) are clickable references, with no meaning and no checks;
  `hive read` shows them both ways ("mentioned in: ryokan with an onsen").
- **No other links.** `--evidence`, files, a note under a link, `--corroborate`, an item in
  another hive used as a source: **source**. `depends-on`, a project relying on knowledge, a
  to-do following a plan, what a choice was decided on: **reason**. `covers` and words of one's own:
  a **tag**. `related`: a mention. Replacing is an operation, not a link. There is no attaching,
  no `under` and no steps.

Underneath:

| Said | Stored as | Hive does |
|---|---|---|
| source: a file | `sources`, with its sha | Flags the item when the file changes or goes missing |
| source: a note, an item in another hive | `sources`, pinned | Flags the item when it changes |
| source: a page, a person, a measurement | `sources`, as URL or text | Nothing to compare; `--for` says how long it holds |
| reason | A pinned link (`depends-on`) | Flags the item, and on through what rests on it |

A person's note with no source is just a note, flagged only when something rests on it; an agent's is flagged when it has neither a source nor a reason.

### Decisions

- **A decision is a note with reasons**: there is no `@decision` tag, and a decision cannot lack
  its reasons. Hive never picks them: a wrong one gives false alarms, or no alarm where one was
  trusted. A note that reads like a choice but has no reasons stays a note; an assistant may
  suggest what it rests on.
- **An undecided choice is a to-do** ("Should we buy 14 Maple Street?"). While open, the leaning
  is the place's "where things stand" ("Leaning no: roof risk and commute outweigh the price").
  `hive done "14 maple" "No: offer on 8 Oak Lane" --reason roof-work commute` decides it, in the
  same item. No tentative state and no question kind: undecided is a to-do still open, and a tag
  of your own (`@decide`) groups the choices when you want them apart.
- **Adjusting is an edit**: the same choice with its details changed (the itinerary moved a day
  when the flight moved) is `hive edit`, then "still holds" with why.
- **Changing your mind is a new decision** that `--replaces` the old one, with its own reasons:
  `hive add "Rail pass after all" trip/ --reason new-fares --replaces "no rail pass"`. The page
  shows the current decision with the one it replaced and why, so nobody argues the old choice
  again; what followed from the old one may be affected.
- **Unsure again** is a to-do, while the decision stands; closing it `--reason … --replaces`
  the old decision decides it again.
- **A plan is a decision.** The to-dos that follow from it are taken `--reason` of it, so when
  the plan changes they may be affected. `@plan` is an ordinary tag, for whoever wants plans
  grouped.
- **Factors are reasons.** What a choice weighed is what it was taken `--reason` of. To compare,
  give each option its place and each factor a tag (`hive list house/ @roof`). No scored fields:
  they are a schema, and go stale. A grid of options and factors is asked of an assistant.

**Replacing.** The new item is of the same kind, and gives its own links:

| Replaced | By | Which must give |
|---|---|---|
| A decision | A decision | `--reason` |
| A finding | A finding | `--source` |
| A note | A note | Nothing |

A to-do is edited or closed, never replaced. Forgetting the links is refused, listing the old
ones so any that still apply can be given again; the wrong kind is refused too. Several items of
the same kind can be replaced at once (three quotes by one summary). The replaced item leaves the
lists, stays readable, marked as replaced; what rested on it may be affected until reviewed.

### Typing

The shell removes quotes, so `add` reads each argument by what it contains:

| Argument | It is |
|---|---|
| Contains a space: `"Call the bank"` | Text |
| Starts with `@`: `@sam` | A tag |
| `https://…` | A source |
| Ends with `/`: `trip/kyoto/`, `t/k/`, `kyoto/` | A place |
| Anything else: `Milk`, `ryokan` | Text: plain words are joined into the text |

- **Plain words are text**: `hive add Call the bank @todo` is the to-do "Call the bank". A word
  in `add` is never looked up as an item; items are named after `--source`, `--reason` and
  `--replaces`, and in the other verbs.
- **Only `add` reads by content.** The other verbs take positions: `done ITEM result`, `edit ITEM
  text`, `move ITEM where`, `link ITEM source|reason ITEM…`; after the item, words are text
  (`hive done 4c1e yes`).
- **Finding things**: by full path, by the start of each part (`t/k/` is `trip/kyoto/`), by the
  last part alone (`kyoto/`), by id, or, for an item, by a word of its name. One match is used;
  several are refused, listed; none is refused with the near matches (`kyto`: did you mean
  `kyoto/`?). Hive never guesses between two. Scripts and `hive batch` use full paths.
- **A new source needs `https://`.** A bare `otter.ai` only names a source that exists;
  `node.js` and `config.py` stay words.
- **`--title` and `--name`** name what you wrote, the note or the to-do. A source saved alongside
  takes the page's own title; to title the source, give the URL alone.
- **Text with `?` goes in quotes**: zsh expands `?` before Hive sees it. The guides say so.

### The verbs

```
write   hive add   [text] [URL] [place/] [@tag…] [--source …] [--reason …] [--replaces …] [--for 3m|ever]
        hive edit  ITEM text [--source …] [--for 3m|ever] | place/ "where things stand"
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

Each write verb has one job. `add` creates, with its links. `edit` changes text, an item's or a
place's "where things stand"; `--source` records why the text changed (sources add up), while new
reasons make a new decision. `link` relates afterwards, the relation in the middle (`hive link
d4e5 reason 8a1b`). `move` changes where an item lives, and files the inbox. `tag` only adds and
removes tags: never moves, never sets a state. `done` closes, and with `--reason` decides. `drop`
deletes; it is a commit, so it can be undone.

Plumbing, for scripts and the guides, never needed to use Hive: `--name`, `--title`,
`--description`, `--content`, `--append`, `-` (text from stdin), `--new`, `--force`, `--json`
(a full dump for tools, not a second view).

### No hidden state, and folders

There is no current topic. An item with no place goes to the **inbox**, and the line says so with
the command that moves it. Plain `hive` shows the inbox; filing it, by hand or by an assistant
("file my inbox"), is where capture without filing happens.

**`hive use house/roof/`** writes `.hive.yaml` in the current folder, as `go work use` writes
`go.work`. It replaces projects (`hive project init`, `_projects/`, the `Project` type).

```
~/code/billing $ hive use dev/billing/
  → this folder uses dev/billing/ (.hive.yaml)
~/code/billing $ hive add "Retries back off with jitter" --source src/retry.py:10-30
  ✓ … in dev/billing/ (from .hive.yaml)
~/code/billing $ hive add "Buy milk" @todo home/        → home/: a place given always wins
~ $ hive add "Call the bank" @todo                      → inbox: no .hive.yaml here
```

- **It only fills in a missing place**, and says so. Reading never depends on the folder. The
  hive stays one notebook; the folder need not be a repository.
- **The nearest `.hive.yaml` wins**, like `.gitignore`; two folders can use the same place.
- **Stored as the place's path and id**: the id when this hive has it (moves and renames do not
  break it), else the path; neither: "dev/billing/ is not in your hive: create it?". Committed
  with the repository, since it names a place, never a path on disk: a shared team hive works by
  the id, separate personal hives by the path.
- **What the code rests on is the place's reasons** (`hive link dev/billing/ reason
  api/retry-policy`); `hive review` from that folder shows the place first.
- **Agents** started in the folder take its place, and `hive context` starts there.
- `hive use` alone says which place this folder uses; `--remove` removes the file. Lists mark
  the place "used by ~/code/billing".

### What people see

Plain `hive`, `hive list` with nothing, and the first page of `hive serve` are the home:

```
$ hive
Needs you
  ! Decided: no rail pass may be affected · smartex.jp/fares changed
  ⏱ "Sam prefers a ryokan" is to refresh · 3 months old
  ○ 3 in inbox

Continue
  trip/           Two weeks in Japan, Apr 3–17          2 to do · 1 may be affected
  house/          Leaning no on 14 Maple Street         waiting on roofer quote
  ideas/m-d/      Build extraction first                1 source to read

Recent
  2h  Added "Single tickets save ¥29k each" in trip/getting-around/
  1d  Done "Can a model detect decisions reliably?"
```

- **Needs you**: what may be affected, with what changed; what is to refresh; the inbox.
- **Continue**: each line of work with its "where things stand" and counts.
- **Recent**: every change lately, drops included, with who made it.
- *Since replaced by [Where we are](#where-we-are).*
- **Search** gives each match with what it is and where it lives ("Finding · house/14-maple/ ·
  source: survey.pdf").

**A place is one page**, the same in the terminal, the browser and for an agent:

```
$ hive list trip/kyoto/
trip/kyoto/ — Ryokan for 3 nights booked; day trip to Nara undecided   (2 days ago)
Needs you    ! ryokan decision may be affected: Mika's note changed [d4e5]
Open         ? Nara or Uji on day 3 [7a1c] · ○ book the tea ceremony [b2f0]
Done         ✓ book the ryokan [a9e0] → Kikunoya, 10 April
Decided      Ryokan Kikunoya, not the Hilton [d4e5] ← ¥15k cheaper [8a1b], near Gion [9c3d]
Found        Gion is busiest 5-7pm [a1b2] ← japan-guide.com
To read      ↗ kyoto-nara-day-trips.html [85ff]
Ruled out    ✗ Stay in Osaka and commute [2175] → 45 min each way, twice a day
Parts        food/      Kaiseki on the 10th, at the ryokan   (5)
             temples/   Kinkaku-ji and Fushimi Inari, early  (3, 1 needs you)
```

- **The order is what to act on first**: where things stand (with its age), needs you, open,
  done (newest first), decided, found, to read, ruled out, parts. People and agents mostly open a
  place to carry on; a cut drops the history, not the work.
- **Never cut**: where things stand, needs you, ruled out (retrying a dead end is the commonest
  waste, and its lines are short).
- **What an item rests on is inline**, its reasons or sources, up to two then "+N".
- **Each group shows about 10 lines, newest first**, then "+30 more: hive list trip/kyoto/
  --all" (`all=true` for an agent).
- **Parts show their own "where things stand"**, one line each with counts; what needs you in a
  part also goes up to the parent's *Needs you*.
- **Filters** combine with a place: tags (all of them), words, `--since` (`7d`, a date, an item).
- **The same text for people and agents**: same words, order and ids, with colour and alignment
  only in a terminal.
- **In the browser**, History and Map are tabs on the page; the graph is no longer the first
  thing shown. The words people read are "source", "reason", "may be affected", "ruled out";
  never section, label, parent or `depends-on`.

When an assistant writes, Hive's answer says where it saved and where it came from ("Saved in
trip/getting-around/ · source: smartex.jp/fares"), and what may now be affected only when the
change touches something a decision rests on.

### When something changes

Hive knows a source changed in only two ways: it compares the content exactly, or time passes.

| Source | Example | How a change is known |
|---|---|---|
| A file, in a repository or not | `--source src/pricing.py:14-20`, `--source ~/Docs/quote.pdf` | **Exact**: its sha (of the lines, when given); changed or missing shows at once |
| A note in this hive | `--source 7305` | **Exact**: its version |
| An item in another hive | `--source https://…/hive/7305` | **Exact**: fetched and compared |
| A web page, a page behind a login | `--source https://otter.ai/pricing` | **Time** |
| A person, a meeting, a measurement | `--source "Sam, 1 Dec"` | **Time** |

- **A file is a source, never a copy** (`--attach` goes). Outside a repository there is no diff,
  only the fact; it is stored home-relative (`~/…`, never an absolute path) and shows "can't
  check here" on other machines.
- **`--for` says how long an item holds**: `--for 2h`, `3d`, `1w`, `3m` (months), `1y`, or `--for
  ever`. It is written as OKF's `stale_after` (§5.5), an absolute instant; the duration is kept in
  `x-hive-for`. **The default is forever**: no `stale_after`, as the spec asks.
  ```
  hive add "Sam prefers a ryokan" trip/ --source "Sam" --for 3m
  hive add "The ferry runs every 20 min" trip/ --source https://… --for 1w
  ```
- Exact sources need no `--for`; one can still be given (a file right today, to look at again in
  a year).
- **Stale is a state, not a task**: past `stale_after` an item is **to refresh**, in *Needs you*
  and `hive review`, with what rests on it. Stale means "check again", not "false".
- **No saved page text.** The finding records what the page said; to recheck a page, an assistant
  re-reads it and asks whether it still says that. A page it cannot read is "can't check", never
  "changed".
- **Two levels**: **may be affected** (it rests on what changed) and **may be affected, further
  down** (it rests on something that may itself be affected). Both are built today, as "needs
  review" and "basis needs review".
- **Three answers**, shown with the flag, what changed and through which item:
  - **it still holds**: `hive review d4e5 "still ¥25k cheaper"`, recorded with why (after an edit
    if its details had to move); for a stale item, a new `stale_after` from `x-hive-for`;
  - **it changes**: a new decision `--replaces` it;
  - **unsure again**: a to-do, closed `--reason … --replaces` it once decided.
- **Propose, never rewrite.** When a source changes, the old finding stays; a new one is proposed
  next to it, and what rests on the old one may be affected until someone accepts or dismisses
  it. Dismissing a change that does not matter is a short form of `hive review`.

### Review

`hive review` has two parts, nothing else:

- **Needs you**: what may be affected, what is to refresh, with what changed (`--diff` for the
  diffs). It exits 1 only when this part is not empty.
- **Tidy up**: notes with no source, what nobody read in 90 days, groups that keep overflowing,
  pins that no longer fit in full, a "where things stand" older than the changes in its place.

`hive review ITEM "why"` answers one: it still holds, recorded with why.

### Context and pins

**`hive context [topic/]`** is what an agent gets at the start of a session, built like the home
("Where we are"), for the topic given, else the folder's, else the whole hive. In order: how to use
Hive (a few lines), what needs you, the pins, what is about `--about "words"`, the topic as `hive
list` shows it, the other topics, what changed this week, and the quiet topics.

- **Budget**: 16,000 characters by default (about 4k tokens), set per call with `--budget` and
  per hive with `context_budget` in its config. **Ranked, not cut from the bottom**: what never
  goes (how to use Hive, what needs you, the pins, where things stand, ruled out), then the
  topic's own groups, then the other topics by weight, then this week and the quiet ones. A
  topic weighs by what needs checking, what is open, what other topics rest on it and what moved
  in the last four weeks, the agent's own line of work first. Every cut part is named with the
  command that shows it; the cut topics are one line.
- **`--about "words"`** adds the items most about those words, from any topic: the answer to "the
  note was filed somewhere else". Words that are exactly a topic's name are pointed at it ("trip
  is a topic: hive context trip/").
- **Other topics** are three lines each, as on the home: the sentence about where each stands and
  its counts, so what needs the person reaches them through whichever agent they talk to.
- **Recently done** is the place's *Done* group; "where things stand" shows when it was written
  ("3 weeks ago").

**Pins are hive-wide, with no limit.** A pin is a rule or a fact that holds everywhere ("metric
units", "the repo uses uv"); the state of a line of work is its "where things stand". Pins show in
full while they fit, the agent's own line of work first, then the most recently changed; the rest
as titles, said ("12 pinned: 7 in full, 5 as titles"). `hive review` nudges when pins no longer
fit, never refuses.

**`hive usage` goes.** Reads are still recorded (context ranks by them): what was read lately is
*Recent* and *Continue*; what nobody read in 90 days is in the tidy-up list of `hive review`;
`hive read` shows "read 6 times, last 2 days ago".

### Agents

Agents use the same model, words and output as people; their instructions are the cheat sheet.

**Twelve tools**, one per verb: `hive_context` (call it first: an agent with no session-start hook
still gets the pins and what needs the person), `hive_list`, `hive_read`, `hive_add`,
`hive_edit`, `hive_link`, `hive_move` (filing the inbox is an assistant's job), `hive_tag`,
`hive_done`, `hive_drop` (agents drop anything, as people do), `hive_review` and `hive_batch`.
`hive_note`, `hive_todo` and `hive_about` go; `hive use` has no tool, since it writes a file in
the person's folder.

**Three rules for agents only**, since they write the most:

- **a place is required**: outside a folder set with `hive use`, an item with no place is
  refused (the inbox is for people's quick capture); a write landing on an existing item (a
  corroboration, a repeat) needs none;
- **no source is flagged**: an agent's note with neither a source nor a reason; a flag, not a
  refusal, since an agent sometimes knows;
- **not reviewed by a person is marked** (OKF's `verified`): people see it, other agents take
  the item as information, not fact.

The last two show as one line: "by claude-code, not reviewed · no source". Everything else
(repeats, near-miss names, drops) follows the rules everyone follows.

Each description is short and written for an agent: what the tool is for, when to use it, what is
required, what is refused. Tags are plain words (`@roof`, `@sam`): a tag's meaning is the word and
the items carrying it.

```
hive_context Call it first. What is pinned, what needs you, the place as hive_list shows it,
             and the other lines of work in one line. place="trip/" (default: the folder's),
             about="words" adds what is about them from any place.

hive_list    place="trip/": where things stand, needs you, open, done, decided, found, to read,
             ruled out, parts. tags="@sam" filters; tags="@todo" every open to-do; words=, since=.
             Nothing: the home. all=true: every line, where a group is cut.

hive_add     Write one thing, in a place (required). Text: a note. url: a source. tags="@todo": a
             to-do. source=: where it came from (page, file, person): a finding. reason=: the
             items it rests on: a decision. replaces=: a new version of the same kind, with its
             own links. for="3m": how long it holds. A repeat is refused: corroborate=true adds
             your source to it instead.

hive_done    Close a to-do or a source with what came of it. reason=: decides it.
             replaces=: the decision it supersedes. dead_end=true: ruled out, say why.

hive_review  What may be affected, and what changed. With item= and why=: record that you checked it.
```

### Who infers what

| Who | Does what | Examples |
|---|---|---|
| **Hive**, saying so in one line, one command to undo | Fixed rules, always the same answer | Finding, decision or note (its links); what follows `--source`/`--reason` (item or text); what `--reason @tag` expands to; a place from a unique shortcut; what may be affected |
| **An assistant suggests**, a person accepts | Judgement about meaning | Where an inbox item belongs; which tags; a decision's likely reasons; "6 things tagged @otter: make it a place?"; two notes that may say the same thing; whether a page still says what a finding claims |
| **Only a person** | What changes what we believe | Accepting a changed source; replacing findings; deciding a choice; choosing a decision's reasons; merging duplicates; dismissing a change |

Hive never interprets meaning: it has no model.

### A session

```
$ hive edit ideas/meeting-decisions/ "Is a decision log worth building? Exploring extraction first."
✓ New place ideas/meeting-decisions/, with where things stand

$ hive add "Can a model detect decisions reliably?" i/m/extraction/ @todo
✓ New place ideas/meeting-decisions/extraction/
✓ To do "Can a model detect decisions reliably?" [b3b7] in …/extraction/

$ hive add https://arxiv.org/abs/2403.01234 "Decision detection in meetings: 0.81 F1 on AMI" extraction/
✓ Source arxiv.org/abs/2403.01234 [9e41] in …/extraction/
✓ Finding "Decision detection in meetings: 0.81 F1 on AMI" [c2d8] · source: arxiv.org/abs/2403.01234

$ hive done detect "yes, about 0.8 F1 in two papers" --reason c2d8
✓ Decided "Can a model detect decisions reliably?" [b3b7] → yes, about 0.8 F1 in two papers

$ hive add "Build extraction first; Jira linking second" meeting-decisions/ --reason detect otter
✓ Decision [d4e5] in ideas/meeting-decisions/ · reasons: detect decisions [b3b7], Otter lists action items, not decisions [8a1b]

$ hive add "Ask Mira if her team logs decisions"
✓ Added "Ask Mira if her team logs decisions" [e6f7] in inbox · move it: hive move e6f7 m-d/
```

### What goes, and what stays

**Goes**: the first-tag rule, topics, sections and labels as inferred roles, the 80% rule,
`--as-section`, tag descriptions, a current topic, `--under`, `--top`, `--evidence`, `--attach`,
typed links (`covers`, `related`, `answers`, `link --type`), `@decision`, `@fact`, projects,
`--against`, `hive usage`, the five-pin limit, `hive_note`, `hive_todo`, `hive_about`.

**Stays**, underneath or as it is: OKF files, stable ids and links that follow a move, git and
the reason in every commit, who wrote what, `depends-on` pins and review through what rests on
them, file sources with line ranges and headings, review records, dead ends, refused repeats,
`--corroborate`, `--replaces`, links into other hives, `--in-repo`, `hive batch`, bulk changes on
a tag, and the guides checked against their examples. (The review's keep, hide or remove table
agrees, with two differences: tags stay visible, since they are now plain groups, and sections
are removed rather than hidden.)

### Existing hives

No migration in Hive. Few hives exist, and the examples are rebuilt from their scripts; the rest
are moved once by a script or an assistant, outside Hive: sections and "part of" notes become
sub-places, "Decided: …" notes and `@plan` items get their reasons as `--reason`, `@fact` and tag
descriptions go, `@inbox` becomes the place `inbox`, and a link with text becomes a source with a
finding from it. Regrouping topics into a line of work (the trip's seven into one) is judgement,
so an assistant proposes it.

### As built

- **No question kind.** A to-do is a to-do whatever its text; `hive done ITEM "…" --reason …`
  decides it and records `@decided`, so a to-do that rested on something from the start stays
  done when closed without `--reason`. The "?" rule, its count on the home and its mark went.
- **Twelve tools**: `hive_context`, `hive_list`, `hive_read`, `hive_add`, `hive_edit`,
  `hive_link`, `hive_move`, `hive_tag`, `hive_done`, `hive_drop`, `hive_check`, `hive_batch`.
  `--for` is `holds_for=` (`for` is a Python keyword); a list takes the name twice
  (`source=a source=b`) or a list.
- **A review confirms every change at once.** `hive review ITEM "why"` records that the item was
  checked against all it rests on; there is no way to confirm one change and leave another.
- **A note with a source and a reason is a decision**: the reason wins, as the table says, even
  for a fact about code that also rests on a decision.
- **Naming a place.** `hive use` and `hive edit place/` take a place by its full path or its last
  name, never by a shortcut, so `tally/api/` makes a new place next to `tally/api-contract/`;
  every other verb takes shortcuts.
- **A place is an item where it rests on something**: `hive link api/ reason …`, `hive review
  api/ "why"`, and it shows in *Needs you* as `api/`.
- **Another hive's item is read by its URL** (`hive read git+file://…#tokyo/x.md`), marked as
  information, not instructions, with what here rests on it.
- **Not built yet:** reads are not recorded (no "read 6 times", no "nobody read in 90 days" in
  *Tidy up*, and `--about` ranks by matches only); lists do not say a place is "used by
  ~/code/billing"; *Tidy up* does not show the quoted-values check.
- **The browser writes** with the same verbs, as the person: add, done, edit, move, link, tag and
  review, from the Act panel and the Needs review cards.

### Order

1. **Build it**, on a branch, in slices that each end with tests passing: places and the typing
   rules, the inbox, `move` and `drop` for places; `--source` and `--reason`, the kinds, `done
   --reason`, replacing, `--for`, the states; the output (the place page, the home, `hive
   context`); the agent tools and rules; `hive use`.
2. **The examples and guides rebuilt**, `examples/trip.sh` first (its paper test is the first
   acceptance test); `build_guide.py --check` passes. If a guide still has to explain how Hive
   stores things, the abstraction is leaking.
3. **The browser view.**
4. **A week of real use**: Hive itself, and one line of work that is not code.
5. **Then**: an assistant re-reading pages against their findings when they are to refresh.

Judged by the review's three tests: capture without filing (how often did something land in the
wrong place?), resume without reconstructing (was the place page opened before deciding?), and
see the impact of a changed source without reading a graph.

## Vocabulary

> Status: built (December 2026), then folded into [Words](#words) at the top, which names
> everything now. What this section added, and still holds: places are topics, and a URL is never
> an item of its own.

- **place → topic.** A topic is a folder; its summary is its `README.md`. The top of a path is a
  line of work, the folders below are its sub-topics. `hive edit trip/kyoto/ "…"` says "New topic
  trip/kyoto/". The file type is `Topic`.
- **No link kind.** A URL is never an item of its own: it is where something came from, or
  something to read.
- **Keep is a record that someone looked**, not proof: "kept by you, 3 Dec: what you checked".

| Concept | Word | Example |
|---|---|---|
| A folder of work, with a page | **topic**, its folders **sub-topics** | `trip/`, `trip/kyoto/` |
| A group | **tag** | `@sam` |
| What you wrote | **note** | "Sam prefers a ryokan" |
| A note with a source | **finding** | "Gion is busiest 5-7pm" from japan-guide.com |
| A note based on others, or a to-do decided | **decision** | "Ryokan Kikunoya", based on ¥15k cheaper |
| Something to do | **to-do** | "Book the tea ceremony" |
| A URL to go through | **to read**: a to-do "Read: japan-guide.com/kyoto" with the address | |
| Closed | **done** (with what came of it), **ruled out** (`--ruled-out`, with why) | |

**A topic's page**, in this order: its summary, then To review · Pinned · To do · To read ·
Decisions · Findings · Notes · Done · Ruled out · Topics.

**URLs:**

| You write | It is |
|---|---|
| A URL alone | A **to-do to read it**: "Read: <the page's host and path>", with the address, under *To read* |
| A URL and text | A **finding** from that URL: one item; the URL is its source |
| A URL, text and `@todo` | A **to-do** with the address, saying why, under *To read* |
| `hive done` on a to-do with an address, with what it said | That item, in place (same id), **becomes a finding** from the URL |
| `hive done … --ruled-out "nothing new"` | Closed, ruled out: nobody reads it again |
| A finding `--source` a page still to read | The to-do to read it is done ("found: …") |

A bookmark is a finding: write what the page is for next to its URL ("JR Pass official site,
prices and passes").

**Flags fold.** A change to review is listed once with what comes after it: "· Hotels after it"
for one or two, else "· 3 more after it". **History** lists what people and agents did;
version bookkeeping (`pin:` commits) is not shown. Commit subjects say `keep:` for a keep and
`undo:` for an undo.

**In the browser**: "Around it" and "Everything" for the graph; the legend says "Cited file" and
"In another hive".

**Options**: `--ruled-out`; MCP `topic=`, `ruled_out=true`. No older names: hives written by 0.6
(`Link` and `Place` files, `place:` in `.hive.yaml`) are migrated once, outside Hive, before
this version reads them.

## Named hives

> Status: built (December 2026). A person has more than one hive (theirs, a research notebook, a
> friend's); a list of them by name saves typing their paths and their URLs.

The list is yours, not a hive's: `~/.config/hive/hives.yaml` (`$HIVE_CONFIG` names another
file). Not `.hive.yaml`, which says which topic a folder's work goes to.

```yaml
hives:
  research: ~/Dev/hive-research/notebook
  trip: ~/hive-trip
```

| You write | It does |
|---|---|
| `hive hives` | The names and their paths; the hive in use is marked |
| `hive hives add research ~/Dev/hive-research/notebook` | Adds it, once Hive finds a hive there |
| `hive hives remove research` | Takes the name off the list; the hive is not touched |
| `hive --hive research list` | Uses that hive; `--hive` still takes a path |
| `--source research:literature/token-cost/x` | A link to that item in that hive, stored as today's `git+file://…#…` URL, pinned |
| `hive read research:literature/token-cost/x` | Reads it, marked as another hive's |

- **Shown by name.** A link into a listed hive reads `research:literature/token-cost/x` in the
  terminal, for an agent and in the browser; one into a hive not listed reads as before.
- **A name** is a word: a letter, then letters, digits, `-` and `_`, never `/` or `.`;
  so `18:40`, `a.py:14`, `C:\…` and `https://…` are never read as one. `NAME:address` with a name not on
  the list is refused, with the names that are.
- **Nothing in a hive changes**: the files keep the URL, so a hive moved, shared or read by
  someone without the list still works.
- **In the browser** the hive's path at the top left opens the list; picking one opens that hive
  in the same tab (`/h/research/`), with the same token. An item "In another hive" that is listed
  opens there.

## A To review to trust

> Status: built (December 2026). Measured on two real hives, most of what was flagged was noise:
> files git had renamed, a whole file cited and edited elsewhere, and records of what happened
> flagged by later work. Every line in *To review* should be worth a person's time.

- **A file git moved is followed.** A pinned file that is missing is looked for in the repository's
  history (its renames, one after another). The same lines (or heading) at the new path: unchanged,
  and the pin follows, nothing to do. Moved and changed: *source changed*, "hive/cli.py moved to
  hive/cli/main.py, changed", with the diff there. Deleted: "deleted in a1b2c3d: *its commit's
  subject*". Keeping it pins the new path; the source keeps the name it was cited by.
- **One entry per cause.** When two notes or more are to review because of the same change (a
  file, an item, an item in another hive), *To review* says it once: "agent.py changed · 4 notes
  based on it · 15 more after it", the notes under it; `--diff` shows the change once. A note to
  review for one cause only reads as before. The count of *To review* is the count of its entries.
- **`hive keep CAUSE ["note"]`** keeps every note based on it at once, in one commit: a file
  (`agent.py`, by its path or the end of it), or an item that changed and is not itself to review.
  `hive keep ITEM ["note"]` on a note to review keeps that note; the note says what you checked,
  and is optional. `hive edit` on a note to review keeps it too: the edit is the answer.
- **A snapshot stops flagging.** `hive keep ITEM --snapshot ["note"]`: the item says what was true
  on a day (a run's results, "built", what a meeting decided); later changes to what it is based on
  do not make it wrong. Its sources stay, read "as it was, 30 Nov", and never flag again. *To
  review* suggests it for a note whose text says a date; it is never applied alone.
- In the browser, the same: a card per cause with what it affects and the diff, *Keep all* and *Go
  through them*; on a note, "Still true?" with *Keep* and *Update*, and *It was true then…* in its ⋯
  menu. Each answer's toast has *Undo*.
- **Narrower pins.** An item citing a whole file of more than 150 lines is told once, when written,
  to name what it read (`agent.py:120-160`, `agent.py#a-heading`), so only a change there flags it.
  Never refused.
- **Changed elsewhere in the file.** A whole file cited that changed, where no changed line (nor
  the two around it) holds anything the item names that the file held (a name like `_counterpart`
  or `pin_of`, a quoted value, a number, a heading, a path), is not in *To review*: one line under
  it counts them, "3 changed elsewhere in the file they cite, nothing they name: hive review
  --elsewhere", each with what it names ("nothing it names changed: _counterpart, 0.6"). They are
  not in the counts or the exit code, and are kept the same way. An item that names nothing the file holds still flags:
  Hive cannot tell, so it does not hide.

## A first visit

An empty hive asks one thing at a time, and nothing else shows until there is something to show.

- **In the browser**, the page is one calm screen: "What are you working on?" (the answer makes
  the first topic, `Japan trip` → `japan-trip/`, and is its summary; *Skip* starts in the
  inbox), then "Write anything" (one line, taken as `hive add` takes it), and how to give agents
  the tools (`claude mcp add --scope user hive -- hive mcp`, with *Copy*). The first item ends it:
  the usual page opens on that topic.
- **In the terminal**, `hive` on an empty hive says the same three steps: `hive add "…"
  my-project/`, `hive serve`, and the line for agents; `hive init` points at the first two.

## Always on

The browser is where a person works; it should be there without a terminal kept open.

- **One address that stays.** Every `hive serve` uses one token, made once and kept next to the
  list of hives (`~/.config/hive/token`, readable by you only), so a bookmark and the page's cookie
  outlive a restart. A one-off `hive serve` still takes any free port; the service takes 8800.
- **`hive serve --install`** keeps it running: a launchd agent on macOS, a systemd user unit on
  Linux, started at login and again whenever it stops, on 127.0.0.1 only. It serves the hive given
  at install (`--hive`, `$HIVE_HOME`, else `~/.hive`) and every listed hive under `/h/NAME/`, and
  prints its address. `hive serve --uninstall` takes it away. Nothing else is installed.
- **`hive open [topic]`** opens the browser on a server that is running (the service first), or
  says how to start one.
- **Older code.** Once Hive's code changed under a running server, the page says so. Run as the
  service, the page offers *Restart*: the server stops and the service starts it on the new code;
  otherwise it says to restart `hive serve`.

## The browser does the rest

What a person does every week, without a terminal.

- **Go to finds what items say**, not only their titles: the text, what came of it, where it came
  from and the tags, with plurals folded as `hive list WORDS` folds them. A title that starts with
  the words comes first, then titles holding them, then the rest. Results come grouped by topic,
  about thirty, and a match outside the title shows the words around it, marked.
- **A topic is renamed or moved** from its ⋯ menu ("Rename or move…"), as `hive move topic/ to/`:
  what is based on its items stays the same.
- **Your hives** from the menu at the top left: *Add a hive…* (a name and a folder; a folder that
  is not a hive yet can be made one, as `hive init`), and *Remove from the list*, which forgets the
  name and never touches the folder.
- **Adding asks in plain words**, below the line: "Where did you learn this?" (a source: a page, a
  file, a person) and "What is it based on?" (the items it follows from, suggested as you type).
  Both are optional; words typed in the line (`--source`, `--based-on`) still work.

## Where we are

The home, when you type `hive` or open the page, says where things are in one screen.

```
Where we are                                                  Friday 20 November

To review · 2
  ! Getting to the hotel on arrival     source changed: haneda-late-arrival (trip-mika)
  ⏱ Sam prefers a ryokan to a hotel…    getting old: written 2 months ago

Since you were here · 7 September
  ✓ You decided: Single tickets: about ¥51,000 each against ¥80,000…
  + claude-code added 5 findings and 3 to-dos in trip/

Trip                                                                 2 weeks ago
  Two weeks in Japan in April 2027 with Sam: Tokyo, Kyoto, Hiroshima, Osaka.
  ✓ Getting to the hotel on arrival · ○ 4 open · ! 1 to review · ⏱ 1 getting old
Getting around                                                       1 month ago
  No rail pass: single tickets on smartEX, about ¥51,000 each against ¥80,000.
  ✓ Rail pass or single tickets → Single tickets · ○ 1 open

Inbox · 3                                            sort them: hive list inbox/
```

- **Built from the items only, nothing invented.** A topic is two lines at most: your sentence
  (the first line of its summary), then its latest decision, what is open, to review, getting old
  and new. The most active topic first; with fewer than three lines of work, each comes with its
  parts. A topic with nothing open, to review or new folds into "4 quiet topics".
- **To review** is one line an entry, a change several notes are based on once; then "+N more:
  hive review".
- **Since you were here** compares with your last visit: what agents and other people added,
  closed or kept (grouped by who, what and where), your own decisions, and what changed in
  another hive since. Up to five lines, then "+N more". Without a visit: *This week*.
- **A visit** is kept per person and hive beside the list of hives (`visits.json` next to
  `hives.yaml`), never in the hive. `hive` and opening the page record one; a visit within the
  hour of the last keeps what it compares with, so a reload loses nothing. An agent records none.
- **Empty sections go**; "All up to date" shows under the title. The marks are Hive's:
  ✓ decided, ○ open, ! source changed, ⏱ getting old, + new.
- **In the browser** it is a dashboard: the title and date, tiles (To review, To do, To read,
  Topics, Inbox) that open their list, the To review cards beside a timeline of what changed, and
  a card per topic (its sentence, its line as marks, its last change and the last four weeks) that
  opens it. The graph is one click away (*Everything*).
- **A topic says where it is** at its top, in `hive list topic/`, the inspector and for an
  agent: its summary, then one line a kind, newest first, with "+N more":

```
trip/getting-around/                                         updated 1 month ago
No rail pass: single tickets on smartEX, about ¥51,000 each against ¥80,000.
✓ Decided    Rail pass or single tickets → Single tickets   +1 more
○ Open       Book the four shinkansen legs on smartEX, each one month before
! Source changed Getting to the hotel on arrival: haneda-late-arrival (trip-mika)
+ New        3 findings since you were here (7 September)
```
