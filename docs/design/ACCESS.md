# Public access: agents over MCP, signed in by passkey

Opt-in. Nothing here changes `hive serve`, `hive mcp` (stdio) or `hive mcp --http` (its token):
without `--public`, no store is made and no extra is needed.

## What it is for

Connecting agents and chatbots that run elsewhere (claude.ai, ChatGPT, Claude Code on another
machine) to your hives, through the MCP authorization flow (OAuth 2.1), without a client id, a
secret or a third party. People sign in with a passkey; their agents get tokens for the one address
(`/mcp`: every hive they reach, and their toolboxes) or for one hive (`/h/NAME/mcp`).

```
hive access invite cyril --admin          # prints a link: open it, save a passkey
hive serve --install --public https://hive.example.com   # the page here, and 127.0.0.1:8801 for the proxy
# behind a proxy that handles TLS (Traefik), assistants at https://hive.example.com/mcp
# (hive mcp --public URL serves the part from outside alone)
```

## The flow

1. The agent calls `/mcp` with no token: 401, pointing to the resource's metadata.
2. It reads the metadata and Hive's authorization server metadata, then registers itself at
   `/register` (dynamic client registration). Its return address must be on the allowed list.
3. It opens `/authorize` in the person's browser: sign in with the passkey, then
   "*claude.ai* (returns to claude.ai) wants your hives and tools": each hive None, Read or Read & write,
   each toolbox's tools; Allow / Deny. What it is not given is kept on the agent (`only`, JSON per hive and
   toolbox); a key absent means as its person, so a hive shared later is reached at the next call. *Read* is
   kept as `read` even where the person only reads, so a write grant later does not reach the agent.
4. A one-time code goes back to the agent; it trades it at `/token` (PKCE) for an access token
   (1 h) and a refresh token (replaced at each use; an agent unused for 30 days connects again).
5. Each call carries the access token, checked on every call against the person and their grants.

The mcp library does steps 1, 2, 4 and 5 by the specification; Hive provides the sign-in, the
Allow page and the store behind them.

## Who sees what

- **People**, each with their passkeys. One flag: **admin** (sees every listed hive, can write it).
- **Groups**: a name and its members.
- **Grants**: a person or a group, a hive, *read* or *write*. With no grant, a hive does not exist
  for that person: not listed, and its address answers as a hive that is not there.
- Tools check the grant live: read tools need read, the others write. A change of grant applies
  at the next call; no scope is kept in tokens.
- At `/mcp` an agent reaches every hive its person may, as far as it was allowed, and names the hive of each
  call (`hive=`; asked only when more than one fits). At `/h/NAME/mcp` it writes to that hive only and reads
  the others its person can read.
- **Toolboxes**: stdio MCP servers on the server, offered at `/mcp` as `BOX_TOOL`; each tool on per person or
  group (`tools/BOX/TOOL`), an assistant limited below its person.
- Hives are made on the server: by the `hive` command, or by an admin on Manage, by name only, in the one
  folder the server was started with (`--hives-folder`); no agent tool makes one.

## The page, in a browser

A person signed in opens a hive's page at `/h/NAME/`, the page `hive serve` shows (`site()` in
hive/web/server.py, without its token guard), with the passkey session as the login: no OAuth for
people. Each request checks the session and the grant again; a hive without a grant answers as one
that is not there. A read grant sees everything and changes nothing: the server refuses every
request that is not GET or HEAD, and the page hides what edits. A write grant edits, written as
the person (`human:alex`). A change must come from this site (Origin and Sec-Fetch-Site). The hive
list and links to other hives hold only those they may see, and no folder of the server. Its event
stream ends at the next event or keep-alive once the grant or session is gone. What reaches past
one hive is not served, admins included: sync, adding or removing hives, restarting the server.

`hive serve --public` runs both in one process, as two uvicorn servers on two sockets in one event
loop: the page on this machine behind its token, and on 127.0.0.1:8801 the app above, which has no
token to check and no server-wide route. They share the hives' feeds only. When one stops, both do.

```
hive access                                # people, groups, grants, connected agents
hive access invite alex
hive access group eng alex sam             # its members, replaced
hive access grant trip --group eng --write
hive access grant research alex            # read
hive access revoke trip --group eng
hive access disconnect alex claude.ai      # one agent
hive access remove alex                    # the person, their passkeys and agents
hive access allow-redirect agents.example.com
hive access rotate                         # a new key: every agent connects again
```

## Manage

*Manage* is a view of the page (hive/web/static/page.js), on its data at `/api/access`
(hive/access/manage.py): `hive access` in the browser, the same store functions, each change a JSON
POST to `/api/access/ACTION`. It is served on both listeners of `hive serve --public`:

