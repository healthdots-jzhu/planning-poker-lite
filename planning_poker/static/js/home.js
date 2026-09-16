"use strict";

function showError(message) { $("homeError").textContent = message || ""; }

async function refreshWho() {
  const identity = await Auth.currentIdentity();
  $("who").textContent = identity ? "Signed in as " + identity.email : "Not signed in";
  $("signOut").hidden = !identity;
}

$("signOut").addEventListener("click", async () => {
  await Auth.signOut(); await refreshWho();
});

$("btnCreate").addEventListener("click", async () => {
  showError("");
  try {
    await Auth.require({ context: "Creating a Planning Poker room" });
    const data = await Api.post("/api/rooms", { room_name: $("roomName").value });
    location.href = "/r/" + data.room_id;
  } catch (error) { showError(error.message); }
});

$("btnJoin").addEventListener("click", async () => {
  showError("");
  let key = $("roomKey").value.trim();
  const match = key.match(/\/r\/([a-z0-9-]+)/i);
  if (match) key = match[1];
  key = key.replace(/^\/+|\/+$/g, "");
  if (!key) { showError("Please enter a room key or invite link."); return; }
  try {
    const data = await Api.get("/api/rooms/" + encodeURIComponent(key));
    location.href = "/r/" + data.room_id;
  } catch (error) { showError(error.message); }
});

["roomName", "roomKey"].forEach((id) => $(id).addEventListener("keydown", (e) => {
  if (e.key === "Enter") $(id === "roomName" ? "btnCreate" : "btnJoin").click();
}));

refreshWho();
