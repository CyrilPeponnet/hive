#!/usr/bin/env bash
# The example behind docs/DEVELOPERS.md: a small team fixes a pentest finding on
# its sign-in tokens, with a coding agent doing most of the work.
#
# Two repositories, api and web, share one hive; each folder sends its work to
# its own topic (hive use). You file the finding and a link; the agent reads the code,
# researches, decides, builds it in both repositories. Then a token leaks; the agent
# shortens its lifetime in the shared decision and the code, and the hive says what
# in the other repository has to follow, until the next session there is told.
#
# PR numbers, the ticket, logs and load-test figures are illustrative.
#
#   examples/dev.sh ~/acme          # the hive in ~/acme/hive, the repositories in ~/acme/api and ~/acme/web
#   hive --hive ~/acme/hive serve
#
# With HIVE_GUIDE_OUT=<file> it records what each step printed; docs/build_guide.py
# uses that to write the guide's output blocks.
set -euo pipefail
DEST="${1:?usage: dev.sh <new-directory>}"
HERE="$(cd "$(dirname "$0")" && pwd)"
mkdir -p "$DEST/api" "$DEST/web"
DEST="$(cd "$DEST" && pwd)"
export HIVE_HOME="$DEST/hive"

do_() { python3 "$HERE/_capture.py" do "$@"; }                 # a person writes
show() { python3 "$HERE/_capture.py" show "$@" </dev/null; }   # a person reads
seen() { python3 "$HERE/_capture.py" seen "$@" </dev/null; }   # an agent reads, through the CLI
snap() { python3 "$HERE/_capture.py" snap "$1"; }              # the hive at this moment, for the pictures
agent() { python3 "$HERE/_capture.py" agent "$@" </dev/null; } # an agent calls one of its tools
refused() { python3 "$HERE/_capture.py" agent! "$@" </dev/null; } # an agent call Hive refuses
# at <date> <who>: when the next steps happen, and who takes them
at() {
  export HIVE_NOW="$1T09:00:00Z" GIT_AUTHOR_DATE="$1T09:00:00Z" GIT_COMMITTER_DATE="$1T09:00:00Z"
  export HIVE_TRIGGER="$2"
}
# commit <message>: the code changes in this repository
commit() { git -c user.name=dev -c user.email=dev@example.com commit -qam "$1"; }

# ── Before you start: the hive, and the two repositories tied to it ──────────
at 2026-10-05 human:you
hive init >/dev/null
cd "$DEST/api"
git init -q && mkdir -p deploy/helm config loadtest auth
cat > deploy/helm/values.yaml <<'YAML'
redis:
  enabled: true
  replicas: 1          # one Redis, shared by every pod
  usedFor: [cache]
YAML
cat > auth/tokens.py <<'PY'
ACCESS_TOKEN_TTL = timedelta(hours=24)


def issue(user):
    return jwt.encode({"sub": user.id, "exp": now() + ACCESS_TOKEN_TTL}, SECRET, "HS256")


def verify(token):
    return jwt.decode(token, SECRET, ["HS256"])  # the signature and exp, nothing else
PY
git add . && commit "api: helm values, tokens"
do_ use-api use api/
cd "$DEST/web"
git init -q && mkdir -p src
echo "export const keepSignedIn = () => {};" > src/session.ts
git add . && commit "web: the session"
do_ use-web use web/
cd "$DEST/api"
do_ redis add "The API runs one Redis, shared by every pod; it holds the cache today." \
  --name redis --source deploy/helm/values.yaml

# ── 1. Research leads to a decision ──────────────────────────────────────────
cd "$DEST"
do_ question add "Pentest finding F-3: a stolen access token works for 24 hours, even after sign-out. What do we change?" @todo sign-in/
do_ draft add https://cheatsheetseries.owasp.org/cheatsheets/Session_Management_Cheat_Sheet.html sign-in/ \
  --title "Session Management Cheat Sheet (OWASP)"

