# Landing page: hand-off

For the agent who builds it. One page, on GitHub Pages, that makes someone who never heard of Hive understand it in
ten seconds and want to try it. Its centre is a living graph: people and assistants working on the same notebook.

Read first: `README.md` (the words), `docs/learn/1-start.md` (the story), `hive/web/static/page.css` (colours) and
`hive/web/static/page.js` from `const TOPIC` to `cyStyle()` (how the real graph looks).

## The idea to get across

Assistants forget, and a plan does not tell you when what it rests on has changed. Hive is one notebook for you and your
assistants. It keeps where each thing came from, and says what to check when that changes.

The graph must **show** this, not decorate the page. With every word hidden, a visitor should still see: several
people and assistants, one shared notebook, one thing changes, what depends on it lights up, someone checks it.

## The page, top to bottom

1. **Top bar**: logo, Guide, GitHub, light/dark.
2. **Hero, the full first screen**: the graph behind and around the words.
   - Title: *A notebook you share with your AI assistants.*
   - Under it: *Keep what matters. Remember why. Know what needs another look.*
   - Buttons: **Try the demo** (primary), **Install**.
   - Under the buttons: *No account. A demo can be erased at any time.*
3. **One date changes. Two plans need checking.** The graph again, held still and large, moved on by the scroll: the
   moving day is saved; two plans are based on it; the day changes; both plans are marked; one is updated, the other
   still applies. One short sentence for each step.
4. **Three reasons**: Keep what matters, Remember why, Know what needs another look. Words from the README, each with
   a small piece of the graph or of the real page.
5. **The real thing**: one true picture of Hive (`docs/img/hero.png`, `docs/img/guide-dark.png` for dark), captioned.
6. **Works with**: ChatGPT, Claude, Claude Code, any assistant that speaks MCP. Names in text, no logos.
7. **Yours**: Markdown files in git, on your machine, MIT. Says plainly that Hive is alpha.
8. **Install**: the README's commands for *On your machine* and *In Docker*, each with Copy. Then links to Learn, Guide,
   Reference on GitHub.

Wording: plain, short, for people new to Hive. No "second brain", "supercharge", "knowledge graph" or "agentic". No
invented numbers, quotes, users or companies. **New words go to the owner in a Keep / Update table before publishing.**

## The graph

### What it is made of

The same shapes and colours as Hive itself, so the demo feels like the same thing. Take the values from `page.css`.

| Thing | Looks like | Light / dark |
|---|---|---|
| Topic | filled circle, bold name, a soft outline around its notes | `#2563eb` `#d97706` `#0d9488` `#7c3aed` |
| Note | square | `#3a9a8e` / `#7fd1c6` |
| Decision | diamond | `#7c3aed` / `#a78bfa` |
| To do | ring | `#dc2626` / `#f87171` |
| Done | check | `#16a34a` / `#22c55e` |
| Based on | line with an arrow | `#78716c` / `#a8a29e` |
| What changed | blue ring | `#2563eb` / `#3b82f6` |
| To check | amber ring, amber line | `#b45309` / `#f59e0b` |
| Brand accent | | `#c98a1b` / `#e8b04a` |

