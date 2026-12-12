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

async function residents() {
  const branches = await get("/api/branches");
  host.innerHTML = `<div class="action-bar"><label>Branch<select id="resident-branch"><option value="">All branches</option>${branches.map((b) => `<option value="${b.id}">${esc(b.name)}</option>`).join("")}</select></label><label class="check-label"><input id="resident-current" type="checkbox" checked> Current residents only</label></div>${card("Residents", `<div id="resident-list" class="table-scroll"></div>`)}`;
  const list = host.querySelector("#resident-list");
  async function refresh() {
    const q = new URLSearchParams();
    const branch = host.querySelector("#resident-branch").value;
    if (branch) q.set("branch_id", branch);
    if (host.querySelector("#resident-current").checked)
      q.set("current_only", "true");
    const items = await get(`/api/residents?${q}`);
    list.innerHTML = items.length
      ? `<div class="resident-table-scroll"><table class="compare compact"><thead><tr><th>Resident</th><th>Email</th><th>Room</th><th>Branch</th><th>Move-in</th><th></th></tr></thead><tbody>${items
          .map((r) => {
            const s = r.current_stay;
            return `<tr><td>${esc(r.name)}</td><td>${esc(r.email)}</td><td>${s ? `${esc(s.place.room_number)} · ${esc(s.place.bed_label)}` : "—"}</td><td>${s ? esc(branches.find((b) => b.id === s.place.branch_id)?.name || "—") : "—"}</td><td>${s ? date(s.start_date) : "—"}</td><td>${s ? button("Record move-out", "move-out", s.id) : ""}</td></tr>`;
          })
          .join("")}</tbody></table></div>`
      : empty("No residents found.");
  }
  await refresh();
  host.querySelector("#resident-branch").addEventListener("change", refresh);
  host.querySelector("#resident-current").addEventListener("change", refresh);
  host.addEventListener("click", (e) => {
    const b = e.target.closest('[data-action="move-out"]');
    if (b)
      run(async () => {
        if (!window.confirm("Record this resident’s move-out for today?"))
          return;
        await post(`/api/stays/${b.dataset.id}/move-out`, {});
        await refresh();
        setStatus("Move-out recorded.");
      });
  });
}

export async function init(user) {
  return residents();
}
