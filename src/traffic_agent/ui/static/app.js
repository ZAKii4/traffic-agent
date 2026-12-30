// Traffic Agent — Interface Web moderne connectée à l'API FastAPI (zéro dépendance externe)

const CLASS_LABELS = {
  car: "Voitures",
  truck: "Camions",
  bus: "Bus",
  motorcycle: "Motos",
  bicycle: "Vélos",
};

const CLASS_COLORS = {
  car: "#3b82f6",
  truck: "#f59e0b",
  bus: "#8b5cf6",
  motorcycle: "#ec4899",
  bicycle: "#10b981",
};

const STATUS_LABELS = {
  pending: "En attente",
  running: "En cours",
  done: "Terminé",
  failed: "Échec",
};

const RULE_LABELS = {
  wrong_way: "Contre-sens détecté",
  congestion: "Pic de congestion",
  heavy_vehicle_surge: "Afflux de poids lourds",
  camera_silence: "Caméra sans trafic",
};

const SEVERITY_LABELS = {
  high: "Critique",
  medium: "Moyenne",
  low: "Faible",
};

const state = {
  token: sessionStorage.getItem("ta_token") || null,
  username: sessionStorage.getItem("ta_user") || "admin",
  cameras: [],
  activeView: "dashboard",
  alertSeverity: "",
  photoFile: null,
  videoFile: null,
  activeJobId: null,
  pollTimer: null,
  editorImage: null,
  editorLines: [
    { id: "vers_camera", label: "Vers la caméra", color: "#facc15", x1: 0.05, y1: 0.72, x2: 0.45, y2: 0.72, expected: "in" },
    { id: "s_eloigne", label: "Qui s'éloigne", color: "#38bdf8", x1: 0.55, y1: 0.48, x2: 0.92, y2: 0.48, expected: "out" },
  ],
  draggingHandle: null,
};

const $ = (id) => document.getElementById(id);

function escapeHtml(str) {
  return String(str ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;");
}

function toast(message, type = "info") {
  const el = document.createElement("div");
  el.className = `toast ${type === "error" ? "toast-error" : type === "success" ? "toast-success" : ""}`;
  el.textContent = message;
  $("toast-container").appendChild(el);
  setTimeout(() => el.remove(), 4000);
}

function formatDateTime(iso) {
  if (!iso) return "—";
  const d = new Date(iso);
  return Number.isNaN(d.getTime())
    ? iso
    : d.toLocaleString("fr-FR", { dateStyle: "short", timeStyle: "short" });
}

function toIsoWithTimezone(localValue) {
  if (!localValue) return null;
  const d = new Date(localValue);
  if (Number.isNaN(d.getTime())) return null;
  const offsetMin = -d.getTimezoneOffset();
  const sign = offsetMin >= 0 ? "+" : "-";
  const abs = Math.abs(offsetMin);
  const hh = String(Math.floor(abs / 60)).padStart(2, "0");
  const mm = String(abs % 60).padStart(2, "0");
  return `${localValue}:00${sign}${hh}:${mm}`;
}

async function apiFetch(path, options = {}) {
  const headers = new Headers(options.headers || {});
  if (state.token) {
    headers.set("Authorization", `Bearer ${state.token}`);
  }
  const response = await fetch(path, { ...options, headers });
  if (response.status === 401 && path !== "/api/v1/auth/token") {
    logout("Session expirée. Veuillez vous reconnecter.");
    throw new Error("Session expirée");
  }
  if (!response.ok) {
    let detail = `Erreur serveur (${response.status})`;
    try {
      const body = await response.json();
      if (body && typeof body.detail === "string") detail = body.detail;
    } catch {
      // réponse non-JSON
    }
    throw new Error(detail);
  }
  return response;
}

/* ==================== SUPERVISION /READY ==================== */
async function checkReadiness() {
  const pill = $("login-status-pill");
  const side = $("sidebar-status");
  try {
    const r = await fetch("/ready");
    const data = await r.json();
    if (r.ok && data.status === "ready") {
      pill.className = "status-pill status-ok";
      pill.innerHTML = '<span class="dot"></span> Serveur opérationnel';
      side.style.color = "#34d399";
      side.innerHTML = '<span class="dot"></span> Système prêt';
    } else {
      pill.className = "status-pill status-warn";
      pill.innerHTML = '<span class="dot"></span> Service partiellement disponible';
      side.style.color = "#fbbf24";
      side.innerHTML = '<span class="dot"></span> Mode dégradé';
    }
  } catch {
    pill.className = "status-pill status-err";
    pill.innerHTML = '<span class="dot"></span> Serveur hors ligne';
    side.style.color = "#f87171";
    side.innerHTML = '<span class="dot"></span> Hors ligne';
  }
}

/* ==================== AUTHENTIFICATION ==================== */
function showApp() {
  $("login-screen").classList.add("hidden");
  $("app-shell").classList.remove("hidden");
  $("user-name").textContent = state.username;
  $("user-avatar").textContent = state.username.slice(0, 1).toUpperCase();
  initAfterLogin();
}

function logout(reason = null) {
  stopPolling();
  state.token = null;
  sessionStorage.removeItem("ta_token");
  $("app-shell").classList.add("hidden");
  $("login-screen").classList.remove("hidden");
  $("login-password").value = "";
  if (reason) toast(reason, "error");
  checkReadiness();
}

$("toggle-password").addEventListener("click", () => {
  const input = $("login-password");
  input.type = input.type === "password" ? "text" : "password";
});

$("login-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const errBox = $("login-error");
  errBox.classList.add("hidden");
  const username = $("login-username").value.trim();
  const password = $("login-password").value;
  if (!username || !password) {
    errBox.textContent = "Veuillez saisir votre identifiant et votre mot de passe.";
    errBox.classList.remove("hidden");
    return;
  }
  const btn = $("login-submit");
  btn.disabled = true;
  btn.textContent = "Connexion...";
  try {
    const body = new URLSearchParams({ username, password });
    const r = await apiFetch("/api/v1/auth/token", {
      method: "POST",
      headers: { "Content-Type": "application/x-www-form-urlencoded" },
      body,
    });
    const data = await r.json();
    state.token = data.access_token;
    state.username = username;
    sessionStorage.setItem("ta_token", state.token);
    sessionStorage.setItem("ta_user", state.username);
    showApp();
  } catch (err) {
    errBox.textContent = err.message;
    errBox.classList.remove("hidden");
  } finally {
    btn.disabled = false;
    btn.textContent = "Se connecter";
  }
});

