# 3. Review what changed

**Goal:** when a fact changes, see every plan based on it, and check each one.

**Situation:** you book the movers and a parking permit for their van, both for moving day. Then
the buyers ask for one more week.

---

## 1. Source, and Based on

A note can point to two kinds of thing:

- **Source**: where it came from. A page, a person, a document. The moving day came from the sale
  contract.
- **Based on**: what a plan depends on. The booking depends on the moving day.

When you decide something, record what it's based on: Hive shows it as a decision, and tells you
when what it's based on changes.

---

## 2. Record your decisions

Save the booking and the permit, each based on the moving day. Close the to-do to book the movers.

You see two decisions in `move/`, each showing the moving day it is based on.

<details><summary>In the terminal</summary>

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

</details>

---

## 3. The moving day changes

Edit the moving day to Saturday 21 March, and give the new source: the buyers asked for one more
week.

Open *To review*. Hive shows the change once, with the two notes based on it, and asks if they
still apply. You can go through them one by one, or say they all still apply.

![To review: moving day changed, two notes based on it](../img/learn-to-review.png)

<details><summary>In the terminal</summary>

```bash
hive edit moving-day "Moving day: Saturday 21 March." --source "the buyers asked for one more week"
hive review
```
<!-- out: r-change r-status -->
```
✓ Edited "Moving day: Saturday 21 March." [8703] · source: the buyers asked for one more week
  To review now, based on it: [d292], [4660]. Once checked, hive keep 8703 keeps them all

To review · 1
  ! Moving day: Saturday 21 March. changed · 2 notes based on it
      Swift Movers booked for Saturday 14 March, 8am. [d292]
      Parking permit for the van on moving day. [4660]
```

`hive review --diff` also shows what changed, line by line.

</details>

Hive does not watch web pages. It flags a note when something it is based on in the hive
changes, or a file it names as its source.

---

## 4. Update the booking

The booking says 14 March, so it is now wrong. Call the movers, then choose **Update note** and
change the date. Updating a note settles its review.

<details><summary>In the terminal</summary>

```bash
hive edit booking "Swift Movers booked for Saturday 21 March, 8am."
```
<!-- out: r-fix -->
```
✓ Updated "Swift Movers booked for Saturday 21 March, 8am." [d292] · kept
```

</details>

---

## 5. Say the permit still applies

The permit says "on moving day", so its words are still true once the council has the new date.
You can move the permit yourself and choose **Still applies**, or leave it to your assistant:

> *The move is now on the 21st. Review what needs changing in my hive.*

It asks Hive what is to review, moves the permit on the council's website, and marks the note as
still applying, with what it checked. That is a record that someone looked, not proof.

<details><summary>What the assistant does</summary>

<!-- agent: r-a-status r-a-confirm -->
```
hive_review()
→ To review · 1
    ! Parking permit for the van on moving day. [4660] source changed: Moving day: Saturday 21 March.

hive_keep(item="permit", checked="moved the permit to the 21st on the council's website")
→ Kept "Parking permit for the van on moving day.": moved the permit to the 21st on the council's website · as they are now: Moving day: Saturday 21 March. [8703]
  change f86bdc3
```

</details>

<details>
<summary><b>No assistant yet?</b> Type the same calls yourself.</summary>

<!-- typealong: r-a-status r-a-confirm -->
```bash
hive mcp --call hive_review
hive mcp --call hive_keep item=permit \
  checked="moved the permit to the 21st on the council's website"
```

</details>

Not sure yet? **Leave for now** skips a note and changes nothing; it stays to review. Waiting on someone? **Later**
sets it aside for a day, a week or a month, with why; it comes back then.

---

## 6. Nothing left to review

Home says there is nothing waiting for review.

![Home, nothing waiting for review](../img/learn-up-to-date.png)

<details><summary>In the terminal</summary>

```bash
hive review
```
<!-- out: r-status-2 -->
```
Nothing waiting for review
```

`hive keep NOTE "what you checked"` says a note still applies.

</details>

---

**Why it matters:** a changed date is easy to fix in one place and forget in another. Hive points
at every note based on it, so nothing is missed. It can only flag what was recorded, so say what a
plan is based on when you save it.

## Next

[4. Keep a topic useful](4-clean-up.md): pins, tags, a summary on top, and history.
