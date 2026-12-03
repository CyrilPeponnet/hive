#!/usr/bin/env bash
# The example behind docs/HIVE-BY-HIVE.md: Hive, explained by a hive. Every
# item is an example of what it says: the note about notes is a note, the
# to-do about to-dos is a to-do, the note about agents was written by one.
#
#   examples/hive-by-hive.sh ~/hive-by-hive
#   hive --hive ~/hive-by-hive list @hive
set -euo pipefail
DEST="${1:?usage: hive-by-hive.sh <new-hive-directory>}"
HERE="$(cd "$(dirname "$0")" && pwd)"
export HIVE_HOME="$DEST"

h() { hive "$@" >/dev/null; }
do_() { python3 "$HERE/_capture.py" do "$@"; }
show() { python3 "$HERE/_capture.py" show "$@" </dev/null; }
agent() { python3 "$HERE/_capture.py" agent "$@" </dev/null; }
# each step a minute after the one before, so the page reads in the order it was written
minute=0
step() {
  minute=$((minute + 1))
  local at; at=$(printf '2026-11-23T09:%02d:00Z' "$minute")
  export HIVE_NOW="$at" GIT_AUTHOR_DATE="$at" GIT_COMMITTER_DATE="$at" HIVE_TRIGGER="${1:-you}"
}

step; h init
step; do_ b-top add "Hive, explained by Hive: every line below is an example of what it says." @hive @pinned --name explained
step; do_ b-what add "What it is: a notebook you and your AI assistant share." --under explained --name basics
step; do_ b-files add "It's plain text files in a git folder, ~/.hive: yours to read, edit and keep." --under basics
step; do_ b-memory add "It remembers between sessions, so your assistant never starts from zero." --under basics
step; do_ b-kinds add "What goes in it" --under explained --name kinds
step; do_ b-note add "A note: something worth remembering. Like this one." --under kinds
step; do_ b-todo add "A to-do: something left to do. Like this one: try Hive." @todo --under kinds
step; do_ b-link add https://github.com/CyrilPeponnet/hive --under kinds --title "A link: a page to read later. This one is Hive's home."
step; do_ b-subject add "A tag: what it's about. Everything here is tagged @hive." --under kinds
step; do_ b-who add "Who wrote what" --under explained --name authors
step agent; agent b-agent hive_note under=authors evidence="it wrote this through Hive's tools" \
  text="Your assistant writes here too. This note was written by one, and says so."
step; do_ b-source add "Each note can say how it knows. This one cites Hive's README." --under authors --evidence "Hive's README"
step; do_ b-facts add "Facts and plans" --under explained --name facts
step; do_ b-fact add "Fact: this page has five parts." --under facts --name parts-count
step; do_ b-plan add "Plan: read all five parts. It relies on the fact above." --under facts --name reading-plan --link parts-count:depends-on
step; do_ b-tidy add "Keeping it tidy" --under explained --name tidy
step; do_ b-pin add "Pinned: your assistant sees it in every session. The top line is pinned." --under tidy
step; do_ b-label add "Any other @word is a tag of your own: this to-do is also tagged @try-it." @todo @try-it --under tidy
step; do_ b-bulk add "A tag also stands for every item with it: one command can tag or link them all." --under tidy
step; do_ b-summary-note add "A tag's description says where things stand. It shows first, like the one at the top." --under tidy
step; do_ b-close add "Close what's done, saying what came of it." @todo --under tidy
step; do_ b-done done "close what's done" "Like this: closed, with what came of it underneath."
step; do_ b-summary edit @hive "Hive is a notebook you and your AI assistant share. It remembers between sessions, says how each thing is known, and tells you when a plan's facts change."
step; show b-about list @hive
step; do_ b-try add "Try it: start with docs/learn, four short pages." --under explained
step; do_ b-change edit parts-count --content "Fact: this page has six parts."
step; show b-status review

unset HIVE_NOW GIT_AUTHOR_DATE GIT_COMMITTER_DATE HIVE_TRIGGER
echo "Example hive created at $DEST"