$("logout-btn").addEventListener("click", () => logout());

/* ==================== NAVIGATION ==================== */
function switchView(viewName) {
  state.activeView = viewName;
  document.querySelectorAll(".view").forEach((v) => v.classList.add("hidden"));
  $(`view-${viewName}`).classList.remove("hidden");
  document.querySelectorAll(".nav-item[data-view]").forEach((btn) => {
    btn.classList.toggle("active", btn.dataset.view === viewName);
  });

  if (viewName === "dashboard") loadDashboard();
  if (viewName === "analyze") loadJobsHistory();
  if (viewName === "alerts") loadAlerts();
  if (viewName === "cameras") renderCamerasView();
}

document.querySelectorAll(".nav-item[data-view]").forEach((btn) => {
  btn.addEventListener("click", () => switchView(btn.dataset.view));
});

document.querySelectorAll("[data-goto]").forEach((btn) => {
  btn.addEventListener("click", () => switchView(btn.dataset.goto));
});

/* ==================== CHARGEMENT CAMÉRAS ==================== */
async function loadCameras() {
  const r = await apiFetch("/api/v1/cameras");
  const data = await r.json();
  state.cameras = data.items || [];

  const selects = ["dash-camera", "alerts-camera", "chat-camera"];
  for (const id of selects) {
    const sel = $(id);
    const current = sel.value;
    sel.innerHTML = '<option value="">Toutes les caméras</option>';
    for (const cam of state.cameras) {
      const opt = document.createElement("option");
      opt.value = cam.id;
      opt.textContent = cam.description ? `${cam.id} — ${cam.description}` : cam.id;
      sel.appendChild(opt);
    }
    sel.value = current;
  }

  const videoSel = $("video-camera");
  videoSel.innerHTML = "";
  for (const cam of state.cameras) {
    const opt = document.createElement("option");
    opt.value = cam.id;
    opt.textContent = cam.description ? `${cam.id} — ${cam.description}` : cam.id;
    videoSel.appendChild(opt);
  }
  updateVideoCameraDesc();
}

function updateVideoCameraDesc() {
  const cam = state.cameras.find((c) => c.id === $("video-camera").value);
  $("video-camera-desc").textContent = cam
    ? `${cam.lines.length} ligne(s) de comptage configurée(s).`
    : "";
}
$("video-camera").addEventListener("change", updateVideoCameraDesc);

