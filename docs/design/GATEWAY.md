# One public address for every customer: a future axis

## Parked, and why (December 2026)

Not built. [HOSTING.md](HOSTING.md) gives each customer (an organization, here a *tenant*) its own Hive: a process
and a disk. A public app in ChatGPT or in Claude's directory is registered with one MCP URL, and every person of
every tenant connects to it. Today each Hive is its own OAuth server at its own address ([ACCESS.md](ACCESS.md)), so
one URL for all needs a front door before the Hives. Recorded so the shape is not worked out again; to build with
the hosted version, before a listing.

## The shape

```
ChatGPT, Claude ──► https://app.example.com/mcp
                    front door: always on, two machines
                      OAuth server (sign-in, tenant, tokens) and router (check, pick the tenant)
                          │  fly-replay: client token removed, internal token added
                          ▼
                    TENANT's Hive: its app, machine and disk; stops when idle
```

- **The front door**: one small service. The OAuth authorization server for every MCP client; it holds people, how
  they sign in, which tenants they belong to, connected agents and their refresh tokens. It routes each MCP call. It
  holds no note and no hive name.
- **A Hive per tenant**: the same image, in a mode that trusts the front door instead of being its own OAuth server.
  Hives, groups, grants, agents' limits and toolboxes stay on its disk.
- **Addresses**: `https://app.example.com/mcp` for every assistant, the OAuth server on the same host (Claude uses
  only the first `authorization_servers` entry; one host keeps discovery simple). A tenant's pages at
  `https://TENANT.app.example.com/`.

## Each MCP request at the front door

1. No token, or a bad one: 401 with `resource_metadata`, as `Public.unauthorized` answers today. A bad token never
   wakes a stopped tenant.
2. The token: signature, expiry, kind, and its `resource` equal to the URL called (`/mcp`, or `/t/TENANT/mcp`).
3. Live, cached a few seconds: the agent still connected, its person still a member, the tenant not suspended.
   Disconnect and removal apply at the next call, as today.
4. Limits: requests per agent and per tenant, calls in flight per tenant, a body of 1 MB at most (Hive's cap today,
   and the most a replay carries).
5. An internal token is made, and the request handed to the tenant's app with `fly-replay` in its JSON form:
   `Authorization` and `Cookie` deleted, the internal token set as a header, the path mapped (`/t/TENANT/mcp` to
   `/mcp`), a timeout that covers a cold start.
6. Fly's proxy starts the machine if it is stopped and streams the answer, JSON or SSE, straight to the client. The
   front door is out of the path once it has answered: it holds no stream.

**Sessions and streams.** One machine per tenant makes stickiness free. Clients on the 2025 revisions keep an
`Mcp-Session-Id` session in the instance's memory; a machine that stopped has lost it, and the client starts a new
one on the 404, as the 2025-11-25 transport requires. Revision 2026-07-28 has no sessions and no GET stream; change
notices come on a `subscriptions/listen` stream. An open stream keeps a machine awake: the instance ends a listen or
GET stream after about 10 minutes without a call.

## How the instance trusts the front door

The MCP rules: a server accepts only tokens issued for it, and passes no client token on. The client's token is
for the front door's resource and is deleted from the replayed request: the instance never sees it.

| Way | Verdict |
|---|---|
| An internal token signed by the front door (Ed25519): `aud` the tenant's id, 60 s, person id, handle, admin, agent id | Chosen. Instances hold only the public key, so no tenant can sign for another |
| mTLS from the front door | Proves the hop, not the person: the claims still need a signature |
| The private network alone, a plain header | Refused: any app in a Fly network can send a `fly-replay` into another (a reported test), and toolboxes run commands on the machine |

No grants in either token: they stay in the instance, checked live on every call, as ACCESS.md has it. The instance
refuses an internal token whose `aud` is not its own tenant, whatever the network says.

## Sign-in and the Allow page

