#!/usr/bin/env bash
# The example behind docs/learn/: moving house over a few weeks, with an
# assistant doing the legwork. One notebook for all four pages.
#
#   examples/learn/move.sh ~/hive-move
#   hive --hive ~/hive-move
#
# With HIVE_GUIDE_OUT=<file> it records what each step printed;
# docs/build_guide.py uses that to write the pages' output blocks.
set -euo pipefail
DEST="${1:?usage: move.sh <new-hive-directory>}"
HERE="$(cd "$(dirname "$0")/.." && pwd)"
export HIVE_HOME="$DEST"

do_() { python3 "$HERE/_capture.py" do "$@"; }                 # a person writes
show() { python3 "$HERE/_capture.py" show "$@" </dev/null; }   # a person reads
agent() { python3 "$HERE/_capture.py" agent "$@" </dev/null; } # an agent calls one of its tools
# at <date> <who>: when the next steps happen, and who takes them
at() {
  export HIVE_NOW="$1T09:00:00Z" GIT_AUTHOR_DATE="$1T09:00:00Z" GIT_COMMITTER_DATE="$1T09:00:00Z"
  export HIVE_TRIGGER="$2"
}

# ── 1. Write, look, close ────────────────────────────────────────────────────
at 2026-02-02 human:you
hive init >/dev/null
do_ m-date add "Moving day: Saturday 14 March." move/ --name moving-day --source "the sale contract"
do_ m-quotes add "Get quotes from removal companies" @todo move/
do_ m-bank add "Tell the bank the new address" @todo move/
do_ m-van add "Borrow a van from a friend" @todo move/
do_ m-save add https://www.example.com/moving-checklist move/ --title "A checklist to go through"
show m-about list move/
do_ m-done done "tell the bank" "Done online; new cards arrive in a week"
do_ m-dead done "borrow a van" "Nobody has one big enough for a sofa" --dead-end

# ── 2. Your assistant uses it too ────────────────────────────────────────────
at 2026-02-03 claude-code/2.1
agent a-look hive_list place=move/
agent a-swift hive_add place=move/ source="swiftmovers.example.com, price calculator" \
  text="Swift Movers: £850 for a two-bedroom flat, packing included."
agent a-box hive_add place=move/ source="boxandco.example.com, quote form" \
  text="Box & Co: £990, packing £150 extra."
agent a-vango hive_add place=move/ source="vango.example.com, price list" \
  text="VanGo: £1,100, insurance included."
agent a-done hive_done item="get quotes" \
  result="Three quotes. Swift Movers is cheapest and includes packing."
at 2026-02-04 claude-code/2.1
agent a-next hive_list place=move/
at 2026-02-04 human:you
show m-look list move/
do_ m-book add "Book Swift Movers for moving day" @todo move/

# ── 3. Plans that rely on facts ──────────────────────────────────────────────
at 2026-02-05 human:you
do_ r-booking add "Swift Movers booked for Saturday 14 March, 8am." move/ --name booking --reason moving-day
do_ r-permit add "Parking permit for the van on Saturday 14 March." move/ --name permit --reason moving-day
do_ r-booked done "book swift movers" "Booked for the 14th, 8am"
at 2026-02-20 human:you
do_ r-change edit moving-day "Moving day: Saturday 21 March." --source "the buyers asked for one more week"
show r-status review
do_ r-fix edit booking "Swift Movers booked for Saturday 21 March, 8am."
do_ r-confirm review booking "Swift moved the booking to the 21st"
at 2026-02-20 claude-code/2.1
agent r-a-status hive_review
agent r-a-edit hive_edit item=permit text="Parking permit for the van on Saturday 21 March." \
  source="the council's website: permit moved online"
agent r-a-confirm hive_review item=permit why="moved the permit to the 21st"
at 2026-02-20 human:you
show r-status-2 review

# ── 4. Keep it tidy ──────────────────────────────────────────────────────────
at 2026-03-09 human:you
do_ t-pin tag moving-day @pinned
do_ t-kitchen add "Pack the kitchen" @todo @this-week move/
do_ t-internet add "Cancel the internet" @todo @this-week move/
show t-week list @this-week
do_ t-tag tag booking @this-week
do_ t-fold add "Quotes: Swift Movers £850 with packing, Box & Co £990, VanGo £1,100. Booked Swift." move/ \
  --replaces "swift movers £850" --replaces "box & co" --replaces vango --source "swiftmovers.example.com, price calculator" \
  --source "boxandco.example.com, quote form" --source "vango.example.com, price list"
do_ t-summary edit move/ "Moving on Saturday 21 March with Swift Movers, 8am. Bank and permit done. This week: pack the kitchen, cancel the internet."
show t-about list move/

unset HIVE_NOW GIT_AUTHOR_DATE GIT_COMMITTER_DATE HIVE_TRIGGER
echo "Example hive created at $DEST"
