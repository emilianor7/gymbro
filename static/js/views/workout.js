import { api } from "../api.js";
import { el, esc, icons, toast, confirm, fmtDuration } from "../ui.js";
import { appHeader } from "../chrome.js";
import { navigate } from "../router.js";
import { keepScreenOn } from "../pwa.js";
import * as offline from "../offline.js";
import { scheduleRestPush, cancelRestPush } from "../push.js";
import { pickExercise } from "../exercise_picker.js";
import { groupSupersets, supersetWrapper, supersetTag, parseSuperset } from "../superset.js";

// e1RM estimado (fórmula de Epley): permite comparar PRs entre distintos rangos de reps.
const e1rm = (kg, reps) => (reps === 1 ? kg : kg * (1 + reps / 30));

// ============================================================
// TIMER DE DESCANSO
// Se calcula contra la hora de fin (no con un contador) porque con la
// pantalla bloqueada o la app en segundo plano el navegador frena los
// timers. La hora de fin queda en localStorage: si recargás o salís de
// la vista y volvés, el descanso sigue donde iba.
// ============================================================
const REST_KEY = "gymbro_rest";
let activeSessionId = null;   // sesión que se está mostrando en la vista
let restTimerHandle = null;
let restTimerEl = null;

function loadRest() {
  try { return JSON.parse(localStorage.getItem(REST_KEY)); } catch { return null; }
}

function startRestTimer(sessionId, seconds) {
  const rest = { sessionId: String(sessionId), endAt: Date.now() + seconds * 1000, total: seconds };
  localStorage.setItem(REST_KEY, JSON.stringify(rest));
  scheduleRestPush(seconds);
  showRestBar(rest);
}

// Retoma un descanso guardado para esta sesión, si todavía no terminó.
function resumeRestTimer(sessionId) {
  const rest = loadRest();
  if (!rest || rest.sessionId !== String(sessionId)) return;
  if (rest.endAt <= Date.now()) { localStorage.removeItem(REST_KEY); return; }
  showRestBar(rest);
}

function showRestBar(rest) {
  hideRestBar();
  const bar = el(`
    <div id="rest-bar" style="position:fixed;bottom:0;left:0;right:0;
      background:var(--bg-elev-2);border-top:2px solid var(--accent);
      padding:10px 16px calc(10px + var(--safe-bottom));display:flex;align-items:center;gap:12px;z-index:25;">
      <div style="flex-shrink:0;">
        <div style="font-size:10px;color:var(--text-muted);text-transform:uppercase;letter-spacing:0.06em;">Descanso</div>
        <div id="rest-count" style="font-family:var(--font-mono);font-size:22px;font-weight:700;color:var(--accent);"></div>
      </div>
      <div style="flex:1;height:4px;background:var(--border);border-radius:2px;">
        <div id="rest-prog" style="height:100%;background:var(--accent);border-radius:2px;width:100%;transition:width 1s linear;"></div>
      </div>
      <button id="rest-add" class="btn btn-sm" style="flex-shrink:0;">+15s</button>
      <button id="rest-skip" class="btn btn-sm" style="flex-shrink:0;">Saltar</button>
    </div>
  `);
  document.body.appendChild(bar);
  restTimerEl = bar;
  const countEl = bar.querySelector("#rest-count");
  const progEl = bar.querySelector("#rest-prog");
  const tick = () => {
    if (restTimerHandle) { clearTimeout(restTimerHandle); restTimerHandle = null; }
    const msLeft = rest.endAt - Date.now();
    if (msLeft <= 0) {
      clearRestTimer({ cancelPush: false });  // el push ya salió o está saliendo
      if (navigator.vibrate) navigator.vibrate([200,100,200]);
      toast("Descanso terminado!","success",2000);
      return;
    }
    const remaining = Math.ceil(msLeft / 1000);
    const m = Math.floor(remaining / 60);
    const sec = remaining % 60;
    countEl.textContent = m > 0 ? `${m}:${String(sec).padStart(2,"0")}` : `${sec}s`;
    progEl.style.width = `${Math.min(1, remaining/rest.total)*100}%`;
    // alinea el próximo tick al cambio de segundo
    restTimerHandle = setTimeout(tick, (msLeft % 1000) || 1000);
  };
  bar._tick = tick;
  bar.querySelector("#rest-skip").addEventListener("click", () => clearRestTimer());
  bar.querySelector("#rest-add").addEventListener("click", () => {
    rest.endAt += 15000;
    rest.total = Math.max(rest.total, Math.ceil((rest.endAt - Date.now()) / 1000));
    localStorage.setItem(REST_KEY, JSON.stringify(rest));
    scheduleRestPush((rest.endAt - Date.now()) / 1000);
    tick();
  });
  tick();
}