People and assistants are small name tags that move over the graph like cursors in a shared document: **You**, **Mika**,
**ChatGPT**, **Claude**. People are round, assistants are hexagons (the logo's shape), so the two are told apart
without relying on colour. Each tag shows what it does in two or three words: *reading*, *adding a note*, *checking*.

### What happens

A written scene of about 30 seconds that loops, not random motion. The story is moving house.

| Time | What happens |
|---|---|
| 0 s | A few notes and two topics are there already: the page never opens empty |
| 2 s | **You** add *Moving day: Saturday 14 March*: it lands with a small ripple |
| 5 s | **ChatGPT** reads it, then adds *Movers booked*; a line draws itself to the day |
| 9 s | **Claude** adds *Parking permit for the van*, based on the day too |
| 13 s | **Mika** adds a to-do, *Pack the kitchen* |
| 17 s | **You** change the day to *21 March*: blue ring; an amber pulse runs along the lines; both plans get an amber ring |
| 21 s | **ChatGPT** updates the movers; **You** say the permit still applies; the amber clears |
| 26 s | *Pack the kitchen* is done: the ring becomes a check. All is calm |
| 30 s | It eases back to the start, with no visible jump |

Check the names and dates against `docs/learn/`, and use the guide's if they differ.

- Between steps it breathes: a drift of a few pixels, never a restless swarm.
- The pointer pulls nearby notes slightly. Hover or focus on one shows its title and what it is based on.
- The words are always readable: the graph keeps clear of them by layout, not by a blur put on top.
- On a phone: fewer notes, the graph under the title rather than behind it.
- `prefers-reduced-motion`: no movement. One still picture, at the moment both plans are marked.
- A visible Pause button: it moves for more than five seconds (WCAG 2.2.2).
- It stops when out of view or when the tab is hidden.

### How to build it

- Canvas 2D for lines, outlines, shapes and ripples; HTML on top for name tags and titles, so text stays sharp.
  No WebGL: some forty notes do not need it.
- `scene.ts` is data, a list of `{at, who, does, to}`. `graph.ts` plays it, `draw.ts` paints it. The hero runs it by time,
  section 3 by scroll: **one engine, two clocks**.
- The state at time *t* is worked out from *t* alone, so scroll goes both ways, the loop is clean and tests can ask
  for any moment.
- Places are laid out by hand or computed once at build (`d3-force`), not by physics that differs on each visit.
- Springs for arrivals, easing for lines. No bounce on text.

## Technology

- **Vite and TypeScript, no framework.** Plain HTML and CSS with custom properties; the scene is the only real script.
- In `site/`, apart from the Python package: its own `package.json` and lock file, nothing added to `pyproject.toml`.
- `base: '/hive/'`, since it is served at `https://cyrilpeponnet.github.io/hive/`. Every address must work under it.
- Inter served from the site, only the weights used. **No CDN, no analytics, no cookies, no outside request on load.**
- All the words are in `index.html`, readable with JavaScript off.
- Title, description, Open Graph picture (`docs/img/social-preview.png`), favicon from `hive/web/static/logo-64.png`.

### The demo's address

One constant, `DEMO_URL`, in `site/src/config.ts`. `https://hive-demo-cpof.onrender.com`. Were it empty, hide
**Try the demo** and make **Install** primary: never ship a dead button.

The demo sleeps when nobody uses it and takes a minute or more to wake. On the visitor's first move on the page (pointer, key,
scroll), send one `fetch(DEMO_URL, {mode: 'no-cors'})` to wake it; never on load, so that robots do not keep it up.
Near the button: *The first start can take a minute or two.*

### Publishing

`.github/workflows/site.yml`: on a push to `main` that touches `site/**`, and by hand; `npm ci`, checks, build, then
`actions/upload-pages-artifact` and `actions/deploy-pages`. Permissions: `contents: read`, `pages: write`,
`id-token: write`. Pages is not on yet: the owner sets Settings, Pages, Source: *GitHub Actions*.

## Look

Calm, precise, warm: near-white or near-black, one amber light behind the hero as on Hive's sign-in page, a lot of space,
large tight titles. The graph is the only thing that moves on its own. Avoid what every AI page has: purple gradients,
glass cards, floating blobs, sparkles, a grid of nine features with icons.

Light and dark both designed, following the system, with a switch.

## Done when

- [ ] Someone who does not know Hive can say what it does after ten seconds on the hero.
- [ ] Looked at in light and dark, at 390, 768, 1280 and 1920 wide: nothing overflows or covers the words.
- [ ] Holds 60 frames a second on a laptop, and stays smooth on a phone (check with the CPU slowed 4×).
- [ ] Lighthouse on mobile: 95 or more everywhere. Under 150 KB of script and style, compressed, fonts and pictures apart.
- [ ] Works by keyboard; contrast AA; reduced motion and Pause work; readable with JavaScript off.
- [ ] Playwright tests: the scene at 4 s, 18 s and 25 s shows the right marks; no outside request on load; every link answers.
- [ ] The built site works when served under `/hive/`, not only at `/`.

## Order of work

1. The scene alone on a blank page. **Show the owner a short recording before going on**: it makes or breaks the page.
2. The hero with its words, light, dark and phone. Show it.
3. The scroll story, with the same engine.
4. The rest of the page, then the checks above.
5. The workflow, last.

## Rules of this repository

- A short branch off `main`, `landing-page`. One commit per topic, "Area: summary", no Co-Authored-By line.
- Commit on the branch. **Do not push, merge, turn Pages on or publish without the owner's yes.**
- No keys, host names of private machines or personal paths in any file.
- Do not touch `~/.hive`, `~/.config/hive`, or ports 8800, 8801, 8081, 8810 and 8811. Do not change anything in `hive/`.

## Left out on purpose

A documentation site (the guides read well on GitHub), a blog, a newsletter, a custom domain, the real app embedded.