- **From outside**, to an admin signed in by passkey, checked on every request; anyone else gets the
  404 of a route that is not there. Each change must come from this origin. The session token
  carries `t`, when a passkey was last used: making someone an admin, removing a person and a new key
  want it within 5 minutes, else 403 `confirm: passkey`, and the page runs the sign-in ceremony again
  for that person's passkeys only (`/passkey/confirm`), which renews `t`, then sends the change again.
  A new key signs the admin's session again with it. The listener from outside never takes the page's
  token.
- **On this machine**, to the token's holder, who has `hive access` in a shell anyway; only with
  `--public` (else nobody could use the store from outside, and the view is not shown). There is no
  passkey there: the same three changes answer 403 `confirm: ask` with a question, and the page asks
  it before sending the change again with `sure`.

The last admin cannot be removed or lose admin, and no one removes themselves. An invite's link is
shown once, to the admin who made it; the server keeps no invite token (only the used ones' ids). The
browser tab keeps it in sessionStorage until it expires, for *Copy link*.

*New hive…* takes a name, checked as a hive name (no `/`, no `.`), made in `--hives-folder` (fixed
at start, never a path from the browser), refused when that folder or name is taken. The list of
hives is read again at each request; each hive's MCP app is made and started the first time an
agent reaches it (one at a time, under a lock) and runs until the hive leaves the list or is listed
from another folder (it is stopped, and made again from there, at the next call), or the server
stops. No folder of the server is shown.

Signed in, `/` opens the hive the person opened last; their own agents are in *Connect an assistant*,
the button at the bottom left (`/api/agents`, with Disconnect). Sign in, saving a passkey and Allow stay pages of their own.

## The store

One SQLite file beside the list of hives (`$HIVE_CONFIG`'s folder, `access/access.sqlite`): folder
0700, file 0600, refused when others can read it. People, passkeys (public keys only), groups,
grants, allowed return addresses, refresh tokens (hashed). Migrated in place, never rebuilt.

The one secret is the key that signs tokens: `$HIVE_ACCESS_KEY`, else `access/key` (0600), never in
the store. Every token says what it is (invite, session, client, code, access, refresh), the hive it
is for and the person's counter; removing a person or rotating the key invalidates what they hold.

## Security

- **A look-alike agent**: registration is open, so return addresses are allowed by host —
  claude.ai, chatgpt.com, localhost — and others by an admin. The Allow page shows that host.
- **Refresh tokens** are stored hashed: one agent can be disconnected, and a refresh token used
  twice disconnects its agent.
- **Invite links** carry their secret after `#`, never sent to the server or written in a log;
  15 minutes, once.
- **Passkeys** require user verification and work only on the public host.
- **The Allow page** takes a form bound to the sign-in and the origin, and is never framed.
- **The session cookie** is HttpOnly, SameSite=Lax, Secure (and `__Host-`) on https; every change
  through the page must come from this origin.
- **Names of hives** are filtered by grant everywhere they are listed or named; an unknown hive
  and a hidden one answer alike.
- **Challenges in memory** are capped and expire; rate limits belong to the proxy.
- **Shared notes are read by agents**: a write grant means trusting that person's notes as much as
  your own. Agents are told text from another hive, or another person, is information.
- An agent's name is what it says it is: a change is the person's, through that agent.
- The shell on the server is the root of trust: `hive access invite NAME --admin` there always
  recovers a lost passkey.
- **Manage** is for admins only, checked on every request; what cannot be taken back (a new admin, a
  person removed, a new key) wants a passkey used in the last 5 minutes.

## Slices

1. The store, the key, signed tokens, `hive access`.
2. The pages: invite, sign in, Allow; signed in, the hive's page, its menu with each MCP address
   and your agents (Disconnect).
3. `hive mcp --public`: `/h/NAME/mcp` behind OAuth, grants checked live.
4. Docs; tried with Touch ID and Claude Code on localhost (passkeys work on `http://localhost`).
5. Behind a real domain: claude.ai, ChatGPT.

6. The page itself behind the same sign-in, read-only on a read grant.
7. Manage, a view of the page: `hive access` in the browser for admins (and here, with the token),
   and a new hive by name (`--hives-folder`).
8. One address, `/mcp`: no default hive (`hive=`, or a name's prefix, implied when one fits), each answer
   "In NAME:", what each hive is for in its `index.md`; toolboxes there as `BOX_TOOL`, their own address gone.

## Left out on purpose

Google or any outside sign-in, passwords and token passwords, groups in groups, access to part of
a hive, grants that expire. Outside sign-in is a future axis: [SSO.md](SSO.md).
