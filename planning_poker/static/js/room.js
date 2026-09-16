/* Room screen: polling client + DOM-only rendering (no HTML interpolation). */
"use strict";

const ROOM_ID = window.ROOM_ID;
const RoomApi = {
  info: () => Api.get(`/api/r/${ROOM_ID}/info`),
  state: () => Api.get(`/api/r/${ROOM_ID}/state`),
  join: (name) => Api.post(`/api/r/${ROOM_ID}/join`, { name }),
  vote: (value) => Api.post(`/api/r/${ROOM_ID}/vote`, { value }),
  note: (note) => Api.post(`/api/r/${ROOM_ID}/note`, { note }),
  task: (title, description) => Api.post(`/api/r/${ROOM_ID}/task`, { title, description }),
  reveal: (revealed) => Api.post(`/api/r/${ROOM_ID}/reveal`, { revealed }),
  close: (final_estimate) => Api.post(`/api/r/${ROOM_ID}/close`, { final_estimate }),
  newRound: () => Api.post(`/api/r/${ROOM_ID}/new-round`, {}),
  transfer: (participant_id) => Api.post(`/api/r/${ROOM_ID}/transfer-admin`, { participant_id }),
  settings: (settings) => Api.post(`/api/r/${ROOM_ID}/settings`, settings),
};

let state = null;
let timer = null;

/* --- dirty-field tracking: polling never overwrites what you are typing --- */
const FIELDS = ["taskTitle", "taskDesc", "note", "finalEstimate", "ttl", "adminSelect"];
FIELDS.forEach((id) => {
  const el = $(id);
  ["input", "change"].forEach((evt) => el.addEventListener(evt, () => (el.dataset.dirty = "1")));
});
const clean = (el) => delete el.dataset.dirty;
const setValue = (el, value) => {
  if (el.dataset.dirty !== "1" && el.value !== value) el.value = value;
};

function showError(message) {
  const box = $("error");
  box.textContent = message || "";
  box.hidden = !message;
}

/* ----------------------------- bootstrap -------------------------------- */
(async function start() {
  try {
    const identity = await Auth.require({ context: "Joining room " + ROOM_ID });
    const info = await RoomApi.info();
    $("nameEmail").textContent = identity.email;
    $("displayName").value = info.my_display_name || identity.last_display_name || "";

    if (info.is_creator && !info.creator_joined) {
      $("nameTitle").textContent = "You created this room";
      $("nameInfo").replaceChildren(DOM.frag([
        DOM.bold("You are the admin of this room."),
        " Pick the name your team will see, then use ",
        DOM.bold("Copy invite link"),
        " to share it — nobody can join without the link or the room key ",
        DOM.code(ROOM_ID), ".",
      ]));
      $("btnEnter").textContent = "Open room as admin";
    } else {
      $("nameTitle").textContent = info.room_name;
      const parts = ["Joining ", DOM.bold(info.room_name), " (key ", DOM.code(ROOM_ID), ")."];
      if (info.admin_name) parts.push(" Admin: ", DOM.bold(info.admin_name), ".");
      if (info.participant_count) {
        parts.push(` Already in the room: ${info.participant_count} participant(s).`);
      }
      $("nameInfo").replaceChildren(DOM.frag(parts));
    }
    $("nameDialog").hidden = false;
    $("displayName").focus();
  } catch (error) { showError(error.message); }
})();

async function enterRoom() {
  $("nameError").textContent = "";
  try {
    render(await RoomApi.join($("displayName").value));
    $("nameDialog").hidden = true;
    if (!timer) timer = setInterval(poll, 1500);
  } catch (error) { $("nameError").textContent = error.message; }
}
$("btnEnter").addEventListener("click", enterRoom);
$("displayName").addEventListener("keydown", (e) => { if (e.key === "Enter") enterRoom(); });

async function poll() {
  try {
    const next = await RoomApi.state();
    if (next.me) { render(next); showError(""); }
    else { clearInterval(timer); timer = null; $("nameDialog").hidden = false; }
  } catch (error) {
    if (error.status === 401) {
      clearInterval(timer); timer = null;
      await Auth.promptSignIn({ context: "Session expired" });
      timer = setInterval(poll, 1500);
      return;
    }
    showError(error.message);
  }
}

/* ------------------------------- actions -------------------------------- */
const guard = (fn) => async (...args) => {
  try { render(await fn(...args)); showError(""); }
  catch (error) { showError(error.message); }
};

$("deck").addEventListener("click", (event) => {
  const card = event.target.closest(".fib");
  if (card && state && !state.closed) guard(RoomApi.vote)(card.dataset.value);
});