# In the api repository: "Look into pentest finding F-3 and propose a fix."
at 2026-10-06 claude-code/2.1
cd "$DEST/api"
agent a-about hive_list topic=sign-in/
agent a-code hive_add topic=sign-in/ source=auth/tokens.py:1-9 \
  text="Access tokens are JWTs valid 24 hours. verify() checks the signature and the expiry, nothing else: signing out cannot end one."
agent a-draft hive_add topic=sign-in/ source="session management cheat sheet" \
  text="A session needs an idle and an absolute timeout, and signing out must end it on the server, not only clear it in the browser."
agent a-save hive_add topic=sign-in/ url="https://datatracker.ietf.org/doc/html/rfc9700" title="OAuth 2.0 Security Best Current Practice (RFC 9700)"
agent a-rotate hive_add topic=sign-in/ source="oauth 2.0 security" \
  text="A refresh token held by a browser must be rotated on each use: when a stolen one is used, the second use of the same token gives the theft away."
agent a-auth0 hive_add topic=sign-in/ url="https://auth0.com/docs/secure/tokens/refresh-tokens/refresh-token-rotation" \
  title="Refresh token rotation (Auth0)"
AGAIN="A refresh token held by a browser must be rotated on every use: when a stolen one is used, the second use of the same token gives the theft away."
refused a-again hive_add topic=sign-in/ source="refresh token rotation" text="$AGAIN"
agent a-corroborate hive_add source="refresh token rotation" corroborate=true text="$AGAIN"
agent a-lead hive_add topic=sign-in/ tags=@todo text="Check every request against a sessions table, to end a token at once"
agent a-ruled hive_done item="check every request against a sessions table" ruled_out=true \
  result="A database read on every request: the p99 budget is 20 ms and the read alone takes 6. Short tokens bound the damage without it."
agent a-search hive_list words=redis
agent a-decision hive_add topic=sign-in/ name=session-tokens title="Session tokens" \
  based_on="access tokens are jwts" based_on="signing out must end it" based_on="rotated on each use" based_on=redis text="$(cat <<'MD'
Session tokens

- Access tokens last 60 minutes.
- A refresh token renews them: valid 30 days, rotated on each use, kept by the browser in an httpOnly cookie.
- Refresh tokens live in Redis; signing out deletes the session's, so nothing can renew it.
MD
)"
agent a-done hive_done item="pentest finding f-3" based_on="session tokens" \
  result="Short access tokens and a rotating refresh token kept in Redis; the numbers are in Session tokens."
agent a-todo-api hive_add tags=@todo based_on="session tokens" text="Issue 60-minute access tokens and add the refresh endpoint in api"
agent a-todo-web hive_add topic=web/ tags=@todo based_on="session tokens" text="Renew the access token in the web app before it expires"
snap researched

# ── 2. The fix, in two repositories ──────────────────────────────────────────
# In the api repository: "Build the new session tokens."
at 2026-10-12 claude-code/2.1
cd "$DEST/api"
agent b-read hive_read item="session tokens"
cat > config/auth.yaml <<'YAML'
access_token_ttl: 60m
refresh_token_ttl: 30d
refresh_rotation: true
store: redis
YAML
cat > loadtest/refresh.txt <<'TXT'
k6 run loadtest/refresh.js — staging, 10 minutes
  sessions ............. 500, each renewing every minute
  POST /auth/refresh ... 5,000 requests, 0 failed
  http_req_duration .... p50 3.4ms  p99 9.2ms
  old token reused ..... 25 tries, 25 refused, 25 sessions ended
TXT
git add . && commit "Short access tokens, rotating refresh (#214)"
agent b-config hive_add based_on="session tokens" source=config/auth.yaml \
  text="The api reads token lifetimes from config/auth.yaml: access 60 minutes, refresh 30 days, rotated on each use, kept in Redis."
agent b-load hive_add source=loadtest/refresh.txt \
  text="Load test: 500 sessions renewing every minute, no failed refresh, p99 9.2 ms; a reused refresh token ends its session."
agent b-done hive_done item="issue 60-minute access tokens" \
  result="PR #214: 60-minute access tokens, POST /auth/refresh with rotation; deployed 12 October."

