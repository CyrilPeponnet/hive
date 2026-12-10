#!/usr/bin/env bash
# The example behind docs/HIVE-BY-HIVE.md: Hive, explained by a hive. Every
# item is an example of what it says: the note about notes is a note, the
# to-do about to-dos is a to-do, the finding about agents was written by one.
#
#   examples/hive-by-hive.sh ~/hive-by-hive
#   hive --hive ~/hive-by-hive list hive/
set -euo pipefail
DEST="${1:?usage: hive-by-hive.sh <new-hive-directory>}"
HERE="$(cd "$(dirname "$0")" && pwd)"
export HIVE_HOME="$DEST"

do_() { python3 "$HERE/_capture.py" do "$@"; }
show() { python3 "$HERE/_capture.py" show "$@" </dev/null; }
agent() { python3 "$HERE/_capture.py" agent "$@" </dev/null; }
# each step a minute after the one before, so the page reads in the order it was written
minute=0
step() {
  minute=$((minute + 1))
  local at; at=$(printf '2026-11-23T09:%02d:00Z' "$minute")
  export HIVE_NOW="$at" GIT_AUTHOR_DATE="$at" GIT_COMMITTER_DATE="$at" HIVE_TRIGGER="${1:-human:you}"
}

step; hive init >/dev/null
step; do_ b-top edit hive/ "Hive is a notebook you and your AI assistant share. It remembers between sessions, says how each thing is known, and tells you when what a plan is based on changes."
step; do_ b-pin add "Pinned: your assistant sees it in every session. Like this one." hive/ @pinned
step; do_ b-topic edit hive/basics/ "A topic is a folder: its summary, and what is in it. This is one."
step; do_ b-files add "It's plain text files in a git folder, ~/.hive: yours to read, edit and keep." basics/ \
  --source "Hive's README"
step; do_ b-memory add "It remembers between sessions, so your assistant never starts from zero." basics/
step; do_ b-note add "A note: something worth remembering. Like this one." hive/kinds/
step; do_ b-todo add "A to-do: something left to do. Like this one: try Hive." @todo kinds/
step; do_ b-link add https://github.com/CyrilPeponnet/hive kinds/ --title "Hive's home page. A URL alone is a page to read later"
step; do_ b-finding add "A finding says where it came from. This one cites Hive's README." kinds/ --source "Hive's README"
step agent; agent b-agent hive_add topic=hive/kinds/ source="it wrote this through Hive's tools" \
  text="Your assistant writes here too. This finding was written by one, and says so."
step; do_ b-fact add "Fact: this page has four topics." hive/ --name parts-count --source "counted them"
step; do_ b-plan add "Plan: read all four topics. It is based on the fact above." hive/ --name reading-plan --based-on parts-count
step; do_ b-choice add "A choice is a to-do too: read it all, or start with the basics?" @todo hive/
step; do_ b-decide done "a choice is a to-do" "Read it all: closed with --based-on, a to-do is decided." --based-on parts-count
step; do_ b-group add "A tag groups items across topics: this to-do is also tagged @try-it." @todo @try-it hive/tidy/
step; do_ b-close add "Close what's done, saying what came of it." @todo tidy/
step; do_ b-done done "close what's done" "Like this: closed, with what came of it."
step; do_ b-dead add "A lead that went nowhere is ruled out, so nobody follows it again?" @todo tidy/
step; do_ b-ruled done "lead that went nowhere" "Ruled out, with why: it stays in sight." --ruled-out
step; show b-about list hive/
step; do_ b-try add "Try it: start with docs/learn, four short pages." @todo hive/
step; do_ b-change edit parts-count "Fact: this page has five topics." --source "counted again"
step; show b-status review

python3 "$HERE/_capture.py" snap final   # the hive as it ends, for the pictures
unset HIVE_NOW GIT_AUTHOR_DATE GIT_COMMITTER_DATE HIVE_TRIGGER
echo "Example hive created at $DEST"