// Al volver a la app, recalcula de inmediato (el timeout pudo quedar frenado).
document.addEventListener("visibilitychange", () => {
  if (document.visibilityState === "visible" && restTimerEl) restTimerEl._tick();
});

// Saca la barra pero conserva el descanso guardado (salir de la vista).
function hideRestBar() {
  if (restTimerHandle) { clearTimeout(restTimerHandle); restTimerHandle = null; }
  if (restTimerEl) { restTimerEl.remove(); restTimerEl = null; }
}

// Cancela el descanso del todo (saltar, terminó, destildar serie, fin de sesión).
function clearRestTimer({ cancelPush = true } = {}) {
  const wasActive = !!loadRest();
  hideRestBar();
  localStorage.removeItem(REST_KEY);
  if (cancelPush && wasActive) cancelRestPush();
}

// ============================================================
// AJUSTE RÁPIDO DE KG / REPS
// Barra flotante sobre el teclado mientras se edita un input de la serie.
// Los botones no roban el foco (preventDefault en mousedown), así el
// teclado sigue abierto y el guardado on-blur de siempre sigue andando.
// ============================================================
// kg = discos del gym (se suma lo que dice el botón; el ± pasa a restar)
const QUICK_STEPS = { kg: [1.5, 2.5, 5, 10, 20], reps: [-1, 1] };
let quickBar = null;
let quickInput = null;
let quickHideTimer = null;

function positionQuickBar() {
  if (!quickBar) return;
  // Chrome Android no achica el layout con el teclado: se calcula con visualViewport
  const vv = window.visualViewport;
  const offset = vv ? Math.max(0, window.innerHeight - vv.height - vv.offsetTop) : 0;
  quickBar.style.bottom = `${offset}px`;
  // que la barra no tape el input que se está editando
  const ib = quickInput?.getBoundingClientRect();
  const bb = quickBar.getBoundingClientRect();
  if (ib && ib.bottom > bb.top - 8) window.scrollBy(0, ib.bottom - bb.top + 8);
}

function hideQuickBar() {
  if (!quickBar) return;
  quickBar.remove();
  quickBar = null;
  quickInput = null;
  window.visualViewport?.removeEventListener("resize", positionQuickBar);
  window.visualViewport?.removeEventListener("scroll", positionQuickBar);
}

// input: el <input> enfocado; base(): valor de partida si está vacío;
// next: { label, run } para el botón de la derecha.
function showQuickBar(input, field, base, next) {
  clearTimeout(quickHideTimer);
  hideQuickBar();
  quickInput = input;
  const fmt = (d) => `${d > 0 ? "+" : "−"}${String(Math.abs(d)).replace(".", ",")}`;
  const isKg = field === "kg";
  let sign = 1;  // kg: los discos suman; con ± pasan a restar
  quickBar = el(`
    <div class="quick-bar">
      ${isKg ? `<button class="quick-btn quick-sign" tabindex="-1">±</button>` : ""}
      ${QUICK_STEPS[field].map(d => `<button class="quick-btn" tabindex="-1" data-d="${d}">${fmt(d)}</button>`).join("")}
      <button class="quick-btn quick-next" tabindex="-1">${next.label}</button>
    </div>
  `);
  quickBar.addEventListener("mousedown", (e) => e.preventDefault());
  const stepBtns = quickBar.querySelectorAll("[data-d]");
  quickBar.querySelector(".quick-sign")?.addEventListener("click", (e) => {
    sign = -sign;
    e.currentTarget.classList.toggle("active", sign < 0);
    stepBtns.forEach(b => { b.textContent = fmt(sign * parseFloat(b.dataset.d)); });
  });
  stepBtns.forEach(btn => btn.addEventListener("click", () => {
    const cur = input.value === "" ? base() : parseFloat(input.value);
    let v = Math.max(0, (Number.isFinite(cur) ? cur : 0) + (isKg ? sign : 1) * parseFloat(btn.dataset.d));
    v = isKg ? Math.round(v * 100) / 100 : Math.round(v);
    input.value = String(v);
    if (navigator.vibrate) navigator.vibrate(8);
  }));
  quickBar.querySelector(".quick-next").addEventListener("click", next.run);
  document.body.appendChild(quickBar);
  positionQuickBar();
  window.visualViewport?.addEventListener("resize", positionQuickBar);
  window.visualViewport?.addEventListener("scroll", positionQuickBar);
}