/* ==================== VUE 1 : TABLEAU DE BORD ==================== */
function renderDonutChart(container, byClass) {
  const entries = Object.entries(byClass || {}).filter(([, v]) => v > 0);
  if (!entries.length) {
    container.innerHTML = '<div class="empty-state">Aucune donnée de véhicules pour le moment.</div>';
    return;
  }
  const total = entries.reduce((sum, [, v]) => sum + v, 0);
  const radius = 70;
  const circ = 2 * Math.PI * radius;
  let offset = 0;

  const slices = entries
    .map(([cls, count]) => {
      const pct = count / total;
      const len = pct * circ;
      const color = CLASS_COLORS[cls] || "#64748b";
      const circle = `<circle cx="90" cy="90" r="${radius}" fill="none" stroke="${color}"
        stroke-width="26" stroke-dasharray="${len.toFixed(2)} ${(circ - len).toFixed(2)}"
        stroke-dashoffset="${(-offset).toFixed(2)}" transform="rotate(-90 90 90)" />`;
      offset += len;
      return circle;
    })
    .join("");

  const legend = entries
    .map(([cls, count]) => {
      const color = CLASS_COLORS[cls] || "#64748b";
      const label = CLASS_LABELS[cls] || cls;
      const pct = Math.round((count / total) * 100);
      return `<div class="legend-row">
        <span class="legend-swatch" style="background:${color}"></span>
        <span>${escapeHtml(label)}</span>
        <span class="legend-val">${count} (${pct} %)</span>
      </div>`;
    })
    .join("");

  container.innerHTML = `
    <div class="donut-wrap">
      <svg width="180" height="180" viewBox="0 0 180 180" aria-label="Répartition des véhicules">
        ${slices}
        <text x="90" y="86" text-anchor="middle" font-size="24" font-weight="700" fill="#0f172a">${total}</text>
        <text x="90" y="106" text-anchor="middle" font-size="12" fill="#64748b">véhicules</text>
      </svg>
      <div class="donut-legend">${legend}</div>
    </div>`;
}

function renderBarsChart(container, items) {
  if (!items.length) {
    container.innerHTML = '<div class="empty-state">Aucune donnée disponible pour ce graphique.</div>';
    return;
  }
  const maxVal = Math.max(...items.map((x) => x.value), 1);
  container.innerHTML = `<div class="bars-list">${items
    .map((item) => {
      const width = Math.max(4, Math.round((item.value / maxVal) * 100));
      return `<div class="bar-row">
        <div class="bar-head">
          <span>${escapeHtml(item.label)}</span>
          <span>${item.value}</span>
        </div>
        <div class="bar-track">
          <div class="bar-fill" style="width:${width}%"></div>
        </div>
      </div>`;
    })
    .join("")}</div>`;
}

function renderJobsTable(container, jobs) {
  if (!jobs.length) {
    container.innerHTML =
      '<div class="empty-state">Aucune analyse vidéo enregistrée pour le moment.</div>';
    return;
  }
  const rows = jobs
    .map((job) => {
      const label = STATUS_LABELS[job.status] || job.status;
      return `<tr>
        <td><strong>${escapeHtml(job.camera_id)}</strong></td>
        <td>${formatDateTime(job.created_at)}</td>
        <td><span class="badge badge-${escapeHtml(job.status)}">${escapeHtml(label)}</span></td>
        <td><strong>${job.total}</strong> véhicule(s)</td>
        <td>${job.progress?.percent != null ? `${job.progress.percent} %` : "—"}</td>
      </tr>`;
    })
    .join("");
  container.innerHTML = `
    <table>
      <thead>
        <tr>
          <th>Caméra</th>
          <th>Date</th>
          <th>Statut</th>
          <th>Comptés</th>
          <th>Avancement</th>
        </tr>
      </thead>
      <tbody>${rows}</tbody>
    </table>`;
}

