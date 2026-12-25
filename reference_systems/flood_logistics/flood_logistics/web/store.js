// Everything saved on this device. The only file that touches IndexedDB.
// Contract: docs/architecture/OFFLINE_SYNC_CONTRACT.md
(() => {
  'use strict';
  const BATCH = 20, TIMEOUT = 30000, KEEP_SENT = 7 * 864e5;
  const WIRE = ['op_id', 'command', 'payload', 'base_version', 'captured_at', 'captured_by', 'device_id'];
  const channel = 'BroadcastChannel' in window ? new BroadcastChannel('flood') : null;
  const say = kind => { if (channel) channel.postMessage(kind); };
  let opening = null;

  function open() {
    if (!opening) {
      opening = new Promise((ok, fail) => {
        const request = indexedDB.open('flood', 1);
        request.onupgradeneeded = () => {
          request.result.createObjectStore('queue', { keyPath: 'op_id' });
          request.result.createObjectStore('cache', { keyPath: 'name' });
        };
        request.onerror = () => fail(request.error);
        request.onsuccess = () => {
          const db = request.result;
          db.onversionchange = () => { db.close(); opening = null; };
          db.onclose = () => { opening = null; };
          ok(db);
        };
      });
      opening.catch(() => { opening = null; });
    }
    return opening;
  }

  // Resolves only on the transaction's `complete` event: by then the data is on disk.
  async function transact(stores, mode, work, retry = true) {
    const db = await open();
    let tx;
    try {
      tx = db.transaction(stores, mode, { durability: 'strict' });
    } catch (error) { // the browser had closed the connection
      if (!retry || error.name !== 'InvalidStateError') throw error;
      opening = null;
      return transact(stores, mode, work, false);
    }
    return new Promise((ok, fail) => {
      const out = {};
      tx.oncomplete = () => ok(out.value);
      tx.onabort = () => fail(out.error || tx.error || new Error('No se pudo guardar.'));
      try { work(tx, out); } catch (error) { out.error = error; tx.abort(); }
    });
  }

  const read = (store, key) => transact([store], 'readonly', (tx, out) => {
    const request = key === undefined ? tx.objectStore(store).getAll() : tx.objectStore(store).get(key);
    request.onsuccess = () => { out.value = request.result; };
  });
  const cached = async name => { const row = await read('cache', name); return row ? row.value : null; };
  const cache = (name, value) => transact(['cache'], 'readwrite', tx => {
    if (value === null) tx.objectStore('cache').delete(name); else tx.objectStore('cache').put({ name, value });
  });

  function uuid() {
    if (crypto.randomUUID) return crypto.randomUUID();
    const b = crypto.getRandomValues(new Uint8Array(16));
    b[6] = b[6] & 15 | 64; b[8] = b[8] & 63 | 128;
    const x = [...b].map(n => n.toString(16).padStart(2, '0')).join('');
    return [x.slice(0, 8), x.slice(8, 12), x.slice(12, 16), x.slice(16, 20), x.slice(20)].join('-');
  }

  async function enqueue(command, payload, base_version = null) {
    const captured_at = new Date().toISOString();
    const entry = await transact(['queue', 'cache'], 'readwrite', (tx, out) => {
      const caches = tx.objectStore('cache'), queue = tx.objectStore('queue');
      const session = caches.get('session'), device = caches.get('device_id'), all = queue.getAll();
      all.onsuccess = () => { // requests in one transaction finish in order, so the other two are ready
        if (!session.result) { out.error = new Error('No hay sesión en este equipo.'); tx.abort(); return; }
        const device_id = device.result ? device.result.value : 'DEV-' + uuid();
        if (!device.result) caches.put({ name: 'device_id', value: device_id });
        out.value = {
          op_id: uuid(), command, payload: JSON.parse(JSON.stringify(payload)), base_version: base_version ?? null, captured_at,
          captured_by: session.result.value.username, device_id, state: 'PENDING',
          seq: all.result.reduce((max, op) => Math.max(max, op.seq), 0) + 1, attempts: 0, answer: null, sent_at: null,
        };
        queue.put(out.value);
      };
    });
    say('queue');
    if (navigator.storage && navigator.storage.persist) navigator.storage.persist().catch(() => {});
    return entry;
  }

  const list = async () => (await read('queue')).sort((a, b) => a.seq - b.seq);

  // Only an answered entry can be dismissed. One that was never sent cannot be thrown away.
  async function dismiss(op_id) {
    await transact(['queue'], 'readwrite', (tx, out) => {
      const queue = tx.objectStore('queue'), request = queue.get(op_id);
      request.onsuccess = () => {
        if (request.result && request.result.state === 'PENDING') {
          out.error = new Error('Todavía no se envió. No se puede descartar.');
          tx.abort();
        } else queue.delete(op_id);
      };
    });
    say('queue');
  }

  const forgetOldSent = () => transact(['queue'], 'readwrite', tx => {
    const queue = tx.objectStore('queue'), all = queue.getAll();
    all.onsuccess = () => all.result.forEach(op => {
      if (op.state === 'SENT' && Date.now() - Date.parse(op.sent_at) > KEEP_SENT) queue.delete(op.op_id);
    });
  });

  // Whatever is not clearly an answer leaves the entry PENDING. Sending it again is harmless.
  const settle = (batch, results, tally) => transact(['queue'], 'readwrite', tx => {
    const queue = tx.objectStore('queue');
    batch.forEach(({ op_id }) => {
      const answer = results.find(r => r && r.op_id === op_id) || null, request = queue.get(op_id);
      request.onsuccess = () => {
        const op = request.result;
        if (!op || op.state !== 'PENDING') return;
        op.attempts += 1;
        if (answer) op.answer = answer;
        const outcome = answer && answer.outcome;
        if (outcome === 'APPLIED') {
          op.state = 'SENT'; op.sent_at = new Date().toISOString(); tally.sent += 1;
        } else if (outcome === 'CONFLICT') {
          op.state = 'CONFLICT'; op.sent_at = new Date().toISOString(); tally.conflict += 1;
        } else if (outcome === 'REJECTED' && answer.code === 'WRONG_USER') {
          tally.status = 'wrong_user';
        } else if (outcome === 'REJECTED' && answer.code !== 'LOGIN_REQUIRED') {
          op.state = 'REJECTED'; tally.rejected += 1;
        } else if (tally.status === 'ok') tally.status = 'server';
        queue.put(op);
      };
    });
  });

  async function post(operations) {
    const abort = new AbortController(), timer = setTimeout(() => abort.abort(), TIMEOUT);
    try {
      const response = await fetch('/api/sync', {
        method: 'POST', headers: { 'content-type': 'application/json', 'x-flood-client': '1' }, credentials: 'same-origin',
        redirect: 'error', cache: 'no-store', body: JSON.stringify({ operations }), signal: abort.signal,
      });
      let body = null;
      try { body = await response.json(); } catch (error) { if (abort.signal.aborted) return { status: 'offline' }; }
      if (response.ok && body && Array.isArray(body.results)) return { status: 'ok', results: body.results };
      if (response.status === 401) return { status: 'login' };
      if (body && body.code === 'WRONG_USER') return { status: 'wrong_user' };
      // A page from a hotel or phone network that is not our server counts as no connection.
      return { status: response.ok ? 'offline' : 'server', tooLarge: response.status === 413 };
    } catch (error) {
      return { status: 'offline' };
    } finally { clearTimeout(timer); }
  }

  // status: ok, offline (no answer), login (401), wrong_user, server (5xx or RETRY)
  async function send() {
    const tally = { status: 'ok', sent: 0, conflict: 0, rejected: 0, tried: 0 }, tried = new Set();
    let size = BATCH;
    await forgetOldSent();
    for (;;) {
      const me = await cached('session');
      if (!me) break;
      const batch = (await list()).filter(op => op.state === 'PENDING' && op.captured_by === me.username && !tried.has(op.op_id)).slice(0, size);
      if (!batch.length) break;
      const answer = await post(batch.map(op => Object.fromEntries(WIRE.map(k => [k, op[k]]))));
      if (answer.tooLarge && size > 1) { size = Math.ceil(size / 2); continue; }
      batch.forEach(op => tried.add(op.op_id));
      tally.tried += batch.length;
      await settle(batch, answer.results || [], tally);
      say('queue');
      if (answer.status !== 'ok') { tally.status = answer.status; break; }
    }
    return tally;
  }

  let running = null, again = false;
  function sync() {
    if (running) { again = true; return running; }
    running = (async () => {
      let total;
      do {
        again = false;
        const one = navigator.locks ? await navigator.locks.request('flood-sync', send) : await send();
        total = total ? { ...one, sent: total.sent + one.sent, conflict: total.conflict + one.conflict,
          rejected: total.rejected + one.rejected, tried: total.tried + one.tried } : one;
      } while (again && total.status === 'ok');
      return total;
    })().finally(() => { running = null; });
    return running;
  }

  window.Store = {
    enqueue, list, sync, dismiss,
    saveSnapshot: s => cache('snapshot:' + s.me.username, { ...s, received_at: new Date().toISOString() }),
    loadSnapshot: async () => { const me = await cached('session'); return me ? cached('snapshot:' + me.username) : null; },
    session: () => cached('session'),
    // Leaving also removes that person's copy of the data. Their queue always stays.
    setSession: async s => {
      const before = s ? null : await cached('session');
      await transact(['cache'], 'readwrite', tx => {
        const caches = tx.objectStore('cache');
        if (s) caches.put({ name: 'session', value: { username: s.username, roles: s.roles } });
        else { caches.delete('session'); if (before) caches.delete('snapshot:' + before.username); }
      });
      say('session');
    },
    uuid, onChange: listener => { if (channel) channel.onmessage = event => listener(event.data); },
  };
})();
