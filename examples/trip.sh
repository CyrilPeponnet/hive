#!/usr/bin/env bash
# The example behind docs/GUIDE.md: planning two weeks in Japan, from the
# first idea in September 2026 to today.
#
# You collect links, ideas and questions. Your assistant (an AI agent with the
# hive's tools) reads the links, answers the questions and drafts the plan.
# The airline moves your flight, a friend updates her own notes, and the hive
# tells you each time which plans have to be reviewed — and what it cannot vouch for.
#
# Prices, timetables and opening days are illustrative, not travel advice.
#
#   examples/trip.sh ~/hive-trip
#   hive --hive ~/hive-trip
#
# It also builds the friend's hive next to it (~/hive-trip-mika). With
# HIVE_GUIDE_OUT=<file> it records what each step printed; docs/build_guide.py
# uses that to write the guide's output blocks.
set -euo pipefail
DEST="${1:?usage: trip.sh <new-hive-directory>}"
FRIEND="$DEST-mika"
HERE="$(cd "$(dirname "$0")" && pwd)"
export HIVE_HOME="$DEST"

h() { hive "$@" >/dev/null; }                                  # a step the guide doesn't show
do_() { python3 "$HERE/_capture.py" do "$@"; }                 # a person writes
show() { python3 "$HERE/_capture.py" show "$@" </dev/null; }   # a person reads
seen() { python3 "$HERE/_capture.py" seen "$@" </dev/null; }   # an agent reads, through the CLI
agent() { python3 "$HERE/_capture.py" agent "$@" </dev/null; } # an agent calls one of its tools
sh_() { python3 "$HERE/_capture.py" sh "$@" </dev/null; }      # a person types a shell command
# at <date> <who>: when the next steps happen, and who takes them
at() {
  export HIVE_NOW="$1T09:00:00Z" GIT_AUTHOR_DATE="$1T09:00:00Z" GIT_COMMITTER_DATE="$1T09:00:00Z"
  export HIVE_TRIGGER="$2"
}

# ── Mika's hive: a friend who lived in Tokyo keeps her own notes ─────────────
at 2026-08-20 mika
HIVE_HOME="$FRIEND" hive init >/dev/null
HIVE_HOME="$FRIEND" hive note - --name haneda-late-arrival --about tokyo \
  --title "Haneda airport to the city, late at night" \
  --description "After 22:00: trains until about midnight, the limousine bus to Shinjuku until 23:30" >/dev/null <<'MD'
Landing at Haneda after 22:00:

- Trains (Keikyu or monorail) run until about midnight, with a change for most hotels.
- The limousine bus to Shinjuku runs until 23:30 and drops you at the big hotels. Easiest with luggage.
- A taxi to Shinjuku is about ¥12,000.
MD
MIKA_URL="git+file://$FRIEND#tokyo/haneda-late-arrival.md"

# ── 1. September: you collect ────────────────────────────────────────────────
at 2026-09-06 you
hive init >/dev/null
do_ trip note "Two weeks in Japan in April 2027 with Sam: Tokyo, Kyoto, Hiroshima, Osaka. Cherry blossom if we are lucky." \
  --about trip --title "The trip"
do_ dates note - --name dates --title "Dates and flights" \
  --description "Out Sat 3 April (land Haneda 18:40), home Sat 17 April 2027" --about trip --pin <<'MD'
- Out: Saturday 3 April 2027, landing at Haneda at 18:40.
- Home: Saturday 17 April 2027 from Haneda at 11:20.
- Booked with Sky Airways, reference KX7Q2P.
MD
sh_ file-dates 'cat "$HIVE_HOME/trip/dates.md"'
do_ budget note "£6,000 for the two of us. Flights already paid: £1,900." --name budget \
  --title "Budget" --description "£6,000 for two; flights (£1,900) already paid" --about trip
do_ save-jrp save https://japanrailpass.net/en/ --about getting-around --title "Japan Rail Pass (official)" \
  --note "Is the pass still worth it after the price rise?"
