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

async function payments(user) {
  const owner = user?.role === "owner";
  host.innerHTML = `${owner ? `<div class="action-bar"><form id="generate-rent" class="inline-form"><label>Generate rent for <input name="period" type="month" required></label><button class="btn btn-primary btn-small">Create monthly charges</button></form></div>` : ""}<div class="feature-stats" id="payment-stats"></div><div class="payment-workspace"><section class="feature-card payment-section"><header class="payment-section-head"><div><span class="compare-eyebrow">Rent overview</span><h2>${owner ? "Rent ledger" : "Your rent charges"}</h2><p>${owner ? "Outstanding charges, grouped by resident." : "Each charge and its current due status."}</p></div></header><div id="rent-list" class="charge-list"></div></section><section class="feature-card payment-section"><header class="payment-section-head"><div><span class="compare-eyebrow">Transactions</span><h2>Payment history</h2><p>Recent attempts and their current result.</p></div></header><div id="payment-list" class="payment-timeline"></div></section></div>${owner ? "" : `<dialog id="payment-method-dialog" class="payment-method-dialog"><form id="payment-method-form"><p class="compare-eyebrow">Rent payment</p><h2>Choose a payment method</h2><p class="muted">Select UPI, card or net banking for this payment.</p><fieldset class="payment-method-options"><legend>Payment method</legend><label><input type="radio" name="payment_method" value="upi" checked><span><strong>UPI</strong><small>Pay using a UPI app</small></span></label><label><input type="radio" name="payment_method" value="card"><span><strong>Card</strong><small>Credit or debit card</small></span></label><label><input type="radio" name="payment_method" value="netbanking"><span><strong>Net banking</strong><small>Use your bank’s online service</small></span></label></fieldset><p class="payment-preview-note">Your selected method will open the secure payment checkout. Payment details are entered only with the payment provider.</p><div class="dialog-actions"><button type="button" class="btn btn-secondary" data-close-payment>Cancel</button><button type="submit" class="btn btn-primary">Continue</button></div></form></dialog>`}`;
  const rentList = host.querySelector("#rent-list"),
    payList = host.querySelector("#payment-list"),
    stats = host.querySelector("#payment-stats");
  async function refresh() {
    const [charges, payments] = await Promise.all([
      get("/api/rent"),
      get("/api/payments"),
    ]);
    const unpaid = charges.filter((x) => x.status !== "paid");
    const due = unpaid.reduce((n, x) => n + x.amount, 0),
      paid = charges
        .filter((x) => x.status === "paid")
        .reduce((n, x) => n + x.amount, 0);
    stats.innerHTML = owner
      ? `<div class="stat-card"><span>Outstanding</span><strong>${money.format(due)}</strong><small>${unpaid.length} unpaid charge${unpaid.length === 1 ? "" : "s"}</small></div><div class="stat-card"><span>Collected</span><strong>${money.format(paid)}</strong><small>${charges.filter((x) => x.status === "paid").length} paid charges</small></div><div class="stat-card"><span>Rent charges</span><strong>${charges.length}</strong><small>Across both branches</small></div>`
      : `<div class="stat-card"><span>Outstanding balance</span><strong>${money.format(due)}</strong><small>${unpaid.length ? `${unpaid.length} charge${unpaid.length === 1 ? "" : "s"} to review` : "Account up to date"}</small></div><div class="stat-card"><span>Rent paid</span><strong>${money.format(paid)}</strong><small>${charges.filter((x) => x.status === "paid").length} paid charge${charges.filter((x) => x.status === "paid").length === 1 ? "" : "s"}</small></div><div class="stat-card"><span>Payment attempts</span><strong>${payments.length}</strong><small>Payment attempts</small></div>`;
    charges.sort((a, b) =>
      owner
        ? String(a.due_date).localeCompare(String(b.due_date))
        : String(b.period).localeCompare(String(a.period)),
    );
    rentList.innerHTML = charges.length
      ? charges
          .map(
            (c) =>
              `<article class="charge-card charge-${esc(c.status)}"><div class="charge-card-top"><div><span class="charge-period">${esc(c.period)}</span>${owner ? `<span class="charge-resident">${esc(c.user.name)} · Room ${esc(c.room_number)}</span>` : ""}</div>${`<span class="tag status-${esc(c.status)}">${esc(c.status)}</span>`}</div><div class="charge-card-bottom"><div><strong>${money.format(c.amount)}</strong><small>${c.status === "paid" ? `Paid ${date(c.paid_at)}` : `Due ${date(c.due_date)}`}</small></div>${owner && c.status !== "paid" ? button("Record offline payment", "record-cash", c.id) : !owner && c.status !== "paid" ? button("Choose payment method", "checkout", c.id, "btn btn-primary btn-small") : c.status === "paid" ? `<a class="btn btn-secondary btn-small" href="/api/rent/${c.id}/receipt">Get receipt</a>` : ""}</div></article>`,
          )
          .join("")
      : empty("No rent charges have been added yet.");
    payList.innerHTML = payments.length
      ? payments
          .map(
            (p, index) =>
              `<article class="timeline-item"><span class="timeline-rail ${esc(p.status)}" aria-hidden="true">${p.status === "success" ? "✓" : p.status === "failed" ? "!" : "·"}</span><div class="timeline-card"><div class="timeline-head"><div><strong>${money.format(p.amount)}</strong><span>${esc(p.period)} · ${p.payment_method === "upi" ? "UPI" : p.payment_method === "card" ? "Card" : p.payment_method === "netbanking" ? "Net banking" : p.provider === "cash" ? "Cash / bank transfer" : "Online"}</span></div><span class="tag status-${esc(p.status)}">${esc(p.status)}</span></div><div class="timeline-meta"><span>${date(p.created_at)}</span><span>${p.provider === "mock" ? "Online payment" : p.provider === "razorpay" ? "Online payment" : esc(p.provider)}</span>${p.failure_reason ? `<span class="timeline-failure">${esc(p.failure_reason)}</span>` : ""}</div>${p.status === "pending" && !owner && p.provider === "mock" ? `<div class="mock-choice"><span>Payment attempt started</span><div>${button("Confirm payment", "complete-success", p.id, "btn btn-primary btn-small")}${button("Cancel attempt", "complete-failure", p.id, "btn btn-secondary btn-small")}</div></div>` : p.status === "pending" && !owner ? `<p class="muted">Payment not completed. You can retry from your rent charges.</p>` : ""}</div></article>`,
          )
          .join("")
      : empty(
          "Your payment history will appear here when a payment is started.",
        );
  }
  await refresh();
  const rentGenerationForm = host.querySelector("#generate-rent");
  if (rentGenerationForm) {
    const monthInput = rentGenerationForm.elements.period;
    const now = new Date();
    monthInput.value = `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, "0")}`;
    rentGenerationForm.addEventListener("submit", async (e) => {
      e.preventDefault();
      const submit = rentGenerationForm.querySelector("button");
      submit.disabled = true;
      try {
        const period = monthInput.value;
        const result = await post("/api/rent/generate", { period });
        await refresh();
        if (result.created) {
          setStatus(
            `Added ${result.created} rent charge${result.created === 1 ? "" : "s"} for ${period}.`,
            false,
            true,
          );
        } else if (result.total) {
          setStatus(
            `Rent charges for ${period} are already in the ledger. No duplicates were added (${result.total} charge${result.total === 1 ? "" : "s"}).`,
            false,
            true,
          );
        } else {
          setStatus(
            `No rent charges were created for ${period} because no resident stays overlap that month.`,
            false,
            false,
          );
        }
      } catch (error) {
        setStatus(error.message || "Could not generate rent charges.", true);
      } finally {
        submit.disabled = false;
      }
    });
  }
  const methodDialog = host.querySelector("#payment-method-dialog");
  methodDialog
    ?.querySelector("[data-close-payment]")
    .addEventListener("click", () => methodDialog.close());
  methodDialog?.querySelector("form").addEventListener("submit", (e) => {
    e.preventDefault();
    run(async () => {
      const method = new FormData(e.currentTarget).get("payment_method");
      const payment = await post("/api/payments/checkout", {
        rent_charge_id: Number(methodDialog.dataset.chargeId),
        payment_method: method,
      });
      methodDialog.close();
      if (payment.payment_mode === "razorpay") {
        const result = await window.SGLPayments.openGateway(
          payment,
          payment.id,
          api,
        );
        if (result) {
          setStatus("Payment confirmed and rent updated.");
        } else {
          setStatus(
            "Payment window closed. No rent payment was recorded.",
            true,
          );
        }
      } else {
        setStatus("Payment attempt created. Continue from Payment history.");
      }
      await refresh();
    });
  });
  host.addEventListener("click", (e) => {
    const b = e.target.closest("[data-action]");
    if (!b) return;
    if (b.dataset.action === "checkout") {
      methodDialog.dataset.chargeId = b.dataset.id;
      methodDialog.showModal();
      return;
    }
    run(async () => {
      const id = b.dataset.id;
      if (b.dataset.action === "record-cash") {
        await post(`/api/rent/${id}/record-cash`);
        setStatus("Offline payment recorded.");
      }
      if (
        b.dataset.action === "complete-success" ||
        b.dataset.action === "complete-failure"
      ) {
        const outcome =
          b.dataset.action === "complete-success" ? "success" : "failure";
        const p = await post(`/api/payments/${id}/mock-complete`, {
          outcome,
        });
        setStatus(p.notice || `Payment ${outcome}.`);
      }
      await refresh();
    });
  });
}

export async function init(user) {
  return payments(user);
}
