# Connect your assistants

Your assistants use Hive through MCP, the standard way AI apps plug into tools. Once connected, they read your
hive, add what they find, and close to-dos, signed with their own name, so you always know who wrote what.

There are two ways to connect, and you can use both:

| | [On this machine](#on-this-machine) | [From anywhere](#from-anywhere) |
|---|---|---|
| **For** | Claude Code, Claude Desktop, Cursor… running where Hive is | claude.ai, ChatGPT, an assistant on another machine |
| **Setup** | One command | Hive online at an HTTPS address first ([OUTSIDE.md](OUTSIDE.md)), then one address |
| **Sign-in** | None: it is your machine | OAuth with your passkey, once per assistant |

## On this machine

The assistant starts `hive mcp` itself and talks to it directly. No server, no port, nothing to sign in.

**Claude Code**

```bash
claude mcp add --scope user hive -- hive mcp
```

That's it. Start Claude Code and ask *"What's in my hive?"*.

**Claude Desktop**: in *Settings → Developer → Edit Config*, add Hive to `claude_desktop_config.json`, then
restart the app:

```json
{
  "mcpServers": {
    "hive": {"command": "/full/path/to/hive", "args": ["mcp"]}
  }
}
```

Use the full path that `which hive` prints: desktop apps don't see your shell's `PATH`.

**Any other MCP client** (Cursor, Windsurf, VS Code, Codex…): add a *stdio* server whose command is
`hive mcp`.

**pi**: add Hive to `~/.pi/agent/mcp.json` with `"exposure": "direct"`. Without that line pi hides Hive's
tools behind one code tool, and a model seldom looks inside:

```json
{
  "mcpServers": {
    "hive": {"command": "hive", "args": ["mcp"], "exposure": "direct"}
  }
}
```

**An assistant that does not look in the hive?** Some clients (pi among them) never pass on what Hive tells
an assistant when it connects. One sentence in the project's `AGENTS.md` or `CLAUDE.md` does it: *"Earlier
sessions left notes in the project's hive: look there, with the hive tools, for what bears on a change before
you make it."* In a test of 48 runs, that sentence took the share of runs that opened the hive from half to
all.

**Hive in Docker?** Same commands. The [`hive` command for Docker](DOCKER.md#the-hive-command) runs `hive
mcp` in the container for your assistant.

**Several hives?** List each by name (`hive hives add research ~/notes/research`), then give each its own
server: `claude mcp add --scope user research -- hive --hive research mcp`. An assistant can always *read* your
other listed hives; it writes to the one it is connected to.

## From anywhere

claude.ai and ChatGPT run in the cloud, not on your machine: they can only reach a hive that is online, at a
public HTTPS address. [Put Hive online](OUTSIDE.md) first. The MCP server is then protected by OAuth: each
assistant is allowed once, by its person, signed in with their passkey.

Assistants then have one address, for every hive you reach and every toolbox you may use:

```
https://hive.example.com/mcp
```

You don't have to type it: on the page, click the assistant button at the bottom left, beside the cog. *Connect
an assistant* has the address and the commands, each with *Copy*, and what it reaches: your hives and toolboxes.

![Connect an assistant: the commands and the address, each with Copy, the hives it reaches, then what your assistant reads first](img/outside-local-addresses.png)

**Claude Code**

```bash
claude mcp add --transport http --scope user hive https://hive.example.com/mcp
```

Already added `hive` on this machine (`hive mcp`)? Give this one another name: `… --scope user hive-online https://…`.

Then type `/mcp` in Claude Code and choose *Authenticate*.

**claude.ai, ChatGPT and other chat apps**: add a *custom connector* (some call it an MCP server) and
paste the address. There is no client id or secret to fill in.

**Then, the first time, you allow it.** A page opens: sign in with your passkey, read what the assistant
asks for, and choose *Allow*.

![Allow this assistant?: the assistant's name, each hive with None, Read or Read & write, and where it returns, with Allow and Deny](img/outside-allow.png)

- What this assistant may do, never more than you: for each hive you reach, *None*, *Read*, or *Read & write*
  where you may; for each toolbox, its tools, each on or off (with *Read only* when some change things).
  *Read* stays so: if you may change that hive later, the assistant still only reads it until you say otherwise
  in *Manage*.
- *Returns to* is where the assistant is waiting. Allow it only if you started the connection there.

The assistant is connected. It renews its own access, and stays connected as long as it is used at least once
every 30 days.

### What an assistant may do

What its person may do, or less, checked on every call:

- A hive that is not shared with you does not exist for your assistant.
- With a read-only share, the tools that write are refused.
- An assistant limited on the *Allow* page, or later by an admin in *Manage* (open the assistant), keeps that limit:
  some hives, some read only, some tools of a toolbox. Disconnected and connected again, it is asked again.
- **It names the hive it writes to.** There is no default: `hive=` on the tool, or a note named with its hive
  (`trip:[a1b2]`), or only its id (`a1b2`) when one hive alone has it. When it may change only one hive, that one.
  `hive_context` lists the hives it reaches with what each is for and, with more than one, says how to use Hive once,
  then each hive's part (*In trip:*), all within one budget. A hive shared with you later is there at its next call.
- **An assistant whose app kept an older list of tools** is told so: a renamed parameter is taken by its new name,
  one that no longer exists is left out, and the answer says both, with how to list the tools again.
- A toolbox's tools are named after it: `files_write_file`.
- For one hive only, an assistant can use `https://hive.example.com/h/NAME/mcp`.
- What it writes is signed as the assistant, for you (`claude-ai/1.0@alex`), and shows as *New from* that
  assistant until a person keeps it.

### See and disconnect your assistants

From outside, *Connect an assistant* (the assistant button at the bottom left) lists *Your assistants*, each
with *Disconnect*. An admin sees every assistant
in *Manage*, under its person and under each hive it reaches.

![From outside, Connect an assistant: what it reaches, then Your assistants with Disconnect](img/outside-your-agents.png)

## What it reads first

*Connect an assistant* ends with *What your assistant reads first*: the size of the text a new assistant gets when
it starts (`hive_context`, as `hive context` prints it), with *Copy*, and *Show the text* to read it word for word.
After a review, *See what it reads first* shows what the review changed in it first.

## When something does not work

| You see | What to do |
|---|---|
| `hive: command not found` in Claude Desktop | Use the full path from `which hive` in the config. |
| The assistant sees no hive | Run `hive init` first, or point it at one: `hive --hive NAME mcp`. |
| The sign-in page never opens | In Claude Code, type `/mcp` and choose *Authenticate*. |
| Adding the connector fails: "does not send people back to HOST" | The app returns to an address Hive does not know: `hive access allow-redirect HOST` (see [Safety](OUTSIDE.md#safety)). |
| After an update of Hive, the assistant does not see what is new, or a call is refused before it reaches Hive | Its app kept the old list of tools; signing in again may not renew it. In ChatGPT, open the connector in *Settings* and choose *Refresh*, then start a new conversation. No *Refresh*? Remove the connector and add it again. |
| "which hive? hive= one of: …" | It reaches several hives and named none: tell it which, and say what each is for (*Manage* → *What it is for*, or `hive about`). |
| The assistant may read but not write | Your share of that hive is read-only: ask an admin for *Read & write*. |
