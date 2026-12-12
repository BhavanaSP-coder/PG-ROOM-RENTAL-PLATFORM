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

async function announcements(user) {
  const owner = user?.role === "owner";
  host.innerHTML = `<div class="feature-layout ${owner ? "" : "single"}">${owner ? card("Share a notice", form("announcement-form", input("Headline", "title") + textarea("Message", "body") + `<label>Audience<select name="branch_id"><option value="">Both branches</option></select></label>`, "Publish notice")) : ""}${card(owner ? "Recent notices" : "Notices for your stay", `<div id="announcement-list" class="feature-list"></div>`)}</div>`;
  const branches = await get("/api/branches");
  const sel = host.querySelector('[name="branch_id"]');
  if (sel)
    branches.forEach((b) =>
      sel.insertAdjacentHTML(
        "beforeend",
        `<option value="${b.id}">${esc(b.name)}</option>`,
      ),
    );
  const list = host.querySelector("#announcement-list");
  async function refresh() {
    const items = await get("/api/announcements");
    list.innerHTML = items.length
      ? items
          .map(
            (a) =>
              `<article class="notice-card"><div class="notice-meta"><span class="tag">${esc(a.audience)}</span><time>${date(a.created_at)}</time></div><h3>${esc(a.title)}</h3><p>${esc(a.body)}</p>${owner ? button("Remove notice", "delete-announcement", a.id) : ""}</article>`,
          )
          .join("")
      : empty("No notices have been posted yet.");
  }
  await refresh();
  host.querySelector("#announcement-form")?.addEventListener("submit", (e) => {
    e.preventDefault();
    run(async () => {
      const f = e.currentTarget;
      const d = new FormData(f);
      await post("/api/announcements", {
        title: d.get("title"),
        body: d.get("body"),
        branch_id: d.get("branch_id") ? Number(d.get("branch_id")) : null,
      });
      f.reset();
      await refresh();
      setStatus("Notice published.");
    }).catch((err) => failForm(e.currentTarget, err));
  });
  host.addEventListener("click", (e) => {
    const b = e.target.closest('[data-action="delete-announcement"]');
    if (b)
      run(async () => {
        await remove(`/api/announcements/${b.dataset.id}`);
        await refresh();
        setStatus("Notice removed.");
      });
  });
}

export async function init(user) {
  return announcements(user);
}
