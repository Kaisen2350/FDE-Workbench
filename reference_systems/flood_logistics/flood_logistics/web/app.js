// Operator screens. Data reaches the page only through h(), which writes text and never HTML.
(() => {
'use strict';

// ---------- State ----------
const S = { me: null, snap: null, queue: [], online: navigator.onLine, login: null, dirty: false, busy: false, report: null, history: {}, more: {}, noticeAt: null };
const $ = id => document.getElementById(id);
const ROLES = { // same table as docs/architecture/API_CONTRACTS.md; the server is the one that decides
  'request.create': 'INTAKE VERIFIER COORDINATOR FIELD', 'request.update': 'INTAKE VERIFIER COORDINATOR FIELD',
  'request.decide_duplicate': 'VERIFIER', 'request.verify': 'VERIFIER', 'request.reject': 'VERIFIER',
  'request.assign_owner': 'COORDINATOR', 'request.close_unmet': 'COORDINATOR', 'site.create': 'ADMIN COORDINATOR',
  'site.check': 'VERIFIER FIELD COORDINATOR', 'site.set_authorization': 'VERIFIER', 'route.report': 'FIELD VERIFIER COORDINATOR',
  'item.create': 'ADMIN WAREHOUSE', 'lot.receive': 'WAREHOUSE', 'lot.adjust': 'WAREHOUSE', 'lot.set_status': 'WAREHOUSE',
  'allocation.propose': 'COORDINATOR', 'allocation.authorize': 'APPROVER', 'allocation.reject': 'APPROVER',
  'allocation.release': 'COORDINATOR APPROVER', 'vehicle.create': 'ADMIN COORDINATOR', 'vehicle.set_status': 'COORDINATOR WAREHOUSE',
  'dispatch.plan': 'COORDINATOR', 'dispatch.authorize': 'APPROVER', 'dispatch.cancel': 'COORDINATOR APPROVER',
  'dispatch.depart': 'FIELD WAREHOUSE', 'dispatch.fail': 'FIELD COORDINATOR', 'dispatch.record_cost': 'COORDINATOR',
  'delivery.report': 'FIELD', 'delivery.add_evidence': 'FIELD VERIFIER COORDINATOR', 'delivery.choose': 'VERIFIER',
  'delivery.verify': 'VERIFIER', 'goods.account': 'WAREHOUSE', 'exception.resolve': 'COORDINATOR',
  'conflict.resolve': 'VERIFIER COORDINATOR', 'organization.create': 'ADMIN',
  'read.requests': 'INTAKE VERIFIER WAREHOUSE COORDINATOR APPROVER AUDITOR', 'read.report': 'COORDINATOR AUDITOR', 'read.audit': 'AUDITOR',
  'import.lots': 'WAREHOUSE', 'import.requests': 'INTAKE COORDINATOR',
};
const has = role => Boolean(S.me && S.me.roles.includes(role));
const can = action => ROLES[action].split(' ').some(has);
const onlyField = () => S.me.roles.length === 1 && has('FIELD');

// ---------- Words ----------
const ROLE = { INTAKE: 'Carga de pedidos', VERIFIER: 'Verificación', WAREHOUSE: 'Depósito', COORDINATOR: 'Coordinación', APPROVER: 'Autorización', FIELD: 'Campo', AUDITOR: 'Auditoría', ADMIN: 'Administración' };
const URGENCY = { CRITICAL: 'Crítica', HIGH: 'Alta', NORMAL: 'Normal' };
const CHANNEL = { PHONE: 'Llamada', MESSAGE: 'Mensaje', LIST: 'Lista o planilla', IN_PERSON: 'En persona' };
const SITE = { OPEN: 'Abierto', FULL: 'Lleno, pero funciona', EVACUATED: 'Evacuado', CLOSED: 'Cerrado', UNKNOWN: 'No se sabe' };
const MUNICIPAL = { ENABLED: 'Habilitado por la municipalidad', NOT_ENABLED: 'No habilitado', PENDING: 'En trámite', UNKNOWN: 'Sin dato' };
const ROUTE = { PASSABLE: 'Se puede pasar', RESTRICTED: 'Paso con restricciones', CLOSED: 'Cerrada' };
const ASSESS = {
  NO_REPORTS: 'Nadie informó sobre esta ruta', STALE: 'Solo hay informes viejos', CONFLICTING: 'Los informes recientes no coinciden',
  REPORTED_PASSABLE: 'Sin verificar: dicen que se puede pasar', REPORTED_RESTRICTED: 'Sin verificar: dicen que hay restricciones', REPORTED_CLOSED: 'Sin verificar: dicen que está cerrada',
};
const RECEIVER = { SITE_COORDINATOR: 'Encargado o encargada del sitio', COMMITTEE_MEMBER: 'Integrante de la comisión', MUNICIPAL_STAFF: 'Personal municipal', OTHER: 'Otro' };
const EVIDENCE = { SIGNED_RECEIPT: 'Recibo firmado', PHOTO_REFERENCE: 'Foto (número o código)', PHONE_CONFIRMATION: 'Confirmación por teléfono', VISUAL_CHECK: 'Comprobación a la vista', DOCUMENT: 'Otro documento' };
const CATEGORY = { FOOD: 'Alimentos', WATER: 'Agua', HYGIENE: 'Higiene', BEDDING: 'Abrigo y cama', SHELTER_MATERIAL: 'Materiales de refugio', OTHER: 'Otro' };
const MODE = { TRUCK: 'Camión', PICKUP: 'Camioneta', BOAT: 'Lancha', AIRCRAFT: 'Aeronave', OTHER: 'Otro' };
const REQUEST = { RECEIVED: 'Sin verificar', VERIFIED: 'Verificado', FULFILLED: 'Entregado completo', CLOSED_UNMET: 'Cerrado sin cubrir', DUPLICATE: 'Duplicado', REJECTED: 'Rechazado' };
const ALLOCATION = { PROPOSED: 'Propuesta', AUTHORIZED: 'Autorizada', DISPATCHED: 'Salió del depósito', SETTLED: 'Rendida', REJECTED: 'Rechazada', RELEASED: 'Liberada' };
const DISPATCH = { PLANNED: 'Planificado', AUTHORIZED: 'Autorizado', IN_TRANSIT: 'En camino', DELIVERY_REPORTED: 'Entrega informada', DELIVERY_CONFLICT: 'Informes distintos', DELIVERED: 'Entregado', DELIVERED_WITH_DISCREPANCY: 'Entregado con diferencia', FAILED: 'No llegó', CANCELLED: 'Cancelado' };
const CONFIRMATION = { REPORTED: 'Sin verificar', DISPUTED: 'En disputa', VERIFIED: 'Verificado', SUPERSEDED: 'Descartado', CORROBORATING: 'Coincide con el primero' };
const LOT = { AVAILABLE: 'Disponible', QUARANTINED: 'En cuarentena', UNAVAILABLE: 'No disponible' };
const VEHICLE = { AVAILABLE: 'Disponible', ASSIGNED: 'Asignado', OUT_OF_SERVICE: 'Fuera de servicio' };
const ENTRY = { PENDING: 'Guardado, sin enviar', SENT: 'Enviado', CONFLICT: 'Hay dos versiones', REJECTED: 'No aceptado' };
const EXCEPTION = {
  POSSIBLE_DUPLICATE: 'Posible duplicado', CONFLICTING_QUANTITY: 'Cantidades que no coinciden', SYNC_CONFLICT: 'Dos versiones', INSUFFICIENT_STOCK: 'Falta stock',
  LOT_UNUSABLE: 'Lote que no se puede usar', DUPLICATE_ALLOCATION: 'Asignación de más', SITE_NOT_ENABLED: 'Sitio no habilitado', CONFLICTING_SITE_CHECK: 'Verificaciones de sitio distintas',
  VEHICLE_UNAVAILABLE: 'Vehículo no disponible', CONFLICTING_ROUTE: 'Informes de ruta distintos', DISPATCH_FAILED: 'Despacho que no llegó', PARTIAL_DELIVERY: 'Entrega incompleta',
  QUANTITY_MISMATCH: 'Se informó más de lo enviado', MISSING_EVIDENCE: 'Falta evidencia', DELIVERY_CONFLICT: 'Informes de entrega distintos', STOCK_DISCREPANCY: 'Diferencia de stock', UNMET_NEED: 'Necesidad sin cubrir',
};
const AT_SOURCE = 'POSSIBLE_DUPLICATE CONFLICTING_QUANTITY SYNC_CONFLICT CONFLICTING_SITE_CHECK DISPATCH_FAILED PARTIAL_DELIVERY DELIVERY_CONFLICT MISSING_EVIDENCE'.split(' ');
const COMMAND = {
  'request.create': 'Registrar pedido', 'request.update': 'Editar pedido', 'request.decide_duplicate': 'Decidir si es duplicado', 'request.verify': 'Verificar pedido',
  'request.reject': 'Rechazar pedido', 'request.assign_owner': 'Cambiar responsable', 'request.close_unmet': 'Cerrar sin cubrir', 'site.create': 'Agregar sitio', 'site.check': 'Verificar sitio',
  'site.set_authorization': 'Registrar habilitación municipal', 'route.report': 'Informar sobre una ruta', 'item.create': 'Agregar artículo', 'lot.receive': 'Recibir mercadería', 'lot.adjust': 'Corregir por conteo',
  'lot.set_status': 'Cambiar estado del lote', 'allocation.propose': 'Proponer asignación', 'allocation.authorize': 'Autorizar asignación', 'allocation.reject': 'Rechazar asignación', 'allocation.release': 'Liberar asignación',
  'vehicle.create': 'Agregar vehículo', 'vehicle.set_status': 'Cambiar estado del vehículo', 'dispatch.plan': 'Planificar despacho', 'dispatch.authorize': 'Autorizar despacho', 'dispatch.cancel': 'Cancelar despacho',
  'dispatch.depart': 'Registrar salida', 'dispatch.fail': 'Informar que no llegó', 'dispatch.record_cost': 'Registrar costo', 'delivery.report': 'Informar entrega', 'delivery.add_evidence': 'Agregar evidencia',
  'delivery.choose': 'Elegir informe de entrega', 'delivery.verify': 'Verificar entrega', 'goods.account': 'Rendir la carga', 'exception.resolve': 'Cerrar problema', 'conflict.resolve': 'Elegir versión', 'organization.create': 'Agregar organización',
  'import.lots': 'Importar existencias', 'import.requests': 'Importar pedidos',
};
const UNIT = { // dimension, size in the smallest unit, singular, plural
  unidad: ['COUNT', 1n, 'unidad', 'unidades'], g: ['MASS', 1n, 'gramo', 'gramos'], kg: ['MASS', 1000n, 'kilo', 'kilos'], ml: ['VOLUME', 1n, 'mililitro', 'mililitros'],
  l: ['VOLUME', 1000n, 'litro', 'litros'], m: ['LENGTH', 1n, 'metro', 'metros'], m2: ['AREA', 1n, 'metro cuadrado', 'metros cuadrados'],
  caja: ['PACK', 0n, 'caja', 'cajas'], bolsa: ['PACK', 0n, 'bolsa', 'bolsas'], paquete: ['PACK', 0n, 'paquete', 'paquetes'], bidon: ['PACK', 0n, 'bidón', 'bidones'], palet: ['PACK', 0n, 'palet', 'palets'],
};
const NO_NAMES = 'No escriba nombres, cédulas ni teléfonos.';

// ---------- Exact quantities: integers scaled by a million, never floating point ----------
const SC = 1000000n;
function D(value) {
  let s = String(value ?? 0);
  if (/e/i.test(s)) s = Number(s).toFixed(6);
  const neg = s.startsWith('-'), [int, frac = ''] = s.replace('-', '').split('.');
  const n = BigInt(int || 0) * SC + BigInt(frac.padEnd(6, '0').slice(0, 6));
  return neg ? -n : n;
}
function plain(n) {
  const a = n < 0n ? -n : n, frac = String(a % SC).padStart(6, '0').replace(/0+$/, '');
  return (n < 0n ? '-' : '') + a / SC + (frac ? '.' + frac : '');
}
function num(value) {
  const [int, frac] = plain(typeof value === 'bigint' ? value : D(value)).split('.');
  return (int.length > 4 ? int.replace(/\B(?=(\d{3})+$)/g, '\u202f') : int) + (frac ? ',' + frac : '');
}
const unitName = (unit, n) => UNIT[unit] ? UNIT[unit][n === SC ? 2 : 3] : unit;
const amount = (value, unit) => { const n = typeof value === 'bigint' ? value : D(value); return num(n) + '\u00a0' + unitName(unit, n); };
// "800 litros (40 bidones)" when it is a whole number of packs
function base(value, item) {
  const n = typeof value === 'bigint' ? value : D(value);
  const pack = n > 0n && Object.entries(item.packs || {}).find(([, size]) => D(size) > 0n && n % D(size) === 0n);
  return amount(n, item.base_unit) + (pack ? ` (${amount(n / D(pack[1]) * SC, pack[0])})` : '');
}
function toBase(value, unit, item) {
  if (!item || !UNIT[unit] || !UNIT[item.base_unit]) return null;
  const n = D(value);
  if (UNIT[unit][0] === 'PACK') return item.packs && item.packs[unit] ? n * D(item.packs[unit]) / SC : null;
  return UNIT[unit][0] === UNIT[item.base_unit][0] ? n * UNIT[unit][1] / UNIT[item.base_unit][1] : null;
}
const badBase = (n, item) => n === null ? 'Esa unidad no sirve para este artículo.' : n % 1000n ? 'La cantidad admite hasta tres decimales.' : item.base_unit === 'unidad' && n % SC ? 'Las unidades se cuentan en números enteros.' : null;
// 12,5 and 12.5 are clear. 1.500 is not: it may be 1500 or one and a half.
function parseAmount(text) {
  const s = text.trim().replace(/\s/g, '');
  if (!s) return { error: 'Complete la cantidad.' };
  if (/^[1-9]\d{0,2}(\.\d{3})+(,\d+)?$/.test(s)) return { error: 'No queda claro qué cantidad es. Escriba los miles sin punto (1500) y los decimales con coma (1,5).' };
  if (!/^\d{1,10}([.,]\d{1,3})?$/.test(s)) return { error: 'Escriba solo un número, por ejemplo 1500 o 12,5.' };
  const n = D(s.replace(',', '.'));
  return n > 1000000000n * SC ? { error: 'El número es demasiado grande.' } : { value: plain(n) };
}
const typed = value => plain(D(value)).replace('.', ',');

// Same patterns as domain/privacy.py, so an offline entry is not refused hours later
const PERSONAL = [/[\w.+-]+@[\w-]+\.\w+/, /(^|\D)(\+?595|0)[\s.()-]*9\d{2}([\s.()-]*\d){6}(?!\d)/, /(^|[^\d.])\d{1,2}\.\d{3}\.\d{3}(?![\d.])/, /(^|[^\wáéíóúñ])(c\.?\s?i\.?|c[eé]dula|ruc)[^\wáéíóúñ]{0,12}\d([\s.]?\d){4,}/i, /(^|[^\w-])[1-9]\d{6}(?!\d)/];
const MONEY = /(^|[^\w])(gs\.?|₲|pyg)\s*[1-9][\d.]*|(^|[^\w])[1-9][\d.]*\s*(de\s+)?(gs(?!\w)|₲|guaran[ií]es)/gi;
const personal = text => PERSONAL.some(p => p.test(text.replace(MONEY, ' '))) ? 'Parece haber una cédula, un teléfono o un correo. Quítelo y use una referencia sin datos personales.' : null;

// ---------- Time: always Paraguay, UTC-3 ----------
const two = n => String(n).padStart(2, '0');
const local = value => new Date(new Date(value).getTime() - 3 * 36e5);
const clock = value => { const d = local(value); return two(d.getUTCHours()) + ':' + two(d.getUTCMinutes()); };
const when = value => { if (!value) return '—'; const d = local(value); return `${two(d.getUTCDate())}/${two(d.getUTCMonth() + 1)}/${d.getUTCFullYear()} ${clock(value)}`; };
const day = value => value ? value.split('-').reverse().join('/') : '—';
const today = () => local(Date.now()).toISOString().slice(0, 10);
const hoursSince = value => (Date.now() - new Date(value).getTime()) / 36e5;
function ago(value) {
  const m = Math.max(0, Math.round(hoursSince(value) * 60));
  return m < 1 ? 'recién' : m < 60 ? `hace ${m} min` : m < 2880 ? `hace ${Math.round(m / 60)} h` : `hace ${Math.round(m / 1440)} días`;
}

// ---------- Page building ----------
function h(tag, props, ...kids) {
  const el = document.createElement(tag);
  for (const [key, value] of Object.entries(props || {})) {
    if (value === null || value === undefined || value === false) continue;
    if (key.startsWith('on')) el.addEventListener(key.slice(2), value);
    else if (key === 'test') el.dataset.testid = value;
    else if (key === 'value') el.value = value;
    else el.setAttribute(key === 'cls' ? 'class' : key, value === true ? '' : value);
  }
  el.append(...kids.flat(Infinity).filter(k => k !== null && k !== undefined && k !== false && k !== ''));
  return el;
}
const enc = encodeURIComponent;
const para = (...kids) => h('p', null, kids), hint = text => h('p', { cls: 'hint' }, text), strong = (...kids) => h('strong', null, kids);
const go = hash => { if (location.hash === hash) show(true); else location.hash = hash; };
const title = (text, ...extra) => h('div', { cls: 'title' }, h('h1', { tabindex: '-1' }, text), extra);
const back = (href, text) => h('p', { cls: 'back' }, h('a', { href }, '‹ ' + text));
const section = (name, ...kids) => { const body = kids.flat(Infinity).filter(Boolean); return body.length ? h('section', null, h('h2', null, name), body) : null; };
const facts = pairs => h('dl', { cls: 'facts' }, pairs.filter(p => p && p[1] !== null && p[1] !== undefined && p[1] !== '' && p[1] !== false).map(([k, v]) => h('div', null, h('dt', null, k), h('dd', null, v))));
const tag = (text, tone) => h('span', { cls: 'tag ' + (tone || '') }, text);
const none = text => h('p', { cls: 'none' }, text);
const note = (text, tone, ...more) => h('p', { cls: 'note ' + (tone || '') }, text, more);
const row = (href, test, name, tags, ...lines) => h('li', null, h('a', { href, cls: 'row', test }, h('span', { cls: 'row-top' }, strong(name), tags), lines.flat().filter(Boolean).map(l => h('span', { cls: 'row-line' }, l))));
const act = (command, target, label, tone) => can(command) ? h('a', { href: `#/hacer/${command}/${target.map(enc).join('/')}`, cls: 'button ' + (tone || ''), test: 'action-' + command }, label || COMMAND[command]) : null;
const actions = (...buttons) => { const list = buttons.flat().filter(Boolean); return list.length ? h('div', { cls: 'actions' }, list) : null; };
function many(key, items, render, size = 50) {
  const shown = items.slice(0, S.more[key] || size);
  return [h('ul', { cls: 'rows' }, shown.map(render)), shown.length < items.length && h('button', { type: 'button', cls: 'quiet', onclick: () => { S.more[key] = shown.length + size; show(); } }, `Mostrar más (faltan ${items.length - shown.length})`)];
}
function notify(text, tone = 'ok', link) {
  $('notice').className = 'notice ' + tone;
  $('notice').replaceChildren(h('span', null, tone === 'bad' ? 'Atención: ' : '', text, link ? [' ', h('a', { href: link[0] }, link[1])] : null),
    h('button', { type: 'button', cls: 'close', 'aria-label': 'Cerrar mensaje', onclick: quiet }, '×'));
  S.noticeAt = location.hash;
}
function quiet() { $('notice').replaceChildren(); $('notice').className = ''; S.noticeAt = null; }

// ---------- Reading the last copy ----------
const all = name => S.snap && S.snap[name] || [];
const find = (name, id) => all(name).find(x => x.id === id);
const item = id => find('items', id) || { id, name: id, base_unit: '', packs: {} };
const siteName = id => (find('sites', id) || { name: id }).name;
const orgName = id => (find('organizations', id) || { name: id }).name;
const open = (kinds, refs) => all('exceptions').filter(e => e.state === 'OPEN' && kinds.includes(e.kind) && Object.entries(refs).every(([k, v]) => e.refs[k] === v));
const policy = () => S.snap.policy;
const mine = op => op.captured_by === S.me.username;
const waiting = (command, key, id) => S.queue.find(op => op.command === command && op.state === 'PENDING' && op.payload[key] === id);
const requestId = op => 'PED-' + op.op_id.replace(/-/g, '').slice(0, 12).toUpperCase();
const linesText = lines => lines.map(l => `${item(l.item_id).name}: ${amount(l.amount, l.unit)}`).join(' · ');
const freshSite = site => Boolean(site.current_check) && hoursSince(site.current_check.observed_at) <= policy().site_check_hours;
const place = l => [l.description.toLowerCase().split(/\s+/).join(' ').trim(), l.latitude ?? null, l.longitude ?? null].join('|');
const routeInfo = route => all('routes').find(r => r.route === route);
const dispatchLines = d => d.allocation_ids.map(id => find('allocations', id)).filter(Boolean);
const loadText = d => dispatchLines(d).map(a => `${item(a.item_id).name}: ${base(a.base_amount, item(a.item_id))}`);
const missing = a => D(a.base_amount) - D(a.delivered) - D(a.returned) - D(a.lost);
const reportsOf = d => all('confirmations').filter(c => c.dispatch_id === d.id).sort((a, b) => a.captured_at.localeCompare(b.captured_at));
const evidenceOf = c => all('evidence').filter(e => e.confirmation_id === c.id);
const evidenceText = e => `${EVIDENCE[e.kind]}: ${e.reference}${e.description ? ' · ' + e.description : ''}`;
const ownRequest = r => r.created_by === S.me.username && policy().require_two_people;
const duplicateOpen = r => Boolean(r.possible_duplicate_of) && r.state === 'RECEIVED' && open(['POSSIBLE_DUPLICATE', 'CONFLICTING_QUANTITY'], { request_id: r.id }).length > 0;
const conflictOf = id => all('conflicts').find(c => c.record_id === id);
const tone = {
  CRITICAL: 'bad', HIGH: 'warn', RECEIVED: 'warn', VERIFIED: 'good', FULFILLED: 'good', CLOSED_UNMET: 'bad', PLANNED: 'warn', PROPOSED: 'warn', AUTHORIZED: 'good', DELIVERY_REPORTED: 'warn', DELIVERED: 'good', DELIVERY_CONFLICT: 'bad',
  FAILED: 'bad', DELIVERED_WITH_DISCREPANCY: 'warn', DISPUTED: 'bad', REPORTED: 'warn', PENDING: 'warn', SENT: 'good', CONFLICT: 'bad', AVAILABLE: 'good', QUARANTINED: 'warn', UNAVAILABLE: 'bad', OUT_OF_SERVICE: 'bad',
};

// Requests still only on this device, shown together with the others
function localRequests() {
  const known = new Set(all('requests').map(r => r.id));
  return S.queue.filter(op => op.command === 'request.create' && mine(op) && (op.state === 'PENDING' || op.state === 'SENT') && !known.has(requestId(op)))
    .map(op => ({ ...op.payload, id: requestId(op), op, state: 'RECEIVED', captured_at: op.captured_at })).reverse();
}
// What would stop this dispatch today. A hint: the server decides.
const AGAIN = 'Hay que autorizar de nuevo.';
function blockers(d) {
  const site = find('sites', d.shelter_id), out = [], route = routeInfo(d.route), vehicle = find('vehicles', d.vehicle_id);
  if (site) {
    if (open(['CONFLICTING_SITE_CHECK'], { shelter_id: site.id }).length) out.push('Hay verificaciones del sitio que no coinciden. Hace falta una nueva.');
    if (!freshSite(site)) out.push(`Falta verificar el sitio en las últimas ${policy().site_check_hours} horas.`);
    else if (!['OPEN', 'FULL'].includes(site.current_check.status)) out.push(`La última verificación dice que el sitio está: ${SITE[site.current_check.status]}.`);
    const approved = d.state === 'AUTHORIZED' && site.checks.find(c => c.id === d.approved_check_id);
    if (approved && place(approved.location) !== place(site.current_check.location)) out.push('El sitio cambió de lugar. ' + AGAIN);
  }
  if (route && route.assessment === 'REPORTED_CLOSED') out.push('Hay informes, sin verificar, de que la ruta está cerrada.');
  else if (d.state === 'AUTHORIZED' && route && d.route_decision && ![d.route_decision.assessment, 'REPORTED_PASSABLE'].includes(route.assessment)) out.push('Los informes de la ruta cambiaron. ' + AGAIN);
  if (vehicle && vehicle.state === 'OUT_OF_SERVICE') out.push('El vehículo está fuera de servicio.');
  return out;
}

// ---------- Network ----------
async function api(path, options = {}) {
  const abort = new AbortController(), timer = setTimeout(() => abort.abort(), options.timeout || 25000);
  let response, body = null;
  try {
    response = await fetch(path, { method: options.method || 'GET', headers: { 'x-flood-client': '1', ...(options.json ? { 'content-type': 'application/json' } : {}) },
      body: options.json ? JSON.stringify(options.json) : options.body, credentials: 'same-origin', cache: 'no-store', redirect: 'error', signal: abort.signal });
    if (response.ok && options.blob) body = await response.blob();
    else if ((response.headers.get('content-type') || '').includes('json')) body = await response.json();
  } catch (error) { response = null; } finally { clearTimeout(timer); }
  if (!response || response.ok && !body) {
    setOnline(false);
    throw { code: 'NO_ANSWER', message: 'No hubo respuesta del sistema. Lo que escribió sigue acá. Cuando haya conexión toque de nuevo: no se va a duplicar.' };
  }
  setOnline(true);
  if (response.ok) return body;
  if (response.status === 401 && path !== '/api/login') { needLogin('expired'); throw { code: 'LOGIN_REQUIRED', message: 'Su sesión venció. Inicie sesión y vuelva a intentar.' }; }
  if (response.status >= 500 || !body || !body.message) throw { code: 'SERVER', message: 'El sistema tuvo un error. Lo que escribió sigue acá. Intente de nuevo en un momento.' };
  throw body;
}
const send = (command, payload, op_id, base_version = null) => api('/api/commands', { method: 'POST', json: { op_id, command, payload, base_version } });
function setOnline(value) { value = value && navigator.onLine; if (S.online !== value) { S.online = value; status(); } }
function needLogin(reason) {
  if (S.login === reason || !S.me) return;
  S.login = reason;
  if (S.dirty) { status(); return; } // never take a half-filled form away
  if (location.hash === '#/entrar') show(); else { S.after = location.hash; go('#/entrar'); }
}
async function readQueue() { try { S.queue = await Store.list(); } catch (error) { /* keep the last list */ } }
const comparable = s => s && JSON.stringify({ ...s, generated_at: 0, received_at: 0 });
async function refresh() {
  if (!S.me) return false;
  let snap;
  try { snap = await api('/api/snapshot'); } catch (error) { return false; }
  if (!S.me) return false;
  if (snap.me.username !== S.me.username) { needLogin('other'); return false; }
  const changed = comparable(snap) !== comparable(S.snap), rolesChanged = snap.me.roles.join() !== S.me.roles.join();
  S.snap = { ...snap, received_at: new Date().toISOString() };
  S.login = null;
  try {
    await Store.saveSnapshot(snap);
    if (rolesChanged) { S.me = snap.me; await Store.setSession(S.me); }
  } catch (error) { notify('Este equipo no pudo guardar los datos para trabajar sin conexión. Libere espacio.', 'bad'); }
  if (changed) redraw(); else status();
  return true;
}

let timer = null, delay = 5000, round = null;
function schedule(ms) { clearTimeout(timer); timer = setTimeout(tick, ms * (0.9 + Math.random() * 0.2)); }
// Sends the queue, then brings fresh data. Runs on start, on reconnection, on return, after each save and on a timer.
function tick() {
  if (!S.me) return Promise.resolve();
  if (round) return round.then(() => S.online && !S.login && S.queue.some(op => op.state === 'PENDING' && !op.attempts && mine(op)) ? tick() : null);
  round = work().finally(() => { round = null; });
  return round;
}
async function work() {
  clearTimeout(timer);
  S.busy = true; status();
  let result = { status: 'offline', tried: 0 };
  try { result = await Store.sync(); } catch (error) { console.error(error); /* the queue is untouched; the timer tries again */ }
  await readQueue();
  if (result.tried) setOnline(result.status !== 'offline');
  if (result.status === 'login') needLogin('expired');
  if (result.status === 'wrong_user') needLogin('other');
  S.trouble = result.status === 'server';
  const ok = ['ok', 'server'].includes(result.status) && await refresh() && !S.trouble;
  S.busy = false;
  if (result.rejected || result.conflict) {
    redraw();
    notify(result.conflict ? 'Lo que hay en el sistema es distinto. Se guardaron las dos versiones y alguien debe elegir.' : 'El sistema no aceptó un registro. Sigue guardado en este equipo.', 'bad', ['#/cola', 'Ver']);
  } else if (result.sent) { redraw(); notify(result.sent === 1 ? 'Guardado y recibido por el sistema.' : `El sistema recibió ${result.sent} registros.`); }
  status();
  delay = ok ? 5000 : Math.min(delay * 2, 300000);
  schedule(ok ? 90000 : delay);
}
function kick() { delay = 5000; return tick(); }

// Offline-capable commands: on disk first, then the network. `then` gives the next screen.
async function saveLocal(command, payload, version, then) {
  const session = await Store.session().catch(() => null);
  if (session && session.username !== S.me.username) throw { message: 'NO se guardó: otra persona inició sesión en este equipo. Anote lo que necesite y vuelva a abrir la aplicación.' };
  let op;
  try { op = await Store.enqueue(command, payload, version); } catch (error) {
    throw { message: 'NO se guardó: este equipo no pudo escribir los datos. No cierre esta pantalla. Libere espacio e intente de nuevo. Mientras tanto, anote en papel.' };
  }
  await readQueue();
  if (!S.queue.some(x => x.op_id === op.op_id)) S.queue.push(op);
  S.dirty = false;
  go(then(op));
  notify(S.online ? 'Guardado en este equipo. Enviando…' : 'Guardado en este equipo. Se enviará solo cuando haya conexión.');
  kick();
}

// ---------- Forms ----------
// This version refuses real data (synthetic_gate.py). Checked here too, so an offline entry is not refused hours later.
const INVENTED = v => !v || /(?<!\p{L})(demo|fictici[oa]s?|inventad[oa]s?)(?!\p{L})/iu.test(v) ? null : 'Esta versión solo acepta datos inventados. Agregue «ficticio» o «demo».';
let serial = 0;
// kind: text, area, ref, id, amount, integer, date, select, check
function field(name, label, kind = 'text', spec = {}) {
  const id = 'f' + (++serial), f = {}, common = { id, name, 'aria-describedby': `${id}h ${id}e`, onchange: spec.onchange };
  if (kind === 'select') {
    const only = spec.options.length === 1 && !spec.optional && !spec.options[0][2];
    f.input = h('select', common, only ? null : h('option', { value: '' }, spec.blank || 'Elija…'), spec.options.map(([v, l, off]) => h('option', { value: v, disabled: off }, l)));
    f.input.value = only ? spec.options[0][0] : spec.value ?? '';
    if (f.input.selectedIndex < 0) f.input.value = '';
  } else if (kind === 'area') f.input = h('textarea', { ...common, rows: 3, maxlength: 500, value: spec.value });
  else if (kind === 'check') { f.input = h('input', { ...common, type: 'checkbox' }); f.input.checked = Boolean(spec.value); }
  else {
    const list = spec.list && spec.list.length && h('datalist', { id: id + 'l' }, spec.list.map(v => h('option', { value: v })));
    f.input = h('input', { ...common, type: kind === 'date' ? 'date' : 'text', inputmode: { amount: 'decimal', integer: 'numeric' }[kind], autocomplete: 'off', list: list && id + 'l',
      maxlength: kind === 'date' ? null : ['ref', 'id'].includes(kind) ? 80 : 500, autocapitalize: ['ref', 'id'].includes(kind) ? 'characters' : null, value: spec.value });
    f.extra = list || null;
  }
  const tip = [spec.hint, ['ref', 'id'].includes(kind) ? 'Sin espacios.' : null, spec.private && NO_NAMES].filter(Boolean).join(' ');
  f.error = h('span', { id: id + 'e', cls: 'error' });
  const caption = h('label', { for: id }, label, spec.optional ? h('span', { cls: 'optional' }, ' (opcional)') : null), help = tip ? h('span', { id: id + 'h', cls: 'hint' }, tip) : null;
  f.node = kind === 'check' ? h('div', { cls: 'field check' }, f.input, h('div', null, caption, help, f.error)) : h('div', { cls: 'field' }, caption, help, f.input, f.extra, f.error);
  f.fail = message => { f.error.textContent = message || ''; if (message) f.input.setAttribute('aria-invalid', 'true'); else f.input.removeAttribute('aria-invalid'); return message ? f.input : null; };
  // Puts the value in `out` and returns the input to correct, if any
  f.read = out => {
    let value = kind === 'check' ? f.input.checked : f.input.value.trim(), problem = null;
    if (kind === 'ref' || kind === 'id') f.input.value = value = value.replace(/\s+/g, '-');
    if (kind === 'check') problem = spec.must && !value ? spec.must : null;
    else if (!value) { problem = spec.optional ? null : 'Complete este dato.'; value = null; }
    else if (kind === 'amount' || kind === 'integer') {
      const parsed = parseAmount(value);
      value = parsed.value;
      problem = parsed.error || spec.item && badBase(D(value), spec.item) || (spec.positive && D(value) === 0n ? 'Tiene que ser más que cero.' : null) || (kind === 'integer' && D(value) % SC ? 'Escriba un número entero.' : null);
    } else if (kind === 'ref' && !/^[A-Za-z0-9ÁÉÍÓÚÑáéíóúñ._:/-]+$/.test(value)) problem = 'Use solo letras, números, guion, punto o barra.';
    else if (kind === 'id' && !/^[A-Za-z0-9._:-]+$/.test(value)) problem = 'Use solo letras sin acento, números, guion o punto.';
    else if (['area', 'text', 'ref'].includes(kind)) problem = personal(value);
    if (!problem && spec.test && value !== null) problem = spec.test(value);
    out[name] = value;
    return f.fail(problem);
  };
  return f;
}
const rule = read => ({ node: h('span', { hidden: true }), read }); // a check across several fields
const options = map => Object.entries(map);

// fields: field(), a plain element, or anything with {node, read}
function form({ fields, submit, test, saveTest, needsNetwork, save, danger }) {
  const op_id = Store.uuid(), error = h('p', { cls: 'form-error', role: 'alert' }), touched = () => { S.dirty = true; };
  const button = h('button', { type: 'submit', cls: 'primary' + (danger ? ' danger' : ''), test: saveTest || 'action-submit' }, submit);
  let busy = false;
  const parts = fields.flat(Infinity).filter(Boolean);
  return h('form', { novalidate: true, test, oninput: touched, onchange: touched, onsubmit: async event => {
    event.preventDefault();
    if (busy) return;
    const values = {}, wrong = parts.map(p => p.read && p.read(values)).filter(Boolean);
    error.textContent = wrong.length ? 'Falta corregir lo marcado.' : '';
    if (wrong.length) { wrong[0].focus(); return; }
    busy = true; button.disabled = true; button.textContent = 'Guardando…';
    try { await save(values, op_id); } catch (refusal) {
      if (refusal instanceof Error) console.error(refusal);
      const text = refusal.code === 'OPERATION_REUSED' ? 'El primer intento sí se guardó. Vuelva atrás y revise antes de cargar otra vez.' : refusal instanceof Error || !refusal.message ? 'No se pudo guardar. Intente de nuevo.' : refusal.message;
      error.textContent = text;
      notify(text, 'bad');
    } finally { busy = false; button.disabled = false; button.textContent = submit; }
  } }, needsNetwork && !S.online ? note('Esto necesita conexión. Puede completar los datos y guardar cuando vuelva.', 'warn') : null,
  parts.map(p => p.node || p), error, h('div', { cls: 'actions' }, button));
}
// Online command as a form: send, bring fresh data, go on
const online = (command, spec) => form({ needsNetwork: true, danger: RISKY.includes(command), submit: spec.submit || COMMAND[command], ...spec, save: async (values, op_id) => {
  let result;
  try { result = await send(command, spec.payload(values), op_id, spec.version); } catch (refusal) { if (spec.refused) spec.refused(refusal); if (refusal.code !== 'NO_ANSWER') refresh(); throw refusal; }
  S.dirty = false;
  await refresh();
  go(typeof spec.then === 'function' ? spec.then(result) : spec.then);
  notify(spec.done || 'Listo: ' + COMMAND[command].toLowerCase() + '.');
} });
const run = spec => (command, record) => online(command, { ...spec, version: record && record.version }); // the version on screen
const reason = (label = 'Motivo') => field('reason', label, 'area', { private: true });

function unitChoices(it) {
  if (!it) return [];
  const dimension = UNIT[it.base_unit][0];
  return [[it.base_unit, UNIT[it.base_unit][2]], ...Object.keys(UNIT).filter(u => UNIT[u][0] === dimension && u !== it.base_unit).map(u => [u, UNIT[u][2]]),
    ...Object.entries(it.packs).map(([u, size]) => [u, `${UNIT[u][2]} (${amount(size, it.base_unit)})`])];
}
// Amount and unit together, with the converted quantity shown
function quantity(getItem, start = {}, limit) {
  const shown = h('p', { cls: 'converted', 'aria-live': 'polite' }), holder = h('div', { cls: 'pair' });
  const howMuch = field('amount', 'Cantidad', 'amount', { positive: true, value: start.amount && typed(start.amount) });
  let unit = null;
  const update = () => {
    const it = getItem(), n = parseAmount(howMuch.input.value), converted = it && unit.input.value && n.value ? toBase(n.value, unit.input.value, it) : null;
    shown.textContent = converted === null ? '' : badBase(converted, it) || '= ' + amount(converted, it.base_unit);
  };
  const setItem = value => {
    const next = field('unit', 'Unidad', 'select', { options: unitChoices(getItem()), blank: getItem() ? 'Elija…' : 'Primero el artículo', value });
    if (unit) unit.node.replaceWith(next.node); else holder.append(howMuch.node, next.node);
    unit = next;
    unit.input.addEventListener('change', update);
    update();
  };
  setItem(start.unit);
  howMuch.input.addEventListener('input', update);
  return { node: h('div', null, holder, shown), setItem, read: out => {
    const wrong = [howMuch.read(out), unit.read(out)].find(Boolean);
    if (wrong) return wrong;
    const n = toBase(out.amount, out.unit, getItem());
    return howMuch.fail(badBase(n, getItem()) || limit && limit(n));
  } };
}
function requestLines(start) {
  const rows = [], box = h('div');
  const renumber = () => rows.forEach((r, i) => { r.legend.textContent = rows.length > 1 ? `Artículo ${i + 1}` : 'Qué hace falta'; r.remove.hidden = rows.length === 1; });
  const add = line => {
    const r = { legend: h('legend') }, inside = h('p', { cls: 'hint' }), chosen = () => find('items', r.it.input.value);
    const contents = () => { const it = chosen(); inside.textContent = it && it.contents ? 'Contiene: ' + it.contents : ''; };
    r.it = field('item_id', 'Artículo', 'select', { options: all('items').map(i => [i.id, i.name]), value: line.item_id, onchange: () => { r.q.setItem(); contents(); } });
    r.q = quantity(chosen, line);
    contents();
    r.remove = h('button', { type: 'button', cls: 'quiet', onclick: () => { rows.splice(rows.indexOf(r), 1); r.node.remove(); renumber(); S.dirty = true; } }, 'Quitar este artículo');
    r.node = h('fieldset', { cls: 'line' }, r.legend, r.it.node, inside, r.q.node, r.remove);
    rows.push(r); box.append(r.node); renumber();
    return r;
  };
  start.forEach(add);
  return { node: h('div', null, box, h('button', { type: 'button', test: 'add-line', onclick: () => { if (rows.length < 30) add({}).it.input.focus(); S.dirty = true; } }, '+ Agregar otro artículo')), read: out => {
    const seen = new Set(), wrong = [];
    out.lines = rows.map(r => {
      const line = {}, badItem = r.it.read(line) || (seen.has(line.item_id) ? r.it.fail('Este artículo ya está en el pedido. Sume las cantidades.') : null);
      seen.add(line.item_id);
      wrong.push(badItem, r.q.read(line));
      return line;
    });
    return wrong.find(Boolean) || null;
  } };
}

// ---------- Login ----------
function loginView() {
  const waitingBy = {};
  S.queue.filter(op => op.state === 'PENDING').forEach(op => { waitingBy[op.captured_by] = (waitingBy[op.captured_by] || 0) + 1; });
  const waitingText = Object.entries(waitingBy).map(([who, n]) => `${n} de ${who}`).join(', ');
  const user = h('input', { id: 'user', name: 'username', autocomplete: 'username', autocapitalize: 'none', spellcheck: 'false', test: 'login-user', value: S.me ? S.me.username : null });
  const password = h('input', { id: 'password', name: 'password', type: 'password', autocomplete: 'current-password', test: 'login-password' });
  const error = h('p', { cls: 'form-error', role: 'alert' }), button = h('button', { cls: 'primary', test: 'login-submit' }, 'Entrar');
  return h('div', { cls: 'narrow' }, title(S.login ? 'Vuelva a iniciar sesión' : 'Iniciar sesión'),
    S.login && note(S.login === 'other' ? `En este navegador entró otra persona. Inicie sesión como ${S.me.username} para enviar lo suyo.` : 'Su sesión venció. No se perdió nada.', 'warn'),
    waitingText && note(`En este equipo hay registros guardados sin enviar: ${waitingText}. Se envían cuando entra quien los cargó.`, 'warn'),
    !S.online && note(S.me ? 'No hay conexión.' : 'No hay conexión. Para entrar hace falta conexión.', 'warn'),
    h('form', { novalidate: true, onsubmit: async event => {
      event.preventDefault();
      if (button.disabled) return;
      button.disabled = true; error.textContent = '';
      try {
        const me = await api('/api/login', { method: 'POST', json: { username: user.value.trim(), password: password.value } }), same = S.me && S.me.username === me.username;
        let stored = true;
        try { await Store.setSession(me); } catch (failure) { stored = false; }
        S.me = me; S.login = null;
        if (!same) { S.snap = await Store.loadSnapshot().catch(() => null); S.report = null; S.history = {}; }
        go(same && S.after && S.after !== '#/entrar' ? S.after : '#/'); // before the data arrives, so it cannot close a form opened meanwhile
        await refresh();
        if (!stored) notify('Este navegador no permite guardar datos. No va a poder trabajar sin conexión.', 'bad');
        kick();
      } catch (refusal) {
        error.textContent = refusal.code === 'NO_ANSWER' ? 'No hay conexión con el sistema.' : refusal.message || 'No se pudo entrar.';
        password.focus();
      } finally { button.disabled = false; }
    } }, h('div', { cls: 'field' }, h('label', { for: 'user' }, 'Usuario'), user), h('div', { cls: 'field' }, h('label', { for: 'password' }, 'Contraseña'), password), error, button),
    S.me && para(h('a', { href: S.after && S.after !== '#/entrar' ? S.after : '#/' }, 'Seguir trabajando sin enviar')));
}

// ---------- Home: what this person must do now ----------
function todo() {
  const groups = [], add = (name, list) => { if (list.length) groups.push([name, list]); };
  const line = (href, name, detail, tags) => ({ href, name, detail, tags });
  const requests = [...all('requests')].sort(byUrgency), dispatches = all('dispatches');
  const reqLine = (r, extra) => line('#/pedidos/' + r.id, siteName(r.shelter_id), [linesText(r.lines), extra], requestTags(r));
  const dLine = (d, extra) => line('#/despachos/' + d.id, siteName(d.shelter_id), [loadText(d).join(' · '), `Ruta ${d.route}`, extra], tag(DISPATCH[d.state], tone[d.state]));
  add('Registros suyos que necesitan atención', S.queue.filter(op => mine(op) && ['CONFLICT', 'REJECTED'].includes(op.state)).map(op => line('#/cola', COMMAND[op.command], [op.answer.message], tag(ENTRY[op.state], 'bad'))));
  if (can('conflict.resolve')) add('Elegir entre dos versiones', all('conflicts').map(c => line('#/conflicto/' + c.id, c.record_id, [`${COMMAND[c.command]}, cargado por ${c.captured_by}`], tag('Dos versiones', 'bad'))));
  if (has('FIELD')) {
    const own = dispatches.filter(d => d.operator === S.me.username);
    add('Informar entrega', own.filter(d => d.state === 'IN_TRANSIT' && !waiting('delivery.report', 'dispatch_id', d.id)).map(d => dLine(d)));
    add('Registrar salida', own.filter(d => d.state === 'AUTHORIZED').map(d => dLine(d, blockers(d)[0])));
    add('Agregar evidencia de la entrega', all('confirmations').filter(c => c.created_by === S.me.username && ['REPORTED', 'DISPUTED'].includes(c.state) && !evidenceOf(c).length).map(c => dLine(find('dispatches', c.dispatch_id))));
  }
  if (has('VERIFIER')) {
    const received = requests.filter(r => r.state === 'RECEIVED' && !conflictOf(r.id));
    add('Decidir si es duplicado', received.filter(duplicateOpen).map(r => reqLine(r)));
    add('Verificar pedidos', received.filter(r => !duplicateOpen(r)).map(r => reqLine(r)));
    add('Elegir informe de entrega', dispatches.filter(d => d.state === 'DELIVERY_CONFLICT').map(d => dLine(d)));
    add('Verificar entregas', dispatches.filter(d => d.state === 'DELIVERY_REPORTED').map(d => dLine(d, reportsOf(d).some(c => c.state === 'REPORTED' && evidenceOf(c).length) ? null : 'Falta evidencia')));
  }
  if (can('site.check')) {
    const wanted = new Set(dispatches.filter(d => ['PLANNED', 'AUTHORIZED'].includes(d.state)).map(d => d.shelter_id));
    if (!onlyField()) requests.filter(r => r.state === 'VERIFIED').forEach(r => wanted.add(r.shelter_id));
    add('Verificar ubicación y estado del sitio', all('sites').filter(s => wanted.has(s.id) && (!freshSite(s) || open(['CONFLICTING_SITE_CHECK'], { shelter_id: s.id }).length) && !waiting('site.check', 'shelter_id', s.id))
      .map(s => line('#/sitios/' + s.id, s.name, [s.current_check ? 'Última verificación: ' + ago(s.current_check.observed_at) : 'Nunca se verificó'])));
  }
  if (has('VERIFIER')) add('Registrar habilitación municipal', all('sites').filter(s => ['UNKNOWN', 'PENDING'].includes(s.municipal_status)).map(s => line('#/sitios/' + s.id, s.name, [MUNICIPAL[s.municipal_status]])));
  if (has('APPROVER')) {
    add('Autorizar asignaciones', all('allocations').filter(a => a.state === 'PROPOSED').map(a => line('#/asignaciones/' + a.id, item(a.item_id).name, [base(a.base_amount, item(a.item_id)), 'Para ' + siteName((find('requests', a.request_id) || {}).shelter_id), ownProposal(a) ? 'La propuso usted: debe autorizar otra persona' : 'Propuesta por ' + a.created_by])));
    add('Autorizar despachos', dispatches.filter(d => d.state === 'PLANNED' || d.state === 'AUTHORIZED' && blockers(d).some(b => b.includes(AGAIN))).map(d => dLine(d, blockers(d)[0])));
  }
  if (has('COORDINATOR')) {
    const uncovered = r => r.lines.filter(l => D(r.progress[l.line_id].uncovered) > 0n), ready = {};
    add('Proponer asignación', requests.filter(r => r.state === 'VERIFIED' && uncovered(r).length).map(r => reqLine(r, 'Falta cubrir: ' + uncovered(r).map(l => `${amount(r.progress[l.line_id].uncovered, item(l.item_id).base_unit)} de ${item(l.item_id).name}`).join(', '))));
    all('allocations').filter(a => a.state === 'AUTHORIZED' && !a.dispatch_id).forEach(a => { const r = find('requests', a.request_id); (ready[r.shelter_id] = ready[r.shelter_id] || []).push(a); });
    add('Planificar despacho', Object.entries(ready).map(([id, list]) => line('#/hacer/dispatch.plan/' + enc(id), siteName(id), [list.map(a => `${item(a.item_id).name}: ${base(a.base_amount, item(a.item_id))}`).join(' · ')])));
    add('Problemas para cerrar', all('exceptions').filter(e => e.state === 'OPEN' && !AT_SOURCE.includes(e.kind)).map(e => line('#/excepciones', EXCEPTION[e.kind], [e.description])));
    add('Registrar costo del viaje', dispatches.filter(d => ['DELIVERED', 'DELIVERED_WITH_DISCREPANCY'].includes(d.state) && !d.cost).map(d => dLine(d)));
  }
  if (has('WAREHOUSE')) {
    if (!has('FIELD')) add('Preparar la carga y registrar la salida', dispatches.filter(d => d.state === 'AUTHORIZED').map(d => dLine(d, blockers(d)[0])));
    add('Rendir la carga que no se entregó', dispatches.filter(toAccount).map(d => dLine(d)));
    add('Apartar mercadería vencida', all('lots').filter(l => l.state === 'AVAILABLE' && l.problem && D(l.on_hand) > 0n).map(l => line('#/existencias/' + l.id, item(l.item_id).name, [l.problem])));
  }
  if (has('INTAKE')) add('Sus pedidos que esperan verificación', requests.filter(r => r.state === 'RECEIVED' && r.created_by === S.me.username).map(r => reqLine(r)));
  if (has('AUDITOR')) add('Pedidos vencidos', requests.filter(r => r.overdue).map(r => reqLine(r)));
  return groups;
}
const ownProposal = a => a.created_by === S.me.username && policy().require_two_people;
const toAccount = d => ['FAILED', 'DELIVERED_WITH_DISCREPANCY'].includes(d.state) && dispatchLines(d).some(a => missing(a) > 0n);
function homeView() {
  const unsent = S.queue.filter(op => op.state === 'PENDING' && mine(op)).length, groups = todo();
  return [title('Qué hacer ahora', h('p', { cls: 'sub' }, S.me.roles.map(r => ROLE[r]).join(', '))),
    can('request.create') && !has('VERIFIER') && para(h('a', { href: '#/pedido-nuevo', cls: 'button primary' }, 'Registrar un pedido')),
    unsent > 0 && note(`${unsent === 1 ? 'Hay 1 registro guardado' : `Hay ${unsent} registros guardados`} en este equipo, sin enviar. `, 'warn', h('a', { href: '#/cola' }, 'Ver')),
    groups.map(([name, list], i) => section(`${name} (${list.length})`, many('home' + i, list, x => row(x.href, null, x.name, x.tags, x.detail), 8))),
    !groups.length && none('No tiene tareas pendientes en este momento.'),
    has('AUDITOR') && para(h('a', { href: '#/informe', cls: 'button' }, 'Ver el informe')),
    has('ADMIN') && para(h('a', { href: '#/config', cls: 'button' }, 'Configurar organizaciones, artículos, vehículos y sitios'))];
}

// ---------- Requests ----------
const LEVEL = { CRITICAL: 0, HIGH: 1, NORMAL: 2 }, active = r => ['RECEIVED', 'VERIFIED'].includes(r.state);
const byUrgency = (a, b) => active(b) - active(a) || LEVEL[a.urgency] - LEVEL[b.urgency] || a.captured_at.localeCompare(b.captured_at);
const requestTags = r => [r.urgency !== 'NORMAL' && tag('Urgencia ' + URGENCY[r.urgency].toLowerCase(), tone[r.urgency]), tag(r.op ? ENTRY[r.op.state] : REQUEST[r.state], tone[r.op ? r.op.state : r.state]), r.overdue && tag('Vencido', 'bad')];
function requestsView() {
  const list = [...localRequests(), ...[...all('requests')].sort(byUrgency)];
  return [title('Pedidos', actions(can('request.create') && h('a', { href: '#/pedido-nuevo', cls: 'button primary' }, 'Nuevo pedido'), can('import.requests') && h('a', { href: '#/importar/requests', cls: 'button' }, 'Importar planilla'))),
    list.length ? many('requests', list, r => row('#/pedidos/' + r.id, 'request-' + r.id, siteName(r.shelter_id), requestTags(r), linesText(r.lines), `${r.id} · ${when(r.captured_at)}`, waiting('request.update', 'request_id', r.id) && 'Tiene un cambio guardado sin enviar')) : none('Todavía no hay pedidos.')];
}
function history(id) {
  if (!can('read.report')) return null;
  const box = h('div', null, none('Cargando…'));
  const draw = list => box.replaceChildren(h('ul', { cls: 'log' }, list.map(e => h('li', null, strong(COMMAND[e.command] || e.command), ` · ${when(e.at)} · ${e.actor}`, e.outcome === 'REFUSED' ? ' · no permitido' : ''))));
  const el = h('details', null, h('summary', null, 'Historial'), box);
  el.addEventListener('toggle', async () => {
    if (!el.open) return;
    try { draw(await api('/api/history/' + enc(id))); } catch (error) { box.replaceChildren(none(error.code === 'NO_ANSWER' ? 'El historial necesita conexión.' : error.message)); }
  });
  return el;
}
const asked = l => { const it = item(l.item_id), n = l.base_amount ?? toBase(l.amount, l.unit, it); return amount(l.amount, l.unit) + (l.unit !== it.base_unit && it.base_unit && n !== null ? ` (${amount(n, it.base_unit)})` : ''); };
function requestItems(r, short) {
  return r.lines.map(l => {
    const it = item(l.item_id), p = !short && r.verification && r.progress[l.line_id], n = v => amount(v, it.base_unit);
    return h('div', { cls: 'item' }, h('h3', null, it.name), it.contents && hint('Contiene: ' + it.contents),
      facts([['Pedido', asked(l)], ...(p ? [['Verificado', n(l.verified_base)], ['Propuesto', n(p.proposed)], ['Autorizado', n(p.authorized)], ['En camino', n(p.in_transit)], ['Entregado', n(p.delivered)], ['Falta cubrir', strong(n(p.uncovered))]] : [])]),
      p && r.state === 'VERIFIED' && D(p.uncovered) > 0n && actions(act('allocation.propose', [r.id, l.line_id])));
  });
}
const urgencyFact = r => ['Urgencia', URGENCY[r.urgency]];
function requestView(id) {
  const r = find('requests', id) || localRequests().find(x => x.id === id);
  if (!r) return lost('#/pedidos', 'Pedidos');
  const head = [back('#/pedidos', 'Pedidos'), title(siteName(r.shelter_id), h('p', { cls: 'tags' }, requestTags(r)))];
  const about = section('Datos del pedido', facts([['Número', r.id], urgencyFact(r), ['Lo necesitan para', r.needed_by && day(r.needed_by)], ['Cómo llegó', CHANNEL[r.channel]], ['Referencia', r.source_reference], ['Registrado', when(r.captured_at) + (r.created_by ? ' por ' + r.created_by : '')], ['Responsable', r.owner], ['Notas', r.notes]]));
  if (r.op) return [head, note(r.op.state === 'SENT' ? 'El sistema ya lo recibió. En un momento aparece completo.' : 'Está guardado en este equipo y todavía no se envió. Podrá editarlo después de que se envíe.', 'warn'), requestItems(r), about];
  const conflict = conflictOf(id), dup = duplicateOpen(r), pending = waiting('request.update', 'request_id', id), received = r.state === 'RECEIVED', allocations = all('allocations').filter(a => a.request_id === id);
  return [head,
    pending && note(`Hay un cambio guardado en este equipo, sin enviar: ${linesText(pending.payload.lines)}. Podrá editar otra vez después de que se envíe.`, 'warn'),
    conflict && note('Hay dos versiones de este pedido. No se puede verificar hasta elegir una. ', 'bad', can('conflict.resolve') && h('a', { href: '#/conflicto/' + conflict.id }, 'Comparar')),
    received && ownRequest(r) && has('VERIFIER') && note('Usted registró este pedido. Debe verificarlo otra persona.'),
    dup && note('Se parece a otro pedido: mismo sitio y mismo artículo. ', 'warn', h('a', { href: '#/pedidos/' + r.possible_duplicate_of }, r.possible_duplicate_of)),
    r.duplicate_of && note('Es duplicado de ', '', h('a', { href: '#/pedidos/' + r.duplicate_of }, r.duplicate_of)),
    actions(dup && act('request.decide_duplicate', [id], null, 'primary'), received && !dup && !conflict && !ownRequest(r) && act('request.verify', [id], null, 'primary'),
      received && can('request.update') && !pending && (!onlyField() || r.created_by === S.me.username) && h('a', { href: `#/pedidos/${id}/editar`, cls: 'button', test: 'request-edit' }, 'Editar'),
      received && !dup && !conflict && act('request.reject', [id]), act('request.assign_owner', [id]),
      r.state === 'VERIFIED' && Object.values(r.progress).every(p => [p.proposed, p.authorized, p.in_transit].every(v => D(v) === 0n)) && act('request.close_unmet', [id])),
    requestItems(r), about,
    r.verification && section('Verificación', facts([['Cómo se verificó', r.verification.method], ['Quién y cuándo', `${r.verification.verified_by}, ${when(r.verification.verified_at)}`]])),
    r.close_reason && section('Motivo del cierre', para(r.close_reason)),
    allocations.length > 0 && section('Asignaciones', h('ul', { cls: 'rows' }, allocations.map(allocationRow))), history(id)];
}
function requestForm(id, start) { // new, edit, or a refused entry copied into a new form
  const r = id && find('requests', id);
  if (id && !r) return localRequests().some(x => x.id === id) ? requestView(id) : lost('#/pedidos', 'Pedidos');
  if (id && (r.state !== 'RECEIVED' || waiting('request.update', 'request_id', id))) return [back('#/pedidos/' + id, 'Pedido'), title('Editar pedido'), note(r.state !== 'RECEIVED' ? 'Este pedido ya fue verificado o cerrado. Registre un pedido nuevo.' : 'Hay un cambio guardado sin enviar. Podrá editar otra vez después de que se envíe.', 'warn')];
  if (!all('sites').length || !all('items').length) return [title('Nuevo pedido'), none('Todavía no hay sitios o artículos cargados. Administración debe cargarlos primero.')];
  const from = start || r || { lines: [{}] }, version = r ? r.version : null; // the version on screen when the person started
  return [back(id ? '#/pedidos/' + id : '#/pedidos', id ? 'Pedido' : 'Pedidos'), title(id ? 'Editar pedido' : 'Nuevo pedido'), form({
    test: 'request-form', saveTest: 'request-save', submit: id ? 'Guardar cambio' : 'Guardar pedido',
    fields: [
      id ? facts([['Sitio', siteName(r.shelter_id)], ['Cómo llegó', CHANNEL[r.channel]], ['Referencia', r.source_reference]])
        : field('shelter_id', 'Sitio', 'select', { options: all('sites').map(s => [s.id, `${s.name} (${s.district})`]), value: from.shelter_id }),
      requestLines(from.lines),
      field('urgency', 'Urgencia', 'select', { options: [['CRITICAL', 'Crítica: hay riesgo para la vida o la salud'], ['HIGH', 'Alta: hace falta hoy o mañana'], ['NORMAL', 'Normal']], value: from.urgency }),
      field('needed_by', 'Lo necesitan para', 'date', { optional: true, value: from.needed_by }),
      !id && field('channel', 'Cómo llegó el pedido', 'select', { options: options(CHANNEL), value: from.channel }),
      !id && field('source_reference', 'Referencia', 'ref', { hint: 'Número de lista, planilla o llamada. Ejemplo: LISTA-07.', private: true, value: from.source_reference }),
      field('notes', 'Notas', 'area', { optional: true, private: true, value: from.notes }),
      !id && all('users').length > 0 && field('owner', 'Responsable', 'select', { optional: true, blank: 'Yo', options: all('users').map(u => [u.username, u.username]), value: from.owner }),
    ],
    save: v => {
      const common = { lines: v.lines, urgency: v.urgency, needed_by: v.needed_by, notes: v.notes || '' };
      return id ? saveLocal('request.update', { request_id: id, ...common }, version, () => '#/pedidos/' + id)
        : saveLocal('request.create', { shelter_id: v.shelter_id, ...common, channel: v.channel, source_reference: v.source_reference, ...(v.owner ? { owner: v.owner } : {}) }, null, op => '#/pedidos/' + requestId(op));
    },
  })];
}

// ---------- Stock and allocations ----------
const byExpiry = (a, b) => (a.expires_on || '9').localeCompare(b.expires_on || '9');
const lotFacts = l => { const it = item(l.item_id); return facts([['Libre', strong(base(l.free, it))], ['Reservado', amount(l.reserved, it.base_unit)], ['En depósito', amount(l.on_hand, it.base_unit)]]); };
const lotRow = l => row('#/existencias/' + l.id, 'lot-' + l.id, `${l.warehouse} · ${orgName(l.supplied_by_org_id)}`, l.problem ? tag('No usar', 'bad') : D(l.free) === 0n && tag('Sin stock libre', 'warn'),
  `Libre ${num(l.free)} · Reservado ${num(l.reserved)} · En depósito ${amount(l.on_hand, item(l.item_id).base_unit)}`, l.problem, l.expires_on && !l.problem && 'Vence ' + day(l.expires_on));
function stockView() {
  const groups = {};
  all('lots').forEach(l => { (groups[l.item_id] = groups[l.item_id] || []).push(l); });
  return [title('Existencias', actions(act('lot.receive', [], null, 'primary'), can('import.lots') && h('a', { href: '#/importar/lots', cls: 'button' }, 'Importar planilla'), h('a', { href: '#/asignaciones', cls: 'button' }, 'Ver asignaciones'), act('item.create', []), can('vehicle.set_status') && h('a', { href: '#/vehiculos', cls: 'button' }, 'Vehículos'))),
    !all('lots').length && none(S.snap.lots ? 'Todavía no se recibió mercadería.' : 'Su rol no ve las existencias.'),
    Object.entries(groups).map(([id, list]) => section(`${item(id).name}: ${base(list.reduce((sum, l) => sum + D(l.free), 0n), item(id))} libres`, h('ul', { cls: 'rows' }, list.sort(byExpiry).map(lotRow))))];
}
function lotView(id) {
  const l = find('lots', id);
  if (!l) return lost('#/existencias', 'Existencias');
  return [back('#/existencias', 'Existencias'), title(item(l.item_id).name, h('p', { cls: 'tags' }, tag(LOT[l.state], tone[l.state]))), l.problem && note(l.problem, 'bad'), lotFacts(l),
    actions(act('lot.adjust', [id]), act('lot.set_status', [id])),
    section('Datos del lote', facts([['Lote', l.id], ['Depósito', l.warehouse], ['Procedencia', orgName(l.supplied_by_org_id)], ['Recibido', amount(l.received_amount, l.received_unit)], ['Comprobante', l.source_document], ['Vence', l.expires_on ? day(l.expires_on) : 'Sin vencimiento'], ['Registrado', `${when(l.created_at)} por ${l.created_by}`]])), history(id)];
}
const allocationRow = a => row('#/asignaciones/' + a.id, 'allocation-' + a.id, item(a.item_id).name, tag(ALLOCATION[a.state], tone[a.state]), base(a.base_amount, item(a.item_id)), `${a.id} · propuesta por ${a.created_by}`);
function allocationsView() {
  const list = all('allocations'), order = ['PROPOSED', 'AUTHORIZED', 'DISPATCHED'], names = ['Propuestas', 'Autorizadas', 'Salieron del depósito'], done = list.filter(a => !order.includes(a.state));
  return [back('#/existencias', 'Existencias'), title('Asignaciones'), !list.length && none('Todavía no hay asignaciones.'),
    order.map((s, i) => section(names[i], list.some(a => a.state === s) && h('ul', { cls: 'rows' }, list.filter(a => a.state === s).map(allocationRow)))), section('Terminadas', done.length > 0 && many('done', done, allocationRow, 20))];
}
function allocationView(id) {
  const a = find('allocations', id);
  if (!a) return lost('#/', 'Inicio');
  const it = item(a.item_id), r = find('requests', a.request_id);
  return [S.snap.lots ? back('#/asignaciones', 'Asignaciones') : back('#/pedidos/' + a.request_id, 'Pedido'), title(`${it.name}: ${base(a.base_amount, it)}`, h('p', { cls: 'tags' }, tag(ALLOCATION[a.state], tone[a.state]))),
    a.state === 'PROPOSED' && has('APPROVER') && ownProposal(a) && note('Usted la propuso. Debe autorizarla otra persona.', 'warn'),
    a.dispatch_id && a.state === 'AUTHORIZED' && note('Ya está en un despacho. Para liberarla, primero cancele el despacho.'),
    actions(a.state === 'PROPOSED' && !ownProposal(a) && act('allocation.authorize', [id], null, 'primary'), a.state === 'PROPOSED' && act('allocation.reject', [id]),
      a.state === 'AUTHORIZED' && !a.dispatch_id && r && act('dispatch.plan', [r.shelter_id], null, 'primary'), a.state === 'AUTHORIZED' && !a.dispatch_id && act('allocation.release', [id])),
    allocationFacts(a), history(id)];
}
function allocationFacts(a) {
  const r = find('requests', a.request_id), l = find('lots', a.lot_id);
  return facts([['Para', r && siteName(r.shelter_id)], ['Pedido', h('a', { href: '#/pedidos/' + a.request_id }, a.request_id)], ['Urgencia', r && URGENCY[r.urgency]], ['Lote', l ? h('a', { href: '#/existencias/' + l.id }, `${l.warehouse}, ${orgName(l.supplied_by_org_id)}`) : a.lot_id], ['Vence', l && l.expires_on && day(l.expires_on)],
    ['Propuesta por', a.created_by], ['Autorizada por', a.authorized_by && `${a.authorized_by}, ${when(a.authorized_at)}`], ['Nota', a.decision_note], ['Despacho', a.dispatch_id && h('a', { href: '#/despachos/' + a.dispatch_id }, a.dispatch_id)],
    ...(['DISPATCHED', 'SETTLED'].includes(a.state) ? [['Entregado', num(a.delivered)], ['Devuelto', num(a.returned)], ['Perdido', num(a.lost)]] : [])]);
}

// ---------- Dispatches ----------
function dispatchesView() {
  const done = d => ['DELIVERED', 'CANCELLED'].includes(d.state), sorted = [...all('dispatches')].sort((a, b) => done(a) - done(b) || (b.created_at || '').localeCompare(a.created_at || ''));
  return [title('Despachos', has('COORDINATOR') && all('allocations').some(a => a.state === 'AUTHORIZED' && !a.dispatch_id) && note('Hay mercadería autorizada sin despacho. ', '', h('a', { href: '#/' }, 'Planificar'))),
    sorted.length ? many('dispatches', sorted, d => row('#/despachos/' + d.id, 'dispatch-' + d.id, siteName(d.shelter_id), tag(DISPATCH[d.state], tone[d.state]), loadText(d).join(' · '), `${d.id} · ${d.operator} · ruta ${d.route}`, waiting('delivery.report', 'dispatch_id', d.id) && 'Su informe de entrega está guardado, sin enviar')) : none(onlyField() ? 'No tiene despachos a su cargo.' : 'Todavía no hay despachos.')];
}
const siteCheckText = s => s.current_check ? `${SITE[s.current_check.status]}, verificado ${ago(s.current_check.observed_at)}` : 'Nunca se verificó';
function reportBlock(c, d) {
  const own = c.created_by === S.me.username && policy().require_two_people, ready = c.state === 'REPORTED' && d.state === 'DELIVERY_REPORTED', proof = evidenceOf(c);
  return h('div', { cls: 'item' }, h('h3', null, `Informe de ${c.created_by} `, tag(CONFIRMATION[c.state], tone[c.state])),
    facts([...c.lines.map(l => { const a = find('allocations', l.allocation_id), it = a ? item(a.item_id) : {}; return [it.name || l.allocation_id, `Recibido ${amount(l.received, it.base_unit)}${a ? ` de ${num(a.base_amount)}` : ''}${l.verified != null ? ` · verificado ${num(l.verified)}` : ''}`]; }),
      ['Recibió', RECEIVER[c.receiver_role] + (c.receiver_ref ? ` (${c.receiver_ref})` : '')], ['Fecha', when(c.captured_at)], ['Verificado por', c.verified_by && `${c.verified_by}, ${when(c.verified_at)}`], ['Nota', c.verification_note],
      ['Evidencia', proof.length ? proof.map(e => h('span', { cls: 'block' }, evidenceText(e))) : tag('Falta', 'warn')]]),
    ready && own && has('VERIFIER') && note('Usted hizo este informe. Debe verificarlo otra persona.'),
    actions(ready && proof.length > 0 && !own && act('delivery.verify', [c.id], null, 'primary'), c.state !== 'SUPERSEDED' && act('delivery.add_evidence', [c.id])));
}
function dispatchView(id) {
  const d = find('dispatches', id);
  if (!d) return lost('#/despachos', 'Despachos');
  const site = find('sites', d.shelter_id), vehicle = find('vehicles', d.vehicle_id), early = ['PLANNED', 'AUTHORIZED'].includes(d.state), stops = early ? blockers(d) : [], road = routeInfo(d.route), decision = d.route_decision;
  const pending = waiting('delivery.report', 'dispatch_id', id), own = !onlyField() || d.operator === S.me.username, planner = d.created_by === S.me.username && policy().require_two_people;
  const early_ = d.state === 'AUTHORIZED' && !S.online, canReport = can('delivery.report') && own && !pending && (early_ || ['IN_TRANSIT', 'DELIVERY_REPORTED', 'DELIVERY_CONFLICT'].includes(d.state)), repeat = d.state.startsWith('DELIVERY_');
  const report = canReport && h('a', { href: `#/despachos/${id}/informar`, cls: 'button ' + (repeat ? '' : 'primary'), test: 'delivery-open' }, repeat ? 'Hacer otro informe' : 'Informar entrega');
  return [back('#/despachos', 'Despachos'), title(siteName(d.shelter_id), h('p', { cls: 'tags' }, tag(DISPATCH[d.state], tone[d.state]))),
    pending && note('El informe de entrega está guardado en este equipo. Se enviará cuando haya conexión.', 'warn'),
    stops.length > 0 && h('div', { cls: 'note warn' }, strong('Antes de salir:'), h('ul', null, stops.map(s => h('li', null, s)))),
    d.state === 'PLANNED' && has('APPROVER') && planner && note('Usted lo planificó. Debe autorizarlo otra persona.', 'warn'),
    canReport && early_ && note('En la última copia este despacho todavía no salió. Si ya salió y entregó, puede informar igual.', 'warn'),
    actions(!repeat && report, d.state === 'PLANNED' && !planner && act('dispatch.authorize', [id], null, 'primary'), d.state === 'AUTHORIZED' && own && act('dispatch.depart', [id], null, 'primary'),
      d.state === 'DELIVERY_CONFLICT' && act('delivery.choose', [id], null, 'primary'), toAccount(d) && act('goods.account', [id], null, 'primary'),
      stops.length > 0 && can('site.check') && h('a', { href: `#/sitios/${enc(d.shelter_id)}/verificar`, cls: 'button' }, 'Verificar sitio'), stops.length > 0 && can('route.report') && h('a', { href: '#/ruta-informar/' + enc(d.route), cls: 'button' }, 'Informar sobre la ruta'),
      d.state === 'AUTHORIZED' && !planner && act('dispatch.authorize', [id], 'Autorizar de nuevo'), repeat && report,
      d.state === 'IN_TRANSIT' && own && !pending && act('dispatch.fail', [id]), early && act('dispatch.cancel', [id]), d.departed_at && act('dispatch.record_cost', [id], d.cost ? 'Corregir costo' : null)),
    section('Carga', dispatchLines(d).map(a => { const it = item(a.item_id); return h('div', { cls: 'item' }, h('h3', null, it.name), facts([['Cantidad', base(a.base_amount, it)], ...(['FAILED', 'DELIVERED', 'DELIVERED_WITH_DISCREPANCY'].includes(d.state) ? [['Entregado', num(a.delivered)], ['Devuelto', num(a.returned)], ['Perdido', num(a.lost)], ['Sin rendir', num(missing(a))]] : [])])); })),
    section('Viaje', facts([['Número', d.id], ['Responsable', d.operator], ['Vehículo', vehicle ? `${vehicle.label} (${MODE[vehicle.mode]})` : d.vehicle_id], ['Ruta', d.route], ['Qué se informó de la ruta', road && ASSESS[road.assessment]], ['Sitio', site && siteCheckText(site)], ['Lugar', site && site.current_check && site.current_check.location.description],
      ['Planificado por', d.created_by], ['Autorizado por', decision && `${decision.decided_by}, ${when(decision.decided_at)}`], ['Por qué se aceptó la ruta', decision && decision.basis], ['Salida', d.departed_at && when(d.departed_at)], ['Motivo', d.failure_reason], ['Costo', d.cost && `${num(d.cost.amount_pyg)} guaraníes (${d.cost.document})`]])),
    reportsOf(d).length > 0 && section('Informes de entrega', reportsOf(d).map(c => reportBlock(c, d))), history(id)];
}
function deliveryForm(id, start) {
  const d = find('dispatches', id);
  if (!d) return lost('#/despachos', 'Despachos');
  if (waiting('delivery.report', 'dispatch_id', id)) return [back('#/despachos/' + id, 'Despacho'), title('Informar entrega'), note('Ya hay un informe guardado en este equipo, esperando conexión.', 'warn')];
  const version = d.version, from = start || { lines: [], evidence: [] }, proof = (from.evidence || [])[0] || {};
  const amounts = d.allocation_ids.map(aid => {
    const a = find('allocations', aid), it = item(a ? a.item_id : aid), before = from.lines.find(l => l.allocation_id === aid), warn = h('p', { cls: 'converted', 'aria-live': 'polite' });
    const f = field('received-' + aid, `${it.name}: ${it.base_unit ? UNIT[it.base_unit][3] : 'cantidad'} en buen estado que se entregaron`, 'amount', { item: it, hint: a && `Se despacharon ${base(a.base_amount, it)}. Si no llegó nada, escriba 0.`, value: before && typed(before.received) });
    const look = () => { const n = parseAmount(f.input.value).value, gap = a && n ? D(a.base_amount) - D(n) : 0n; warn.textContent = n ? [`Son ${base(n, it)}.`, gap < 0n ? 'Es más de lo despachado. Revise el conteo antes de guardar.' : gap && `Faltan ${base(gap, it)}.`].filter(Boolean).join(' ') : ''; };
    f.input.addEventListener('input', look); f.node.append(warn);
    f.fill = () => { if (a) { f.input.value = typed(a.base_amount); f.fail(null); look(); S.dirty = true; } };
    return f;
  });
  const kind = field('evidence_kind', 'Tipo de evidencia', 'select', { optional: true, blank: 'Sin evidencia por ahora', options: options(EVIDENCE), value: proof.kind });
  const reference = field('evidence_reference', 'Número o código', 'ref', { optional: true, hint: 'Ejemplo: RECIBO-0012.', private: true, value: proof.reference });
  return [back('#/despachos/' + id, 'Despacho'), title('Informar entrega', h('p', { cls: 'sub' }, `${siteName(d.shelter_id)} · ${d.id}`)), form({
    test: 'delivery-form', saveTest: 'delivery-save', submit: 'Guardar informe',
    fields: [para(h('button', { type: 'button', test: 'delivery-complete', onclick: () => amounts.forEach(f => f.fill()) }, 'Llegó todo completo')), amounts,
      field('receiver_role', 'Quién recibió', 'select', { options: options(RECEIVER), hint: 'Solo el cargo. ' + NO_NAMES, value: from.receiver_role }),
      field('receiver_ref', 'Referencia de quien recibió', 'ref', { optional: true, private: true, value: from.receiver_ref }),
      h('h2', null, 'Evidencia'), hint('Sin evidencia la entrega no se puede verificar. Puede agregarla después.'), kind, reference,
      rule(out => { const f = out.evidence_kind ? reference : kind; return Boolean(out.evidence_kind) !== Boolean(out.evidence_reference) ? f.fail('Complete el tipo y el número, o deje los dos vacíos.') : null; }),
      field('description', 'Detalle de la evidencia', 'text', { optional: true, private: true, value: proof.description })],
    save: v => saveLocal('delivery.report', { dispatch_id: id, lines: d.allocation_ids.map(a => ({ allocation_id: a, received: v['received-' + a] })), receiver_role: v.receiver_role, receiver_ref: v.receiver_ref,
      evidence: v.evidence_kind ? [{ kind: v.evidence_kind, reference: v.evidence_reference, description: v.description || '' }] : [] }, version, () => '#/despachos/' + id),
  })];
}

// ---------- Sites and routes ----------
function sitesView() {
  return [title('Sitios y rutas', actions(h('a', { href: '#/rutas', cls: 'button', test: 'open-routes' }, 'Ver rutas'), act('site.create', []))),
    all('sites').length ? many('sites', all('sites'), s => row('#/sitios/' + enc(s.id), 'site-' + s.id, s.name, [s.current_check && tag(SITE[s.current_check.status], ['OPEN', 'FULL'].includes(s.current_check.status) ? 'good' : 'bad'), !freshSite(s) && tag('Falta verificar', 'warn')], `${s.district} · Municipalidad: ${MUNICIPAL[s.municipal_status].toLowerCase()}`, s.current_check ? 'Verificado ' + ago(s.current_check.observed_at) : 'Nunca se verificó', waiting('site.check', 'shelter_id', s.id) && 'Hay una verificación guardada, sin enviar')) : none('Todavía no hay sitios.')];
}
const degrees = n => n != null ? String(n).replace('.', ',') : null;
function siteView(id) {
  const s = find('sites', id);
  if (!s) return lost('#/sitios', 'Sitios');
  const c = s.current_check, pending = waiting('site.check', 'shelter_id', id), earlier = [...s.checks].sort((a, b) => b.observed_at.localeCompare(a.observed_at)).filter(x => x.id !== c.id);
  return [back('#/sitios', 'Sitios'), title(s.name, h('p', { cls: 'sub' }, `${s.district} · ${s.id}`)),
    pending && note(`Verificación guardada en este equipo, sin enviar: ${SITE[pending.payload.status]}, ${pending.payload.location.description}.`, 'warn'),
    open(['CONFLICTING_SITE_CHECK'], { shelter_id: id }).length > 0 && note('Dos verificaciones recientes no coinciden. Hace falta una nueva para poder despachar.', 'bad'),
    !freshSite(s) && !pending && note(`Falta verificar ubicación y estado en las últimas ${policy().site_check_hours} horas. Sin eso no sale ningún despacho.`, 'warn'),
    actions(can('site.check') && h('a', { href: `#/sitios/${enc(id)}/verificar`, cls: 'button primary', test: 'action-site.check' }, 'Verificar sitio'), act('site.set_authorization', [id])),
    section('Dónde está y cómo funciona', c ? facts([['Estado', SITE[c.status]], ['Lugar', c.location.description], ['Coordenadas', c.location.latitude != null && `${degrees(c.location.latitude)}; ${degrees(c.location.longitude)}`], ['Fuente que declaró', c.source], ['Registrado', `${when(c.observed_at)} por ${c.recorded_by}`]]) : none('Nunca se verificó.')),
    section('Habilitación municipal', para(strong(MUNICIPAL[s.municipal_status])), hint('Solo se exige para materiales de refugio provistos por la SEN. No frena otra ayuda.'),
      h('ul', { cls: 'log' }, [...s.authorizations].reverse().map(a => h('li', null, `${MUNICIPAL[a.status]} · ${when(a.verified_at)} · ${a.verified_by}`, h('br'), `Fuente que declaró: «${a.source}»`)))),
    earlier.length > 0 && section('Verificaciones anteriores', h('ul', { cls: 'log' }, earlier.map(x => h('li', null, strong(SITE[x.status]), ` · ${x.location.description} `, place(x.location) !== place(c.location) && tag('Otro lugar', 'warn'), h('br'), `${when(x.observed_at)} · ${x.recorded_by} · Fuente que declaró: «${x.source}»`)))), history(id)];
}
function siteCheckForm(id, start) {
  const s = find('sites', id);
  if (!s) return lost('#/sitios', 'Sitios');
  const version = s.version, from = start || {}, before = from.location || s.current_check && s.current_check.location || {};
  return [back('#/sitios/' + enc(id), s.name), title('Verificar sitio', h('p', { cls: 'sub' }, s.name)), waiting('site.check', 'shelter_id', id) && note('Ya hay una verificación sin enviar. Si esta dice algo distinto, el sistema va a pedir una nueva.', 'warn'), form({
    test: 'site-form', saveTest: 'site-save', submit: 'Guardar verificación',
    fields: [field('status', '¿Cómo está el sitio?', 'select', { options: options(SITE), value: from.status }),
      field('description', '¿Dónde está ahora?', 'area', { hint: 'Si sigue en el mismo lugar, deje el texto igual. Si se mudó, cámbielo. Debe ser un lugar inventado y decirlo.', value: before.description, test: INVENTED }),
      field('source', '¿Cómo lo sabe?', 'text', { hint: 'Ejemplo: visita, llamada al sitio.', private: true, value: from.source })],
    save: v => saveLocal('site.check', { shelter_id: id, status: v.status, source: v.source, location: { description: v.description } }, version, () => '#/sitios/' + enc(id)),
  })];
}
const reportButton = route => can('route.report') && h('a', { href: '#/ruta-informar' + (route ? '/' + enc(route) : ''), cls: 'button primary', test: 'action-route.report' }, 'Informar sobre una ruta');
// A source is whatever its author typed, so every screen that shows one says that nobody checked it.
const ROUTE_NOTE = () => note([strong('Informes sin verificar. '), 'La fuente es lo que escribió quien informó. No prueba que el informe sea oficial ni que alguien lo haya comprobado. Confirme el paso por su cuenta: la decisión es siempre de una persona.'], 'warn');
const reporters = r => r.reporters === 1 ? '1 persona informó' : `${r.reporters} personas informaron`;
const routeReport = x => h('li', { test: 'route-report' }, strong(`${ROUTE[x.status]} `), tag('Sin verificar', 'warn'), h('br'), `${when(x.observed_at)} (${ago(x.observed_at)}) · lo cargó ${x.created_by}`, h('br'), `Fuente que declaró: «${x.source}»`, x.notes ? ` · ${x.notes}` : '');
function routesView() {
  const list = all('routes'), pending = S.queue.filter(op => op.command === 'route.report' && op.state === 'PENDING' && mine(op));
  return [back('#/sitios', 'Sitios y rutas'), title('Rutas', actions(reportButton())), ROUTE_NOTE(),
    pending.map(op => note(`Guardado sin enviar: ${op.payload.route}, ${ROUTE[op.payload.status].toLowerCase()}.`, 'warn')),
    list.length ? h('ul', { cls: 'rows' }, list.map(r => row('#/rutas/' + enc(r.route), 'route-' + r.route, r.route, tag(ASSESS[r.assessment], { REPORTED_PASSABLE: '', REPORTED_CLOSED: 'bad' }[r.assessment] ?? 'warn'), r.reports.length > 0 && reporters(r) + ' · Último informe: ' + ago(r.reports.map(x => x.observed_at).sort().pop())))) : none(S.snap.routes ? 'Todavía no hay informes de rutas.' : 'Su rol no ve los informes de rutas.')];
}
function routeView(route) {
  const r = routeInfo(route);
  if (!r) return lost('#/rutas', 'Rutas');
  return [back('#/rutas', 'Rutas'), title(route, h('p', { cls: 'sub' }, ASSESS[r.assessment])), ROUTE_NOTE(), actions(reportButton(route)),
    section('Informes', h('ul', { cls: 'log' }, [...r.reports].sort((a, b) => b.observed_at.localeCompare(a.observed_at)).map(routeReport)))];
}
function routeForm(route, start) {
  const from = start || { route };
  return [back('#/rutas', 'Rutas'), title('Informar sobre una ruta'), form({ test: 'route-form', saveTest: 'route-save', submit: 'Guardar informe', fields: [
    field('route', 'Ruta o tramo', 'ref', { hint: 'Use el mismo código que los demás. Ejemplo: RUTA-DEMO-1.', list: all('routes').map(r => r.route), value: from.route, test: INVENTED }),
    field('status', '¿Cómo está?', 'select', { options: options(ROUTE), value: from.status }),
    field('source', '¿Cómo lo sabe?', 'text', { hint: 'Ejemplo: pasé por ahí, me avisaron por radio. Se va a mostrar como dato sin verificar.', private: true, value: from.source }),
    field('notes', 'Detalles', 'area', { optional: true, private: true, value: from.notes })],
  save: v => saveLocal('route.report', { route: v.route, status: v.status, source: v.source, notes: v.notes || '' }, null, () => '#/rutas') })];
}

// ---------- Exceptions and conflicts ----------
function fixLink(e) {
  const r = e.refs, conflict = all('conflicts').find(c => c.exception_id === e.id);
  if (conflict) return can('conflict.resolve') ? ['#/conflicto/' + conflict.id, 'Comparar las versiones'] : null;
  if (r.dispatch_id) return ['#/despachos/' + r.dispatch_id, 'Ir al despacho'];
  if (r.request_id) return ['#/pedidos/' + r.request_id, 'Ir al pedido'];
  if (r.shelter_id) return ['#/sitios/' + enc(r.shelter_id), 'Ir al sitio'];
  if (r.lot_id && S.snap.lots) return ['#/existencias/' + r.lot_id, 'Ir al lote'];
  if (r.route) return ['#/rutas/' + enc(r.route), 'Ir a la ruta'];
  if (r.vehicle_id) return ['#/vehiculos', 'Ir a los vehículos'];
  return null;
}
function exceptionsView() {
  const list = all('exceptions'), opened = list.filter(e => e.state === 'OPEN'), closed = list.filter(e => e.state !== 'OPEN').sort((a, b) => b.resolved_at.localeCompare(a.resolved_at));
  const conflicts = can('conflict.resolve') ? all('conflicts') : [], shown = new Set(conflicts.map(c => c.exception_id));
  const block = e => { const fix = fixLink(e); return h('li', { cls: 'item', test: 'exception-' + e.id }, h('h3', null, EXCEPTION[e.kind]), para(e.description), hint(when(e.created_at) + (e.owner ? ' · responsable ' + e.owner : '')), actions(fix && h('a', { href: fix[0], cls: 'button' }, fix[1]), !AT_SOURCE.includes(e.kind) && act('exception.resolve', [e.id]))); };
  return [title('Problemas abiertos'), conflicts.map(c => conflictBlock(c, '#/excepciones')), !opened.length && none('No hay problemas abiertos.'),
    opened.length > shown.size && many('exceptions', opened.filter(e => !shown.has(e.id)), block),
    closed.length > 0 && h('details', null, h('summary', null, `Ya resueltos (${closed.length})`), h('ul', { cls: 'log' }, closed.slice(0, 100).map(e => h('li', null, strong(EXCEPTION[e.kind]), ' · ' + e.description, h('br'), `${when(e.resolved_at)} · ${e.resolved_by}: ${e.resolution}`))))];
}
function conflictBlock(c, then) {
  const own = c.server_copy, dev = c.device_copy, isRequest = c.command === 'request.update', now = find('requests', c.record_id);
  let left, right, blocked = null; // rows of [name, text, value to compare]
  if (isRequest) {
    const names = [...new Set([...own.lines, ...dev.lines].map(l => l.item_id))];
    const quantityOf = (lines, id) => { const l = lines.find(x => x.item_id === id); return l ? [asked(l), String(toBase(l.amount, l.unit, item(id)))] : ['No figura', 'none']; };
    const side = copy => [...names.map(id => [item(id).name, ...quantityOf(copy.lines, id)]), ['Urgencia', URGENCY[copy.urgency]], ['Lo necesitan para', copy.needed_by ? day(copy.needed_by) : 'Sin fecha'], ['Notas', copy.notes || 'Sin notas']];
    left = side(own); right = side(dev);
    if (now && now.state !== 'RECEIVED') blocked = 'El pedido ya fue verificado o cerrado, así que no se puede usar la otra versión.';
    else if (now && now.version !== c.server_version) blocked = 'El pedido volvió a cambiar después de este conflicto. Conserve la versión del sistema y, si hace falta, edite el pedido.';
  } else {
    blocked = 'El despacho ya estaba cerrado. Se conserva lo registrado, y este informe queda guardado para revisarlo.';
    const valid = all('confirmations').find(x => x.dispatch_id === c.record_id && x.state === 'VERIFIED');
    const side = value => dev.lines.map(l => { const a = find('allocations', l.allocation_id), it = item(a ? a.item_id : l.allocation_id), v = value(l); return [it.name, v == null ? 'Sin entrega registrada' : amount(v, it.base_unit)]; });
    left = [['Estado', DISPATCH[own.state]], ...side(l => { const x = valid && valid.lines.find(y => y.allocation_id === l.allocation_id); return x && (x.verified ?? x.received); })];
    right = [['Estado', 'Informa una entrega'], ...side(l => l.received), ['Recibió', RECEIVER[dev.receiver_role]], ...(dev.evidence || []).map(e => [EVIDENCE[e.kind], e.reference])];
  }
  const differs = i => left[i] && right[i] && (left[i][2] ?? left[i][1]) !== (right[i][2] ?? right[i][1]);
  const column = (name, sub, side) => h('div', { cls: 'version' }, h('h3', null, name), hint(sub), facts(side.map(([k, v], i) => [k, differs(i) ? [strong(v), ' ', tag('Distinto', 'warn')] : v])));
  const why = field('reason', '¿Por qué elige esa versión?', 'area', { private: true }), error = h('p', { cls: 'form-error', role: 'alert' }), op_id = Store.uuid();
  why.input.dataset.testid = 'conflict-reason';
  const choose = (choice, test, text) => h('button', { type: 'button', cls: 'primary', test, onclick: async () => {
    const out = {}, wrong = why.read(out);
    if (wrong) { wrong.focus(); return; }
    buttons.forEach(b => { b.disabled = true; });
    try {
      await send('conflict.resolve', { conflict_id: c.id, choice, reason: out.reason }, op_id);
      S.dirty = false;
      await refresh(); go(then); notify(choice === 'KEEP_SERVER' ? 'Se conservó la versión del sistema.' : 'Se aplicó la versión del otro equipo.');
    } catch (refusal) { error.textContent = refusal.message; notify(refusal.message, 'bad'); } finally { buttons.forEach(b => { b.disabled = false; }); }
  } }, text);
  const buttons = [choose('KEEP_SERVER', 'conflict-keep-server', 'Conservar la del sistema'), !blocked && choose('APPLY_DEVICE', 'conflict-apply-device', 'Usar la del otro equipo')].filter(Boolean);
  return h('section', { cls: 'conflict', test: 'conflict-' + c.id, oninput: () => { S.dirty = true; } }, h('h2', null, `Dos versiones de ${isRequest ? 'un pedido' : 'una entrega'}`), para(h('a', { href: (isRequest ? '#/pedidos/' : '#/despachos/') + c.record_id }, c.record_id), isRequest && now ? ` · ${siteName(now.shelter_id)}` : ''),
    h('div', { cls: 'versions' }, column('En el sistema', 'La versión vigente', left), column('En el otro equipo', `Cargada por ${c.captured_by}, ${when(c.captured_at)}`, right)), blocked && note(blocked, 'warn'),
    h('form', { onsubmit: e => e.preventDefault() }, why.node, error, h('div', { cls: 'actions' }, buttons)));
}
function conflictView(id) {
  const c = find('conflicts', id);
  return c ? [back('#/excepciones', 'Problemas'), title('Elegir una versión'), can('conflict.resolve') ? conflictBlock(c, '#/') : none('Su rol no puede decidir esto.')] : lost('#/excepciones', 'Problemas');
}

// ---------- Queue ----------
function describe(op) {
  const p = op.payload;
  if (op.command === 'request.create') return `${siteName(p.shelter_id)} · ${linesText(p.lines)}`;
  if (op.command === 'request.update') return `${p.request_id} · ${linesText(p.lines)}`;
  if (op.command === 'site.check') return `${siteName(p.shelter_id)} · ${SITE[p.status]} · ${p.location.description}`;
  if (op.command === 'route.report') return `${p.route} · ${ROUTE[p.status]}`;
  if (op.command === 'delivery.report') return `${p.dispatch_id} · ` + p.lines.map(l => { const a = find('allocations', l.allocation_id), it = a && item(a.item_id); return it ? `${it.name}: ${amount(l.received, it.base_unit)}` : num(l.received); }).join(' · ');
  return op.command;
}
function copyTarget(op) {
  const p = op.payload, r = p.request_id && find('requests', p.request_id);
  return { 'request.create': '#/pedido-nuevo', 'request.update': r && r.state === 'RECEIVED' && `#/pedidos/${p.request_id}/editar`, 'site.check': `#/sitios/${enc(p.shelter_id)}/verificar`, 'route.report': '#/ruta-informar', 'delivery.report': `#/despachos/${p.dispatch_id}/informar` }[op.command];
}
function queueItem(op) {
  const target = op.state === 'REJECTED' && copyTarget(op), conflict = op.state === 'CONFLICT' && all('conflicts').find(c => c.id === op.answer.conflict_id);
  const sure = h('div', { hidden: true, cls: 'note bad' }, para('Se borra de este equipo. ' + (op.state === 'REJECTED' ? 'El sistema no lo tiene.' : 'El sistema ya guardó las dos versiones.')),
    h('div', { cls: 'actions' }, h('button', { type: 'button', cls: 'danger primary', test: 'queue-dismiss-confirm', onclick: async () => { try { await Store.dismiss(op.op_id); } catch (error) { notify(error.message, 'bad'); } await readQueue(); show(); } }, 'Sí, descartar'), h('button', { type: 'button', onclick: () => { sure.hidden = true; } }, 'No')));
  return h('li', { cls: 'item', test: 'queue-item', 'data-state': op.state, 'data-command': op.command }, h('h3', null, COMMAND[op.command] || op.command, ' ', tag(ENTRY[op.state], tone[op.state] || 'bad')), para(describe(op)),
    hint(`Cargado ${when(op.captured_at)}${op.state === 'SENT' ? ` · enviado ${when(op.sent_at)}` : ''}${op.state === 'PENDING' && op.attempts ? ` · intentos de envío: ${op.attempts}` : ''}`),
    op.state !== 'SENT' && op.answer && op.answer.message && note(op.answer.message, op.state === 'PENDING' ? 'warn' : 'bad'),
    ['REJECTED', 'CONFLICT'].includes(op.state) && [actions(conflict && can('conflict.resolve') && h('a', { href: '#/conflicto/' + conflict.id, cls: 'button primary' }, 'Comparar'), target && h('button', { type: 'button', cls: 'primary', test: 'queue-copy', onclick: () => { S.copy = { hash: target, payload: op.payload }; go(target); } }, 'Corregir en un formulario nuevo'),
      h('button', { type: 'button', test: 'queue-dismiss', onclick: () => { sure.hidden = false; } }, 'Descartar')), sure]);
}
function queueView() {
  const own = S.queue.filter(mine).reverse(), others = S.queue.filter(op => !mine(op) && op.state !== 'SENT');
  const list = (...states) => { const ops = own.filter(op => states.includes(op.state)); return ops.length > 0 && h('ul', { cls: 'plain' }, ops.map(queueItem)); };
  const ready = h('dd', null, 'Comprobando…'), kept = h('dd', null, 'No se sabe');
  if ('caches' in window) caches.match('/__ready').then(ok => { ready.textContent = ok ? 'Sí' : 'Todavía no. Déjela abierta un momento con conexión.'; }); else ready.textContent = 'No. Hace falta una dirección https.';
  if (navigator.storage && navigator.storage.persisted) navigator.storage.persisted().then(ok => { kept.textContent = ok ? 'Protegidos' : 'El navegador podría borrarlos si falta espacio. No borre los datos del navegador.'; });
  return [title('Registros de este equipo'), S.trouble && note('El sistema respondió con un error. Los registros siguen guardados y se vuelve a intentar solo.', 'warn'), !own.some(op => op.state !== 'SENT') && !others.length && none('No hay nada sin enviar.'),
    section('Necesitan atención', list('REJECTED', 'CONFLICT')), section('Sin enviar', list('PENDING')),
    section('De otras personas en este equipo', others.length > 0 && h('ul', { cls: 'log' }, others.map(op => h('li', null, `${COMMAND[op.command]} · ${when(op.captured_at)} · ${ENTRY[op.state]}. Debe iniciar sesión ${op.captured_by}.`)))),
    section('Enviados en los últimos 7 días', list('SENT')),
    section('Este equipo', h('dl', { cls: 'facts' }, h('div', null, h('dt', null, 'Listo para abrir sin conexión'), ready), h('div', null, h('dt', null, 'Datos guardados'), kept)))];
}

// ---------- Report and files ----------
function reportView() {
  if (!can('read.report')) return lost('#/', 'Inicio');
  const r = S.report, hours = x => x.median_hours === null ? 'sin datos' : `${x.median_hours < 1 ? num(Math.round(x.median_hours * 60)) + ' minutos' : num(x.median_hours.toFixed(1)) + ' horas'} (mediana de ${x.count})`, rate = x => x.rate === null ? 'sin datos' : `${num((x.rate * 100).toFixed(1))} % (${x.part} de ${x.whole})`;
  const head = title('Informe', actions(h('button', { type: 'button', onclick: loadReport }, 'Actualizar informe'), can('read.audit') && h('button', { type: 'button', cls: 'primary', test: 'report-zip', onclick: () => download('/api/report.zip', `informe-${today()}.zip`) }, 'Descargar todo (zip)')));
  if (!r) { loadReport(); return [head, h('p', { id: 'report-wait' }, 'Cargando…')]; }
  const m = r.metrics, p = r.pilot, sent = p.device_entries, cost = m.cost_per_verified_delivery, repeated = m.duplicate_allocations, kinds = Object.entries(r.open_exceptions);
  return [head, h('p', { cls: 'sub' }, `Calculado ${when(r.generated_at)}`), r.synthetic_only && note('Todos los registros son datos sintéticos.', 'warn'),
    section('Tiempos', facts([['Del pedido a la verificación', hours(m.request_to_verification)], ['De la verificación a la asignación', hours(m.verification_to_allocation)], ['Pedidos vencidos', m.overdue_requests]])),
    section('Entregas', facts([['Artículos entregados completos', rate(m.fulfillment_rate)], ['Viajes con entrega verificada', rate(m.delivery_confirmation_rate)], ['Costo por entrega verificada', cost.average_pyg === null ? 'sin datos' : `${num(cost.average_pyg)} guaraníes (${cost.deliveries_with_documented_cost} de ${cost.verified_deliveries} con comprobante)`]])),
    section('Control de mercadería', facts([['Diferencias de stock', m.inventory_discrepancies], ['Cargas con pérdidas', m.goods_lost_lines], ['Asignaciones de más guardadas', repeated.stored], ['Asignaciones de más frenadas', repeated.attempts_refused], ['Asignaciones propuestas', repeated.proposals_accepted]]),
      m.goods_unaccounted.length ? h('ul', { cls: 'rows' }, m.goods_unaccounted.map(g => row('#/despachos/' + g.dispatch_id, null, 'Sin rendir: ' + item(g.item_id).name, null, `${amount(g.amount, g.unit)} · ${g.dispatch_id}`))) : para('No hay carga sin rendir.')),
    section('Prueba piloto', facts([['Del pedido a la salida', hours(p.request_to_departure)], ['Del pedido a la entrega verificada', hours(p.request_to_verified_delivery)], ['Registros recibidos de los equipos', `${sent.received} (${sent.applied} guardados, ${sent.conflict} en conflicto, ${sent.rejected} rechazados)`], ['Conflictos resueltos', rate(p.conflicts_resolved)], ['Informes de entrega con evidencia', rate(p.delivery_reports_with_evidence)], ['Acciones frenadas por permisos', p.refused_for_who_asked]]),
      para('El sistema no ve lo que nunca llegó. Compare los registros recibidos con los que contó quien observa.')),
    section('Problemas abiertos', kinds.length ? facts(kinds.map(([k, n]) => [EXCEPTION[k], n])) : none('Ninguno.')),
    section('Registro de auditoría', note(r.audit.valid ? `Completo y sin alteraciones: ${num(r.audit.entries)} entradas.` : 'PROBLEMA: ' + r.audit.problem, r.audit.valid ? '' : 'bad'))];
}
async function loadReport() {
  try { S.report = await api('/api/report', { timeout: 60000 }); if (location.hash === '#/informe') show(); } catch (error) { const p = $('report-wait'), text = error.code === 'NO_ANSWER' ? 'El informe necesita conexión.' : error.message; if (p) p.textContent = text; else notify(text, 'bad'); }
}
async function download(path, name) {
  try {
    const url = URL.createObjectURL(await api(path, { blob: true, timeout: 120000 })), a = h('a', { href: url, download: name });
    document.body.append(a); a.click(); a.remove(); setTimeout(() => URL.revokeObjectURL(url), 60000);
  } catch (error) { notify(error.message, 'bad'); }
}
function importView(kind) {
  if (!ROLES['import.' + kind] || !can('import.' + kind)) return lost('#/', 'Inicio');
  const lots = kind === 'lots', home = lots ? '#/existencias' : '#/pedidos', result = h('div', { 'aria-live': 'polite', test: 'import-result' });
  const file = h('input', { type: 'file', id: 'csv', accept: '.csv,text/csv', test: 'import-file', onchange: () => { bytes = null; S.dirty = true; result.replaceChildren(); } });
  let bytes = null, busy = false; // what is imported is exactly what was checked
  const post = commit => async event => {
    const button = event.currentTarget;
    if (busy) return;
    if (!commit) bytes = file.files[0] ? await file.files[0].arrayBuffer() : null;
    if (!bytes) { result.replaceChildren(note('Elija un archivo.', 'bad')); return; }
    busy = true; button.disabled = true;
    try {
      const r = await api(`/api/import/${kind}${commit ? '?commit=true' : ''}`, { method: 'POST', body: bytes, timeout: 120000 });
      if (r.errors.length) result.replaceChildren(note('No se importó nada. Corrija estas filas en el archivo y revise de nuevo.', 'bad'), h('ul', { cls: 'log' }, r.errors.map(e => h('li', null, strong(`Fila ${e.row}: `), e.message))));
      else if (commit) { await refresh(); go(home); notify(`Filas importadas: ${r.imported}.`); } else result.replaceChildren(note(`El archivo está bien. Filas: ${r.rows}. Todavía no se importó.`), h('button', { type: 'button', cls: 'primary', test: 'import-commit', onclick: post(true) }, 'Importar'));
    } catch (error) { result.append(note(error.message, 'bad')); } finally { busy = false; button.disabled = false; }
  };
  return [back(home, lots ? 'Existencias' : 'Pedidos'), title(lots ? 'Importar existencias' : 'Importar pedidos'), !S.online && note('Esto necesita conexión.', 'warn'),
    para('Primero se revisa todo el archivo. Si hay un error no se importa nada. ' + NO_NAMES), para(h('button', { type: 'button', test: 'import-template', onclick: () => download(`/api/template/${kind}.csv`, `plantilla-${kind}.csv`) }, 'Descargar plantilla')),
    h('div', { cls: 'field' }, h('label', { for: 'csv' }, 'Archivo CSV (UTF-8)'), file), h('button', { type: 'button', cls: 'primary', test: 'import-check', onclick: post(false) }, 'Revisar archivo'), result];
}

// ---------- Setup ----------
const vehiclesView = () => [back('#/', 'Inicio'), title('Vehículos', actions(act('vehicle.create', []))), all('vehicles').length ? h('ul', { cls: 'plain' }, all('vehicles').map(v => h('li', { cls: 'item' }, h('h3', null, v.label + ' ', tag(VEHICLE[v.state], tone[v.state])), para(`${MODE[v.mode]} · ${v.id}${v.lent_by_org_id ? ' · de ' + orgName(v.lent_by_org_id) : ''}`), actions(act('vehicle.set_status', [v.id]))))) : none('No hay vehículos para mostrar a su rol.')];
function configView() {
  return [title('Configuración'), para('Lo que se carga acá aparece en los formularios de las demás personas.'),
    section('Organizaciones', h('ul', { cls: 'log' }, all('organizations').map(o => h('li', null, strong(o.name), ` · ${o.id}`, o.is_sen ? ' · es la SEN' : ''))), actions(act('organization.create', []))),
    section('Artículos', h('ul', { cls: 'log' }, all('items').map(i => h('li', null, strong(i.name), ` · ${CATEGORY[i.category]} · se cuenta en ${UNIT[i.base_unit][3]}`, Object.entries(i.packs).map(([u, n]) => ` · 1 ${UNIT[u][2]} = ${amount(n, i.base_unit)}`), i.contents && [h('br'), 'Contiene: ' + i.contents]))), actions(act('item.create', []))),
    section('Vehículos', para(h('a', { href: '#/vehiculos' }, 'Ver vehículos')), actions(act('vehicle.create', []))),
    section('Sitios', para(h('a', { href: '#/sitios' }, 'Ver sitios')), actions(act('site.create', [])))];
}
function leaveView() {
  const n = S.queue.filter(op => op.state === 'PENDING' && mine(op)).length;
  return [title('Salir'), n > 0 && note(`Tiene ${n} ${n === 1 ? 'registro sin enviar. Queda guardado' : 'registros sin enviar. Quedan guardados'} en este equipo hasta que vuelva a entrar.`, 'warn'), !S.online && note('No hay conexión. Si sale ahora, no podrá volver a entrar hasta que haya conexión.', 'bad'),
    h('div', { cls: 'actions' }, h('button', { type: 'button', cls: 'primary', test: 'logout-confirm', onclick: async event => {
      const button = event.currentTarget; button.disabled = true;
      await api('/api/logout', { method: 'POST', json: {}, timeout: 8000 }).catch(() => {}); // leaving works without a connection
      try { await Store.setSession(null); } catch (error) { button.disabled = false; notify('No se pudo cerrar la sesión en este equipo.', 'bad'); return; }
      Object.assign(S, { me: null, snap: null, login: null, report: null, after: null }); quiet(); go('#/');
    } }, 'Salir de la sesión'), h('a', { href: '#/', cls: 'button' }, 'Volver'))];
}
const lost = (href, text) => [back(href, text), title('No está en este equipo'), none('No se encontró en la última copia de datos. Puede ser de otra persona o haber cambiado.')];

// ---------- One form per online command: [what to show, form] ----------
const RISKY = ['request.reject', 'request.close_unmet', 'allocation.reject', 'dispatch.cancel', 'dispatch.fail'];
const simple = (id, then, shown) => [shown, run({ fields: [reason()], payload: v => ({ id, reason: v.reason }), then })];
const requestHead = r => [para(strong(siteName(r.shelter_id)), ` · ${r.id}`), requestItems(r, true)];
const dispatchHead = d => para(strong(siteName(d.shelter_id)), ` · ${d.id} · ruta ${d.route}`);
const allocationHead = a => para(strong(`${item(a.item_id).name}: ${base(a.base_amount, item(a.item_id))}`));
const inUnits = it => UNIT[it.base_unit][3];
const DO = {
  'request.reject': r => simple(r.id, '#/pedidos/' + r.id, requestHead(r)),
  'request.close_unmet': r => simple(r.id, '#/pedidos/' + r.id, [requestHead(r), note('Queda registrado que esta necesidad no se cubrió.', 'warn')]),
  'request.decide_duplicate': r => [h('div', { cls: 'versions' }, [['Este pedido', r], ['El otro pedido', find('requests', r.possible_duplicate_of)]].map(([name, x]) => h('div', { cls: 'version' }, h('h3', null, name), x ? facts([['Número', x.id], ...x.lines.map(l => [item(l.item_id).name, asked(l)]), urgencyFact(x), ['Referencia', x.source_reference], ['Registrado', `${when(x.captured_at)} por ${x.created_by}`], ['Estado', REQUEST[x.state]], ['Notas', x.notes]]) : none('No está en este equipo.')))),
    run({ submit: 'Guardar decisión', fields: [field('same', '¿Es el mismo pedido?', 'select', { options: [['yes', 'Sí, es duplicado: se cierra este pedido'], ['no', 'No, son necesidades distintas']] }), reason('¿Cómo lo sabe?')], payload: v => ({ request_id: r.id, is_duplicate: v.same === 'yes', reason: v.reason }), then: '#/pedidos/' + r.id })],
  'request.verify': r => [[para(strong(siteName(r.shelter_id)), ` · ${r.id}`), facts([['Cómo llegó', `${CHANNEL[r.channel]}, ${r.source_reference}`], urgencyFact(r), ['Lo necesitan para', r.needed_by && day(r.needed_by)], ['Notas', r.notes]])], run({ fields: [
    r.lines.map(l => { const it = item(l.item_id); return field('v-' + l.line_id, `${it.name}: cantidad verificada, en ${inUnits(it)}`, 'amount', { item: it, hint: `Pidieron ${asked(l)}.`, value: typed(l.base_amount) }); }),
    h('h2', null, 'Qué comprobó'), [['source_checked', 'El origen: se confirmó quién pide'], ['location_checked', 'La ubicación: el sitio está donde dice el pedido'], ['quantity_checked', 'La cantidad: corresponde a la necesidad'], ['urgency_checked', 'La urgencia: está bien clasificada']].map(([name, label]) => field(name, label, 'check', { must: 'Hace falta comprobar esto antes de verificar.' })),
    field('method', '¿Cómo lo comprobó?', 'area', { hint: 'Ejemplo: llamada de vuelta al sitio.', private: true })],
  payload: v => ({ request_id: r.id, source_checked: v.source_checked, location_checked: v.location_checked, quantity_checked: v.quantity_checked, urgency_checked: v.urgency_checked, method: v.method, lines: r.lines.map(l => ({ line_id: l.line_id, verified_base: v['v-' + l.line_id] })) }), then: '#/pedidos/' + r.id, done: 'Pedido verificado.' })],
  'request.assign_owner': r => [para('Responsable actual: ' + r.owner), run({ fields: [field('owner', 'Nuevo responsable', 'select', { options: all('users').map(u => [u.username, `${u.username} (${u.roles.map(x => ROLE[x]).join(', ')})`]) })], payload: v => ({ request_id: r.id, owner: v.owner }), then: '#/pedidos/' + r.id })],
  'site.create': () => [null, run({ fields: [field('id', 'Código del sitio', 'id', { hint: 'Ejemplo: SITIO-C.' }), field('name', 'Nombre del sitio', 'text', { hint: 'Ejemplo: Refugio Ficticio Ceibo.', test: INVENTED }), field('district', 'Distrito', 'text', { hint: 'Ejemplo: Distrito Demo Este.', test: INVENTED })], payload: v => v, then: r => '#/sitios/' + enc(r.id), done: 'Sitio agregado. Falta verificar dónde está y cómo funciona.' })],
  'site.set_authorization': s => [[para(`${s.name}. Hoy figura: `, strong(MUNICIPAL[s.municipal_status])), hint('La fecha, la hora y su usuario quedan registrados.')], run({ fields: [field('status', '¿La municipalidad habilitó el sitio?', 'select', { options: options(MUNICIPAL) }), field('source', 'Fuente', 'text', { hint: 'Resolución, nota u oficina consultada.', private: true })], payload: v => ({ shelter_id: s.id, ...v }), then: '#/sitios/' + enc(s.id) })],
  'item.create': () => [null, command => {
    const packs = Object.keys(UNIT).filter(u => UNIT[u][0] === 'PACK');
    return online(command, { fields: [field('id', 'Código', 'id', { hint: 'Ejemplo: FIDEOS.' }), field('name', 'Nombre'), field('category', 'Tipo', 'select', { options: options(CATEGORY) }), field('base_unit', 'Unidad en que se cuenta', 'select', { options: Object.keys(UNIT).filter(u => UNIT[u][0] !== 'PACK').map(u => [u, UNIT[u][2]]) }),
      h('h2', null, 'Envases'), hint('Complete solo los que usa este artículo: cuánto trae cada uno, en la unidad elegida.'), packs.map(u => field('pack-' + u, `1 ${UNIT[u][2]} trae`, 'amount', { optional: true, positive: true })),
      field('contents', 'Contenido', 'area', { optional: true, hint: 'Obligatorio si es un kit: detalle qué trae y cuánto.' })],
    payload: v => ({ id: v.id, name: v.name, category: v.category, base_unit: v.base_unit, contents: v.contents || '', packs: Object.fromEntries(packs.filter(u => v['pack-' + u]).map(u => [u, v['pack-' + u]])) }), then: has('ADMIN') ? '#/config' : '#/existencias' });
  }],
  'organization.create': () => [null, run({ fields: [field('id', 'Código', 'id', { hint: 'Ejemplo: ORG-02.' }), field('name', 'Nombre de la organización', 'text', { hint: 'Ejemplo: Comedor Ficticio Sur.', test: INVENTED }), field('is_sen', 'Es la SEN', 'check', { hint: 'Sus materiales de refugio solo van a sitios habilitados por la municipalidad.' })], payload: v => v, then: '#/config' })],
  'vehicle.create': () => [null, run({ fields: [field('id', 'Código', 'id', { hint: 'Ejemplo: CAMION-2.' }), field('label', 'Cómo lo llaman', 'ref'), field('mode', 'Tipo', 'select', { options: options(MODE) }), field('lent_by_org_id', 'Quién lo presta', 'select', { optional: true, blank: 'Es propio', options: all('organizations').map(o => [o.id, o.name]) })], payload: v => v, then: has('ADMIN') ? '#/config' : '#/vehiculos' })],
  'vehicle.set_status': v => [para(`${v.label}: ${VEHICLE[v.state]}`), run({ fields: [field('state', 'Nuevo estado', 'select', { options: v.state === 'OUT_OF_SERVICE' ? [['AVAILABLE', VEHICLE.AVAILABLE]] : [['OUT_OF_SERVICE', VEHICLE.OUT_OF_SERVICE]] }), reason()], payload: x => ({ id: v.id, state: x.state, reason: x.reason }), then: '#/vehiculos' })],
  'lot.receive': () => [null, command => {
    const it = field('item_id', 'Artículo', 'select', { options: all('items').map(i => [i.id, i.name]), onchange: () => q.setItem() }), q = quantity(() => find('items', it.input.value));
    return online(command, { fields: [it, q, field('supplied_by_org_id', '¿Quién lo entregó?', 'select', { options: all('organizations').map(o => [o.id, o.name]) }), field('warehouse', 'Depósito', 'ref', { hint: 'Ejemplo: DEP-DEMO-1.', list: [...new Set(all('lots').map(l => l.warehouse))], test: INVENTED }), field('source_document', 'Número de remisión o comprobante', 'ref', { private: true }), field('expires_on', 'Vencimiento', 'date', { optional: true })], payload: v => v, then: r => '#/existencias/' + r.id, done: 'Mercadería recibida.' });
  }],
  'lot.adjust': l => { const it = item(l.item_id); return [[para(strong(it.name)), lotFacts(l)], run({ fields: [field('counted', `Cantidad contada, en ${inUnits(it)}`, 'amount', { item: it, hint: 'Todo lo que hay en el depósito, también lo reservado.' }), reason('¿Por qué hay diferencia?')], payload: v => ({ lot_id: l.id, counted_base: v.counted, reason: v.reason }), then: '#/existencias/' + l.id })]; },
  'lot.set_status': l => [para(strong(item(l.item_id).name), ` · hoy: ${LOT[l.state]}`), run({ fields: [field('state', 'Nuevo estado', 'select', { options: { AVAILABLE: ['QUARANTINED', 'UNAVAILABLE'], QUARANTINED: ['AVAILABLE', 'UNAVAILABLE'], UNAVAILABLE: ['AVAILABLE'] }[l.state].map(s => [s, LOT[s]]) }), reason()], payload: v => ({ id: l.id, state: v.state, reason: v.reason }), then: '#/existencias/' + l.id })],
  'allocation.propose': (r, lineId) => {
    const l = r.lines.find(x => x.line_id === lineId), it = item(l.item_id), site = find('sites', r.shelter_id), uncovered = r.progress[lineId].uncovered, lots = all('lots').filter(x => x.item_id === l.item_id).sort(byExpiry);
    const stop = x => x.problem ? 'no usar' : D(x.free) === 0n ? 'sin stock libre' : it.category === 'SHELTER_MATERIAL' && (find('organizations', x.supplied_by_org_id) || {}).is_sen && site.municipal_status !== 'ENABLED' ? 'el sitio no está habilitado' : null;
    const lot = field('lot_id', 'De qué lote', 'select', { hint: 'Primero los que vencen antes.', options: lots.map(x => [x.id, `${stop(x) ? `NO (${stop(x)}): ` : ''}${x.warehouse}, ${orgName(x.supplied_by_org_id)}: ${amount(x.free, it.base_unit)} libres${x.expires_on ? ', vence ' + day(x.expires_on) : ''}`, Boolean(stop(x))]) });
    return [[para(strong(siteName(r.shelter_id)), ` · ${it.name} · urgencia ${URGENCY[r.urgency].toLowerCase()}`), para('Falta cubrir: ', strong(base(uncovered, it))), lots.every(stop) && note('No hay ningún lote que se pueda usar para este pedido.', 'bad')],
      run({ fields: [lot, quantity(() => it, {}, n => { const x = find('lots', lot.input.value); return n > D(uncovered) ? `Es más de lo que falta cubrir (${amount(uncovered, it.base_unit)}).` : x && n > D(x.free) ? `En ese lote quedan ${amount(x.free, it.base_unit)} libres.` : null; })], payload: v => ({ request_id: r.id, line_id: lineId, ...v }), then: '#/pedidos/' + r.id, done: 'Asignación propuesta. Falta que otra persona la autorice.' })];
  },
  'allocation.authorize': a => [[allocationHead(a), allocationFacts(a)], run({ fields: [field('note', 'Nota', 'area', { optional: true, private: true })], payload: v => ({ allocation_id: a.id, note: v.note || '' }), then: '#/asignaciones/' + a.id, done: 'Asignación autorizada. El stock quedó reservado.' })],
  'allocation.reject': a => simple(a.id, '#/asignaciones/' + a.id, allocationHead(a)),
  'allocation.release': a => simple(a.id, '#/asignaciones/' + a.id, [allocationHead(a), note('El stock reservado vuelve a quedar libre.')]),
  'dispatch.plan': site => {
    const ready = all('allocations').filter(a => a.state === 'AUTHORIZED' && !a.dispatch_id && (find('requests', a.request_id) || {}).shelter_id === site.id), vehicles = all('vehicles').filter(v => v.state === 'AVAILABLE');
    const checks = ready.map(a => field('a-' + a.id, `${item(a.item_id).name}: ${base(a.base_amount, item(a.item_id))}`, 'check', { value: true }));
    return [[para(strong(site.name), ' · ', siteCheckText(site)), !freshSite(site) && note(`Antes de autorizarlo hará falta verificar el sitio (últimas ${policy().site_check_hours} horas).`, 'warn'), !vehicles.length && note('No hay vehículos disponibles.', 'bad')],
      command => ready.length ? online(command, { fields: [h('h2', null, 'Qué se lleva'), checks, rule(out => checks[0].fail(ready.some(a => out['a-' + a.id]) ? null : 'Elija al menos una.')),
        field('vehicle_id', 'Vehículo', 'select', { options: vehicles.map(v => [v.id, `${v.label} (${MODE[v.mode]})`]) }), field('operator', 'Responsable del viaje', 'select', { options: all('users').filter(u => u.roles.includes('FIELD')).map(u => [u.username, u.username]) }), field('route', 'Ruta', 'ref', { hint: 'Ejemplo: RUTA-DEMO-1.', list: all('routes').map(r => r.route), test: INVENTED })],
      payload: v => ({ shelter_id: site.id, allocation_ids: ready.filter(a => v['a-' + a.id]).map(a => a.id), vehicle_id: v.vehicle_id, operator: v.operator, route: v.route }), then: r => '#/despachos/' + r.id, done: 'Despacho planificado. Falta que otra persona lo autorice.' }) : note('No hay asignaciones autorizadas para este sitio.', 'warn')];
  },
  'dispatch.authorize': d => {
    const info = routeInfo(d.route), assessment = info ? info.assessment : 'NO_REPORTS', stops = blockers(d).filter(b => !b.includes(AGAIN));
    const accept = field('accept', 'Acepto la incertidumbre', 'check', { hint: 'No hay informes recientes y coincidentes de paso. Confirmé la ruta por mi cuenta y me hago responsable de esta decisión.', test: v => accept.node.hidden || v ? null : 'Para autorizar hace falta aceptarla de forma expresa.' });
    accept.node.hidden = assessment === 'REPORTED_PASSABLE';
    return [[dispatchHead(d), h('ul', { cls: 'log' }, loadText(d).map(t => h('li', null, t))), section('Sitio', para(siteCheckText(find('sites', d.shelter_id)))),
      section('Ruta ' + d.route, para(strong(ASSESS[assessment]), info && info.reports.length ? ` · ${reporters(info)}` : ''), ROUTE_NOTE(), info && h('ul', { cls: 'log' }, [...info.reports].reverse().slice(0, 5).map(routeReport))), stops.map(s => note(s, 'bad'))],
    command => assessment === 'REPORTED_CLOSED' ? note('No se puede autorizar por esta ruta. Cancele el despacho y planifique otro por una ruta distinta.', 'bad')
      : online(command, { fields: [field('route_basis', '¿En qué se basa para aceptar la ruta?', 'area', { hint: 'Los informes de arriba no alcanzan. Ejemplo: a quién consultó usted (el cargo) y cuándo.', private: true }), accept], refused: e => { if (e.code === 'ROUTE_UNCERTAIN') accept.node.hidden = false; },
        payload: v => ({ dispatch_id: d.id, route_basis: v.route_basis, accept_uncertain_route: !accept.node.hidden && v.accept }), then: '#/despachos/' + d.id, done: 'Despacho autorizado.' })];
  },
  'dispatch.cancel': d => simple(d.id, '#/despachos/' + d.id, [dispatchHead(d), note('La mercadería sigue reservada y el vehículo queda libre.')]),
  'dispatch.fail': d => simple(d.id, '#/despachos/' + d.id, [dispatchHead(d), note('El depósito deberá rendir la carga: qué volvió y qué se perdió.', 'warn')]),
  'dispatch.depart': d => [[dispatchHead(d), blockers(d).map(s => note(s, 'bad'))], run({ fields: [h('h2', null, 'Confirme lo que está cargado'), loadText(d).map((t, i) => field('c' + i, t, 'check', { must: 'Confirme que esta carga está en el vehículo.' }))], payload: () => ({ dispatch_id: d.id }), then: '#/despachos/' + d.id, done: 'Salida registrada.' })],
  'dispatch.record_cost': d => [dispatchHead(d), run({ fields: [field('amount_pyg', 'Costo en guaraníes', 'integer', { positive: true, hint: 'Sin puntos. Ejemplo: 350000.' }), field('document', 'Número de factura o comprobante', 'ref', { private: true })], payload: v => ({ dispatch_id: d.id, amount_pyg: Number(v.amount_pyg), document: v.document }), then: '#/despachos/' + d.id })],
  'delivery.add_evidence': c => [para(`Entrega del despacho ${c.dispatch_id}, informada por ${c.created_by}`), run({ fields: [field('kind', 'Tipo de evidencia', 'select', { options: options(EVIDENCE) }), field('reference', 'Número o código', 'ref', { hint: 'Ejemplo: RECIBO-0012.', private: true }), field('description', 'Detalle', 'text', { optional: true, private: true })], payload: v => ({ confirmation_id: c.id, kind: v.kind, reference: v.reference, description: v.description || '' }), then: '#/despachos/' + c.dispatch_id, done: 'Evidencia agregada.' })],
  'delivery.choose': d => {
    const list = reportsOf(d).filter(c => c.state === 'DISPUTED'), differs = l => list.some(o => o.lines.some(x => x.allocation_id === l.allocation_id && D(x.received) !== D(l.received)));
    return [[dispatchHead(d), h('div', { cls: 'versions' }, list.map((c, i) => h('div', { cls: 'version' }, h('h3', null, `Informe ${i + 1}: ${c.created_by}`), facts([...c.lines.map(l => { const a = find('allocations', l.allocation_id), it = item(a.item_id); return [it.name, [strong(amount(l.received, it.base_unit)), ` de ${num(a.base_amount)} `, differs(l) && tag('Distinto', 'warn')]]; }), ['Recibió', RECEIVER[c.receiver_role]], ['Fecha', when(c.captured_at)], ['Evidencia', evidenceOf(c).map(evidenceText).join(', ') || 'Falta']]))))],
      run({ fields: [field('chosen', '¿Cuál es el correcto?', 'select', { options: list.map((c, i) => [c.id, `Informe ${i + 1}: ${c.created_by}, ${when(c.captured_at)}`]) }), reason('¿Cómo lo sabe?')], payload: v => ({ confirmation_id: v.chosen, reason: v.reason }), then: '#/despachos/' + d.id, done: 'Informe elegido. El otro queda guardado.' })];
  },
  'delivery.verify': c => {
    const d = find('dispatches', c.dispatch_id), why = field('note', 'Nota', 'area', { optional: true, hint: 'Obligatoria si la cantidad es distinta de la informada.', private: true });
    return [[dispatchHead(d), section('Evidencia', h('ul', { cls: 'log' }, evidenceOf(c).map(e => h('li', null, evidenceText(e)))))], run({ fields: [
      c.lines.map(l => { const a = find('allocations', l.allocation_id), it = item(a.item_id); return field('v-' + a.id, `${it.name}: cantidad que da por recibida, en ${inUnits(it)}`, 'amount', { item: it, hint: `Se despacharon ${amount(a.base_amount, it.base_unit)} y se informaron ${amount(l.received, it.base_unit)}.`, value: typed(l.received), test: v => D(v) > D(a.base_amount) ? 'No puede ser más de lo despachado.' : null }); }), why,
      rule(out => !out.note && c.lines.some(l => D(out['v-' + l.allocation_id]) !== D(l.received)) ? why.fail('Explique por qué la cantidad es distinta de la informada.') : null)],
    payload: v => ({ confirmation_id: c.id, note: v.note || '', lines: c.lines.map(l => ({ allocation_id: l.allocation_id, received: v['v-' + l.allocation_id] })) }), then: '#/despachos/' + d.id, done: 'Entrega verificada.' })];
  },
  'goods.account': d => {
    const list = dispatchLines(d).filter(a => missing(a) > 0n);
    return [[dispatchHead(d), para('Anote lo que volvió al depósito y lo que se perdió o se dañó.')], run({ fields: [list.map(a => {
      const it = item(a.item_id), returned = field('r-' + a.id, `Volvió (${inUnits(it)})`, 'amount', { item: it }), gone = field('l-' + a.id, `Se perdió (${inUnits(it)})`, 'amount', { item: it });
      return { node: h('fieldset', { cls: 'line' }, h('legend', null, `${it.name}: sin rendir ${base(missing(a), it)}`), h('div', { cls: 'pair' }, returned.node, gone.node)), read: out => [returned.read(out), gone.read(out)].find(Boolean) || (D(out['r-' + a.id]) + D(out['l-' + a.id]) > missing(a) ? returned.fail('La suma es más de lo que falta rendir.') : null) };
    }), reason('¿Qué pasó?')], payload: v => ({ dispatch_id: d.id, reason: v.reason, lines: list.map(a => ({ allocation_id: a.id, returned: v['r-' + a.id], lost: v['l-' + a.id] })) }), then: '#/despachos/' + d.id, done: 'Carga rendida.' })];
  },
  'exception.resolve': e => [[para(strong(EXCEPTION[e.kind])), para(e.description)], run({ fields: [reason('¿Cómo se resolvió?')], payload: v => ({ id: e.id, reason: v.reason }), then: '#/excepciones' })],
};
// Which record each command works on, and the screen it came from
const TARGET = { request: ['requests', '#/pedidos/'], lot: ['lots', '#/existencias/'], allocation: ['allocations', '#/asignaciones/'], dispatch: ['dispatches', '#/despachos/'], goods: ['dispatches', '#/despachos/'], site: ['sites', '#/sitios/'], vehicle: ['vehicles', '#/vehiculos/'], delivery: ['confirmations', '#/despachos/'], exception: ['exceptions', '#/excepciones/'] };
function doView(command, id, extra) {
  if (!DO[command] || !can(command)) return lost('#/', 'Inicio');
  if (!id) return [back(command === 'lot.receive' ? '#/existencias' : command === 'site.create' ? '#/sitios' : '#/', 'Volver'), title(COMMAND[command]), DO[command]()[1](command)];
  const [store, screen] = { 'dispatch.plan': ['sites', '#/sitios/'], 'delivery.choose': ['dispatches', '#/despachos/'], 'allocation.propose': ['requests', '#/pedidos/'] }[command] || TARGET[command.split('.')[0]];
  const record = find(store, id);
  if (!record) return lost(screen.slice(0, -1), 'Volver');
  const [shown, makeForm] = DO[command](record, extra);
  return [back(['vehicles', 'exceptions'].includes(store) ? screen.slice(0, -1) : screen + enc(store === 'confirmations' ? record.dispatch_id : id), 'Volver'), title(COMMAND[command]), shown, makeForm(command, record)];
}

// ---------- Frame ----------
const NAV = [
  ['#/', 'Inicio', 'nav-home', () => true], ['#/pedido-nuevo', 'Nuevo pedido', 'nav-new-request', () => can('request.create')],
  ['#/pedidos', 'Pedidos', 'nav-requests', () => can('read.requests') || can('request.create')], ['#/existencias', 'Existencias', 'nav-stock', () => Boolean(S.snap && S.snap.lots)],
  ['#/despachos', 'Despachos', 'nav-dispatches', () => !S.me.roles.every(r => ['INTAKE', 'ADMIN'].includes(r))], ['#/sitios', 'Sitios', 'nav-sites', () => true],
  ['#/excepciones', 'Problemas', 'nav-exceptions', () => Boolean(S.snap && S.snap.exceptions)], ['#/cola', 'Sin enviar', 'nav-queue', () => can('request.create') || S.queue.length > 0],
  ['#/informe', 'Informe', 'nav-report', () => can('read.report')], ['#/config', 'Configuración', 'nav-setup', () => has('ADMIN') || can('vehicle.create')],
];
function frame() {
  $('brand').replaceChildren(strong('Ayuda por inundaciones'), h('span', { cls: 'synthetic', test: 'synthetic' }, 'PROTOTIPO · SOLO DATOS INVENTADOS'), S.me ? h('span', { cls: 'who' }, S.me.username, ' ', h('a', { href: '#/salir', test: 'logout' }, 'Salir')) : '');
  const here = '#/' + (location.hash.split('/')[1] || ''), nav = $('nav'), at = nav.scrollLeft;
  nav.hidden = !S.me;
  nav.replaceChildren(...(S.me ? NAV.filter(n => n[3]()) : []).map(([href, text, test]) => h('a', { href, test, 'aria-current': href === here && 'page' }, text)));
  const current = nav.querySelector('[aria-current]');
  nav.scrollLeft = current && (current.offsetLeft < at || current.offsetLeft + current.offsetWidth > at + nav.clientWidth) ? current.offsetLeft - 40 : at;
}
let statusKey = '';
function status() {
  const bar = $('status'), pending = S.queue.filter(op => op.state === 'PENDING').length, attention = S.queue.filter(op => ['CONFLICT', 'REJECTED'].includes(op.state) && (!S.me || mine(op))).length, at = S.snap && S.snap.received_at;
  bar.dataset.pending = pending; bar.dataset.attention = attention; bar.dataset.online = S.online;
  const age = !S.me ? '' : !at ? 'Sin datos todavía' : S.online && hoursSince(at) < 0.25 ? 'Datos de las ' + clock(at) : 'Datos: ' + ago(at), expired = Boolean(S.login && S.me) && location.hash !== '#/entrar';
  const key = [pending, attention, S.online, age, S.busy, S.login, expired, S.newVersion, Boolean(S.me)].join('|');
  if (key === statusKey) return;
  statusKey = key;
  const focused = bar.contains(document.activeElement) && document.activeElement.dataset.testid === 'sync-now';
  bar.className = !S.online || S.login ? 'off' : '';
  bar.replaceChildren(h('span', { cls: 'facts-line' }, strong(S.online ? 'Con conexión' : 'Sin conexión'), h('span', null, pending ? `${pending} sin enviar` : 'Todo enviado'), attention > 0 && h('a', { href: '#/cola', cls: 'alert' }, attention === 1 ? '1 necesita atención' : `${attention} necesitan atención`), age && h('span', null, age)),
    S.me && !S.login ? h('button', { type: 'button', test: 'sync-now', onclick: async () => {
      await kick();
      if (S.login) return;
      if (!S.online) notify('No hay conexión. Lo guardado sigue en este equipo y se enviará solo.', 'warn'); else if (!S.queue.some(op => op.state !== 'SENT')) notify('Todo está enviado y los datos están al día.');
    } }, S.busy ? pending ? 'Enviando…' : 'Actualizando…' : pending ? 'Enviar ahora' : 'Actualizar') : '');
  if (expired) bar.append(h('p', { cls: 'wide' }, `${S.login === 'other' ? 'Entró otra persona en este navegador.' : 'Su sesión venció.'}${pending ? ` Hay ${pending} sin enviar.` : ''} `, h('a', { href: '#/entrar' }, 'Iniciar sesión')));
  if (S.newVersion) bar.append(h('p', { cls: 'wide' }, 'Hay una versión nueva de la aplicación. ', h('button', { type: 'button', onclick: () => location.reload() }, 'Abrirla')));
  if (focused) { const button = bar.querySelector('button'); if (button) button.focus(); }
}
const copied = () => S.copy && S.copy.hash === location.hash ? S.copy.payload : null;
const VIEWS = {
  pedidos: (id, edit) => edit ? requestForm(id, copied()) : id ? requestView(id) : requestsView(), 'pedido-nuevo': () => requestForm(null, copied()),
  existencias: id => id ? lotView(id) : stockView(), asignaciones: id => id ? allocationView(id) : allocationsView(), despachos: (id, report) => report ? deliveryForm(id, copied()) : id ? dispatchView(id) : dispatchesView(),
  sitios: (id, check) => check ? siteCheckForm(id, copied()) : id ? siteView(id) : sitesView(), rutas: id => id ? routeView(id) : routesView(), 'ruta-informar': route => routeForm(route, copied()),
  excepciones: exceptionsView, conflicto: conflictView, cola: queueView, informe: reportView, importar: importView, config: configView, vehiculos: vehiclesView, salir: leaveView, hacer: doView, entrar: loginView,
};
function screen() {
  if (S.broken) return [title('No se puede trabajar en este equipo'), note('Este navegador no permite guardar datos. Salga del modo privado, libere espacio o use otro navegador.', 'bad')];
  if (!S.me) return loginView();
  const [name, ...rest] = location.hash.replace(/^#\/?/, '').split('/').map(decodeURIComponent);
  if (!S.snap && !['entrar', 'cola', 'salir'].includes(name)) return [title('Todavía no hay datos en este equipo'), none(S.online ? 'Trayendo los datos…' : 'Hace falta conexión una primera vez.')];
  try { return (VIEWS[name] || homeView)(...rest); } catch (error) {
    console.error(error);
    return [title('No se pudo mostrar esta pantalla'), none('Lo guardado en este equipo no se perdió.'), para(h('a', { href: '#/' }, 'Volver al inicio'))];
  }
}
function show(moved) {
  const main = $('main'), focused = document.activeElement, key = focused && main.contains(focused) && focused.dataset.testid;
  S.dirty = false;
  main.replaceChildren(...[screen()].flat(Infinity).filter(Boolean));
  frame(); status();
  const heading = main.querySelector('h1');
  document.title = (heading ? heading.textContent + ' · ' : '') + 'Ayuda por inundaciones';
  if (moved) { window.scrollTo(0, 0); if (heading) heading.focus({ preventScroll: true }); } else if (key) { const again = main.querySelector(`[data-testid="${CSS.escape(key)}"]`); if (again) again.focus({ preventScroll: true }); }
}
// New data arrived. Never touch a form somebody is filling in.
function redraw() {
  const main = $('main'), focused = document.activeElement;
  if (S.dirty || focused && main.contains(focused) && focused.closest('form') || main.querySelector('details[open]')) { frame(); status(); } else show();
}

window.addEventListener('hashchange', () => {
  if (S.noticeAt !== null && S.noticeAt !== location.hash) quiet();
  if (S.copy && S.copy.hash !== location.hash) S.copy = null;
  show(true);
});
window.addEventListener('online', () => { S.online = true; status(); kick(); });
window.addEventListener('offline', () => { S.online = false; status(); });
document.addEventListener('visibilitychange', () => { if (document.visibilityState === 'visible') { kick(); checkVersion(); } });
$('skip').addEventListener('click', event => { event.preventDefault(); $('main').focus(); });
setInterval(status, 60000);
Store.onChange(async kind => { // another tab saved something or changed the person
  if (kind === 'session') { const session = await Store.session().catch(() => null); if ((session && session.username) !== (S.me && S.me.username) && !S.dirty) location.reload(); return; }
  await readQueue(); redraw();
});
function checkVersion() { const sw = navigator.serviceWorker; if (sw && sw.controller) sw.controller.postMessage('check'); }
if ('serviceWorker' in navigator) {
  navigator.serviceWorker.register('/sw.js').catch(error => console.warn('Sin modo sin conexión:', error.message));
  navigator.serviceWorker.addEventListener('message', event => { if (event.data === 'new-version') { S.newVersion = true; status(); } });
  window.addEventListener('load', () => setTimeout(checkVersion, 3000));
}

(async () => {
  try { S.me = await Store.session(); S.snap = await Store.loadSnapshot(); S.queue = await Store.list(); } catch (error) { console.error(error); S.broken = true; }
  show();
  tick();
})();
})();
