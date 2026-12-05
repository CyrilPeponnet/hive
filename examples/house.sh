#!/usr/bin/env bash
# An example hive that has nothing to do with software: a household renovating
# an old house, from buying it in March 2025 to November 2026.
#
# Two people, Jo and Sam, and a research agent share the notebook. The people
# save links, write down quotes and decisions, and tick things off; the agent
# reads what they saved and writes what it finds from it. A few things, the
# budget, the heat loss survey, the electricity tariff, are what plans rest on,
# so when one changes, the plans built on it may be affected.
#
# Prices, grants, figures and links are illustrative, not advice.
#
#   examples/house.sh ~/hive-house
#   hive --hive ~/hive-house            # where it stands
#   hive --hive ~/hive-house serve      # in the browser
set -euo pipefail
DEST="${1:?usage: house.sh <new-hive-directory>}"
HERE="$(cd "$(dirname "$0")" && pwd)"
export HIVE_HOME="$DEST"

do_() { python3 "$HERE/_capture.py" do "$@"; }                 # a person writes
show() { python3 "$HERE/_capture.py" show "$@" </dev/null; }   # a person reads
seen() { python3 "$HERE/_capture.py" seen "$@" </dev/null; }   # an agent reads, through the CLI
agent() { python3 "$HERE/_capture.py" agent "$@" </dev/null; } # an agent calls one of its tools
# at <date> <who>: when the next steps happen, and who takes them
at() {
  export HIVE_NOW="$1T09:00:00Z" GIT_AUTHOR_DATE="$1T09:00:00Z" GIT_COMMITTER_DATE="$1T09:00:00Z"
  export HIVE_TRIGGER="$2"
}

# ── March 2025: the house, as bought ─────────────────────────────────────────
at 2025-03-02 human:jo
hive init >/dev/null
do_ house edit elm-road/ "A 1930s semi bought in March 2025: heating, insulation and the kitchen to do over two years, for £45,000."
do_ as-bought add - elm-road/ --name as-bought --title "The house, as bought" --source "estate agent's particulars" <<'MD'
1930s semi-detached, three bedrooms. Solid brick walls (no cavity), suspended timber floors
downstairs, 100mm of loft insulation, single-glazed back door. Gas combi boiler from 2004.
MD
do_ survey add - elm-road/ --name survey --title "Building survey (March 2025)" --source "building surveyor's report, March 2025" <<'MD'
- Damp on the back (north) wall of the kitchen: "investigate before any kitchen work".
- Boiler is 21 years old: "budget for replacement within one to two years".
- Roof: concrete tiles, sound, "expect ten years or more".
- Loft insulation 100mm, "below the recommended 270mm".
- The wall between the kitchen and the dining room is load-bearing.
MD
do_ budget add - elm-road/ @pinned --name budget --title "Renovation budget" --source "agreed by Jo and Sam, March 2025" <<'MD'
Savings set aside for the work, agreed March 2025.

| Item | Amount |
|---|---|
| Heating | £15,000 |
| Insulation | £5,000 |
| Kitchen | £18,000 |
| Contingency | £7,000 |
| **Total** | **£45,000** |
MD

# ── April 2025: Jo starts on the heating ─────────────────────────────────────
at 2025-04-06 human:jo
do_ save-bus add https://www.gov.uk/apply-boiler-upgrade-scheme elm-road/heating/ --title "Boiler Upgrade Scheme (gov.uk)"
do_ save-est add https://energysavingtrust.org.uk/advice/air-source-heat-pumps/ heating/ \
  --title "Energy Saving Trust: air source heat pumps"
do_ save-which add https://www.which.co.uk/reviews/air-source-heat-pumps heating/ --title "Which?: air source heat pumps"
do_ why add "The boiler is 21 years old. We want something new in before winter, and would rather not put in another gas boiler if the numbers work." heating/
do_ question add "Heat pump or a new gas boiler?" @todo @boiler heating/
show heating list heating/

# Two days later Jo asks the agent to work on the heating. It reads what was
# saved and writes each finding from the page it came from.
at 2025-04-08 research-agent/1.0
agent a-place hive_list place=heating/
agent a-grant hive_add place=heating/ tags=@boiler source="boiler upgrade scheme" \
  text="The Boiler Upgrade Scheme pays £7,500 towards an air source heat pump. The installer applies and takes it off the price."
