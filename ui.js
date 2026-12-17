"use strict";

const $ = id => document.getElementById(id);
const editor = $("editor");
const escape = value => String(value ?? "").replace(/[&<>"']/g, char => ({
  "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"
})[char]);
const icon = name => `<svg class="icon" aria-hidden="true"><use href="#i-${name}"/></svg>`;
const labels = { match: "Match", review: "Needs review", excluded: "Excluded" };
const stages = {
  new: "Prepare enquiry", draft: "Review draft", enquiry_recorded: "Record reply",
  reply_recorded: "Plan viewing", viewing_confirmed: "Manage viewing"
};
const active = row => row.viewing?.status === "confirmed";
const find = id => state.listings.find(row => row.id === id);

let state;
let filter = "all";
let saving = false;
let timer;
let origin;
let initialForm;
let moneyFormat;
let timeFormat;

function money(value) {
  return value == null ? "Unknown" : moneyFormat.format(value);
}

function date(value) {
  return timeFormat ? timeFormat.format(new Date(value)) : new Date(value).toISOString();
}

// datetime-local uses the workspace's clock, which can differ from the browser's.
function localInput(value) {
  if (!value || !timeFormat) return "";
  const formatter = new Intl.DateTimeFormat("en-GB", {
    timeZone: state.preferences.timezone, year: "numeric", month: "2-digit", day: "2-digit",
    hour: "2-digit", minute: "2-digit", hourCycle: "h23"
  });
  const parts = Object.fromEntries(formatter.formatToParts(new Date(value)).map(p => [p.type, p.value]));
  return `${parts.year}-${parts.month}-${parts.day}T${parts.hour}:${parts.minute}`;
}

function feedback(message = "", error = false) {
  if (!editor.open) clearTimeout(timer);
  const info = editor.open ? $("dialogStatus") : $("feedback");
  const alert = editor.open ? $("dialogError") : $("error");
  info.textContent = error ? "" : message;
  alert.textContent = error ? message : "";
  if (error) alert.focus();
  if (message && !error && !editor.open) timer = setTimeout(() => { info.textContent = ""; }, 5500);
}

async function request(action, data, signal) {
  const options = action === "state" ? {} : {
    method: "POST", signal,
    headers: {
      "Content-Type": "application/json", "X-RoomAgent": "local-v1",
      "X-Workspace-Revision": state.revision
    },
    body: JSON.stringify(data)
  };
  let response, result;
  try {
    response = await fetch("/api/" + action, options);
    result = await response.json();
  } catch (error) {
    if (error.name === "AbortError") throw error;
    throw new Error("Cannot reach RoomAgent. Check the server, then reload to see what was saved.");
  }
  if (!response.ok) throw new Error(result.error || "Could not complete that action.");
  return result;
}

function route() {
  const calendar = location.hash === "#viewings";
  $("navRooms").toggleAttribute("aria-current", !calendar);
  $("navCalendar").toggleAttribute("aria-current", calendar);
  $(calendar ? "navCalendar" : "navRooms").setAttribute("aria-current", "page");
  $("shortlistPanel").hidden = $("roomActions").hidden = calendar;
  $("calendarPanel").hidden = $("busyButton").hidden = !calendar;
  $("pageTitle").textContent = calendar ? "Viewings" : "Room shortlist";
  document.title = "RoomAgent · " + $("pageTitle").textContent;
  const p = state.preferences;
  $("summary").innerHTML = calendar
    ? `<span class="inline">${icon("clock")}${escape(p.timezone)}</span>
       <span>${state.busy.length} busy ${state.busy.length === 1 ? "block" : "blocks"}</span>`
    : `<span class="inline">${icon("wallet")}${money(p.budget)} / month</span>
       <span class="inline">${icon("clock")}${p.commute} min commute</span>`;
}

function originalLink(url) {
  if (!url) return "";
  try {
    const link = new URL(url);
    if (!["http:", "https:"].includes(link.protocol) || link.username || link.password) return "";
    return `<a class="source" target="_blank" rel="noopener noreferrer" href="${escape(link.href)}">Original listing ↗<span class="sr-only"> (opens in new tab)</span></a>`;
  } catch { return ""; }
}

function rowButton(action, row, label, css = "secondary") {
  return `<button type="button" class="${css}" data-action="${action}" data-id="${row.id}">${label}<span class="sr-only"> for ${escape(row.title)}</span></button>`;
}

function eventLink(row) {
  return `<a class="button secondary" href="/api/calendar?id=${row.id}" download>Download .ics<span class="sr-only"> for ${escape(row.title)}</span></a>`;
}