// Agregar/quitar/reordenar ejercicios y descartar van directo a la API:
// antes hay que subir los cambios de series pendientes para no pisarlos.
async function ensureSynced() {
  await offline.flush();
  if (offline.pendingFor(activeSessionId) === 0) return true;
  toast("Sin conexión: esto necesita señal. Tus series quedan guardadas.", "error", 3000);
  return false;
}

function showRestPicker(currentSecs, onSelect) {
  const opts = [{label:"APAGADO",value:0},{label:"30s",value:30},{label:"1 min",value:60},{label:"1:30",value:90},{label:"2 min",value:120},{label:"3 min",value:180}];
  const ov = el(`
    <div class="sheet-overlay">
      <div class="sheet" style="padding:16px;">
        <div style="font-weight:600;font-size:15px;margin-bottom:16px;">Tiempo de descanso</div>
        <div style="display:grid;grid-template-columns:1fr 1fr 1fr;gap:8px;">
          ${opts.map(o=>`<button class="btn ${o.value===currentSecs?'btn-primary':''}" data-val="${o.value}" style="height:52px;font-size:15px;">${o.label}</button>`).join("")}
        </div>
      </div>
    </div>
  `);
  document.body.appendChild(ov);
  document.body.style.overflow = "hidden";
  ov.querySelectorAll("[data-val]").forEach(btn => btn.addEventListener("click", () => {
    document.body.style.overflow = ""; ov.remove(); onSelect(parseInt(btn.dataset.val));
  }));
  ov.addEventListener("click", e => { if (e.target===ov) { document.body.style.overflow=""; ov.remove(); } });
}

// ============================================================
// REORDER SHEET
// ============================================================
function showReorderSheet(exercises, refresh) {
  const items = exercises.map(se => ({ id: se.id, name: se.exercise.name }));

  const renderList = () => items.map((item, idx) => `
    <div class="list-item" data-idx="${idx}" style="display:flex;align-items:center;gap:12px;padding:12px 16px;">
      <span style="flex:1;font-size:15px;">${esc(item.name)}</span>
      <button class="icon-btn move-up" data-idx="${idx}" style="opacity:${idx===0?'0.3':'1'}">▲</button>
      <button class="icon-btn move-dn" data-idx="${idx}" style="opacity:${idx===items.length-1?'0.3':'1'}">▼</button>
    </div>
  `).join("");

  const ov = el(`
    <div class="sheet-overlay">
      <div class="sheet" style="padding:8px 0 16px;">
        <div style="width:36px;height:4px;background:var(--border);border-radius:2px;margin:8px auto 12px;"></div>
        <div style="font-weight:600;font-size:15px;padding:0 16px 12px;">Reordenar ejercicios</div>
        <div id="reorder-list">${renderList()}</div>
        <div style="padding:12px 16px 0;display:flex;gap:8px;">
          <button class="btn btn-ghost btn-block" id="cancel-reorder">Cancelar</button>
          <button class="btn btn-primary btn-block" id="save-reorder">Guardar</button>
        </div>
      </div>
    </div>
  `);

  const listEl = ov.querySelector("#reorder-list");

  const rebind = () => {
    listEl.innerHTML = renderList();
    listEl.querySelectorAll(".move-up").forEach(btn => {
      btn.addEventListener("click", () => {
        const i = parseInt(btn.dataset.idx);
        if (i === 0) return;
        [items[i-1], items[i]] = [items[i], items[i-1]];
        rebind();
      });
    });
    listEl.querySelectorAll(".move-dn").forEach(btn => {
      btn.addEventListener("click", () => {
        const i = parseInt(btn.dataset.idx);
        if (i === items.length-1) return;
        [items[i], items[i+1]] = [items[i+1], items[i]];
        rebind();
      });
    });
  };
  rebind();

  ov.querySelector("#cancel-reorder").addEventListener("click", () => ov.remove());
  ov.querySelector("#save-reorder").addEventListener("click", async () => {
    if (!await ensureSynced()) return;
    ov.remove();
    try {
      await Promise.all(items.map((item, idx) =>
        api.patchSessionExercise(item.id, { order_index: idx })
      ));
      await refresh();
    } catch(e) { toast("Error al reordenar","error"); }
  });

  ov.addEventListener("click", e => { if (e.target===ov) ov.remove(); });
  document.body.appendChild(ov);
}