do_ save-smartex save https://smart-ex.jp/en/ --about getting-around --title "smartEX: shinkansen tickets online"
do_ save-jguide save https://www.japan-guide.com/ --about getting-around --title "japan-guide.com" \
  --note "Everyone recommends it"
do_ todo-rail todo "Rail pass or single tickets, for Tokyo → Kyoto → Hiroshima → Osaka → Tokyo?" --about getting-around
do_ save-ghibli save https://www.ghibli-museum.jp/en/ --about tokyo --title "Ghibli Museum" --note "Sam really wants this one"
do_ under note "A colleague says Ghibli tickets go on sale on the 10th of the month before, and sell out within hours." \
  --under "ghibli museum"
do_ save-kyoto save https://kyoto.travel/en/ --about kyoto --title "Kyoto official travel guide" \
  --note "Temples, gardens, when to go"
do_ ryokan note "I would love one night in a ryokan with an onsen, somewhere near Kyoto." --about kyoto
do_ food note "Must eat: okonomiyaki in Hiroshima, one proper kaiseki dinner, a convenience-store breakfast." --about food
do_ skip note "Maybe skip Hiroshima to save a day?" --about trip
do_ inbox todo "Tell the bank we are travelling"
show about-getting-around about getting-around

# ── 2. The next day: you tidy up ─────────────────────────────────────────────
at 2026-09-07 you
do_ move move tell the bank --about trip
do_ tag tag kaiseki --add kyoto
do_ dedupe save https://www.ghibli-museum.jp/en/ --about tokyo
do_ ask-skip tag "maybe skip hiroshima" --add @ask-sam
do_ ask-rail tag "rail pass or single" --add @ask-sam
do_ ask-ryokan tag "ryokan with an onsen" --add @ask-sam
show ask about @ask-sam
show subjects about
show search search onsen
show map map --about kyoto

# ── 3. October: your assistant takes a turn ──────────────────────────────────
# You ask: "Look at getting-around in my hive. Read the links and answer the
# rail pass question for our route."
at 2026-10-04 agent
seen context context
agent a-about hive_about subject=getting-around
agent a-jrp hive_note under="japan rail pass" evidence="japanrailpass.net, price table" \
  text="A 14-day Japan Rail Pass costs ¥80,000 per adult, a 7-day one ¥50,000 (prices since the October 2023 rise)."
agent a-smartex hive_note under="smartex" evidence="smart-ex.jp/en, how to use" \
  text="smartEX sells Tokaido and Sanyo shinkansen seats online in English, from one month before the day."
agent a-jguide hive_note evidence="japan-guide.com, its Japan Rail Pass page" corroborate=true \
  text="A 14-day Japan Rail Pass costs ¥80,000 per adult and a 7-day one ¥50,000, since the October 2023 price rise."
agent a-jguide-done hive_done item="japan-guide" \
  result="Read: the same pass prices (now a second source on the price note); nothing else specific to our route."
agent a-answer hive_note under="rail pass or single tickets" \
  evidence="fares from smartEX for each leg; pass prices from japanrailpass.net" text="$(cat <<'MD'
Single tickets for our route cost about ¥51,000 each; the pass we would need costs ¥80,000.

- Tokyo → Kyoto ¥14,170 · Kyoto → Hiroshima ¥11,620 · Hiroshima → Osaka ¥10,620 · Osaka → Tokyo ¥14,720.
- Our train days run from Thu 8 to Fri 16 April: 9 days, so a 7-day pass does not cover them.
- Single tickets save about ¥29,000 each (about £300 for two).
MD
)"
agent a-done hive_done item="rail pass or single" \
  result="Single tickets: about ¥51,000 each against ¥80,000 for the 14-day pass our dates would need. Book on smartEX."
agent a-book hive_todo under="rail pass or single tickets" text="Book the four shinkansen legs on smartEX, each one month before"

