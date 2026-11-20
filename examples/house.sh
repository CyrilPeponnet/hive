#!/usr/bin/env bash
# Build an example hive that has nothing to do with software: a household
# renovating an old house, from buying it in March 2025 to November 2026.
#
# Two people, Jo and Sam, and a research agent share the notebook. The people
# save links, write down quotes and decisions, and tick things off; the agent
# reads what they saved and files what it finds under it. A few pieces of
# knowledge — the budget, the heat loss survey, the electricity tariff — are
# things other plans rely on, so when one changes, the plans built on it are
# flagged.
#
# Prices, grants, figures and links are illustrative, not advice.
#
#   examples/house.sh ~/hive-house
#   hive --hive ~/hive-house            # where it stands
#   hive --hive ~/hive-house about      # every subject
#   hive --hive ~/hive-house graph      # in the browser
set -euo pipefail
DEST="${1:?usage: house.sh <new-hive-directory>}"
export HIVE_HOME="$DEST"

h() { hive "$@" >/dev/null; }
# at <date> <who>: when the next steps happen, and who takes them
at() {
  export HIVE_NOW="$1T09:00:00" GIT_AUTHOR_DATE="$1T09:00:00" GIT_COMMITTER_DATE="$1T09:00:00"
  export HIVE_TRIGGER="$2"
}
# add <address> <title> <description> [options]   (body on stdin)
add() {
  local address="$1" title="$2" description="$3"; shift 3
  h note - --at "$address" --title "$title" --description "$description" "$@"
}

# ── March 2025: the house, as bought ─────────────────────────────────────────
at 2025-03-02 jo
hive init >/dev/null
add entities/house/elm-road "The house" \
  "1930s semi-detached, three bedrooms, solid brick walls, gas boiler from 2004" --about house <<'MD'
Bought March 2025. Solid brick walls (no cavity), suspended timber floors downstairs,
100mm of loft insulation, single-glazed back door. Gas combi boiler installed in 2004.
MD
add entities/house/survey "Building survey (March 2025)" \
  "Damp on the back wall, a 21-year-old boiler, thin loft insulation; the roof is fine" \
  --about house --link entities/house/elm-road:part-of <<'MD'
- Damp on the back (north) wall of the kitchen: "investigate before any kitchen work".
- Boiler is 21 years old: "budget for replacement within one to two years".
- Roof: concrete tiles, sound, "expect ten years or more".
- Loft insulation 100mm, "below the recommended 270mm".
- The wall between the kitchen and the dining room is load-bearing.
MD
add entities/house/budget "Renovation budget" \
  "£45,000 over two years: heating, insulation, kitchen, and a contingency" --about money --hot <<'MD'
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
at 2025-04-06 jo
h save https://www.gov.uk/apply-boiler-upgrade-scheme --about heating \
  --title "Boiler Upgrade Scheme (gov.uk)" --note "Grant towards a heat pump. Do we qualify?"
h save https://energysavingtrust.org.uk/advice/air-source-heat-pumps/ --about heating \
  --title "Energy Saving Trust: air source heat pumps" --note "Plain explanation; read before talking to installers"
h save https://www.which.co.uk/reviews/air-source-heat-pumps --about heating \
  --title "Which?: air source heat pumps" --note "Paywalled; Sam has an account"
h note "The boiler is 21 years old. We want something new in before winter, and we would rather not put in another gas boiler if the numbers work." \
  --about heating
h todo "Heat pump or a new gas boiler? Compare upfront cost, running cost and the grant" --about heating

# Two days later Jo asks the agent to work on "heating". It reads what was saved
# and files each finding under the link it came from or the question it answers.
at 2025-04-08 agent:research
h note "The Boiler Upgrade Scheme pays £7,500 towards an air source heat pump. The installer applies and takes it off the price; the household never handles the money." \
  --under "boiler upgrade scheme" --evidence "gov.uk/apply-boiler-upgrade-scheme"
h note "To qualify, the house needs a valid energy certificate (EPC) with no outstanding recommendation for loft or cavity wall insulation. Ours recommends loft insulation, so that has to be done first." \
  --under "boiler upgrade gov" --evidence "gov.uk eligibility page; our EPC from March 2025"