async function loadDashboard() {
  const cam = $("dash-camera").value;
  const bucket = $("dash-bucket").value;
  const qStats = new URLSearchParams();
  if (cam) qStats.set("camera_id", cam);
  if (bucket) qStats.set("bucket", bucket);

  const qJobs = new URLSearchParams({ limit: "6" });
  if (cam) qJobs.set("camera_id", cam);

  const qInc = new URLSearchParams({ limit: "1" });
  if (cam) qInc.set("camera_id", cam);

  try {
    const [statsRes, jobsRes, incRes] = await Promise.all([
      apiFetch(`/api/v1/stats?${qStats}`),
      apiFetch(`/api/v1/jobs?${qJobs}`),
      apiFetch(`/api/v1/incidents?${qInc}`),
    ]);
    const stats = await statsRes.json();
    const jobs = await jobsRes.json();
    const inc = await incRes.json();

    $("kpi-total").textContent = stats.total;
    $("kpi-directions").textContent = `${stats.by_direction?.in || 0} ↑ / ${stats.by_direction?.out || 0} ↓`;
    $("kpi-jobs").textContent = jobs.total;
    $("kpi-alerts").textContent = inc.total;
    updateAlertsBadge(inc.total);

    const isEmpty = stats.total === 0 && jobs.total === 0;
    $("dash-onboarding").classList.toggle("hidden", !isEmpty);

    renderDonutChart($("chart-classes"), stats.by_class);

    if (stats.series && stats.series.length > 0) {
      $("chart-secondary-title").textContent =
        bucket === "day" ? "Évolution journalière" : "Évolution horaire";
      $("chart-secondary-hint").textContent = "Passages horodatés (UTC)";
      renderBarsChart(
        $("chart-secondary"),
        stats.series.map((s) => ({
          label: formatDateTime(s.bucket_start),
          value: s.count,
        }))
      );
    } else {
      $("chart-secondary-title").textContent = "Flux par axe de circulation";
      $("chart-secondary-hint").textContent = "Volume par ligne de comptage";
      renderBarsChart(
        $("chart-secondary"),
        Object.entries(stats.by_line || {}).map(([line, count]) => ({
          label: line.replaceAll("_", " "),
          value: count,
        }))
      );
    }

    renderJobsTable($("dash-recent-jobs"), jobs.items || []);
  } catch (err) {
    toast(err.message, "error");
  }
}

$("dash-camera").addEventListener("change", loadDashboard);
$("dash-bucket").addEventListener("change", loadDashboard);
$("dash-refresh").addEventListener("click", loadDashboard);

$("btn-export-csv").addEventListener("click", async () => {
  const cam = $("dash-camera").value;
  const params = cam ? `?camera_id=${encodeURIComponent(cam)}` : "";
  try {
    const r = await apiFetch(`/api/v1/events/export${params}`);
    const blob = await r.blob();
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = "passages-trafic.csv";
    a.click();
    URL.revokeObjectURL(url);
    toast("Export CSV téléchargé !", "success");
  } catch (err) {
    toast(err.message, "error");
  }
});

/* ==================== VUE 2 : ANALYSER (PHOTO & VIDÉO) ==================== */
document.querySelectorAll(".seg-btn").forEach((btn) => {
  btn.addEventListener("click", () => {
    document.querySelectorAll(".seg-btn").forEach((b) => b.classList.remove("active"));
    btn.classList.add("active");
    const mode = btn.dataset.mode;
    $("mode-photo").classList.toggle("hidden", mode !== "photo");
    $("mode-video").classList.toggle("hidden", mode !== "video");
  });
});

function wireDropzone(dropzoneId, inputId, onFile) {
  const dz = $(dropzoneId);
  const input = $(inputId);
  dz.addEventListener("click", () => input.click());
  dz.addEventListener("dragover", (e) => {
    e.preventDefault();
    dz.classList.add("dragover");
  });
  dz.addEventListener("dragleave", () => dz.classList.remove("dragover"));
  dz.addEventListener("drop", (e) => {
    e.preventDefault();
    dz.classList.remove("dragover");
    if (e.dataTransfer?.files?.[0]) onFile(e.dataTransfer.files[0]);
  });
  input.addEventListener("change", () => {
    if (input.files?.[0]) onFile(input.files[0]);
  });
}

wireDropzone("photo-dropzone", "photo-input", (file) => {
  state.photoFile = file;
  const chip = $("photo-filename");
  chip.textContent = `📄 ${file.name} (${(file.size / 1024).toFixed(0)} Ko)`;
  chip.classList.remove("hidden");
  $("btn-analyze-photo").disabled = false;
});

$("btn-analyze-photo").addEventListener("click", async () => {
  if (!state.photoFile) return;
  const btn = $("btn-analyze-photo");
  btn.disabled = true;
  btn.textContent = "Analyse en cours...";
  try {
    const form = new FormData();
    form.append("file", state.photoFile);
    const r = await apiFetch("/api/v1/count/image", { method: "POST", body: form });
    const data = await r.json();
    await renderPhotoDetections(state.photoFile, data);
    toast(`${data.total} véhicule(s) détecté(s) !`, "success");
  } catch (err) {
    toast(err.message, "error");
  } finally {
    btn.disabled = false;
    btn.textContent = "Lancer la détection";
  }
});

