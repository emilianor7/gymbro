import { route, start, navigate } from "./router.js";
import { auth, api } from "./api.js";
import { initPwa } from "./pwa.js";
import { initOffline } from "./offline.js";

import * as login from "./views/login.js";
import * as routines from "./views/routines.js";
import * as routineEdit from "./views/routine_edit.js";
import * as workout from "./views/workout.js";
import * as entrenar from "./views/entrenar.js";
import * as history from "./views/history.js";
import * as profile from "./views/profile.js";
import * as coach from "./views/coach.js";
import * as importRoutine from "./views/import_routine.js";
import * as exerciseDetail from "./views/exercise_detail.js";

const app = document.getElementById("app");

const requireAuth = (handler) => (params) => {
  if (!auth.isAuthed) {
    navigate("/login");
    return;
  }
  handler(app, params);
};

route("/", () => {
  if (auth.isAuthed) navigate("/routines");
  else navigate("/login");
});

route("/login", () => login.render(app));

route("/routines", requireAuth((app) => routines.render(app)));
route("/routines/:id", requireAuth((app, p) => routineEdit.render(app, p)));

route("/workout", requireAuth((app) => entrenar.render(app)));
route("/workout/:id", requireAuth((app, p) => workout.render(app, p)));

route("/history", requireAuth((app) => history.render(app)));
route("/coach", requireAuth((app) => coach.render(app)));
route("/profile", requireAuth((app) => profile.render(app)));

route("/exercise/:id", requireAuth((app, p) => exerciseDetail.render(app, p)));

// ruta publica para importar rutinas compartidas
route("/import/:token", (params) => importRoutine.render(app, params));

// renovar el token mientras la app se use (max 1 vez cada 12 h), asi la sesion
// solo vence si pasan 30 dias sin abrirla
const REFRESH_KEY = "gymbro_token_refreshed";
async function refreshToken() {
  if (!auth.isAuthed || !navigator.onLine) return;
  let last = 0;
  try { last = Number(localStorage.getItem(REFRESH_KEY)) || 0; } catch {}
  if (Date.now() - last < 12 * 3600 * 1000) return;
  try {
    const res = await api.refresh();
    auth.set(res.access_token, res.user);
    localStorage.setItem(REFRESH_KEY, String(Date.now()));
  } catch { /* si fallo por red, se reintenta la proxima vez */ }
}
document.addEventListener("visibilitychange", () => {
  if (document.visibilityState === "visible") refreshToken();
});

initPwa();
initOffline();
start();
refreshToken();