h note "Heat pumps heat the water less than a boiler does, so the rooms that lose heat fastest may need bigger radiators. A room-by-room heat loss survey tells you which." \
  --under "energy saving trust heat pumps" --evidence "Energy Saving Trust air source heat pump guide"
h note "Running cost: we used about 12,000 kWh of gas last year. A heat pump with a seasonal efficiency of 3 would need about 4,000 kWh of electricity: roughly the same cost as gas, and less on a heat-pump tariff." \
  --under "heat pump or a new gas boiler" --evidence "our 2024 gas bills; an efficiency of 3 is a typical installer figure"
h todo "Get a room-by-room heat loss survey: it decides the heat pump size and the radiators to change" \
  --under "heat pump or a new gas boiler"
h todo "Get three installer quotes, each with the grant already taken off" --under "heat pump or a new gas boiler"
h todo "Top up the loft insulation to 270mm before the grant application" \
  --about insulation --under "heat pump or a new gas boiler"

# ── May 2025: Sam reads the paywalled article; the survey is done ────────────
at 2025-05-03 sam
h note "Which? says to check the installer is MCS certified (the grant needs it) and to get the design flow temperature in writing." \
  --under "which air source" --evidence "Which? review, read May 2025"
at 2025-05-14 jo
h done "room-by-room heat loss survey" \
  --result "Done 14 May by Warmhome Surveys: 7.2 kW on the coldest day. The living room and the back bedroom need bigger radiators."
add entities/house/heat-loss "Heat loss survey (May 2025)" \
  "7.2 kW on the coldest day; recommends an 8 kW heat pump and three bigger radiators" \
  --about heating --link entities/house/elm-road:part-of <<'MD'
Room-by-room survey by Warmhome Surveys, 14 May 2025, at -2°C outside and 20°C inside.

- Whole house: 7.2 kW. Recommended heat pump: 8 kW.
- Living room 1.9 kW, back bedroom 1.1 kW, kitchen 1.0 kW: radiators too small for 45°C water.
- Topping up the loft to 270mm would save about 0.4 kW.
MD

# ── June 2025: quotes, a comparison, a decision ──────────────────────────────
at 2025-06-02 sam
h note "Quote from GreenHeat: £13,900 before the grant. 8 kW unit, four radiators changed, new hot water cylinder in the airing cupboard, 7-year warranty. Can install in September." \
  --under "three installer quotes"
h note "Quote from Comfort Energy: £12,100 before the grant. 6 kW unit, two radiators changed, cylinder in the loft, 5-year warranty." \
  --under "three installer quotes"
h note "Quote from Ashby Plumbing and Heat: £15,800 before the grant. 8 kW unit, moves the cylinder to the garage, which we did not ask for." \
  --under "three installer quotes"
at 2025-06-04 agent:research
h note "Comparison: Comfort Energy is cheapest after the grant (£4,600), but its 6 kW unit is below the 7.2 kW the survey needs, so the house would be cold on the coldest days. GreenHeat (£6,400 after the grant) is the only quote that matches the survey and changes the right radiators." \
  --under "three installer quotes" --evidence "the three quote notes and the May 2025 heat loss survey"
h todo "Check GreenHeat is MCS certified and get the design flow temperature in writing" \
  --under "comparison comfort energy"
at 2025-06-09 jo
h done "greenheat is mcs certified" --result "Certified (number on their website). Design flow temperature 45°C, written into the quote."
h done "three installer quotes" --result "Going with GreenHeat: £6,400 after the grant, installing 22 September."
h done "heat pump or a new gas boiler" \
  --result "Heat pump. Running cost about the same, the grant covers more than half, and the boiler needed replacing anyway."
add patterns/house/heating-plan "Heating plan" \
  "8 kW air source heat pump from GreenHeat, four bigger radiators, £6,400 after the grant" \
  --about heating --depends-on entities/house/heat-loss --depends-on entities/house/budget <<'MD'
