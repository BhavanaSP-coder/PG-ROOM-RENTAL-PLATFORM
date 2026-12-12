/* Page entry point for interactive owner and resident screens. */
(function () {
  "use strict";
  const host = document.getElementById("feature-app");
  if (!host) return;

  const modules = {
    booking: "booking",
    bookings: "bookings",
    residents: "residents",
    rooms: "rooms",
    announcements: "announcements",
    help: "help",
    payments: "payments",
  };

  window.SGLFeatures = {
    async init({ LIVE, USER }) {
      if (!LIVE) {
        host.innerHTML =
          '<article class="feature-card"><div class="feature-card-head"><h2>Connect to the live system</h2></div><p>This screen needs the SGL backend. Start the server, then sign in to use it.</p></article>';
        return;
      }
      const moduleName = modules[document.body.dataset.page];
      if (!moduleName) return;
      const feature = await import(`./features/${moduleName}.js`);
      await feature.init(USER);
    },
  };
})();
