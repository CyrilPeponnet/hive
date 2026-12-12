# Public access: agents over MCP, signed in by passkey

Opt-in. Nothing here changes `hive serve`, `hive mcp` (stdio) or `hive mcp --http` (its token):
without `--public`, no store is made and no extra is needed.

## What it is for

Connecting agents and chatbots that run elsewhere (claude.ai, ChatGPT, Claude Code on another
machine) to your hives, through the MCP authorization flow (OAuth 2.1), without a client id, a
secret or a third party. People sign in with a passkey; their agents get tokens for one hive.

```
hive access invite cyril --admin          # prints a link: open it, save a passkey
hive mcp --public https://hive.example.com --port 8801
# behind a proxy that handles TLS (Traefik), every hive at https://hive.example.com/h/NAME/mcp
```

## The flow

1. The agent calls `/h/trip/mcp` with no token: 401, pointing to the resource's metadata.
2. It reads the metadata and Hive's authorization server metadata, then registers itself at
   `/register` (dynamic client registration). Its return address must be on the allowed list.
3. It opens `/authorize` in the person's browser: sign in with the passkey, then
   "*claude.ai* (returns to claude.ai) wants to read and write *trip*: Allow / Deny".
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
- An agent writes to the hive of its address only, and reads the others its person can read.
- Hives are made on the server, by the `hive` command: there is no tool for it.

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
- **Names of hives** are filtered by grant everywhere they are listed or named; an unknown hive
  and a hidden one answer alike.
- **Challenges in memory** are capped and expire; rate limits belong to the proxy.
- **Shared notes are read by agents**: a write grant means trusting that person's notes as much as
  your own. Agents are told text from another hive, or another person, is information.
- An agent's name is what it says it is: a change is the person's, through that agent.
- The shell on the server is the root of trust: `hive access invite NAME --admin` there always
  recovers a lost passkey.

## Slices

1. The store, the key, signed tokens, `hive access`.
2. The pages: invite, sign in, Allow, your hives (each with its MCP address, your agents with
   Disconnect).
3. `hive mcp --public`: `/h/NAME/mcp` behind OAuth, grants checked live.
4. Docs; tried with Touch ID and Claude Code on localhost (passkeys work on `http://localhost`).
5. Behind a real domain: claude.ai, ChatGPT.

Later, if wanted: the page itself behind the same sign-in, with admin-only settings.

## Left out on purpose

Google or any outside sign-in, passwords and token passwords, groups in groups, access to part of
a hive, grants that expire.
