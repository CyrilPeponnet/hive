// Saving a passkey from an invite, or signing in with one: the server gives the options, the device answers
const b64 = buf => btoa(String.fromCharCode(...new Uint8Array(buf))).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '');
const bytes = text => Uint8Array.from(atob(text.replace(/-/g, '+').replace(/_/g, '/')), c => c.charCodeAt(0));
const said = text => { document.getElementById('said').textContent = text; };
async function post(path, body) {
  const r = await fetch(path, {method: 'POST', headers: {'content-type': 'application/json'}, body: JSON.stringify(body)});
  const data = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(data.error || 'it did not work: HTTP ' + r.status);
  return data;
}
function answer(cred) {
  const r = cred.response, out = {id: cred.id, rawId: b64(cred.rawId), type: cred.type, clientExtensionResults: cred.getClientExtensionResults(),
    response: {clientDataJSON: b64(r.clientDataJSON)}};
  if (r.attestationObject) Object.assign(out.response, {attestationObject: b64(r.attestationObject), transports: r.getTransports ? r.getTransports() : []});
  else Object.assign(out.response, {authenticatorData: b64(r.authenticatorData), signature: b64(r.signature), userHandle: r.userHandle ? b64(r.userHandle) : null});
  return out;
}
async function save() {
  const invite = location.hash.slice(1);
  if (!invite) throw new Error('this link has no invite in it: open the whole link you were given');
  const {options, ticket} = await post('/passkey/save-options', {invite});
  options.challenge = bytes(options.challenge); options.user.id = bytes(options.user.id);
  options.excludeCredentials = (options.excludeCredentials || []).map(c => ({...c, id: bytes(c.id)}));
  const cred = await navigator.credentials.create({publicKey: options});
  await post('/passkey/save', {ticket, credential: answer(cred)});
  history.replaceState(null, '', '/invite');
  location.href = '/';
}
async function signIn(after) {
  const {options, ticket} = await post('/passkey/sign-in-options', {});
  options.challenge = bytes(options.challenge);
  options.allowCredentials = (options.allowCredentials || []).map(c => ({...c, id: bytes(c.id)}));
  const cred = await navigator.credentials.get({publicKey: options});
  await post('/passkey/sign-in', {ticket, credential: answer(cred)});
  location.href = after;
}
const go = document.getElementById('go');
if (go) go.addEventListener('click', async () => {
  go.disabled = true; said('Waiting for your device…');
  try { await (go.dataset.step === 'save' ? save() : signIn(go.dataset.next || '/')); }
  catch (e) { said(e.name === 'NotAllowedError' ? 'Cancelled, or it took too long: try again.' : e.message); go.disabled = false; }
});
// Your hives: an agent address, copied
for (const b of document.querySelectorAll('[data-copy]')) b.addEventListener('click', async () => {
  try { await navigator.clipboard.writeText(b.dataset.copy); } catch { getSelection().selectAllChildren(document.getElementById(b.getAttribute('aria-describedby'))); return; }
  b.textContent = 'Copied'; b.classList.add('done');
  setTimeout(() => { b.textContent = 'Copy'; b.classList.remove('done'); }, 1600);
});