agent a-epc hive_add place=heating/ tags=@boiler source="boiler upgrade scheme" source="our EPC, March 2025" \
  text="To qualify, the EPC must have no outstanding loft or cavity wall recommendation. Ours recommends loft insulation, so that comes first."
agent a-radiators hive_add place=heating/ tags=@boiler source="energy saving trust" \
  text="Heat pumps heat the water less than a boiler, so the rooms that lose heat fastest may need bigger radiators. A room-by-room heat loss survey says which."
agent a-running hive_add place=heating/ tags=@boiler source="our 2024 gas bills" \
  text="Running cost: about 12,000 kWh of gas last year. At a seasonal efficiency of 3, a heat pump needs about 4,000 kWh of electricity: about the same cost, less on a heat-pump tariff."
agent a-survey hive_add place=heating/ tags="@todo @boiler" reason="rooms that lose heat" \
  text="Get a room-by-room heat loss survey: it decides the heat pump size and the radiators to change"
agent a-quotes hive_add place=heating/ tags="@todo @boiler" reason="pays £7,500" \
  text="Get three installer quotes, each with the grant already taken off"
agent a-loft hive_add place=elm-road/insulation/ tags=@todo reason="loft or cavity wall recommendation" \
  text="Top up the loft insulation to 270mm before the grant application"
show boiler list @boiler

# ── May 2025: Sam reads the paywalled article; the survey is done ────────────
at 2025-05-03 human:sam
do_ which add "Check the installer is MCS certified (the grant needs it) and get the design flow temperature in writing." \
  heating/ @boiler --source "which?"
at 2025-05-14 human:jo
do_ surveyed done "heat loss survey" \
  "Done 14 May by Warmhome Surveys: 7.2 kW on the coldest day. The living room and the back bedroom need bigger radiators."
do_ heat-loss add - heating/ @boiler --name heat-loss --title "Heat loss survey (May 2025)" \
  --source "Warmhome Surveys report, 14 May 2025" <<'MD'
Room-by-room survey at -2°C outside and 20°C inside.

- Whole house: 7.2 kW. Recommended heat pump: 8 kW.
- Living room 1.9 kW, back bedroom 1.1 kW, kitchen 1.0 kW: radiators too small for 45°C water.
- Topping up the loft to 270mm would save about 0.4 kW.
MD

# ── June 2025: quotes, a comparison, a decision ──────────────────────────────
at 2025-06-02 human:sam
do_ greenheat add "GreenHeat: £13,900 before the grant. 8 kW unit, four radiators changed, cylinder in the airing cupboard, 7-year warranty. Can install in September." \
  heating/ @quotes --source "GreenHeat quote, 1 June"
do_ comfort add "Comfort Energy: £12,100 before the grant. 6 kW unit, two radiators changed, cylinder in the loft, 5-year warranty." \
  heating/ @quotes --source "Comfort Energy quote, 30 May"
do_ ashby add "Ashby Plumbing and Heat: £15,800 before the grant. 8 kW unit, moves the cylinder to the garage, which we did not ask for." \
  heating/ @quotes --source "Ashby quote, 2 June"
at 2025-06-04 research-agent/1.0
agent a-compare hive_add place=heating/ tags=@boiler reason=@quotes reason=heat-loss text="$(cat <<'MD'
GreenHeat is the only quote that matches the survey: £6,400 after the grant.

- Comfort Energy is cheapest after the grant (£4,600), but its 6 kW unit is below the 7.2 kW the survey needs.
- Ashby (£8,300 after the grant) moves the cylinder to the garage.
MD
)"
agent a-mcs hive_add place=heating/ tags=@todo reason="greenheat is the only quote" \
  text="Check GreenHeat is MCS certified and get the design flow temperature in writing"
at 2025-06-09 human:jo
do_ mcs done "greenheat is mcs" "Certified (number on their website). Design flow temperature 45°C, written into the quote."
do_ quoted done "three installer quotes" "Going with GreenHeat: £6,400 after the grant, installing 22 September." \
  --reason "greenheat is the only quote"
do_ decide done "heat pump or a new gas boiler" \
  "Heat pump: running cost about the same, the grant covers more than half, and the boiler needed replacing anyway." --reason @boiler
do_ plan add - heating/ --name heating-plan --title "Heating plan" \
  --reason heat-loss --reason budget --reason "heat pump or a new gas boiler" <<'MD'
