// Light or Dark as chosen on the page (page.js keeps it in hive-theme); the system's otherwise
try { const theme = JSON.parse(localStorage.getItem('hive-theme') || '"auto"'); if (theme !== 'auto') document.documentElement.setAttribute('data-theme', theme); } catch (e) { /* storage may be refused */ }
// Saving a passkey from an invite, or signing in with one (passkey.js does the asking)
const said = text => { document.getElementById('said').textContent = text; };
const invite = location.hash.slice(1);  // out of the address bar and the history at once, kept for a retry
if (invite) history.replaceState(null, '', '/invite');
// The device the invite names, said in the title: read, not trusted (the server checks the invite)
try {
  const device = JSON.parse(atob(invite.split('.')[0].replace(/-/g, '+').replace(/_/g, '/'))).d;
  const head = document.querySelector('h1');
  if (device && head) document.title = head.textContent = `Save a passkey for “${device}”`;
} catch { /* no invite, or not one: the page says so when asked */ }
async function save() {
  if (!invite) throw new Error('this link has no invite in it: open the whole link you were given');
  await passkey.save(invite);
  location.href = '/';
}
async function signIn(after) { await passkey.use('sign-in'); location.href = after; }
const go = document.getElementById('go');
if (go) go.addEventListener('click', async () => {
  go.disabled = true; said('Waiting for your device…');
  try { await (go.dataset.step === 'save' ? save() : signIn(go.dataset.next || '/')); }
  catch (e) { said(passkey.failed(e)); go.disabled = false; }
});
