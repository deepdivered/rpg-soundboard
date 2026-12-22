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
  if (!build && name !== "builds" && name !== "find") name = "builds"; // Find sounds needs no build
  FoPlayer.stop();
  currentTab = name;
  // Play (sim) and Edit (board) are the two sides of the one Studio tab
  const tabName = name === "sim" ? "board" : name;
  $$("#tabs button").forEach((b) => b.classList.toggle("on", b.dataset.tab === tabName));
  $$(".modeswitch button").forEach((b) => b.classList.toggle("on", b.dataset.mode === name));
  $$(".tab").forEach((t) => t.classList.toggle("on", t.id === "tab-" + name));
  if (name !== "sim") Sim.stopAll(true);
  ({ builds: renderBuilds, board: renderBoard, options: renderOptions, sim: () => Sim.open(),
     labels: renderLabels, export: renderExport, find: renderFind })[name]();
  location.hash = build ? name + "/" + build.id : name;
}
$$(".modeswitch button").forEach((b) => (b.onclick = () => { showTab(b.dataset.mode); window.scrollTo(0, 0); }));
function setTabsEnabled() {
  $$("#tabs button").forEach((b) => (b.disabled = !build && b.dataset.tab !== "builds" && b.dataset.tab !== "find"));
  $("#buildName").textContent = build ? build.name : "No build open";
}

// ------------------------------------------------------------------ 1. builds
// ---- button modes: one choice that sets play, restart, hold and hold_loop (same as code.py MODES)
// Hold to loop is an add-on for the modes that don't already repeat or need holding.
const MODES = {
  toggle: { play: "once", restart: false, hold: false },
  loop: { play: "loop", restart: false, hold: false },
  hold: { play: null, restart: null, hold: true },
  instant: { play: "once", restart: true, hold: false },
  playlist: { play: "playlist", restart: false, hold: false },
};
const HOLD_LOOP_MODES = ["toggle", "instant", "playlist"];
const MODE_NAMES = { toggle: "Click start / click stop", loop: "Loop", hold: "Hold to play",
  instant: "Instant play", playlist: "Playlist" };
const MODE_HINTS = {
  toggle: "Press: plays once. Press again while it plays: stops it.",
  loop: "Press: repeats until you press it again.",
  hold: "Sounds only while your finger is on the button, repeating while held; fades when you let go.",
  instant: "Every press plays it from the beginning, even while it's playing.",
  playlist: "Plays all its sounds one after another (in the Order below), once through. Press again to stop.",
};
function setMode(x, mode) {
  x.mode = mode;
  for (const [k, v] of Object.entries(MODES[mode])) { if (v == null) delete x[k]; else x[k] = v; }
  if (x.type === "music") x.loop = MODES[mode].play === "loop";
  if (!HOLD_LOOP_MODES.includes(mode)) x.hold_loop = false;
}
function holdLoopDefault(b) { return b.type === "effect"; }
function buttonMode(b) {
  if (b.mode && MODES[b.mode]) return b.mode;
  if (b.hold) return "hold";
  const many = (b.sounds || []).length > 1;
  const play = b.play || (b.type === "music" ? (b.loop ? "loop" : many ? "playlist" : "once") : "once");
  if (play === "loop" || play === "playlist") return play;
  const restart = typeof b.restart === "boolean" ? b.restart : b.type === "effect";
  return restart ? "instant" : "toggle";
}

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
// ---- import a board: its files (picked drive folder or a zip) become a new build
const BOARD_FILE = /(^|\/)(soundboard\.json|soundboard\.txt|welcome\.(mp3|wav)|samples\/.+\.(mp3|wav|txt))$/i;
$("#importBoard").onclick = () => { $("#importBox").classList.toggle("hidden"); $("#importMsg").textContent = ""; };
$("#importCancel").onclick = () => $("#importBox").classList.add("hidden");
$("#importDrive").onclick = () => $("#importDirIn").click();
$("#importZip").onclick = () => $("#importZipIn").click();
async function importBoard(files, isZip) {
  const msg = $("#importMsg");
  const keep = isZip ? files : files.filter((f) => BOARD_FILE.test(f.webkitRelativePath || f.name));
  if (!keep.length) { msg.className = "small bad"; msg.textContent = "No board files there. Pick the CIRCUITPY drive itself (it has a samples folder)."; return; }
  const name = prompt("Name for the new build", "My board (imported)");
  if (name === null) return;
  const fd = new FormData();
  fd.append("name", name || "My board (imported)");
  for (const f of keep) fd.append("files", f, f.webkitRelativePath || f.name);
  msg.className = "small"; msg.textContent = `Copying ${keep.length} file${keep.length === 1 ? "" : "s"} to hal9000…`;
  try {
    const r = await fetch("/api/import", { method: "POST", body: fd });
    const d = await r.json();
    if (!r.ok) throw new Error(d.error || "Import failed");
    const btns = d.build.banks.reduce((n, b) => n + Object.keys(b.buttons).length, 0);
    msg.className = "small";
    msg.textContent = `Imported ${btns} buttons and ${d.sounds} sounds (read from ${d.source}).` + (d.notes.length ? " Notes: " + d.notes.join(" ") : "");
    await renderBuilds();
    if (d.notes.length) alert("Imported. A few things to know:\n\n" + d.notes.join("\n"));
    await openBuild(d.build.id, "board");
  } catch (e) { msg.className = "small bad"; msg.textContent = e.message; }
}
$("#importDirIn").onchange = (e) => { const f = [...e.target.files]; e.target.value = ""; if (f.length) importBoard(f, false); };
$("#importZipIn").onchange = (e) => { const f = [...e.target.files]; e.target.value = ""; if (f.length) importBoard(f, true); };

// ---- a Tabletop Audio SoundPad becomes a new build (the server saves its sounds first)
$("#padBuild").onclick = async () => {
  const box = $("#padBox"), pick = $("#padPick");
  box.classList.toggle("hidden"); $("#padMsg").textContent = "";
  if (box.classList.contains("hidden") || pick.dataset.loaded) return;
  try {
    const pads = await api("/api/soundpads");
    pick.replaceChildren(...pads.map((p) => h("option", { value: p.slug }, p.name + " (" + p.setting + ")")));
    pick.dataset.loaded = "1";
  } catch (e) { pick.replaceChildren(h("option", { value: "" }, "Couldn't load the list")); $("#padMsg").className = "small bad"; $("#padMsg").textContent = e.message; }
};
$("#padCancel").onclick = () => $("#padBox").classList.add("hidden");
$("#padGo").onclick = async () => {
  const slug = $("#padPick").value, msg = $("#padMsg"), go = $("#padGo");
  if (!slug) return;
  go.disabled = true; msg.className = "small"; msg.textContent = "Starting…";
  try {
    const { job } = await api("/api/soundpads/" + encodeURIComponent(slug) + "/build", { method: "POST" });
    let st;
    for (;;) {
      await new Promise((r) => setTimeout(r, 1000));
      st = await api("/api/online/job/" + job);
      msg.textContent = st.message + (st.percent ? " (" + st.percent + "%)" : "");
      if (st.state === "done" || st.state === "error") break;
    }
    if (st.state === "error") throw new Error(st.message);
    msg.textContent = "Made \u201c" + st.name + "\u201d. Sounds are in Sound library / " + st.folder + "." + (st.notes && st.notes.length ? " " + st.notes.join(" ") : "");
    await renderBuilds();
    await openBuild(st.build, "board");
  } catch (e) { msg.className = "small bad"; msg.textContent = e.message; }
  go.disabled = false;
};

$("#newBuild").onclick = async () => {
  const name = prompt("Name for the new build", "Game night");
  if (name == null) return;
  const b = await jpost("/api/builds", { name });
  openBuild(b.id, "board");
};

