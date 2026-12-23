'use strict';
// Passkeys in the browser, for the pages from outside: the server gives the options, the device answers
const passkey = (() => {
  // where this script was served from
  const root = new URL(document.currentScript.src).pathname.replace(/\/static\/passkey\.js$/, '');
  const b64 = buf => btoa(String.fromCharCode(...new Uint8Array(buf))).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '');
  const bytes = text => Uint8Array.from(atob(text.replace(/-/g, '+').replace(/_/g, '/')), c => c.charCodeAt(0));
  async function post(path, body) {
    const r = await fetch(root + path, {method: 'POST', credentials: 'same-origin', headers: {'content-type': 'application/json'}, body: JSON.stringify(body)});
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
  return {
    // A passkey saved for the person an invite is for
    async save(invite) {
      const {options, ticket} = await post('/passkey/save-options', {invite});
      options.challenge = bytes(options.challenge); options.user.id = bytes(options.user.id);
      options.excludeCredentials = (options.excludeCredentials || []).map(c => ({...c, id: bytes(c.id)}));
      const cred = await navigator.credentials.create({publicKey: options});
      await post('/passkey/save', {ticket, credential: answer(cred)});
    },
    // Signing in ('sign-in'), or the person signed in using their passkey again ('confirm')
    async use(step) {
      const {options, ticket, url} = await post(`/passkey/${step}-options`, {});
      if (url) { location.assign(url); return new Promise(() => {}); }
      options.challenge = bytes(options.challenge);
      options.allowCredentials = (options.allowCredentials || []).map(c => ({...c, id: bytes(c.id)}));
      const cred = await navigator.credentials.get({publicKey: options});
      await post('/passkey/' + step, {ticket, credential: answer(cred)});
    },
    failed: e => ({
      NotAllowedError: 'Cancelled, or it took too long: try again.',
      InvalidStateError: 'This device already has your passkey (it may sync from another device): sign in with it instead.',
    })[e.name] || e.message,
  };
})();