function listingCard(row) {
  const a = row.assessment;
  const eligible = a.decision !== "excluded" || row.status !== "new";
  const total = a.known_total;
  const action = row.status === "new" ? "draft" : "workflow";
  return `<article class="card" aria-labelledby="title-${row.id}">
    <div class="between card-top">
      <div>
        <div class="inline">
          <h2 id="title-${row.id}">${escape(row.title)}</h2>
          <span class="badge ${a.decision}">${labels[a.decision]}</span>
          ${row.example ? '<span class="badge">Fictional</span>' : ""}
        </div>
        <p class="inline location">${icon("place")}${escape(row.area || "Area unknown")}</p>
      </div>
      <p class="price">${money(total ?? a.monthly_rent)}
        <small>${total === null ? "per month + extras" : "per month"}</small>
      </p>
    </div>
    <dl>
      <div><dt>Monthly rent</dt><dd>${money(a.monthly_rent)}${row.period === "weekly" ? ` <small>(${money(row.rent)}/wk)</small>` : ""}</dd></div>
      <div><dt>Extra costs</dt><dd>${money(row.bills)}</dd></div>
      <div><dt>Deposit</dt><dd>${money(row.deposit)}</dd></div>
      <div><dt>Commute</dt><dd>${row.commute === null ? "Unknown" : row.commute + " min"}</dd></div>
    </dl>
    <p class="reason">${escape(a.reasons.join(" · "))}</p>
    ${row.notes ? `<details><summary>Notes</summary><p class="record">${escape(row.notes)}</p></details>` : ""}
    ${originalLink(row.url)}
    ${active(row) ? `<p class="record">Viewing · ${date(row.viewing.start_utc)} · ${escape(row.viewing.location)}</p>` : ""}
    <div class="between card-foot">
      <div class="inline">${rowButton("edit", row, "Edit listing", "plain")}${rowButton("delete", row, "Remove", "plain danger")}</div>
      ${eligible ? rowButton(action, row, stages[row.status] + icon("arrow")) : ""}
    </div>
  </article>`;
}

function renderRooms() {
  const query = $("search").value.toLocaleLowerCase().trim();
  const rows = state.listings;
  const visible = rows.filter(row =>
    (filter === "all" || row.assessment.decision === filter) &&
    [row.title, row.area, row.notes].some(s => s.toLocaleLowerCase().includes(query))
  );
  for (const button of document.querySelectorAll("[data-filter]")) {
    const choice = button.dataset.filter;
    button.setAttribute("aria-pressed", String(filter === choice));
    button.querySelector("span").textContent = choice === "all" ? rows.length :
      rows.filter(row => row.assessment.decision === choice).length;
  }
  $("listings").innerHTML = visible.map(listingCard).join("");
  $("empty").hidden = rows.length > 0;
  $("noResults").hidden = !rows.length || visible.length > 0;
  $("count").textContent = `Showing ${visible.length} of ${rows.length} rooms`;
}

function renderSchedule() {
  const confirmed = state.listings.filter(active);
  $("eventCount").textContent = confirmed.length;
  $("eventCount").hidden = !confirmed.length;
  const items = [...state.busy, ...confirmed.map(row => ({ ...row.viewing, row }))];
  items.sort((a, b) => Date.parse(a.start_utc) - Date.parse(b.start_utc));
  $("schedule").innerHTML = items.map(slot => {
    const row = slot.row;
    const when = date(slot.start_utc) + " – " + date(slot.end_utc);
    return `<article class="event between">
      <div><time datetime="${escape(slot.start_utc)}">${when}</time>
      <h2>${row ? escape(row.title) : "Busy time"} ${row?.example ? '<span class="badge">Fictional</span>' : ""}</h2>
      ${row ? `<p>${escape(slot.location)}</p>` : ""}</div>
      <div class="inline">${row ? eventLink(row) + rowButton("workflow", row, "Manage viewing") :
        `<button class="secondary danger" data-action="remove_busy" data-id="${slot.id}">Remove<span class="sr-only"> busy time ${when}</span></button>`}
      </div></article>`;
  }).join("") || `<div class="empty"><h2>No times recorded</h2>
    <p>After you record a reply for a room, choose Plan viewing to add an agreed appointment.</p>
    <a href="#shortlist">Go to shortlist</a></div>`;
}