async function renderPhotoDetections(file, result) {
  const url = URL.createObjectURL(file);
  const img = new Image();
  await new Promise((resolve, reject) => {
    img.onload = resolve;
    img.onerror = reject;
    img.src = url;
  });

  const canvas = $("photo-canvas");
  canvas.width = img.naturalWidth;
  canvas.height = img.naturalHeight;
  const ctx = canvas.getContext("2d");
  ctx.drawImage(img, 0, 0);

  const lineWidth = Math.max(2, Math.round(Math.min(canvas.width, canvas.height) / 220));
  const fontSize = Math.max(14, Math.round(Math.min(canvas.width, canvas.height) / 36));
  ctx.font = `700 ${fontSize}px Inter, Segoe UI, sans-serif`;

  for (const det of result.detections || []) {
    const [x1, y1, x2, y2] = det.box;
    const color = CLASS_COLORS[det.class_name] || "#06b6d4";
    ctx.strokeStyle = color;
    ctx.lineWidth = lineWidth;
    ctx.strokeRect(x1, y1, x2 - x1, y2 - y1);

    const label = `${CLASS_LABELS[det.class_name] || det.class_name} ${Math.round(det.confidence * 100)}%`;
    const tw = ctx.measureText(label).width;
    const top = Math.max(fontSize + 8, y1);
    ctx.fillStyle = color;
    ctx.fillRect(x1, top - fontSize - 8, tw + 12, fontSize + 8);
    ctx.fillStyle = "#ffffff";
    ctx.fillText(label, x1 + 6, top - 5);
  }
  URL.revokeObjectURL(url);

  const chips = [
    `<span class="chip">Total : ${result.total}</span>`,
    ...Object.entries(result.by_class || {}).map(
      ([cls, n]) => `<span class="chip">${escapeHtml(CLASS_LABELS[cls] || cls)} : ${n}</span>`
    ),
  ];
  $("photo-summary-chips").innerHTML = chips.join("");
  $("photo-result").classList.remove("hidden");
}

/* --- Mode Vidéo --- */
wireDropzone("video-dropzone", "video-input", (file) => {
  state.videoFile = file;
  const chip = $("video-filename");
  chip.textContent = `🎬 ${file.name} (${(file.size / (1024 * 1024)).toFixed(1)} Mo)`;
  chip.classList.remove("hidden");
  $("btn-analyze-video").disabled = false;
});

$("btn-analyze-video").addEventListener("click", async () => {
  if (!state.videoFile) return;
  const cameraId = $("video-camera").value;
  if (!cameraId) {
    toast("Aucune caméra configurée.", "error");
    return;
  }
  const btn = $("btn-analyze-video");
  btn.disabled = true;
  btn.textContent = "Envoi en cours...";
  try {
    const form = new FormData();
    form.append("file", state.videoFile);
    form.append("camera_id", cameraId);
    const iso = toIsoWithTimezone($("video-recorded-at").value);
    if (iso) form.append("recorded_at", iso);

    const r = await apiFetch("/api/v1/videos", { method: "POST", body: form });
    const data = await r.json();
    state.activeJobId = data.job_id;
    toast("Vidéo envoyée ! Suivi en direct démarré.", "success");
    startPollingJob(data.job_id);
    loadJobsHistory();
  } catch (err) {
    toast(err.message, "error");
  } finally {
    btn.disabled = false;
    btn.textContent = "Lancer l'analyse vidéo";
  }
});

function stopPolling() {
  if (state.pollTimer) {
    clearInterval(state.pollTimer);
    state.pollTimer = null;
  }
}

async function pollActiveJob() {
  if (!state.activeJobId) return;
  try {
    const r = await apiFetch(`/api/v1/jobs/${state.activeJobId}`);
    const job = await r.json();
    renderActiveJob(job);
    if (job.status === "done" || job.status === "failed") {
      stopPolling();
      loadJobsHistory();
      if (job.status === "done") {
        toast(`Analyse terminée : ${job.total} véhicule(s) compté(s) !`, "success");
      }
    }
  } catch {
    stopPolling();
  }
}

