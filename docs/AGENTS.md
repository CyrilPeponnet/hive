# Connect your agents

Your agents use Hive through MCP, the standard way AI apps plug into tools. Once connected, they read your
hive, add what they find, and close to-dos, signed with their own name, so you always know who wrote what.

There are two ways to connect, and you can use both:

| | [On this machine](#on-this-machine) | [From anywhere](#from-anywhere) |
|---|---|---|
| **For** | Claude Code, Claude Desktop, Cursor… running where Hive is | claude.ai, ChatGPT, an agent on another machine |
| **Setup** | One command | Hive online at an HTTPS address first ([OUTSIDE.md](OUTSIDE.md)), then one address |
| **Sign-in** | None: it is your machine | OAuth with your passkey, once per agent |

## On this machine

The agent starts `hive mcp` itself and talks to it directly. No server, no port, nothing to sign in.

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

**Hive in Docker?** Same commands. The [`hive` command for Docker](DOCKER.md#the-hive-command) runs `hive
mcp` in the container for your agent.

**Several hives?** List each by name (`hive hives add research ~/notes/research`), then give each its own
server: `claude mcp add --scope user research -- hive --hive research mcp`. An agent can always *read* your
other listed hives; it writes to the one it is connected to.

## From anywhere

claude.ai and ChatGPT run in the cloud, not on your machine: they can only reach a hive that is online, at a
public HTTPS address. [Put Hive online](OUTSIDE.md) first. The MCP server is then protected by OAuth: each
agent is allowed once, by its person, signed in with their passkey.

Each hive then has an address for agents:

```
https://hive.example.com/h/NAME/mcp
```

You don't have to type it: on the page, the menu of your hives (top left) lists each one under
*From outside*, with *Copy*.

![The menu of your hives on this machine: each hive, then From outside with each one's address and Copy](img/outside-local-addresses.png)

**Claude Code**

```bash
claude mcp add --transport http trip https://hive.example.com/h/trip/mcp
```

Then type `/mcp` in Claude Code and choose *Authenticate*.

**claude.ai, ChatGPT and other chat apps**: add a *custom connector* (some call it an MCP server) and
paste the address. There is no client id or secret to fill in.

**Then, the first time, you allow it.** A page opens: sign in with your passkey, read what the agent
asks for, and choose *Allow*.

![Allow this agent?: the agent's name, the hive, what it can do, and where it returns, with Allow and Deny](img/outside-allow.png)

- *It can* is what you may do on that hive: *read*, or *read and write*.
- *Returns to* is where the agent is waiting. Allow it only if you started the connection there.

The agent is connected. It renews its own access, and stays connected as long as it is used at least once
every 30 days.

### What an agent may do

Exactly what its person may do, checked on every call:

- A hive that is not shared with you does not exist for your agent.
- With a read-only share, the tools that write are refused.
- What it writes is signed as the agent, for you (`claude-ai/1.0@alex`), and shows as *New from* that
  agent until a person keeps it.

### See and disconnect your agents

From outside, the menu of your hives has *Your agents*, each with *Disconnect*. An admin sees every agent
in *Manage*.

![From outside, the menu of your hives: the hives, their addresses for agents, and Your agents with Disconnect](img/outside-your-agents.png)

## When something does not work

| You see | What to do |
|---|---|
| `hive: command not found` in Claude Desktop | Use the full path from `which hive` in the config. |
| The agent sees no hive | Run `hive init` first, or point it at one: `hive --hive NAME mcp`. |
| The sign-in page never opens | In Claude Code, type `/mcp` and choose *Authenticate*. |
| Adding the connector fails: "does not send people back to HOST" | The app returns to an address Hive does not know: `hive access allow-redirect HOST` (see [Safety](OUTSIDE.md#safety)). |
| The agent may read but not write | Your share of that hive is read-only: ask an admin for *Read and write*. |