- 8 kW air source heat pump, sized from the May 2025 heat loss survey (7.2 kW).
- Four radiators changed: living room, back bedroom, kitchen, hall.
- New hot water cylinder in the airing cupboard.
- £13,900 before the £7,500 grant: **£6,400** to pay, plus £680 for the loft.
- Installer: GreenHeat, MCS certified, 22–26 September 2025.
MD
show read-plan read heating-plan

# ── August–October 2025: loft, installation, tariff ──────────────────────────
at 2025-08-09 human:jo
do_ loft done "top up the loft" \
  "Done 9 August, £680. EPC reassessed: band C (was D), no loft recommendation left, so the grant can go ahead."
at 2025-09-26 human:jo
do_ installed add "Heat pump installed 22 to 26 September. The old boiler is gone; the grant came off the final invoice." \
  heating/ --source "GreenHeat final invoice"
do_ winter add "First winter: write down indoor temperatures and the weekly electricity use" @todo heating/
at 2025-10-12 human:sam
do_ tariff add - heating/ --name tariff --title "Electricity tariff" --source "supplier email, 12 October 2025" <<'MD'
Switched on 12 October 2025 to the supplier's heat-pump tariff.

- 2am to 5am: 15p/kWh (the heat pump heats the hot water then).
- Rest of the day: 27p/kWh.
- Export (if we ever generate): 12p/kWh.
MD
do_ standing-heating edit heating/ "Heat pump in since September 2025 (GreenHeat, £6,400 after the grant), on a heat-pump tariff."

# ── October–November 2025: the kitchen, and what was under its floor ─────────
at 2025-10-20 human:jo
do_ open-plan add "We want the kitchen and the dining room opened into one room, with the sink under the back window." elm-road/kitchen/
do_ wall add "Can the wall between the kitchen and the dining room come out?" @todo kitchen/
at 2025-10-28 human:sam
do_ engineer add "The wall can come out with a steel beam: £450 for the engineer, about £3,200 for the beam and fitting. Needs building control sign-off." \
  kitchen/ --source "structural engineer's visit, 28 October"
do_ wall-done done "wall between the kitchen" "Yes, with a steel beam." --reason "steel beam"
do_ kitchen-plan add - kitchen/ --name kitchen-plan --title "Kitchen plan" \
  --reason budget --reason survey --reason "wall between the kitchen" <<'MD'
- Remove the kitchen/dining wall; steel beam with the engineer: £3,650.
- Mid-range units and worktops: £9,000.
- New appliances: £3,000.
- Floor, plastering, electrics: £2,350.
- Builder starts February 2026. **Total £18,000.**
MD

at 2025-11-18 human:jo
do_ rot add "When the builder lifted the kitchen floor, the joist ends along the back wall were rotten." elm-road/damp/ \
  --source "the builder, 18 November"
do_ save-spab add https://www.spab.org.uk/advice damp/ --title "SPAB: advice on old buildings"
do_ cause add "What caused the damp, and how do we stop it coming back?" @todo damp/
at 2025-11-20 research-agent/1.0
agent b-render hive_add place=damp/ source=spab \
  text="In solid brick walls, cement render and gypsum plaster hold moisture in; lime plaster and breathable paint let it dry out. The cement render on our back wall is a likely cause."
agent b-patio hive_add place=damp/ source="Jo's photos of the back wall, 18 November" source=survey \
  text="The patio is higher than the inside floor, so rain splashes onto the wall above the damp-proof course."
agent b-lower hive_add place=damp/ tags=@todo reason="patio is higher" text="Lower the patio along the back wall (get a quote first)"
agent b-lime hive_add place=damp/ tags=@todo reason="cement render" text="Ask the builder to use lime plaster on the back wall, not gypsum"

# The repair has to come out of somewhere: the budget changes, and the plans
# that rest on it may be affected.
at 2025-12-02 human:sam
do_ caused done "what caused the damp" \
  "Raised patio plus cement render. Fix: new joist ends, lower the patio, lime plaster. Joists and patio quoted at £6,200." \
  --reason "cement render" --reason "patio is higher"
do_ edit-budget edit budget --source "joist repair and patio quote, 2 December 2025" --content - <<'MD'
Savings set aside for the work, agreed March 2025, revised December 2025 after the damp.

| Item | Amount | Note |
|---|---|---|
| Heating | £15,000 | £7,080 spent |
| Insulation | £5,000 | £680 spent |
| Damp repairs | £6,200 | new: joists and patio |
| Kitchen | £13,000 | was £18,000 |
| Contingency | £5,800 | was £7,000 |
| **Total** | **£45,000** | |
MD
show review-budget review --diff
at 2025-12-03 human:jo
do_ heating-holds review "heating plan" "Heating is installed and paid; the new budget does not change it"

