// PWA: registro del service worker, prompt de instalación y wake lock.

let deferredPrompt = null;
const installListeners = new Set();

export function initPwa() {
  if ("serviceWorker" in navigator) {
    window.addEventListener("load", () => {
      navigator.serviceWorker.register("/sw.js").catch((e) => console.warn("SW no registrado:", e));
    });
  }
  // Chrome/Android dispara esto cuando la app es instalable; lo guardamos
  // para mostrar nuestro propio botón "Instalar app".
  window.addEventListener("beforeinstallprompt", (e) => {
    e.preventDefault();
    deferredPrompt = e;
    installListeners.forEach((fn) => fn(true));
  });
  window.addEventListener("appinstalled", () => {
    deferredPrompt = null;
    installListeners.forEach((fn) => fn(false));
  });
}

export const isStandalone = () =>
  window.matchMedia("(display-mode: standalone)").matches || navigator.standalone === true;

export const canInstall = () => !!deferredPrompt;

// Suscribe fn(disponible) a cambios de instalabilidad; devuelve la desuscripción.
export function onInstallAvailable(fn) {
  installListeners.add(fn);
  return () => installListeners.delete(fn);
}

export async function promptInstall() {
  if (!deferredPrompt) return false;
  deferredPrompt.prompt();
  const { outcome } = await deferredPrompt.userChoice;
  deferredPrompt = null;
  installListeners.forEach((fn) => fn(false));
  return outcome === "accepted";
}

// ============================================================
// WAKE LOCK: mantiene la pantalla prendida durante el entreno.
// El navegador lo suelta solo cuando la app pasa a segundo plano,
// así que se vuelve a pedir al regresar mientras siga activo.
// ============================================================
let wakeLock = null;
let wakeWanted = false;

async function acquireWakeLock() {
  if (!("wakeLock" in navigator) || !wakeWanted || wakeLock || document.visibilityState !== "visible") return;
  try {
    wakeLock = await navigator.wakeLock.request("screen");
    wakeLock.addEventListener("release", () => { wakeLock = null; });
  } catch { /* sin batería / no permitido: no es crítico */ }
}

document.addEventListener("visibilitychange", acquireWakeLock);

export function keepScreenOn(on) {
  wakeWanted = on;
  if (on) acquireWakeLock();
  else if (wakeLock) { wakeLock.release().catch(() => {}); wakeLock = null; }
}
