# Put Hive online, safely

By default Hive stays on your machine, and only the assistants running there can use it.

**Why put it online? To use your hives from the cloud apps:** claude.ai and ChatGPT run on their servers,
not on your computer, so they can only reach a hive that is on the internet. Once it is:

- **claude.ai, ChatGPT and assistants on other machines** connect to your hives as MCP servers;
- **people you invite** open your hives in their browser, read-only or with the right to change them;
- **you** decide who reaches what, from *Manage* in the page.

**What you need:** your hive reachable at a public **HTTPS** address, like `https://hive.example.com`. That
means a machine that stays on, a domain name, and a proxy that handles the certificate (Caddy or
Traefik). Setting those up is out of scope here; [step 3](#3-go-live-behind-a-proxy) shows the few lines
Hive needs.

**How it stays safe:** everything from outside is behind a sign-in, with a **passkey** (Touch ID, Face ID, a
PIN) instead of a password:

| | Who | Signs in with |
|---|---|---|
| **The page** | People you invite | Their passkey |
| **The MCP server** | claude.ai, ChatGPT, any assistant | OAuth, the standard sign-in for apps: its person signs in with their passkey once and chooses *Allow* |

No passwords, no client ids or secrets to hand out, no outside service. An assistant can never do more than its
person, and a hive not shared with you does not exist for your assistants. Details in [Safety](#safety).

Try it on your own machine first: it takes five minutes.

1. [Try it on this machine](#1-try-it-on-this-machine)
2. [Invite people and share hives](#2-invite-people-and-share-hives)
3. [Go live, behind a proxy](#3-go-live-behind-a-proxy)
4. [Connect your assistants](#4-connect-your-assistants)

Then: [Toolboxes](#toolboxes) · [Passkeys](#passkeys) · [Safety](#safety) · [When something does not work](#when-something-does-not-work).
Running Hive in Docker? [DOCKER.md](DOCKER.md#put-it-online) does steps 1 and 3 for you.

## 1. Try it on this machine

Install Hive with the `public` extra, which adds passkeys (`--reinstall` adds it to the Hive you have):

```bash
uv tool install --reinstall "hive[mcp,public] @ git+https://github.com/CyrilPeponnet/hive"
```

Give your hive a name: Hive serves only the hives listed by name, each at `/h/NAME/`. The quick start's
hive is in `~/.hive`:

```bash
hive hives add notes ~/.hive
```

Invite yourself as an admin, giving the address people will use. For a try, that address is
`http://localhost:8801`. Put your own name for `you` (letters, digits, `-` or `_`):

```bash
hive access invite you --admin --url http://localhost:8801
```

This prints a link that works once, for 15 minutes. Hive remembers the address, so later invites do not
need `--url`.

Then serve your hives from outside too. This installs the service again (as in the quick start), with
`--public`:

```bash
hive serve --install --public http://localhost:8801
```

The same process now listens in two places:

| Address | For | Signed in by |
|---|---|---|
| `http://127.0.0.1:8800/?token=…` | you, on this machine: the page as before | the token in the address |
| `http://localhost:8801` | everyone from outside: people and assistants | a passkey |

The outside address never accepts the token. It also never serves what reaches past one hive (sync,
the list of hives, restarting the server), except an admin's *New hive…* and *Clone* in *Manage*.

Open the invite link. *Save a passkey* asks your device to make one (Touch ID, Face ID, a PIN, or your
password manager):

![Save a passkey: one card with the Hive logo, a line on where the passkey is kept, and the Save a passkey button](img/outside-save-passkey.png)

Once it is saved, you are signed in and see your hive at `http://localhost:8801/h/NAME/`. The next time,
the address opens on *Sign in*: one button, and the passkey on this computer or your phone.

![Sign in: one card with the Hive logo, a line explaining passkeys, Sign in with a passkey, and whom to ask for an invite](img/outside-sign-in.png)

Signed in, the page is the one you know. Bottom left, who is signed in, and *Sign out*. The menu of your
hives (top left) lists only the hives shared with you:

![The trip hive from outside: the same page, with alex · Sign out at the bottom left](img/outside-hive-page.png)

To stop serving from outside, install it again without `--public`: `hive serve --install`. The outside
port is 8801 (`--public-port` for another).

## 2. Invite people and share hives

Open *Manage*: the cog at the bottom left of the page. It appears on this machine when the server runs
with `--public`, and from outside for admins only.

![Manage, Hives: trip open, with who has access (the family group can read and write, alex is an admin) and the assistants that reach it](img/outside-manage.png)

| Tab | What you do there |
|---|---|
| **Hives** | Each hive with who reaches it. Open one for *Who has access*: pick a person or a group and *Share*; on each row, *Can read* or *Can read and write*, and **×** to remove access. A hive that says *Only admins* is shared with no one else. Below, the assistants that reach it: open one to hold it to reading, **×** to disconnect it. *New hive…* makes a hive by its name and serves it at once; it is offered only when the server runs with `--hives-folder DIR`, where new hives go. |
| **People** | *Invite…* gives a link that works once, for 15 minutes: send it to them. Open a person for everything of theirs: their passkeys, their assistants, and the hives they reach, on their own or through a group. *Admin: can manage everything* makes them an admin, who reaches every hive. *Remove NAME…* removes them. |
| **Groups** | *New group…*, then share hives with the group instead of one person at a time. Open one to change its members. |
| **Security** | *Reset all tokens*: see [Safety](#safety). |

![Manage, People: alex open, an admin, with a passkey, two assistants, and every hive](img/outside-manage-person.png)

Each passkey says its device, where it lives (with its icon when well known), whether it is synced, the
browser that saved it, and when it was last used. *Add a passkey…* is for another device (named first:
iPhone, work laptop); *Rename* it, or *Remove* it when the device is lost.

*Invite…* asks a name, and whether they are an admin, then shows the link once. Copy it and send it. The
person's row keeps *Copy link* in this browser tab until the link expires; the server keeps no link.

![Invite: the link to send, with Copy; behind it, kim is in the list, invited](img/outside-invite.png)

Everything in *Manage* can also be done from a terminal with `hive access`:

```bash
hive access                                   # people, groups, grants, agents
hive access invite alex                       # a link for alex
hive access group eng alex sam                # the group eng is alex and sam
hive access grant trip --group eng --write    # eng reads and changes trip
hive access grant research alex               # alex reads research
hive access revoke research alex
hive access disconnect alex                   # all of alex's assistants
hive access remove alex                       # alex, their passkeys, grants and assistants
```

When someone you invited opens the link, they save a passkey and land on their hive. With a read grant,
they see everything and change nothing. With a write grant, their changes are written as them
(`human:alex`). Someone with nothing shared sees "No hive is shared with you yet: ask an admin."

Some changes in *Manage* are sensitive: making someone an admin or taking it away, a new passkey for
someone already there, removing one of someone's passkeys, removing a person, resetting all tokens. From outside, they ask for your passkey
again if you did not use it in the last 5 minutes. On this machine, they ask a plain yes.

## 3. Go live, behind a proxy

Hive serves plain HTTP on `127.0.0.1:8801`. Put a proxy in front of it that handles HTTPS for your
domain and passes the `Host` header on (both Traefik and Caddy do by default).

A passkey belongs to the address it was saved on: the one saved on `http://localhost:8801` does not work
on `https://hive.example.com`. So invite yourself again, with the real address, and save a new passkey
there:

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

The service listens on `127.0.0.1` only, so the proxy must run on this machine (a Traefik in Docker: with
host networking). A proxy elsewhere, or in a Docker network: run Hive in Docker next to it
([DOCKER.md](DOCKER.md#put-it-online)). Hive itself has no TLS.

The service is a launchd agent on macOS, which needs you logged in on the Mac, or a systemd user unit on
Linux: on a server, run `loginctl enable-linger $USER` once so it starts at boot and keeps running after you
log out.

## 4. Connect your assistants

Each hive has an address for assistants, `https://hive.example.com/h/NAME/mcp`: click **MCP** next to the hive,
in the menu of your hives, to copy it. Add it to Claude Code, claude.ai or ChatGPT, sign in once with your passkey, and choose
*Allow*. [AGENTS.md](AGENTS.md#from-anywhere) walks through each app.

## Toolboxes

A toolbox lets your assistants in the cloud use tools that run on this machine. It is an MCP server that
Hive starts on this machine with a command and talks to over stdio, the kind you add to Claude Code with
`claude mcp add NAME -- COMMAND`. **Stdio servers only:** a server reached at a URL cannot be a toolbox. Hive
offers its tools at their own address, behind the same sign-in as your hives:

```
https://hive.example.com/tools/NAME/mcp
```

Only someone at the machine can add one, and it is reached only by the people you grant it to:

```bash
hive tools add scratch --each person -- python3 examples/toolbox/scratch.py
hive access grant tools/scratch alex --write
```

`hive tools add` starts it once and lists its tools. Then connect an assistant to its address as you would to
a hive: sign in with your passkey and choose *Allow*.

**What each tool does.** Each tool *Reads* or *Changes things*, as its server says (MCP's `readOnlyHint`; a
tool that does not say changes things). You can say otherwise: click its mark in *Manage*, or
`hive tools mark scratch write_file changes`.

**Who may use what.** For each person or group you add, each tool is switched on or off. **Read only** is a
quick way to set them: it switches on every tool that reads and switches off, and holds off, the ones that change
things. A tool the server lists later is used by no one until you switch it on for someone.

| | Gives |
|---|---|
| *Manage* → Toolboxes → *Add* | the tools that read, switched on; then switch each one on or off |
| `hive access grant tools/NAME alex` | Read only: every tool that reads |
| `… --write` | every tool it has now |
| `hive access grant tools/NAME/TOOL alex` | that tool too |
| On *Allow*, or an assistant opened in *Manage* | the same switches, for that assistant alone, never more than its person |

What a person may use is what they were given and what each of their groups was given, each as it was given. An
admin can use every tool.

- **One for everyone, or one per person.** By default, one process serves everyone. With `--each person`,
  each person gets a process of their own, in a folder of their own, with `HIVE_PERSON` set to their name.
  All of one person's assistants share it: a draft started in ChatGPT can be finished in Claude Code. No one
  else sees it.
- **Its folder.** A toolbox runs in `access/toolboxes/NAME/`, in `shared/` or in the person's folder, never in
  the folder Hive was started from. Each call is recorded in `calls.log` there: when, who, which tool, and
  whether it worked.
- **Started when needed.** It starts at the first call, and starts again if it stopped. A call that takes
  more than two minutes is given up; the others go on.

`examples/toolbox/scratch.py` is one to try: a folder of files per person, which assistants can list and read
(*Read only*), and write, and nothing outside it.

**A toolbox does what its server can do, as you, on this machine.** Grant it only to people you would let run
that command. A server that acts as your account (your mail, your sessions) is for you alone: add it, and
grant it to no one. What a server says of its tools is its word: check what *Reads* before you grant it.

In *Manage*, the **Toolboxes** tab shows each toolbox: how it runs, its tools with what each does and who uses
it, who can use it (open one to switch their tools), and their assistants. If it does not start, it says why:
the last line the server wrote. Each person and each group shows what they may use of it. *Add a toolbox…* and *Edit…* (its command, how it runs) are only on the
page on this machine: from outside, no one can choose a command for it to run. From outside, the menu of your
hives lists the toolboxes you can use, each with **MCP** to copy its address.

`hive tools` lists them, `hive tools add` with the same name changes one, and `hive tools remove NAME` removes
one, and who could use it no longer can. A demo has none.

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
- **Several devices, a lost device.** One person can have several passkeys. An admin opens the person in
  *Manage*, *Add a passkey…*, names the device, and opens the link on it (or `hive access invite NAME
  --device iPhone`). A device lost: in *Manage*, open the person and *Remove* that passkey (or `hive access forget NAME`, then `hive access forget NAME N`). They are signed out
  everywhere and sign in again with the passkeys they still have; their assistants stay connected. To remove
  someone's access entirely, remove the person.
- **Signed in for 12 hours.** After that, the page asks for the passkey again. *Sign out* is at the
  bottom left.

## Safety

- **What is exposed.** Only the outside port, behind your proxy. It serves each hive to the people and
  assistants it is shared with, plus the sign-in pages. The page on this machine and its token never leave
  `127.0.0.1`.
- **The secret.** Hive signs every session, invite and assistant token with one key, `access/key`, beside
  `hives.yaml` (or `$HIVE_ACCESS_KEY`). The `access/` folder also holds `access.sqlite`: people, the public
  half of their passkeys, groups, grants and assistants. Hive refuses to run if others can read them. Back
  up `access/` with your hives. Losing it means inviting people again. Nothing in a hive is lost.
- **Reset all tokens.** If you think a token or the key leaked, use *Manage* → *Security* →
  *Reset…* (type "reset"), or `hive access rotate`. Hive makes a new key: every assistant must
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
- **Toolboxes** run commands on this machine for the people you grant them to: see [Toolboxes](#toolboxes).
  A token for a hive does not open a toolbox, nor the other way around.
- **Signing out** ends that session at once, even in a copy of its cookie. A session lasts 12 hours.
- **Sensitive changes** ask for the passkey again when it was not used in the last 5 minutes: making or
  unmaking an admin, a new passkey for someone already there (whoever opens that link signs in as them),
  removing one of someone's passkeys, removing a person, resetting all tokens.
- **Limits.** A request from outside carries 1 MB at most. The page from outside runs only Hive's own
  scripts, and cannot be shown inside another site.

## When something does not work

| You see | Why, and what to do |
|---|---|
| Nothing answers on port 8801 | The invite only makes a link. The server must run too: `hive serve --install --public URL`. |
| "--public needs the extra: pip install 'hive[public]'" | Install again with `[mcp,public]`, as in step 1 (`uv tool install --reinstall`). |
| No hive at `/h/NAME/`, nothing in *Manage* → *Hives* | Only listed hives are served: `hive hives add NAME PATH`. |
| Links from the page lead nowhere | The URL given to `--public` and `--public-port` disagree (8081 instead of 8801?). Use the same port in both, or the proxy's address. |
| "this invite is not valid, or was used" | An invite works once, for 15 minutes: invite again. |
| "this passkey is not known here" | The person was removed, or the passkey was saved for another Hive: ask for an invite. |
| The browser does not offer the passkey | The passkey was saved on another address (localhost or the real one), or in another password manager. See [Passkeys](#passkeys). |
| Adding a connector fails: "does not send people back to HOST" | The app returns to an address Hive does not know: `hive access allow-redirect HOST`. |
| *Manage* is missing | On this machine, the server must run with `--public`. From outside, only admins see it. |
| *New hive…* is missing | Start the server with `--hives-folder DIR`. |