// ============================================================
// VISTA PRINCIPAL
// ============================================================
export async function render(container, { id }) {
  activeSessionId = id;
  const view = el(`
    <div class="screen">
      <div id="header-slot"></div>
      <div class="content" style="padding-bottom:calc(96px + var(--safe-bottom));">
        <div class="stats-bar">
          <div class="stat"><div class="label">Duración</div><div class="value" id="stat-time">0s</div></div>
          <div class="stat"><div class="label">Volumen</div><div class="value" id="stat-vol">0 kg</div></div>
          <div class="stat"><div class="label">Series</div><div class="value" id="stat-sets">0</div></div>
        </div>
        <div id="sync-status" style="display:none;align-items:center;gap:8px;margin:0 0 12px;padding:8px 12px;
          border-radius:var(--radius);background:var(--bg-elev-1);font-size:13px;color:var(--text-muted);"></div>
        <div id="exercises"></div>
        <button class="btn btn-block mt-4" id="add-ex">${icons.plus}<span>Agregar ejercicio</span></button>
        <button class="btn btn-ghost btn-block mt-2" id="discard" style="color:var(--danger);">Descartar entrenamiento</button>
      </div>
    </div>
  `);

  const headerSlot = view.querySelector("#header-slot");
  const back = el(`<button class="icon-btn">${icons.chevronDown}</button>`);
  back.addEventListener("click", () => navigate("/routines"));
  const finishBtn = el(`<button class="btn btn-primary btn-sm btn-pill">Terminar</button>`);
  finishBtn.addEventListener("click", doFinish);
  headerSlot.appendChild(appHeader({ title: "Entreno", left: back, right: finishBtn }));
  container.replaceChildren(view);

  let session = null;
  let historyCache = new Map();
  let prCache = new Map();
  let restConfig = new Map();
  let notesCache = new Map();
  const techniqueOpen = new Map();  // se.id -> bool (estado del expandible por ejercicio)

  const exercisesEl = view.querySelector("#exercises");
  const statTime = view.querySelector("#stat-time");
  const statVol = view.querySelector("#stat-vol");
  const statSets = view.querySelector("#stat-sets");
  const timerHandle = setInterval(() => {
    if (session && !session.finished_at) statTime.textContent = fmtDuration(session.started_at);
  }, 1000);

  // Estado de sincronización: visible solo si hay cambios sin subir.
  // Cuando la cola de esta sesión se vacía, recarga desde el server solo si
  // hace falta (series creadas offline con id temporal, o algún cambio
  // descartado): recargar siempre haría perder el foco del input en uso.
  const syncEl = view.querySelector("#sync-status");
  let hadPending = offline.pendingFor(id) > 0;
  const onSync = (st) => {
    const n = offline.pendingFor(id);
    if (st.dropped) toast("Algunos cambios no se pudieron guardar", "error", 3000);
    if (n > 0) {
      syncEl.style.display = "flex";
      syncEl.textContent = st.syncing && st.online
        ? `Sincronizando ${n} cambio${n>1?"s":""}…`
        : `Sin conexión · ${n} cambio${n>1?"s":""} guardado${n>1?"s":""} en el celu`;
    } else {
      syncEl.style.display = "none";
      const hasTempIds = session?.exercises.some(se => se.sets.some(x => x.id < 0));
      if ((hadPending && hasTempIds) || st.dropped) refresh();
    }
    hadPending = n > 0;
  };
  const unsubSync = offline.onSyncChange(onSync);

  // Limpia el interval al salir de esta vista (bottom-nav, back del browser, etc.)
  const onHashChange = () => {
    if (location.hash !== `#/workout/${id}`) {
      clearInterval(timerHandle);
      hideRestBar();
      hideQuickBar();
      keepScreenOn(false);
      unsubSync();
      window.removeEventListener("hashchange", onHashChange);
    }
  };
  window.addEventListener("hashchange", onHashChange);

  const refresh = async () => {
    try { session = await offline.getSession(id); }
    catch (e) { toast(e.detail||"Error","error"); navigate("/routines"); return; }
    if (session.finished_at) { clearInterval(timerHandle); clearRestTimer(); keepScreenOn(false); navigate("/history"); return; }
    let vol=0, comp=0;
    for (const se of session.exercises)
      for (const s of se.sets)
        if (s.completed && s.kg && s.reps) { vol += s.kg*s.reps; comp++; }
    statVol.textContent = `${vol.toFixed(0)} kg`;
    statSets.textContent = comp;
    await loadHistory(session.exercises);
    // Auto-open de "Ver técnica" en el primer ejercicio activo (con image y sin sets completados)
    // solo si nunca lo abrieron/cerraron manualmente.
    const firstActive = session.exercises.find(se =>
      se.exercise.image_path && !se.sets.some(s => s.completed)
    );
    if (firstActive && !techniqueOpen.has(firstActive.id)) {
      techniqueOpen.set(firstActive.id, true);
    }
    await loadRestFromRoutine(session);
    exercisesEl.innerHTML = "";
    for (const g of groupSupersets(session.exercises, se => notesCache.get(se.id) ?? (se.note||""))) {
      const target = g.letter
        ? exercisesEl.appendChild(supersetWrapper(g.letter, g.items.length))
        : exercisesEl;
      for (const se of g.items)
        target.appendChild(renderExercise(se, refresh, historyCache, prCache, restConfig, notesCache, session, techniqueOpen));
    }
    if (!session.exercises.length)
      exercisesEl.innerHTML = `<div class="empty-state"><div class="em-title">Sin ejercicios</div><div>Agregá uno para empezar</div></div>`;
  };

  // El descanso no se copia a la sesion (SessionExercise no tiene rest_seconds),
  // asi que lo traemos de la rutina de origen la primera vez. Despues manda lo
  // que el usuario elija a mano en el picker.
  let restPrefilled = false;
  const loadRestFromRoutine = async (sess) => {
    if (restPrefilled || !sess.routine_id) return;
    restPrefilled = true;
    try {
      const routine = await offline.cachedGet(`routine:${sess.routine_id}`, () => api.getRoutine(sess.routine_id));
      const byExercise = new Map();
      for (const re of routine.exercises)
        if (!byExercise.has(re.exercise.id)) byExercise.set(re.exercise.id, re.rest_seconds);
      for (const se of sess.exercises) {
        if (restConfig.has(se.id)) continue;
        const secs = byExercise.get(se.exercise.id);
        if (secs != null) restConfig.set(se.id, secs);
      }
    } catch { /* si la rutina fue borrada, el descanso queda en manual */ }
  };

  const loadHistory = async (exs) => {
    const ids = [...new Set(exs.map(se=>se.exercise.id))];
    await Promise.all(ids.map(async exId => {
      if (historyCache.has(exId)) return;
      try {
        const hist = await offline.cachedGet(`hist:${exId}`, () => api.historyForExercise(exId, 10));
        const prev = hist.find(se=>se.session_id!==session.id)||null;
        const map = {};
        if (prev) for (const s of prev.sets) if (s.completed&&s.kg!=null&&s.reps!=null) map[s.set_number]=`${s.kg}kg x ${s.reps}`;
        historyCache.set(exId, map);
        let best=0;
        for (const se of hist) if (se.session_id!==session.id) for (const s of se.sets) {
          if (s.completed && s.kg!=null && s.kg>0 && s.reps!=null && s.reps>0) {
            const e = e1rm(s.kg, s.reps);
            if (e>best) best=e;
          }
        }
        prCache.set(exId, best);
      } catch { historyCache.set(exId,{}); prCache.set(exId,0); }
    }));
  };

  view.querySelector("#add-ex").addEventListener("click", async () => {
    if (!await ensureSynced()) return;
    pickExercise(async ex => {
      try {
        const se = await api.addSessionExercise(id, {exercise_id:ex.id});
        await api.addSessionSet(se.id, {kg:null,reps:null});
        await refresh();
      } catch(e) { toast(e.detail||"Error","error"); }
    });
  });

  view.querySelector("#discard").addEventListener("click", async () => {
    if (!await confirm("¿Descartar el entrenamiento?")) return;
    if (!await ensureSynced()) return;
    try { await api.discardSession(id); }
    catch (e) { toast(e.detail||"Error","error"); return; }
    clearInterval(timerHandle); clearRestTimer();
    toast("Descartado","success");
    navigate("/routines");
  });

  async function doFinish() {
    if (!session) return;
    const c = session.exercises.flatMap(se=>se.sets).filter(s=>s.completed).length;
    if (c===0 && !await confirm("No marcaste series. ¿Finalizar igual?")) return;
    clearInterval(timerHandle); clearRestTimer(); keepScreenOn(false);
    offline.finishSession(id);
    await offline.flush();
    if (offline.pendingFor(id) === 0) toast("¡Entrenamiento guardado!","success");
    else toast("Guardado en el celu: se sube solo cuando vuelva la señal","success",3500);
    navigate("/history");
  }

  keepScreenOn(true);
  await refresh();
  onSync({ online: navigator.onLine, syncing: false });
  if (session && !session.finished_at) resumeRestTimer(id);
}

