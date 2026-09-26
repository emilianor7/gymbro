// Modo offline del entreno en vivo.
//
// La vista de entreno trabaja sobre una copia local de la sesión: cada
// cambio de serie (marcar, editar, agregar, borrar) y el "Terminar" se
// aplican al instante en esa copia y se encolan. La cola se sincroniza en
// orden contra la API cuando hay señal. Así el gym sin cobertura no frena
// el entreno, y con señal la UI no espera el round-trip.
//
// Las series creadas offline llevan un id negativo temporal que se
// reemplaza por el real cuando el server las crea.

import { api, auth } from "./api.js";

const Q_KEY = "gymbro_queue";
const C_PREFIX = "gymbro_cache:";
const listeners = new Set();

const readJSON = (key, fallback) => {
  try { return JSON.parse(localStorage.getItem(key)) ?? fallback; } catch { return fallback; }
};
const writeJSON = (key, value) => {
  try { localStorage.setItem(key, JSON.stringify(value)); } catch { /* storage lleno o bloqueado */ }
};

const loadQueue = () => readJSON(Q_KEY, []);
const saveQueue = (q) => { writeJSON(Q_KEY, q); notify(); };

export const isNetworkError = (e) => e?.status === 0;

// ============================================================
// LECTURAS CON RESPALDO LOCAL
// ============================================================

// GET que guarda la última respuesta buena y la devuelve si no hay red.
export async function cachedGet(key, fetcher) {
  try {
    const data = await fetcher();
    writeJSON(C_PREFIX + key, data);
    return data;
  } catch (e) {
    if (isNetworkError(e)) {
      const hit = readJSON(C_PREFIX + key, null);
      if (hit) return hit;
    }
    throw e;
  }
}

const sessKey = (sid) => `${C_PREFIX}session:${sid}`;
const getLocalSession = (sid) => readJSON(sessKey(sid), null);
const saveLocalSession = (s) => writeJSON(sessKey(s.id), s);

export const pendingFor = (sid) => loadQueue().filter((op) => op.sid === String(sid)).length;
export const pendingCount = () => loadQueue().length;

// Sesión para la vista: si hay cambios sin sincronizar, la copia local
// (que ya los tiene aplicados); si no, la del server con respaldo local.
export async function getSession(sid) {
  if (pendingFor(sid) > 0) {
    const local = getLocalSession(sid);
    if (local) { flush(); return local; }
  }
  return cachedGet(`session:${sid}`, () => api.getSession(sid));
}

// ============================================================
// CAMBIOS (optimistas + cola)
// ============================================================
let inflightQid = null;
const newQid = () => `${Date.now()}-${Math.random().toString(36).slice(2, 8)}`;

function enqueue(sid, op, applyLocal) {
  const s = getLocalSession(sid);
  if (s) { applyLocal(s); saveLocalSession(s); }
  const q = loadQueue();
  q.push({ ...op, qid: newQid(), sid: String(sid), uid: auth.user?.id ?? null });
  saveQueue(q);
  flush();
}

function findSet(s, setId) {
  for (const se of s.exercises) {
    const i = se.sets.findIndex((x) => x.id === setId);
    if (i >= 0) return { se, i };
  }
  return null;
}

// Mismo criterio que crud.log_set: kg/reps null no pisan el valor.
export function logSet(sid, setId, { kg, reps, completed }) {
  const at = new Date().toISOString();
  const data = { kg, reps, completed, completed_at: completed ? at : null };
  enqueue(sid, { type: "log", setId, data }, (s) => {
    const f = findSet(s, setId);
    if (!f) return;
    const set = f.se.sets[f.i];
    if (kg != null) set.kg = kg;
    if (reps != null) set.reps = reps;
    set.completed = completed;
    set.completed_at = completed ? at : null;
  });
}

export function addSet(sid, seId, { kg, reps }) {
  const tempId = -(Date.now() * 1000 + Math.floor(Math.random() * 1000));
  enqueue(sid, { type: "add", seId, tempId, data: { kg, reps } }, (s) => {
    const se = s.exercises.find((x) => x.id === seId);
    if (!se) return;
    const n = se.sets.reduce((m, x) => Math.max(m, x.set_number), 0) + 1;
    se.sets.push({
      id: tempId, set_number: n, set_type: "normal", kg, reps,
      rpe: null, effort: null, completed: false, completed_at: null,
    });
  });
}

