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
HIVE_HOME="$FRIEND" hive add - @tokyo --name haneda-late-arrival \
  --title "Haneda airport to the city, late at night" >/dev/null <<'MD'
Landing at Haneda after 22:00:

- Trains (Keikyu or monorail) run until about midnight, with a change for most hotels.
- The limousine bus to Shinjuku runs until 23:30 and drops you at the big hotels. Easiest with luggage.
- A taxi to Shinjuku is about ¥12,000.
MD
MIKA_URL="git+file://$FRIEND#tokyo/haneda-late-arrival.md"

# ── 1. September: you collect ────────────────────────────────────────────────
at 2026-09-06 you
hive init >/dev/null
do_ trip add "Two weeks in Japan in April 2027 with Sam: Tokyo, Kyoto, Hiroshima, Osaka. Cherry blossom if we are lucky." \
  @trip --title "The trip"
do_ dates add - @trip @fact @pinned --name dates --title "Dates and flights" <<'MD'
- Out: Saturday 3 April 2027, landing at Haneda at 18:40.
- Home: Saturday 17 April 2027 from Haneda at 11:20.
- Booked with Sky Airways, reference KX7Q2P.
MD
sh_ file-dates 'cat "$HIVE_HOME/trip/dates.md"'
do_ budget add "£6,000 for the two of us. Flights already paid: £1,900." @trip @fact --name budget \
  --title "Budget"
do_ save-jrp add https://japanrailpass.net/en/ "Is the pass still worth it after the price rise?" @getting-around @unread \
  --title "Japan Rail Pass (official)"
do_ save-smartex add https://smart-ex.jp/en/ @getting-around --title "smartEX: shinkansen tickets online"
do_ save-jguide add https://www.japan-guide.com/ "Everyone recommends it" @getting-around @unread --title "japan-guide.com"
do_ todo-rail add "Rail pass or single tickets, for Tokyo → Kyoto → Hiroshima → Osaka → Tokyo?" @todo @getting-around
do_ save-ghibli add https://www.ghibli-museum.jp/en/ "Sam really wants this one" @tokyo @unread --title "Ghibli Museum"
do_ under add "A colleague says Ghibli tickets go on sale on the 10th of the month before, and sell out within hours." \
  --under "ghibli museum"
do_ save-kyoto add https://kyoto.travel/en/ "Temples, gardens, when to go" @kyoto @unread \
  --title "Kyoto official travel guide"
do_ ryokan add "I would love one night in a ryokan with an onsen, somewhere near Kyoto." @kyoto
do_ nara add "A day trip to Nara, to see the deer?" @todo @kyoto
do_ food add "Must eat: okonomiyaki in Hiroshima, one proper kaiseki dinner, a convenience-store breakfast." @food
do_ skip add "Maybe skip Hiroshima to save a day?" @trip
do_ inbox add "Tell the bank we are travelling" @todo
show about-getting-around list @getting-around

# ── 2. The next day: you tidy up ─────────────────────────────────────────────
at 2026-09-07 you
do_ move tag "tell the bank" @trip
do_ tag tag kaiseki @kyoto
do_ dedupe add https://www.ghibli-museum.jp/en/ @tokyo
do_ ask-skip tag "maybe skip hiroshima" @ask-sam
do_ ask-rail tag "rail pass or single" @ask-sam
do_ ask-ryokan tag "ryokan with an onsen" @ask-sam
show ask list @ask-sam
show all-tags list
show search list onsen
show map list @kyoto

# ── 3. October: your assistant takes a turn ──────────────────────────────────
# You ask: "Look at getting-around in my hive. Read the links and answer the
# rail pass question for our route."
at 2026-10-04 agent
seen context context
agent a-about hive_list tags=@getting-around
agent a-jrp hive_add under="japan rail pass" evidence="japanrailpass.net, price table" \
  text="A 14-day Japan Rail Pass costs ¥80,000 per adult, a 7-day one ¥50,000 (prices since the October 2023 rise)."
agent a-smartex hive_add under="smartex" evidence="smart-ex.jp/en, how to use" \
  text="smartEX sells Tokaido and Sanyo shinkansen seats online in English, from one month before the day."
agent a-jguide hive_add evidence="japan-guide.com, its Japan Rail Pass page" corroborate=true \
  text="A 14-day Japan Rail Pass costs ¥80,000 per adult and a 7-day one ¥50,000, since the October 2023 price rise."
agent a-jguide-done hive_done item="japan-guide" \
  result="Read: the same pass prices (now a second source on the price note); nothing else specific to our route."
agent a-answer hive_add under="rail pass or single tickets" \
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
agent a-tokyo hive_list tags=@tokyo
agent a-tuesdays hive_add under="ghibli museum" evidence="ghibli-museum.jp, opening days" \
  text="The Ghibli Museum is closed on Tuesdays, so Monday 5 April is the day for it."
