# Hive hosted for others: a future axis

## Parked, and why (December 2026)

Not built: Hive runs on its owner's server today. Recorded so the choice is not made again from scratch.

## One Hive per customer

Each customer (an organization) gets its own Hive process and its own disk, from the image people run themselves.
A small shared service does sign-up, billing, making a customer's Hive and routing `NAME.DOMAIN` to it. Not one
process for all customers, because:

- **The data is files:** git repositories, the access store (SQLite) and caches, on a local disk. A disk per
  customer is isolation, backup, export and deletion at once; one process for all would change every path, cache
  and table.
- **The trust model is one organization's:** an admin sees every listed hive, Manage shows the process's log lines,
  toolboxes run commands on the server, and the shell on the server is the root of trust.
- **Agents read notes others wrote:** a leak across customers is one customer's agents reading, or acting on,
  another's notes. Separate processes are the cheapest strong guarantee.
- **Leaving is a git clone**, or the same image on their own server; upgrades go one customer at a time.
- **It is small and mostly idle:** tens of MB idle (plan 128 to 256 MB), so it can stop when unused, or many share
  a machine.

One process for all pays only at thousands of tiny free accounts; even then, many processes on a machine come before
that rewrite.

## What it needs either way

- The shared service: sign-up, billing, making a customer's Hive, routing, wildcard TLS.
- Sign-in per customer: passkeys, or the customer's own provider ([SSO.md](SSO.md)).
- One public address for every customer's assistants, a front door routing each call to its Hive ([GATEWAY.md](GATEWAY.md)).
- The first admin invited by the shared service, not from the server's shell.
- Backups off the host: disk snapshots and a git push to a remote.
- Upgrades rolled out customer by customer, a few first.

## Where (prices approximate, December 2026)

| Platform | Fit | Notes |
|---|---|---|
| Fly.io | Best to start | A machine and a disk per customer through its API; a machine stops when idle, starts on the next request and is billed only while it runs; a stopped customer costs little more than its disk (about $0.15/GB a month). A disk lives on one host: snapshots and a git push off it. The first call after a stop takes a second or two. |
| Hetzner (Docker and Traefik, or k3s) | Cheapest at scale | A €15 to 30 a month server holds on the order of 100 idle customers; backups, upgrades and monitoring are yours. |
| Railway, Render | A handful of customers | A minimum per customer with a disk (Render: about $7 a month), which adds up. |
| Cloud Run, Cloudflare Containers, Lambda | Not a fit | No lasting local disk; Hive needs a real filesystem for git and SQLite. |

The path: start on Fly.io, a machine and disk per customer that stop when idle, so cost and work stay low while
customers are few. When the bill passes what a few servers cost, move the busy ones to Hetzner: the same image and
the same disk layout, so the move is a copy.