# ── January–April 2026: the kitchen, replanned and built ─────────────────────
at 2026-01-15 human:jo
do_ replan edit kitchen-plan --source "revised budget, December 2025" --content - <<'MD'
- Remove the kitchen/dining wall; steel beam with the engineer: £3,650.
- Flat-pack units, laminate worktops: £5,800 (was £9,000).
- Keep the fridge and the oven; new hob only: £800 (was £3,000).
- Floor, lime plaster on the back wall, electrics: £2,750.
- Builder starts February 2026. **Total £13,000.**
MD
do_ kitchen-holds review kitchen-plan "Replanned to £13,000: same layout, cheaper units, keeping two appliances"
at 2026-02-09 human:sam
do_ inspect add "Book building control to inspect the beam" @todo kitchen/ --reason kitchen-plan
at 2026-02-20 human:sam
do_ inspected done "building control" "Inspected 20 February: beam signed off."
at 2026-03-10 human:jo
do_ patio done "lower the patio" "Lowered by 150mm along the back wall, with a drain. £1,900."
do_ lime done "lime plaster" "Back wall done in lime. It needs six weeks to dry before breathable paint."
at 2026-03-31 human:jo
do_ first-winter done "first winter" \
  "October to March: 19–20°C indoors, 3,900 kWh of electricity for heating. About £200 less than gas the winter before."
at 2026-04-25 human:jo
do_ finished add "Kitchen finished on 24 April. Final cost £13,400: £400 over, for an extra socket circuit." kitchen/ \
  --source "builder's final invoice"
do_ fan add "The extractor fan is loud on setting 3: the builder will come back to check the ducting" @todo kitchen/
do_ standing-kitchen edit kitchen/ "Finished April 2026 for £13,400; only the extractor fan to look at."

# ── September–November 2026: servicing, and the next idea ───────────────────
at 2026-09-18 human:sam
do_ service add "Annual heat pump service (needed to keep the 7-year warranty)" @todo heating/
do_ serviced done "annual heat pump service" "Serviced 18 September by GreenHeat, £120."
do_ next-service add "Book the next heat pump service for September 2027" @todo heating/

at 2026-09-27 human:jo
do_ save-solar add https://energysavingtrust.org.uk/advice/solar-panels/ elm-road/solar/ --title "Energy Saving Trust: solar panels"
do_ battery add https://www.which.co.uk/reviews/solar-panel-batteries "Read whether a battery is worth it with our cheap overnight rate" @todo solar/
do_ roof add "The south-facing back roof is unshaded, and our electricity use went up with the heat pump." solar/
do_ solar-q add "Would solar panels pay for themselves on our roof, with our tariff?" @todo solar/

at 2026-10-02 research-agent/1.0
agent c-generation hive_add place=solar/ source="energy saving trust: solar" \
  text="A 4 kWp system on a south-facing roof in the Midlands generates about 3,400 kWh a year."
agent c-payback hive_add place=solar/ title="Solar payback estimate" name=solar-payback \
  reason=tariff reason="generates about 3,400" text="$(cat <<'MD'
About 9 years to pay back 4 kWp for about £6,000, at our current tariff.

- Used at home, mostly by day: about 45%, 1,530 kWh at 27p = £413 a year.
- Exported: 1,870 kWh at 12p = £224 a year.
- Saving £637 a year. Not counted: a battery, which would move more of it to self-use.
MD
)"
agent c-ask hive_add place=solar/ tags=@todo reason=solar-payback \
  text="Ask two MCS-certified installers for solar quotes, with and without a battery"

# The supplier changes its prices. The payback was worked out from the old
# ones, so it may be affected: nobody has to remember to redo it.
at 2026-11-05 human:sam
do_ edit-tariff edit tariff --source "supplier email, 5 November 2026" --content - <<'MD'
Heat-pump tariff since 12 October 2025. New prices from 1 December 2026:

- 2am to 5am: 13p/kWh (was 15p).
- Rest of the day: 31p/kWh (was 27p).
- Export: 15p/kWh (was 12p).
MD

at 2026-11-20 human:jo
show home
show place list elm-road/
show solar list solar/
show review review --diff
seen context context solar/

unset HIVE_NOW GIT_AUTHOR_DATE GIT_COMMITTER_DATE HIVE_TRIGGER
echo "Example hive created at $DEST"