function render() {
  const p = state.preferences;
  moneyFormat = new Intl.NumberFormat("en-GB", {
    style: "currency", currency: p.currency, minimumFractionDigits: 0, maximumFractionDigits: 2
  });
  try {
    timeFormat = new Intl.DateTimeFormat("en-GB", {
      dateStyle: "medium", timeStyle: "short", timeZone: p.timezone
    });
  } catch { timeFormat = null; }
  const warning = state.zone_warning || (timeFormat ? "" :
    "Your browser cannot display this time zone. Dates are shown in UTC. Choose another zone in Preferences.");
  $("zoneWarning").textContent = warning;
  $("zoneWarning").hidden = !warning;
  route();
  renderRooms();
  renderSchedule();
}

function clearFilters() {
  filter = "all";
  $("search").value = "";
}

function formState() {
  return JSON.stringify([...$("body").querySelectorAll("form")].map(f =>
    Object.fromEntries(new FormData(f))
  ));
}

function openEditor(title, html, values = {}) {
  $("editorTitle").textContent = title;
  $("dialogError").textContent = $("dialogStatus").textContent = "";
  $("body").innerHTML = html;
  for (const span of $("body").querySelectorAll(".currency")) {
    span.textContent = "(" + state.preferences.currency + ")";
  }
  const currency = $("body").querySelector('[name="currency"]');
  if (currency) for (const code of state.currencies) currency.add(new Option(code, code));
  for (const input of $("body").querySelectorAll("[name]")) {
    if (Object.hasOwn(values, input.name)) input.value = values[input.name] ?? "";
  }
  initialForm = formState();
  if (!editor.open) editor.showModal();
  editor.scrollTop = 0;
  ($("body").querySelector("[autofocus]") || $("editorTitle")).focus();
}

function closeEditor(force = false) {
  if (!force && (saving || (formState() !== initialForm && !confirm("Discard unsaved changes?")))) return;
  editor.close();
  $("body").replaceChildren();
  restoreFocus();
}

function restoreFocus() {
  if (origin?.isConnected && origin.getClientRects().length) {
    origin.focus({ preventScroll: true });
    return;
  }
  const id = origin?.dataset.id;
  const candidates = [...document.querySelectorAll("main [data-id]")].filter(b =>
    b.dataset.id === id && b.getClientRects().length
  );
  const target = candidates.find(b => b.dataset.action === origin?.dataset.action) ||
    candidates.find(b => b.dataset.action === "workflow") || candidates[0] || $("pageTitle");
  target.focus();
}

function openImport() {
  openEditor("Import listings", $("importForm").innerHTML);
  $("aiSection").hidden = !state.ai_model;
  $("modelName").textContent = `Uses Ollama (${state.ai_model}). Check your model runs locally. Include a price and period for each room. Put separate rooms on separate lines. Review the result below before importing.`;
  const input = $("fileInput");
  input.onchange = async () => {
    const file = input.files[0];
    if (!file) return;
    const form = input.form;
    feedback();
    try {
      if (file.size > 240000) throw new Error("File too large. Limit the import to 60,000 characters.");
      const raw = new TextDecoder("utf-8", { fatal: true }).decode(await file.arrayBuffer());
      if (raw.length > 60000) throw new Error("Limit the import to 60,000 characters.");
      form.elements.format.value = /\.json$/i.test(file.name) ? "json" : "csv";
      form.elements.input.value = raw;
    } catch (error) {
      form.elements.input.value = "";
      input.value = "";
      feedback(error instanceof TypeError ? "Choose a UTF-8 file." : error.message, true);
    }
  };
}

function openPrivacy() {
  openEditor("Data & privacy", `
    <p>Your listings, messages and appointments are saved in a local, unencrypted JSON file. Anyone with access to that file can read it.</p>
    <p>RoomAgent never sends enquiries or changes your calendar. Links open external sites. Optional alert extraction uses your configured Ollama service.</p>
    <h3>Keep a copy</h3>
    <p>Backups contain the entire workspace. Store them privately. To restore, start RoomAgent with the backup as its data file following the README.</p>
    <a class="button secondary" href="/api/backup" download>Download backup</a>
    <h3>Start over</h3>
    <p>Clearing this workspace removes all saved rooms, messages, preferences and busy times from the app. Downloaded files stay on your device.</p>
    <button class="secondary danger" data-action="reset">Clear local workspace</button>`);
}

function timeFields(duration) {
  return `<p class="hint wide">Times are in ${escape(state.preferences.timezone)}. Only local entries are checked.</p>
    <label>Start date and time <input type="datetime-local" name="start" required></label>
    <label>Duration (minutes) <input type="number" name="duration" min="5" max="480" value="${duration}" required></label>`;
}