- 8 kW air source heat pump, sized from the May 2025 heat loss survey (7.2 kW).
- Four radiators changed: living room, back bedroom, kitchen, hall.
- New hot water cylinder in the airing cupboard.
- £13,900 before the £7,500 grant: **£6,400** to pay, plus £680 for the loft.
- Installer: GreenHeat, MCS certified, 22–26 September 2025.
MD

# ── August–October 2025: loft, installation, tariff ──────────────────────────
at 2025-08-09 jo
h done "top up the loft insulation" \
  --result "Done 9 August, £680. EPC reassessed: band C (was D), no loft recommendation left, so the grant can go ahead."
at 2025-09-26 jo
h note "Heat pump installed 22 to 26 September. The old boiler is gone. The grant was taken off the final invoice." \
  --under "heating plan"
h todo "First winter: write down indoor temperatures and the weekly electricity use" --about heating
at 2025-10-12 sam
add entities/house/energy-tariff "Electricity tariff" \
  "Heat-pump tariff: 15p/kWh from 2am to 5am, 27p/kWh the rest of the day, 12p/kWh for export" \
  --about money --about heating <<'MD'
Switched on 12 October 2025 to the supplier's heat-pump tariff.

- 2am to 5am: 15p/kWh (the heat pump heats the hot water then).
- Rest of the day: 27p/kWh.
- Export (if we ever generate): 12p/kWh.
MD

# ── October–November 2025: the kitchen, and what was under its floor ─────────
at 2025-10-20 jo
h note "We want the kitchen and the dining room opened into one room, with the sink under the back window." --about kitchen
h todo "Can the wall between the kitchen and the dining room come out? Ask a structural engineer" --about kitchen
at 2025-10-28 sam
h done "structural engineer" \
  --result "Yes, with a steel beam: £450 for the engineer, about £3,200 for the beam and fitting. Needs building control sign-off."
add patterns/house/kitchen-plan "Kitchen plan" \
  "Open the kitchen into the dining room with a steel beam; mid-range units; £18,000" \
  --about kitchen --depends-on entities/house/budget --depends-on entities/house/survey <<'MD'
- Remove the kitchen/dining wall; steel beam with the engineer: £3,650.
- Mid-range units and worktops: £9,000.
- New appliances: £3,000.
- Floor, plastering, electrics: £2,350.
- Builder starts February 2026. **Total £18,000.**
MD

at 2025-11-18 jo
h note "When the builder lifted the kitchen floor, the joist ends along the back wall were rotten. The damp the survey mentioned has been there for years." --about damp
h save https://www.spab.org.uk/advice --about damp --title "SPAB: advice on old buildings" \
  --note "The builder recommended it for damp in solid walls"
h todo "What caused the damp, and how do we stop it coming back?" --about damp
at 2025-11-20 agent:research
h note "In solid brick walls, cement render and gypsum plaster hold moisture in the wall; lime plaster and breathable paint let it dry out. The cement render on our back wall is a likely cause." \
  --under "spab" --evidence "SPAB advice on damp in old buildings"
h note "The patio at the back is higher than the inside floor (it was raised at some point), so rain splashes onto the wall above the damp-proof course." \
  --under "what caused the damp" --evidence "Jo's photos of the back wall, 18 November; the survey's remark about the patio"
h todo "Lower the patio along the back wall (get a quote first)" --under "what caused the damp"
h todo "Ask the builder to use lime plaster on the back wall, not gypsum" --under "what caused the damp"

# The repair has to come out of somewhere: the budget changes, and the two
# plans that relied on it are flagged as out of date.
at 2025-12-02 sam
h done "what caused the damp" \
  --result "Raised patio plus cement render. Fix: new joist ends, lower the patio, lime plaster. Joists and patio quoted at £6,200."
hive edit "renovation budget" --content - --evidence "joist repair and patio quote, 2 December 2025" >/dev/null <<'MD'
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
at 2025-12-03 jo
h confirm --for "heating plan" --evidence "Heating is installed and paid; the new budget does not change it"

# ── January–April 2026: the kitchen, replanned and built ─────────────────────
at 2026-01-15 jo
hive edit "kitchen plan" --description "Open the kitchen into the dining room with a steel beam; flat-pack units; £13,000" \
  --content - --evidence "revised budget, December 2025" >/dev/null <<'MD'
