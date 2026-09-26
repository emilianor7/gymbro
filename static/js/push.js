// Aviso de fin de descanso por Web Push: llega aunque el celu esté
// bloqueado. El server programa el push; este módulo registra el
// dispositivo y le avisa al server cuándo arranca/cancela un descanso.

import { api } from "./api.js";

const EP_KEY = "gymbro_push_endpoint";

export const pushSupported = () =>
  "serviceWorker" in navigator && "PushManager" in window && "Notification" in window;

const storedEndpoint = () => { try { return localStorage.getItem(EP_KEY); } catch { return null; } };

// Activo en este dispositivo: permiso dado y suscripción registrada.
export const pushEnabled = () =>
  pushSupported() && Notification.permission === "granted" && !!storedEndpoint();

export const pushBlocked = () => pushSupported() && Notification.permission === "denied";

function b64urlToBytes(b64) {
  const pad = "=".repeat((4 - (b64.length % 4)) % 4);
  const raw = atob((b64 + pad).replace(/-/g, "+").replace(/_/g, "/"));
  return Uint8Array.from(raw, (c) => c.charCodeAt(0));
}

// Tiene que llamarse desde un toque del usuario (pide permiso).
export async function enablePush() {
  if (!pushSupported()) throw new Error("Este navegador no soporta avisos");
  const perm = await Notification.requestPermission();
  if (perm !== "granted") throw new Error("Permiso de notificaciones denegado");
  const reg = await navigator.serviceWorker.ready;
  let sub = await reg.pushManager.getSubscription();
  if (!sub) {
    const { key } = await api.pushPublicKey();
    sub = await reg.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: b64urlToBytes(key) });
  }
  const json = sub.toJSON();
  await api.pushSubscribe({ endpoint: json.endpoint, keys: json.keys });
  localStorage.setItem(EP_KEY, json.endpoint);
}

export async function disablePush() {
  const ep = storedEndpoint();
  localStorage.removeItem(EP_KEY);
  if (ep) await api.pushUnsubscribe(ep).catch(() => {});
  const reg = await navigator.serviceWorker.getRegistration();
  const sub = await reg?.pushManager.getSubscription();
  if (sub) await sub.unsubscribe().catch(() => {});
}

export async function testPush() {
  const ep = storedEndpoint();
  if (!ep) throw new Error("Avisos no activados");
  await api.pushTest(ep);
}

// Best effort: sin señal o sin avisos activados simplemente no hace nada
// (el descanso en pantalla sigue funcionando igual).
export function scheduleRestPush(seconds) {
  const ep = storedEndpoint();
  if (!ep || !pushEnabled() || seconds < 1) return;
  api.pushScheduleRest(ep, Math.round(seconds)).catch(() => {});
}

export function cancelRestPush() {
  if (!storedEndpoint()) return;
  api.pushCancelRest().catch(() => {});
}