# Then: "Draft our itinerary from my notes."
agent a-tokyo hive_about subject=tokyo
agent a-tuesdays hive_note under="ghibli museum" evidence="ghibli-museum.jp, opening days" \
  text="The Ghibli Museum is closed on Tuesdays, so Monday 5 April is the day for it."
agent a-tickets hive_todo under="ghibli tickets go on sale" text="Buy Ghibli Museum tickets on 10 March, when April sales open"
agent a-blossom hive_note about=kyoto \
  text="In Kyoto, cherry blossom usually peaks in the first week of April: Maruyama Park and the Philosopher's Path are the classic spots."
agent a-refile hive_move item="cherry blossom" under="kyoto official travel guide"
agent a-itinerary hive_note about=trip relies_on="dates and flights" \
  evidence="the trip notes, the dates, the food and Kyoto notes" text="$(cat <<'MD'
Itinerary (draft): Tokyo, Kyoto, Hiroshima, Osaka

- **Sat 3** Land at Haneda 18:40; train to the hotel in Shinjuku.
- **Sun 4 – Wed 7** Tokyo. Ghibli Museum on **Mon 5** (closed on Tuesdays).
- **Thu 8** Shinkansen to Kyoto.
- **Thu 8 – Sun 11** Kyoto; ryokan with an onsen on **Sat 10**, with its kaiseki dinner.
- **Mon 12** Kyoto → Hiroshima; okonomiyaki.
- **Tue 13 – Thu 15** Osaka.
- **Fri 16** Shinkansen back to Tokyo; last night in Shinjuku.
- **Sat 17** Fly home at 11:20.
MD
)"
agent a-ryokan hive_todo under="ryokan with an onsen" text="Find a ryokan near Kyoto for Sat 10 April, under ¥40,000 a night for two"
at 2026-10-04 you
do_ summary summary getting-around "No rail pass: single tickets on smartEX, about ¥51,000 each against ¥80,000 for the pass our dates need. Book each leg a month ahead."
show about-after about getting-around

# ── 4. A week later: you review and decide ───────────────────────────────────
at 2026-10-11 you
show read-itinerary read itinerary
show read-handle read 96aa
do_ use use closed on tuesdays --for itinerary
do_ hotels note - --name hotels --title "Hotels" \
  --description "Shinjuku 3–8, Kyoto 8–12 (ryokan on the 10th), Hiroshima 12, Osaka 13–16, Shinjuku 16" \
  --about trip --depends-on itinerary --evidence "the itinerary of 4 October" <<'MD'
Fourteen nights, to book by 31 January (free cancellation until then).

- **Shinjuku**, Sat 3 – Thu 8: 5 nights.
- **Kyoto**, Thu 8 – Mon 12: 4 nights, one of them the ryokan on Sat 10.
- **Hiroshima**, Mon 12: 1 night.
- **Osaka**, Tue 13 – Fri 16: 3 nights.
- **Shinjuku**, Fri 16: 1 night.
MD
show status-review status --all
(cd "$HERE/files" && do_ source edit dates --attach booking-confirmation.pdf \
  --evidence "Sky Airways booking confirmation, 6 September")
do_ link link "ryokan with an onsen" "kaiseki" --rel related
do_ append edit budget --append "Trains: about £600 for two in single tickets (October)."
do_ settle note "Keep Hiroshima: one night on Mon 12 April, for the Peace Memorial and the okonomiyaki." \
  --about trip --name hiroshima --replaces "maybe skip hiroshima"
do_ asked tag @ask-sam --remove @ask-sam
show todo todo

# ── 5. November: the airline moves your flight ───────────────────────────────
at 2026-11-02 you
do_ edit-dates edit dates --description "Out Sun 4 April (land Haneda 22:50), home Sat 17 April 2027" \
  --evidence "Sky Airways email, 2 November: flight retimed" --content - <<'MD'
- Out: **Sunday 4 April 2027**, landing at Haneda at **22:50** (moved by the airline).
- Home: Saturday 17 April 2027 from Haneda at 11:20.
- Booked with Sky Airways, reference KX7Q2P.
MD
show impact impact dates
show status-chain status --all --diff