agent a-tickets hive_todo under="ghibli tickets go on sale" text="Buy Ghibli Museum tickets on 10 March, when April sales open"
agent a-blossom hive_add tags=@kyoto \
  text="In Kyoto, cherry blossom usually peaks in the first week of April: Maruyama Park and the Philosopher's Path are the classic spots."
agent a-refile hive_edit item="cherry blossom" under="kyoto official travel guide"
agent a-itinerary hive_add tags="@trip @plan" relies_on="dates and flights" \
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
do_ summary edit @getting-around "No rail pass: single tickets on smartEX, about ¥51,000 each against ¥80,000 for the pass our dates need. Book each leg a month ahead."
show about-after list @getting-around

# ── 4. A week later: you review and decide ───────────────────────────────────
at 2026-10-11 you
show read-itinerary read itinerary
show read-handle read 96aa
do_ use link itinerary "closed on tuesdays" --type depends-on
do_ hotels add - @trip @plan --name hotels --title "Hotels" \
  --link itinerary:depends-on --evidence "the itinerary of 4 October" <<'MD'
Fourteen nights, to book by 31 January (free cancellation until then).

- **Shinjuku**, Sat 3 – Thu 8: 5 nights.
- **Kyoto**, Thu 8 – Mon 12: 4 nights, one of them the ryokan on Sat 10.
- **Hiroshima**, Mon 12: 1 night.
- **Osaka**, Tue 13 – Fri 16: 3 nights.
- **Shinjuku**, Fri 16: 1 night.
MD
show status-review review --all
(cd "$HERE/files" && do_ source edit dates --attach booking-confirmation.pdf \
  --evidence "Sky Airways booking confirmation, 6 September")
do_ link link "ryokan with an onsen" kaiseki
do_ append edit budget --append "Trains: about £600 for two in single tickets (October)."
do_ settle add "Keep Hiroshima: one night on Mon 12 April, for the Peace Memorial and the okonomiyaki." \
  @trip --name hiroshima --replaces "maybe skip hiroshima"
do_ dead-end done nara "No free day: Kyoto's four days are full, and the ryokan night is fixed." --dead-end
do_ asked tag @ask-sam --remove @ask-sam
show todo list @todo

# ── 5. November: the airline moves your flight ───────────────────────────────
at 2026-11-02 you
do_ edit-dates edit dates --description "Out Sun 4 April (land Haneda 22:50), home Sat 17 April 2027" \
  --evidence "Sky Airways email, 2 November: flight retimed" --content - <<'MD'
- Out: **Sunday 4 April 2027**, landing at Haneda at **22:50** (moved by the airline).
- Home: Saturday 17 April 2027 from Haneda at 11:20.
- Booked with Sky Airways, reference KX7Q2P.
MD
show impact read dates
show status-chain review --all --diff

# You ask: "The airline moved our flight. Update the itinerary."
at 2026-11-02 agent
agent b-status hive_review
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
agent b-confirm hive_review item="itinerary" why="Moved the start to Sunday night; Ghibli on Monday 5 still fits"

# The hotels are yours: you review them
at 2026-11-02 you
show status-hotels review --all --diff
do_ edit-hotels edit hotels --description "Shinjuku 4–8, Kyoto 8–12 (ryokan on the 10th), Hiroshima 12, Osaka 13–16, Shinjuku 16" \
  --content - <<'MD'
Thirteen nights, to book by 31 January (free cancellation until then).

- **Shinjuku**, Sun 4 – Thu 8: 4 nights. (The night of Sat 3 was cancelled on 2 November.)
- **Kyoto**, Thu 8 – Mon 12: 4 nights, one of them the ryokan on Sat 10.
- **Hiroshima**, Mon 12: 1 night.
- **Osaka**, Tue 13 – Fri 16: 3 nights.
- **Shinjuku**, Fri 16: 1 night.
MD
do_ confirm-hotels review hotels "Cancelled the night of Sat 3 in Shinjuku, free before 31 January"
show read-hotels read hotels

# ── 6. A friend's notes ──────────────────────────────────────────────────────
at 2026-11-05 you
show read-url read "$MIKA_URL"
do_ arrival add - @trip @plan --name arrival --title "Getting to the hotel on arrival" \
  --link dates:depends-on --link "$MIKA_URL:depends-on" --evidence "Mika's notes on late arrivals at Haneda" <<'MD'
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
show changes-today list --since 2026-10-12
show outline-today list @trip
show against-today list @plan --against @fact
show status-today review --all --diff

unset HIVE_NOW GIT_AUTHOR_DATE GIT_COMMITTER_DATE HIVE_TRIGGER
echo "Example hive created at $DEST (and the friend's at $FRIEND)"
