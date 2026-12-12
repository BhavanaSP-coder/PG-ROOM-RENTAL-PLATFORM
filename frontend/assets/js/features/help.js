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

async function help(user) {
  const owner = user?.role === "owner";
  const categoryOptions =
    '<option value="maintenance">Room maintenance</option><option value="food">Food and meals</option><option value="cleanliness">Cleanliness</option><option value="payment">Payment or rent</option><option value="general">Other</option>';
  const fields = `<label>Category<select name="category" required>${categoryOptions}</select></label>${input("Short topic", "topic", "text", true, 'maxlength="150" placeholder="For example, leaking bathroom tap"')}${textarea("Describe the issue", "message")}<label>Urgency<select name="priority"><option value="normal">Normal</option><option value="high">High</option><option value="low">Low</option></select></label><label>Photo (optional)<input name="photo" type="file" accept="image/jpeg,image/png,image/webp"><small>JPG, PNG or WebP · up to 1.4 MB</small></label>`;
  host.innerHTML = `<div class="feature-layout ${owner ? "single" : ""}">${owner ? "" : card("Send a complaint", form("support-form", fields, "Send to the owner"))}${card(owner ? "Resident complaints" : "Your requests", `<div id="support-list" class="feature-list"></div>`)}</div>`;
  const list = host.querySelector("#support-list");
  const categoryName = {
    maintenance: "Room maintenance",
    food: "Food and meals",
    cleanliness: "Cleanliness",
    payment: "Payment or rent",
    general: "Other",
  };
  const readPhoto = (file) =>
    new Promise((resolve, reject) => {
      const reader = new FileReader();
      reader.onload = () => resolve(reader.result);
      reader.onerror = () => reject(new Error("Could not read that image."));
      reader.readAsDataURL(file);
    });
  async function refresh() {
    const items = await get("/api/support");
    list.innerHTML = items.length
      ? items
          .map(
            (r) =>
              `<article class="request-card"><div class="notice-meta"><span class="tag">${esc(categoryName[r.category] || r.category)} · ${esc(r.priority || "normal")} priority</span><span class="tag status-${esc(r.status)}">${esc(r.status.replace("_", " "))}</span><time>${date(r.updated_at)}</time></div><h3>${esc(r.topic)}</h3>${owner ? `<p class="muted">${esc(r.user.name)}</p>` : ""}<p>${esc(r.message)}</p>${r.has_photo ? `<a class="wf-photo-link" href="/api/support/${r.id}/photo" target="_blank" rel="noopener">View attached photo</a>` : ""}${r.assigned_to ? `<p class="muted">Assigned to ${esc(r.assigned_to)}</p>` : ""}${(r.replies || []).map((x) => `<div class="reply ${x.from_owner ? "owner-reply" : ""}"><strong>${esc(x.author)}</strong><p>${esc(x.message)}</p><small>${date(x.created_at)}</small></div>`).join("")}${owner ? `<form class="reply-form form-stack" data-reply="${r.id}"><label>Reply<textarea name="message" rows="2" placeholder="Optional if changing status or assignment"></textarea></label><label>Assigned to<input name="assigned_to" value="${esc(r.assigned_to || "")}" maxlength="120" placeholder="Staff member"></label><label class="status-select">Update status<select name="status"><option value="open" ${r.status === "open" ? "selected" : ""}>Open</option><option value="in_progress" ${r.status === "in_progress" ? "selected" : ""}>In progress</option><option value="resolved" ${r.status === "resolved" ? "selected" : ""}>Resolved</option></select></label><button class="btn btn-secondary btn-small" type="submit">Save update</button></form>` : `${r.status !== "resolved" ? `<form class="reply-form form-stack" data-reply="${r.id}"><label>Follow up<textarea name="message" rows="2" required></textarea></label><button class="btn btn-secondary btn-small">Send follow-up</button></form>` : ""}`}</article>`,
          )
          .join("")
      : empty(
          owner
            ? "No resident complaints have been submitted."
            : "No requests yet. Use the form to send a message to the owner.",
        );
  }
  await refresh();
  host.querySelector("#support-form")?.addEventListener("submit", (e) => {
    e.preventDefault();
    const f = e.currentTarget;
    run(async () => {
      const d = new FormData(f),
        file = f.elements.photo.files[0];
      let photo_data = null;
      if (file) {
        if (file.size > 1_400_000)
          throw new Error("Choose an image smaller than 1.4 MB.");
        photo_data = await readPhoto(file);
      }
      await post("/api/support", {
        topic: d.get("topic"),
        category: d.get("category"),
        priority: d.get("priority"),
        message: d.get("message"),
        photo_data,
      });
      f.reset();
      await refresh();
      setStatus("Your complaint was sent to the owner.", false, true);
    }).catch((err) => failForm(f, err));
  });
  host.addEventListener("submit", (e) => {
    const f = e.target.closest("form[data-reply]");
    if (!f) return;
    e.preventDefault();
    run(async () => {
      const d = new FormData(f),
        id = f.dataset.reply,
        messageText = String(d.get("message") || "").trim();
      if (owner) {
        if (messageText)
          await post(`/api/support/${id}/replies`, { message: messageText });
        const current = f.querySelector('[name="status"]').value;
        await patch(`/api/support/${id}`, {
          status: messageText && current === "open" ? "in_progress" : current,
          assigned_to: d.get("assigned_to"),
        });
      } else if (messageText) {
        await post(`/api/support/${id}/replies`, { message: messageText });
      }
      await refresh();
      setStatus("Request updated.", false, true);
    }).catch((err) => setStatus(err.message, true));
  });
}

export async function init(user) {
  return help(user);
}
