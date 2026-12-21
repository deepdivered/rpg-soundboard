// Soundboard builder front end. Plain JS, no build step.
"use strict";

const $ = (s, el = document) => el.querySelector(s);
const $$ = (s, el = document) => [...el.querySelectorAll(s)];
const h = (tag, attrs = {}, ...kids) => {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (k === "class") el.className = v;
    else if (k.startsWith("on")) el.addEventListener(k.slice(2), v);
    else if (k === "html") el.innerHTML = v;
    else if (v === true) el.setAttribute(k, "");
    else if (v !== false && v != null) el.setAttribute(k, v);
  }
  for (const kid of kids.flat()) if (kid != null) el.append(kid.nodeType ? kid : document.createTextNode(kid));
  return el;
};
const esc = (s) => String(s ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
const mb = (b) => (b / 1e6).toFixed(2) + " MB";
const secs = (d) => (d == null ? "?" : d < 60 ? d.toFixed(1) + " s" : Math.floor(d / 60) + ":" + String(Math.round(d % 60)).padStart(2, "0"));

async function api(path, opts = {}) {
  const res = await fetch(path, opts);
  if (!res.ok) {
    let msg = res.status + " " + res.statusText;
    try { const j = await res.json(); if (j.error) msg = j.error; } catch (e) { /* not json */ }
    throw new Error(msg);
  }
  const type = res.headers.get("content-type") || "";
  return type.includes("json") ? res.json() : res.text();
}
const jpost = (path, body, method = "POST") =>
  api(path, { method, headers: { "Content-Type": "application/json" }, body: JSON.stringify(body || {}) });

// ------------------------------------------------------------------ state
let SPEC = null;
let build = null;
let curBank = 0;
let selected = null; // button number 1-32
let saveTimer = null;
let currentTab = "builds";

const TYPE_LABEL = {};
const SOUND_TYPES = ["effect", "music"];

function bank() { return build.banks[curBank]; }
function btn(n, b = bank()) { return b.buttons[String(n)] || null; }
function colorHex(c, type) {
  if (!c) c = defaultColor(type);
  if (!c) return "#2a2a30";
  if (c.startsWith && c.startsWith("#")) return c;
  return SPEC.color_names[c.toUpperCase()] || "#888888";
}
function defaultColor(type) {
  const map = { effect: "effect", music: "music", scene: "scene", stop: "stop", volup: "volume", voldown: "volume", duck: "duck" };
  if (type === "bank") return (build.colors.bank || [])[0] || "GREEN";
  return map[type] ? build.colors[map[type]] : null;
}
function brighten(hex) {
  // board colors are LED values (often dark on screen); lift them for display
  const n = parseInt(hex.slice(1), 16);
  let r = (n >> 16) & 255, g = (n >> 8) & 255, b = n & 255;
  const m = Math.max(r, g, b, 1), k = Math.min(255 / m, 1.6);
  r = Math.round(Math.min(255, r * k)); g = Math.round(Math.min(255, g * k)); b = Math.round(Math.min(255, b * k));
  return `rgb(${r},${g},${b})`;
}

function markDirty() {
  $("#saveState").textContent = "Saving…";
  clearTimeout(saveTimer);
  saveTimer = setTimeout(saveNow, 600);
  $("#buildName").textContent = build.name;
}
async function saveNow() {
  clearTimeout(saveTimer);
  saveTimer = null;
  if (!build) return;
  try {
    const r = await jpost("/api/builds/" + build.id, build, "PUT");
    build.updated = r.updated;
    $("#saveState").textContent = "Saved " + new Date().toLocaleTimeString();
  } catch (e) {
    $("#saveState").innerHTML = `<span class="bad">Not saved: ${esc(e.message)}</span>`;
  }
}

// ------------------------------------------------------------------ tabs
function showTab(name) {
  if (!build && name !== "builds") name = "builds";
  currentTab = name;
  // Play (sim) and Edit (board) are the two sides of the one Studio tab
  const tabName = name === "sim" ? "board" : name;
  $$("#tabs button").forEach((b) => b.classList.toggle("on", b.dataset.tab === tabName));
  $$(".modeswitch button").forEach((b) => b.classList.toggle("on", b.dataset.mode === name));
  $$(".tab").forEach((t) => t.classList.toggle("on", t.id === "tab-" + name));
  if (name !== "sim") Sim.stopAll(true);
  ({ builds: renderBuilds, board: renderBoard, options: renderOptions, sim: () => Sim.open(),
     labels: renderLabels, export: renderExport })[name]();
  location.hash = build ? name + "/" + build.id : name;
}
$$(".modeswitch button").forEach((b) => (b.onclick = () => { showTab(b.dataset.mode); window.scrollTo(0, 0); }));
function setTabsEnabled() {
  $$("#tabs button").forEach((b) => (b.disabled = !build && b.dataset.tab !== "builds"));
  $("#buildName").textContent = build ? build.name : "No build open";
}

// ------------------------------------------------------------------ 1. builds
async function renderBuilds() {
  const list = await api("/api/builds");
  const t = $("#buildList");
  t.innerHTML = "";
  t.append(h("tr", {}, h("th", {}, "Name"), h("th", {}, "Buttons"), h("th", {}, "Banks"),
    h("th", {}, "Size (est.)"), h("th", {}, "Changed"), h("th", {}, "")));
  if (!list.length) t.append(h("tr", {}, h("td", { colspan: 6, class: "hint" }, "No builds yet. Press “New build”.")));
  for (const b of list) {
    const isOpen = build && build.id === b.id;
    t.append(h("tr", {},
      h("td", {}, h("b", {}, b.name || "Untitled"), isOpen ? h("span", { class: "small" }, "  (open)") : null),
      h("td", {}, String(b.buttons)), h("td", {}, String(b.banks)),
      h("td", { class: b.est_bytes > SPEC.board_bytes ? "bad" : "" }, mb(b.est_bytes)),
      h("td", { class: "small" }, (b.updated || "").replace("T", " ")),
      h("td", { class: "acts" },
        h("button", { class: "primary", onclick: () => openBuild(b.id, "board") }, "Open"), " ",
        h("button", { onclick: async () => { const c = await jpost(`/api/builds/${b.id}/copy`); await openBuild(c.id, "builds"); } }, "Copy"), " ",
        h("button", { onclick: (e) => downloadBuild(b.id, e.target) }, "Download"), " ",
        h("button", { onclick: async () => {
          const name = prompt("New name", b.name); if (!name) return;
          const full = await api("/api/builds/" + b.id); full.name = name;
          await jpost("/api/builds/" + b.id, full, "PUT");
          if (build && build.id === b.id) { build.name = name; setTabsEnabled(); }
          renderBuilds();
        } }, "Rename"), " ",
        h("button", { class: "danger", onclick: async () => {
          if (!confirm(`Delete “${b.name}”? (It's moved to the trash folder on the server.)`)) return;
          await api("/api/builds/" + b.id, { method: "DELETE" });
          if (build && build.id === b.id) { build = null; setTabsEnabled(); }
          renderBuilds();
        } }, "Delete"))));
  }
}
async function downloadBuild(id, el) {
  const old = el.textContent;
  el.textContent = "Converting…"; el.disabled = true;
  try {
    if (build && build.id === id && saveTimer) await saveNow();
    const r = await jpost(`/api/builds/${id}/export`);
    if (r.errors.length) alert("Some sounds failed:\n" + r.errors.join("\n"));
    if (r.over) alert(`Warning: ${mb(r.total_bytes)} is more than the board's 8 MB.`);
    location.href = `/api/builds/${id}/zip`;
  } catch (e) { alert("Export failed: " + e.message); }
  el.textContent = old; el.disabled = false;
}
async function openBuild(id, tab) {
  if (saveTimer) await saveNow();
  build = await api("/api/builds/" + id);
  curBank = 0; selected = null;
  Sim.reset();
  setTabsEnabled();
  showTab(tab || "board");
}
$("#newBuild").onclick = async () => {
  const name = prompt("Name for the new build", "Game night");
  if (name == null) return;
  const b = await jpost("/api/builds", { name });
  openBuild(b.id, "board");
};

// ------------------------------------------------------------------ 2. board
function estBytes() {
  // estimate: 128 kbps of every distinct sound per bank folder, plus ~60 kB of program files
  let total = 60000;
  build.banks.forEach((bk) => {
    const seen = new Set();
    for (const b of Object.values(bk.buttons)) {
      if (!b) continue;
      for (const s of [...(b.sounds || []), ...(b.scene || [])]) {
        if (!s.src || seen.has(s.src)) continue;
        seen.add(s.src); total += (s.duration || 0) * SPEC.bitrate * 1000 / 8;
      }
    }
  });
  if (build.welcome && build.welcome.duration) total += build.welcome.duration * SPEC.bitrate * 125;
  return total;
}
function meterHTML(bytes, label) {
  const pct = Math.min(100, (bytes / SPEC.board_bytes) * 100);
  const cls = bytes > SPEC.board_bytes ? "bad" : bytes > 0.9 * SPEC.board_bytes ? "warn" : "";
  const color = cls === "bad" ? "var(--bad)" : cls === "warn" ? "var(--warn)" : "var(--ok)";
  return `<span class="${cls}">${label}: ${mb(bytes)} of 8 MB${cls === "bad" ? " — too big!" : ""}</span>
    <div class="bar"><div class="fill" style="width:${pct}%;background:${color}"></div></div>`;
}
function renderBoard() {
  const bt = $("#bankTabs");
  bt.innerHTML = "";
  build.banks.forEach((_, i) => bt.append(h("button", { class: i === curBank ? "on" : "", onclick: () => { curBank = i; selected = null; renderBoard(); } }, "Bank " + (i + 1))));
  if (build.banks.length < 3) bt.append(h("button", { onclick: () => { build.banks.push({ buttons: {} }); curBank = build.banks.length - 1; markDirty(); renderBoard(); } }, "+ Bank"));
  if (build.banks.length > 1) bt.append(h("button", { class: "danger", onclick: () => {
    if (!confirm(`Remove bank ${curBank + 1} and all its buttons?`)) return;
    build.banks.splice(curBank, 1); curBank = 0; selected = null; markDirty(); renderBoard();
  } }, "Remove bank " + (curBank + 1)));
  $("#boardMeter").innerHTML = meterHTML(estBytes(), "Estimated size");
  renderGrid();
  renderEditor();
}
function typeShort(t) { return { effect: "effect", music: "♪ music", scene: "scene", stop: "■ stop", volup: "vol +", voldown: "vol −", duck: "duck", bank: "bank" }[t] || ""; }
function renderGrid() {
  const g = $("#grid");
  g.innerHTML = "";
  for (let n = 1; n <= 32; n++) {
    const b = btn(n);
    const has = b && b.type;
    const color = !has ? "#2a2a30" : b.type === "bank" ? brighten(colorHex(bankColor(curBank), "bank")) : brighten(colorHex(b.color, b.type));
    const missing = has && ((SOUND_TYPES.includes(b.type) && !(b.sounds || []).length) || (b.type === "scene" && !(b.scene || []).length));
    const k = h("div", { class: "key" + (n === selected ? " sel" : "") + (has ? "" : " empty"), draggable: "true",
      style: `background:${has ? color : "#2a2a30"}`, title: has ? `${n}: ${b.label || ""}` : `${n}: empty` },
      h("div", { class: "num" }, String(n)),
      h("div", { class: "lab" }, has ? labelText(b) : ""),
      h("div", { class: "typ" }, has && labelText(b) !== typeShort(b.type) ? typeShort(b.type) + (missing ? " ⚠" : "") + (b.sounds && b.sounds.length > 1 ? ` ×${b.sounds.length}` : "") : ""));
    k.onclick = () => { selected = n; renderGrid(); renderEditor(); };
    k.ondragstart = (e) => e.dataTransfer.setData("text/plain", String(n));
    k.ondragover = (e) => { e.preventDefault(); k.classList.add("dragover"); };
    k.ondragleave = () => k.classList.remove("dragover");
    k.ondrop = (e) => {
      e.preventDefault();
      const from = parseInt(e.dataTransfer.getData("text/plain"), 10);
      if (!from || from === n) return;
      const bb = bank().buttons, a = bb[String(from)], c = bb[String(n)];
      if (c) bb[String(from)] = c; else delete bb[String(from)];
      if (a) bb[String(n)] = a; else delete bb[String(n)];
      selected = n; markDirty(); renderBoard();
    };
    g.append(k);
  }
}
function labelFromSound(b) {
  const s = (b.sounds || [])[0];
  return s ? s.name.replace(/\.[^.]+$/, "").replace(/[_-]+/g, " ").slice(0, 24) : "";
}

function colorPicker(value, onpick, allowDefault = true) {
  const wrap = h("div", { class: "swatches" });
  if (allowDefault) wrap.append(h("button", { class: !value ? "on" : "", onclick: () => onpick(null) }, "Default"));
  for (const [name, hex] of Object.entries(SPEC.color_names)) {
    wrap.append(h("div", { class: "sw" + (value === name ? " on" : ""), title: name, style: `background:${brighten(hex)}`, onclick: () => onpick(name) }));
  }
  const custom = h("input", { type: "color", value: value && value.startsWith("#") ? value : "#ff8800", title: "Any color (works with soundboard.json only)" });
  custom.onchange = () => onpick(custom.value);
  wrap.append(custom);
  return wrap;
}

function bankColor(i) { return (build.colors.bank || SPEC.bank_colors)[i % 3]; }
function closeEditor() { saveNow(); selected = null; renderGrid(); renderEditor(); }
function renderEditor() {
  const ed = $("#editor");
  ed.innerHTML = "";
  if (!selected) { ed.append(h("p", { class: "hint" }, "Tap a button on the grid to change it.")); return; }
  const n = selected;
  let b = btn(n);
  const set = (fn) => { b = btn(n) || (bank().buttons[String(n)] = { type: "effect" }); fn(b); markDirty(); renderGrid(); renderEditor(); $("#boardMeter").innerHTML = meterHTML(estBytes(), "Estimated size"); Sim.preload(); };
  ed.append(h("div", { class: "row" }, h("h3", {}, `Button ${n}` + (build.banks.length > 1 ? ` · bank ${curBank + 1}` : "")),
    h("button", { class: "primary", onclick: closeEditor }, "💾 Save"),
    h("button", { onclick: () => { delete bank().buttons[String(n)]; markDirty(); renderBoard(); } }, "Clear"),
    build.banks.length > 1 ? h("button", { onclick: () => {
      if (!b) return;
      build.banks.forEach((bk, i) => { if (i !== curBank) bk.buttons[String(n)] = JSON.parse(JSON.stringify(b)); });
      markDirty(); alert(`Button ${n} copied to every bank.`);
    } }, "Copy to all banks") : null));

  const typeSel = h("select", {}, h("option", { value: "" }, "— empty —"), ...SPEC.types.map((t) => h("option", { value: t.key }, t.label)));
  typeSel.value = b ? b.type : "";
  typeSel.onchange = () => {
    if (!typeSel.value) { delete bank().buttons[String(n)]; markDirty(); renderBoard(); return; }
    set((x) => { x.type = typeSel.value; });
  };
  ed.append(h("div", { class: "field" }, h("label", {}, "What it does"), typeSel));
  if (!b) return;

  const lab = h("input", { value: b.label || "", maxlength: 40, placeholder: "Text for the printed label" });
  lab.oninput = () => { b.label = lab.value; markDirty(); renderGrid(); };
  ed.append(h("div", { class: "field" }, h("label", {}, "Label"), lab));
  if (b.type === "bank") {
    // on the board the bank button lights in the color of the bank you're on, so pick those colors here
    build.banks.forEach((_, i) => ed.append(h("div", { class: "field" }, h("label", {}, `Color while on bank ${i + 1}`),
      colorPicker(bankColor(i), (c) => set(() => { build.colors.bank = [...(build.colors.bank || SPEC.bank_colors)]; build.colors.bank[i] = c; }), false))));
  } else {
    ed.append(h("div", { class: "field" }, h("label", {}, "Color"),
      colorPicker(b.color || null, (c) => set((x) => { if (c) x.color = c; else delete x.color; }))));
  }

  if (["effect", "music", "scene"].includes(b.type)) {
    const useDef = b.volume == null;
    const vol = h("input", { type: "range", min: 0, max: 100, value: useDef ? 100 : b.volume, disabled: useDef });
    const out = h("span", {}, useDef ? "default" : b.volume + "%");
    const chk = h("input", { type: "checkbox", checked: useDef });
    chk.onchange = () => set((x) => { if (chk.checked) delete x.volume; else x.volume = 80; });
    vol.oninput = () => { b.volume = parseInt(vol.value, 10); out.textContent = b.volume + "%"; markDirty(); };
    ed.append(h("div", { class: "field" }, h("label", {}, "Volume"),
      h("label", { class: "small" }, chk, " use the default (" + (b.type === "music" ? "music" : "effect") + " volume in Options)"), h("div", {}, vol, " ", out)));
  }
  if (b.type === "music") {
    const c = h("input", { type: "checkbox", checked: !!b.loop });
    c.onchange = () => set((x) => { x.loop = c.checked; });
    ed.append(h("div", { class: "field" }, h("label", {}, c, " Loop (repeat). Without loop, several sounds play as a playlist.")));
  }
  if (b.type === "effect") {
    const c = h("input", { type: "checkbox", checked: !!b.hold });
    c.onchange = () => set((x) => { x.hold = c.checked; });
    ed.append(h("div", { class: "field" }, h("label", {}, c, " Hold to play: sounds only while held, fades on release")));
  }
  if (SOUND_TYPES.includes(b.type)) {
    b.sounds = b.sounds || [];
    const box = h("div", { class: "sounds" });
    b.sounds.forEach((s, i) => box.append(h("div", { class: "snd" },
      h("span", { class: "nm", title: s.name }, s.name), h("span", { class: "small" }, secs(s.duration)),
      h("button", { onclick: () => previewSound(s.src) }, "▶"),
      h("button", { onclick: () => set((x) => x.sounds.splice(i, 1)) }, "✕"))));
    ed.append(h("div", { class: "field" }, h("label", {}, b.type === "music" ? "Sounds (several = playlist)" : "Sounds (several = a random one each press)"), box,
      h("p", { class: "hint" }, "Your original files, by their own names. The board gets MP3 copies made from them when you export."),
      h("button", { class: "primary", onclick: () => pickSound((picked) => set((x) => { x.sounds = (x.sounds || []).concat(picked); if (!x.label && picked[0]) x.label = labelFromSound({ sounds: picked }); })) }, "+ Add sound")));
  }
  if (b.type === "scene") {
    b.scene = b.scene || [];
    const voices = 1 + (build.settings.effect_voices || 2);
    const box = h("div", { class: "sounds" });
    b.scene.forEach((s, i) => {
      const vol = h("input", { type: "number", min: 0, max: 100, value: s.volume ?? 100, style: "width:58px" });
      vol.onchange = () => { s.volume = Math.max(0, Math.min(100, parseInt(vol.value, 10) || 0)); markDirty(); };
      const mode = h("select", {}, ...["loop", "once", "random"].map((m) => h("option", { value: m }, m)));
      mode.value = s.mode || "loop";
      mode.onchange = () => set(() => { s.mode = mode.value; if (s.mode === "random") { s.min = s.min || 20; s.max = s.max || 60; } });
      const row = h("div", { class: "snd" }, h("span", { class: "nm", title: s.name }, s.name), h("span", { class: "small" }, "vol"), vol, mode);
      if (s.mode === "random") {
        const lo = h("input", { type: "number", min: 1, value: s.min, style: "width:52px" });
        const hi = h("input", { type: "number", min: 1, value: s.max, style: "width:52px" });
        lo.onchange = () => { s.min = parseInt(lo.value, 10) || 20; markDirty(); };
        hi.onchange = () => { s.max = Math.max(s.min, parseInt(hi.value, 10) || 60); markDirty(); };
        row.append(h("span", { class: "small" }, "every"), lo, h("span", { class: "small" }, "to"), hi, h("span", { class: "small" }, "s"));
      }
      row.append(h("button", { onclick: () => previewSound(s.src) }, "▶"), h("button", { onclick: () => set(() => b.scene.splice(i, 1)) }, "✕"));
      box.append(row);
    });
    const steady = b.scene.filter((s) => s.mode !== "random").length;
    ed.append(h("div", { class: "field" }, h("label", {}, `Scene sounds (up to ${voices} loop/once sounds play at once; "random" ones replay every few seconds when a voice is free)`), box,
      steady > voices ? h("div", { class: "warn small" }, `Only ${voices} of the ${steady} loop/once sounds will play.`) : null,
      h("button", { class: "primary", onclick: () => pickSound((picked) => set((x) => { x.scene = (x.scene || []).concat(picked.map((p) => ({ ...p, volume: 100, mode: "loop" }))); })) }, "+ Add sound")));
  }
  const notes = {
    stop: "Fades out everything (music, effects, scene).", volup: "Overall volume up one step.", voldown: "Overall volume down one step.",
    duck: "While held, everything drops to the talk level so you can speak.", bank: "Switches to the next bank. Put one on every bank (Copy to all banks).",
  };
  if (notes[b.type]) ed.append(h("p", { class: "hint" }, notes[b.type]));
  ed.append(h("button", { class: "primary", style: "margin-top:12px", onclick: closeEditor }, "💾 Save"));
}

let previewEl = null;
function previewSound(src) {
  if (previewEl) previewEl.pause();
  previewEl = new Audio("/api/audio?src=" + encodeURIComponent(src) + (cpChoice().stereo ? "&stereo=1" : ""));
  previewEl.play().catch((e) => alert("Can't play: " + e.message));
}

// ------------------------------------------------------------------ sound picker
let pickCallback = null;
function pickSound(cb) {
  pickCallback = cb;
  $("#picker").classList.remove("hidden");
  $("#uploadMsg").innerHTML = "";
  showPTab("upload");
}
function closePicker() { $("#picker").classList.add("hidden"); pickCallback = null; }
function picked(items) { const cb = pickCallback; closePicker(); if (cb && items.length) cb(items); }
$("#pickClose").onclick = closePicker;
$$(".pickertabs button").forEach((b) => (b.onclick = () => showPTab(b.dataset.ptab)));
function showPTab(name) {
  $$(".pickertabs button").forEach((b) => b.classList.toggle("on", b.dataset.ptab === name));
  $$(".ptab").forEach((t) => t.classList.toggle("hidden", t.id !== "ptab-" + name));
  if (name === "library") renderLibrary();
  if (name === "folder") renderFolder(null, "");
}
async function uploadFiles(files) {
  if (!files.length) return;
  const fd = new FormData();
  for (const f of files) fd.append("files", f);
  $("#uploadMsg").textContent = `Uploading ${files.length} file(s)…`;
  try {
    const r = await api("/api/library", { method: "POST", body: fd });
    if (r.errors.length) $("#uploadMsg").innerHTML = `<div class="bad">${r.errors.map(esc).join("<br>")}</div>`;
    if (r.saved.length) picked(r.saved.map((s) => ({ src: s.src, name: s.name, duration: s.duration })));
  } catch (e) { $("#uploadMsg").innerHTML = `<div class="bad">Upload failed: ${esc(e.message)}</div>`; }
}
$("#fileInput").onchange = (e) => { uploadFiles([...e.target.files]); e.target.value = ""; };
const dz = $("#dropZone");
dz.ondragover = (e) => { e.preventDefault(); dz.classList.add("over"); };
dz.ondragleave = () => dz.classList.remove("over");
dz.ondrop = (e) => { e.preventDefault(); dz.classList.remove("over"); uploadFiles([...e.dataTransfer.files]); };
let LIB = [];
async function renderLibrary() {
  LIB = await api("/api/library");
  drawLibrary();
}
function drawLibrary() {
  const f = $("#libFilter").value.toLowerCase();
  const list = $("#libList");
  list.innerHTML = "";
  const items = LIB.filter((x) => x.name.toLowerCase().includes(f));
  if (!items.length) list.append(h("p", { class: "hint" }, "Nothing uploaded yet."));
  for (const x of items) {
    list.append(h("div", { class: "it" }, h("span", { class: "nm" }, x.name), h("span", { class: "small" }, secs(x.duration)),
      h("button", { onclick: () => previewSound("lib:" + x.id) }, "▶"),
      h("button", { class: "primary", onclick: () => picked([{ src: "lib:" + x.id, name: x.name, duration: x.duration }]) }, "Use")));
  }
}
$("#libFilter").oninput = drawLibrary;
async function renderFolder(root, path) {
  const list = $("#folderList");
  const where = $("#folderPath");
  list.innerHTML = "";
  if (!root) {
    const roots = await api("/api/folders");
    where.innerHTML = '<span class="hint">Folders on hal9000. Drop your own sounds into the soundboard-builder/data/sound-folder folder.</span>';
    for (const r of roots) list.append(h("div", { class: "it dir", onclick: () => renderFolder(r, "") }, "📁 " + r));
    return;
  }
  const d = await api(`/api/folder?root=${encodeURIComponent(root)}&path=${encodeURIComponent(path)}`);
  where.innerHTML = "";
  where.append(h("span", { class: "dir", onclick: () => renderFolder(null, "") }, "Folders"), " / ",
    h("span", { class: "dir", onclick: () => renderFolder(root, "") }, root), path ? " / " + path : "");
  if (path) list.append(h("div", { class: "it dir", onclick: () => renderFolder(root, path.split("/").slice(0, -1).join("/")) }, "⬑ up"));
  for (const dname of d.dirs) list.append(h("div", { class: "it dir", onclick: () => renderFolder(root, (path ? path + "/" : "") + dname) }, "📁 " + dname));
  for (const f of d.files) {
    list.append(h("div", { class: "it" }, h("span", { class: "nm" }, f.name), h("span", { class: "small" }, mb(f.bytes)),
      h("button", { onclick: () => previewSound(f.src) }, "▶"),
      h("button", { class: "primary", onclick: async () => {
        const p = await api("/api/probe?src=" + encodeURIComponent(f.src));
        picked([{ src: f.src, name: f.name, duration: p.duration }]);
      } }, "Use")));
  }
  if (!d.dirs.length && !d.files.length) list.append(h("p", { class: "hint" }, "No audio files here."));
}

// ------------------------------------------------------------------ 3. options
function renderOptions() {
  const sw = $("#optSwitches");
  sw.innerHTML = "";
  for (const o of SPEC.options) {
    const c = h("input", { type: "checkbox", checked: build.options[o.key] ?? o.default });
    c.onchange = () => { build.options[o.key] = c.checked; markDirty(); };
    sw.append(h("label", { class: "opt" }, c, h("div", {}, h("div", { class: "t" }, o.label), h("div", { class: "h" }, o.help))));
  }
  const st = $("#optSettings");
  st.innerHTML = "";
  for (const s of SPEC.settings) {
    const inp = h("input", { type: "number", min: s.min, max: s.max, step: s.step, value: build.settings[s.key] ?? s.default });
    inp.onchange = () => {
      let v = parseFloat(inp.value);
      if (isNaN(v)) v = s.default;
      v = Math.max(s.min, Math.min(s.max, v));
      if (s.step >= 1) v = Math.round(v);
      inp.value = v; build.settings[s.key] = v; markDirty();
    };
    st.append(h("div", { class: "setting" }, h("label", {}, s.label), inp, h("div", { class: "h" }, s.help + ` (default ${s.default})`)));
  }
  st.append(h("button", { onclick: () => { if (!confirm("Put every level and timing back to the default?")) return; SPEC.settings.forEach((s) => (build.settings[s.key] = s.default)); markDirty(); renderOptions(); } }, "Reset to defaults"));
  const co = $("#optColors");
  co.innerHTML = "";
  for (const c of SPEC.colors) {
    co.append(h("div", { class: "field" }, h("label", {}, c.label),
      colorPicker(build.colors[c.key] || c.default, (v) => { build.colors[c.key] = v || c.default; markDirty(); renderOptions(); }, false)));
  }
  (build.colors.bank || SPEC.bank_colors).forEach((v, i) => {
    co.append(h("div", { class: "field" }, h("label", {}, `Bank ${i + 1} (bank button)`),
      colorPicker(v, (nv) => { build.colors.bank = [...(build.colors.bank || SPEC.bank_colors)]; build.colors.bank[i] = nv; markDirty(); renderOptions(); }, false)));
  });
  const w = $("#optWelcome");
  w.innerHTML = "";
  if (build.welcome) {
    w.append(h("div", { class: "snd" }, build.welcome.name + " ", h("span", { class: "small" }, secs(build.welcome.duration)), " ",
      h("button", { onclick: () => previewSound(build.welcome.src) }, "▶"), " ",
      h("button", { onclick: () => { build.welcome = null; markDirty(); renderOptions(); } }, "Remove")));
  } else w.append(h("p", { class: "hint" }, "None. The board skips the intro."));
  w.append(h("button", { onclick: () => pickSound((p) => { build.welcome = p[0]; markDirty(); renderOptions(); }) }, "Pick welcome sound"));
  const ex = $("#optExport");
  ex.innerHTML = "";
  const cpNow = cpChoice();
  const cpSel = h("select", {}, ...SPEC.cp_versions.map((c) => h("option", { value: c.key, selected: c.key === cpNow.key }, "CircuitPython " + c.label)));
  const cpHint = h("div", { class: "hint" });
  const cpText = () => { cpHint.textContent = (cpChoice().stereo ? "Stereo MP3s (older versions play mono on the left speaker only)." : "Mono MP3s: both speakers, half the size.") + " The zip gets the matching lib folder. Your version is in boot_out.txt on the CIRCUITPY drive."; };
  cpText();
  cpSel.onchange = () => { build.export.cp = cpSel.value; build.export.stereo = cpChoice().stereo; cpText(); markDirty(); };
  const code = h("input", { type: "checkbox", checked: build.export.include_code !== false });
  code.onchange = () => { build.export.include_code = code.checked; markDirty(); };
  ex.append(h("div", { class: "field" }, h("label", {}, "CircuitPython on your board"), cpSel, cpHint),
    h("label", { class: "opt" }, code, h("div", {}, h("div", { class: "t" }, "Include the board program"), h("div", { class: "h" }, "Puts code.py, color_names.py and lib/ in the zip. Needed once so the board can read soundboard.json."))));
  const nm = h("input", { value: build.name, maxlength: 80 });
  nm.oninput = () => { build.name = nm.value; markDirty(); };
  ex.append(h("div", { class: "field" }, h("label", {}, "Build name"), nm));
}

// CircuitPython choice; older builds only had the stereo switch.
function cpChoice() {
  const ex = build.export || {};
  return SPEC.cp_versions.find((c) => c.key === String(ex.cp)) || SPEC.cp_versions.find((c) => c.key === (ex.stereo ? "9" : "10"));
}

// ------------------------------------------------------------------ 4. simulator
const Sim = (() => {
  let ctx = null, masterNode = null;
  const buffers = new Map(); // src -> AudioBuffer | Promise
  let voices = [], VOICES = 3, EFFECTS = [1, 2];
  let cur = 0, master = 0.8, talk = 1, pending = null, sceneOn = null, extras = [];
  let started = [], holds = new Map(), heldPlay = new Map(), pressed = new Set(), lastFile = new Map();
  let timer = null, keys = [], lastPress = 0, dimmed = false;
  // what the page can see about sound problems, shown under the grid
  const diag = { failed: [], tap: "", result: "" };
  function preload() {
    banks().forEach((bk) => Object.values(bk.buttons).forEach((b) => { if (!b) return; filesOf(b).forEach((s) => load(s)); (b.scene || []).forEach((s) => s.src && load(s.src)); }));
  }
  const opt = (k) => build.options[k] !== false;
  const S = (k) => {
    let v = build.settings[k];
    if (k === "duck_share" && !opt("music_dip")) return 1;
    if ((k === "fade_step" || k === "release_fade") && !opt("fades")) return 1;
    return v;
  };
  const banks = () => (opt("banks") ? build.banks : build.banks.slice(0, 1));
  const B = (slot) => { const b = (banks()[slot[0]] || {}).buttons?.[String(slot[1])]; return b && b.type ? b : null; };
  const same = (a, b) => a && b && a[0] === b[0] && a[1] === b[1];

  function load(src) {
    if (buffers.has(src)) return buffers.get(src);
    const p = fetch("/api/audio?src=" + encodeURIComponent(src) + (cpChoice().stereo ? "&stereo=1" : ""))
      .then((r) => { if (!r.ok) throw new Error("convert failed"); return r.arrayBuffer(); })
      .then((a) => ctx.decodeAudioData(a))
      .then((buf) => { buffers.set(src, buf); return buf; })
      .catch((e) => { buffers.set(src, null); diag.failed.push((e && e.message) || String(e)); console.warn(src, e); return null; });
    buffers.set(src, p);
    return p;
  }
  function filesOf(b) { return (b.sounds || []).map((s) => s.src); }
  async function open() {
    if (!ctx) { ctx = new (window.AudioContext || window.webkitAudioContext)(); masterNode = ctx.createGain(); masterNode.connect(ctx.destination); }
    if (ctx.state === "suspended") ctx.resume();
    drawBoard();
    const all = new Set();
    banks().forEach((bk) => Object.values(bk.buttons).forEach((b) => { if (!b) return; filesOf(b).forEach((s) => all.add(s)); (b.scene || []).forEach((s) => all.add(s.src)); }));
    const list = [...all];
    let done = 0;
    $("#simStatus").textContent = list.length ? `Loading sounds 0/${list.length}…` : "";
    await Promise.all(list.map((s) => Promise.resolve(load(s)).then(() => { done++; $("#simStatus").textContent = done < list.length ? `Loading sounds ${done}/${list.length}…` : "Ready."; })));
    if (diag.failed.length) $("#simStatus").textContent = `Ready, but ${diag.failed.length} of ${list.length} sounds can't play in this browser (${diag.failed[0]}).`;
    if (!timer) timer = setInterval(tick, 10);
  }
  function reset() {
    stopAll(true);
    cur = 0; pending = null; sceneOn = null; extras = []; lastFile.clear();
    master = build ? build.settings.master_start : 0.8;
    lastPress = performance.now() / 1000;
    buffers.clear();
  }
  function setupVoices() {
    const n = 1 + Math.max(1, Math.min(3, build.settings.effect_voices || 2));
    if (voices.length === n) return;
    stopAll(true);
    VOICES = n; EFFECTS = [...Array(n - 1).keys()].map((i) => i + 1);
    voices = [...Array(n)].map(() => ({ node: null, gain: null, slot: null, loop: false, now: 0, want: 0, fading: false, fast: false, ended: false }));
  }
  function pickFile(slot) {
    const files = filesOf(B(slot)); const key = slot.join(":"); const last = lastFile.get(key);
    let p;
    if (!opt("shuffle")) p = files.includes(last) ? files[(files.indexOf(last) + 1) % files.length] : files[0];
    else { const c = files.filter((f) => f !== last); const ch = c.length ? c : files; p = ch[Math.floor(Math.random() * ch.length)]; }
    lastFile.set(key, p);
    return p;
  }
  function start(v, slot, { loop = null, src = null, level = null, fadeIn = false } = {}) {
    const b = B(slot);
    if (!src) src = pickFile(slot);
    if (loop == null) loop = !!b.loop;
    if (level == null) level = b.volume != null ? b.volume / 100 : b.type === "music" ? build.settings.music_level : build.settings.effect_level;
    const buf = buffers.get(src);
    if (!buf || buf instanceof Promise) { diag.result = buf === null ? "sound failed to load" : "sound still loading"; load(src); return false; }
    stopVoice(v, false);
    const vo = voices[v];
    vo.node = ctx.createBufferSource(); vo.node.buffer = buf; vo.node.loop = loop;
    vo.gain = ctx.createGain(); vo.node.connect(vo.gain).connect(masterNode);
    vo.now = fadeIn ? 0 : level; vo.want = level; vo.loop = loop; vo.slot = slot; vo.fading = false; vo.fast = false; vo.ended = false;
    vo.gain.gain.value = vo.now * master * talk;
    const me = vo.node; me.onended = () => { if (vo.node === me) vo.ended = true; };
    vo.node.start();
    diag.result = "playing";
    if (v !== 0) { started = started.filter((x) => x !== v); started.push(v); }
    return true;
  }
  function stopVoice(v, redraw = true) {
    const vo = voices[v];
    if (vo.node) { try { vo.node.onended = null; vo.node.stop(); } catch (e) { /* already stopped */ } vo.node.disconnect(); }
    vo.node = null; vo.slot = null; vo.loop = false; vo.fading = false; vo.fast = false; vo.ended = false;
    started = started.filter((x) => x !== v);
  }
  const playing = (v) => voices[v] && voices[v].slot;
  const busy = () => voices.map((_, i) => i).filter((i) => playing(i));
  function fadeOut(list) { list.forEach((v) => { if (playing(v)) voices[v].fading = true; }); }
  function stopAll(hard) {
    pending = null; sceneOn = null; extras = [];
    if (hard) voices.forEach((_, i) => stopVoice(i)); else fadeOut(busy());
  }
  function press(n, down) {
    if (!build) return;
    const key = n;
    if (!down) { pressed.delete(key); return; }
    pressed.add(key);
    lastPress = performance.now() / 1000; dimmed = false;
    setupVoices();
    const slot = [cur, n]; const b = B(slot);
    if (!b) return;
    if (b.type === "stop") stopAll(false);
    else if (b.type === "bank") { cur = (cur + 1) % banks().length; holds.clear(); }
    else if (b.type === "volup" || b.type === "voldown") { master = Math.min(1, Math.max(0, master + (b.type === "volup" ? 1 : -1) * build.settings.master_step)); }
    else if (b.type === "duck") { /* while held */ }
    else if (b.type === "scene") {
      if (pending && pending[0] === "scene" && same(pending[1], slot)) pending = null;
      else if (same(sceneOn, slot)) { sceneOn = null; extras = []; fadeOut(busy().filter((v) => same(voices[v].slot, slot))); }
      else { sceneOn = null; extras = []; fadeOut(busy()); pending = ["scene", slot]; }
    } else if (b.type === "music") {
      if (pending && pending[0] === "music" && same(pending[1], slot)) pending = null;
      else if (same(voices[0].slot, slot) && !voices[0].fading) fadeOut([0]);
      else { fadeOut([0]); pending = ["music", slot]; diag.result = "music queued"; }
    } else {
      let voice = null;
      for (const v of EFFECTS) {
        if (same(voices[v].slot, slot)) {
          if (voices[v].loop && !(b.hold && opt("hold_to_play"))) { stopVoice(v); return; }
          voice = v; break;
        }
      }
      if (voice == null) { const free = EFFECTS.filter((v) => !playing(v)); voice = free.length ? free[0] : started[0]; }
      if (b.hold && opt("hold_to_play")) { if (start(voice, slot, { loop: true })) heldPlay.set(key, voice); }
      else if (start(voice, slot, { loop: false }) && opt("hold_to_loop")) holds.set(key, [voice, slot, performance.now() / 1000]);
    }
  }
  function tick() {
    if (!build || !voices.length) return;
    const now = performance.now() / 1000;
    for (const [key, v] of [...heldPlay]) if (!pressed.has(key)) { heldPlay.delete(key); voices[v].fading = true; voices[v].fast = true; }
    const talking = [...pressed].some((n) => { const b = B([cur, n]); return b && b.type === "duck"; });
    const tt = talking ? build.settings.talk_share : 1, fs = S("fade_step");
    talk = talk < tt ? Math.min(tt, talk + fs * 4) : Math.max(tt, talk - fs * 4);
    for (const [key, [v, slot, at]] of [...holds]) {
      if (!pressed.has(key)) holds.delete(key);
      else if (now - at >= build.settings.hold_time) {
        holds.delete(key);
        if (same(voices[v].slot, slot) && voices[v].node) { voices[v].node.loop = true; voices[v].loop = true; }
        else start(v, slot, { loop: true });
      }
    }
    for (const v of busy()) {
      if (voices[v].ended) {
        const slot = voices[v].slot, b = B(slot);
        const next = opt("playlists") && v === 0 && !voices[v].fading && !pending && b && b.type === "music" && filesOf(b).length > 1;
        stopVoice(v);
        if (next) start(0, slot, { fadeIn: true });
      }
    }
    const dip = EFFECTS.some((v) => playing(v) && !voices[v].loop && !voices[v].fading && (B(voices[v].slot) || {}).type === "effect");
    for (const v of busy()) {
      const vo = voices[v]; const step = vo.fast ? S("release_fade") : fs;
      let target = vo.fading ? 0 : vo.want * (v === 0 && dip ? S("duck_share") : 1);
      vo.now = vo.now < target ? Math.min(target, vo.now + step) : Math.max(target, vo.now - step);
      if (vo.gain) vo.gain.gain.value = vo.now * master * talk;
      if (vo.fading && vo.now === 0) stopVoice(v);
    }
    if (pending) {
      const [what, slot] = pending;
      if (what === "music" && !playing(0)) { pending = null; start(0, slot, { fadeIn: true }); }
      else if (what === "scene" && !busy().length) {
        pending = null; sceneOn = slot; let v = 0;
        for (const s of B(slot).scene || []) {
          if (s.mode === "random") { if (opt("scene_random")) extras.push([now + rnd(s.min, s.max), s]); }
          else if (v < VOICES) { start(v, slot, { loop: s.mode === "loop", src: s.src, level: (s.volume ?? 100) / 100, fadeIn: true }); v++; }
        }
      }
    }
    if (sceneOn) for (const e of extras) if (now >= e[0]) {
      e[0] = now + rnd(e[1].min, e[1].max);
      const free = EFFECTS.filter((v) => !playing(v));
      if (free.length) start(free[0], sceneOn, { loop: false, src: e[1].src, level: (e[1].volume ?? 100) / 100 });
    }
    const idle = build.settings.idle_minutes;
    if (opt("idle_dim") && idle && !dimmed && now - lastPress > idle * 60) dimmed = true;
    if (currentTab === "sim") paint(now);
  }
  const rnd = (a, b) => (a ?? 20) + Math.random() * Math.max(0, (b ?? 60) - (a ?? 20));
  function drawBoard() {
    setupVoices();
    const el = $("#simBoard"); el.innerHTML = ""; keys = [];
    for (let n = 1; n <= 32; n++) {
      const k = h("div", { class: "simkey" });
      // Phones only allow sound to start when the finger lifts (pointerup), not on touch-down.
      // So while sound is still locked, a tap is held back and played on lift, after unlocking.
      let held = false;
      const down = (e) => {
        e.preventDefault();
        if (ctx.state !== "running") { held = true; k.classList.add("down"); diag.tap = `button ${n} (${e.pointerType || "?"})`; diag.result = "turning sound on…"; ctx.resume(); return; }
        k.classList.add("down"); diag.tap = `button ${n} (${e.pointerType || "?"})`; diag.result = "no sound started";
        const kind = (B([cur, n]) || {}).type;
        const did = { bank: "switched bank", stop: "stopped everything", volup: "volume up", voldown: "volume down", duck: "talk level while held" }[kind];
        press(n, true); if (did) diag.result = did; };
      const up = (e) => {
        k.classList.remove("down");
        if (held) {
          held = false;
          if (e && e.type === "pointercancel") return;
          ctx.resume().then(() => { press(n, true); press(n, false); if (diag.result === "turning sound on…") diag.result = "playing"; });
          return;
        }
        if (e && e.type === "pointercancel") diag.result += ", then cancelled";
        press(n, false);
      };
      k.addEventListener("pointerdown", (e) => { try { k.setPointerCapture(e.pointerId); } catch (err) { /* not a real pointer */ } down(e); });
      k.addEventListener("pointerup", up); k.addEventListener("pointercancel", up);
      el.append(k); keys.push(k);
    }
    paint(performance.now() / 1000);
  }
  function paint(now) {
    if (!keys.length) return;
    const bright = dimmed ? 0.35 : 1;
    const share = opt("pulse") ? 0.55 + 0.45 * Math.sin(now * 4) : 1;
    for (let n = 1; n <= 32; n++) {
      const slot = [cur, n], b = B(slot), k = keys[n - 1];
      let col = null, s = 1;
      if (b) {
        const on = busy().filter((v) => same(voices[v].slot, slot));
        if (b.type === "bank") col = (build.colors.bank || SPEC.bank_colors)[cur % 3];
        else if (b.type === "effect" && on.some((v) => voices[v].loop)) { col = build.colors.loop; s = share; }
        else if (on.length || same(sceneOn, slot)) { col = build.colors.playing; s = share; }
        else col = b.color || defaultColor(b.type);
      }
      const hex = col ? colorHex(col) : "#111111";
      const n2 = parseInt(hex.slice(1), 16);
      const f = (x) => Math.round(Math.min(255, x * s * bright * 1.4));
      k.style.background = col ? `rgb(${f((n2 >> 16) & 255)},${f((n2 >> 8) & 255)},${f(n2 & 255)})` : "#111";
      k.textContent = labelText(b);
    }
    $("#simBank").textContent = String(cur + 1) + " of " + banks().length;
    $("#simVol").textContent = Math.round(master * 100) + "%" + (talk < 0.99 ? " (ducked)" : "");
    $("#simUnlock").classList.toggle("hidden", !ctx || ctx.state === "running");
    const dg = $("#simDiag");
    if (dg) dg.textContent = `Browser sound: ${ctx ? ctx.state : "not started"}${diag.tap ? ` · last tap: ${diag.tap} → ${diag.result}` : ""}`;
    $("#simNow").textContent = busy().map((v) => `${v === 0 ? "music" : "voice " + v}: button ${voices[v].slot[1]}${voices[v].loop ? " (loop)" : ""}${voices[v].fading ? " (fading)" : ""}`).join("\n") || "Nothing playing.";
  }
  $("#simReset").onclick = () => { reset(); drawBoard(); };
  $("#simUnlock").onclick = () => { if (ctx) ctx.resume().then(() => $("#simUnlock").classList.add("hidden")); };
  ["pointerup", "touchend", "click", "keydown"].forEach((ev) => document.addEventListener(ev, () => { if (ctx && ctx.state !== "running") ctx.resume(); }, { capture: true, passive: true }));
  return { open, reset, preload, stopAll: (hard) => { if (voices.length) stopAll(hard); } };
})();

// ------------------------------------------------------------------ 5. labels
const PITCH = 15, HOLE = 10.5, KEY = 10;
function labelText(b) { return b ? (b.label || labelFromSound(b) || typeShort(b.type)) : ""; }
function fitFont(text, width, max) {
  // rough width of system sans text: 0.55 em per character
  return Math.max(1.2, Math.min(max, width / Math.max(1, text.length * 0.55)));
}
function svgEl(tag, attrs, text) {
  const el = document.createElementNS("http://www.w3.org/2000/svg", tag);
  for (const [k, v] of Object.entries(attrs)) el.setAttribute(k, v);
  if (text != null) el.textContent = text;
  return el;
}
function frameSVG(bk, useColor) {
  // board 120 x 62 mm; key grid 120 x 60 (8 x 4 keys, 15 mm pitch). Frame overhangs 4 mm.
  const m = 4, W = 120 + 2 * m, H = 60 + 2 * m + 2;
  const svg = svgEl("svg", { width: W + "mm", height: (H + 12) + "mm", viewBox: `0 0 ${W} ${H + 12}` });
  svg.append(svgEl("rect", { x: 0.1, y: 0.1, width: W - 0.2, height: H - 0.2, rx: 2, fill: "none", stroke: "#000", "stroke-width": 0.2 }));
  for (let r = 0; r < 4; r++) for (let c = 0; c < 8; c++) {
    const n = r * 8 + c + 1, b = bk.buttons[String(n)];
    const has = b && b.type;
    const cx = m + c * PITCH + PITCH / 2, cy = m + 1 + r * PITCH + PITCH / 2;
    if (has && useColor) svg.append(svgEl("rect", { x: cx - HOLE / 2 - 0.8, y: cy - HOLE / 2 - 0.8, width: HOLE + 1.6, height: HOLE + 1.6, rx: 1.6, fill: brighten(colorHex(b.color, b.type)) }));
    svg.append(svgEl("rect", { x: cx - HOLE / 2, y: cy - HOLE / 2, width: HOLE, height: HOLE, rx: 1, fill: "#fff", stroke: "#000", "stroke-width": 0.2 }));
    svg.append(svgEl("text", { x: cx, y: cy + 0.6, "font-size": 1.8, "text-anchor": "middle", fill: "#bbb", "font-family": "sans-serif" }, String(n)));
    const t = has ? labelText(b) : "";
    if (t) {
      const fs = fitFont(t, PITCH - 0.8, 2.3);
      svg.append(svgEl("text", { x: cx, y: cy + HOLE / 2 + 1.1 + fs * 0.8, "font-size": fs.toFixed(2), "text-anchor": "middle", "font-family": "Arial, Helvetica, sans-serif", "font-weight": 600, fill: "#000" }, t));
    }
  }
  // 100 mm ruler for checking print scale
  const y = H + 5;
  svg.append(svgEl("line", { x1: m, y1: y, x2: m + 100, y2: y, stroke: "#000", "stroke-width": 0.25 }));
  for (let i = 0; i <= 10; i++) svg.append(svgEl("line", { x1: m + i * 10, y1: y - (i % 5 ? 1 : 2), x2: m + i * 10, y2: y, stroke: "#000", "stroke-width": 0.2 }));
  svg.append(svgEl("text", { x: m + 102, y: y + 0.8, "font-size": 2.5, "font-family": "sans-serif" }, "100 mm"));
  svg.append(svgEl("text", { x: m, y: y + 5, "font-size": 2.4, "font-family": "sans-serif" }, `${build.name}${build.banks.length > 1 ? " · bank " + (build.banks.indexOf(bk) + 1) : ""} · frame (cut outline and holes)`));
  return svg;
}
function capsSVG(bk, mirror, useColor) {
  // 10 x 10 mm caps, laid out like the board with 5 mm cutting gaps
  const m = 4, W = 8 * PITCH + 2 * m, H = 4 * PITCH + 2 * m;
  const svg = svgEl("svg", { width: W + "mm", height: (H + 6) + "mm", viewBox: `0 0 ${W} ${H + 6}` });
  const g = svgEl("g", mirror ? { transform: `translate(${W},0) scale(-1,1)` } : {});
  svg.append(g);
  for (let r = 0; r < 4; r++) for (let c = 0; c < 8; c++) {
    const n = r * 8 + c + 1, b = bk.buttons[String(n)];
    if (!b || !b.type) continue;
    const x = m + c * PITCH + (PITCH - KEY) / 2, y = m + r * PITCH + (PITCH - KEY) / 2;
    g.append(svgEl("rect", { x, y, width: KEY, height: KEY, rx: 0.8, fill: "none", stroke: useColor ? brighten(colorHex(b.color, b.type)) : "#000", "stroke-width": useColor ? 0.5 : 0.15 }));
    const words = labelText(b).split(/\s+/);
    const lines = [];
    for (const w of words) { const last = lines[lines.length - 1]; if (last && (last + " " + w).length <= 9) lines[lines.length - 1] = last + " " + w; else lines.push(w); }
    const shown = lines.slice(0, 3);
    const fs = Math.min(2.4, ...shown.map((l) => fitFont(l, KEY - 1, 2.4)));
    shown.forEach((l, i) => {
      const ty = y + KEY / 2 + (i - (shown.length - 1) / 2) * fs * 1.15 + fs * 0.35;
      const tx = x + KEY / 2;
      g.append(svgEl("text", { x: tx, y: ty, "font-size": fs.toFixed(2), "text-anchor": "middle", "font-family": "Arial, Helvetica, sans-serif", "font-weight": 600, fill: "#000", transform: mirror ? `translate(${2 * tx},0) scale(-1,1)` : "" }, l));
    });
  }
  svg.append(svgEl("text", { x: m, y: H + 4, "font-size": 2.4, "font-family": "sans-serif" }, `${build.name} · 10 mm caps${mirror ? " (mirrored)" : ""}`));
  return svg;
}
function renderLabels() {
  const sel = $("#labBank");
  const keep = sel.value;
  sel.innerHTML = "";
  build.banks.forEach((_, i) => sel.append(h("option", { value: i }, "Bank " + (i + 1))));
  sel.append(h("option", { value: "all" }, "All banks"));
  sel.value = keep && [...sel.options].some((o) => o.value === keep) ? keep : String(curBank);
  const pages = $("#labelPages");
  pages.innerHTML = "";
  const list = sel.value === "all" ? build.banks : [build.banks[parseInt(sel.value, 10)]];
  for (const bk of list) {
    if ($("#labFrame").checked) pages.append(frameSVG(bk, $("#labColor").checked));
    if ($("#labCaps").checked) pages.append(capsSVG(bk, $("#labMirror").checked, $("#labColor").checked));
  }
}
["#labBank", "#labFrame", "#labCaps", "#labMirror", "#labColor"].forEach((s) => ($(s).onchange = renderLabels));
$("#labPrint").onclick = () => window.print();

// ------------------------------------------------------------------ 6. export
function renderExport() {
  $("#exportMeter").innerHTML = meterHTML(estBytes(), "Estimated size");
  $("#exportReport").innerHTML = "";
  $("#dlZip").classList.add("hidden");
}
$("#doExport").onclick = async () => {
  const btnEl = $("#doExport");
  btnEl.disabled = true; btnEl.textContent = "Converting sounds…";
  $("#exportReport").innerHTML = '<p class="hint">Converting to 22050 Hz MP3. Long music can take a little while.</p>';
  try {
    if (saveTimer) await saveNow();
    const r = await jpost(`/api/builds/${build.id}/export`);
    $("#exportMeter").innerHTML = meterHTML(r.total_bytes, "Size on the board");
    const rep = $("#exportReport");
    rep.innerHTML = "";
    if (r.errors.length) rep.append(h("div", { class: "bad" }, h("b", {}, "Failed:"), h("ul", {}, ...r.errors.map((e) => h("li", {}, e)))));
    if (r.warnings.length) rep.append(h("div", { class: "warn" }, h("b", {}, "Check:"), h("ul", { class: "report" }, ...r.warnings.map((e) => h("li", {}, e)))));
    if (!r.errors.length && !r.warnings.length) rep.append(h("p", { class: "ok" }, "All good."));
    rep.append(h("p", {}, `Zip: ${mb(r.zip_bytes)} download, ${r.files.length} files, ${mb(r.total_bytes)} on the board.`));
    rep.append(h("details", {}, h("summary", {}, "Files in the zip"), h("ul", { class: "report small" }, ...r.files.map((f) => h("li", {}, `${f.name} — ${(f.bytes / 1024).toFixed(0)} kB`)))));
    rep.append(h("details", {}, h("summary", {}, "soundboard.json"), h("pre", { class: "json" }, JSON.stringify(r.setup, null, 1))));
    const a = $("#dlZip");
    a.href = `/api/builds/${build.id}/zip`;
    a.classList.remove("hidden");
  } catch (e) {
    $("#exportReport").innerHTML = `<p class="bad">Export failed: ${esc(e.message)}</p>`;
  }
  btnEl.disabled = false; btnEl.textContent = "Make zip";
};

// ------------------------------------------------------------------ start
$$("#tabs button").forEach((b) => (b.onclick = () => showTab(b.dataset.tab)));
window.addEventListener("beforeunload", (e) => { if (saveTimer) { saveNow(); e.preventDefault(); } });
(async () => {
  SPEC = await api("/api/spec");
  SPEC.types.forEach((t) => (TYPE_LABEL[t.key] = t.label));
  const [tab, id] = location.hash.slice(1).split("/");
  if (id) { try { await openBuild(id, tab || "board"); return; } catch (e) { /* gone */ } }
  setTabsEnabled();
  showTab("builds");
})();