// ------------------------------------------------------------------ 2. board
const kbps = () => (build && build.export && build.export.bitrate) || SPEC.bitrate;
function estBytes() {
  // estimate: the build's kbps of every distinct sound per bank folder, plus ~60 kB of program files
  let total = 60000;
  const seen = new Set(); // one copy per sound for the whole build, as the export makes
  build.banks.forEach((bk) => {
    for (const b of Object.values(bk.buttons)) {
      if (!b) continue;
      for (const s of [...(b.sounds || []), ...(b.scene || [])]) {
        if (!s.src || seen.has(s.src)) continue;
        seen.add(s.src); total += (s.duration || 0) * kbps() * 1000 / 8;
      }
    }
  });
  if (build.welcome && build.welcome.duration) total += build.welcome.duration * kbps() * 125;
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
  if (SOUND_TYPES.includes(b.type)) {
    // Mode: how a press plays it. Builds saved before this show the mode their settings add up to.
    const many = (b.sounds || []).length > 1;
    const cur = buttonMode(b);
    const sel = h("select", {}, ...Object.entries(MODE_NAMES).map(([k, t]) =>
      h("option", { value: k, disabled: k === "playlist" && !many }, t + (k === "playlist" && !many ? " (add 2+ sounds)" : ""))));
    sel.value = cur === "playlist" && !many ? "toggle" : cur;
    sel.onchange = () => set((x) => setMode(x, sel.value));
    const warn = "";
    ed.append(h("div", { class: "field" }, h("label", {}, "Mode"), sel,
      h("div", { class: "small" }, MODE_HINTS[sel.value]), warn ? h("div", { class: "small bad" }, warn) : null));
    if (sel.value === "hold" && many) {
      const hs = h("select", {}, h("option", { value: "next" }, "Next sound (in the Order below)"),
        h("option", { value: "same" }, "Same sound again"));
      hs.value = b.hold_same ? "same" : "next";
      hs.onchange = () => set((x) => { if (hs.value === "same") x.hold_same = true; else delete x.hold_same; });
      ed.append(h("div", { class: "field" }, h("label", {}, "While held, at the end of a sound"), hs,
        h("div", { class: "small" }, "It keeps playing until you let go.")));
    }
    if (HOLD_LOOP_MODES.includes(sel.value)) {
      // add-on: left out (effects on, music off) unless it differs
      const hl = h("input", { type: "checkbox", checked: typeof b.hold_loop === "boolean" ? b.hold_loop : holdLoopDefault(b) });
      hl.onchange = () => set((x) => { x.hold_loop = hl.checked; });
      ed.append(h("div", { class: "field" }, h("label", {}, hl, " Add hold to loop"),
        h("div", { class: "small" }, (sel.value === "playlist" ? "Hold the button: the whole playlist keeps going round" : "Hold the button: it keeps repeating")
          + " until you tap it again.")));
    }
    if (many) {
      const def = build.options.shuffle !== false ? "random" : "sequence";
      const o = h("select", {}, h("option", { value: "random" }, "Random (never the same one twice running)"),
        h("option", { value: "sequence" }, "In order (top to bottom)"));
      o.value = b.order || def;
      o.onchange = () => set((x) => { x.order = o.value; });
      ed.append(h("div", { class: "field" }, h("label", {}, "Order of its sounds"), o,
        h("div", { class: "small" }, "Which sound plays next, each press and in a playlist.")));
    }
  }
  if (SOUND_TYPES.includes(b.type)) {
    // per-button fade in and fade out: each left out (follows Options) unless it differs
    const def = build.options.fades !== false;
    const inDef = b.type === "music" && def;
    const old = typeof b.fade === "boolean" ? b.fade : null; // older builds: one setting for both
    const curIn = typeof b.fade_in === "boolean" ? b.fade_in : (b.type === "music" && old != null ? old : inDef);
    const curOut = typeof b.fade_out === "boolean" ? b.fade_out : (old != null ? old : def);
    const ci = h("input", { type: "checkbox", checked: curIn });
    const co = h("input", { type: "checkbox", checked: curOut });
    const save = () => set((x) => {
      delete x.fade;
      if (ci.checked === inDef) delete x.fade_in; else x.fade_in = ci.checked;
      if (co.checked === def) delete x.fade_out; else x.fade_out = co.checked;
    });
    ci.onchange = save; co.onchange = save;
    ed.append(h("div", { class: "field" }, h("label", {}, ci, " Fade in"), " ", h("label", {}, co, " Fade out"),
      h("div", { class: "small" }, "Fade in: starts quiet and rises. Fade out: fades away when stopped or replaced. "
        + "Untick both to start and stop instantly. "
        + `Usual: ${b.type === "music" ? (def ? "music fades in and out" : "no fades (Fades option is off)") : (def ? "effects start at once and fade out" : "no fades (Fades option is off)")}.`)));
  }
  if (SOUND_TYPES.includes(b.type)) {
    b.sounds = b.sounds || [];
    const box = h("div", { class: "sounds" });
    b.sounds.forEach((s, i) => box.append(h("div", { class: "snd" },
      h("span", { class: "nm", title: s.name }, s.name), h("span", { class: "small" }, secs(s.duration)),
      h("button", { onclick: () => previewSound(s.src) }, "▶"),
      h("button", { onclick: () => set((x) => x.sounds.splice(i, 1)) }, "✕"))));
    ed.append(h("div", { class: "field" }, h("label", {}, "Sounds"), box,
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
      mode.onchange = () => set(() => { s.mode = mode.value; });
      const row = h("div", { class: "snd" }, h("span", { class: "nm", title: s.name }, s.name), h("span", { class: "small" }, "vol"), vol, mode);
      if (s.mode === "random") {
        // wait between plays: blank = 20-60 s, "5" = every 5 s, "1-3" = every 1 to 3 s
        const has = s.min != null || s.max != null;
        const wait = h("input", { type: "text", inputmode: "numeric", placeholder: "20-60", style: "width:64px",
          title: "Seconds between plays. Blank: 20-60. 5: every 5 s. 1-3: every 1 to 3 s.",
          value: !has ? "" : s.min === s.max ? String(s.min) : (s.min ?? 20) + "-" + (s.max ?? 60) });
        wait.onchange = () => {
          const t = wait.value.trim(), m = t.match(/^(\d+)\s*(?:-\s*(\d+))?$/);
          wait.classList.remove("bad");
          if (!t) { delete s.min; delete s.max; }
          else if (!m || parseInt(m[1], 10) < 1) { wait.classList.add("bad"); return; }
          else { const a = parseInt(m[1], 10), z = m[2] ? parseInt(m[2], 10) : a; s.min = Math.min(a, z); s.max = Math.max(a, z); }
          markDirty();
        };
        row.append(h("span", { class: "small" }, "every"), wait, h("span", { class: "small" }, "s"));
      }
      row.append(h("button", { onclick: () => previewSound(s.src) }, "▶"), h("button", { onclick: () => set(() => b.scene.splice(i, 1)) }, "✕"));
      box.append(row);
    });
    const steady = b.scene.filter((s) => s.mode !== "random").length;
    ed.append(h("div", { class: "field" }, h("label", {}, `Scene sounds: up to ${voices} sounds play at once. Add as many "random" ones as you like. Random sounds with the same wait work like one button pressed again and again: when the wait is up, one of them plays (all in turn, random order, never the same twice in a row). Different waits = separate groups.`), box,
      steady > voices ? h("div", { class: "warn small" }, `Only ${voices} of the ${steady} loop/once sounds will play.`) : null,
      h("button", { class: "primary", onclick: () => pickSound((picked) => set((x) => { x.scene = (x.scene || []).concat(picked.map((p) => ({ ...p, volume: 100, mode: "loop" }))); })) }, "+ Add sound")));
  }
  const notes = {
    stop: "Fades out everything (music, effects, scene).", volup: "The last sound you pressed gets louder. The board remembers it, even after power off.", voldown: "The last sound you pressed gets quieter. The board remembers it, even after power off.",
    duck: "While held, everything drops to the talk level so you can speak.", bank: "Switches to the next bank. Put one on every bank (Copy to all banks).",
  };
  if (notes[b.type]) ed.append(h("p", { class: "hint" }, notes[b.type]));
  ed.append(h("button", { class: "primary", style: "margin-top:12px", onclick: closeEditor }, "💾 Save"));
}

let previewEl = null;
function previewSound(src) {
  FoPlayer.stop(); // one sound at a time in the picker
  if (previewEl) previewEl.pause();
  previewEl = new Audio("/api/audio?src=" + encodeURIComponent(src) + (cpChoice().stereo ? "&stereo=1" : ""));
  previewEl.play().catch((e) => alert("Can't play: " + e.message));
}

