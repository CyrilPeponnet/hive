# Hive in Docker

Nothing to install but Docker. Your hives live in one Docker volume, and the `hive` command on your machine
runs inside the container.

- [Start it](#start-it)
- [The `hive` command](#the-hive-command)
- [Your assistants](#your-assistants)
- [Your data](#your-data)
- [Put it online](#put-it-online)

## Start it

```bash
docker run -d --name hive --restart unless-stopped \
  -p 127.0.0.1:8800:8800 -v hive-data:/data ghcr.io/cyrilpeponnet/hive
```

The first start makes a hive called `notes` (`-e HIVE_NAME=…` for another name, at the first start only;
its folder stays `/data/hives/notes`). The page is on port 8800, reachable from this machine only. Keep
8800 on your side: `hive open` opens that port. The container's log prints its own address and a warning
about the network: that is expected, open the page with `hive open`.

## The `hive` command

One small script gives you `hive` on your machine. It runs each command in the container, so almost
everything in the docs works as written (below, what differs). Put it in a folder on your `PATH`
(`~/.local/bin` here; not on your `PATH`? `uv tool update-shell`, or add it to your shell's profile). It is
the same name an installed Hive uses: have one or the other.

```bash
curl -fsSL https://raw.githubusercontent.com/CyrilPeponnet/hive/main/docker/hive --create-dirs -o ~/.local/bin/hive
chmod +x ~/.local/bin/hive
```

Then:

```bash
hive open                                      # the page, in your browser
hive add "Gion is busiest 5-7pm" kyoto/ --source japan-guide.com
hive                                           # where we are
```

Your changes are signed with your git name, as with an installed Hive. The script only needs Docker; read
it first if you like, it is twenty lines ([docker/hive](../docker/hive)).

**What differs.** Hive runs in the container, so it sees the container's files, not yours:

- A note that cites a file of your code (`--source src/pricing.py:14`), or `hive use` in a project folder,
  needs Hive installed on your machine (the other choice in the [Quick start](../README.md#quick-start)).
- Paths are the container's: write `/data/...`, not `~/...` (your shell turns `~` into your own folder).
- Another hive: `hive --hive NAME …` each time; `hive hives switch` does not change the container's hive.
- The container already runs the server: no `hive serve`.

## Your assistants

Your assistants use the same command:

```bash
claude mcp add --scope user hive -- hive mcp
```

Each assistant starts `hive mcp` in the container and talks to it directly. Other apps:
[AGENTS.md](AGENTS.md#on-this-machine). Desktop apps need the script's full path,
`~/.local/bin/hive` written out (`/Users/you/.local/bin/hive`).

## Your data

Everything that lasts is in the volume, `/data`:

| In `/data` | What |
|---|---|
| `hives/` | Your hives, one folder each: plain markdown in git |
| `config/` | The list of hives, the page's token, `access/` once Hive is online, `github/` once a GitHub App is set up |
| `cache/` | An index, rebuilt when lost |
| `home/` | The container's home: an SSH key or git settings for syncing, if you add some ([GITHUB.md](GITHUB.md)) |

**Back it up**, for example to a file in the current folder:

```bash
docker run --rm -v hive-data:/data -v "$PWD":/out alpine tar czf /out/hive-backup.tgz -C /data .
```

**Its log** goes to stderr only, never to a file: `docker compose logs hive` shows it. Each tool an assistant calls,
and errors. Set `HIVE_LOG` to log more, or change it while it runs: `hive log access=info`
([`hive log`](REFERENCE.md#hive-log-partlevel---reset)).

**Update** to the latest image; the volume stays:

```bash
docker pull ghcr.io/cyrilpeponnet/hive
docker rm -f hive        # then the same docker run as above
```

## A demo, for anyone

`HIVE_DEMO=1` with `HIVE_PUBLIC_URL` serves Hive to try, with no account: each visitor gets a hive of their own, with
two examples in it, a house move and a team's sign-in tokens, and can connect ChatGPT or Claude to it. After the
example's review, *Now try it yourself* has them make one in three steps. Nothing is kept: a restart erases every demo, so use a
container of its own, never the one with your notes.

It fits [Render](https://render.com)'s free plan: New, Blueprint, this repository; `render.yaml` has the rest, and
Render gives the https address. That plan sleeps after 15 minutes without a request, which also erases the demos; an open
page asks every five minutes, and the next visitor waits about a minute for it to wake.

What a visitor can do is bounded: 4 hives, the two examples included, 200 notes and 5 MB each, no sync with GitHub, and only what they made. At most
100 demos run at once, 10 started from one address in ten minutes; when full, the one left quiet the longest, for at least 30 minutes, makes room.

## Put it online

To reach your hives from anywhere (your phone, claude.ai, ChatGPT, other people), run the same image
behind a proxy that handles HTTPS. [docker/compose.yaml](../docker/compose.yaml) does it with a Traefik
you already run: on a Docker network named `proxy`, with an entrypoint `websecure` and a certificate
resolver `letsencrypt` (change those names to yours). Setting up Traefik itself is out of scope here.

1. Copy it, and set your address and your name:

   ```yaml
   environment:
     HIVE_PUBLIC_URL: https://hive.example.com
     HIVE_ADMIN: you
   ```

2. Start it, and read your invite:

   ```bash
   docker compose up -d
   docker compose logs hive        # your invite link: open it within 15 minutes
   ```

3. Open the link and save a passkey. You are in.

   No invite in the logs (you had an admin already, or the link expired)? Make one:
   `hive access invite you --admin --url https://hive.example.com`. Put your own name for `you` (letters,
   digits, `-` or `_`).

The container is named `hive` there too, so the `hive` command keeps working. Coming from the
`docker run` above? Remove that container first (`docker rm -f hive`), and keep your hives: in the compose
file, replace the `volumes:` block at the end with the volume you have:

```yaml
volumes:
  hive-data:
    external: true
    name: hive-data
```

| Port | For |
|---|---|
| 8801 | Everyone from outside, through the proxy: people sign in with a passkey, assistants with OAuth |
| 8800 | You, on this machine only, with the page's token (`hive open`) |

The rest, inviting people, sharing hives, the proxy and safety, is in [OUTSIDE.md](OUTSIDE.md). To sync your
hives with GitHub from the container, see [GITHUB.md](GITHUB.md#in-a-container).

[Toolboxes](OUTSIDE.md#toolboxes) run inside the container. The image has Python and git, but no Node or uv, so a
server started with `npx` or `uvx` needs an image built on this one that adds them.

Without a proxy, for a quick try:

```bash
docker rm -f hive                  # the one from Start it, if it runs
docker run -d --name hive -e HIVE_PUBLIC_URL=http://localhost:8801 -e HIVE_ADMIN=you \
  -p 127.0.0.1:8801:8801 -p 127.0.0.1:8800:8800 -v hive-data:/data ghcr.io/cyrilpeponnet/hive
docker logs hive                   # your invite link
```
