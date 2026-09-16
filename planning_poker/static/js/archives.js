"use strict";

let archives = [];
let current = null;
let view = "md";

(async function start() {
  const identity = await Auth.require({ context: "Reading estimation archives" });
  $("who").textContent = identity.email;
  await loadList();
})();

async function loadList() {
  try {
    const data = await Api.get("/api/archives");
    archives = data.archives;
    if (!archives.length) {
      $("list").textContent = "No archives yet. Close a round in a room you administer.";
      return;
    }
    $("list").replaceChildren(...archives.map((entry, index) => {
      const button = document.createElement("button");
      button.className = "item";
      button.append(DOM.bold(entry.name), document.createElement("br"),
        DOM.text("span", `${entry.room_id} · ${entry.rounds} round(s) · `
          + `updated ${entry.updated_at.replace("T", " ")}`, "small mut"));
      button.addEventListener("click", () => open(index));
      return button;
    }));
    open(0);
  } catch (error) { $("list").textContent = error.message; }
}

async function open(index) {
  [...$("list").children].forEach((el, i) => el.classList.toggle("active", i === index));
  try {
    current = await Api.get("/api/archives/" + encodeURIComponent(archives[index].room_id));
    $("archTitle").textContent = current.room.name;
    $("archMeta").textContent = `room ${current.room.id} · created `
      + `${current.room.created_at.replace("T", " ")} · ${current.rounds.length} round(s) · `
      + `files: history/${current.json_file} (source of truth) + history/${current.markdown_file}`;
    paint();
  } catch (error) { $("archBody").textContent = error.message; }
}

function paint() {
  if (!current) return;
  $("archBody").textContent = view === "md"
    ? current.markdown
    : JSON.stringify({ room: current.room, rounds: current.rounds }, null, 2);
}

$("tabMd").addEventListener("click", () => { view = "md"; paint(); });
$("tabJson").addEventListener("click", () => { view = "json"; paint(); });
