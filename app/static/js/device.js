// Страница прибора: съёмка/загрузка фото, проверка распознавания, история и график
const D = window.DEVICE;
const KIND = { growth: "Резкий рост", interval: "Интервал снятия", decrease: "Меньше предыдущего" };
const $ = id => document.getElementById(id);
$("taken-at").value = localInputValue();
let chart = null;

// ---------- загрузка ----------
async function uploadFiles(files) {
  files = [...files].filter(f => f && f.size);
  if (!files.length) return;
  const fd = new FormData();
  files.forEach(f => fd.append("files", f, f.name || "photo.jpg"));
  if ($("taken-at").value) fd.append("taken_at", $("taken-at").value);
  $("upload-status").textContent = `Распознаю ${files.length} фото…`;
  try {
    const res = await api(`/api/devices/${D.id}/photos`, { method: "POST", body: fd });
    const bad = res.filter(r => r.error && !r.id);
    bad.forEach(r => toast(`${r.file}: ${r.error}`, true));
    const ok = res.filter(r => r.id);
    const failed = ok.filter(r => r.recognition_error).length;
    $("upload-status").textContent = `Загружено: ${ok.length}. ` +
      (failed ? `Не распознано автоматически: ${failed} — выделите цифры вручную или введите значение.` : "Проверьте значения и подтвердите.");
    await loadDrafts();
  } catch (e) {
    $("upload-status").textContent = "";
    toast(e.message, true);
  }
}
$("file-camera").onchange = e => { uploadFiles(e.target.files); e.target.value = ""; };
$("file-multi").onchange = e => { uploadFiles(e.target.files); e.target.value = ""; };
const drop = $("drop");
["dragenter", "dragover"].forEach(ev => drop.addEventListener(ev, e => { e.preventDefault(); drop.classList.add("drag"); }));
["dragleave", "drop"].forEach(ev => drop.addEventListener(ev, e => { e.preventDefault(); drop.classList.remove("drag"); }));
drop.addEventListener("drop", e => uploadFiles(e.dataTransfer.files));

// ---------- камера в браузере (getUserMedia) ----------
let stream = null;
$("btn-live").onclick = async () => {
  if (!navigator.mediaDevices?.getUserMedia) {
    toast("Браузер не даёт доступ к камере по HTTP. Используйте кнопку «Сфотографировать» или откройте сайт по HTTPS.", true);
    return;
  }
  try {
    stream = await navigator.mediaDevices.getUserMedia({ video: { facingMode: { ideal: "environment" }, width: { ideal: 1920 }, height: { ideal: 1080 } }, audio: false });
    $("video").srcObject = stream;
    $("camera-box").hidden = false;
  } catch (e) {
    toast("Нет доступа к камере: " + e.message, true);
  }
};
function closeCam() {
  stream?.getTracks().forEach(t => t.stop());
  stream = null;
  $("camera-box").hidden = true;
}
$("btn-close-cam").onclick = closeCam;
$("btn-shot").onclick = () => {
  const v = $("video");
  // в распознавание уходит область жёлтой рамки (с небольшим запасом) — так точнее и быстрее
  const sx = v.videoWidth * 0.08, sy = v.videoHeight * 0.34;
  const sw = v.videoWidth * 0.84, sh = v.videoHeight * 0.32;
  const c = document.createElement("canvas");
  c.width = sw; c.height = sh;
  c.getContext("2d").drawImage(v, sx, sy, sw, sh, 0, 0, sw, sh);
  c.toBlob(b => {
    closeCam();
    uploadFiles([new File([b], `camera_${Date.now()}.jpg`, { type: "image/jpeg" })]);
  }, "image/jpeg", 0.92);
};

// ---------- черновики (проверка распознавания) ----------
function odometer(digits, uncertain) {
  if (!digits) return '<span class="muted">—</span>';
  let i = 0, html = "", frac = false;
  for (const ch of digits) {
    if (ch === ".") { frac = true; continue; }
    html += `<span class="${frac ? "frac" : ""} ${uncertain.includes(i) ? "unc" : ""}">${ch}</span>`;
    i++;
  }
  return `<span class="odometer">${html}</span>`;
}