export function deleteSet(sid, setId) {
  const applyLocal = (s) => {
    const f = findSet(s, setId);
    if (!f) return;
    const [removed] = f.se.sets.splice(f.i, 1);
    // renumera igual que crud.delete_session_set
    for (const x of f.se.sets) if (x.set_number > removed.set_number) x.set_number--;
  };
  // Serie creada offline que todavía no subió: se cancela en la cola
  // en vez de crearla y borrarla en el server.
  const q = loadQueue();
  const addOp = q.find((op) => op.type === "add" && op.tempId === setId);
  if (addOp && addOp.qid !== inflightQid) {
    const s = getLocalSession(sid);
    if (s) { applyLocal(s); saveLocalSession(s); }
    saveQueue(q.filter((op) => op.qid !== addOp.qid && op.setId !== setId));
    return;
  }
  enqueue(sid, { type: "delete", setId }, applyLocal);
}

export function finishSession(sid) {
  const at = new Date().toISOString();
  enqueue(sid, { type: "finish", data: { finished_at: at } }, (s) => { s.finished_at = at; });
}

// ============================================================
// SINCRONIZACIÓN
// ============================================================
let flushing = null;

export function flush() {
  if (!flushing) flushing = doFlush().finally(() => { flushing = null; notify(); });
  return flushing;
}

// Reemplaza el id temporal por el real en la cola y en la copia local.
function remapTempId(sid, tempId, realId) {
  const q = loadQueue();
  for (const op of q) if (op.setId === tempId) op.setId = realId;
  writeJSON(Q_KEY, q);
  const s = getLocalSession(sid);
  const f = s && findSet(s, tempId);
  if (f) { f.se.sets[f.i].id = realId; saveLocalSession(s); }
}

async function runOp(op) {
  switch (op.type) {
    case "log": return api.logSet(op.setId, op.data);
    case "delete": return api.deleteSessionSet(op.setId);
    case "finish": return api.finishSession(op.sid, op.data);
    case "add": {
      const real = await api.addSessionSet(op.seId, op.data);
      remapTempId(op.sid, op.tempId, real.id);
      return real;
    }
  }
}

async function doFlush() {
  let dropped = 0;
  for (;;) {
    const op = loadQueue()[0];
    if (!op || !auth.isAuthed) break;
    // Cambios de otro usuario que quedaron en este celu: no se pueden subir.
    if (op.uid != null && auth.user?.id != null && op.uid !== auth.user.id) {
      saveQueue(loadQueue().filter((x) => x.qid !== op.qid));
      continue;
    }
    inflightQid = op.qid;
    try {
      await runOp(op);
    } catch (e) {
      // sin red o token vencido: se reintenta más tarde, sin perder nada
      if (isNetworkError(e) || e.status === 401) { inflightQid = null; return; }
      // error de negocio (serie ya borrada, sesión ya finalizada...): se descarta
      console.warn("GymBro: cambio offline descartado", op, e);
      dropped++;
    }
    inflightQid = null;
    saveQueue(loadQueue().filter((x) => x.qid !== op.qid));
  }
  if (dropped) notify({ dropped });
}

// ============================================================
// SUSCRIPCIÓN (indicador de estado en la UI)
// ============================================================

// fn({ pending, online, syncing, dropped? }); devuelve la desuscripción.
export function onSyncChange(fn) {
  listeners.add(fn);
  return () => listeners.delete(fn);
}

function notify(extra = {}) {
  const state = { pending: pendingCount(), online: navigator.onLine, syncing: !!flushing, ...extra };
  listeners.forEach((fn) => fn(state));
}

export function initOffline() {
  window.addEventListener("online", () => flush());
  window.addEventListener("offline", () => notify());
  document.addEventListener("visibilitychange", () => {
    if (document.visibilityState === "visible" && pendingCount()) flush();
  });
  // navigator.onLine miente seguido (wifi del gym sin internet): reintento periódico
  setInterval(() => { if (pendingCount() && !flushing) flush(); }, 15000);
  if (pendingCount()) flush();
}

// Al cerrar sesión se borran las lecturas cacheadas (la cola se conserva
// y se descarta sola si entra otro usuario).
export function clearCache() {
  for (let i = localStorage.length - 1; i >= 0; i--) {
    const k = localStorage.key(i);
    if (k && k.startsWith(C_PREFIX)) localStorage.removeItem(k);
  }
}
