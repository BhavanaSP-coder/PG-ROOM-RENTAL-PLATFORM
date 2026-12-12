import { createContext } from "./runtime.js";

const {
  host,
  status,
  page,
  area,
  money,
  esc,
  date,
  setStatus,
  api,
  get,
  post,
  patch,
  remove,
  button,
  card,
  form,
  input,
  textarea,
  empty,
  bookingStatus,
  run,
  failForm,
} = createContext();

async function rooms() {
  const branches = await get("/api/branches");
  host.innerHTML = `<div class="action-bar"><label>Branch<select id="rooms-branch"><option value="">All branches</option>${branches.map((b) => `<option value="${b.apiId}">${esc(b.name)}</option>`).join("")}</select></label></div><div id="rooms-grid" class="room-admin-grid"></div>`;
  const list = host.querySelector("#rooms-grid");
  async function refresh() {
    const b = host.querySelector("#rooms-branch").value,
      q = b ? `?branch_id=${b}` : "";
    const rooms = await get(`/api/rooms${q}`);
    list.innerHTML = rooms.length
      ? rooms
          .map(
            (r) =>
              `<article class="feature-card room-admin-card"><div class="feature-card-head"><div><span class="tag">${esc(branches.find((b) => b.apiId === r.branch_id)?.name || "Branch")}</span><h2>Room ${esc(r.number)}</h2></div><span class="tag ${r.under_maintenance ? "status-overdue" : "status-paid"}">${r.under_maintenance ? "Maintenance" : "In service"}</span></div><p class="muted">Floor ${r.floor} · ${esc(r.room_type_key)} · ${r.beds.length} beds</p><ul class="bed-status-list">${r.beds.map((b) => `<li><span class="bed-dot ${esc(b.status)}"></span>${esc(b.label)} <span>${esc(b.status)}</span></li>`).join("")}</ul>${button(r.under_maintenance ? "Mark room available" : "Set maintenance", "toggle-maintenance", r.id)}</article>`,
          )
          .join("")
      : empty("No rooms found.");
  }
  await refresh();
  host.querySelector("#rooms-branch").addEventListener("change", refresh);
  host.addEventListener("click", (e) => {
    const b = e.target.closest('[data-action="toggle-maintenance"]');
    if (b)
      run(async () => {
        const selectedBranch = host.querySelector("#rooms-branch").value;
        const room = await get(
          `/api/rooms${selectedBranch ? `?branch_id=${selectedBranch}` : ""}`,
        );
        const r = room.find((x) => x.id === Number(b.dataset.id));
        await patch(`/api/rooms/${r.id}`, {
          under_maintenance: !r.under_maintenance,
        });
        await refresh();
        setStatus("Room status updated.");
      });
  });
}

export async function init(user) {
  return rooms();
}
