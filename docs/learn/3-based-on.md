# 3. Plans based on facts

Bookings are built on facts. When a fact changes, something built on it may now be wrong, and
it's easy to forget one. Hive can tell you which.

---

## Say what it is based on

You book the movers and the van's parking permit, both for moving day. Say so with `--based-on`:
the booking is based on moving day. An item based on another is a **decision**.

```bash
hive add "Swift Movers booked for Saturday 14 March, 8am." move/ --name booking --based-on moving-day
hive add "Parking permit for the van on moving day." move/ --name permit --based-on moving-day
hive done "book swift movers" "Booked for the 14th, 8am"
```
<!-- out: r-booking r-permit r-booked -->
```
✓ Decision "Swift Movers booked for Saturday 14 March, 8am." [d292] in move/ · based on: Moving day: Saturday 14 March. [8703]
✓ Decision "Parking permit for the van on moving day." [4660] in move/ · based on: Moving day: Saturday 14 March. [8703]
✓ Done "Book Swift Movers for moving day" [9e76] → Booked for the 14th, 8am
```

Two words for two kinds of link: `--source` is where you got something (a page, a person, a
document), `--based-on` is what a decision follows from.

---

## A fact changes

The buyers ask for one more week. Update moving day, and say where the new date came from:

```bash
hive edit moving-day "Moving day: Saturday 21 March." --source "the buyers asked for one more week"
hive review
```
<!-- out: r-change r-status -->
```
✓ Edited "Moving day: Saturday 21 March." [8703] · source: the buyers asked for one more week

To review · 1
  ! Moving day: Saturday 21 March. changed · 2 notes based on it
      Swift Movers booked for Saturday 14 March, 8am. [d292]
      Parking permit for the van on moving day. [4660]
```

`hive review` lists what is **to review**: the booking and the permit were made for the old date,
so their source changed, and they are listed together under the change they are based on.
`hive review --diff` also shows what changed, line by line.

In the browser, *To review* shows the change once, with the notes based on it, and asks if they are
still true: ✓ keeps them all, ✗ goes through them one by one.

![To review: moving day changed, two notes based on it](../img/learn-to-review.png)

---

## Update it, or keep it

Is it still true? The booking is not: call the movers, and **update** it. Editing a note to review
keeps it:

```bash
hive edit booking "Swift Movers booked for Saturday 21 March, 8am."
```
<!-- out: r-fix -->
```
✓ Updated "Swift Movers booked for Saturday 21 March, 8am." [d292] · kept
```

The permit says "on moving day": its words are still true once the council has the new date. Leave
that to your assistant. Ask it:

> *The move is now on the 21st. Review what needs changing in my hive.*

It asks Hive what is to review, moves the permit on the council's website, and **keeps** the note,
saying what it checked:

<!-- agent: r-a-status r-a-confirm -->
```
hive_review()
→ To review · 1
    ! Parking permit for the van on moving day. [4660] source changed: Moving day: Saturday 21 March.

hive_keep(item="permit", note="moved the permit to the 21st on the council's website")
→ Kept "Parking permit for the van on moving day.": moved the permit to the 21st on the council's website
```

`hive keep ITEM "what you checked"` (or `hive_keep` for an assistant) records that someone looked,
and what they checked: a note of who kept it, not a proof.

<details>
<summary><b>No assistant yet?</b> Type the same calls yourself.</summary>

<!-- typealong: r-a-status r-a-confirm -->
```bash
hive mcp --call hive_review
hive mcp --call hive_keep item=permit note="moved the permit to the 21st on the council's website"
```

</details>

```bash
hive review
```
<!-- out: r-status-2 -->
```
All up to date
```

All up to date. Hive only flags what was recorded: something that never said it is based on
moving day can't be flagged, so say it when you write it. And a change you did not mean,
`hive undo` takes back.

![Where we are, all up to date](../img/learn-up-to-date.png)

## Next

[4. Clean up](4-clean-up.md): pins, tags of your own, and a summary on top.