// ------------------------------------------------------------------ sound picker
let pickCallback = null;
let pickSession = 0; // counts picker openings, so a slow online save never lands on a different button
function pickSound(cb) {
  pickCallback = cb;
  pickSession++;
  $("#picker").classList.remove("hidden");
  $("#uploadMsg").innerHTML = "";
  showPTab("upload");
}
function closePicker() { FoPlayer.stop(); $("#picker").classList.add("hidden"); pickCallback = null; }
function picked(items) { const cb = pickCallback; closePicker(); if (cb && items.length) cb(items); }
$("#pickClose").onclick = closePicker;
$$(".pickertabs button").forEach((b) => (b.onclick = () => showPTab(b.dataset.ptab)));
function showPTab(name) {
  $$(".pickertabs button").forEach((b) => b.classList.toggle("on", b.dataset.ptab === name));
  $$(".ptab").forEach((t) => t.classList.toggle("hidden", t.id !== "ptab-" + name));
  if (name === "library") renderLibrary();
  if (name === "folder") renderFolder(null, "");
  if (name === "online") {
    if (!pickerFind) pickerFind = FindOnline($("#ptab-online"), { useHere: true });
    pickerFind.open();
  } else FoPlayer.stop();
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

// ------------------------------------------------------------------ find sounds online
// One component, FindOnline(container, {useHere}), used by the picker's "Find online" tab
// (useHere: true, can put the saved sound on the button) and by the "Find sounds" screen.
const FO_SOURCES = [["tta", "Tabletop Audio"], ["freesound", "Freesound"], ["archive", "Internet Archive"],
  ["youtube", "YouTube"], ["soundcloud", "SoundCloud"]];
const FO_NAME = Object.fromEntries(FO_SOURCES);
const FO_KEY = Object.fromEntries(FO_SOURCES.map(([k, n]) => [n, k])); // "YouTube" -> "youtube"
const FO_PAGE = 20;
const FO_POLL_MS = 700;
const FO_YT_ID = /^[A-Za-z0-9_-]{11}$/;
const FO_INSTANCES = [];
let foSettings = null; // {freesound_key_set, ytdlp_version}
const foInfo = new Map(); // "youtube|id" -> info promise
// like secs(), but long YouTube mixes read 1:02:11 instead of 62:11
const foTime = (d) => (d != null && d >= 3600 ? Math.floor(d / 3600) + ":" + String(Math.floor(d % 3600 / 60)).padStart(2, "0") + ":" + String(Math.floor(d % 60)).padStart(2, "0") : secs(d));
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
function foStore(key, fallback) {
  try { const v = JSON.parse(localStorage.getItem(key)); return v == null ? fallback : v; } catch (e) { return fallback; }
}
function foSrcPref() {
  const v = foStore("foSources", null);
  return Array.isArray(v) ? v : FO_SOURCES.map(([k]) => k);
}
function foKeep(key, value) { try { localStorage.setItem(key, JSON.stringify(value)); } catch (e) { /* private mode */ } }
async function foLoadSettings(force) {
  if (!foSettings || force) foSettings = await api("/api/online/settings");
  return foSettings;
}
function foSampleUrl(r) {
  return "/api/online/sample-audio?source=" + encodeURIComponent(FO_KEY[r.source] || "") + "&id=" + encodeURIComponent(r.id);
}

// One sample player for the whole page: pressing another ▶, closing the picker or changing tab stops the last one.
const FoPlayer = (() => {
  const audio = new Audio();
  audio.preload = "none";
  let cur = null; // {key, btn, box, url}
  function say(text, cls) {
    if (!cur) return;
    cur.box.innerHTML = "";
    if (text) cur.box.append(h("span", { class: cls || "small" }, text));
  }
  function stop() {
    if (audio.getAttribute("src")) { audio.pause(); audio.removeAttribute("src"); audio.load(); } // load() ends a server sample
    if (!cur) return;
    cur.btn.textContent = "▶";
    cur.btn.classList.remove("on");
    cur.box.remove();
    cur = null;
  }
  async function explain(c) {
    // the audio element can't read the server's {"error": ...}; ask once so Ed sees the real reason.
    // Only once per sample: play() rejecting and the error event both land here, and each fetch reruns yt-dlp.
    if (c.explained) return;
    c.explained = true;
    let text = "This sample could not be played. You can still try Save.";
    if (c.url.startsWith("/api/")) {
      const ctl = new AbortController();
      try {
        const res = await fetch(c.url, { signal: ctl.signal });
        if (!res.ok) { try { const j = await res.json(); if (j.error) text = j.error; } catch (e) { /* not json */ } }
      } catch (e) { /* network */ }
      ctl.abort();
    }
    if (cur === c) say(text, "bad");
  }
  function playUrl(c, url) {
    c.url = url;
    audio.src = url;
    audio.play().catch((e) => {
      if (cur !== c) return;
      if (e && e.name === "NotAllowedError") {
        // phones only start sound from a tap; this happens when the sound had to wait for a check first
        cur.box.innerHTML = "";
        cur.box.append(h("button", { class: "primary", onclick: () => { audio.play().then(() => say("")).catch(() => explain(c)); } }, "▶ Tap to play"));
      } else if (e && e.name !== "AbortError") explain(c);
    });
  }
  audio.addEventListener("playing", () => { if (cur) say(""); });
  audio.addEventListener("ended", stop);
  audio.addEventListener("error", () => { if (cur && audio.getAttribute("src")) explain(cur); });

  // stop only if the playing sample's ▶ is inside el (an Archive item being closed)
  function stopWithin(el) { if (cur && el.contains(cur.btn)) stop(); }

  // r: a result; btn: its ▶ button; after: the element the player box goes under;
  // onInfo(info): called when a YouTube lookup tells the license
  function toggle(r, btn, after, onInfo) {
    const key = r.source + "|" + r.id;
    if (cur && cur.key === key) { stop(); return; }
    stop();
    if (typeof previewEl !== "undefined" && previewEl) previewEl.pause(); // the picker's own ▶: one sound at a time
    const c = { key, btn, box: h("div", { class: "fo-play" }), url: "" };
    cur = c;
    btn.textContent = "⏹";
    btn.classList.add("on");
    after.after(c.box);
    if (r.sample_kind === "audio" && r.sample_url) {
      say("Loading the sample…");
      playUrl(c, r.sample_url);
    } else if (r.sample_kind === "youtube" && FO_YT_ID.test(r.id)) {
      c.box.append(h("iframe", { class: "fo-yt", src: "https://www.youtube-nocookie.com/embed/" + r.id + "?autoplay=1",
        allow: "autoplay; encrypted-media", allowfullscreen: true, title: "YouTube sample" }));
      const ik = "youtube|" + r.id;
      if (!foInfo.has(ik)) foInfo.set(ik, api("/api/online/info?source=youtube&id=" + encodeURIComponent(r.id)).catch((e) => { foInfo.delete(ik); throw e; }));
      foInfo.get(ik).then((info) => {
        if (info && onInfo) onInfo(info);
        if (cur !== c || !info || info.embeddable !== false) return;
        say("This video can't play inside other pages, so the server is making the sample (a few seconds)…");
        playUrl(c, foSampleUrl(r));
      }).catch(() => { /* keep the embed; it shows its own message */ });
    } else if (r.sample_kind === "server") {
      say("Getting the sample from " + r.source + " (a few seconds)…");
      playUrl(c, foSampleUrl(r));
    } else {
      say("No sample for this one.", "bad");
    }
  }
  return { toggle, stop, stopWithin };
})();

function FindOnline(container, opts = {}) {
  const useHere = !!opts.useHere;
  let token = 0; // newest search; older answers are ignored
  let folders = null; // {settings, types}
  let groups = {};
  let last = null; // {q, free}

  // --- search bar
  const qIn = h("input", { type: "search", class: "fo-q", placeholder: "e.g. tavern, rain, dragon roar", enterkeyhint: "search", autocomplete: "off" });
  const goBtn = h("button", { class: "primary" }, "🔎 Search");
  qIn.addEventListener("keydown", (e) => { if (e.key === "Enter") { e.preventDefault(); search(); } });
  goBtn.onclick = () => search();

  // --- sources and free switch
  const wantSrc = foSrcPref();
  const srcTicks = {};
  const srcRow = h("div", { class: "fo-srcs" });
  for (const [k, name] of FO_SOURCES) {
    const cb = h("input", { type: "checkbox", checked: wantSrc.includes(k) });
    cb.onchange = () => {
      const before = foSrcPref();
      foKeep("foSources", FO_SOURCES.map(([kk]) => kk).filter((kk) => srcTicks[kk].cb.disabled ? before.includes(kk) : srcTicks[kk].cb.checked));
    };
    const note = h("span", { class: "small" });
    const lab = h("label", { class: "fo-src" }, cb, " " + name, note);
    srcTicks[k] = { cb, lab, note };
    srcRow.append(lab);
  }
  const freeName = "foFree" + FO_INSTANCES.length;
  const isFree = !!foStore("foFree", false);
  const allRadio = h("input", { type: "radio", name: freeName, checked: !isFree });
  const freeRadio = h("input", { type: "radio", name: freeName, checked: isFree });
  allRadio.onchange = freeRadio.onchange = () => foKeep("foFree", freeRadio.checked);
  const freeRow = h("div", { class: "fo-free" },
    h("label", {}, allRadio, " Show all"), h("label", {}, freeRadio, " Only free", h("span", { class: "fo-long" }, " (CC0 / CC BY / CC BY-NC / Tabletop Audio)")),
    h("span", { class: "small" }, "YouTube and SoundCloud rarely list a license, so they mostly show under Show all."));

  // --- save: where to put it is asked on each Save (setting / type / folder)
  // --- browse Tabletop Audio: the whole collection, newest first, filtered by its tags
  const browseBtn = h("button", { class: "fo-browsebtn" }, "📚 Browse Tabletop Audio");
  const browseBox = h("div", { class: "fo-browse hidden" });
  const BROWSE_GROUPS = [["Setting", ["Fantasy", "Historical", "Horror", "Sci-Fi", "Modern", "Nature"]], ["Kind", ["nomusic", "light", "both", "music"]]];
  // Tabletop Audio tags most tracks both Ambience and Music, so the kinds come from the mix of tags
  const KIND_NAMES = { nomusic: "Ambience only", light: "Ambience + light music", both: "Ambience + music", music: "Music only" };
  const chipName = (group, t) => (group === "Kind" ? KIND_NAMES[t] : t);
  const browseSel = { Setting: "", Kind: "" };
  const browseChips = {};
  const browseStatus = h("div", { class: "small" });
  const browseList = h("div");
  const browseMore = h("button", { class: "hidden" }, "More");
  let browsePage = 1, browseToken = 0, browseBuilt = false;
  function buildBrowse() {
    browseBuilt = true;
    const rows = BROWSE_GROUPS.map(([group, tags]) => {
      const row = h("div", { class: "fo-chips" }, h("span", { class: "fo-chiplab" }, group));
      for (const t of ["", ...tags]) {
        const chip = h("button", { class: "fo-chip" + (t === "" ? " on" : "") }, t ? chipName(group, t) : "All");
        chip.onclick = () => {
          browseSel[group] = t;
          for (const c of row.querySelectorAll(".fo-chip")) c.classList.toggle("on", c === chip);
          loadBrowse(1);
        };
        browseChips[group + "/" + t] = chip;
        row.append(chip);
      }
      return row;
    });
    browseMore.onclick = () => loadBrowse(browsePage + 1);
    browseBox.append(h("div", { class: "fo-plab" }, "Tabletop Audio, newest first"), ...rows, browseStatus, browseList, browseMore);
  }
  async function loadBrowse(page) {
    const my = ++browseToken;
    const tags = browseSel.Setting ? [browseSel.Setting] : [];
    const kind = browseSel.Kind;
    browseMore.classList.add("hidden");
    browseStatus.className = "small"; browseStatus.textContent = "Loading…";
    // keep the old list on screen (faded) until the new one is here: no jump or flicker
    if (page === 1) browseList.classList.add("fo-loading");
    let d;
    try { d = await api("/api/online/tta-browse?tags=" + encodeURIComponent(tags.join(",")) + "&kind=" + kind + "&page=" + page); } catch (e) {
      if (my !== browseToken) return;
      browseList.classList.remove("fo-loading");
      browseStatus.className = "small bad"; browseStatus.textContent = e.message; return;
    }
    if (my !== browseToken) return;
    browsePage = page;
    for (const [key, chip] of Object.entries(browseChips)) {
      const [group, t] = key.split("/");
      const counts = group === "Kind" ? d.kinds : d.tags;
      if (t && counts && typeof counts[t] === "number") chip.textContent = chipName(group, t) + " (" + counts[t] + ")";
    }
    const rows = (d.results || []).flatMap((r) => resultRow(r, false));
    if (page === 1) { FoPlayer.stopWithin(browseList); browseList.replaceChildren(...rows); browseList.classList.remove("fo-loading"); }
    else browseList.append(...rows);
    const what = [...tags, kind ? KIND_NAMES[kind] : ""].filter(Boolean);
    browseStatus.textContent = d.total ? d.total + " track" + (d.total === 1 ? "" : "s") + (what.length ? " (" + what.join(" + ") + ")" : "") : "Nothing with those choices.";
    browseMore.classList.toggle("hidden", page * FO_PAGE >= (d.total || 0));
  }
  function showBrowse(on) {
    FoPlayer.stop();
    browseBox.classList.toggle("hidden", !on);
    results.classList.toggle("hidden", on);
    browseBtn.textContent = on ? "✖ Close browse" : "📚 Browse Tabletop Audio";
    if (on && !browseBuilt) { buildBrowse(); loadBrowse(1); }
  }
  browseBtn.onclick = () => showBrowse(browseBox.classList.contains("hidden"));

  const saveMsg = h("div", { class: "small" });
  const saveBar = h("div", { class: "fo-panel fo-savebar hidden" });
  const useTick = h("input", { type: "checkbox", checked: true });
  let openPanel = null;

  const msg = h("div", { class: "fo-msg" });
  const results = h("div", { class: "fo-results" });
  container.innerHTML = "";
  container.append(h("div", { class: "fo" },
    h("div", { class: "fo-bar" }, qIn, goBtn), h("div", { class: "fo-browserow" }, browseBtn), srcRow, freeRow, saveMsg, saveBar, msg, results, browseBox));

  function fillOptions(sel, values, want) {
    sel.innerHTML = "";
    for (const v of values) sel.append(h("option", { value: v }, v));
    if (values.includes(want)) sel.value = want;
  }
  const NEW_DIR = "\u0001new";
  // Setting / Type / Folder dropdowns. Folder lists the folders already there, plus "New folder…".
  function folderPicker(want, onChange) {
    const setS = h("select"), typeS = h("select"), subS = h("select");
    const newIn = h("input", { class: "fo-newdir hidden", placeholder: "new folder name", autocomplete: "off", maxlength: 80 });
    const showNew = () => newIn.classList.toggle("hidden", subS.value !== NEW_DIR);
    let ask = 0;
    async function loadSubs(wantSub) {
      const my = ++ask;
      let dirs = [];
      try {
        const d = await api("/api/folder?root=" + encodeURIComponent("Sound library") + "&path=" + encodeURIComponent(setS.value + "/" + typeS.value));
        dirs = (d.dirs || []).filter((n) => n && n[0] !== "_" && n[0] !== ".");
      } catch (e) { /* that type folder doesn't exist yet: no subfolders */ }
      if (my !== ask) return;
      subS.innerHTML = "";
      subS.append(h("option", { value: "" }, "(straight into " + typeS.value + ")"));
      for (const n of dirs) subS.append(h("option", { value: n }, n));
      subS.append(h("option", { value: NEW_DIR }, "➕ New folder…"));
      if (wantSub && dirs.includes(wantSub)) subS.value = wantSub;
      else if (wantSub) { subS.value = NEW_DIR; newIn.value = wantSub; }
      showNew();
    }
    const value = () => {
      const sub = subS.value === NEW_DIR ? newIn.value.trim() : subS.value;
      if (subS.value === NEW_DIR && !sub) return null;
      return { setting: setS.value, type: typeS.value, subfolder: sub };
    };
    function fill(w) {
      w = w && typeof w === "object" ? w : {};
      fillOptions(setS, folders.settings, w.setting);
      fillOptions(typeS, folders.types, w.type);
      loadSubs(w.setting === setS.value && w.type === typeS.value && typeof w.subfolder === "string" ? w.subfolder : "");
    }
    setS.onchange = typeS.onchange = () => { loadSubs(""); if (onChange) onChange(); };
    subS.onchange = () => { showNew(); if (subS.value === NEW_DIR) newIn.focus(); else if (onChange) onChange(); };
    newIn.onchange = () => { if (onChange) onChange(); };
    if (folders && folders.settings.length) fill(want);
    return { setS, typeS, subS, newIn, value, fill };
  }
  const fieldRows = (p) => [
    h("label", {}, h("span", {}, "Setting"), p.setS),
    h("label", {}, h("span", {}, "Type"), p.typeS),
    h("label", {}, h("span", {}, "Folder"), p.subS),
    p.newIn];

  // the Save to bar: where 💾 Save puts sounds
  let bar = null;
  async function loadFolders() {
    try { folders = await api("/api/library-folders"); } catch (e) { saveMsg.className = "small bad"; saveMsg.textContent = e.message; return; }
    const none = !folders.settings.length;
    saveMsg.className = none ? "small bad" : "small";
    saveMsg.textContent = none ? "No sound library found on the server, so sounds can't be saved yet." : "";
    saveBar.classList.toggle("hidden", none);
    if (none) return;
    if (!bar) {
      bar = folderPicker(foStore("foSaveTo", {}), () => { const v = bar.value(); if (v) foKeep("foSaveTo", v); });
      saveBar.append(...[h("div", { class: "fo-plab" }, "Save to"), ...fieldRows(bar),
        useHere ? h("label", { class: "fo-use" }, useTick, " also use it here") : null,
        h("div", { class: "small" }, "💾 Save puts a sound here. Save as… picks a place for just that sound.")].filter(Boolean));
    } else bar.fill(bar.value() || foStore("foSaveTo", {}));
  }

  // Save: into the Save to bar's folder
  function quickSave(r, btn, line) {
    const t = bar && bar.value();
    if (!t) { line.className = "fo-line small bad"; line.textContent = bar ? "Type a name for the new folder in Save to first." : "No sound library folder to save into yet."; return; }
    doSave(r, btn, line, t, useHere && useTick.checked);
  }
  // Save as…: a box under that one sound to pick its own place (doesn't change the Save to bar)
  function savePanel(r, btn, line) {
    if (openPanel) { openPanel.remove(); openPanel = null; }
    if (!folders || !folders.settings.length) {
      line.className = "fo-line small bad"; line.textContent = "No sound library folder to save into yet."; return;
    }
    const p = folderPicker((bar && bar.value()) || foStore("foSaveTo", {}));
    const use = h("input", { type: "checkbox", checked: useTick.checked });
    const go = h("button", { class: "primary" }, "💾 Save here");
    const cancel = h("button", {}, "Cancel");
    const panel = h("div", { class: "fo-panel" },
      h("div", { class: "fo-plab" }, "Save this one where?"), ...fieldRows(p),
      useHere ? h("label", { class: "fo-use" }, use, " also use it here") : null,
      h("div", { class: "fo-pbtns" }, go, cancel));
    const close = () => { panel.remove(); if (openPanel === panel) openPanel = null; };
    cancel.onclick = close;
    go.onclick = () => {
      const t = p.value();
      if (!t) { p.newIn.focus(); return; }
      close();
      doSave(r, btn, line, t, useHere && use.checked);
    };
    line.after(panel);
    openPanel = panel;
  }
  function refreshSources() {
    const keySet = !!(foSettings && foSettings.freesound_key_set);
    const fs = srcTicks.freesound;
    fs.cb.disabled = !keySet;
    if (!keySet) fs.cb.checked = false;
    else fs.cb.checked = foSrcPref().includes("freesound");
    fs.lab.classList.toggle("off", !keySet);
    fs.note.textContent = keySet ? "" : useHere ? " (add your free key on the Find sounds screen)" : " (add your free key below)";
  }

  // --- search
  function chosenSources() { return FO_SOURCES.map(([k]) => k).filter((k) => srcTicks[k].cb.checked && !srcTicks[k].cb.disabled); }
  async function search() {
    const q = qIn.value.trim();
    msg.className = "fo-msg";
    if (!q) { msg.textContent = "Type something to search for."; return; }
    const srcs = chosenSources();
    if (!srcs.length) { msg.textContent = "Tick at least one place to search."; return; }
    msg.textContent = "";
    if (!browseBox.classList.contains("hidden")) showBrowse(false);
    FoPlayer.stop();
    last = { q, free: freeRadio.checked };
    const my = ++token;
    groups = {};
    results.innerHTML = "";
    for (const k of srcs) {
      const status = h("div", { class: "small" }, "Searching…");
      const list = h("div", { class: "fo-list" });
      const more = h("button", { class: "fo-more hidden" }, "More results");
      const g = { list, status, more, page: 1 };
      more.onclick = () => fetchPage([k], g.page + 1, my);
      groups[k] = g;
      results.append(h("div", { class: "fo-group" }, h("h4", {}, FO_NAME[k]), status, list, more));
    }
    await fetchPage(srcs, 1, my);
  }
  async function fetchPage(srcs, page, my) {
    const { q, free } = last;
    for (const k of srcs) { groups[k].more.classList.add("hidden"); if (page > 1) { groups[k].status.className = "small"; groups[k].status.textContent = "Loading more…"; } }
    let r;
    try {
      r = await api(`/api/online/search?q=${encodeURIComponent(q)}&sources=${srcs.join(",")}&free=${free ? 1 : 0}&page=${page}`);
    } catch (e) {
      if (my !== token) return;
      for (const k of srcs) { groups[k].status.className = "small bad"; groups[k].status.textContent = e.message; if (page > 1) groups[k].more.classList.remove("hidden"); }
      return;
    }
    if (my !== token) return;
    for (const k of srcs) {
      const g = groups[k];
      const errText = (r.errors || {})[k];
      const list = (r.results || {})[k] || [];
      g.status.className = "small" + (errText ? " bad" : "");
      if (errText) { g.status.textContent = errText; if (page > 1) g.more.classList.remove("hidden"); continue; }
      g.page = page;
      if (!list.length) {
        g.status.textContent = page > 1 ? "No more results." : free && (k === "youtube" || k === "soundcloud")
          ? "Nothing that lists a free license. Try Show all." : "Nothing found.";
      } else g.status.textContent = "";
      for (const res of list) g.list.append(...resultRow(res, false));
      const maybeMore = list.length >= FO_PAGE || (free && (k === "youtube" || k === "soundcloud") && list.length > 0);
      g.more.classList.toggle("hidden", !maybeMore);
    }
  }

  // --- one result: [▶] title / meta [💾 Save], with a status line under it
  function resultRow(r, sub) {
    const lic = h("span");
    const showLic = () => {
      lic.className = "fo-lic" + (r.free ? " free" : "");
      lic.textContent = !r.license || r.license === "unknown" ? "unknown license, check before sharing" : r.license;
    };
    showLic();
    const meta = h("div", { class: "fo-meta" },
      h("span", {}, r.source || ""), h("span", {}, foTime(r.duration)),
      lic,
      r.creator ? h("span", {}, "by " + r.creator) : null);
    const title = h("div", { class: "fo-title" }, h("div", { class: "fo-name" }, r.title || "Untitled"), meta);
    const line = h("div", { class: "fo-line small" });
    const row = h("div", { class: "fo-row" + (sub ? " fo-sub" : "") });
    if (r.item) {
      // an Internet Archive item: open it to see the sounds inside
      const files = h("div", { class: "fo-files hidden" });
      const openBtn = h("button", { class: "fo-open" }, "📂 Files");
      const firstPlay = h("button", { class: "fo-playbtn", title: "Play the first sound in it" }, "▶");
      let loaded = null; // list of [file, its ▶ button, its status line]
      const loadFiles = async () => {
        if (loaded) return loaded;
        line.className = "fo-line small"; line.textContent = "Opening…";
        try {
          const list = await api("/api/online/archive-files?id=" + encodeURIComponent(r.id) + "&q=" + encodeURIComponent((last && last.q) || ""));
          loaded = [];
          line.textContent = list.length ? "" : "No sound files in this item.";
          for (const f of list) {
            const parts = resultRow(f, true);
            files.append(...parts);
            loaded.push([f, parts[0].querySelector(".fo-playbtn"), parts[1]]);
          }
        } catch (e) { line.className = "fo-line small bad"; line.textContent = e.message; }
        return loaded;
      };
      const showFiles = (show) => {
        files.classList.toggle("hidden", !show);
        openBtn.textContent = show ? "📂 Close" : "📂 Files";
        if (!show) FoPlayer.stopWithin(files);
      };
      openBtn.onclick = async () => {
        const show = files.classList.contains("hidden");
        showFiles(show);
        if (show) await loadFiles();
      };
      // ▶ on the item: open it and play its first sound (the same as that file's own ▶)
      firstPlay.onclick = async () => {
        showFiles(true);
        const list = await loadFiles();
        if (list && list.length && list[0][1]) list[0][1].click();
      };
      row.append(firstPlay, title, openBtn);
      return [row, line, files];
    }
    const playBtn = h("button", { class: "fo-playbtn", title: "Play a sample" }, "▶");
    // a YouTube lookup on ▶ tells the real license: show it, and send it with Save for the credits line
    const onInfo = (info) => {
      if (typeof info.license === "string" && info.license) r.license = info.license;
      if (typeof info.free === "boolean") r.free = info.free;
      showLic();
    };
    playBtn.onclick = () => FoPlayer.toggle(r, playBtn, line, onInfo);
    const saveBtn = h("button", { class: "primary fo-savebtn" }, "💾 Save");
    const asBtn = h("button", { class: "fo-asbtn" }, "Save as…");
    saveBtn.onclick = () => quickSave(r, saveBtn, line);
    asBtn.onclick = () => savePanel(r, saveBtn, line);
    row.append(playBtn, title, h("div", { class: "fo-savebtns" }, saveBtn, asBtn));
    return [row, line];
  }

  // --- save: start a job, then poll it
  async function doSave(r, btn, line, target, wantUse) {
    const show = (text, cls) => { line.className = "fo-line small " + (cls || ""); line.textContent = text; };
    const session = pickSession;
    btn.disabled = true;
    show("Saving…");
    let job;
    try {
      job = (await jpost("/api/online/save", { result: r, setting: target.setting, type: target.type, subfolder: target.subfolder })).job;
    } catch (e) { show(e.message, "bad"); btn.disabled = false; return; }
    let misses = 0;
    for (;;) {
      await sleep(FO_POLL_MS);
      let j;
      try { j = await api("/api/online/job/" + encodeURIComponent(job)); misses = 0; } catch (e) {
        if (++misses < 4) continue;
        show(e.message, "bad"); btn.disabled = false; return;
      }
      if (j.state === "waiting" || j.state === "running") {
        show((j.message || "Saving…") + (j.state === "running" && j.percent ? " " + j.percent + "%" : ""));
        continue;
      }
      if (j.state === "error") { show(j.message || "The save did not work.", "bad"); btn.disabled = false; return; }
      // done
      btn.textContent = "💾 Saved";
      const s = j.saved;
      const usable = useHere && s && session === pickSession && !$("#picker").classList.contains("hidden");
      const item = s ? [{ src: s.src, name: s.name, duration: s.duration }] : [];
      if (j.existing) {
        line.className = "fo-line small ok";
        line.innerHTML = "";
        line.append("Already in your library" + (s && s.path ? ": " + s.path : "") + " ");
        if (usable) line.append(h("button", { class: "primary", onclick: () => picked(item) }, "Use it"));
        return;
      }
      show(j.message || "Saved.", "ok");
      if (usable && wantUse) picked(item);
      return;
    }
  }

  async function open() {
    try { await foLoadSettings(); } catch (e) { /* Freesound stays greyed */ }
    refreshSources();
    loadFolders();
  }
  const inst = { open, refreshSources };
  FO_INSTANCES.push(inst);
  return inst;
}

let pickerFind = null;
let screenFind = null;
function renderFind() {
  if (!screenFind) screenFind = FindOnline($("#findBox"), { useHere: false });
  screenFind.open();
  renderFindSources();
}

// the Sources box on the Find sounds screen: Freesound key and the YouTube tool
async function renderFindSources(replacing) {
  const box = $("#findSources");
  let s;
  try { s = await foLoadSettings(true); } catch (e) { box.innerHTML = ""; box.append(h("p", { class: "bad" }, e.message)); return; }
  FO_INSTANCES.forEach((i) => i.refreshSources());
  box.innerHTML = "";
  const fsMsg = h("div", { class: "small" });
  const putKey = async (key) => {
    fsMsg.className = "small"; fsMsg.textContent = "Saving…";
    try { foSettings = await jpost("/api/online/settings", { freesound_key: key }, "PUT"); renderFindSources(); } catch (e) { fsMsg.className = "small bad"; fsMsg.textContent = e.message; }
  };
  const fs = h("div", { class: "fo-setting" }, h("div", { class: "fo-lab" }, "Freesound key"));
  if (s.freesound_key_set && !replacing) {
    fs.append(h("div", { class: "fo-keyrow" }, h("span", { class: "fo-dots" }, "••••••••"),
      h("button", { onclick: () => renderFindSources(true) }, "Replace"),
      h("button", { class: "danger", onclick: () => { if (confirm("Remove the Freesound key? Freesound searches stop until you add one again.")) putKey(null); } }, "Remove")));
  } else {
    const keyIn = h("input", { type: "password", class: "fo-keyin", placeholder: "paste your Freesound key", autocomplete: "off" });
    fs.append(h("div", { class: "fo-keyrow" }, keyIn,
      h("button", { class: "primary", onclick: () => { const k = keyIn.value.trim(); if (k) putKey(k); else { fsMsg.className = "small bad"; fsMsg.textContent = "Paste the key first."; } } }, "Save key"),
      replacing ? h("button", { onclick: () => renderFindSources() }, "Cancel") : null),
      h("p", { class: "hint" }, "Freesound needs a free key: make a free account on freesound.org, then ask for a key at freesound.org/apiv2/apply (any name and description). The key stays on hal9000 and is never shown again."));
  }
  fs.append(fsMsg);
  const ytMsg = h("div", { class: "small" });
  const ytBtn = h("button", {}, "Update YouTube tool");
  ytBtn.onclick = async () => {
    ytBtn.disabled = true; ytMsg.className = "small"; ytMsg.textContent = "Updating… this can take a minute.";
    try { const r = await jpost("/api/online/update-ytdlp", {}); foSettings = { ...foSettings, ytdlp_version: r.version }; ytVer.textContent = r.version; ytMsg.className = "small ok"; ytMsg.textContent = "Updated."; } catch (e) { ytMsg.className = "small bad"; ytMsg.textContent = e.message; }
    ytBtn.disabled = false;
  };
  const ytVer = h("b", {}, s.ytdlp_version || "the one built into the app");
  const yt = h("div", { class: "fo-setting" }, h("div", { class: "fo-lab" }, "YouTube tool (yt-dlp)"),
    h("div", { class: "fo-keyrow" }, h("span", {}, "Version: ", ytVer), ytBtn), ytMsg,
    h("p", { class: "hint" }, "YouTube and SoundCloud change often. If their searches or saves stop working, press Update."));
  box.append(fs, yt);
}

// ------------------------------------------------------------------ 3. options
// options shown in their own sections (the rest go under "Other features")
const PLAY_OPTS = ["fades"], LIGHT_OPTS = ["welcome_show", "idle_show", "pulse", "idle_dim"];
function playMode() { return build.options.play_mode === "classic" ? "classic" : "layer"; }
function showEffects() {
  const all = SPEC.show_effects.map((e) => e.key), chosen = build.options.show_effects;
  return Array.isArray(chosen) ? all.filter((k) => chosen.includes(k)) : all;
}
function optSwitch(key) {
  const o = SPEC.options.find((x) => x.key === key);
  const c = h("input", { type: "checkbox", checked: build.options[o.key] ?? o.default });
  c.onchange = () => { build.options[o.key] = c.checked; markDirty(); };
  return h("label", { class: "opt" }, c, h("div", {}, h("div", { class: "t" }, o.label), h("div", { class: "h" }, o.help)));
}
function settingInput(s) {
  const inp = h("input", { type: "number", min: s.min, max: s.max, step: s.step, value: build.settings[s.key] ?? s.default });
  inp.onchange = () => {
    let v = parseFloat(inp.value);
    if (isNaN(v)) v = s.default;
    v = Math.max(s.min, Math.min(s.max, v));
    if (s.step >= 1) v = Math.round(v);
    inp.value = v; build.settings[s.key] = v; markDirty();
  };
  return h("div", { class: "setting" }, h("label", {}, s.label), inp, h("div", { class: "h" }, s.help + ` (default ${s.default})`));
}
function renderOptions() {
  // How sounds play: the play mode choice and the default for fades
  const pl = $("#optPlay");
  pl.innerHTML = "";
  for (const ch of SPEC.choices) {
    const now = build.options[ch.key] ?? ch.default;
    pl.append(h("div", { class: "h small" }, ch.help));
    for (const v of ch.values) {
      const r = h("input", { type: "radio", name: "opt-" + ch.key, value: v.key, checked: now === v.key });
      r.onchange = () => { if (r.checked) { build.options[ch.key] = v.key; markDirty(); } };
      pl.append(h("label", { class: "opt" }, r, h("div", {}, h("div", { class: "t" }, v.label.split(":")[0]), h("div", { class: "h" }, v.label.split(":").slice(1).join(":").trim()))));
    }
  }
  PLAY_OPTS.forEach((k) => pl.append(optSwitch(k)));
  pl.append(h("p", { class: "hint" }, "Each music button has its own \"Fade in / out\" tick box and each effect a \"Fade out when stopped\" box (Studio, Edit). They start out matching Fades here."));
  // Lights: welcome and idle shows, which effects they use, pulse and dimming
  const li = $("#optLights");
  li.innerHTML = "";
  li.append(optSwitch("welcome_show"), optSwitch("idle_show"));
  li.append(settingInput(SPEC.settings.find((x) => x.key === "idle_minutes")));
  const fx = h("div", { class: "swatches" });
  const chosen = showEffects();
  for (const e of SPEC.show_effects) {
    const c = h("input", { type: "checkbox", checked: chosen.includes(e.key) });
    c.onchange = () => {
      const now = showEffects().filter((k) => k !== e.key);
      if (c.checked) now.push(e.key);
      build.options.show_effects = SPEC.show_effects.map((x) => x.key).filter((k) => now.includes(k));
      markDirty(); renderOptions();
    };
    fx.append(h("label", { class: "small", style: "margin-right:10px" }, c, " " + e.label));
  }
  li.append(h("div", { class: "field" }, h("label", {}, "Light show effects (about 8 seconds each, in this order)"), fx,
    chosen.length ? null : h("div", { class: "warn small" }, "None ticked: the board uses Swirl."),
    h("button", { onclick: () => { showTab("sim"); Sim.previewShow(); } }, "✨ Preview light show")));
  li.append(optSwitch("pulse"), optSwitch("idle_dim"));
  li.append(h("p", { class: "hint" }, "When the idle light show is on, it replaces dimming."));
  const sw = $("#optSwitches");
  sw.innerHTML = "";
  for (const o of SPEC.options) {
    if (PLAY_OPTS.includes(o.key) || LIGHT_OPTS.includes(o.key)) continue;
    sw.append(optSwitch(o.key));
  }
  const st = $("#optSettings");
  st.innerHTML = "";
  for (const s of SPEC.settings) {
    if (s.key === "idle_minutes") continue; // under Lights
    st.append(settingInput(s));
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
  const brSel = h("select", {}, ...SPEC.bitrates.map((r) => h("option", { value: r.key, selected: r.key === kbps() }, r.label)));
  brSel.onchange = () => { build.export.bitrate = parseInt(brSel.value, 10); markDirty(); $("#boardMeter").innerHTML = $("#exportMeter").innerHTML = meterHTML(estBytes(), "Estimated size"); };
  ex.append(h("div", { class: "field" }, h("label", {}, "Sound quality"), brSel,
    h("div", { class: "hint" }, "Lower uses less of the board's 8 MB. At the board's 22 kHz, 64 kbps still sounds clear.")));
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
  const queued = new Map(); // layer mode: voice -> [key, slot] waiting for the oldest to fade out
  let lastBusy = 0, show = null, welcomeNode = null; // show: {kind: "welcome"|"idle", began, sound, effects}
  // what the page can see about sound problems, shown under the grid
  const diag = { failed: [], tap: "", result: "" };
  function preload() {
    banks().forEach((bk) => Object.values(bk.buttons).forEach((b) => { if (!b) return; filesOf(b).forEach((s) => load(s)); (b.scene || []).forEach((s) => s.src && load(s.src)); }));
  }
  const opt = (k) => build.options[k] !== false;
  const S = (k) => {
    let v = build.settings[k];
    if (k === "duck_share" && !opt("music_dip")) return 1;
    return v;
  };
  const layer = () => playMode() === "layer";
  const buttonFades = (b) => (typeof b.fade === "boolean" ? b.fade : opt("fades"));
  const buttonFadeIn = (b, usual) => (typeof b.fade_in === "boolean" ? b.fade_in : usual && buttonFades(b));
  const buttonFadeOut = (b) => (typeof b.fade_out === "boolean" ? b.fade_out : buttonFades(b));
  const holdLoopOne = (b) => !!b.hold_same || (b.sounds || []).length < 2;
  const buttonHoldLoops = (b) => (typeof b.hold_loop === "boolean" ? b.hold_loop : b.type === "effect");
  const buttonRestarts = (b) => (typeof b.restart === "boolean" ? b.restart : b.type === "effect");
  const buttonPlaylist = (b) => filesOf(b).length > 1 && (b.play ? b.play === "playlist" : b.type === "music" && !b.loop);
  const banks = () => (opt("banks") ? build.banks : build.banks.slice(0, 1));
  // like code.py's apply_mode at boot: a button's mode sets play / restart / hold, so a
  // button saved with only "mode" (SoundPad builds) plays the same here as on the board
  const withMode = (b) => {
    if (!b.mode || !MODES[b.mode] || !["music", "effect"].includes(b.type)) return b;
    const x = { ...b };
    for (const [k, v] of Object.entries(MODES[b.mode])) { if (v == null) delete x[k]; else x[k] = v; }
    if (b.mode === "loop" || b.mode === "hold") x.hold_loop = false;
    return x;
  };
  const B = (slot) => { const b = (banks()[slot[0]] || {}).buttons?.[String(slot[1])]; return b && b.type ? withMode(b) : null; };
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
    lastPress = performance.now() / 1000; // the idle timer starts when Play opens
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
  // keepSounds: the Reset (power) button keeps loaded sounds, like files staying on the board
  // Vol + / Vol -: the last sound pressed gets louder or quieter (the board remembers it)
  const setLevels = new Map(); let lastSound = null;
  function soundLevel(slot, b) {
    const set = setLevels.get(slot.join(":"));
    if (set != null) return set;
    return b.volume != null ? b.volume / 100 : b.type === "music" ? build.settings.music_level : build.settings.effect_level;
  }
  function changeLevel(up) {
    const b = lastSound && B(lastSound);
    if (!b) { diag.result = "press a sound first"; return; }
    const step = build.settings.master_step * (up ? 1 : -1);
    const lv = Math.min(1, Math.max(0.05, Math.round((soundLevel(lastSound, b) + step) * 100) / 100));
    setLevels.set(lastSound.join(":"), lv);
    for (const vo of voices) if (vo.node && !vo.fading && same(vo.slot, lastSound)) vo.want = lv;
    diag.result = "button " + (lastSound[1] + 1) + " volume " + Math.round(lv * 100) + "%";
  }
  function reset(keepSounds = false) {
    stopAll(true);
    endShow();
    cur = 0; pending = null; sceneOn = null; extras = []; lastFile.clear();
    master = build ? build.settings.master_start : 0.8;
    setLevels.clear(); lastSound = null;
    lastPress = performance.now() / 1000;
    if (!keepSounds) buffers.clear();
  }
  function setupVoices() {
    const n = 1 + Math.max(1, Math.min(3, build.settings.effect_voices || 2));
    if (voices.length === n) return;
    stopAll(true);
    VOICES = n; EFFECTS = [...Array(n - 1).keys()].map((i) => i + 1);
    voices = [...Array(n)].map(() => ({ node: null, gain: null, slot: null, loop: false, now: 0, want: 0, fading: false, fast: false, ended: false, noFade: false }));
  }
  function pickFile(slot) {
    const files = filesOf(B(slot)); const key = slot.join(":"); const last = lastFile.get(key);
    let p;
    const order = B(slot).order;
    if (!(order ? order === "random" : opt("shuffle"))) p = files.includes(last) ? files[(files.indexOf(last) + 1) % files.length] : files[0];
    else { const c = files.filter((f) => f !== last); const ch = c.length ? c : files; p = ch[Math.floor(Math.random() * ch.length)]; }
    lastFile.set(key, p);
    return p;
  }
  function start(v, slot, { loop = null, src = null, level = null, fadeIn = false, fade = null } = {}) {
    const b = B(slot);
    if (fade == null) { fadeIn = buttonFadeIn(b, fadeIn); fade = buttonFadeOut(b); }
    else if (!fade) fadeIn = false;
    if (!src) src = pickFile(slot);
    if (loop == null) loop = b.play ? b.play === "loop" : !!b.loop;
    if (level == null) level = soundLevel(slot, b);
    const buf = buffers.get(src);
    if (!buf || buf instanceof Promise) { diag.result = buf === null ? "sound failed to load" : "sound still loading"; load(src); return false; }
    stopVoice(v, false);
    const vo = voices[v];
    vo.node = ctx.createBufferSource(); vo.node.buffer = buf; vo.node.loop = loop;
    vo.gain = ctx.createGain(); vo.node.connect(vo.gain).connect(masterNode);
    vo.now = fadeIn ? 0 : level; vo.want = level; vo.loop = loop; vo.slot = slot; vo.src = src; vo.fading = false; vo.fast = false; vo.ended = false; vo.noFade = !fade; vo.rising = fadeIn;
    vo.gain.gain.value = vo.now * master * talk;
    const me = vo.node; me.onended = () => { if (vo.node === me) vo.ended = true; };
    vo.node.start();
    diag.result = "playing";
    if (v !== 0 || layer()) { started = started.filter((x) => x !== v); started.push(v); }
    return true;
  }
  function stopVoice(v, redraw = true) {
    const vo = voices[v];
    if (vo.node) { try { vo.node.onended = null; vo.node.stop(); } catch (e) { /* already stopped */ } vo.node.disconnect(); }
    vo.node = null; vo.slot = null; vo.loop = false; vo.fading = false; vo.fast = false; vo.ended = false; vo.noFade = false; vo.listRepeat = false; vo.count = 0;
    started = started.filter((x) => x !== v);
  }
  const playing = (v) => voices[v] && voices[v].slot;
  const busy = () => voices.map((_, i) => i).filter((i) => playing(i));
  function fadeOut(list) { list.forEach((v) => { if (!playing(v)) return; if (voices[v].noFade) stopVoice(v); else voices[v].fading = true; }); }
  function stopAll(hard) {
    pending = null; sceneOn = null; extras = []; queued.clear();
    if (hard) voices.forEach((_, i) => stopVoice(i)); else fadeOut(busy());
  }
  // ---- layer mode (like press_layer on the board)
  const freeVoice = (list) => list.find((v) => !playing(v) && !queued.has(v));
  // all busy: take, oldest first, a voice already fading out, then a playing one;
  // if every voice has a sound waiting, this press replaces the oldest waiting one
  function makeRoom(key, slot) {
    if (pending) return null; // a scene is about to take every voice
    const waiting = started.filter((v) => !queued.has(v));
    const fadingNow = waiting.filter((v) => voices[v].fading);
    const c = fadingNow.length ? fadingNow : waiting.length ? waiting : started;
    const v = c.length ? c[0] : 0;
    for (const [k, x] of [...holds]) if (x[0] === v) holds.delete(k);
    for (const [k, x] of [...heldPlay]) if (x === v) heldPlay.delete(k);
    if (voices[v].noFade || !playing(v)) { stopVoice(v); queued.delete(v); return v; }
    voices[v].fading = true; voices[v].fast = true; queued.set(v, [key, slot]);
    diag.result = "oldest sound fading out to make room";
    return null;
  }
  function begin(v, key, slot) {
    const b = B(slot);
    if (b.hold) { if (pressed.has(key) && start(v, slot, { loop: holdLoopOne(b) })) heldPlay.set(key, v); }
    else if (b.type === "music") { if (start(v, slot, { fadeIn: true }) && buttonHoldLoops(b)) holds.set(key, [v, slot, performance.now() / 1000]); }
    else if (start(v, slot, { loop: b.play === "loop" }) && buttonHoldLoops(b)) holds.set(key, [v, slot, performance.now() / 1000]);
  }
  function pressLayer(key, slot, b) {
    for (const [v, q] of queued) if (same(q[1], slot)) { queued.delete(v); return; }
    const on = busy().filter((v) => same(voices[v].slot, slot) && !voices[v].fading);
    let voice;
    if (on.length) {
      const v = on[0];
      if ((b.type === "effect" || b.hold_loop) && voices[v].loop && !(b.hold)) { stopVoice(v); return; }
      if (!buttonRestarts(b)) { fadeOut([v]); return; } // pressed again: fade it out
      stopVoice(v); voice = v;                          // pressed again: start it over
    } else {
      voice = freeVoice(voices.map((_, i) => i));
      if (voice == null) { voice = makeRoom(key, slot); if (voice == null) return; }
    }
    begin(voice, key, slot);
  }
  function startQueued() {
    for (const [v, [key, slot]] of [...queued]) if (!playing(v)) { queued.delete(v); if (B(slot)) begin(v, key, slot); }
  }

  // ---- light shows (same effects as show_frame on the board)
  const RAINBOW = ["RED", "ORANGE", "YELLOW", "GREEN", "AQUA", "BLUE", "PURPLE", "PINK"];
  const sparks = new Array(32).fill(0), sparkCol = new Array(32).fill(0);
  let sparkStep = -1;
  const rgbOf = (c) => { const n = parseInt(colorHex(c).slice(1), 16); return [(n >> 16) & 255, (n >> 8) & 255, n & 255]; };
  function lookup(list, pos) {
    pos = ((pos % 1) + 1) % 1;
    const f = pos * list.length, i = Math.floor(f), t = f - i;
    const a = list[i % list.length], b = list[(i + 1) % list.length];
    return a.map((x, k) => x + (b[k] - x) * t);
  }
  function showColors(t, effects) {
    const name = effects[Math.floor(t / 8) % effects.length];
    const colors = (build.colors.intro_swirl || ["RED", "GREEN", "BLUE"]).map(rgbOf);
    const step = Math.floor(t / 0.05);
    const out = [];
    if (name === "sparkle" && step !== sparkStep) {
      sparkStep = step;
      for (let j = 0; j < 2; j++) { const i = Math.floor(Math.random() * 32); sparks[i] = 1; sparkCol[i] = Math.floor(Math.random() * colors.length); }
      for (let i = 0; i < 32; i++) sparks[i] *= 0.8;
    }
    for (let i = 0; i < 32; i++) {
      const x = i % 8, y = Math.floor(i / 8);
      if (name === "swirl") out.push(lookup(colors, ((step + i) % 32) / 32));
      else if (name === "rainbow") out.push(lookup(RAINBOW.map(rgbOf), (x + y) / 12 + t * 0.25));
      else if (name === "sparkle") out.push(colors[sparkCol[i] % colors.length].map((c) => c * sparks[i]));
      else if (name === "wipe") {
        const column = Math.floor(step / 2) % 8, sweep = Math.floor(step / 16), n = colors.length;
        out.push(x <= column ? colors[sweep % n] : colors[(((sweep - 1) % n) + n) % n]);
      } else {
        const share = 0.05 + 0.95 * (0.5 - 0.5 * Math.cos(t * 2));
        out.push(colors[Math.floor(t / Math.PI) % colors.length].map((c) => c * share));
      }
    }
    return out;
  }
  function endShow() {
    if (welcomeNode) { try { welcomeNode.onended = null; welcomeNode.stop(); } catch (e) { /* done */ } welcomeNode.disconnect(); welcomeNode = null; }
    show = null;
  }
  // Power-on: the welcome sound with the light show (or the plain swirl). Any press only skips it.
  async function powerOn() {
    if (!build) return;
    const sound = opt("welcome") && build.welcome && build.welcome.src;
    if (!opt("welcome_show") && !sound) return;
    // the welcome state is set before the sound loads, so a press while it loads already skips it
    const me = { kind: "welcome", began: performance.now() / 1000, sound: !!sound, loading: !!sound,
                 effects: opt("welcome_show") ? showEffects() : ["swirl"] };
    show = me;
    if (!timer) timer = setInterval(tick, 10);
    const buf = sound ? await load(build.welcome.src) : null;
    if (show !== me) return; // skipped (or reset) while loading
    me.loading = false; me.began = performance.now() / 1000; me.sound = !!buf;
    if (!opt("welcome_show") && !buf) { show = null; return; }
    if (buf) {
      welcomeNode = ctx.createBufferSource(); welcomeNode.buffer = buf;
      const g = ctx.createGain(); g.gain.value = 1; welcomeNode.connect(g).connect(masterNode);
      const node = welcomeNode; node.onended = () => { if (welcomeNode === node && show === me) me.ended = true; };
      welcomeNode.start();
    }
  }
  function previewShow() {
    if (!build) return;
    stopAll(true); endShow();
    show = { kind: "idle", began: performance.now() / 1000, effects: showEffects() };
    if (!timer) timer = setInterval(tick, 10);
  }

  function press(n, down) {
    if (!build) return;
    const key = n;
    if (!down) { pressed.delete(key); return; }
    if (show && show.kind === "welcome") { endShow(); diag.result = "skipped the welcome"; return; } // only skips the intro
    pressed.add(key);
    lastPress = performance.now() / 1000; dimmed = false;
    if (show) endShow(); // a press ends the idle show, then does its job
    setupVoices();
    const slot = [cur, n]; const b = B(slot);
    if (!b) return;
    if (b.type === "music" || b.type === "effect") lastSound = slot;
    if (b.type === "stop") stopAll(false);
    else if (b.type === "bank") { cur = (cur + 1) % banks().length; holds.clear(); }
    else if (b.type === "volup" || b.type === "voldown") { changeLevel(b.type === "volup"); return; }
    else if (b.type === "duck") { /* while held */ }
    else if (b.type === "scene") {
      if (pending && pending[0] === "scene" && same(pending[1], slot)) pending = null;
      else if (same(sceneOn, slot)) { sceneOn = null; extras = []; queued.clear(); fadeOut(busy().filter((v) => same(voices[v].slot, slot))); }
      else { sceneOn = null; extras = []; queued.clear(); fadeOut(busy()); pending = ["scene", slot]; }
    } else if (layer()) {
      if (b.type === "music" && pending) pending = null; // music instead of the waiting scene
      pressLayer(key, slot, b);
    } else if (b.type === "music") {
      if (pending && pending[0] === "music" && same(pending[1], slot)) pending = null;
      else if (same(voices[0].slot, slot) && !voices[0].fading) {
        if (buttonRestarts(b)) { stopVoice(0); start(0, slot, { fadeIn: true }); } else fadeOut([0]);
      }
      else { fadeOut([0]); pending = ["music", slot]; diag.result = "music queued"; }
    } else {
      let voice = null;
      for (const v of EFFECTS) {
        if (same(voices[v].slot, slot)) {
          if (voices[v].loop && !(b.hold)) { stopVoice(v); return; }
          if (!buttonRestarts(b)) { fadeOut([v]); return; }
          voice = v; break;
        }
      }
      if (voice == null) { const free = EFFECTS.filter((v) => !playing(v)); voice = free.length ? free[0] : started[0]; }
      if (b.hold) { if (start(voice, slot, { loop: holdLoopOne(b) })) heldPlay.set(key, voice); }
      else if (start(voice, slot, { loop: b.play === "loop" }) && buttonHoldLoops(b)) holds.set(key, [voice, slot, performance.now() / 1000]);
    }
  }
  function tick() {
    if (!build) return;
    const now = performance.now() / 1000;
    if (show && show.kind === "welcome" && !show.loading && (show.sound ? show.ended : now - show.began >= 5)) endShow();
    if (!voices.length) { if (currentTab === "sim") paint(now); return; }
    for (const [key, v] of [...heldPlay]) if (!pressed.has(key)) { heldPlay.delete(key); voices[v].fading = true; voices[v].fast = true; }
    const talking = [...pressed].some((n) => { const b = B([cur, n]); return b && b.type === "duck"; });
    const tt = talking ? build.settings.talk_share : 1, fs = S("fade_step");
    const ts = opt("fades") ? fs * 4 : 1;
    talk = talk < tt ? Math.min(tt, talk + ts) : Math.max(tt, talk - ts);
    for (const [key, [v, slot, at]] of [...holds]) {
      if (!pressed.has(key)) holds.delete(key);
      else if (now - at >= build.settings.hold_time) {
        holds.delete(key);
        const hb = B(slot);
        if (same(voices[v].slot, slot) && hb && buttonPlaylist(hb)) { voices[v].listRepeat = true; voices[v].loop = true; } // the whole list goes round
        else if (same(voices[v].slot, slot) && voices[v].node) { voices[v].node.loop = true; voices[v].loop = true; }
        else start(v, slot, { loop: true });
      }
    }
    for (const v of busy()) {
      if (voices[v].ended) {
        const slot = voices[v].slot, b = B(slot);
        const held = [...heldPlay].filter(([, x]) => x === v).map(([k]) => k);
        if (held.length) { // a hold-to-play sound ended while its button is down
          stopVoice(v);
          if (!(b && start(v, slot, { loop: holdLoopOne(b) }) !== false)) held.forEach((k) => heldPlay.delete(k));
          continue;
        }
        let next = opt("playlists") && !voices[v].fading && !pending && !queued.has(v) && b && (b.type === "music" || b.type === "effect") && buttonPlaylist(b);
        const repeat = voices[v].listRepeat || (b && !b.play); // older builds: playlists go on and on
        const count = voices[v].count || 1;
        if (next && !repeat && count >= b.sounds.length) next = false; // played the whole list once
        stopVoice(v);
        if (next && start(v, slot, { fadeIn: b.type === "music" }) !== false) { // the playlist keeps its voice
          voices[v].count = count + 1;
          if (repeat && b.play) { voices[v].listRepeat = true; voices[v].loop = true; }
        }
      }
    }
    const all = voices.map((_, i) => i);
    const dip = (layer() ? all : EFFECTS).some((v) => playing(v) && !voices[v].loop && !voices[v].fading && (B(voices[v].slot) || {}).type === "effect");
    for (const v of busy()) {
      const vo = voices[v]; const step = vo.noFade && !vo.rising ? 1 : vo.fast ? S("release_fade") : fs;
      const dipped = dip && (layer() ? (B(vo.slot) || {}).type === "music" : v === 0);
      let target = vo.fading ? 0 : vo.want * (dipped ? S("duck_share") : 1);
      vo.now = vo.now < target ? Math.min(target, vo.now + step) : Math.max(target, vo.now - step);
      if (vo.now >= vo.want) vo.rising = false;
      if (vo.gain) vo.gain.gain.value = vo.now * master * talk;
      if (vo.fading && vo.now === 0) stopVoice(v);
    }
    if (pending) {
      const [what, slot] = pending;
      if (what === "music" && !playing(0)) { pending = null; start(0, slot, { fadeIn: true }); }
      else if (what === "scene" && !busy().length) {
        pending = null; sceneOn = slot; let v = 0;
        for (const s of B(slot).scene || []) {
          if (s.mode === "random") { // same wait = one group, like one button pressed again and again
            if (!opt("scene_random")) continue;
            const lo = s.min ?? 20, hi = s.max ?? s.min ?? 60;
            let g = extras.find((x) => x.lo === lo && x.hi === hi);
            if (!g) { g = { due: now + rnd(lo, hi), lo, hi, sounds: [], bag: [], last: null, at: 0 }; extras.push(g); }
            g.sounds.push(s);
          }
          else if (v < VOICES) { start(v, slot, { loop: s.mode === "loop", src: s.src, level: (s.volume ?? 100) / 100, fadeIn: true, fade: opt("fades") }); v++; }
        }
      }
    }
    if (sceneOn) {
      // same rules as the board: each group plays its sounds in turn (random order, never twice in a
      // row); a due group waits for a free voice (3 at once in all); the one waiting longest goes first
      const busySrc = voices.filter((vo) => vo.node && !vo.fading && !vo.ended && same(vo.slot, sceneOn)).map((vo) => vo.src);
      for (const g of extras.filter((x) => now >= x.due).sort((a, b) => a.at - b.at)) {
        const free = freeVoice(layer() ? all : EFFECTS);
        if (free == null) break;
        if (!g.bag.length) {
          g.bag = g.sounds.map((_, i) => i).sort(() => Math.random() - 0.5);
          if (g.bag.length > 1 && g.sounds[g.bag[0]].src === g.last) g.bag.push(g.bag.shift());
        }
        const n = g.bag.findIndex((i) => !busySrc.includes(g.sounds[i].src));
        if (n < 0) continue;
        const s = g.sounds[g.bag.splice(n, 1)[0]];
        g.due = now + rnd(g.lo, g.hi);
        if (start(free, sceneOn, { loop: false, src: s.src, level: (s.volume ?? 100) / 100, fade: opt("fades") })) { g.last = s.src; g.at = now; busySrc.push(s.src); }
      }
    }
    startQueued();
    // idle light show: only while nothing plays; a sound starting ends it
    const idle = build.settings.idle_minutes;
    const isBusy = busy().length || queued.size || sceneOn || pending;
    if (isBusy) { lastBusy = now; if (show && show.kind === "idle") endShow(); }
    else if (!show && opt("idle_show") && idle && now - Math.max(lastPress, lastBusy) > idle * 60) show = { kind: "idle", began: now, effects: showEffects() };
    if (!opt("idle_show") && opt("idle_dim") && idle && !dimmed && now - lastPress > idle * 60) dimmed = true;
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
        const did = { bank: "switched bank", stop: "stopped everything", duck: "talk level while held" }[kind];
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
    if (show) {
      const cols = showColors(now - show.began, show.effects.length ? show.effects : ["swirl"]);
      cols.forEach((c, i) => { const f = (x) => Math.round(Math.min(255, x * 1.4)); keys[i].style.background = `rgb(${f(c[0])},${f(c[1])},${f(c[2])})`; keys[i].textContent = ""; });
      $("#simNow").textContent = show.kind === "welcome" ? "Welcome light show (power-on). Any press skips it and plays nothing."
        : "Idle light show. A press stops it and does what the button does.";
      return;
    }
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
  $("#simReset").onclick = () => { reset(true); preload(); drawBoard(); powerOn(); };
  $("#simShow").onclick = () => previewShow();
  $("#simUnlock").onclick = () => { if (ctx) ctx.resume().then(() => $("#simUnlock").classList.add("hidden")); };
  ["pointerup", "touchend", "click", "keydown"].forEach((ev) => document.addEventListener(ev, () => { if (ctx && ctx.state !== "running") ctx.resume(); }, { capture: true, passive: true }));
  return { open, reset, preload, previewShow, stopAll: (hard) => { endShow(); if (voices.length) stopAll(hard); } };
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
      g.append(svgEl("text", { x: tx, y: ty, "font-size": fs.toFixed(2), "text-anchor": "middle", "font-family": "Arial, Helvetica, sans-serif", "font-weight": 600, fill: "#000" }, l));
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
$("#labPdf").onclick = () => {
  const paper = $("#labPaper").value === "a4" ? [210, 297] : [215.9, 279.4];
  const svgs = [...$("#labelPages").querySelectorAll(":scope > svg")];
  if (!svgs.length) { alert("Tick Cut-out frame or 10 mm caps sheet first."); return; }
  const bytes = labelsPdf(svgs, paper[0], paper[1]);
  const a = h("a", { href: URL.createObjectURL(new Blob([bytes], { type: "application/pdf" })),
    download: `${(build.name || "labels").replace(/[\\/:*?"<>|]+/g, " ").trim()} labels.pdf` });
  document.body.append(a); a.click(); a.remove();
  setTimeout(() => URL.revokeObjectURL(a.href), 60000);
};

// ---- PDF: the label drawings (SVG in mm) written as vector PDF at exact size.
// Walks the drawn SVGs (rect, line, text) with their transforms; text uses the PDF's
// built-in Helvetica, measured with the browser's Arial (same widths).
function pdfClean(t) {
  // PDF's built-in fonts know Latin-1 letters only: map dashes and quotes, drop symbols
  t = t.replace(/[\u2212\u2010\u2011]/g, "-").replace(/[\u25a0-\u25ff\u2600-\u27bf]/g, "").replace(/\s+/g, " ").trim().replace(/[\u2018\u2019]/g, "'").replace(/[\u201c\u201d]/g, '"').replace(/[\u2013\u2014]/g, "-").replace(/\u2026/g, "...");
  let out = "";
  for (const ch of t) { const c = ch.charCodeAt(0); out += c < 32 || c > 255 || ch.length > 1 ? "?" : ch; }
  return out;
}
function pdfText(t) {
  return t.replace(/[\\()]/g, (m) => "\\" + m);
}
const pdfColorCtx = document.createElement("canvas").getContext("2d");
function pdfColor(v, op) {
  // any CSS color (#000, #rrggbb, rgb(), names): the canvas turns it into #rrggbb or rgba()
  pdfColorCtx.fillStyle = "#000000"; pdfColorCtx.fillStyle = v;
  const c = pdfColorCtx.fillStyle;
  let rgb = /^#([0-9a-f]{2})([0-9a-f]{2})([0-9a-f]{2})$/i.exec(c);
  rgb = rgb ? rgb.slice(1).map((x) => parseInt(x, 16)) : (c.match(/[\d.]+/g) || [0, 0, 0]).slice(0, 3).map(Number);
  return rgb.map((x) => (x / 255).toFixed(3)).join(" ") + " " + op;
}
function labelsPdf(svgs, pageW, pageH) {
  const k = 72 / 25.4, margin = 10, gap = 8;
  const meas = document.createElement("canvas").getContext("2d");
  const pages = []; let ops = [], y = margin;
  const n = (v) => (Math.round(v * 1000) / 1000).toString();
  for (const svg of svgs) {
    const vb = svg.viewBox.baseVal, w = vb.width, hgt = vb.height;
    if (y + hgt > pageH - margin && ops.length) { pages.push(ops); ops = []; y = margin; }
    const ox = margin, oy = y;
    const root = svg.getCTM().inverse();
    const toPage = (M, u, v) => { const X = M.a * u + M.c * v + M.e, Y = M.b * u + M.d * v + M.f; return [k * (ox + X), k * (pageH - oy - Y)]; };
    for (const el of svg.querySelectorAll("rect, line, text")) {
      const M = root.multiply(el.getCTM());
      const at = (name, d = 0) => parseFloat(el.getAttribute(name) || d);
      const fill = el.getAttribute("fill"), stroke = el.getAttribute("stroke");
      if (el.tagName === "text") {
        const fs = at("font-size", 2), bold = el.getAttribute("font-weight") === "600";
        const str = pdfClean(el.textContent || ""); if (!str) continue;
        meas.font = `${bold ? "bold" : "normal"} 100px Arial, Helvetica, sans-serif`;
        const tw = meas.measureText(str).width / 100 * fs;
        const anchor = el.getAttribute("text-anchor");
        const x0 = at("x") - (anchor === "middle" ? tw / 2 : anchor === "end" ? tw : 0), y0 = at("y");
        const [E, F] = toPage(M, x0, y0);
        ops.push(`${pdfColor(fill && fill !== "none" ? fill : "#000000", "rg")} BT /${bold ? "F2" : "F1"} ${n(fs)} Tf ${n(k * M.a)} ${n(-k * M.b)} ${n(-k * M.c)} ${n(k * M.d)} ${n(E)} ${n(F)} Tm (${pdfText(str)}) Tj ET`);
        continue;
      }
      let path;
      if (el.tagName === "line") {
        const [a1, b1] = toPage(M, at("x1"), at("y1")), [a2, b2] = toPage(M, at("x2"), at("y2"));
        path = `${n(a1)} ${n(b1)} m ${n(a2)} ${n(b2)} l`;
      } else {
        const x = at("x"), yy = at("y"), W = at("width"), H = at("height"), r = Math.min(at("rx"), W / 2, H / 2), c = r * 0.5523;
        const P = (u, v) => toPage(M, u, v).map(n).join(" ");
        path = r > 0
          ? `${P(x + r, yy)} m ${P(x + W - r, yy)} l ${P(x + W - r + c, yy)} ${P(x + W, yy + r - c)} ${P(x + W, yy + r)} c `
            + `${P(x + W, yy + H - r)} l ${P(x + W, yy + H - r + c)} ${P(x + W - r + c, yy + H)} ${P(x + W - r, yy + H)} c `
            + `${P(x + r, yy + H)} l ${P(x + r - c, yy + H)} ${P(x, yy + H - r + c)} ${P(x, yy + H - r)} c `
            + `${P(x, yy + r)} l ${P(x, yy + r - c)} ${P(x + r - c, yy)} ${P(x + r, yy)} c h`
          : `${P(x, yy)} m ${P(x + W, yy)} l ${P(x + W, yy + H)} l ${P(x, yy + H)} l h`;
      }
      const sw = at("stroke-width", 1) * Math.hypot(M.a, M.b) * k;
      const f = fill && fill !== "none" ? pdfColor(fill, "rg") : null;
      const st = stroke && stroke !== "none" ? pdfColor(stroke, "RG") : null;
      if (!f && !st) continue;
      ops.push(`${f || ""} ${st ? st + " " + n(sw) + " w" : ""} ${path} ${f && st ? "B" : f ? "f" : "S"}`);
    }
    y += hgt + gap;
  }
  if (ops.length) pages.push(ops);
  // assemble: 1 catalog, 2 pages, 3-4 fonts, then a page + content per page
  const objs = [];
  const pw = n(pageW * k), ph = n(pageH * k);
  const kids = pages.map((_, i) => `${5 + i * 2} 0 R`).join(" ");
  objs.push("<< /Type /Catalog /Pages 2 0 R >>");
  objs.push(`<< /Type /Pages /Kids [${kids}] /Count ${pages.length} >>`);
  objs.push("<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>");
  objs.push("<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold /Encoding /WinAnsiEncoding >>");
  pages.forEach((p, i) => {
    const body = "1 J 1 j\n" + p.join("\n");
    objs.push(`<< /Type /Page /Parent 2 0 R /MediaBox [0 0 ${pw} ${ph}] /Resources << /Font << /F1 3 0 R /F2 4 0 R >> >> /Contents ${6 + i * 2} 0 R >>`);
    objs.push(`<< /Length ${body.length} >>\nstream\n${body}\nendstream`);
  });
  let out = "%PDF-1.4\n%\xe2\xe3\xcf\xd3\n";
  const offs = [];
  objs.forEach((o, i) => { offs.push(out.length); out += `${i + 1} 0 obj\n${o}\nendobj\n`; });
  const xref = out.length;
  out += `xref\n0 ${objs.length + 1}\n0000000000 65535 f \n` + offs.map((o) => String(o).padStart(10, "0") + " 00000 n \n").join("");
  out += `trailer\n<< /Size ${objs.length + 1} /Root 1 0 R >>\nstartxref\n${xref}\n%%EOF\n`;
  const bytes = new Uint8Array(out.length);
  for (let i = 0; i < out.length; i++) bytes[i] = out.charCodeAt(i) & 255;
  return bytes;
}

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
  showTab(tab === "find" ? "find" : "builds");
})();

// installable app: register the service worker (works on https and on localhost only)
if ("serviceWorker" in navigator) {
  window.addEventListener("load", () => { navigator.serviceWorker.register("/sw.js").catch(() => {}); });
}