$("btnSaveTask").addEventListener("click", async () => {
  try {
    const next = await RoomApi.task($("taskTitle").value, $("taskDesc").value);
    clean($("taskTitle")); clean($("taskDesc"));
    render(next); DOM.flash("taskMsg", "saved ✓"); showError("");
  } catch (error) { showError(error.message); }
});

$("btnSaveNote").addEventListener("click", async () => {
  try {
    const next = await RoomApi.note($("note").value);
    clean($("note")); render(next); DOM.flash("noteMsg", "saved ✓"); showError("");
  } catch (error) { showError(error.message); }
});

$("btnReveal").addEventListener("click", () => guard(RoomApi.reveal)(true));
$("btnHide").addEventListener("click", () => guard(RoomApi.reveal)(false));

$("btnClose").addEventListener("click", async () => {
  const value = $("finalEstimate").value;
  if (!value) { showError("Select the final agreed estimate before closing the round."); return; }
  if (!confirm(`Close round ${state.round} with the final agreed estimate "${value}"?\n\n`
    + "All inputs will be locked and the round archived into this room's file.")) return;
  try {
    const next = await RoomApi.close(value);
    clean($("finalEstimate")); render(next);
    DOM.flash("adminMsg", "✅ Round closed — archived to history/"
      + next.archive.markdown_file);
    showError("");
  } catch (error) { showError("Round NOT closed — " + error.message); }
});

$("btnNewRound").addEventListener("click", async () => {
  if (!confirm("Start a new round? The board, task and final estimate will be cleared.")) return;
  try {
    const next = await RoomApi.newRound();
    ["taskTitle", "taskDesc", "note", "finalEstimate"].forEach((id) => {
      clean($(id)); $(id).value = "";
    });
    $("adminMsg").textContent = "";
    render(next); showError("");
  } catch (error) { showError(error.message); }
});

$("btnTransfer").addEventListener("click", async () => {
  const select = $("adminSelect");
  if (!select.value) { showError("Select a participant first."); return; }
  const label = select.options[select.selectedIndex].textContent;
  if (!confirm(`Transfer the admin role to ${label}?\nYou will lose the admin controls.`)) return;
  try {
    clean(select); render(await RoomApi.transfer(select.value)); showError("");
  } catch (error) { showError(error.message); }
});

$("ttl").addEventListener("change", async () => {
  try {
    clean($("ttl"));
    render(await RoomApi.settings({ ttl_hours: parseInt($("ttl").value, 10) }));
    DOM.flash("ttlMsg", "saved ✓"); showError("");
  } catch (error) { showError(error.message); }
});

$("btnCopy").addEventListener("click", () => {
  const url = state ? state.room_url : location.href;
  navigator.clipboard.writeText(url)
    .then(() => DOM.flash("copyMsg", "copied ✓"))
    .catch(() => DOM.flash("copyMsg", "copy failed"));
});

window.addEventListener("pagehide", () => {
  if (!Session.token) return;
  navigator.sendBeacon(`/api/r/${encodeURIComponent(ROOM_ID)}/leave`
    + `?session_token=${encodeURIComponent(Session.token)}`);
});

/* ------------------------------- rendering ------------------------------ */
function ttlLabel(hours) {
  if (hours === 0) return "never expires";
  return hours < 24 ? `${hours} hour${hours > 1 ? "s" : ""}`
                    : `${hours / 24} day${hours > 24 ? "s" : ""}`;
}

function render(next) {
  state = next;
  const locked = next.closed;
  const isAdmin = next.me.is_admin;

  $("roomTag").textContent = `${next.room_name} · ${next.room_id}`;
  $("roundTag").textContent = "Round " + next.round;
  $("meTag").textContent = next.me.name + (isAdmin ? " · admin" : "");
  $("meTag").className = "tag" + (isAdmin ? " admin" : "");
  $("stateTag").textContent = locked ? "CLOSED" : next.revealed ? "REVEALED" : "VOTING";
  $("stateTag").className = "tag " + (locked ? "closed" : next.revealed ? "revealed" : "");

  $("closedBanner").hidden = !locked;
  if (locked) {
    $("closedBanner").replaceChildren(DOM.frag([
      "🔒 ", DOM.bold(`Round ${next.round} is closed and archived.`),
      " Voting, notes and task fields are read-only.",
      isAdmin ? " Use “New round” for the next story."
              : " Waiting for the admin to start a new round.",
    ]));
  }

  renderTask(next, isAdmin, locked);
  renderDeck(next, locked);
  renderAdmin(next, isAdmin, locked);
  renderParticipants(next, isAdmin);
  renderResults(next);
  renderLog(next, isAdmin);
}