function openWorkflow(row) {
  let html = `<p><strong>${escape(row.title)}</strong> ${row.example ? '<span class="badge">Fictional</span>' : ""}</p>`;
  const values = { draft: row.draft, reply: row.reply };
  const demo = row.example ? " for this fictional example" : "";
  if (row.status === "draft") {
    html += `<p class="hint">RoomAgent does not send messages. Review the draft and send it yourself if you want to proceed.</p>
      <form data-submit="record_sent" data-id="${row.id}">
        <label>Enquiry <textarea name="draft" rows="8" maxlength="3000" required></textarea></label>
        <label class="check"><input type="checkbox" name="confirmed" required>
          ${row.example ? "Simulate sending this fictional enquiry." : "I sent this message myself."}</label>
        <div class="controls">
          <button class="secondary" type="button" data-action="save_draft" data-id="${row.id}">Save draft</button>
          <button>Record enquiry</button>
        </div>
      </form>`;
  } else {
    html += `<details><summary>Recorded enquiry</summary><p class="record">${escape(row.draft)}</p></details>`;
    if (!active(row)) {
      const reply = `<form data-submit="reply" data-id="${row.id}">
        <label>Advertiser reply${demo} <textarea name="reply" rows="4" maxlength="4000" required></textarea></label>
        <div class="controls"><button class="${row.reply ? "secondary" : ""}">${row.reply ? "Update reply" : "Record reply"}</button></div>
      </form>`;
      html += row.reply ? `<p class="record">${escape(row.reply)}</p><details><summary>Edit reply</summary>${reply}</details>` : reply;
    }
  }
  if (active(row)) {
    const v = row.viewing;
    html += `<details><summary>Recorded reply</summary><p class="record">${escape(row.reply)}</p></details>
      <p class="record">${date(v.start_utc)} – ${date(v.end_utc)} (${escape(state.preferences.timezone)})<br>${escape(v.location)}</p>
      <p class="hint">Calendar imports are separate. Update or remove imported events manually if anything changes.</p>
      <div class="inline">${eventLink(row)}${rowButton("cancel_viewing", row, "Cancel local viewing", "plain danger")}</div>`;
    values.start = localInput(v.start_utc);
    values.duration = (Date.parse(v.end_utc) - Date.parse(v.start_utc)) / 60000;
    values.location = v.location;
  }
  if (row.status === "reply_recorded" || active(row)) {
    const appointment = `<form class="grid" data-submit="viewing" data-id="${row.id}">
      ${timeFields(30)}
      <label class="wide">Viewing location <input name="location" required maxlength="300"></label>
      <label class="wide check"><input type="checkbox" required name="confirmed">
        ${row.example ? "Simulate agreement to this fictional appointment." : "The advertiser agreed to this exact time and place."}</label>
      <div class="wide controls"><button>${active(row) ? "Update viewing" : "Record confirmed viewing"}</button></div>
    </form>`;
    html += active(row) ? `<details><summary>Change viewing details</summary>${appointment}</details>` : appointment;
  }
  // Preserve unsaved appointment fields when updating a reply. Ask for agreement again.
  const pending = editor.querySelector('form[data-submit="viewing"]');
  openEditor(stages[row.status], html, values);
  if (pending?.dataset.id === row.id && row.status === "reply_recorded") {
    const form = editor.querySelector('form[data-submit="viewing"]');
    for (const key of ["start", "duration", "location"]) form.elements[key].value = pending.elements[key].value;
  }
}

const questions = {
  reset: "Permanently clear this workspace, including all rooms, messages, viewings and preferences?",
  delete: "Remove this listing, its messages and any local viewing? Imported calendar events will remain.",
  cancel_viewing: "Cancel this viewing locally? You must tell the advertiser and remove any calendar import yourself.",
  remove_busy: "Remove this busy time from your workspace?"
};

