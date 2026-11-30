const STORAGE_KEY = "shift-sheet-generator-v1";

let seq = 1;
let state = null;
let lastPdf = null;
let previewUrl = "";
let refreshToken = 0;
let timer = 0;

const dutyList = document.getElementById("dutyList");
const statusEl = document.getElementById("status");
const preview = document.getElementById("preview");

function uid() {
  seq += 1;
  return `n${Date.now().toString(36)}${seq.toString(36)}`;
}

function esc(value) {
  return String(value ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/"/g, "&quot;");
}

function blankDuty() {
  return { id: uid(), signOn: "", signOff: "", lines: [], breaksAfter: [] };
}

function templateDoc() {
  return {
    shiftNumber: "2801",
    depot: "Klemzig Depot",
    dayType: "Weekends",
    scheduleNote: "13/10/2018 - SPECIAL",
    showClosingNote: false,
    showControlled: false,
    duties: [
      {
        id: uid(),
        signOn: "0555",
        signOff: "",
        lines: [
          { id: uid(), type: "note", style: "instruction", text: "Take a Staff Car & depart Klemzig Depot at 0605 to" },
          { id: uid(), type: "route", route: "281X", codeLabel: "Stc", code: "3961", trip: "01", block: "280" },
          { id: uid(), type: "point", name: "Fourth Avenue 20", time: "0605", underline: false },
          { id: uid(), type: "point", name: "Walkerville Tce 12", time: "0615", underline: false },
          { id: uid(), type: "point", name: "North Terrace R1", time: "0625", underline: false },
          { id: uid(), type: "point", name: "Light Square", time: "0630", underline: true },
        ],
        breaksAfter: [],
      },
    ],
  };
}

function splitDoc() {
  return {
    shiftNumber: "1403",
    depot: "Newton Depot",
    dayType: "Weekdays",
    scheduleNote: "- School Term from 20 July 2026",
    showClosingNote: true,
    showControlled: false,
    duties: [
      {
        id: uid(),
        signOn: "0601",
        signOff: "0844",
        lines: [
          { id: uid(), type: "note", style: "instruction", text: "Take a Bus & depart Newton Depot at 0611 to" },
          { id: uid(), type: "route", route: "178", codeLabel: "Dest", code: "2975", trip: "01", block: "" },
          { id: uid(), type: "point", name: "Gorge Rd 34 (North West)", time: "0616", underline: false },
          { id: uid(), type: "point", name: "Coulis Rd 38 (West)", time: "0619", underline: false },
          { id: uid(), type: "point", name: "Paradise Interchange B", time: "0632", underline: true },
          { id: uid(), type: "route", route: "174", codeLabel: "Dest", code: "1119", trip: "02", block: "" },
          { id: uid(), type: "point", name: "Paradise Interchange I", time: "0641", underline: false },
          { id: uid(), type: "point", name: "Payneham Rd 14 (South East)", time: "0652", underline: false },
          { id: uid(), type: "point", name: "Botanic Rd 1 (South East)", time: "0702", underline: true },
          { id: uid(), type: "break", start: "0740", end: "0755", place: "Botanic Rd" },
          { id: uid(), type: "arrive", place: "Newton Depot", time: "0841" },
        ],
        breaksAfter: [],
      },
      {
        id: uid(),
        signOn: "1336",
        signOff: "1813",
        lines: [
          { id: uid(), type: "note", style: "instruction", text: "Take a Bus & depart Newton Depot at 1341 to" },
          { id: uid(), type: "route", route: "H30", codeLabel: "Dest", code: "2869", trip: "05", block: "" },
          { id: uid(), type: "note", style: "warning", text: "If laying over, SWITCH OFF ENGINE" },
          { id: uid(), type: "point", name: "Stradbroke Rd 30 (East)", time: "1345", underline: false },
          { id: uid(), type: "point", name: "Coorara Ave 12 (South)", time: "1400", underline: false },
          { id: uid(), type: "point", name: "Botanic Rd 1 (South East)", time: "1412", underline: true },
          { id: uid(), type: "arrive", place: "Newton Depot", time: "1806" },
        ],
        breaksAfter: [],
      },
    ],
  };
}

function mealDoc() {
  return {
    shiftNumber: "1026A",
    depot: "Newton Depot",
    dayType: "",
    scheduleNote: "25/09/2026 - Last Day of Term",
    showClosingNote: true,
    showControlled: false,
    duties: [
      {
        id: uid(),
        signOn: "0754",
        signOff: "1816",
        lines: [
          { id: uid(), type: "note", style: "instruction", text: "Take a Bus & depart Newton Depot at 0804 to" },
          { id: uid(), type: "route", route: "176", codeLabel: "Dest", code: "1762", trip: "01", block: "" },
          { id: uid(), type: "point", name: "Quondong Ave 36 (East)", time: "0811", underline: false },
          { id: uid(), type: "point", name: "Payneham Rd 14 (South East)", time: "0834", underline: false },
          { id: uid(), type: "point", name: "King William St C3 (East)", time: "0900", underline: true },
          { id: uid(), type: "arrive", place: "Newton Depot", time: "1226" },
          { id: uid(), type: "break", start: "1229", end: "1339", place: "Newton Depot" },
          { id: uid(), type: "note", style: "instruction", text: "Take a Bus & depart Newton Depot at 1346 to" },
          { id: uid(), type: "route", route: "206", codeLabel: "Dest", code: "1330", trip: "04", block: "" },
          { id: uid(), type: "point", name: "Folland Ave 26 (South)", time: "1401", underline: false },
          { id: uid(), type: "point", name: "Sir Edwin Smith Ave 2 (East)", time: "1427", underline: true },
          { id: uid(), type: "arrive", place: "Newton Depot", time: "1811" },
        ],
        breaksAfter: [],
      },
    ],
  };
}

function emptyDoc() {
  return {
    shiftNumber: "",
    depot: "",
    dayType: "",
    scheduleNote: "",
    showClosingNote: true,
    showControlled: false,
    duties: [blankDuty()],
  };
}

function normalize(doc) {
  const duties = Array.isArray(doc.duties) && doc.duties.length ? doc.duties : [blankDuty()];
  return {
    shiftNumber: doc.shiftNumber || "",
    depot: doc.depot || "",
    dayType: doc.dayType || "",
    scheduleNote: doc.scheduleNote || "",
    showClosingNote: Boolean(doc.showClosingNote),
    showControlled: Boolean(doc.showControlled),
    duties: duties.map((duty) => ({
      id: duty.id || uid(),
      signOn: duty.signOn || "",
      signOff: duty.signOff || "",
      lines: (duty.lines || []).map((line) => ({ ...line, id: line.id || uid() })),
      breaksAfter: (duty.breaksAfter || []).map((line) => ({
        type: "break",
        start: "",
        end: "",
        place: "",
        ...line,
        id: line.id || uid(),
      })),
    })),
  };
}

function parseTime(value) {
  const digits = String(value || "").replace(/\D/g, "");
  if (digits.length < 3) return null;
  const text = digits.length === 3 ? `0${digits}` : digits;
  if (text.length !== 4) return null;
  const hours = Number(text.slice(0, 2));
  const minutes = Number(text.slice(2));
  if (hours > 23 || minutes > 59) return null;
  return hours * 60 + minutes;
}

function breakInfo(line) {
  const start = parseTime(line.start);
  const end = parseTime(line.end);
  if (start == null || end == null) return null;
  let length = end - start;
  if (length <= 0) length += 1440;
  const meal = length >= 30;
  return {
    meal,
    label: meal ? "Meal · unpaid" : "Crib · paid",
    text: `${meal ? "Meal" : "Crib"} · ${length} min · ${meal ? "unpaid" : "paid"}`,
  };
}

function captureFocus() {
  const active = document.activeElement;
  if (!active || !active.id) return null;
  return { id: active.id, start: active.selectionStart, end: active.selectionEnd };
}

function restoreFocus(saved) {
  if (!saved) return;
  const el = document.getElementById(saved.id);
  if (!el) return;
  el.focus();
  if (saved.start != null && el.setSelectionRange) {
    try { el.setSelectionRange(saved.start, saved.end); } catch (error) { /* ignore */ }
  }
}

function fillDetails() {
  document.getElementById("shiftNumber").value = state.shiftNumber;
  document.getElementById("depot").value = state.depot;
  document.getElementById("dayType").value = state.dayType;
  document.getElementById("scheduleNote").value = state.scheduleNote;
  document.getElementById("showClosingNote").checked = state.showClosingNote;
  document.getElementById("showControlled").checked = state.showControlled;
}

function lineFields(line) {
  const id = esc(line.id);
  if (line.type === "note") {
    return `
      <div class="note-fields">
        <select id="${id}-style" data-field="style">
          <option value="instruction" ${line.style === "instruction" ? "selected" : ""}>Instruction</option>
          <option value="warning" ${line.style === "warning" ? "selected" : ""}>Warning</option>
          <option value="remark" ${line.style === "remark" ? "selected" : ""}>Remark</option>
          <option value="plain" ${line.style === "plain" ? "selected" : ""}>Plain</option>
        </select>
        <input id="${id}-text" class="grow" data-field="text" value="${esc(line.text)}" placeholder="Instruction text">
      </div>`;
  }
  if (line.type === "route") {
    return `
      <div class="route-fields">
        <input id="${id}-route" class="route-no" data-field="route" value="${esc(line.route)}" placeholder="281X">
        <select id="${id}-label" data-field="codeLabel">
          <option value="Dest" ${line.codeLabel !== "Stc" ? "selected" : ""}>Dest</option>
          <option value="Stc" ${line.codeLabel === "Stc" ? "selected" : ""}>Stc</option>
        </select>
        <input id="${id}-code" data-field="code" value="${esc(line.code)}" placeholder="2236">
        <input id="${id}-trip" data-field="trip" value="${esc(line.trip)}" placeholder="Trip">
        <input id="${id}-block" data-field="block" value="${esc(line.block)}" placeholder="Block">
      </div>`;
  }
  if (line.type === "point") {
    return `
      <div class="point-fields">
        <input id="${id}-name" class="grow" data-field="name" value="${esc(line.name)}" placeholder="Stop name">
        <input id="${id}-time" class="time" data-field="time" value="${esc(line.time)}" maxlength="5" placeholder="0605" inputmode="numeric">
        <label class="checks"><input id="${id}-rule" type="checkbox" data-field="underline" ${line.underline ? "checked" : ""}> Underline</label>
      </div>`;
  }
  if (line.type === "arrive") {
    return `
      <div class="point-fields">
        <input id="${id}-place" class="grow" data-field="place" value="${esc(line.place)}" placeholder="Newton Depot">
        <input id="${id}-time" class="time" data-field="time" value="${esc(line.time)}" maxlength="5" placeholder="1131" inputmode="numeric">
      </div>`;
  }
  if (line.type === "break") {
    const info = breakInfo(line);
    const pill = info ? `<span class="pill ${info.meal ? "meal" : "crib"}">${esc(info.text)}</span>` : `<span class="pill">Enter both times</span>`;
    return `
      <div class="break-fields">
        <input id="${id}-start" class="time" data-field="start" value="${esc(line.start)}" maxlength="5" placeholder="1229" inputmode="numeric">
        <input id="${id}-end" class="time" data-field="end" value="${esc(line.end)}" maxlength="5" placeholder="1339" inputmode="numeric">
        <input id="${id}-place" class="place" data-field="place" value="${esc(line.place)}" placeholder="Place">
        ${pill}
      </div>`;
  }
  if (line.type === "column") return `<span>Following lines start in the right column.</span>`;
  if (line.type === "blank") return `<span>Blank line</span>`;
  return "";
}

function lineTag(line) {
  return {
    note: "Note",
    route: "Route",
    point: "Point",
    arrive: "Arrive",
    break: "Break",
    column: "Column",
    blank: "Gap",
  }[line.type] || "Line";
}

function lineMarkup(line, bag) {
  return `
    <div class="line ${esc(line.type)}" data-line="${esc(line.id)}" data-bag="${bag}">
      <div class="line-head">
        <span class="tag">${lineTag(line)}</span>
        <div class="row-actions">
          <button type="button" data-act="up" aria-label="Move up">Up</button>
          <button type="button" data-act="down" aria-label="Move down">Down</button>
          <button type="button" data-act="delete" aria-label="Delete line">Delete</button>
        </div>
      </div>
      <div class="line-body">${lineFields(line)}</div>
    </div>`;
}

function dutyMarkup(duty, index) {
  const lines = duty.lines.map((line) => lineMarkup(line, "lines")).join("");
  const after = duty.breaksAfter.map((line) => lineMarkup(line, "after")).join("");
  return `
    <article class="card duty" data-duty="${esc(duty.id)}">
      <div class="duty-head">
        <h2>Part ${index + 1}</h2>
        <button type="button" class="ghost" data-act="remove-duty">Remove</button>
      </div>
      <div class="times">
        <label>Sign on
          <input id="${esc(duty.id)}-on" class="time" data-duty-field="signOn" value="${esc(duty.signOn)}" maxlength="5" placeholder="0555" inputmode="numeric">
        </label>
        <label>Sign off
          <input id="${esc(duty.id)}-off" class="time" data-duty-field="signOff" value="${esc(duty.signOff)}" maxlength="5" placeholder="----" inputmode="numeric">
        </label>
      </div>
      <p class="hint">Sign on is printed at the top and at the start of this part. Sign off is printed at the top and as Depot Finish at the end.</p>
      <div class="lines">${lines}</div>
      <div class="tools">
        <button type="button" data-act="add-point">Timing point</button>
        <button type="button" data-act="add-route">Route</button>
        <button type="button" data-act="add-note">Note</button>
        <button type="button" data-act="add-arrive">Arrive</button>
        <button type="button" data-act="add-break">Break in this part</button>
        <button type="button" data-act="add-blank">Blank line</button>
        <button type="button" data-act="add-column">Right column</button>
      </div>
      <div class="after">
        <div class="line-head">
          <h3>Break after sign off</h3>
          <button type="button" data-act="add-after">Add</button>
        </div>
        <div class="lines">${after}</div>
      </div>
    </article>`;
}

function renderDuties() {
  const saved = captureFocus();
  dutyList.innerHTML = state.duties.map(dutyMarkup).join("");
  restoreFocus(saved);
}

function renderBreakdown(data) {
  document.getElementById("hoursValue").textContent = data.hoursDisplay || "—";
  document.getElementById("hoursWords").textContent = data.hoursWords || "Enter a sign off";
  const box = document.getElementById("breakdown");
  const items = [];
  (data.duties || []).forEach((duty) => {
    if (duty.minutes == null) return;
    items.push(`<li>Part ${duty.index}: ${esc(duty.signOn)}–${esc(duty.signOff)} · ${esc(duty.words)}</li>`);
  });
  (data.breaks || []).forEach((item) => {
    const name = item.kind === "meal" ? "Meal" : "Crib";
    const place = item.place ? ` at ${esc(item.place)}` : "";
    items.push(`<li>${name} ${esc(item.start)}–${esc(item.end)}${place} · ${item.minutes} min · ${esc(item.effect)} · ${esc(item.words)}</li>`);
  });
  (data.warnings || []).forEach((warning) => {
    items.push(`<li>${esc(warning)}</li>`);
  });
  if (!items.length) {
    box.hidden = true;
    box.innerHTML = "";
    return;
  }
  box.hidden = false;
  box.innerHTML = `<h2>How the hours were counted</h2><ul>${items.join("")}</ul>`;
}

function schedule() {
  localStorage.setItem(STORAGE_KEY, JSON.stringify(state));
  clearTimeout(timer);
  timer = setTimeout(refresh, 180);
}

async function refresh() {
  const token = ++refreshToken;
  const body = JSON.stringify(state);
  statusEl.textContent = "Updating sheet…";
  statusEl.classList.remove("warn");
  try {
    const [calcRes, pngRes, pdfRes] = await Promise.all([
      fetch("/api/compute", { method: "POST", headers: { "Content-Type": "application/json" }, body }),
      fetch("/api/preview?format=png", { method: "POST", headers: { "Content-Type": "application/json" }, body }),
      fetch("/api/preview", { method: "POST", headers: { "Content-Type": "application/json" }, body }),
    ]);
    if (token !== refreshToken) return;
    const calc = await calcRes.json();
    if (!calcRes.ok) throw new Error(calc.error || "Could not calculate hours.");
    renderBreakdown(calc);
    if (!pngRes.ok || !pdfRes.ok) {
      const failed = pngRes.ok ? pdfRes : pngRes;
      const err = await failed.json().catch(() => ({}));
      throw new Error(err.error || "Could not draw the sheet.");
    }
    lastPdf = await pdfRes.blob();
    const png = await pngRes.blob();
    if (token !== refreshToken) return;
    const url = URL.createObjectURL(png);
    if (previewUrl) URL.revokeObjectURL(previewUrl);
    previewUrl = url;
    preview.src = url;
    const fit = pngRes.headers.get("X-Fit-Warning");
    statusEl.textContent = fit || "Sheet updated";
    statusEl.classList.toggle("warn", Boolean(fit));
  } catch (error) {
    if (token !== refreshToken) return;
    statusEl.textContent = error.message;
    statusEl.classList.add("warn");
  }
}

function dutyFromEvent(target) {
  const card = target.closest("[data-duty]");
  if (!card) return null;
  return state.duties.find((duty) => duty.id === card.dataset.duty) || null;
}

function bagFromEvent(target, duty) {
  const row = target.closest("[data-line]");
  if (!row) return null;
  const bag = row.dataset.bag === "after" ? duty.breaksAfter : duty.lines;
  const index = bag.findIndex((line) => line.id === row.dataset.line);
  return { bag, index, row };
}

function addLine(duty, line) {
  duty.lines.push(line);
  renderDuties();
  schedule();
  const field = document.querySelector(`[data-line="${line.id}"] input, [data-line="${line.id}"] select`);
  field?.focus();
}

function replaceState(doc) {
  state = normalize(doc);
  fillDetails();
  renderDuties();
  schedule();
}

function confirmReplace(doc) {
  if (!window.confirm("Replace the current sheet?")) return;
  replaceState(doc);
}

function onDutyEdit(event) {
  const target = event.target;
  const duty = dutyFromEvent(target);
  if (!duty) return;
  if (target.dataset.dutyField) {
    duty[target.dataset.dutyField] = target.value;
    schedule();
    return;
  }
  const found = bagFromEvent(target, duty);
  if (!found || found.index < 0) return;
  const line = found.bag[found.index];
  const field = target.dataset.field;
  if (!field) return;
  line[field] = target.type === "checkbox" ? target.checked : target.value;
  if (line.type === "break") {
    const pill = found.row.querySelector(".pill");
    const info = breakInfo(line);
    if (pill) {
      pill.textContent = info ? info.text : "Enter both times";
      pill.classList.toggle("meal", Boolean(info && info.meal));
      pill.classList.toggle("crib", Boolean(info && !info.meal));
    }
  }
  schedule();
}

dutyList.addEventListener("input", onDutyEdit);
dutyList.addEventListener("change", onDutyEdit);

dutyList.addEventListener("click", (event) => {
  const button = event.target.closest("button");
  if (!button) return;
  const duty = dutyFromEvent(button);
  if (!duty) return;
  const act = button.dataset.act;
  if (act === "remove-duty") {
    if (state.duties.length === 1) {
      statusEl.textContent = "A sheet needs at least one part.";
      statusEl.classList.add("warn");
      return;
    }
    state.duties = state.duties.filter((item) => item.id !== duty.id);
    renderDuties();
    schedule();
    return;
  }
  if (act === "add-point") {
    addLine(duty, { id: uid(), type: "point", name: "", time: "", underline: false });
    return;
  }
  if (act === "add-route") {
    addLine(duty, { id: uid(), type: "route", route: "", codeLabel: "Dest", code: "", trip: "", block: "" });
    return;
  }
  if (act === "add-note") {
    addLine(duty, { id: uid(), type: "note", style: "instruction", text: "" });
    return;
  }
  if (act === "add-arrive") {
    addLine(duty, { id: uid(), type: "arrive", place: state.depot || "Depot", time: "" });
    return;
  }
  if (act === "add-break") {
    addLine(duty, { id: uid(), type: "break", start: "", end: "", place: "" });
    return;
  }
  if (act === "add-blank") {
    addLine(duty, { id: uid(), type: "blank" });
    return;
  }
  if (act === "add-column") {
    addLine(duty, { id: uid(), type: "column" });
    return;
  }
  if (act === "add-after") {
    const line = { id: uid(), type: "break", start: "", end: "", place: "" };
    duty.breaksAfter.push(line);
    renderDuties();
    schedule();
    document.getElementById(`${line.id}-start`)?.focus();
    return;
  }
  const found = bagFromEvent(button, duty);
  if (!found || found.index < 0) return;
  if (act === "delete") found.bag.splice(found.index, 1);
  if (act === "up" && found.index > 0) {
    const [line] = found.bag.splice(found.index, 1);
    found.bag.splice(found.index - 1, 0, line);
  }
  if (act === "down" && found.index < found.bag.length - 1) {
    const [line] = found.bag.splice(found.index, 1);
    found.bag.splice(found.index + 1, 0, line);
  }
  renderDuties();
  schedule();
});

dutyList.addEventListener("keydown", (event) => {
  if (event.key !== "Enter") return;
  const target = event.target;
  if (target.dataset.field !== "time" && target.dataset.field !== "name") return;
  const duty = dutyFromEvent(target);
  const found = duty && bagFromEvent(target, duty);
  if (!found || found.row.dataset.bag !== "lines" || found.index < 0) return;
  const line = found.bag[found.index];
  if (line.type !== "point") return;
  event.preventDefault();
  const created = { id: uid(), type: "point", name: "", time: "", underline: false };
  duty.lines.splice(found.index + 1, 0, created);
  renderDuties();
  schedule();
  document.getElementById(`${created.id}-name`)?.focus();
});

document.getElementById("details").addEventListener("input", (event) => {
  const target = event.target;
  if (target.type === "checkbox") state[target.id] = target.checked;
  else state[target.id] = target.value;
  schedule();
});

document.getElementById("addDuty").addEventListener("click", () => {
  const duty = blankDuty();
  state.duties.push(duty);
  renderDuties();
  schedule();
  document.getElementById(`${duty.id}-on`)?.focus();
});

document.getElementById("newSheet").addEventListener("click", () => confirmReplace(emptyDoc()));
document.getElementById("loadTemplate").addEventListener("click", () => confirmReplace(templateDoc()));
document.getElementById("loadSplit").addEventListener("click", () => confirmReplace(splitDoc()));
document.getElementById("loadMeal").addEventListener("click", () => confirmReplace(mealDoc()));

document.getElementById("saveJson").addEventListener("click", () => {
  const blob = new Blob([JSON.stringify(state, null, 2)], { type: "application/json" });
  const link = document.createElement("a");
  const name = (state.shiftNumber || "shift").replace(/[^\w.-]+/g, "_");
  link.href = URL.createObjectURL(blob);
  link.download = `SHIFT-${name}.json`;
  link.click();
  URL.revokeObjectURL(link.href);
});

document.getElementById("openJson").addEventListener("click", () => {
  document.getElementById("fileInput").click();
});

document.getElementById("fileInput").addEventListener("change", async (event) => {
  const file = event.target.files && event.target.files[0];
  event.target.value = "";
  if (!file) return;
  try {
    const doc = JSON.parse(await file.text());
    if (!doc || typeof doc !== "object") throw new Error("That file is not a shift sheet.");
    replaceState(doc);
  } catch (error) {
    statusEl.textContent = error.message || "Could not open that file.";
    statusEl.classList.add("warn");
  }
});

document.getElementById("downloadPdf").addEventListener("click", () => {
  if (!lastPdf) {
    statusEl.textContent = "The sheet is still drawing.";
    return;
  }
  const link = document.createElement("a");
  const name = (state.shiftNumber || "shift").replace(/[^\w.-]+/g, "_");
  link.href = URL.createObjectURL(lastPdf);
  link.download = `SHIFT-${name}.pdf`;
  link.click();
  URL.revokeObjectURL(link.href);
});

try {
  const saved = localStorage.getItem(STORAGE_KEY);
  state = saved ? normalize(JSON.parse(saved)) : templateDoc();
} catch (error) {
  state = templateDoc();
}

fillDetails();
renderDuties();
refresh();
