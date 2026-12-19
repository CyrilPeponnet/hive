# Sync with GitHub, as a GitHub App

`hive sync` and the page's *Sync* push and pull through git, with whatever this machine already has: an
SSH key, a token your keychain keeps. That keeps working as it is.

A GitHub App is another way, for a server or a container where you would rather not leave a key that
can do everything you can. The App may only read and write the contents of the repositories you pick.
For git, Hive asks GitHub for a token for one repository at a time; it lasts an hour and is never
written in a hive. (To list the repositories, it asks for a read-only one.)

Hive never creates, renames or deletes a repository: you make the repository on GitHub, Hive pushes and
pulls.

One hive on a server? A deploy key is simpler and as tight: [below](#or-a-deploy-key-for-one-hive).

## 1. Make the App, once

It works the same for your own account and for an organization: make it where the repositories are.

1. On GitHub, open **Settings → Developer settings → GitHub Apps → New GitHub App**: your settings for your
   account, the organization's settings for an organization.
2. Give it a name (`my-hive`) and a homepage (any address: your hive's, or this project's).
3. Untick **Webhook → Active**: Hive needs no events.
4. Under **Repository permissions**, set **Contents** to **Read and write**. Leave everything else at
   *No access* (*Metadata: Read-only* is set for you; GitHub requires it).
5. **Where can this GitHub App be installed?** *Only on this account*.
6. **Create GitHub App**. Note the **App ID** at the top of its page, then **Generate a private key**:
   your browser downloads a `.pem` file.
7. **Install App** (left of the App's page), on your account or the organization, with **Only select
   repositories**: tick the hives' repositories. Another one later: the App's **Configure** page,
   *Repository access*.

## 2. Tell Hive

```bash
hive github setup --app-id 123456 --key ~/Downloads/my-hive.2026-12-13.private-key.pem
hive github            # the App, and where it is installed
hive github repos      # every repository it reaches
```

`setup` checks the key with GitHub, then keeps both in `github/` beside `hives.yaml`, readable by you only.
You can delete the downloaded file.

In a container, give them as `HIVE_GITHUB_APP_ID` and `HIVE_GITHUB_APP_KEY`, the path of the key file,
from a secret (below).

## 3. Share a hive, or clone one

For a hive that is not shared yet, make an **empty** repository on GitHub (no README, no licence), add it
to the App, then share the hive (your current one, or `--hive NAME`):

```bash
hive --hive trip github share you/trip-notes
```

It adds `https://github.com/you/trip-notes.git` as `origin` and pushes the hive there. From then on
`hive sync`, or *Sync* on the page, uses the App for it. While `hive serve` runs, it syncs every 5 minutes and a
few seconds after each change made here (`hive --hive trip sync --every 1h`, or `off`, to change that).

A hive someone already shares, on another machine:

```bash
hive github clone you/trip-notes ~/notes/trip --name trip
```

It clones it, lists it as `trip` (`hive --hive trip …`), and syncs through the App, every 5 minutes and after
each change while `hive serve` runs.

On the page:

- **Share a hive:** *Add a git remote to share it*, at the bottom of the side panel, lists your empty GitHub
  repositories: pick one, then *Share*. Or type any git address. From outside, an admin has it too.

  ![Add a git remote to share it, open: the empty GitHub repositories alex/family-hive and alex/notes, alex/notes picked and its address filled in](img/github-share.png)

- **Clone a hive:** *Manage* (the cog) lists, under *On GitHub*, the hives on GitHub that are not here yet:
  *Clone*, give it a name, and it is served at once. *Manage* is there when Hive is online
  ([OUTSIDE.md](OUTSIDE.md)) with a folder for new hives (`--hives-folder`; the online container has one).
  Otherwise: `hive github clone`.

  ![Manage, On GitHub: acme/team-hive and alex/garden, each with Clone](img/github-manage.png)

A repository can hold just the hive, or the hive in one of its folders.

## How git gets its token

When the App reaches the repository, the hive's own git config (not yours) names Hive as the only
credential helper for github.com: `git config --get-all credential.https://github.com.helper`. git asks it
at each fetch and push, and Hive asks GitHub for a token for that repository, with *Contents: write* and
nothing else. Every other remote, SSH addresses and other hosts, uses what this machine has.

## Safety

- **A wrong repository.** A hive is pushed only to an empty repository, or to one that holds this hive
  already. A repository with anything else in it is refused, and left as it was.
- **A leaked key.** It reaches the contents of the repositories you ticked, nothing else: no settings, no
  other repository, no deleting one. On the App's page, delete the key (*Private keys*) and generate
  another, then `hive github setup` again. git keeps the history of what was pushed.
- **Fewer repositories.** Untick one in the App's *Repository access*: tokens for it stop at once.

## In a container

```yaml
services:
  hive:
    environment:
      HIVE_GITHUB_APP_ID: "123456"
      HIVE_GITHUB_APP_KEY: /run/secrets/github-app
    secrets: [github-app]

secrets:
  github-app:
    file: ./my-hive.private-key.pem
```

Apply it with `docker compose up -d` (a container started with `docker run`: remove it and start it again
with these `-e`, and the key mounted with `-v`). The key file must be readable by the container's user
(uid 1000). Then, with the [`hive` command for Docker](DOCKER.md#the-hive-command):
`hive github share you/notes`.

## Or a deploy key, for one hive

A deploy key is an SSH key one repository accepts, for that repository only. Hive needs nothing for it:
git uses it as any SSH key.

| | Deploy key | GitHub App |
|---|---|---|
| A leaked secret reaches | that one repository, until you delete the key | the repositories you ticked, until you delete the key |
| What git uses | the key itself, which never expires | a token for one repository, for an hour |
| Several hives | one key each: GitHub takes a key for one repository only | one key, more repositories ticked |
| Tied to a person | no | no |
| `hive github repos`, `clone` by name | no | yes |

For one hive, make a key and give it to the repository:

```bash
ssh-keygen -t ed25519 -N "" -C hive-notes -f ~/.ssh/hive-notes
```

On GitHub: the repository's **Settings → Deploy keys → Add deploy key**, paste `~/.ssh/hive-notes.pub`,
tick **Allow write access**. Then name the key for that repository in `~/.ssh/config`:

```
Host github-notes
  HostName github.com
  User git
  IdentityFile ~/.ssh/hive-notes
  IdentitiesOnly yes
```

and share the hive through `git@github-notes:you/notes.git` (*Add a git remote to share it*, or
`git remote add origin` then `hive sync`). Another hive: another key, another `Host`.

In the container, its home is `/data/home`: make the key there, as its own user, so the key never leaves the
volume, and add GitHub's host key, checked against the fingerprints GitHub publishes (*GitHub's SSH key
fingerprints* in GitHub's docs):

```bash
docker exec hive sh -c 'mkdir -p -m 700 ~/.ssh && ssh-keygen -t ed25519 -N "" -C hive-notes -f ~/.ssh/hive-notes && cat ~/.ssh/hive-notes.pub'
docker exec hive sh -c 'ssh-keyscan github.com >> ~/.ssh/known_hosts && ssh-keygen -lf ~/.ssh/known_hosts'
```

Paste the printed key in *Deploy keys* as above, and write the same `Host` block in
`/data/home/.ssh/config` (`docker exec -i hive sh -c 'cat >> ~/.ssh/config'`, then paste it and
press Ctrl-D).

Avoid a personal access token on a server: it acts as you, reaches what you reach (a classic one, every
repository), and the server stops syncing when it expires or you leave the organization.

## When something does not work

| It says | Why, and what to do |
|---|---|
| `the GitHub App cannot reach you/x`, or, when sharing, `It could not be reached` | The App is not installed on that repository: add it in the App's *Configure*, *Repository access*. |
| `It holds something else already` | The repository is not empty: make an empty one, or clone the hive it holds. |
| `holds no hive yet` | `clone` found an empty repository, or one without a hive: share a hive to it instead. |
| `GitHub said 401` | The App id and the key do not go together, or the key was deleted on GitHub. |
| `needs cryptography` | Install Hive with the extra: `uv tool install --reinstall "hive[mcp,github] @ git+https://github.com/CyrilPeponnet/hive"` (the image has it). |
