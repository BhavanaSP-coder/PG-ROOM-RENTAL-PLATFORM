/*
  app.js
  ---------------------------------------------------------------
  Shared code for every page:
    1. builds the header (navigation, sign out) and footer
    2. checks sign-in on the resident and owner pages (the server checks again on every request)
    3. draws the parts of a page that use data:
       the bed board, branch panels, comparison tables and dashboards
    4. handles the sign-in form

  Each page's <body> says where it is:
    data-area="public" | "resident" | "admin"   which navigation to show
    data-page="..."                              which nav link is the current page
    data-root="" or "../"                        path back to the frontend folder

  Data comes from data.js: the backend API when it is running, otherwise
  the sample data in sample-data.js.
*/
(function () {
  "use strict";

  const body = document.body;
  const ROOT = body.dataset.root || "";
  const AREA = body.dataset.area || "public";
  const PAGE = body.dataset.page || "";
  let LIVE = false; // true when data comes from the backend
  let USER = null; // the signed-in user, if any

  // ------------------------------------------------------------------
  // Navigation for the three areas of the site
  // ------------------------------------------------------------------
  const NAV = {
    public: [
      ["home", "index.html", "Home"],
      ["branches", "branches.html", "Compare branches"],
      ["menu", "food-menu.html", "Food menu"],
      ["booking", "booking.html", "Book a room"],
      ["login", "login.html", "Sign in"],
    ],
    resident: [
      ["dashboard", "resident/index.html", "Dashboard"],
      ["requests", "resident/requests.html", "Requests & visitors"],
      ["menu", "food-menu.html", "Food menu"],
      ["payments", "resident/payments.html", "Rent and payments"],
      ["announcements", "resident/announcements.html", "Announcements"],
      ["help", "resident/help.html", "Help center"],
      ["profile", "resident/profile.html", "My profile"],
      ["site", "index.html", "Back to site"],
    ],
    admin: [
      ["dashboard", "admin/index.html", "Dashboard"],
      ["operations", "admin/operations.html", "Operations"],
      ["reports", "admin/reports.html", "Reports"],
      ["menu", "food-menu.html", "Food menu"],
      ["rooms", "admin/rooms.html", "Rooms and prices"],
      ["residents", "admin/residents.html", "Residents"],
      ["bookings", "admin/bookings.html", "Bookings"],
      ["payments", "admin/payments.html", "Payments"],
      ["announcements", "admin/announcements.html", "Announcements"],
      ["help", "admin/help.html", "Help requests"],
      ["site", "index.html", "Back to site"],
    ],
  };
  const AREA_BADGE = { resident: "Resident area", admin: "Owner area" };
  const AREA_ROLE = { resident: "resident", admin: "owner" };
  const HOME_FOR_ROLE = { resident: "resident/index.html", owner: "admin/index.html" };

  // ------------------------------------------------------------------
  // Small helpers
  // ------------------------------------------------------------------
  function esc(value) {
    // Escape text before putting it into HTML (important once data comes from users).
    return String(value).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  }

  const rupeeFormat = new Intl.NumberFormat("en-IN", { style: "currency", currency: "INR", maximumFractionDigits: 0 });
  function rupees(amount) {
    return rupeeFormat.format(amount);
  }

  function countBeds(branch) {
    const counts = { rooms: branch.rooms.length, beds: 0, vacant: 0, occupied: 0, maintenance: 0 };
    branch.rooms.forEach((room) => {
      room.beds.forEach((status) => {
        counts.beds += 1;
        counts[status] += 1;
      });
    });
    counts.occupancy = counts.beds ? Math.round((counts.occupied / counts.beds) * 100) : 0;
    return counts;
  }

  function roomType(branch, key) {
    return branch.roomTypes.find((type) => type.key === key) || { label: key };
  }

  function rentFrom(branch) {
    return Math.min(...branch.roomTypes.map((type) => type.rent));
  }

  function plural(n, one, many) {
    return `${n} ${n === 1 ? one : many}`;
  }

  function bedCells(room, startIndex) {
    return room.beds
      .map((status, i) => `<span class="bed ${status}" style="--delay:${(startIndex + i) * 8}ms"></span>`)
      .join("");
  }

  function fill(id, html) {
    const target = document.getElementById(id);
    if (target) target.innerHTML = html;
    return target;
  }

  // ------------------------------------------------------------------
  // 1. Header and footer
  // ------------------------------------------------------------------
  function renderHeader() {
    let links = (NAV[AREA] || NAV.public)
      .map(([key, path, label]) => {
        if (key === "login" && USER) {
          path = HOME_FOR_ROLE[USER.role];
          label = "My dashboard";
        }
        const current = key === PAGE ? ' aria-current="page"' : "";
        return `<a href="${ROOT}${path}"${current}>${esc(label)}</a>`;
      })
      .join("");
    if (USER) links += `<button type="button" class="nav-signout" id="sign-out">Sign out</button>`;
    const badge = AREA_BADGE[AREA] ? `<span class="area-badge">${AREA_BADGE[AREA]}</span>` : "";
    const notice = LIVE
      ? `<strong>Welcome to SGL.</strong> Availability is connected to the live system. Choose UPI, card or net banking from your payment options.`
      : `<strong>Availability is temporarily unavailable.</strong> Start the site server to load current room information.`;
    fill(
      "site-header",
      `<div class="starter-notice">${notice}</div>
       <header class="site-header"><div class="wrap">
         <a class="brand" href="${ROOT}index.html" aria-label="SGL home">
           <span class="brand-plate">SGL</span>
           <span class="brand-name">PG rentals<small>Two branches, one owner</small></span>
         </a>
         ${badge}
         <nav class="main-nav" aria-label="Main">${links}</nav>
       </div></header>`
    );
    const signOut = document.getElementById("sign-out");
    if (signOut) {
      signOut.addEventListener("click", async () => {
        try {
          await window.SGLData.logout();
        } finally {
          window.location.href = `${ROOT}login.html`;
        }
      });
    }
  }

  function renderFooter() {
    fill(
      "site-footer",
      `<footer class="site-footer"><div class="wrap">
         <p>SGL PG stays</p>
         <p>${LIVE ? "A comfortable place to land, with the details of your stay in one place." :
           "A comfortable place to land, with the details of your stay in one place."}</p>
       </div></footer>`
    );
  }

  // ------------------------------------------------------------------
  // 2. Bed board (landing page hero)
  // ------------------------------------------------------------------
  function renderBedBoard(branches) {
    let index = 0;
    const columns = branches
      .map((branch) => {
        const c = countBeds(branch);
        const rooms = branch.rooms
          .map((room) => {
            const html = `<li class="room">${bedCells(room, index)}</li>`;
            index += room.beds.length;
            return html;
          })
          .join("");
        return `<div class="board-branch">
            <div class="board-head">
              <span class="number-plate small" aria-hidden="true">${branch.number}</span>
              <h3>${esc(branch.name)}</h3>
              <span class="free">${plural(c.vacant, "bed free", "beds free")}</span>
            </div>
            <ul class="beds" aria-hidden="true">${rooms}</ul>
            <p class="sr-only">${esc(branch.name)}: ${c.beds} beds. ${c.vacant} free, ${c.occupied} occupied,
              ${c.maintenance} under maintenance.</p>
          </div>`;
      })
      .join("");

    const totals = branches.map(countBeds).reduce(
      (sum, c) => ({ vacant: sum.vacant + c.vacant, occupied: sum.occupied + c.occupied, maintenance: sum.maintenance + c.maintenance }),
      { vacant: 0, occupied: 0, maintenance: 0 }
    );
    fill(
      "bed-board",
      `<p class="board-title">Every block is one bed. These are the beds at both branches right now.</p>
       <div class="board-branches">${columns}</div>
       <figcaption>
         <ul class="legend">
           <li><span class="bed vacant" aria-hidden="true"></span>Free: ${totals.vacant}</li>
           <li><span class="bed occupied" aria-hidden="true"></span>Occupied: ${totals.occupied}</li>
           <li><span class="bed maintenance" aria-hidden="true"></span>Under maintenance: ${totals.maintenance}</li>
         </ul>
       </figcaption>`
    );
  }

  // ------------------------------------------------------------------
  // 3. Branch panels (landing page)
  // ------------------------------------------------------------------
  function directionsUrl(address) { return `https://www.google.com/maps/dir/?api=1&destination=${encodeURIComponent(address)}`; }

  function renderBranchPanels(branches) {
    fill(
      "branch-panels",
      branches
        .map((branch) => {
          const c = countBeds(branch);
          const types = branch.roomTypes.map((t) => `<li>${esc(t.label)}</li>`).join("");
          const amenities = branch.amenities.slice(0, 5).map((a) => `<li>${esc(a)}</li>`).join("");
          const highlights = [...branch.facilities.filter((x) => /lift|balcony|biometric|terrace|gym/i.test(x)), ...branch.houseRules.filter((x) => /no curfew/i.test(x))];
          return `<article class="branch-panel" aria-labelledby="${branch.id}-title">
              <div class="branch-title">
                <span class="number-plate" aria-hidden="true">${branch.number}</span>
                <h3 id="${branch.id}-title">${esc(branch.name)}</h3>
              </div>
              <p class="branch-summary">${esc(branch.summary)}</p>
              <p class="branch-address">${esc(branch.address)}</p><a class="map-directions" href="${directionsUrl(branch.address)}" target="_blank" rel="noopener noreferrer">Get directions in Google Maps <span aria-hidden="true">↗</span></a>
              <ul class="inline-list branch-highlights" aria-label="Branch features">${highlights.map((x) => `<li>${esc(x)}</li>`).join("")}</ul>
              <dl class="facts">
                <div><dt>Rent from</dt><dd class="big">${rupees(rentFrom(branch))}<span class="muted"> /month</span></dd></div>
                <div><dt>Free beds today</dt><dd class="big">${c.vacant} <span class="muted">of ${c.beds}</span></dd></div>
                <div><dt>Meals</dt><dd>${esc(branch.meals)}</dd></div>
                <div><dt>Rooms</dt><dd><ul class="inline-list">${types}</ul></dd></div>
              </dl>
              <ul class="inline-list" aria-label="Some amenities">${amenities}</ul>
            </article>`;
        })
        .join("")
    );
  }

  function renderBranchMap(branches) {
    const host = document.getElementById("branch-map"); if (!host || !branches.length) return;
    let selected = 0;
    const draw = () => {
      const b = branches[selected];
      const mapUrl = `https://maps.google.com/maps?q=${encodeURIComponent(b.address)}&output=embed`;
      const routeUrl = directionsUrl(b.address);
      host.innerHTML = `<div class="branch-map-heading"><div><p class="gallery-kicker">Find SGL</p><h2 id="branch-map-title">Choose a branch, open directions</h2><p>View the location and start a route in Google Maps.</p></div><div class="branch-map-picks" role="group" aria-label="Choose a branch">${branches.map((x,i)=>`<button type="button" class="branch-map-pick ${i===selected?"is-active":""}" aria-pressed="${i===selected}" data-map-branch="${i}"><span>Branch ${x.number}</span><strong>${esc(x.name)}</strong></button>`).join("")}</div></div><div class="branch-map-layout"><div class="branch-map-frame"><iframe title="Map showing ${esc(b.name)}" src="${mapUrl}" loading="lazy" referrerpolicy="no-referrer-when-downgrade" allowfullscreen></iframe></div><aside class="branch-map-info"><span class="compare-eyebrow">SGL branch ${b.number}</span><h3>${esc(b.name)}</h3><p>${esc(b.address)}</p><ul>${[...b.facilities,...b.amenities].slice(0,5).map(item=>`<li>${esc(item)}</li>`).join("")}</ul><a class="btn btn-primary" href="${routeUrl}" target="_blank" rel="noopener noreferrer">Get directions <span aria-hidden="true">↗</span></a></aside></div>`;
      host.querySelectorAll("[data-map-branch]").forEach(btn=>btn.addEventListener("click",()=>{selected=Number(btn.dataset.mapBranch);draw();host.querySelector(`[data-map-branch="${selected}"]`)?.focus();}));
    }; draw();
  }

  // ------------------------------------------------------------------
  // 4. Branch comparison cards
  // ------------------------------------------------------------------
  function renderCompare(branches, variant) {
    const full = variant === "full";
    return `<div class="visual-comparison ${full ? "comparison-full" : "comparison-short"}">${branches.map((branch) => {
      const c = countBeds(branch);
      const types = branch.roomTypes.map((type) => {
        const free = branch.rooms.filter((room) => room.type === type.key).reduce((n, room) => n + room.beds.filter((bed) => bed === "vacant").length, 0);
        return `<article class="compare-room-card"><div><h4>${esc(type.label)}</h4><p>${type.bedsPerRoom} beds per room · ${type.ac ? "AC" : "Non-AC"}</p></div><strong>${rupees(type.rent)}<small>/month</small></strong>${full ? `<span class="compare-room-meta">${free} free · ${rupees(type.deposit)} deposit</span>` : ""}</article>`;
      }).join("");
      const amenities = branch.amenities.map((x) => `<li>${esc(x)}</li>`).join("");
      const facilities = branch.facilities.map((x) => `<li>${esc(x)}</li>`).join("");
      const rules = branch.houseRules.map((x) => `<li>${esc(x)}</li>`).join("");
      return `<article class="compare-profile">
        <header class="compare-profile-head"><span class="number-plate">${branch.number}</span><div><p class="compare-eyebrow">SGL branch ${branch.number}</p><h3>${esc(branch.name)}</h3></div><span class="compare-live"><i aria-hidden="true"></i>${c.vacant} free</span></header>
        <p class="compare-address">${esc(branch.address)}</p><a class="map-directions" href="${directionsUrl(branch.address)}" target="_blank" rel="noopener noreferrer">Open route in Google Maps <span aria-hidden="true">↗</span></a>
        <div class="compare-price"><span>Starting monthly rent</span><strong>${rupees(rentFrom(branch))}</strong><small>per bed · deposit is one month’s rent</small></div>
        <div class="compare-metrics"><div><strong>${c.vacant}</strong><span>Free beds</span></div><div><strong>${c.rooms}</strong><span>Rooms</span></div><div><strong>${c.occupancy}%</strong><span>Occupied</span></div></div>
        <div class="compare-detail"><span class="compare-detail-icon" aria-hidden="true">◷</span><div><strong>Meals</strong><p>${esc(branch.meals)}</p></div></div>
        <section class="compare-section"><h4>Room options</h4><div class="compare-room-list">${types}</div></section>
        ${full ? `<section class="compare-section"><h4>Included amenities</h4>${amenities ? `<ul class="compare-tags">${amenities}</ul>` : `<p class="muted">Contact the owner for current details.</p>`}</section>
        <section class="compare-section"><h4>Facilities</h4>${facilities ? `<ul class="compare-tags">${facilities}</ul>` : `<p class="muted">Contact the owner for current details.</p>`}</section>
        <section class="compare-section"><h4>House rules</h4>${rules ? `<ul class="compare-rules">${rules}</ul>` : `<p class="muted">Contact the owner for current details.</p>`}</section>` : `<section class="compare-section"><h4>Popular features</h4>${amenities ? `<ul class="compare-tags">${amenities.slice(0,5)}</ul>` : `<p class="muted">Ask us about amenities.</p>`}</section>`}
        <a class="btn ${full ? "btn-primary" : "btn-secondary"} compare-cta" href="${full ? "booking.html" : "branches.html"}">${full ? "Request a room" : "Explore branch details"}</a>
      </article>`;
    }).join("")}</div>`;
  }

  // ------------------------------------------------------------------
  // 5. Room type pricing cards
  // ------------------------------------------------------------------
  function renderRoomTypes(branches) {
    fill("room-types", branches.map((branch) => `<section class="room-type-branch"><header><span class="number-plate small">${branch.number}</span><div><p class="compare-eyebrow">Branch ${branch.number}</p><h3>${esc(branch.name)}</h3></div></header><div class="room-type-grid">${branch.roomTypes.map((type) => {
      const free = branch.rooms.filter((room) => room.type === type.key).reduce((n, room) => n + room.beds.filter((bed) => bed === "vacant").length, 0);
      return `<article class="room-price-card"><div class="room-price-top"><span class="tag">${type.ac ? "Air-conditioned" : "Standard"}</span><span class="room-price-free">${free} free</span></div><h4>${esc(type.label)}</h4><p>${type.bedsPerRoom} beds per room</p><div class="room-price-amount">${rupees(type.rent)}<small>/ bed / month</small></div><div class="room-price-deposit">Deposit <strong>${rupees(type.deposit)}</strong></div></article>`;
    }).join("")}</div></section>`).join(""));
  }

  // ------------------------------------------------------------------
  // 6. Owner dashboard preview (admin/index.html)
  // ------------------------------------------------------------------
  function renderAdminSummary(branches) {
    const rows = branches.map((branch) => ({ name: branch.name, ...countBeds(branch) }));
    const total = rows.reduce(
      (sum, r) => ({
        rooms: sum.rooms + r.rooms, beds: sum.beds + r.beds, occupied: sum.occupied + r.occupied,
        vacant: sum.vacant + r.vacant, maintenance: sum.maintenance + r.maintenance,
      }),
      { rooms: 0, beds: 0, occupied: 0, vacant: 0, maintenance: 0 }
    );
    total.occupancy = Math.round((total.occupied / total.beds) * 100);
    const line = (r, name) => `<td>${name}</td><td>${r.rooms}</td><td>${r.beds}</td><td>${r.occupied}</td>
        <td>${r.vacant}</td><td>${r.maintenance}</td>
        <td><span class="occ"><span class="occ-bar" aria-hidden="true"><span style="width:${r.occupancy}%"></span></span>${r.occupancy}%</span></td>`;
    fill(
      "admin-summary",
      `<table class="summary-table">
         <caption class="sr-only">Rooms and beds in both branches</caption>
         <thead><tr><th scope="col">Branch</th><th scope="col">Rooms</th><th scope="col">Beds</th><th scope="col">Occupied</th>
           <th scope="col">Free</th><th scope="col">Maintenance</th><th scope="col">Occupancy</th></tr></thead>
         <tbody>${rows.map((r) => `<tr>${line(r, esc(r.name))}</tr>`).join("")}</tbody>
         <tfoot><tr>${line(total, "Both branches")}</tr></tfoot>
       </table>`
    );
  }

  function renderAdminRooms(branches) {
    fill(
      "admin-rooms",
      branches
        .map((branch) => {
          const floors = [...new Set(branch.rooms.map((room) => room.floor))];
          const floorHtml = floors
            .map((floor) => {
              const tiles = branch.rooms
                .filter((room) => room.floor === floor)
                .map((room) => {
                  const free = room.beds.filter((s) => s === "vacant").length;
                  const maint = room.beds.includes("maintenance");
                  const state = maint ? "under maintenance" : free ? plural(free, "bed free", "beds free") : "full";
                  return `<li class="room-tile${free ? " has-free" : ""}">
                      <span class="no">${esc(room.number)}</span>
                      <span class="type">${esc(roomType(branch, room.type).label)}</span>
                      <span class="room" aria-hidden="true">${bedCells(room, 0)}</span>
                      <span class="sr-only">${state}</span>
                    </li>`;
                })
                .join("");
              return `<p class="floor-label">Floor ${floor}</p><ul class="room-grid">${tiles}</ul>`;
            })
            .join("");
          return `<section class="panel" aria-labelledby="${branch.id}-rooms">
              <div class="branch-title"><span class="number-plate small" aria-hidden="true">${branch.number}</span>
                <h3 id="${branch.id}-rooms">${esc(branch.name)} rooms</h3></div>
              ${floorHtml}
            </section>`;
        })
        .join("")
    );
  }

  // ------------------------------------------------------------------
  // 7. Resident dashboard preview (resident/index.html)
  // ------------------------------------------------------------------
  function nextDueDate(day) {
    const today = new Date();
    let due = new Date(today.getFullYear(), today.getMonth(), day);
    if (today.getDate() > day) due = new Date(today.getFullYear(), today.getMonth() + 1, day);
    return due.toLocaleDateString("en-IN", { day: "numeric", month: "long" });
  }

  async function renderResidentStay() {
    const stay = await window.SGLData.getResidentPreview();
    const branch = await window.SGLData.getBranch(stay.branchId);
    if (!branch) return;
    const type = roomType(branch, stay.roomType);
    fill(
      "resident-stay",
      `<section class="panel" aria-labelledby="stay-title">
         <h2 id="stay-title">Your room</h2>
         <p class="amount">Room ${esc(stay.room)}, ${esc(stay.bed)}</p>
         <p class="muted">${esc(branch.name)}. ${esc(type.label)}. ${esc(branch.meals)}.</p>
         <ul class="inline-list">${branch.amenities.slice(0, 4).map((a) => `<li>${esc(a)}</li>`).join("")}</ul>
       </section>
       <section class="panel" aria-labelledby="rent-title">
         <h2 id="rent-title">Rent</h2>
         <p class="amount">${rupees(type.rent)}</p>
         <p class="muted">Due on ${nextDueDate(stay.rentDueDay)}. Payment options are available from your resident account.</p>
         <a class="btn btn-secondary btn-small" href="payments.html">See how payments will work</a>
       </section>`
    );
  }

  function longDate(isoDate) {
    return new Date(`${isoDate}T00:00:00`).toLocaleDateString("en-IN", { day: "numeric", month: "long", year: "numeric" });
  }

  async function renderResidentLive() {
    const stay = USER.current_stay || USER.upcoming_stay;
    const upcoming = !USER.current_stay && Boolean(USER.upcoming_stay);
    if (!stay) {
      fill(
        "resident-stay",
        `<section class="panel" aria-labelledby="stay-title">
           <h2 id="stay-title">You don't have a room yet</h2>
           <p class="muted">Once the owner approves your booking request and records your move-in, your room and rent appear here.</p>
           <a class="btn btn-secondary btn-small" href="../branches.html">Compare the branches</a>
         </section>`
      );
      return;
    }
    const branch = await window.SGLData.getBranch(stay.place.branch_id);
    const rent = await window.SGLData.getRent();
    const unpaid = rent.filter((c) => c.status !== "paid").sort((a, b) => a.due_date.localeCompare(b.due_date));
    let rentLine = "All rent is paid. Thank you!";
    if (unpaid.length) {
      const next = unpaid[0];
      rentLine = next.status === "overdue"
        ? `${rupees(next.amount)} for ${esc(next.period)} was due on ${longDate(next.due_date)} and is overdue.`
        : `${rupees(next.amount)} for ${esc(next.period)} is due on ${longDate(next.due_date)}.`;
    }
    const amenities = branch ? branch.amenities.slice(0, 4).map((a) => `<li>${esc(a)}</li>`).join("") : "";
    fill(
      "resident-stay",
      `<section class="panel" aria-labelledby="stay-title">
         <h2 id="stay-title">${upcoming ? "Your room is assigned" : "Your room"}</h2>
         ${upcoming ? `<span class="tag">Move-in scheduled</span>` : ""}
         <p class="amount">Room ${esc(stay.place.room_number)}, ${esc(stay.place.bed_label)}</p>
         <p class="muted">${branch ? esc(branch.name) + ". " : ""}${esc(stay.place.room_type.label)}.
           ${branch ? esc(branch.meals) + "." : ""} ${upcoming ? `Your stay starts ${longDate(stay.start_date)}.` : `Living here since ${longDate(stay.start_date)}.`}</p>
         <ul class="inline-list">${amenities}</ul>
       </section>
       <section class="panel" aria-labelledby="rent-title">
         <h2 id="rent-title">Rent</h2>
         <p class="amount">${rupees(stay.monthly_rent)}<span class="muted"> /month</span></p>
         <p class="muted">${rentLine}</p>
         <p class="muted">Choose UPI, card, or net banking from your payment options.</p>
         <div class="payment-method-pills" aria-label="Available payment methods"><span>UPI</span><span>Card</span><span>Net banking</span></div>
         <a class="btn btn-secondary btn-small" href="payments.html">View payment options</a>
         <p class="muted">Use the payment options page to choose UPI, card, or net banking.</p>
       </section>`
    );
  }

  // ------------------------------------------------------------------
  // 8. Sign in
  // ------------------------------------------------------------------
  function safeNext() {
    // Only follow ?next= to a page on this site, never to another website.
    const next = new URLSearchParams(window.location.search).get("next");
    return next && next.startsWith("/") && !next.startsWith("//") ? next : null;
  }

  function initLogin() {
    const form = document.getElementById("login-form");
    const show = (id, visible) => {
      const el = document.getElementById(id);
      if (el) el.hidden = !visible;
    };
    const registerForm = document.getElementById("register-form");
    const resetForm = document.getElementById("password-reset-request-form");
    const loginPanel = document.getElementById("login-panel");
    const registerPanel = document.getElementById("register-panel");
    const signinTab = document.getElementById("show-signin");
    const registerTab = document.getElementById("show-register");
    const selectMode = (mode) => {
      const registering = mode === "register";
      const loginError = document.getElementById("login-error");
      const registerError = document.getElementById("register-error");
      if (loginError) loginError.hidden = true;
      if (registerError) registerError.hidden = true;
      if (loginPanel) loginPanel.hidden = registering;
      if (registerPanel) registerPanel.hidden = !registering;
      if (signinTab) { signinTab.classList.toggle("is-active", !registering); signinTab.setAttribute("aria-selected", String(!registering)); }
      if (registerTab) { registerTab.classList.toggle("is-active", registering); registerTab.setAttribute("aria-selected", String(registering)); }
    };
    signinTab?.addEventListener("click", () => selectMode("signin"));
    registerTab?.addEventListener("click", () => selectMode("register"));
    if (!LIVE) {
      form.hidden = true;
      if (registerForm) registerForm.hidden = true;
      if (resetForm) resetForm.hidden = true;
      if (signinTab) signinTab.disabled = true;
      if (registerTab) registerTab.disabled = true;
      if (loginPanel) loginPanel.hidden = true;
      if (registerPanel) registerPanel.hidden = true;
      show("login-offline", true);
      show("preview-links", true);
      return;
    }
    if (USER) {
      const note = document.getElementById("login-signed-in");
      note.querySelector("p").innerHTML = `You are signed in as <strong>${esc(USER.name)}</strong>.
        <a href="${ROOT}${HOME_FOR_ROLE[USER.role]}">Go to your dashboard</a>.`;
      note.hidden = false;
      form.hidden = true;
      if (registerForm) registerForm.hidden = true;
      if (resetForm) resetForm.hidden = true;
      if (signinTab) signinTab.hidden = true;
      if (registerTab) registerTab.hidden = true;
      if (loginPanel) loginPanel.hidden = true;
      if (registerPanel) registerPanel.hidden = true;
      return;
    }
    const error = document.getElementById("login-error");
    resetForm?.addEventListener("submit", async (event) => {
      event.preventDefault();
      const message = document.getElementById("reset-request-success");
      const resetError = document.getElementById("reset-request-error");
      message.hidden = true;
      resetError.hidden = true;
      const button = resetForm.querySelector("button[type=submit]");
      button.disabled = true;
      try {
        const email = resetForm.elements.email.value.trim();
        await window.SGLData.api("/api/auth/password-reset/request", { method: "POST", body: { email } });
        message.textContent = "If an active account uses this address and email delivery is configured, a reset link will arrive shortly.";
        message.hidden = false;
      } catch (err) {
        resetError.textContent = err.status === 422 ? "Enter a valid email address." : (err.message || "Could not request a reset link. Try again.");
        resetError.hidden = false;
      } finally {
        button.disabled = false;
      }
    });
    form.addEventListener("submit", async (event) => {
      event.preventDefault();
      error.hidden = true;
      const email = form.elements.email.value.trim();
      const password = form.elements.password.value;
      if (!email || !password) {
        error.textContent = "Enter your email and password.";
        error.hidden = false;
        return;
      }
      const button = form.querySelector("button");
      button.disabled = true;
      try {
        const user = await window.SGLData.login(email, password);
        window.location.href = safeNext() || `${ROOT}${HOME_FOR_ROLE[user.role]}`;
      } catch (err) {
        error.textContent = err.status === 422 ? "Enter a valid email address." : err.status === 429 ? err.message : err.status === 401 ? "Email or password is incorrect. If you’re new to SGL, create a resident account." : err.message;
        error.hidden = false;
        button.disabled = false;
      }
    });
    if (registerForm) {
      const registerError = document.getElementById("register-error");
      registerForm.addEventListener("submit", async (event) => {
        event.preventDefault();
        registerError.hidden = true;
        const values = new FormData(registerForm);
        const submit = registerForm.querySelector("button[type=submit]");
        submit.disabled = true;
        try {
          const payload = { name: values.get("name").trim(), email: values.get("email").trim(), phone: values.get("phone").trim(), password: values.get("password") };
          const user = typeof window.SGLData.register === "function"
            ? await window.SGLData.register(payload.name, payload.email, payload.phone, payload.password)
            : await window.SGLData.api("/api/auth/register", { method: "POST", body: payload });
          window.location.href = `${ROOT}${HOME_FOR_ROLE[user.role]}`;
        } catch (err) {
          registerError.textContent = err.status === 409 ? "An account with this email already exists. Sign in or contact the owner for help." : err.status === 422 ? err.message : err.message === "window.SGLData.register is not a function" ? "This page was out of date. Refresh it and try again." : err.message || "Could not create the account. Please try again.";
          registerError.hidden = false;
          submit.disabled = false;
        }
      });
    }
  }

  // Resident and owner pages need the right account. Hiding pages is only for comfort:
  // the API refuses the data anyway.
  function checkArea() {
    const role = AREA_ROLE[AREA];
    if (!role || !LIVE) return true;
    if (!USER) {
      const next = encodeURIComponent(window.location.pathname);
      window.location.replace(`${ROOT}login.html?next=${next}`);
      return false;
    }
    if (USER.role !== role) {
      const main = document.getElementById("main");
      main.innerHTML = `<div class="wrap"><div class="status-note" role="alert"><p>
          This page is for ${role === "owner" ? "the owner" : "residents"}. You are signed in as ${esc(USER.name)}.
          <a href="${ROOT}${HOME_FOR_ROLE[USER.role]}">Go to your dashboard</a>.</p></div></div>`;
      return false;
    }
    return true;
  }

  // ------------------------------------------------------------------
  // Start
  // ------------------------------------------------------------------
  async function start() {
    LIVE = await window.SGLData.hasApi();
    USER = LIVE ? await window.SGLData.me() : null;
    renderHeader();
    renderFooter();
    if (!checkArea()) return;
    const tag = document.getElementById("data-source");
    if (tag) tag.textContent = LIVE ? "Connected" : "Connection unavailable";
    if (document.getElementById("login-form")) initLogin();
    const needsBranches = ["bed-board", "branch-panels", "compare-short", "compare-full", "room-types", "admin-summary", "admin-rooms"]
      .some((id) => document.getElementById(id));
    if (needsBranches) {
      const branches = await window.SGLData.getBranches();
      if (document.getElementById("bed-board")) renderBedBoard(branches);
      if (document.getElementById("branch-panels")) renderBranchPanels(branches);
      if (document.getElementById("branch-map")) renderBranchMap(branches);
      fill("compare-short", renderCompare(branches, "short"));
      fill("compare-full", renderCompare(branches, "full"));
      if (document.getElementById("room-types")) renderRoomTypes(branches);
      if (document.getElementById("admin-summary")) renderAdminSummary(branches);
      if (document.getElementById("admin-rooms")) renderAdminRooms(branches);
    }
    if (document.getElementById("resident-stay")) await (LIVE ? renderResidentLive() : renderResidentStay());
    if (window.SGLFeatures && document.getElementById("feature-app")) await window.SGLFeatures.init({ LIVE, USER, ROOT });
    if (window.SGLDashboard && document.getElementById("dashboard-actions")) await window.SGLDashboard.init({ LIVE, USER });
    if (window.SGLWorkflows) await window.SGLWorkflows.init({ LIVE, USER });
  }

  start().catch((error) => {
    console.error(error);
    const main = document.getElementById("main");
    if (main) {
      main.insertAdjacentHTML("afterbegin",
        `<div class="wrap"><div class="status-note" role="alert"><p>Something went wrong while loading this page:
         ${esc(error.message)}. If the backend is running, check its terminal for errors.</p></div></div>`);
    }
  });
})();