// ============================================================
// CARD DE EJERCICIO
// ============================================================
function renderExercise(se, refresh, historyCache, prCache, restConfig, notesCache, session, techniqueOpen) {
  const prevMap = historyCache.get(se.exercise.id)||{};
  const bestE1rm = prCache.get(se.exercise.id)||0;
  const restSecs = restConfig.get(se.id)||0;
  const note = notesCache.get(se.id) ?? (se.note||"");
  const hasImage = !!se.exercise.image_path;
  const techOpen = techniqueOpen?.get(se.id) ?? false;

  const fmtRest = s => s===0?"APAGADO":s>=60?`${Math.floor(s/60)}:${String(s%60).padStart(2,"0")}`:`${s}s`;
  // En una superserie el descanso 0 no es "apagado por defecto": es a proposito,
  // hay que encadenar con el siguiente ejercicio.
  const restLabel = (parseSuperset(note) && restSecs === 0)
    ? "Sin descanso · seguí con el próximo"
    : `Descanso: ${fmtRest(restSecs)}`;

  const techniqueBlock = hasImage ? `
    <div class="technique-section">
      <button class="technique-toggle" style="display:flex;align-items:center;gap:8px;background:none;border:0;color:var(--text-muted);font-size:13px;padding:6px 0;cursor:pointer;">
        <span class="tech-caret" style="display:inline-block;transition:transform .15s;${techOpen?'transform:rotate(180deg);':''}">▾</span>
        <span class="tech-label">${techOpen ? 'Ocultar técnica' : 'Ver técnica'}</span>
      </button>
      <div class="technique-body" style="${techOpen ? '' : 'display:none;'}max-width:280px;margin:6px 0 10px;">
        <img src="${esc(se.exercise.image_path)}" loading="lazy" alt=""
          style="width:100%;aspect-ratio:1;border-radius:var(--radius);object-fit:cover;background:var(--bg-elev-2);display:block;">
      </div>
    </div>
  ` : "";

  const card = el(`
    <div class="card">
      <div class="card-header">
        <div class="ex-icon">${icons.dumbbell}</div>
        <div class="title">${esc(se.exercise.name)}</div>
        ${supersetTag(note)}
        <button class="icon-btn dots-btn">${icons.dots}</button>
      </div>
      ${techniqueBlock}
      <div class="rest-row" style="cursor:pointer;">${icons.timer}<span class="rest-label">${restLabel}</span></div>
      <textarea class="ex-note-input" placeholder="Agregar notas aqui...">${esc(note)}</textarea>
      <div class="sets">
        <div class="sets-head">
          <div>SERIE</div><div class="h-prev">ANTERIOR</div><div>KG</div><div>REPS</div><div>${icons.check}</div>
        </div>
        <div class="rows" style="display:contents;"></div>
      </div>
      <button class="add-set">${icons.plus}<span>Agregar serie</span></button>
    </div>
  `);

  const noteEl = card.querySelector(".ex-note-input");
  const autosizeNote = () => {
    noteEl.style.height = "auto";
    noteEl.style.height = noteEl.scrollHeight + "px";
  };
  // El alto se calcula recien cuando el textarea esta en el DOM y maquetado;
  // si se hace en este punto (nodo aun desprendido) scrollHeight da mal y la
  // nota queda recortada en ~2 lineas. Por eso lo diferimos al siguiente frame.
  requestAnimationFrame(autosizeNote);
  noteEl.addEventListener("input", () => {
    notesCache.set(se.id, noteEl.value);
    autosizeNote();
  });

  const rows = card.querySelector(".rows");
  // PR: el set con mayor e1RM de la sesión que supera el récord histórico.
  // Empates van al primer set (menor set_number).
  let prSetId = null;
  if (bestE1rm > 0) {
    let prVal = bestE1rm;
    for (const s of se.sets) {
      if (s.completed && s.kg > 0 && s.reps > 0) {
        const e = e1rm(s.kg, s.reps);
        if (e > prVal) {
          prVal = e;
          prSetId = s.id;
        }
      }
    }
  }
  // Sugerencia (placeholder) de cada serie pendiente: la última serie hecha
  // de este ejercicio en el entreno; si todavía no hay ninguna, lo que dice
  // la rutina y si no, lo de la sesión anterior.
  let lastDone = null;
  for (const s of [...se.sets].sort((a, b) => a.set_number - b.set_number)) {
    const isPR = s.id === prSetId;
    const prev = parsePrev(prevMap[s.set_number]);
    const suggest = s.completed ? null : {
      kg: lastDone?.kg ?? s.kg ?? prev?.kg ?? null,
      reps: lastDone?.reps ?? s.reps ?? prev?.reps ?? null,
    };
    rows.appendChild(renderSetRow(s, prevMap[s.set_number], suggest, refresh, isPR, se.id, restConfig));
    if (s.completed && s.kg != null && s.reps != null) lastDone = s;
  }

  if (hasImage) {
    const toggle = card.querySelector(".technique-toggle");
    const body = card.querySelector(".technique-body");
    const caret = card.querySelector(".tech-caret");
    const label = card.querySelector(".tech-label");
    toggle.addEventListener("click", () => {
      const nowOpen = body.style.display === "none";
      body.style.display = nowOpen ? "" : "none";
      caret.style.transform = nowOpen ? "rotate(180deg)" : "";
      label.textContent = nowOpen ? "Ocultar técnica" : "Ver técnica";
      techniqueOpen?.set(se.id, nowOpen);
    });
  }

  card.querySelector(".rest-row").addEventListener("click", () => {
    showRestPicker(restConfig.get(se.id)||0, val => {
      restConfig.set(se.id, val);
      card.querySelector(".rest-label").textContent = `Descanso: ${fmtRest(val)}`;
    });
  });

  card.querySelector(".add-set").addEventListener("click", () => {
    const last = se.sets[se.sets.length-1];
    offline.addSet(session.id, se.id, {kg:last?.kg??null, reps:last?.reps??null});
    refresh();
  });

  // menu 3 puntos
  card.querySelector(".dots-btn").addEventListener("click", (e) => {
    e.stopPropagation();
    const ov = el(`
      <div class="sheet-overlay">
        <div class="sheet" style="padding:8px 0 16px;">
          <div style="width:36px;height:4px;background:var(--border);border-radius:2px;margin:8px auto 16px;"></div>
          <button class="dots-opt" data-action="detail" style="display:flex;align-items:center;gap:14px;width:100%;border:0;background:none;padding:14px 20px;cursor:pointer;font-size:15px;color:var(--text);">
            <span style="font-size:18px;width:24px;text-align:center;">ⓘ</span> Ver detalle del ejercicio
          </button>
          <button class="dots-opt" data-action="reorder" style="display:flex;align-items:center;gap:14px;width:100%;border:0;background:none;padding:14px 20px;cursor:pointer;font-size:15px;color:var(--text);">
            <span style="font-size:18px;width:24px;text-align:center;">↕</span> Reordenar ejercicios
          </button>
          <button class="dots-opt" data-action="replace" style="display:flex;align-items:center;gap:14px;width:100%;border:0;background:none;padding:14px 20px;cursor:pointer;font-size:15px;color:var(--text);">
            <span style="font-size:18px;width:24px;text-align:center;">🔄</span> Reemplazar ejercicio
          </button>
          <button class="dots-opt" data-action="remove" style="display:flex;align-items:center;gap:14px;width:100%;border:0;background:none;padding:14px 20px;cursor:pointer;font-size:15px;color:var(--danger);">
            <span style="font-size:18px;width:24px;text-align:center;">🗑️</span> Eliminar ejercicio
          </button>
        </div>
      </div>
    `);

    ov.addEventListener("click", ev => { if (ev.target === ov) ov.remove(); });

    ov.querySelectorAll(".dots-opt").forEach(btn => {
      btn.addEventListener("click", async () => {
        ov.remove();
        const action = btn.dataset.action;

        if (action === "detail") {
          navigate(`/exercise/${se.exercise.id}`);

        } else if (action === "remove") {
          if (!await confirm(`¿Eliminar ${se.exercise.name}?`)) return;
          if (!await ensureSynced()) return;
          try {
            await api.deleteSessionExercise(se.id);
            await refresh();
          } catch(e) { toast(e.detail||"Error al eliminar","error"); }

        } else if (action === "replace") {
          if (!await ensureSynced()) return;
          pickExercise(async ex => {
            try {
              const newSe = await api.addSessionExercise(session.id, {exercise_id: ex.id});
              await api.addSessionSet(newSe.id, {kg: null, reps: null});
              await api.patchSessionExercise(newSe.id, {order_index: se.order_index ?? 0});
              await api.deleteSessionExercise(se.id);
              await refresh();
            } catch(e) { toast(e.detail||"Error al reemplazar","error"); }
          });

        } else if (action === "reorder") {
          showReorderSheet(session.exercises, refresh);
        }
      });
    });

    document.body.appendChild(ov);
  });

  return card;
}