function startPollingJob(jobId) {
  stopPolling();
  state.activeJobId = jobId;
  $("active-job-card").classList.remove("hidden");
  pollActiveJob();
  state.pollTimer = setInterval(pollActiveJob, 2000);
}

function renderActiveJob(job) {
  $("active-job-meta").textContent = `Caméra : ${job.camera_id} • Lancé le ${formatDateTime(job.created_at)}`;
  const badge = $("active-job-badge");
  badge.className = `badge badge-${job.status}`;
  badge.textContent = STATUS_LABELS[job.status] || job.status;

  const pct = job.progress?.percent ?? (job.status === "done" ? 100 : 5);
  $("active-job-bar").style.width = `${Math.min(100, Math.max(0, pct))}%`;

  const msgs = {
    pending: "Vidéo en file d'attente : vérifiez que le worker est démarré (`make worker` ou Docker).",
    running: `Analyse en cours (${pct} %)...`,
    done: `Analyse terminée : ${job.total} véhicule(s) compté(s).`,
    failed: `Échec : ${job.error || "erreur inconnue"}`,
  };
  $("active-job-message").textContent = msgs[job.status] || "";

  const totalsEl = $("active-job-totals");
  if (job.totals && job.totals.length) {
    totalsEl.innerHTML = job.totals
      .map(
        (t) => `<div class="total-pill">
          <div class="kpi-label">${escapeHtml(t.line_id.replaceAll("_", " "))} • ${t.direction === "in" ? "Entrant ↑" : "Sortant ↓"}</div>
          <div class="kpi-value" style="font-size:1.25rem">${t.count} ${escapeHtml(CLASS_LABELS[t.class_name] || t.class_name)}</div>
        </div>`
      )
      .join("");
  } else {
    totalsEl.innerHTML = "";
  }
}

async function loadJobsHistory() {
  try {
    const r = await apiFetch("/api/v1/jobs?limit=25");
    const data = await r.json();
    renderJobsTable($("analyze-jobs-table"), data.items || []);
  } catch (err) {
    toast(err.message, "error");
  }
}
$("btn-refresh-jobs").addEventListener("click", loadJobsHistory);

/* ==================== VUE 3 : ALERTES ==================== */
function updateAlertsBadge(count) {
  const badge = $("nav-alerts-badge");
  badge.textContent = count;
  badge.classList.toggle("hidden", !count);
}

async function loadAlerts() {
  const params = new URLSearchParams({ limit: "100" });
  if (state.alertSeverity) params.set("severity", state.alertSeverity);
  const cam = $("alerts-camera").value;
  if (cam) params.set("camera_id", cam);

  try {
    const r = await apiFetch(`/api/v1/incidents?${params}`);
    const data = await r.json();
    const list = $("alerts-list");
    if (!data.items || !data.items.length) {
      list.innerHTML =
        '<div class="card empty-state">✅ Aucune alerte détectée pour le moment — le trafic est normal.</div>';
      return;
    }
    list.innerHTML = data.items
      .map(
        (inc) => `<article class="alert-card sev-${escapeHtml(inc.severity)}">
          <div class="alert-card-head">
            <span class="alert-card-title">${escapeHtml(RULE_LABELS[inc.rule_type] || inc.rule_type)}</span>
            <span class="badge badge-${escapeHtml(inc.severity)}">${escapeHtml(SEVERITY_LABELS[inc.severity] || inc.severity)}</span>
          </div>
          <div>${escapeHtml(inc.summary)}</div>
          <div class="alert-card-meta">
            📷 ${escapeHtml(inc.camera_id)} • ⏱ ${inc.video_time_s.toFixed(1)} s dans la vidéo
            ${inc.occurred_at ? ` • 🕒 ${formatDateTime(inc.occurred_at)}` : ""}
            ${inc.vlm_summary ? `<br/>🔍 Analyse visuelle : ${escapeHtml(inc.vlm_summary)}` : ""}
          </div>
        </article>`
      )
      .join("");
  } catch (err) {
    toast(err.message, "error");
  }
}

$("alert-severity-pills").addEventListener("click", (e) => {
  const btn = e.target.closest(".pill");
  if (!btn) return;
  document.querySelectorAll("#alert-severity-pills .pill").forEach((p) => p.classList.remove("active"));
  btn.classList.add("active");
  state.alertSeverity = btn.dataset.severity || "";
  loadAlerts();
});
$("alerts-camera").addEventListener("change", loadAlerts);
$("btn-refresh-alerts").addEventListener("click", loadAlerts);