function draftHtml(r) {
  const conf = Math.round((r.confidence || 0) * 100);
  const low = conf < 80 || (r.uncertain || []).length;
  return `<div class="draft" data-id="${r.id}">
    <div>
      <div class="photo-wrap" id="pw-${r.id}">
        <img src="${r.photo_url}" alt="фото показаний">
        ${(r.boxes || []).map((b, i) => `<div class="box ${(r.uncertain || []).includes(i) ? "unc" : ""}"
          style="left:${(b[0] - b[2] / 2) * 100}%;top:${(b[1] - b[3] / 2) * 100}%;width:${b[2] * 100}%;height:${b[3] * 100}%;transform:rotate(${b[4]}deg)"></div>`).join("")}
      </div>
      <p class="muted small" id="roi-hint-${r.id}" hidden>Выделите мышью или пальцем прямоугольник ровно по цифрам барабана (все ${D.digits_int + D.digits_frac} разрядов).</p>
    </div>
    <div>
      ${r.recognition_error ? `<div class="alert warn">${esc(r.recognition_error)}</div>` :
        `<div style="margin-bottom:8px">Распознано: ${odometer(r.recognized_digits, r.uncertain || [])}</div>
         <div class="conf ${low ? "low" : ""}">Уверенность: ${conf}%${low ? " — проверьте значение (жёлтым отмечены сомнительные разряды)" : ""}</div>`}
      <div class="row" style="margin-top:12px">
        <div><label>Показание, ${D.unit}</label><input type="number" step="any" min="0" class="v-input num" value="${r.recognized_value ?? ""}" placeholder="введите вручную"></div>
        <div><label>Дата снятия</label><input type="datetime-local" class="d-input" value="${r.taken_at.slice(0, 16)}"></div>
      </div>
      <div class="warn-box"></div>
      <div class="actions" style="margin-top:12px">
        <button class="btn b-confirm">Подтвердить</button>
        <button class="btn secondary b-roi">Выделить цифры вручную</button>
        <button class="btn danger b-del">Удалить</button>
      </div>
      <p class="muted small">Если исправить значение, исходное распознанное сохранится, а показание получит отметку «ручная правка».</p>
    </div>
  </div>`;
}

async function loadDrafts() {
  const drafts = await api(`/api/devices/${D.id}/readings?status=draft`);
  $("drafts").innerHTML = drafts.reverse().map(draftHtml).join("");
  drafts.forEach(bindDraft);
}

function bindDraft(r) {
  const el = document.querySelector(`.draft[data-id="${r.id}"]`);
  const confirm = async (force = false) => {
    const v = el.querySelector(".v-input").value;
    if (v === "") { toast("Введите показание", true); return; }
    try {
      const res = await api(`/api/readings/${r.id}/confirm`, { json: { value: Number(v), taken_at: el.querySelector(".d-input").value || null, force } });
      toast(res.anomalies.length ? "Сохранено. Обнаружена аномалия: " + res.anomalies.map(a => a.message).join("; ") : "Показание сохранено", res.anomalies.length > 0);
      await Promise.all([loadDrafts(), loadHistory()]);
      refreshBadge();
    } catch (e) {
      if (e.code === "less_than_previous") {
        el.querySelector(".warn-box").innerHTML = `<div class="alert warn" style="margin-top:10px">${esc(e.message)}
          <div style="margin-top:8px"><button class="btn small b-force">Всё равно подтвердить</button></div></div>`;
        el.querySelector(".b-force").onclick = () => confirm(true);
      } else toast(e.message, true);
    }
  };
  el.querySelector(".b-confirm").onclick = () => confirm(false);
  el.querySelector(".b-del").onclick = async () => {
    await api(`/api/readings/${r.id}`, { method: "DELETE" });
    loadDrafts();
  };
  el.querySelector(".b-roi").onclick = () => startRoi(r.id);
}

// выделение области с цифрами (мышь и касание)
function startRoi(id) {
  const wrap = $(`pw-${id}`);
  wrap.classList.add("roi-mode");
  $(`roi-hint-${id}`).hidden = false;
  let start = null, box = null;
  const pos = e => {
    const rect = wrap.getBoundingClientRect();
    const p = e.touches ? e.touches[0] : e;
    return { x: Math.min(1, Math.max(0, (p.clientX - rect.left) / rect.width)), y: Math.min(1, Math.max(0, (p.clientY - rect.top) / rect.height)) };
  };
  const down = e => {
    e.preventDefault();
    start = pos(e);
    box?.remove();
    box = document.createElement("div");
    box.className = "roi";
    wrap.appendChild(box);
  };
  const move = e => {
    if (!start) return;
    e.preventDefault();
    const p = pos(e);
    Object.assign(box.style, {
      left: Math.min(start.x, p.x) * 100 + "%", top: Math.min(start.y, p.y) * 100 + "%",
      width: Math.abs(p.x - start.x) * 100 + "%", height: Math.abs(p.y - start.y) * 100 + "%",
    });
    box._roi = { x: Math.min(start.x, p.x), y: Math.min(start.y, p.y), w: Math.abs(p.x - start.x), h: Math.abs(p.y - start.y) };
  };
  const up = async () => {
    if (!start) return;
    start = null;
    cleanup();
    if (!box?._roi || box._roi.w < 0.02 || box._roi.h < 0.01) { toast("Область слишком мала", true); box?.remove(); return; }
    try {
      await api(`/api/readings/${id}/recognize`, { json: box._roi });
      toast("Распознано по выделенной области");
      loadDrafts();
    } catch (e) { toast(e.message, true); }
  };
  const cleanup = () => {
    wrap.classList.remove("roi-mode");
    wrap.removeEventListener("mousedown", down); wrap.removeEventListener("touchstart", down);
    window.removeEventListener("mousemove", move); window.removeEventListener("touchmove", move);
    window.removeEventListener("mouseup", up); window.removeEventListener("touchend", up);
  };
  wrap.addEventListener("mousedown", down); wrap.addEventListener("touchstart", down, { passive: false });
  window.addEventListener("mousemove", move); window.addEventListener("touchmove", move, { passive: false });
  window.addEventListener("mouseup", up); window.addEventListener("touchend", up);
}