// "50kg x 10" (columna ANTERIOR) -> { kg, reps }
function parsePrev(text) {
  const m = text?.match(/^([\d.]+)kg x (\d+)$/);
  return m ? { kg: parseFloat(m[1]), reps: parseInt(m[2]) } : null;
}

// ============================================================
// SET ROW - long press en numero para eliminar
// ============================================================
function renderSetRow(s, prevText, suggest, refresh, isPR, seId, restConfig) {
  const completed = s.completed;
  const numDisplay = isPR ? "🥇" : (completed ? "✓" : s.set_number);
  const numColor = completed && !isPR ? "var(--accent)" : "var(--text)";

  const kgVal = s.completed ? (s.kg ?? '') : '';
  const repsVal = s.completed ? (s.reps ?? '') : '';
  const kgPlaceholder = suggest?.kg ?? '';
  const repsPlaceholder = suggest?.reps ?? '';

  const row = el(`
    <div class="set-row ${completed?'completed':''}">
      <div class="num" style="cursor:pointer;color:${numColor};user-select:none;">${numDisplay}</div>
      <div class="prev ${prevText?'':'empty'}" style="${prevText?'cursor:pointer;':''}">${esc(prevText||'')}</div>
      <div><input class="set-input" type="number" inputmode="decimal" step="0.5" value="${kgVal}" placeholder="${kgPlaceholder}" data-field="kg"></div>
      <div><input class="set-input" type="number" inputmode="numeric" value="${repsVal}" placeholder="${repsPlaceholder}" data-field="reps"></div>
      <button class="check-btn">${icons.check}</button>
    </div>
  `);

  const kgIn = row.querySelector('[data-field="kg"]');
  const repsIn = row.querySelector('[data-field="reps"]');
  const numEl = row.querySelector(".num");
  const prevEl = row.querySelector(".prev");
  const checkBtn = row.querySelector(".check-btn");

  // Tap en el valor anterior (gris) -> cargar esos kg/reps en los inputs
  const prev = parsePrev(prevText);
  if (prev) prevEl.addEventListener("click", () => {
    if (s.completed) return;
    kgIn.value = prev.kg;
    repsIn.value = prev.reps;
  });

  const persistOnBlur = () => {
    if (!s.completed) return;
    const kg = kgIn.value===""?null:parseFloat(kgIn.value);
    const reps = repsIn.value===""?null:parseInt(repsIn.value);
    if (kg === s.kg && reps === s.reps) return;
    offline.logSet(activeSessionId, s.id, { kg, reps, completed: true });
    refresh();
  };
  kgIn.addEventListener("blur", persistOnBlur);
  repsIn.addEventListener("blur", persistOnBlur);

  const doToggle = async () => {
    // Campo vacío al marcar = se hizo lo sugerido (el placeholder)
    const kg = kgIn.value!=="" ? parseFloat(kgIn.value) : (!s.completed ? suggest?.kg ?? null : null);
    const reps = repsIn.value!=="" ? parseInt(repsIn.value) : (!s.completed ? suggest?.reps ?? null : null);
    if (!s.completed && (kg==null||reps==null)) { toast("Completá kg y reps primero","error"); return; }
    offline.logSet(activeSessionId, s.id, {kg, reps, completed:!s.completed});
    if (!s.completed) { const secs=restConfig.get(seId)||0; if (secs>0) startRestTimer(activeSessionId, secs); }
    else clearRestTimer();
    await refresh();
  };
  checkBtn.addEventListener("click", doToggle);

  // Ajuste rápido: si el input está vacío parte del valor sugerido (placeholder).
  const baseKg = () => parseFloat(kgIn.placeholder) || prev?.kg || 0;
  const baseReps = () => parseInt(repsIn.placeholder) || prev?.reps || 0;
  kgIn.addEventListener("focus", () => showQuickBar(kgIn, "kg", baseKg, {
    label: "Reps →", run: () => repsIn.focus(),
  }));
  repsIn.addEventListener("focus", () => showQuickBar(repsIn, "reps", baseReps, {
    label: s.completed ? "Listo" : "✓ Listo",
    run: () => { hideQuickBar(); if (s.completed) repsIn.blur(); else { repsIn.blur(); doToggle(); } },
  }));
  // demora corta: si el foco pasa de kg a reps la barra se reemplaza sin parpadear
  const onFocusOut = () => { quickHideTimer = setTimeout(hideQuickBar, 120); };
  kgIn.addEventListener("blur", onFocusOut);
  repsIn.addEventListener("blur", onFocusOut);

  let longPressTimer = null;
  numEl.addEventListener("touchstart", () => {
    longPressTimer = setTimeout(async () => {
      if (await confirm(`¿Eliminar serie ${s.set_number}?`)) {
        offline.deleteSet(activeSessionId, s.id);
        await refresh();
      }
    }, 600);
  }, {passive:true});
  numEl.addEventListener("touchend", () => clearTimeout(longPressTimer));
  numEl.addEventListener("touchmove", () => clearTimeout(longPressTimer));
  numEl.addEventListener("click", doToggle);

  return row;
}
