#!/usr/bin/env bash
# The example behind docs/HIVE-BY-HIVE.md: Hive, explained by a hive. Every
# item is an example of what it says: the note about notes is a note, the
# to-do about to-dos is a to-do, the note about agents was written by one.
#
#   examples/hive-by-hive.sh ~/hive-by-hive
#   hive --hive ~/hive-by-hive about hive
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
step; do_ b-top note "Hive, explained by Hive: every line below is an example of what it says." --about hive --name explained --pin
step; do_ b-what note "What it is: a notebook you and your AI assistant share." --under explained --name basics
step; do_ b-files note "It's plain text files in a git folder, ~/.hive: yours to read, edit and keep." --under basics
step; do_ b-memory note "It remembers between sessions, so your assistant never starts from zero." --under basics
step; do_ b-kinds note "What goes in it" --under explained --name kinds
step; do_ b-note note "A note: something worth remembering. Like this one." --under kinds
step; do_ b-todo todo "A to-do: something left to do. Like this one: try Hive." --under kinds
step; do_ b-link save https://github.com/CyrilPeponnet/hive --under kinds --title "A link: a page to read later. This one is Hive's home."
step; do_ b-subject note "A subject: what it's about. Everything here is under #hive." --under kinds
step; do_ b-who note "Who wrote what" --under explained --name authors
step agent; agent b-agent hive_note under=authors evidence="it wrote this through Hive's tools" \
  text="Your assistant writes here too. This note was written by one, and says so."
step; do_ b-source note "Each note can say how it knows. This one cites Hive's README." --under authors --evidence "Hive's README"
step; do_ b-facts note "Facts and plans" --under explained --name facts
step; do_ b-fact note "Fact: this page has five parts." --under facts --name parts-count
step; do_ b-plan note "Plan: read all five parts. It relies on the fact above." --under facts --name reading-plan --depends-on parts-count
step; do_ b-tidy note "Keeping it tidy" --under explained --name tidy
step; do_ b-pin note "Pinned: your assistant sees it in every session. The top line is pinned." --under tidy
step; do_ b-label todo "A label starts with @, like the one on this to-do." --under tidy --about @try-it
step; do_ b-bulk note "A label also stands for every item with it: one command can move, tag or close them all." --under tidy
step; do_ b-summary-note note "A summary says where things stand. It shows first, like the one at the top." --under tidy
step; do_ b-close todo "Close what's done, saying what came of it." --under tidy
step; do_ b-done done "close what's done" --result "Like this: closed, with what came of it underneath."
step; do_ b-summary summary hive "Hive is a notebook you and your AI assistant share. It remembers between sessions, says how each thing is known, and tells you when a plan's facts change."
step; show b-about about hive
step; do_ b-try note "Try it: start with docs/learn, four short pages." --under explained
step; do_ b-change edit parts-count --content "Fact: this page has six parts."
step; show b-status status

unset HIVE_NOW GIT_AUTHOR_DATE GIT_COMMITTER_DATE HIVE_TRIGGER
echo "Example hive created at $DEST"