# In the web repository: "Keep users signed in with the new tokens."
at 2026-10-13 claude-code/2.1
cd "$DEST/web"
cat > src/session.ts <<'TS'
// The access token lasts 60 minutes: renew it every 50
const RENEW_EVERY_MS = 50 * 60 * 1000;
export const keepSignedIn = () => setInterval(renew, RENEW_EVERY_MS);
TS
commit "Renew the session in the background (#88)"
agent c-page hive_add based_on="session tokens" source=src/session.ts \
  text="The web app renews the access token every 50 minutes, on a timer: 10 minutes before a 60-minute token expires."
agent c-done hive_done item="renew the access token in the web app" \
  result="PR #88: the web app renews in the background; nobody is signed out while working."
snap built

# ── 3. An incident changes the decision ──────────────────────────────────────
at 2026-11-03 human:you
cd "$DEST/api"
do_ bug add "Incident: an access token in a HAR file attached to support ticket 4127 was used by someone else" @todo

# Still in api: "Look into the HAR file incident."
at 2026-11-03 claude-code/2.1
agent d-move hive_move item="har file" to=sign-in/
agent d-cause hive_add topic=sign-in/ source="ticket 4127 and the gateway logs, 3 November" \
  text="The token was 12 minutes old when the customer attached the HAR file, and was replayed from another address 40 minutes later, with 8 minutes left. Tokens leak through HAR files and logs; 60 minutes is long enough to use one."
agent d-edit hive_edit item="session tokens" source="token was 12 minutes old" text="$(cat <<'MD'
Session tokens

- Access tokens last 15 minutes.
- They lasted 60 until 3 November: long enough to replay one leaked in a HAR file.
- A refresh token renews them: valid 30 days, rotated on each use, kept by the browser in an httpOnly cookie.
- Refresh tokens live in Redis; signing out deletes the session's, so nothing can renew it.
MD
)"
sed -i.bak 's/^access_token_ttl: 60m/access_token_ttl: 15m/' config/auth.yaml && rm config/auth.yaml.bak
commit "Access tokens last 15 minutes (#231)"
snap bugged
agent d-status hive_review
agent d-fix hive_edit item="api reads token lifetimes" \
  text="The api reads token lifetimes from config/auth.yaml: access 15 minutes, refresh 30 days, rotated on each use, kept in Redis."
agent d-done hive_done item="har file" result="Access tokens last 15 minutes (PR #231, in Thursday's release); the leaked one was revoked by hand."
agent d-summary hive_edit item=sign-in/ text="Live in api since 12 October: access tokens last 15 minutes (60 until 3 November: a leaked one was replayed), renewed by a 30-day refresh token, rotated on each use and kept in Redis. The web app renews in the background (PR #88)."

at 2026-11-03 human:you
show impact read "session tokens"

# ── 4. The next session is told ──────────────────────────────────────────────
# A new session in the web repository the next day, for something else
at 2026-11-04 claude-code/2.1
cd "$DEST/web"
seen context-web context
agent e-since hive_list topic=sign-in/ since=2026-10-14
agent e-status hive_review diff=true
cat > src/session.ts <<'TS'
// Renew 5 minutes before the access token expires, whatever its lifetime
export const keepSignedIn = (expiresAt: number) => setTimeout(renew, expiresAt - Date.now() - 5 * 60 * 1000);
TS
commit "Renew from the token's own expiry (#97)"
agent e-fix hive_edit item="web app renews the access token" \
  text="The web app renews the access token 5 minutes before it expires, read from the token itself: no lifetime is written in the web app any more."
agent e-scheme hive_keep item="pentest finding f-3" checked="Still short access tokens and a rotating refresh token in Redis; only the lifetime moved"
# Later in the session: "Could we check each request against a sessions table, to end a token at once?"
refused e-repeat hive_add topic=sign-in/ tags=@todo text="Check each request against a sessions table, to end a stolen token at once"

at 2026-11-04 human:you
cd "$DEST"
show about list sign-in/
show status review

snap final
unset HIVE_NOW GIT_AUTHOR_DATE GIT_COMMITTER_DATE HIVE_TRIGGER
echo "Example hive created at $DEST/hive, with the repositories $DEST/api and $DEST/web"