- **MCP clients**: Client ID Metadata Documents first (`client_id_metadata_document_supported`, and `none` among
  `token_endpoint_auth_methods_supported`, which Claude needs to pick it). Dynamic registration kept: deprecated in
  2026-07-28 but still the fallback of both apps. PKCE S256, `resource` required, `iss` in every redirect (RFC 9207;
  ChatGPT then uses one stable callback). The mcp library has the two metadata fields but neither fetches a
  metadata document nor sends `iss`: both are ours.
- **People**: passkeys move from the instances to the front door (relying party `app.example.com`), or the tenant's
  own provider ([SSO.md](SSO.md)), set per tenant: issuer, client id, a secret. Email first: a domain the tenant
  proved by DNS and that has SSO sends the person to that provider; anyone else uses a passkey. Linked by issuer and
  subject, never by email. Invites are the way in, as today, made from the front door.
- **A tenant that requires its SSO**: a connection to it needs a sign-in through its provider in this session; a
  passkey alone reaches the person's other tenants only.
- **Which tenant**: one per connection, chosen after sign-in (no question when there is one), written in the token.
  A person who wants two tenants at once adds a second custom connector at `https://app.example.com/t/TENANT/mcp`:
  the same front door, the token bound to that URL.
- **No fan-out across tenants.** The one address already fans out across a tenant's hives (`_routed`, `_each`);
  doing it across tenants would put several tenants' answers in one process, which HOSTING.md refuses.
- **The Allow page stays the instance's.** The front door sends the browser to `TENANT.app.example.com/allow` with
  a request it signed (person, client name, return host; 10 minutes, once). The instance shows each hive and toolbox
  as today, keeps the agent's limits (`only`) under a new agent id, and sends the browser back with its answer,
  signed with a secret shared with that tenant alone. The front door then gives the code. Hive names never leave the
  tenant, and no grant is copied.
- **A tenant's pages** sign people in by OIDC with the front door as the one provider: SSO.md's generic client, with
  the front door serving the provider's side. What cannot be taken back asks for a sign-in in the last 5 minutes
  (`max_age=300`), in place of the passkey confirm.