/* ==================== VUE 4 : ASSISTANT IA ==================== */
function renderMarkdownSimple(text) {
  return escapeHtml(text)
    .replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>")
    .replace(/\*(.+?)\*/g, "<em>$1</em>")
    .replace(/`(.+?)`/g, "<code>$1</code>")
    .replace(/\n/g, "<br/>");
}

function appendChatBubble(role, htmlContent) {
  const box = $("chat-messages");
  const div = document.createElement("div");
  div.className = `chat-bubble chat-${role}`;
  div.innerHTML = htmlContent;
  box.appendChild(div);
  box.scrollTop = box.scrollHeight;
  return div;
}

async function sendChatQuestion(question) {
  const q = question.trim();
  if (!q) return;
  appendChatBubble("user", escapeHtml(q));
  const loading = appendChatBubble(
    "assistant",
    '<div class="chat-author">🤖 Assistant Traffic Agent</div><em>Analyse en cours...</em>'
  );
  $("chat-send").disabled = true;

  try {
    const payload = { question: q, top_k_law: 3 };
    const cam = $("chat-camera").value;
    if (cam) payload.camera_id = cam;

    const r = await apiFetch("/api/v1/agent/ask", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    const res = await r.json();

    let sourcesHtml = "";
    if (res.law_sources && res.law_sources.length) {
      sourcesHtml = `<div class="chat-sources">
        <div class="chat-author">⚖️ Références réglementaires citées</div>
        ${res.law_sources
          .map(
            (s) => `<div class="law-card">
              <strong>${escapeHtml(s.code_ref)} — ${escapeHtml(s.article)}</strong> :
              ${escapeHtml(s.title)}
            </div>`
          )
          .join("")}
      </div>`;
    }

    let techHtml = "";
    if (res.sql_used) {
      techHtml = `<details class="tech-details">
        <summary>Voir les détails techniques (SQL lecture seule)</summary>
        <pre class="code-block">${escapeHtml(res.sql_used)}</pre>
      </details>`;
    }

    loading.innerHTML = `
      <div class="chat-author">🤖 Assistant Traffic Agent</div>
      <div>${renderMarkdownSimple(res.answer)}</div>
      ${sourcesHtml}
      ${techHtml}`;
  } catch (err) {
    loading.innerHTML = `<div class="chat-author">🤖 Assistant Traffic Agent</div>
      <div class="alert-banner alert-error">${escapeHtml(err.message)}</div>`;
  } finally {
    $("chat-send").disabled = false;
    $("chat-messages").scrollTop = $("chat-messages").scrollHeight;
  }
}

$("chat-form").addEventListener("submit", (e) => {
  e.preventDefault();
  const input = $("chat-input");
  const q = input.value;
  input.value = "";
  sendChatQuestion(q);
});

$("chat-messages").addEventListener("click", (e) => {
  const chip = e.target.closest(".suggestion-chip");
  if (chip?.dataset.prompt) sendChatQuestion(chip.dataset.prompt);
});

/* ==================== VUE 5 : CAMÉRAS & ÉDITEUR À LA SOURIS ==================== */
function renderCamerasView() {
  const grid = $("cameras-grid");
  if (!state.cameras.length) {
    grid.innerHTML = '<div class="card empty-state">Aucune caméra configurée.</div>';
  } else {
    grid.innerHTML = state.cameras
      .map(
        (cam) => `<article class="camera-card">
          <h4>📷 ${escapeHtml(cam.id)}</h4>
          <p class="card-hint">${escapeHtml(cam.description || "Caméra de comptage routier")}</p>
          <div class="chips" style="margin-top:10px">
            ${cam.lines.map((l) => `<span class="chip">${escapeHtml(l.id.replaceAll("_", " "))}</span>`).join("")}
          </div>
        </article>`
      )
      .join("");
  }
  updateEditorYaml();
}

function updateEditorYaml() {
  const id = ($("editor-cam-id").value || "nouvelle-camera").trim();
  const desc = ($("editor-cam-desc").value || "Caméra routière").trim();
  const linesYaml = state.editorLines
    .map(
      (l) => `      - id: ${l.id}
        x1: ${l.x1.toFixed(2)}
        y1: ${l.y1.toFixed(2)}
        x2: ${l.x2.toFixed(2)}
        y2: ${l.y2.toFixed(2)}
        expected_direction: ${l.expected}`
    )
    .join("\n");
  $("editor-yaml").textContent = `cameras:
  - id: ${id}
    description: ${desc}
    stride: 1
    classes: [1, 2, 3, 5, 7]
    lines:
${linesYaml}`;
}

function drawEditorCanvas() {
  const canvas = $("editor-canvas");
  if (!state.editorImage) return;
  const img = state.editorImage;
  const maxW = 860;
  const scale = img.naturalWidth > maxW ? maxW / img.naturalWidth : 1;
  canvas.width = Math.round(img.naturalWidth * scale);
  canvas.height = Math.round(img.naturalHeight * scale);
  const ctx = canvas.getContext("2d");
  ctx.drawImage(img, 0, 0, canvas.width, canvas.height);

  for (const line of state.editorLines) {
    const x1 = line.x1 * canvas.width;
    const y1 = line.y1 * canvas.height;
    const x2 = line.x2 * canvas.width;
    const y2 = line.y2 * canvas.height;

    ctx.strokeStyle = line.color;
    ctx.lineWidth = 4;
    ctx.beginPath();
    ctx.moveTo(x1, y1);
    ctx.lineTo(x2, y2);
    ctx.stroke();

    for (const [px, py] of [[x1, y1], [x2, y2]]) {
      ctx.fillStyle = line.color;
      ctx.beginPath();
      ctx.arc(px, py, 9, 0, Math.PI * 2);
      ctx.fill();
      ctx.strokeStyle = "#0f172a";
      ctx.lineWidth = 2;
      ctx.stroke();
    }

    ctx.font = "700 14px Inter, Segoe UI, sans-serif";
    ctx.fillStyle = "#0f172a";
    ctx.fillRect(Math.min(x1, x2), Math.min(y1, y2) - 28, 130, 22);
    ctx.fillStyle = line.color;
    ctx.fillText(line.label, Math.min(x1, x2) + 6, Math.min(y1, y2) - 12);
  }
  updateEditorYaml();
}

function getCanvasCoords(e) {
  const canvas = $("editor-canvas");
  const rect = canvas.getBoundingClientRect();
  return {
    x: Math.min(1, Math.max(0, (e.clientX - rect.left) / rect.width)),
    y: Math.min(1, Math.max(0, (e.clientY - rect.top) / rect.height)),
  };
}

$("editor-canvas").addEventListener("pointerdown", (e) => {
  const { x, y } = getCanvasCoords(e);
  for (let i = 0; i < state.editorLines.length; i++) {
    const l = state.editorLines[i];
    if (Math.hypot(x - l.x1, y - l.y1) < 0.04) {
      state.draggingHandle = { lineIdx: i, end: 1 };
      return;
    }
    if (Math.hypot(x - l.x2, y - l.y2) < 0.04) {
      state.draggingHandle = { lineIdx: i, end: 2 };
      return;
    }
  }
});

window.addEventListener("pointermove", (e) => {
  if (!state.draggingHandle) return;
  const { x, y } = getCanvasCoords(e);
  const line = state.editorLines[state.draggingHandle.lineIdx];
  if (state.draggingHandle.end === 1) {
    line.x1 = x;
    line.y1 = y;
  } else {
    line.x2 = x;
    line.y2 = y;
  }
  drawEditorCanvas();
});

window.addEventListener("pointerup", () => {
  state.draggingHandle = null;
});

wireDropzone("editor-dropzone", "editor-image-input", (file) => {
  const url = URL.createObjectURL(file);
  const img = new Image();
  img.onload = () => {
    state.editorImage = img;
    $("editor-canvas-wrap").classList.remove("hidden");
    drawEditorCanvas();
    URL.revokeObjectURL(url);
  };
  img.src = url;
});

$("editor-cam-id").addEventListener("input", updateEditorYaml);
$("editor-cam-desc").addEventListener("input", updateEditorYaml);
$("btn-copy-yaml").addEventListener("click", async () => {
  updateEditorYaml();
  try {
    await navigator.clipboard.writeText($("editor-yaml").textContent);
    toast("Configuration YAML copiée !", "success");
  } catch {
    toast("Sélectionnez le bloc YAML ci-dessous pour le copier.");
  }
});

/* ==================== INITIALISATION ==================== */
async function initAfterLogin() {
  checkReadiness();
  try {
    await loadCameras();
  } catch {
    // géré par apiFetch
  }
  switchView("dashboard");
}

checkReadiness();
if (state.token) {
  showApp();
}
