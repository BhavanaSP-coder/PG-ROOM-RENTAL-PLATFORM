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

async function booking(user) {
  if (!user || user.role !== "resident") {
    host.innerHTML = card(
      "Sign in to request a room",
      `<p>Resident sign-in is needed before you can send a booking request.</p><a class="btn btn-primary" href="login.html">Sign in</a>`,
    );
    return;
  }
  const branches = await get("/api/branches");
  host.innerHTML = `<div class="feature-layout"><section class="feature-card"><div class="feature-card-head"><h2>Find an available bed</h2></div>${form("booking-form", `<label>Branch<select name="branch_id" required>${branches.map((b) => `<option value="${b.id}">${esc(b.name)}</option>`).join("")}</select></label><label>Move-in date<input name="move_in" type="date" min="${new Date().toISOString().slice(0, 10)}" required></label><label>Move-out date (optional)<input name="move_out" type="date"></label><label>Room preference<select name="room_type_id"><option value="">Any room type</option></select></label><div id="availability-list" class="availability-list"></div>${textarea("Note for the owner", "note", false)}`, "Send booking request")}</section>${card("Your requests", `<div id="booking-list" class="feature-list"></div>`)}</div>`;
  const f = host.querySelector("#booking-form"),
    typeSel = f.elements.room_type_id,
    branchSel = f.elements.branch_id,
    list = host.querySelector("#availability-list");
  function types() {
    const b = branches.find((x) => x.id === Number(branchSel.value));
    typeSel.innerHTML =
      `<option value="">Any room type</option>` +
      (b?.room_types || [])
        .map(
          (t) =>
            `<option value="${t.id}">${esc(t.label)} · ${money.format(t.monthly_rent)}/mo</option>`,
        )
        .join("");
  }
  async function avail() {
    if (!f.elements.move_in.value) {
      list.innerHTML =
        "<p class=muted>Choose a move-in date to see live availability.</p>";
      return;
    }
    try {
      const q = new URLSearchParams({
        branch_id: branchSel.value,
        move_in: f.elements.move_in.value,
      });
      if (f.elements.move_out.value)
        q.set("move_out", f.elements.move_out.value);
      if (typeSel.value) q.set("room_type_id", typeSel.value);
      const data = await get(`/api/availability?${q}`);
      list.innerHTML = data.beds.length
        ? `<p class="field-hint">${data.beds.length} bed${data.beds.length === 1 ? "" : "s"} available</p><label>Choose a bed<select name="bed_id" required>${data.beds.map((b) => `<option value="${b.bed_id}">Room ${esc(b.room_number)} · ${esc(b.bed_label)} · ${esc(b.room_type.label)}</option>`).join("")}</select></label>`
        : empty("No beds match those dates. Try another date or branch.");
    } catch (e) {
      list.innerHTML = `<p class="form-error">${esc(e.message)}</p>`;
    }
  }
  async function requests() {
    const items = await get("/api/bookings");
    host.querySelector("#booking-list").innerHTML = items.length
      ? items
          .map(
            (b) =>
              `<article class="notice-card"><div class="notice-meta"><span class="tag status-${esc(b.status)}">${esc(bookingStatus(b.status))}</span><time>${date(b.created_at)}</time></div><h3>${b.bed ? `Room ${esc(b.bed.room_number)} · ${esc(b.bed.bed_label)}` : "Room request"}</h3><p>${b.status === "moved_in" ? `Room allocation recorded · move-in ${date(b.move_in)}` : `${date(b.move_in)}${b.move_out ? ` – ${date(b.move_out)}` : " · no move-out date set"}`}</p>${b.decision_note ? `<p class="muted">${esc(b.decision_note)}</p>` : ""}${["requested", "approved"].includes(b.status) ? button("Cancel request", "cancel-booking", b.id) : ""}</article>`,
          )
          .join("")
      : empty("No booking requests yet.");
  }
  types();
  await avail();
  await requests();
  branchSel.addEventListener("change", () => {
    types();
    avail();
  });
  [f.elements.move_in, f.elements.move_out, typeSel].forEach((x) =>
    x.addEventListener("change", avail),
  );
  f.addEventListener("submit", (e) => {
    e.preventDefault();
    run(async () => {
      const d = new FormData(f);
      await post("/api/bookings", {
        branch_id: Number(d.get("branch_id")),
        bed_id: Number(d.get("bed_id")),
        move_in: d.get("move_in"),
        move_out: d.get("move_out") || null,
        note: d.get("note") || "",
      });
      await requests();
      setStatus("Booking request sent to the owner.");
    });
  });
  host.addEventListener("click", (e) => {
    const b = e.target.closest('[data-action="cancel-booking"]');
    if (b)
      run(async () => {
        await post(`/api/bookings/${b.dataset.id}/cancel`);
        await requests();
        setStatus("Booking request cancelled.");
      });
  });
}

export async function init(user) {
  return booking(user);
}