async function perform(action, data = {}) {
  if (saving) return;
  saving = true;
  const controller = action === "extract" ? new AbortController() : null;
  feedback(controller ? "Extracting locally… The first use may take a few minutes." : "");
  const buttons = [...editor.querySelectorAll("button:not(#stopWaiting)")];
  buttons.forEach(b => { b.disabled = true; });
  if (controller) {
    $("stopWaiting").hidden = false;
    $("stopWaiting").onclick = () => controller.abort();
    $("stopWaiting").focus();
    editor.querySelectorAll("textarea").forEach(t => { t.readOnly = true; });
    $("fileInput").disabled = true;
  }
  try {
    const result = await request(action, data, controller?.signal);
    if (action === "extract") {
      const form = $("body").querySelector('[data-submit="import"]');
      form.elements.input.value = JSON.stringify(result.rows, null, 2);
      form.elements.format.value = "json";
      $("fileInput").value = "";
      $("aiSection").open = false;
      feedback("Compare the result with the alert. Check costs, missing details and links before importing.");
      form.elements.input.setSelectionRange(0, 0);
      form.elements.input.scrollTop = 0;
      form.elements.input.focus({ preventScroll: true });
      editor.scrollTop = 0;
      form.elements.input.scrollIntoView({ block: "nearest" });
      return;
    }
    state = result.state;
    if (["single", "import", "samples", "reset"].includes(action)) clearFilters();
    render();
    if (["draft", "record_sent", "reply", "viewing"].includes(action)) {
      openWorkflow(find(data.id));
    } else if (editor.open) {
      closeEditor(true);
    } else {
      restoreFocus();
    }
    feedback(result.message);
  } catch (error) {
    if (error.name === "AbortError") {
      feedback("Stopped waiting. Nothing was imported. Ollama may still be finishing the request.");
      editor.querySelector('[name="alert"]').focus();
    } else {
      feedback(error.message, true);
    }
  } finally {
    if (controller) {
      $("stopWaiting").hidden = true;
      $("stopWaiting").onclick = null;
      editor.querySelectorAll("textarea").forEach(t => { t.readOnly = false; });
      $("fileInput").disabled = false;
    }
    buttons.forEach(b => { b.disabled = false; });
    saving = false;
  }
}

document.addEventListener("click", event => {
  const button = event.target.closest("button[data-action],button[data-filter]");
  if (!button || saving || !state) return;
  const { action, id } = button.dataset;
  if (!editor.open) origin = button;
  if (button.hasAttribute("data-filter")) {
    filter = button.dataset.filter;
    renderRooms();
    return;
  }
  if (Object.hasOwn(questions, action)) {
    if (confirm(questions[action])) perform(action, { id, confirmed: true, confirm: true });
    return;
  }
  switch (action) {
    case "preferences":
      openEditor("Search preferences", $("preferencesForm").innerHTML, state.preferences);
      break;
    case "single":
    case "edit":
      openEditor(id ? "Edit listing" : "Add listing", $("listingForm").innerHTML, id ? find(id) : {});
      $("listing").dataset.submit = action;
      if (id) {
        $("listing").dataset.id = id;
        $("saveListing").textContent = "Save changes";
      }
      break;
    case "busy":
      openEditor("Add busy time", `<form data-submit="busy" class="grid">
        ${timeFields(60)}<div class="wide controls"><button>Add busy time</button></div></form>`);
      break;
    case "import": openImport(); break;
    case "privacy": openPrivacy(); break;
    case "workflow": openWorkflow(find(id)); break;
    case "close": closeEditor(); break;
    case "clear":
      clearFilters();
      renderRooms();
      $("search").focus();
      break;
    case "save_draft":
      perform(action, { id, draft: editor.querySelector('[name="draft"]').value });
      break;
    case "samples":
    case "draft":
      perform(action, { id });
  }
});

editor.addEventListener("cancel", e => {
  e.preventDefault();
  closeEditor();
});

editor.addEventListener("submit", event => {
  event.preventDefault();
  const form = event.target;
  const data = Object.fromEntries(new FormData(form));
  const action = form.dataset.submit;
  if (action === "extract" && editor.querySelector('[name="input"]').value.trim() &&
      !confirm("Replace the import preview with a new extraction?")) return;
  if (form.dataset.id) data.id = form.dataset.id;
  if ("confirmed" in data) data.confirmed = true;
  if (action === "preferences" && state.listings.length && data.currency !== state.preferences.currency &&
      !confirm("Relabel all amounts as " + data.currency + "? The amounts will stay the same.")) return;
  const reply = editor.querySelector('[name="reply"]');
  if (action === "viewing" && reply && reply.value !== find(data.id).reply.replace(/\r\n?/g, "\n")) {
    feedback("Update the edited reply first, then record your viewing.", true);
    return;
  }
  perform(action, data);
});

$("search").addEventListener("input", () => { if (state) renderRooms(); });
window.addEventListener("hashchange", () => {
  if (!state || location.hash === "#main") return;
  route();
  $("pageTitle").focus();
});

async function start() {
  try {
    state = await request("state");
    render();
  } catch (error) {
    $("summary").textContent = "Workspace unavailable";
    feedback(error.message, true);
  }
}

start();
