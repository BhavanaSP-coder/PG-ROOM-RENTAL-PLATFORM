/*
  data.js
  ---------------------------------------------------------------
  The ONE place the pages ask for data.

  When the site is served by the backend (http://localhost:8000), every
  function here calls the API under /api. The session cookie is sent
  automatically; JavaScript never sees it (it is HttpOnly).

  When the backend is not running (for example when index.html is opened
  straight from the folder), the public pages fall back to the sample data
  in sample-data.js, so the starter still works without Python.

  The API sends snake_case JSON; toPageBranch() turns a branch into the
  shape app.js already used for the sample data, so app.js barely changed.
*/
(function () {
  "use strict";

  let apiAvailable = null; // null = not checked yet

  class ApiError extends Error {
    constructor(status, message) {
      super(message);
      this.status = status;
    }
  }

  async function api(path, options = {}) {
    const init = { credentials: "same-origin", headers: {}, ...options };
    if (options.body !== undefined) {
      init.headers["Content-Type"] = "application/json";
      init.body = JSON.stringify(options.body);
    }
    const response = await fetch(path, init);
    if (response.status === 204) return null;
    const data = await response.json().catch(() => null);
    if (!response.ok) {
      let message = `Request failed (${response.status})`;
      if (data && typeof data.detail === "string") message = data.detail;
      else if (data && Array.isArray(data.detail)) message = data.detail.map((d) => d.msg).join(". ");
      throw new ApiError(response.status, message);
    }
    return data;
  }

  async function hasApi() {
    if (apiAvailable !== null) return apiAvailable;
    if (location.protocol === "file:") return (apiAvailable = false);
    try {
      const response = await fetch("/api/health", { credentials: "same-origin" });
      apiAvailable = response.ok;
    } catch (error) {
      apiAvailable = false;
    }
    return apiAvailable;
  }

  function toPageBranch(b) {
    const typeKey = Object.fromEntries(b.room_types.map((t) => [t.id, t.key]));
    return {
      id: b.slug,
      apiId: b.id,
      name: b.name,
      number: b.number,
      summary: b.summary,
      address: b.address,
      meals: b.meals,
      roomTypes: b.room_types.map((t) => ({
        key: t.key, label: t.label, bedsPerRoom: t.beds_per_room, rent: t.monthly_rent, deposit: t.deposit, ac: t.has_ac,
      })),
      amenities: b.amenities,
      facilities: b.facilities,
      houseRules: b.house_rules,
      rooms: b.rooms.map((r) => ({
        number: r.number, floor: r.floor, type: typeKey[r.room_type_id], beds: r.beds.map((bed) => bed.status),
      })),
    };
  }

  window.SGLPayments = {
    async openGateway(checkout, paymentRecordId, api) {
      if (!window.Razorpay) await new Promise((resolve, reject) => {
        const script = document.createElement("script"); script.src = "https://checkout.razorpay.com/v1/checkout.js";
        script.onload = resolve; script.onerror = () => reject(new Error("Could not load the secure payment window."));
        document.head.append(script);
      });
      return new Promise((resolve, reject) => {
        const gateway = new window.Razorpay({
          key: checkout.key_id, amount: checkout.amount_paise, currency: checkout.currency,
          name: "SGL PG", description: `Rent for ${checkout.period}`,
          order_id: checkout.order_id,
          prefill: { name: checkout.resident_name, email: checkout.resident_email, contact: checkout.resident_phone || "" },
          theme: { color: "#1c5146" },
          handler: async result => {
            try {
              const verified = await api("/api/payments/razorpay/verify", { method: "POST", body: {
                payment_record_id: paymentRecordId, razorpay_order_id: result.razorpay_order_id,
                razorpay_payment_id: result.razorpay_payment_id, razorpay_signature: result.razorpay_signature
              }});
              resolve(verified);
            } catch (error) { reject(error); }
          },
          modal: { ondismiss: () => resolve(null) }
        });
        gateway.on("payment.failed", event => reject(new Error(event.error?.description || "Payment was not completed.")));
        gateway.open();
      });
    }
  };

  window.SGLData = {
    ApiError,
    api,
    hasApi,

    async getBranches() {
      if (!(await hasApi())) return window.SGL_SAMPLE.branches;
      return (await api("/api/branches")).map(toPageBranch);
    },

    async getBranch(id) {
      const branches = await this.getBranches();
      return branches.find((branch) => branch.id === id || branch.apiId === id) || null;
    },

    // Sample stay for the resident preview when the backend is not running.
    async getResidentPreview() {
      return window.SGL_SAMPLE.residentPreview;
    },

    // ---- sign in (backend only) ----
    async me() {
      if (!(await hasApi())) return null;
      return (await api("/api/auth/session")).user;
    },

    async login(email, password) {
      return api("/api/auth/login", { method: "POST", body: { email, password } });
    },

    async register(name, email, phone, password) {
      return api("/api/auth/register", { method: "POST", body: { name, email, phone: phone || "", password } });
    },

    async logout() {
      return api("/api/auth/logout", { method: "POST" });
    },

    async getRent() {
      return api("/api/rent");
    },
  };
})();
