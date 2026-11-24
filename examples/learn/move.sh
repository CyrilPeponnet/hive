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

h() { hive "$@" >/dev/null; }                                  # a step the pages do not show
do_() { python3 "$HERE/_capture.py" do "$@"; }                 # a person writes
show() { python3 "$HERE/_capture.py" show "$@" </dev/null; }   # a person reads
agent() { python3 "$HERE/_capture.py" agent "$@" </dev/null; } # an agent calls one of its tools
# at <date> <who>: when the next steps happen, and who takes them
at() {
  export HIVE_NOW="$1T09:00:00Z" GIT_AUTHOR_DATE="$1T09:00:00Z" GIT_COMMITTER_DATE="$1T09:00:00Z"
  export HIVE_TRIGGER="$2"
}

# ── 1. Write, look, close ────────────────────────────────────────────────────
at 2026-02-02 you
h init
do_ m-date note "Moving day: Saturday 14 March." --about move --name moving-day --evidence "the sale contract"
do_ m-quotes todo "Get quotes from removal companies" --about move
do_ m-bank todo "Tell the bank the new address" --about move
do_ m-save save https://www.example.com/moving-checklist --about move --note "A checklist to go through"
show m-about about move
do_ m-done done "tell the bank" --result "Done online; new cards arrive in a week"

# ── 2. Your assistant uses it too ────────────────────────────────────────────
at 2026-02-03 agent
agent a-look hive_about subject=move
agent a-swift hive_note under="get quotes" evidence="swiftmovers.example.com, price calculator" \
  text="Swift Movers: £850 for a two-bedroom flat, packing included."
agent a-box hive_note under="get quotes" evidence="boxandco.example.com, quote form" \
  text="Box & Co: £990, packing £150 extra."
agent a-vango hive_note under="get quotes" evidence="vango.example.com, price list" \
  text="VanGo: £1,100, insurance included."
agent a-done hive_done item="get quotes" result="Three quotes, under it. Swift Movers is cheapest and includes packing."
at 2026-02-04 agent
agent a-next hive_about subject=move
at 2026-02-04 you
show m-look about move
do_ m-book todo "Book Swift Movers for moving day" --about move

# ── 3. Plans that rely on facts ──────────────────────────────────────────────
at 2026-02-05 you
do_ r-booking note "Swift Movers booked for Saturday 14 March, 8am." --about move --name booking --depends-on moving-day
do_ r-permit note "Parking permit for the van on Saturday 14 March." --about move --name permit --depends-on moving-day
do_ r-booked done "book swift movers" --result "Booked for the 14th, 8am"
at 2026-02-20 you
do_ r-change edit moving-day --content "Moving day: Saturday 21 March." --evidence "the buyers asked for one more week"
show r-status status
do_ r-fix edit booking --content "Swift Movers booked for Saturday 21 March, 8am."
do_ r-confirm confirm --for booking --evidence "Swift moved the booking to the 21st"
at 2026-02-20 agent
agent r-a-status hive_status
agent r-a-edit hive_edit item=permit content="Parking permit for the van on Saturday 21 March." \
  evidence="the council's website: permit moved online"
agent r-a-confirm hive_confirm for_item=permit evidence="moved the permit to the 21st"
at 2026-02-20 you
show r-status-2 status

# ── 4. Keep it tidy ──────────────────────────────────────────────────────────
at 2026-03-09 you
do_ t-pin edit moving-day --pin
do_ t-kitchen todo "Pack the kitchen" --about move --about @this-week
do_ t-internet todo "Cancel the internet" --about move --about @this-week
show t-week about @this-week
do_ t-last note "The last week before the move" --about move --name last-week
do_ t-move move @this-week --under last-week
do_ t-fold note "Quotes: Swift Movers £850 with packing, Box & Co £990, VanGo £1,100. Booked Swift." --about move \
  --replaces "swift movers £850" --replaces "box & co" --replaces vango
do_ t-summary summary move "Moving on Saturday 21 March with Swift Movers, 8am. Bank and permit done. This week: pack the kitchen, cancel the internet."
show t-about about move

unset HIVE_NOW GIT_AUTHOR_DATE GIT_COMMITTER_DATE HIVE_TRIGGER
echo "Example hive created at $DEST"
