(() => {
  "use strict";
  const labels = ["Breakfast", "Lunch", "Dinner"];
  const escapeHTML = (value) => String(value).replace(/[&<>"']/g, (char) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[char]));
  const host = document.getElementById("weekly-menu");
  const branchSelect = document.getElementById("menu-branch");
  if (!host || !branchSelect) return;
  host.setAttribute("aria-live", "polite");
  async function loadMenu() {
    host.innerHTML = '<p class="muted">Loading the weekly menu…</p>';
    try {
      const response = await fetch(`/api/food-menu?branch_id=${encodeURIComponent(branchSelect.value)}`);
      if (!response.ok) throw new Error();
      const days = await response.json();
      if (!Array.isArray(days) || days.length !== 7) throw new Error();
      host.innerHTML = days.map((day, index) => {
        const meals = [day.breakfast, day.lunch, day.dinner];
        return `<article class="menu-day-card ${day.has_non_veg ? "menu-day-special" : ""}">
          <header class="menu-day-head"><span class="menu-day-index">${String(index + 1).padStart(2, "0")}</span><div><p>${escapeHTML(day.day_name.slice(0, 3).toUpperCase())}</p><h3>${escapeHTML(day.day_name)}</h3></div>${day.has_non_veg ? '<span class="menu-special-tag">Veg + non-veg</span>' : '<span class="menu-veg-tag">Vegetarian</span>'}</header>
          <div class="menu-day-meals">${meals.map((meal, mealIndex) => `<section class="menu-meal"><span>${labels[mealIndex]}</span><p>${escapeHTML(meal)}</p></section>`).join("")}</div>
        </article>`;
      }).join("");
    } catch {
      host.innerHTML = '<p class="menu-disclaimer">The weekly menu is temporarily unavailable. Please try again shortly.</p>';
    }
  }
  fetch("/api/branches")
    .then((response) => { if (!response.ok) throw new Error(); return response.json(); })
    .then((branches) => {
      branchSelect.innerHTML = branches.map((branch) => `<option value="${branch.id}">${escapeHTML(branch.name)}</option>`).join("");
      if (!branchSelect.value) throw new Error();
      loadMenu();
    })
    .catch(() => { host.innerHTML = '<p class="menu-disclaimer">Branch details are temporarily unavailable. Please try again shortly.</p>'; });
  branchSelect.addEventListener("change", loadMenu);
})();