// ---------- история и график ----------
async function loadHistory() {
  const rows = await api(`/api/devices/${D.id}/readings`);
  const tb = document.querySelector("#history tbody");
  tb.innerHTML = rows.length ? rows.slice().reverse().map(r => `
    <tr class="${r.anomalies.length ? "anomaly" : ""}" data-id="${r.id}">
      <td>${fmtDate(r.taken_at)}</td>
      <td class="num val-cell"><b>${fmtNum(r.value, D.digits_frac)}</b></td>
      <td class="num hide-mobile">${r.recognized_value !== null ? fmtNum(r.recognized_value, D.digits_frac) : "—"}</td>
      <td class="num">${r.consumption !== null && r.consumption !== undefined ? fmtNum(r.consumption, 3) : "—"}</td>
      <td>${r.is_manual ? '<span class="tag manual">ручная правка</span> ' : ""}
          ${r.anomalies.map(a => `<span class="tag anomaly" title="${esc(a.message)}">${KIND[a.kind] || a.kind}</span>`).join(" ")}
          ${r.anomalies.length ? `<div class="small muted">${r.anomalies.map(a => esc(a.message)).join("<br>")}</div>` : ""}</td>
      <td><div class="actions">
        ${r.photo_url ? `<a class="btn small secondary" href="${r.photo_url}" target="_blank">Фото</a>` : ""}
        <button class="btn small secondary b-edit">Исправить</button>
        <button class="btn small danger b-rm">✕</button></div></td>
    </tr>`).join("") : '<tr><td colspan="6" class="muted">Подтверждённых показаний пока нет</td></tr>';
  tb.querySelectorAll(".b-edit").forEach(b => b.onclick = () => editRow(b.closest("tr"), rows));
  tb.querySelectorAll(".b-rm").forEach(b => b.onclick = async () => {
    await api(`/api/readings/${b.closest("tr").dataset.id}`, { method: "DELETE" });
    toast("Показание удалено");
    loadHistory(); refreshBadge();
  });
  drawChart(rows);
}

function editRow(tr, rows) {
  const r = rows.find(x => x.id == tr.dataset.id);
  const cell = tr.querySelector(".val-cell");
  cell.innerHTML = `<input type="number" step="any" min="0" value="${r.value}" style="width:130px"> <button class="btn small">OK</button><div class="warn-box"></div>`;
  const save = async (force = false) => {
    try {
      await api(`/api/readings/${r.id}`, { method: "PATCH", json: { value: Number(cell.querySelector("input").value), force } });
      toast("Исправлено, исходное значение сохранено");
      loadHistory(); refreshBadge();
    } catch (e) {
      if (e.code === "less_than_previous") {
        cell.querySelector(".warn-box").innerHTML = `<div class="alert warn small">${esc(e.message)} <button class="btn small b-force">Сохранить</button></div>`;
        cell.querySelector(".b-force").onclick = () => save(true);
      } else toast(e.message, true);
    }
  };
  cell.querySelector("button").onclick = () => save(false);
}

function drawChart(rows) {
  $("chart-empty").hidden = rows.length >= 2;
  const labels = rows.map(r => new Date(r.taken_at).toLocaleDateString("ru-RU"));
  const anomalyIdx = rows.map(r => r.anomalies.length > 0);
  const data = {
    labels,
    datasets: [
      { type: "bar", label: `Расход за период, ${D.unit}`, data: rows.map(r => r.consumption ?? null), yAxisID: "y1",
        backgroundColor: anomalyIdx.map(a => a ? "rgba(214,58,58,.75)" : "rgba(35,87,217,.35)"), borderRadius: 4 },
      { type: "line", label: `Показание, ${D.unit}`, data: rows.map(r => r.value), yAxisID: "y", borderColor: "#14213d",
        backgroundColor: "#14213d", tension: .2, pointRadius: 4, pointBackgroundColor: anomalyIdx.map(a => a ? "#d63a3a" : "#14213d") },
    ],
  };
  const options = {
    responsive: true, maintainAspectRatio: false, interaction: { mode: "index", intersect: false },
    scales: {
      y: { position: "left", title: { display: true, text: "Показание" } },
      y1: { position: "right", grid: { drawOnChartArea: false }, title: { display: true, text: "Расход" }, beginAtZero: true },
    },
    plugins: { legend: { position: "bottom" } },
  };
  if (chart) { chart.data = data; chart.update(); }
  else chart = new Chart($("chart"), { data, options });
}

loadDrafts().catch(e => toast(e.message, true));
loadHistory().catch(e => toast(e.message, true));