# You ask: "The airline moved our flight. Update the itinerary."
at 2026-11-02 agent
agent b-status hive_status
agent b-edit hive_edit item="itinerary" evidence="dates changed: we now land on Sun 4 April at 22:50" content="$(cat <<'MD'
Itinerary (draft): Tokyo, Kyoto, Hiroshima, Osaka

Updated 2 November: the flight now lands on Sunday night.

- **Sun 4** Land at Haneda 22:50; straight to the hotel in Shinjuku.
- **Mon 5 – Wed 7** Tokyo. Ghibli Museum on **Mon 5** still works (closed on Tuesdays).
- **Thu 8** Shinkansen to Kyoto.
- **Thu 8 – Sun 11** Kyoto; ryokan with an onsen on **Sat 10**, with its kaiseki dinner.
- **Mon 12** Kyoto → Hiroshima; okonomiyaki.
- **Tue 13 – Thu 15** Osaka.
- **Fri 16** Shinkansen back to Tokyo; last night in Shinjuku.
- **Sat 17** Fly home at 11:20.
MD
)"
agent b-confirm hive_confirm for_item="itinerary" evidence="Moved the start to Sunday night; Ghibli on Monday 5 still fits"

# The hotels are yours: you review them
at 2026-11-02 you
show status-hotels status --all --diff
do_ edit-hotels edit hotels --description "Shinjuku 4–8, Kyoto 8–12 (ryokan on the 10th), Hiroshima 12, Osaka 13–16, Shinjuku 16" \
  --content - <<'MD'
Thirteen nights, to book by 31 January (free cancellation until then).

- **Shinjuku**, Sun 4 – Thu 8: 4 nights. (The night of Sat 3 was cancelled on 2 November.)
- **Kyoto**, Thu 8 – Mon 12: 4 nights, one of them the ryokan on Sat 10.
- **Hiroshima**, Mon 12: 1 night.
- **Osaka**, Tue 13 – Fri 16: 3 nights.
- **Shinjuku**, Fri 16: 1 night.
MD
do_ confirm-hotels confirm --for hotels --evidence "Cancelled the night of Sat 3 in Shinjuku, free before 31 January"
show read-hotels read hotels

# ── 6. A friend's notes ──────────────────────────────────────────────────────
at 2026-11-05 you
show read-url read "$MIKA_URL"
do_ arrival note - --name arrival --title "Getting to the hotel on arrival" \
  --description "Sun 4 April, 22:50 at Haneda: limousine bus to Shinjuku (last one 23:30)" --about trip \
  --depends-on dates --depends-on "$MIKA_URL" --evidence "Mika's notes on late arrivals at Haneda" <<'MD'
We land at 22:50 on Sunday 4 April. Out of the airport by about 23:20.

Take the limousine bus to Shinjuku (last one 23:30): no change of train with the luggage, and it
stops at our hotel. If we miss it, the train with one change, or a taxi (about ¥12,000).
MD

# Mika updates her note on 10 November. Nobody tells you; the hive does.
at 2026-11-10 mika
HIVE_HOME="$FRIEND" hive edit haneda late \
  --description "After 22:00: trains until about midnight; the last limousine bus to Shinjuku now leaves at 22:45" \
  --content - >/dev/null <<'MD'
Landing at Haneda after 22:00:

- Trains (Keikyu or monorail) run until about midnight, with a change for most hotels.
- Since November the last limousine bus to Shinjuku leaves at **22:45**. After that it is the train or a taxi.
- A taxi to Shinjuku is about ¥12,000.
MD

# ── 7. Today ─────────────────────────────────────────────────────────────────
at 2026-11-20 you
show overview-today
show changes-today changes --since 2026-10-12
show status-today status --all --diff

unset HIVE_NOW GIT_AUTHOR_DATE GIT_COMMITTER_DATE HIVE_TRIGGER
echo "Example hive created at $DEST (and the friend's at $FRIEND)"