function renderTask(next, isAdmin, locked) {
  const view = $("taskView");
  if (next.task_title || next.task_description) {
    const title = DOM.text("div", next.task_title || "(untitled)");
    title.style.cssText = "font-size:20px;font-weight:700";
    const description = DOM.text("div", next.task_description, "mut");
    description.style.whiteSpace = "pre-wrap";
    view.replaceChildren(title, description);
  } else {
    view.replaceChildren(DOM.text("span",
      isAdmin ? "Enter the task title and description below."
              : "Waiting for the admin to enter the task description…", "mut"));
  }
  $("adminTask").hidden = !isAdmin;
  setValue($("taskTitle"), next.task_title);
  setValue($("taskDesc"), next.task_description);
  $("taskTitle").disabled = $("taskDesc").disabled = $("btnSaveTask").disabled = locked;
}

function renderDeck(next, locked) {
  $("deck").className = "deck" + (locked ? " locked" : "");
  $("deck").replaceChildren(...next.cards.map((card) => {
    const el = DOM.text("div", card, "fib" + (next.me.vote === card ? " sel" : ""));
    el.dataset.value = card;
    return el;
  }));
  $("hesHint").textContent = "Switching to the next/previous card after "
    + next.hesitation_threshold + "s or more of thinking is recorded as a hesitation.";
  $("myHesitations").replaceChildren(...next.me.hesitations.map(
    (h) => DOM.pill(`you hesitated ${h.pair} (+${h.gap}s)`, "hes")));
  setValue($("note"), next.me.note);
  $("note").disabled = $("btnSaveNote").disabled = locked;
}

function renderAdmin(next, isAdmin, locked) {
  $("adminPanel").hidden = !isAdmin;
  if (!isAdmin) return;

  $("btnReveal").disabled = locked || next.revealed;
  $("btnHide").disabled = locked || !next.revealed;
  $("btnNewRound").disabled = !locked;

  const select = $("finalEstimate");
  const keep = locked ? next.final_estimate
                      : (select.dataset.dirty === "1" ? select.value : "");
  select.replaceChildren(
    DOM.option("", "— select the agreed value —"),
    ...next.cards.map((card) => DOM.option(card, card, card === keep)));
  select.value = keep || "";
  select.disabled = locked;
  $("btnClose").disabled = locked || !select.value;
  $("finalHint").textContent = locked
    ? "Recorded in the archive as the team commitment."
    : "The tool never decides for you: pick the number the team agreed on. "
      + "Median and average below are supporting information only.";

  const adminSelect = $("adminSelect");
  if (adminSelect.dataset.dirty !== "1") {
    const others = next.participants.filter((p) => !p.is_me);
    adminSelect.replaceChildren(
      DOM.option("", others.length ? "— select a participant —" : "— no other participant —"),
      ...others.map((p) => DOM.option(p.id, p.name + (p.online ? "" : " (left)"))));
  }
  $("btnTransfer").disabled = next.participants.length < 2;

  const ttl = $("ttl");
  if (ttl.dataset.dirty !== "1") {
    ttl.replaceChildren(...next.ttl_choices.map(
      (hours) => DOM.option(String(hours), ttlLabel(hours), hours === next.ttl_hours)));
  }

  $("archiveInfo").textContent = next.rounds_saved
    ? `${next.rounds_saved} round(s) archived in history/${next.room_id}.json `
      + `(+ ${next.room_id}.md).`
    : "Nothing archived yet for this room.";
}

function renderParticipants(next, isAdmin) {
  $("people").replaceChildren(...next.participants.map((p) => {
    const row = document.createElement("tr");
    const left = document.createElement("td");
    left.append(document.createTextNode(p.name + " "));
    if (p.is_admin) left.append(DOM.pill("admin", "adm"));
    if (p.is_me) left.append(DOM.pill("you"));
    if (!p.online) left.append(DOM.pill("left", "off"));
    if (p.has_note) left.append(document.createTextNode(" 📝"));
    if (p.hesitation_count) left.append(DOM.pill(`${p.hesitation_count} hes.`, "hes"));
    const right = document.createElement("td");
    right.style.textAlign = "right";
    if (p.vote !== null) right.append(DOM.bold(p.vote));
    else right.textContent = p.has_voted ? "✅" : "…";
    row.append(left, right);
    return row;
  }));

  const hint = ["Votes of people who leave are kept in the statistics (marked “left”)."];
  if (next.admin_name && !next.admin_online) {
    hint.push(" The admin (", DOM.bold(next.admin_name),
      ") is offline; they keep the role and return with the same e-mail.");
  }
  $("peopleHint").replaceChildren(DOM.frag(hint));
}