- Remove the kitchen/dining wall; steel beam with the engineer: £3,650.
- Flat-pack units, laminate worktops: £5,800 (was £9,000).
- Keep the fridge and the oven; new hob only: £800 (was £3,000).
- Floor, lime plaster on the back wall, electrics: £2,750.
- Builder starts February 2026. **Total £13,000.**
MD
h confirm --for "kitchen plan" --evidence "Replanned to £13,000: same layout, cheaper units, keeping two appliances"
at 2026-02-09 sam
h todo "Book building control to inspect the beam" --about kitchen
at 2026-02-20 sam
h done "building control" --result "Inspected 20 February: beam signed off."
at 2026-03-10 jo
h done "lower the patio" --result "Lowered by 150mm along the back wall, with a drain. £1,900."
h done "lime plaster" --result "Back wall done in lime. It needs six weeks to dry before breathable paint."
at 2026-03-31 jo
h done "first winter" \
  --result "October to March: 19–20°C indoors, 3,900 kWh of electricity for heating. About £200 less than gas the winter before."
at 2026-04-25 jo
h note "Kitchen finished on 24 April. Final cost £13,400: £400 over, for an extra socket circuit." --under "kitchen plan"
h todo "The extractor fan is loud on setting 3: the builder will come back to check the ducting" --about kitchen

# ── September–November 2026: servicing, and the next idea ───────────────────
at 2026-09-18 sam
h todo "Annual heat pump service (needed to keep the 7-year warranty)" --about heating
h done "annual heat pump service" --result "Serviced 18 September by GreenHeat, £120."
h todo "Book the next heat pump service for September 2027" --about heating

at 2026-09-27 jo
h save https://energysavingtrust.org.uk/advice/solar-panels/ --about solar --title "Energy Saving Trust: solar panels"
h save https://www.which.co.uk/reviews/solar-panel-batteries --about solar --title "Which?: home batteries" \
  --note "Is a battery worth it when we already have a cheap overnight rate?"
h note "The south-facing back roof is unshaded. Since the heat pump our electricity use went up, so solar is worth a look." --about solar
h todo "Would solar panels pay for themselves on our roof, with our tariff?" --about solar

at 2026-10-02 agent:research
h note "A 4 kWp system on a south-facing roof in the Midlands generates about 3,400 kWh a year." \
  --under "energy saving trust solar" --evidence "Energy Saving Trust solar calculator"
add patterns/house/solar-payback "Solar payback estimate" \
  "4 kWp for about £6,000 would pay for itself in about 9 years at our current tariff" \
  --about solar --depends-on entities/house/energy-tariff \
  --link "would solar panels pay for themselves:part-of" <<'MD'
- Generation: about 3,400 kWh a year (Energy Saving Trust calculator, 4 kWp, south).
- Used at home, mostly by day: about 45%, 1,530 kWh at 27p = £413 a year.
- Exported: 1,870 kWh at 12p = £224 a year.
- Saving £637 a year; about £6,000 installed: **about 9 years** to pay back.
- Not counted: a battery, which would move more of it to self-use.
MD
h todo "Ask two MCS-certified installers for solar quotes, with and without a battery" \
  --under "would solar panels pay for themselves"

# The supplier changes its prices. The payback estimate was worked out from the
# old ones, so it is flagged: nobody has to remember to redo it.
at 2026-11-05 sam
hive edit "electricity tariff" \
  --description "Heat-pump tariff: 13p/kWh from 2am to 5am, 31p/kWh the rest of the day, 15p/kWh for export" \
  --content - --evidence "supplier email, 5 November 2026" >/dev/null <<'MD'
Heat-pump tariff since 12 October 2025. New prices from 1 December 2026:

- 2am to 5am: 13p/kWh (was 15p).
- Rest of the day: 31p/kWh (was 27p).
- Export: 15p/kWh (was 12p).
MD

unset HIVE_NOW GIT_AUTHOR_DATE GIT_COMMITTER_DATE HIVE_TRIGGER
echo "Example hive created at $DEST"
hive | sed -n 2p
