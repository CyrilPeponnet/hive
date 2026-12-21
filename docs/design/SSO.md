# Sign-in through an outside provider (OIDC): a future axis

## Parked, and why (December 2026)

Not built. [ACCESS.md](ACCESS.md) leaves outside sign-in out on purpose: passkeys need no third party. Worth
building when a team wants to sign in with the accounts it already has (Google, Microsoft, Okta), or when Hive is
hosted for others ([HOSTING.md](HOSTING.md)), each customer with its own provider.

## What it changes

Only how a person proves who they are before Hive gives a session. Today a passkey; then the provider, and the same
session cookie (`Public.session` in `hive/access/public.py`). Agents see no difference: they still connect through
Hive's own OAuth server and get Hive's tokens. The Allow page, grants and Manage stay as they are.

## The shape

- **Generic OIDC once**, set per provider: its issuer URL, a client id, a client secret from the environment.
  Discovery (`/.well-known/openid-configuration`) makes Google, Microsoft, Okta, Auth0, Descope, Keycloak,
  Authentik, Zitadel, GitLab, Slack and LinkedIn the same code: a provider is a settings entry.
- **Two routes:** `/signin/PROVIDER` (authorization code with PKCE, state and nonce) and
  `/signin/PROVIDER/callback` (the code traded at the token endpoint, then the session).
- **No new dependency:** the ID token comes straight from the token endpoint over TLS, which OIDC Core (3.1.3.7)
  accepts in place of checking its signature. Checked: issuer, audience, expiry, nonce, `email_verified`. Plain
  http only for a localhost issuer.
- **The store:** `identity(issuer, subject, person)`. Linked by the provider's permanent subject, never by email
  (a classic takeover).
- **The page:** a button per provider on Sign in; linked accounts on Manage, with Unlink.

## To decide

- **How someone gets in:** first the invite, as today: its link connects an account instead of saving a passkey.
  A company domain joining on its own, with no grants until an admin gives some, later and only if asked.
- **What cannot be taken back on Manage** wants a passkey used in the last 5 minutes: ask the provider to sign in
  again (`max_age=300`, then check `auth_time`), or keep a passkey for admins.
- **Removed at the provider is not signed out of Hive** until the session ends: shorter sessions when signed in
  that way.

## Providers apart

| Provider | What differs | Extra work |
|---|---|---|
| Apple | The client secret is a JWT signed with an ES256 key, renewed at least every 6 months (`cryptography`, already the `github` extra); the callback is a form POST; the name comes only the first time; the email can be a relay address; a paid developer account and an https domain, no localhost | about a day |
| Microsoft, any organization | The issuer names the tenant (`{tenantid}` in discovery, from the token's `tid`) | an hour or two |
| GitHub, Facebook, X, Discord | Not OIDC: OAuth, then their own user API | about half a day each |
| SAML | XML signatures, hard to get right | not built: through a broker |

Brokers (Auth0, Descope, Okta, Keycloak, Authentik, Dex) put Apple, GitHub, SAML and the rest behind one OIDC
provider, so Hive need not know them.

## Testing it without an outside service

1. **In `tests/`:** a fake provider in Python, about 40 lines: discovery, an authorize that returns a code, a token
   endpoint that returns the identity a test asks for. Each trap is a test: a wrong nonce or issuer, an email not
   verified, an expired token, two accounts with one email, a state used twice.
2. **By hand:** mock-oauth2-server, one container, any client id, a login page where you type a user and claims;
   issuer `http://localhost:8090/default`, any other word for another issuer, a debugger at `/default/debugger`.
   ```
   docker run -p 8090:8080 -e JSON_CONFIG='{"interactiveLogin": true}' ghcr.io/navikt/mock-oauth2-server:8.1.0
   ```
3. **Close to a company:** Keycloak in dev mode, with real users, sessions, sign-out and `max_age`; issuer
   `http://localhost:8091/realms/NAME`. Dex is lighter, its users in a file.
   ```
   docker run -p 8091:8080 -e KC_BOOTSTRAP_ADMIN_USERNAME=admin -e KC_BOOTSTRAP_ADMIN_PASSWORD=admin quay.io/keycloak/keycloak start-dev
   ```

Then a real provider is a settings entry and a callback address registered with it; a free developer tenant (Okta,
Auth0, Descope) is enough.

## Cost

Generic OIDC with the invite, tests and docs: 1 to 2 days. Apple directly: a day more. GitHub: half a day more.