function statBox(label, value, color) {
  const box = document.createElement("div");
  const title = DOM.text("div", label, "mut small");
  const figure = DOM.text("div", value, "big");
  if (color) figure.style.color = color;
  if (String(value).length > 10) figure.style.fontSize = "18px";
  box.append(title, figure);
  return box;
}

function renderResults(next) {
  const card = $("resultCard");
  card.hidden = !next.results;
  if (!next.results) return;

  const results = next.results;
  const root = $("results");
  root.replaceChildren();

  const boxes = document.createElement("div");
  boxes.className = "row";
  boxes.style.cssText = "gap:26px;margin-bottom:14px";
  boxes.append(
    statBox("Final agreed", next.final_estimate || "not recorded yet",
      next.final_estimate ? "var(--ok)" : "var(--mut)"),
    statBox("Unanimous", results.unanimous ?? "no"),
    statBox("Median", results.median ?? "—"),
    statBox("Average", results.average ?? "—"),
    statBox("Range", `${results.min ?? "—"}–${results.max ?? "—"}`),
    statBox("Voted", `${results.votes_cast}/${results.participants}`));
  root.append(boxes, DOM.text("p",
    "Distribution, median, average and range are supporting information only — "
    + "the final estimate is the team’s decision.", "small mut"));

  const max = Math.max(1, ...results.distribution.map((d) => d.count));
  const table = document.createElement("table");
  const head = document.createElement("thead");
  const headRow = document.createElement("tr");
  headRow.append(DOM.text("th", "Points"), DOM.text("th", "Votes"));
  head.append(headRow);
  const body = document.createElement("tbody");
  results.distribution.forEach((item) => {
    const row = document.createElement("tr");
    const points = document.createElement("td");
    points.append(DOM.bold(item.value));
    const votes = document.createElement("td");
    const bar = DOM.text("span", "", "bar");
    bar.style.width = (item.count / max) * 180 + "px";
    votes.append(bar, document.createTextNode(" " + item.count));
    row.append(points, votes);
    body.append(row);
  });
  table.append(head, body);
  root.append(table);

  const hesTitle = DOM.text("h2", "Hesitation analysis");
  hesTitle.style.marginTop = "20px";
  root.append(hesTitle);
  if (results.hesitations.length) {
    const t = document.createElement("table");
    const th = document.createElement("tr");
    ["Between", "People", "Events", "Avg re-think", "Max", "Who"]
      .forEach((label) => th.append(DOM.text("th", label)));
    const thead = document.createElement("thead"); thead.append(th);
    const tbody = document.createElement("tbody");
    results.hesitations.forEach((h) => {
      const row = document.createElement("tr");
      [h.pair, h.people_count, h.events, h.avg_rethink_sec + "s",
       h.max_rethink_sec + "s", h.people.join(", ")]
        .forEach((value, index) => row.append(DOM.text("td", value, index === 5 ? "mut" : "")));
      tbody.append(row);
    });
    t.append(thead, tbody);
    root.append(t);
  } else {
    root.append(DOM.text("p", "No hesitation detected.", "small mut"));
  }

  const notesTitle = DOM.text("h2", "Notes & justification");
  notesTitle.style.marginTop = "20px";
  root.append(notesTitle);
  if (results.notes.length) {
    results.notes.forEach((item) => {
      const block = document.createElement("div");
      block.style.cssText = "border-left:3px solid var(--acc);padding:2px 12px;margin:10px 0";
      const header = document.createElement("div");
      header.append(DOM.bold(item.name), document.createTextNode(" "), DOM.pill(item.vote));
      if (!item.online) header.append(DOM.pill("left", "off"));
      const text = DOM.text("div", item.note);
      text.style.whiteSpace = "pre-wrap";
      block.append(header, text);
      root.append(block);
    });
  } else {
    root.append(DOM.text("p", "No notes submitted.", "small mut"));
  }
}

function renderLog(next, isAdmin) {
  const card = $("logCard");
  card.hidden = !(isAdmin && next.activity);
  if (card.hidden) return;
  $("log").replaceChildren(...next.activity.map((entry) => {
    const line = document.createElement("div");
    line.append(document.createTextNode(entry.at + " "), DOM.bold(entry.actor),
      document.createTextNode(" " + entry.action + (entry.detail ? " · " + entry.detail : "")));
    return line;
  }));
}
