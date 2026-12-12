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

async function bookings(user) {
  const branches = await get("/api/branches");
  host.innerHTML = `<div class="action-bar"><label>Filter status<select id="booking-filter"><option value="">All requests</option>${["requested", "approved", "rejected", "cancelled", "moved_in", "completed"].map((x) => `<option value="${x}">${x.replace("_", " ")}</option>`).join("")}</select></label></div>${card("Booking requests", `<div id="owner-booking-list" class="feature-list"></div>`)}`;
  const list = host.querySelector("#owner-booking-list");
  async function refresh() {
    const s = host.querySelector("#booking-filter").value;
    const items = await get(`/api/bookings${s ? `?status=${s}` : ""}`);
    list.innerHTML = items.length
      ? items
          .map(
            (b) =>
              `<article class="request-card"><div class="notice-meta"><span class="tag status-${esc(b.status)}">${esc(b.status)}</span><time>${date(b.created_at)}</time></div><h3>${esc(b.user.name)}</h3><p>${branches.find((x) => x.id === b.branch_id)?.name || "Branch"} · ${b.bed ? `Room ${esc(b.bed.room_number)}, ${esc(b.bed.bed_label)}` : "Room type request"} · ${date(b.move_in)}</p>${b.note ? `<p>${esc(b.note)}</p>` : ""}${b.status === "requested" ? `<div class="row-actions">${button("Approve", "approve-booking", b.id, "btn btn-primary btn-small")}${button("Reject", "reject-booking", b.id)}</div>` : ""}${b.status === "approved" ? button("Record move-in", "move-in", b.id, "btn btn-primary btn-small") : ""}</article>`,
          )
          .join("")
      : empty("No requests match this filter.");
  }
  await refresh();
  host.querySelector("#booking-filter").addEventListener("change", refresh);
  host.addEventListener("click", (e) => {
    const b = e.target.closest("[data-action]");
    if (!b) return;
    run(async () => {
      const id = b.dataset.id;
      if (b.dataset.action === "approve-booking") {
        const booking = await get(`/api/bookings/${id}`);
        let choice = {};
        if (!booking.bed) {
          const q = new URLSearchParams({
            branch_id: booking.branch_id,
            move_in: String(booking.move_in).slice(0, 10),
          });
          if (booking.move_out)
            q.set("move_out", String(booking.move_out).slice(0, 10));
          if (booking.room_type_id) q.set("room_type_id", booking.room_type_id);
          const available = await get(`/api/availability?${q}`);
          if (!available.beds.length)
            throw new Error("No beds are available for the requested dates.");
          choice.bed_id = available.beds[0].bed_id;
        }
        await post(`/api/bookings/${id}/approve`, choice);
      }
      if (b.dataset.action === "reject-booking") {
        const reason = window.prompt(
          "Optional reason to share with the resident:",
          "",
        );
        if (reason === null) return;
        await post(`/api/bookings/${id}/reject`, { reason });
      }
      if (b.dataset.action === "move-in")
        await post(`/api/bookings/${id}/move-in`, {});
      await refresh();
      setStatus("Booking updated.");
    });
  });
}

export async function init(user) {
  return bookings(user);
}
