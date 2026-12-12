/* Shared DOM, API, formatting, and action helpers for the feature screens. */
export function createContext() {
  const host = document.getElementById("feature-app");
  const status = document.getElementById("feature-status");
  const page = document.body.dataset.page;
  const area = document.body.dataset.area;
  const money = new Intl.NumberFormat("en-IN", {
    style: "currency",
    currency: "INR",
    maximumFractionDigits: 0,
  });
  const esc = (v) =>
    String(v ?? "").replace(
      /[&<>"']/g,
      (c) =>
        ({
          "&": "&amp;",
          "<": "&lt;",
          ">": "&gt;",
          '"': "&quot;",
          "'": "&#39;",
        })[c],
    );
  const date = (v) =>
    v
      ? new Date(`${String(v).slice(0, 10)}T00:00:00`).toLocaleDateString(
          "en-IN",
          { day: "numeric", month: "short", year: "numeric" },
        )
      : "—";
  const setStatus = (message, error = false, success = false) => {
    status.hidden = !message;
    status.classList.toggle("feature-error", error);
    status.classList.toggle("feature-success", success);
    status.innerHTML = message ? `<p>${esc(message)}</p>` : "";
  };
  const api = (path, options) => window.SGLData.api(path, options);
  const get = (path) => api(path);
  const post = (path, body = {}) => api(path, { method: "POST", body });
  const patch = (path, body) => api(path, { method: "PATCH", body });
  const remove = (path) => api(path, { method: "DELETE" });
  const button = (label, action, id, cls = "btn btn-secondary btn-small") =>
    `<button class="${cls}" data-action="${action}" data-id="${id}">${label}</button>`;
  const card = (title, content, extra = "") =>
    `<article class="feature-card"><div class="feature-card-head"><h2>${title}</h2>${extra}</div>${content}</article>`;
  const form = (id, fields, submit = "Save") =>
    `<form id="${id}" class="form-stack feature-form">${fields}<p class="form-error" id="${id}-error" role="alert" hidden></p><button class="btn btn-primary" type="submit">${submit}</button></form>`;
  const input = (label, name, type = "text", required = true, attrs = "") =>
    `<label>${label}<input name="${name}" type="${type}" ${required ? "required" : ""} ${attrs}></label>`;
  const textarea = (label, name, required = true) =>
    `<label>${label}<textarea name="${name}" rows="4" ${required ? "required" : ""}></textarea></label>`;
  const empty = (msg) =>
    `<div class="empty-state"><span class="empty-mark">✦</span><p>${msg}</p></div>`;
  const bookingStatus = (value) =>
    ({
      requested: "Waiting for owner",
      approved: "Room reserved",
      moved_in: "Room allocated",
      completed: "Stay completed",
      rejected: "Request declined",
      cancelled: "Cancelled",
    })[value] || String(value).replaceAll("_", " ");
  const run = async (fn) => {
    setStatus("");
    try {
      await fn();
    } catch (e) {
      setStatus(e.message || "Something went wrong. Please try again.", true);
    }
  };
  const failForm = (formEl, e) => {
    const el = formEl.querySelector(".form-error");
    if (el) {
      el.textContent = e.message || "Could not save. Please try again.";
      el.hidden = false;
    }
  };

  return {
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
  };
}