Consent is never skipped: not because the person is signed in at their provider, not because another client was
allowed before. That is the MCP rule against a confused deputy for a server that is itself a client of other
providers (the tenants' SSO).

## What changes in Hive

| Today (`--public`) | Behind the front door |
|---|---|
| Its own OAuth routes, `/register`, passkeys, invites | None. A mode with the front door's public key and the tenant id checks the internal token on `/mcp` and `/h/NAME/mcp` |
| `Public.who` reads its own access token | Reads the internal token: person and agent; `Who` built from grants and the agent's limits as today |
| People with passkeys and an admin flag | People mirrored from the token (id, handle, admin); no passkey |
| Answers at one host (`at_host`) | Two: the public MCP host for calls, its own for pages |
| Signs every token with `access/key` (HMAC) | Signs no client token; checks Ed25519; one secret signs its Allow answers |
| Manage: people, invites, grants, groups, a new key | Grants, groups, hives, toolboxes; people and invites link to the front door's pages |
| Toolboxes set from the server's shell | Off, or chosen from a list we vet: they run commands on the tenant's machine |

**Where people and grants live** (chosen: identity and membership at the front door, grants in the instance):

| | Identity central, grants per instance | Everything central |
|---|---|---|
| A tenant's data | Its disk, and its members' rows at the front door | Hive names and grants leave the disk |
| A call | Nothing beyond the front door's cache | Grants fetched per call, or put in tokens (lag, size) |
| Export, delete | The disk, then the rows | A dump per tenant |
| A breach of the front door | Emails and memberships; no hive names | Also who reaches which hive |
| Cost | Two stores: membership central, people mirrored | One store; Manage rewritten at the front door |

## Routing: Fly.io, then Hetzner

- **An app per tenant** on Fly (an opaque name: app names are global): its secrets, its volume, one machine,
  `auto_stop_machines` and `auto_start_machines`, no public address. Not many machines in one app: secrets would be
  shared, and Fly's stop loop stops one machine per region per pass, too slow for thousands in one app.
- **`fly-replay` with `app=`** is Fly's own blueprint for per-user machines: the proxy starts the target, and the
  router leaves the path. Flycast, `.fly.dev` and dedicated addresses are its antipatterns for this, and traffic that
  skips Fly's proxy (`.internal`) does not auto-start. Replays stay inside one private network (since May 2026): front door and tenants in the same one; the
  internal token is the guard, not the network.
- **Tenant pages**: a request to `TENANT.app.example.com` is replayed by host with no token check (the instance
  checks its own session); an unknown host answers 404 and wakes nothing.
- **Cold starts**: about 2 s from stopped, a few hundred ms from suspended (Fly), plus Hive's own start. Claude
  allows 240 s per tool call and 10 s for discovery, registration and token endpoints, all on the front door,
  never stopped. ChatGPT's limit is about 60 s per call (said on its forum). A cold start fits; the front door also
  wakes the tenant when someone reaches the Allow page, so the first call finds it running.
- **Hetzner** has no replay: Traefik for TLS and limits per address, the front door as the reverse proxy for
  `/mcp` (no buffering, `X-Accel-Buffering: no`, idle timeouts above 240 s), each tenant a container on a private
  network, or with k3s a Deployment, a volume and a Service, behind a NetworkPolicy that admits the front door
  alone. About 100 idle tenants fit a box (HOSTING.md), so they stay up; Sablier (a Traefik plugin) stops and starts
  them if wanted. The instance is the same: it checks the same internal token. The proxy mode is also the fallback
  if replays misbehave on Fly.

## Security

- **The tenant comes from the token alone**, never from a header, a path or a body. A path naming a tenant must be
  the one in the token; the instance checks `aud` again. A tenant that does not exist and one that is not yours
  answer alike.
- **Audience**: `resource` required at `/authorize` and `/token`, the token bound to that one URL; the internal
  token is for one tenant, 60 s, and never leaves the private path.
- **Open registration**: Claude registers a new client on each fresh connection, so clients pile up: limited per
  address, removed when no agent used them for a day. Return addresses allowed by host as today (claude.ai,
  chatgpt.com, loopback on any port for Claude Code), plus hosts a tenant's admin adds for that tenant.
- **Metadata documents fetched**: https only, public addresses only, no redirects, a small size cap, a few seconds,
  cached as their headers say (24 h at most); `client_id` equal to the URL.
- **Look-alike clients**: the Allow page shows the return host in ASCII as today, a warning for loopback-only
  clients, and "seen before" only for hosts on the list; a client's name is never trusted.
- **Revocation**: disconnect removes the agent, refused at its next call; a person leaving a tenant, or a tenant
  suspended, the same. Signing keys carry a `kid`; instances accept two public keys while the key changes.
- **Limits** at the front door: per address on sign-in, `/authorize`, `/token` and `/register`; per agent and per
  tenant on `/mcp`. A storm of bad tokens costs the front door, never a tenant's machine.
- **Logs without content**: the front door logs tenant, agent, person ids, `Mcp-Method`, the tool from `Mcp-Name`
  on `tools/call` (sent by 2026-07-28 clients; older ones log the method as unknown), status, time and size. Never
  bodies, arguments, tokens, cookies, or OAuth query strings (codes). The instance logs as today.

## Alternatives

| Alternative | Why not |
|---|---|
| A URL per tenant (`TENANT.app.example.com/mcp`), each Hive its own OAuth server, as today | Works now for custom connectors, with no new code: the self-serve path. A public app has one URL; Claude's per-customer URL pattern needs a Verified listing and people typing their URL |
| The front door fanning out across a person's tenants | Several tenants' answers in one process |
| One shared process for all tenants | Refused in HOSTING.md |
| A bought sign-in (a hosted identity product) | Does CIMD, registration, SSO per organization; but a third party, a price per user, and the Allow page per hive still ours. Worth a price check if time matters more |
| The front door proxying every stream on Fly too | Always in the path and holding every SSE stream; it must start machines itself. Kept for Hetzner and as a fallback |
| Grants in the token | Stale for an hour, large; ACCESS.md checks them live |

## Effort

| Slice | Days |
|---|---|
| 1. Hive behind the front door: the internal token, `Who` from it, people mirrored, Manage trimmed, streams ended when idle | 3 |
| 2. Front door accounts: people, passkeys moved, tenants, memberships, invites | 4 |
| 3. Front door OAuth: the library's routes, metadata documents fetched safely, registration pruned, `iss`, the tenant chosen, the Allow hand-off both ways | 5 |
| 4. Router: checks and caches, the internal token, replay in JSON, limits, logs | 2 |
| 5. Tenant pages through the front door as OIDC provider (SSO.md's client, the provider's side) | 3 |
| 6. Fly provisioning: an app, volume, secrets and network per tenant; pages by host; the wake on Allow | 3 |
| 7. SSO per tenant: settings, email first, domains proved by DNS, the policy | 3 |
| 8. Tests and trials: two tenants, the isolation traps (A's token at B, a replay from a tenant, a forged header), cold starts in Claude and ChatGPT | 3 |
| 9. Listings in Claude's directory and as a ChatGPT app | 2, then their reviews |
| Later: the proxy mode for Hetzner | 2 |
| Later: Claude's auto-connect (ID-JAG assertions, jwt-bearer grant; a tenant's trusted issuers, `aud_tenant` its id) | 3 |

About 28 days to a listing on Fly; 5 more for Hetzner and auto-connect.

## To decide

- **Where people and grants live**: identity and membership at the front door, grants in each Hive (this page), or
  everything central.
- **Build or buy the sign-in**: today's code moved and grown (no third party, as ACCESS.md wants) or a hosted
  identity product.
- **Tenants per connection**: one, chosen at sign-in, with `/t/TENANT/mcp` for a second (this page), or fan-out.
- Toolboxes when hosted: off, or a vetted list. Fly replay or the proxy everywhere. Stopped or suspended machines.

## Sources

- MCP authorization, 2026-07-28: https://modelcontextprotocol.io/specification/2026-07-28/basic/authorization
- Client registration: https://modelcontextprotocol.io/specification/2026-07-28/basic/authorization/client-registration
- Security considerations: https://modelcontextprotocol.io/specification/2026-07-28/basic/authorization/security-considerations
- Streamable HTTP: https://modelcontextprotocol.io/specification/2026-07-28/basic/transports/streamable-http
- Claude connectors: https://claude.com/docs/connectors/building and https://claude.com/docs/connectors/building/authentication
- Claude auto-connect: https://claude.com/docs/connectors/building/enterprise-managed-auth
- ChatGPT apps: https://developers.openai.com/apps-sdk/build/auth
- ChatGPT tool call limit (forum): https://community.openai.com/t/how-to-configure-long-mcp-tool-call-times-for-chatgpt-app/1379834
- Fly replay: https://docs.fly.io/networking/dynamic-request-routing and
  https://community.fly.io/t/new-in-fly-replay-request-transformation-and-json-configuration/25531
- Fly per-user machines: https://docs.fly.io/blueprints/connecting-to-user-machines
- Fly auto stop and start: https://docs.fly.io/launch/autostop-autostart
- Fly replay scope: https://fly.io/changelog/fly-replay-private-network-scope/
- Fly replay across apps (forum): https://community.fly.io/t/fly-replay-attack/27400
- Sablier: https://plugins.traefik.io/plugins/69104ac3b7d4dd76110a1a09/sablier
