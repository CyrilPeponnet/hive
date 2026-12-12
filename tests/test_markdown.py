"""A note's text as the page shows it (static/markdown.js), run by node on a small stand-in for the DOM."""

import json
import shutil
import subprocess
from pathlib import Path

import pytest

from hive.tracking import textlinks

STATIC = Path(__file__).parent.parent / "hive" / "web" / "static"
HARNESS = """
const vm = require('vm'), fs = require('fs');
class Node {
  constructor(tag) { this.tag = tag; this.attrs = {}; this.kids = []; this.on = []; }
  get tagName() { return this.tag.toUpperCase(); }
  set textContent(text) { this.kids = [String(text)]; }
  setAttribute(k, v) { this.attrs[k] = String(v); }
  addEventListener(name) { this.on.push(name); }
  append(...kids) { for (const kid of kids) this.kids.push(typeof kid === 'string' ? kid : kid); }
}
const json = n => typeof n === 'string' ? n : {tag: n.tag, attrs: n.attrs, on: n.on, kids: n.kids.map(json)};
const window = {document: {createElement: tag => new Node(tag)}};
window.window = window;
const context = vm.createContext(window);
for (const file of ['markdown-it.min.js', 'markdown.js']) vm.runInContext(fs.readFileSync(process.argv[process.argv.length - 1] + '/' + file, 'utf8'), context);
const cases = JSON.parse(fs.readFileSync(0, 'utf8')), notes = {'trip/kyoto/fares': 'Fares', 'trip/tokyo/hotel': 'Hotel'};
console.log(JSON.stringify(cases.map(([text, here]) => {
  const found = [];
  const find = id => { found.push(id); return notes[id] ? {id, title: notes[id]} : undefined; };
  const handle = ref => ref === '[ab12]' ? {id: 'trip/kyoto/fares', title: 'Fares'} : undefined;
  return {tree: json(window.noteText(text, here, {find, open: () => {}, handle})), found};
})));
"""
ALLOWED = {"div", "p", "ul", "ol", "li", "blockquote", "table", "thead", "tbody", "tr", "th", "td", "strong", "em", "s",
           "h3", "h4", "h5", "h6", "pre", "code", "hr", "br", "a", "span"}


def render(*cases: tuple[str, str]) -> list[dict]:
    node = shutil.which("node")
    if node is None:
        pytest.skip("node is not installed")
    done = subprocess.run([node, "-e", HARNESS, "--", str(STATIC)], input=json.dumps(cases), capture_output=True, text=True,
                          check=True)
    return json.loads(done.stdout)


def elements(tree: dict | str) -> list[dict]:
    return [] if isinstance(tree, str) else [tree, *(e for kid in tree["kids"] for e in elements(kid))]


def text(tree: dict | str) -> str:
    return tree if isinstance(tree, str) else "".join(text(kid) for kid in tree["kids"])


def test_a_note_reads_as_markdown() -> None:
    [one] = render(("## Options\n\n- **JR Pass**: 50k\n- [ ] book it\n- [x] ask Sam\n\n`code` and\n\n```\nfenced <b>\n```\n\n"
                    "| a | b |\n|---|:-:|\n| 1 | 2 |", "trip/kyoto/x"))
    tags = [e["tag"] for e in elements(one["tree"])]
    assert tags[:5] == ["div", "h4", "ul", "li", "strong"] and "table" in tags and "pre" in tags
    assert "☐ book it" in text(one["tree"]) and "☑ ask Sam" in text(one["tree"]) and "fenced <b>" in text(one["tree"])
    assert any(e["attrs"].get("class") == "al-center" for e in elements(one["tree"]))


def test_what_anyone_wrote_runs_nothing() -> None:
    harmful = ["<img src=x onerror=alert(1)>", "<script>alert(1)</script>", "[x](javascript:alert(1))",
               "[x](JaVaScRiPt:alert(1))", "[x](data:text/html,<script>alert(1)</script>)", "[x](vbscript:msgbox)",
               "<a href='javascript:alert(1)'>x</a>", "![x](javascript:alert(1))", "[x](file:///etc/passwd)",
               '<div onclick="alert(1)">x</div>', "[x](//evil.example/a)", "<iframe src=//evil.example>"]
    for case, done in zip(harmful, render(*((h, "trip/x") for h in harmful)), strict=True):
        for e in elements(done["tree"]):
            assert e["tag"] in ALLOWED, (case, e)
            assert not any(k.startswith("on") for k in e["attrs"]), (case, e)
            href = e["attrs"].get("href", "")
            assert not href or href.startswith(("http://", "https://", "mailto:", "#node=")), (case, href)
            assert e["on"] in ([], ["click"]) and (not e["on"] or e["attrs"].get("class") == "mdnote"), (case, e)


def test_links_go_to_notes_pages_or_nowhere() -> None:
    [one] = render(("[fares](fares.md) [hotel](../tokyo/hotel.md \"based-on\") [gone](gone.md) [ab12] [zz99] "
                    "[site](https://example.com) [x](javascript:void(0))", "trip/kyoto/plan"))
    found = {e["attrs"].get("class", e["tag"]): e for e in elements(one["tree"])}
    notes = [e for e in elements(one["tree"]) if e["attrs"].get("class") == "mdnote"]
    assert [n["attrs"]["href"] for n in notes] == ["#node=trip%2Fkyoto%2Ffares", "#node=trip%2Ftokyo%2Fhotel",
                                                    "#node=trip%2Fkyoto%2Ffares"]
    assert found["mdgone"]["attrs"]["title"] == "Not in this hive" and "[zz99]" in text(one["tree"])
    site = next(e for e in elements(one["tree"]) if e["attrs"].get("href") == "https://example.com")
    assert site["attrs"]["rel"] == "noopener noreferrer" and site["attrs"]["target"] == "_blank"


def test_a_link_reaches_the_note_hive_reads_it_as() -> None:
    hrefs = ["fares.md", "../tokyo/hotel.md", "./a%20b.md", "sub/c.md?x=1#part", "../../../out.md", "../../top.md",
             "notes.txt", "/abs.md", "#here", "https://x.com/a.md", "README.md"]
    done = render(*((f"[x]({h})", "trip/kyoto/plan") for h in hrefs))
    for href, one in zip(hrefs, done, strict=True):
        assert one["found"] == [a for a in [textlinks.to_address(href, "trip/kyoto/plan")] if a], href


def test_a_link_not_saved_yet_reads_as_it_will() -> None:
    [one] = render(("[[ab12]], [[ab12|the fares|based-on]], [[trip/tokyo/hotel]] and [[nope]]", "trip/kyoto/plan"))
    notes = [e for e in elements(one["tree"]) if e["attrs"].get("class") == "mdnote"]
    assert [text(n) for n in notes] == ["Fares", "the fares", "Hotel"]
    assert "[[" not in text(one["tree"]) and any(e["attrs"].get("class") == "mdgone" for e in elements(one["tree"]))
