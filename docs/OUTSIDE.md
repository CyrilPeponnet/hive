# Your hives from outside

By default, Hive stays on your machine: the page at `127.0.0.1`, with a token in its address, and agents
started on this machine. This guide opens your hives to the outside world, on your terms:

- **Agents that run elsewhere** (claude.ai, ChatGPT, Claude Code on another machine) add a hive as an
  MCP server. The first time, a page asks you to sign in and *Allow* that agent.
- **People** open a hive's page in their browser and sign in with a passkey. They see the hives you share
  with them, read-only or with the right to change them.
- **You**, as an admin, decide who reaches what from *Manage*, the cog at the bottom left of the page.

There are no passwords, client ids or secrets to hand out, and no outside service. Each person signs in
with a passkey, and each agent is allowed once by its person.

Everything here is optional: without `--public`, Hive serves nothing outside your machine.
The reference has every flag ([From outside](REFERENCE.md#from-outside-hive-mcp---public)), and
[design/ACCESS.md](design/ACCESS.md) explains why it works this way.

- [1. Try it on this machine](#1-try-it-on-this-machine)
- [2. Connect an agent](#2-connect-an-agent)
- [3. Invite people and share hives](#3-invite-people-and-share-hives)
- [4. Go live, behind a proxy](#4-go-live-behind-a-proxy)
- [5. Or in a container](#5-or-in-a-container)
- [Passkeys](#passkeys)
- [Safety](#safety)
- [When something does not work](#when-something-does-not-work)

## 1. Try it on this machine

Install Hive with the `public` extra, which adds passkeys:

```bash
uv tool install "hive[mcp,public] @ git+https://github.com/CyrilPeponnet/hive"
```

Invite yourself as an admin, giving the address people will use. For a try, that address is
`http://localhost:8801`:

```bash
hive access invite you --admin --url http://localhost:8801
```

This prints a link that works once, for 15 minutes. Hive remembers the address, so later invites do not
need `--url`.

Then start the server:

```bash
hive serve --public http://localhost:8801 --port 8800
```

One process now listens in two places:

| Address | For | Signed in by |
|---|---|---|
| `http://127.0.0.1:8800/?token=…` | you, on this machine: the page as before | the token in the address |
| `http://localhost:8801` | everyone from outside: people and agents | a passkey |

The outside address never accepts the token. It also never serves what reaches past one hive: sync,
adding or removing hives, restarting the server.

Open the invite link. *Save a passkey* asks your device to make one (Touch ID, Face ID, a PIN, or your
password manager):

![Save a passkey: one card with the Hive logo, a line on where the passkey is kept, and the Save a passkey button](img/outside-save-passkey.png)

Once it is saved, you are signed in and see your hive at `http://localhost:8801/h/NAME/`. The next time,
the address opens on *Sign in*: one button, and the passkey on this computer or your phone.

![Sign in: one card with the Hive logo, a line explaining passkeys, Sign in with a passkey, and whom to ask for an invite](img/outside-sign-in.png)

Signed in, the page is the one you know. Bottom left, who is signed in, and *Sign out*. The menu of your
hives (top left) lists only the hives shared with you:

![The trip hive from outside: the same page, with alex · Sign out at the bottom left](img/outside-hive-page.png)

Two things to know:

- **Use `--port`.** Without `--install` or `--port`, the page on this machine takes any free port
  (the address is printed). The outside port is always 8801, unless you pass `--public-port`.
- **Keep it running.** `hive serve --install --public URL` installs the same server as a service
  (launchd on macOS, systemd on Linux), started at login. The page on this machine is then on port
  8800. `hive serve --install` again, without `--public`, stops serving from outside.

## 2. Connect an agent

Each hive has its own address for agents: `URL/h/NAME/mcp`. On the page on this machine, the menu of
your hives (top left) lists each one under *From outside*, with *Copy*:

![The menu of your hives on this machine: each hive, then From outside with each one's address and Copy](img/outside-local-addresses.png)

**Claude Code** (on any machine that reaches the URL):

```bash
claude mcp add --transport http trip http://localhost:8801/h/trip/mcp
```

Then run `/mcp` in Claude Code and choose *Authenticate*. A browser page opens. Sign in with your passkey,
check what the agent asks for, and choose *Allow*:

![Allow this agent?: the agent's name, the hive, what it can do, and where it returns, with Allow and Deny](img/outside-allow.png)

*It can* is what your grant allows on that hive: *read*, or *read and write*. *Returns to* is where the
agent is waiting: allow it only if you started the connection there. The agent is connected; nothing
else to copy or paste.

**claude.ai, ChatGPT and other chat apps:** add a custom connector (or an MCP server) with the same
address. They need the real address from [step 4](#4-go-live-behind-a-proxy), since they cannot reach
your `localhost`. They open the same sign-in page and *Allow*.

What an agent may do is what its person may do, checked on every call:

- A hive that is not shared with you does not exist for your agent.
- With a read grant, the tools that write are refused.
- What the agent writes is signed as the agent, for you (`claude-ai/1.0@alex`). It shows as "New from"
  that agent until a person keeps it.

An agent stays connected while it is used. After 30 days without use, it must sign in again.
To see or disconnect your agents, use *Your agents* in the menu of your hives, from outside. An admin sees
every agent in *Manage*.

![From outside, the menu of your hives: the hives, their addresses for agents, and Your agents with Disconnect](img/outside-your-agents.png)

## 3. Invite people and share hives

Open *Manage*: the cog at the bottom left of the page. It appears on this machine when the server runs
with `--public`, and from outside for admins only.

![Manage: Hives (trip open, the family group with Read and write), People, Groups, Agents, and Emergency in red](img/outside-manage.png)

| Part | What you do there |
|---|---|
| **Hives** | Each hive with who reaches it. Open one to *Add a person or group*, switch each between *Read* and *Read and write*, or *Remove* them. A hive with no one listed is reached by admins only. |
| **People** | *Invite…* gives a link that works once, for 15 minutes: send it to them. Tick *Can manage everything (admin)* for an admin, who reaches every hive. Open a person to make them an admin or not, remove one of their passkeys (a lost device), or remove them. |
| **Groups** | *New group…*, then share hives with the group instead of one person at a time. |
| **Agents** | Every connected agent, with *Disconnect*. |
| **New hive…** | Makes a hive by its name and serves it at once. It is offered only when the server runs with `--hives-folder DIR`, where new hives go. |
| **Emergency** | *Reset all tokens…*: see [Safety](#safety). |

*Invite…* asks a name, and whether they are an admin, then shows the link once. Copy it and send it. The
person's row keeps *Copy link* in this browser tab until the link expires; the server keeps no link.

![Invite: the link to send, with Copy; behind it, kim's row says no passkey yet, invite expires in 15 min](img/outside-invite.png)

Everything in *Manage* can also be done from a terminal with `hive access`:

```bash
hive access                                   # people, groups, grants, agents
hive access invite alex                       # a link for alex
hive access group eng alex sam                # the group eng is alex and sam
hive access grant trip --group eng --write    # eng reads and changes trip
hive access grant research alex               # alex reads research
hive access revoke research alex
hive access disconnect alex                   # all of alex's agents
hive access remove alex                       # alex, their passkeys, grants and agents
```

When someone you invited opens the link, they save a passkey and land on their hive. With a read grant,
they see everything and change nothing. With a write grant, their changes are written as them
(`human:alex`). Someone with nothing shared sees "No hive is shared with you yet: ask an admin."

Some changes in *Manage* are sensitive: making someone an admin or taking it away, a new passkey for
someone already there, removing a person, resetting all tokens. From outside, they ask for your passkey
again if you did not use it in the last 5 minutes. On this machine, they ask a plain yes.

## 4. Go live, behind a proxy

Hive serves plain HTTP on `127.0.0.1:8801`. Put a proxy in front of it that handles HTTPS for your
domain and passes the `Host` header on (both Traefik and Caddy do by default).

```bash
hive access invite you --admin --url https://hive.example.com
hive serve --install --public https://hive.example.com --hives-folder ~/hives
```

With **Caddy**:

```
hive.example.com {
    reverse_proxy 127.0.0.1:8801
}
```

With **Traefik** (file provider), with a rate limit:

```yaml
http:
  routers:
    hive:
      rule: Host(`hive.example.com`)
      entryPoints: [websecure]
      tls: {certResolver: letsencrypt}
      middlewares: [hive-limit]
      service: hive
  middlewares:
    hive-limit:
      rateLimit: {average: 20, burst: 40}
  services:
    hive:
      loadBalancer:
        servers: [{url: "http://127.0.0.1:8801"}]
```

A passkey belongs to the address it was saved on. A passkey saved on `http://localhost:8801` does not work
on `https://hive.example.com`. Invite yourself again with the real address, and save a new passkey there.

When the proxy runs on another machine or in a container, `--public-host 0.0.0.0` makes the outside port
listen beyond this machine: only on a network that just the proxy reaches. Hive itself has no TLS.

## 5. Or in a container

The image `ghcr.io/cyrilpeponnet/hive` (amd64 and arm64) runs the same server, as a user of its own, with
everything that lasts in one volume, `/data`:

| In `/data` | What |
|---|---|
| `hives/` | The hives, one folder each; *New hive…* in *Manage* makes them here |
| `config/` | The list of hives, the page's token, and `access/` (people, passkeys' public half, the key) |
| `cache/` | The index, rebuilt from the hives when lost |
| `home/` | Its home: an SSH key or git settings for `hive sync`, if you give it some; or a GitHub App ([GITHUB.md](GITHUB.md)) |

[docker/compose.yaml](../docker/compose.yaml) runs it behind Traefik. Set the address and your name, then:

```bash
docker compose up -d
docker compose logs hive        # the first start prints your invite: open it within 15 minutes
```

The first start makes a hive (`notes`, or `HIVE_NAME`) and invites `HIVE_ADMIN` as an admin. The proxy
reaches the outside port, 8801. The page with its token is on port 8800, published on `127.0.0.1` only:
open `http://127.0.0.1:8800/?token=…` with the token from the logs, or from `/data/config/token`. Every
`hive` command runs there too:

```bash
docker compose run --rm hive hive access invite sam
docker compose run --rm hive hive access grant notes sam --write
```

Back up the volume: it is your hives, and the access store. Without a proxy, for a try:
`docker run -e HIVE_PUBLIC_URL=http://localhost:8801 -e HIVE_ADMIN=you -p 127.0.0.1:8801:8801 -p 127.0.0.1:8800:8800 -v hive-data:/data ghcr.io/cyrilpeponnet/hive`.

## Passkeys

A passkey replaces a password. Your device makes it, keeps the private half, and unlocks it with Touch ID,
Face ID, a PIN or your password manager. Hive keeps only the public half, so a leak of Hive's files gives
no one a way in.

- **On your phone.** When the computer has no passkey for the site, the browser offers a QR code, *Use a
  phone or tablet*. Scan it with your phone and use the passkey there. The browser draws that QR code,
  not Hive.
- **A passkey stays where it was saved.** A passkey saved in Bitwarden or 1Password lives there. One saved
  in iCloud Keychain or Google Password Manager lives there. If a password manager's extension is on, it
  usually takes over the prompt. If Safari offers only your password manager, it is because the passkey
  is there, or because the extension answers first. To use Keychain instead, turn the extension's passkey
  option off, ask for a new invite, and save the passkey again.
- **Several devices, a lost device.** One person can have several passkeys. Ask an admin for a new invite
  and save another passkey on the new device. A device lost: in *Manage*, open the person and *Remove*
  that passkey (or `hive access forget NAME`, then `hive access forget NAME N`). They are signed out
  everywhere and sign in again with the passkeys they still have; their agents stay connected. To remove
  someone's access entirely, remove the person.
- **Signed in for 12 hours.** After that, the page asks for the passkey again. *Sign out* is at the
  bottom left.

## Safety

- **What is exposed.** Only the outside port, behind your proxy. It serves each hive to the people and
  agents it is shared with, plus the sign-in pages. The page on this machine and its token never leave
  `127.0.0.1`.
- **The secret.** Hive signs every session, invite and agent token with one key, `access/key`, beside
  `hives.yaml` (or `$HIVE_ACCESS_KEY`). The `access/` folder also holds `access.sqlite`: people, the public
  half of their passkeys, groups, grants and agents. Hive refuses to run if others can read them. Back
  up `access/` with your hives. Losing it means inviting people again. Nothing in a hive is lost.
- **Reset all tokens.** If you think a token or the key leaked, use *Manage* → *Emergency* →
  *Reset all tokens…* (type "reset"), or `hive access rotate`. Hive makes a new key: every agent must
  connect again, everyone is signed out, and invites not yet used stop working. People, their passkeys and
  grants stay, so everyone just signs in again.

  ![Reset all tokens?: type "reset" to go on, with a red Reset button](img/outside-reset.png)
- **Return addresses.** After *Allow*, Hive sends people back only over https to claude.ai, chatgpt.com
  and the hosts you add with `hive access allow-redirect HOST` (that host only; `*.example.com` for any
  under it), or to this machine (`localhost`, `127.0.0.1`).
- **Files as sources.** A note can name a file on the server as its source; anyone who reads the hive sees
  how that file changed. A file outside any repository, or one git ignores (`.env`, secrets), is kept as a
  fingerprint only: its notes are flagged when it changes, its content is never shown. Files in a git
  repository show their diff: give write grants to people you would let read your repositories.
- **Signing out** ends that session at once, even in a copy of its cookie. A session lasts 12 hours.
- **Sensitive changes** ask for the passkey again when it was not used in the last 5 minutes: making or
  unmaking an admin, a new passkey for someone already there (whoever opens that link signs in as them),
  removing a person, resetting all tokens.
- **Limits.** A request from outside carries 1 MB at most. The page from outside runs only Hive's own
  scripts, and cannot be shown inside another site.

## When something does not work

| You see | Why, and what to do |
|---|---|
| Nothing answers on port 8801 | The invite only makes a link. The server must run too: `hive serve --public URL`. |
| "--public needs the extra: pip install 'hive[public]'" | Install again with `[mcp,public]`, as in step 1. |
| The page on this machine opens on a strange port | Without `--install`, it takes any free port: pass `--port 8800`. |
| Links from the page lead nowhere | The URL given to `--public` and `--public-port` disagree (8081 instead of 8801?). Use the same port in both, or the proxy's address. |
| "this invite is not valid, or was used" | An invite works once, for 15 minutes: invite again. |
| "this passkey is not known here" | The person was removed, or the passkey was saved for another Hive: ask for an invite. |
| The browser does not offer the passkey | The passkey was saved on another address (localhost or the real one), or in another password manager. See [Passkeys](#passkeys). |
| An agent says the sign-in failed after *Allow* | The agent's return address is not allowed: `hive access allow-redirect HOST`. |
| *Manage* is missing | On this machine, the server must run with `--public`. From outside, only admins see it. |
| *New hive…* is missing | Start the server with `--hives-folder DIR`. |
