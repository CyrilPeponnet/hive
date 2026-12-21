# Manage: who can use what

*Manage* is where an admin decides who reaches which hive and which tools, and what each assistant may do.
Open it with the cog at the bottom left of the page. It is there on this machine when Hive is served from
outside (`hive serve --public`, see [OUTSIDE.md](OUTSIDE.md)), and from outside for admins only.

Everything here can also be done from a terminal: see [From a terminal](#from-a-terminal).

## In one minute

| Who | Gets |
|---|---|
| **A person** | Signs in with a passkey. Reaches the hives shared with them, *Read* or *Read & write*, and the tools given to them. |
| **A group** | A name for several people: share a hive or a toolbox with it once, and each member gets it. |
| **An admin** | Reaches every hive, uses every tool, and manages everything here. |
| **An assistant** | Connected by a person, at one address for everything (`https://hive.example.com/mcp`). It gets what its person has, or less: never more. |

A person gets the most of what was given to them and to each of their groups. Every call is checked against
this as it is now: a change here applies at the assistant's next call, and connected assistants are told to
list their tools again within a few seconds.

## Hives

![Manage, Hives: trip open. 1, New hive. 2, What it is for. 3, Who has access: the family group can read and write, alex is an admin. 4, the assistants that reach it](img/manage-hives.png)

1. **New hive** asks a name and what the hive is for, makes it, and serves it at once. New hives go in
   `~/hives` on the server (`--hives-folder DIR` for another folder): from outside, no one ever types a folder
   of the server. On this machine, the button is *Add a hive* when there is no such folder: a name and its
   folder, made a hive if it is not one yet.
2. **What it is for.** One or two sentences: what goes in this hive, and what does not. Assistants read it to
   pick the right hive, so say it plainly: *Our trip to Japan in April: where, when, the bookings. Not work.*
3. **Who has access.** Pick a person or a group, *Read* or *Read & write*, then *Share*. Each row
   can be changed in place, or removed with **×**. *Only admins* means it is shared with no one else.
4. **Assistants** that reach this hive. Open one to set what it gets of this hive; **×** disconnects it.

Someone who can read sees everything and changes nothing. Someone who can write has their changes signed with
their name (`human:sam`).

## People

![Manage, People: sam open. 1, Invite. 2, the hives sam reaches, on their own or through the family group. 3, the toolboxes. 4, Admin](img/manage-people.png)

1. **Invite** asks a name, and whether they are an admin, then shows a link that works once, for 15 minutes.
   Copy it and send it. This browser tab keeps *Copy link* on their row until it expires; the server keeps no
   link.
2. **Hives** they reach: shared with them (change it here), or through a group (*through family*).
3. **Toolboxes** they may use, and how much of each.
4. **Admin: can manage everything.** An admin reaches every hive and uses every tool.

A person also shows their **passkeys** (*Add a passkey* for another device, *Rename*, *Remove* for a lost one)
and their **assistants**. *Remove NAME* removes them, their passkeys, what was shared with them and their
assistants.

![Invite: the link to send, with Copy; behind it, kim is in the list, invited](img/outside-invite.png)

The changes that matter most ask for your passkey again, from outside, if you have not used it in the last 5
minutes: making someone an admin or not, a new passkey for someone, removing a passkey or a person, and
resetting all tokens. On this machine they ask a plain yes.

## Groups

![Manage, Groups: family open. 1, its members. 2, the hives it reaches. 3, the toolboxes it may use](img/manage-groups.png)

1. **Members.** Add or remove people.
2. **Hives** shared with the group, each *Read* or *Read & write*.
3. **Toolboxes** the group may use.

*New group* makes one. Share a hive with the group from the hive, in the *Hives* tab.

## Toolboxes

A toolbox lets assistants use tools that run on this machine, from anywhere. It is an **MCP server that Hive
starts here with a command** and talks to over stdio: the kind you add to Claude Code with `claude mcp add NAME --
COMMAND`. A server reached at a URL cannot be a toolbox. Its tools are offered at the same address as your hives,
each named after its toolbox: `files_write_file` for `write_file` in `files`.

### Add one

Only someone at this machine can add a toolbox: from outside, no one can choose a command for the server to run,
and *Toolboxes* says where one is added. In *Manage* on this machine, *Toolboxes* → *Add a toolbox*:

![Add a toolbox: a name, 1, the command that starts it, 2, how it runs: Shared or Isolated](img/manage-add-toolbox.png)

1. **The command that starts it**, as you would type it.
2. **How it runs:**
   - **Shared**: one server for everyone it is given to. For a server that only looks things up, or acts as
     one account.
   - **Isolated**: one server per person, in a folder of their own, with `HIVE_PERSON` set to their name. All of
     one person's assistants share it (a draft started in ChatGPT can be finished in Claude Code); no one else
     sees it.

Hive starts it once to list its tools. If it does not start, the card says why: the last line the server wrote.
*Edit* changes the command or how it runs; *Remove NAME* removes it, and who could use it no longer can.

### Who can use which tool

![Manage, Toolboxes: files open. 1, how it runs. 2, its tools, each with what it does and who uses it. 3, who can use it: the family group, 2 of 3 tools, read only; sam, 1 of 3; alex, an admin, every tool](img/manage-toolbox.png)

1. **How it runs**: shared, or isolated with one server per person.
2. **Its tools.** Each one *Reads* (an eye) or *Changes things* (a pencil), as its server says, with what it
   does and who uses it. A tool whose server says nothing is counted as changing things.
3. **Who can use it.** Add a person or a group: they get the tools that read. Open a row to switch each tool on
   or off.

![The family group opened: 1, Read only, on: 2 of 3 tools on. 2, each tool with its switch](img/manage-toolbox-grant.png)

1. **Read only** switches on every tool that reads, and holds off the ones that change things.
2. **Each tool** on or off, for that person or group.

A tool the server lists later is used by no one until you switch it on for someone. *Read only* trusts what the
server says of its tools: for one that says nothing, or says wrong, leave it off and switch on the tools you want
one by one.

**A toolbox does what its server can do, as you, on this machine.** Give it only to people you would let run
that command. A server that acts as your own account (your mail, your calendar) is for you alone: add it, and
give it to no one.

Where it runs: in `access/toolboxes/NAME/`, beside the list of hives, in `shared/` or in each person's folder;
never in the folder Hive was started from. Each call is logged: when, who, which tool, and whether it worked
([`hive log`](REFERENCE.md#hive-log-partlevel---reset)). It starts at the first call and again if it stopped; a call
that takes more than two minutes is given up.

## Assistants

A person connects an assistant once, at the one address, signed in with their passkey. On the *Allow* page they
choose what it gets:

![Allow this assistant?: 1, each hive with None, Read or Read & write. 2, the toolbox's tools, with Read only](img/outside-allow.png)

1. **Each hive**: *None*, *Read*, or *Read & write* where the person may write.
2. **Each toolbox**: its tools, each on or off, with *Read only*.

An admin sees every assistant in *Manage*: under its person, and under each hive and toolbox it reaches. Open one
for the same choices:

![An assistant opened in Manage: 1, each hive, None, Read or Read & write. 2, the toolbox's tools, each with its switch](img/manage-assistant.png)

1. **Hives.** *Read* stays so: when its person may write that hive later, the assistant still only reads it
   until someone chooses *Read & write* here.
2. **Toolboxes.** The same switches as for a person.

Opened under a hive or a toolbox, an assistant shows only that hive or toolbox. **×** disconnects it; it can
connect again, and is asked again.

What an assistant never gets: more than its person; a hive not shared with its person; the tools that write in a
hive it may only read. A hive shared with its person after it connected reaches it at its next call. More on connecting each app: [AGENTS.md](AGENTS.md#from-anywhere).

## Logs

What this server logged lately, the newest first: each tool an assistant calls, sign-ins, and what went wrong. Pick
one part, or only warnings and errors. The page keeps up as lines come. It shows the last 2,000 lines, kept until the
server restarts; all of them are where the server's output goes (`docker compose logs hive`).

*What is logged* sets each part's level, from *Debug* to *Off*, at once and with no restart, as
[`hive log`](REFERENCE.md#hive-log-partlevel---reset) does. *Reset* goes back to how the server started (`HIVE_LOG`).
A demo has no Logs: its lines are every guest's.

## Security

![Reset all tokens: type reset to confirm](img/outside-reset.png)

*Reset all tokens* is for when a token, an invite link or the server's key may have leaked. Every assistant is
disconnected, everyone is signed out, and invites not used yet stop working. People, their passkeys and what is
shared with them stay. More in [Safety](OUTSIDE.md#safety).

## From a terminal

Everything in *Manage* can be done with `hive access` and `hive tools`, on the server:

| To | Run |
|---|---|
| See people, groups, what is shared, assistants | `hive access` |
| Invite someone (an admin) | `hive access invite sam` (`--admin`) |
| Make a group | `hive access group family sam kim` |
| Share a hive | `hive access grant trip sam` (`--write` to change it; `--group family` for a group) |
| Take it back | `hive access revoke trip sam` |
| Say what a hive is for | `hive --hive trip about Our trip to Japan in April. Not work.` |
| Add a toolbox | `hive tools add files --isolated -- npx -y @modelcontextprotocol/server-filesystem .` |
| List the toolboxes and their tools | `hive tools` |
| Give the tools that read | `hive access grant tools/files sam` |
| Give every tool | `hive access grant tools/files sam --write` |
| Give one more tool | `hive access grant tools/files/write_file sam` |
| Remove a toolbox | `hive tools remove files` |
| Disconnect someone's assistants | `hive access disconnect sam` (or one: `hive access disconnect sam ChatGPT`) |
| Remove someone | `hive access remove sam` |
| See or change what is logged | `hive log` (`hive log sync=debug`, `hive log --reset`) |
| Reset all tokens | `hive access rotate` |

Every command is in [REFERENCE.md](REFERENCE.md#hive-access-invite--remove--group--grant--revoke--disconnect--forget--rename--allow-redirect--rotate).
