# Browser checks

Interactive screens are split into page modules under `assets/js/features/`. The shared
runtime lives in `assets/js/features/runtime.js`; `assets/js/features.js` loads the module
for the current page.

The Playwright checks cover the password reset request and reset screen, including neutral
responses for unknown email addresses, missing or invalid tokens, and mismatched passwords.

From this directory, install the test dependency and browser once:

```bash
npm install
npx playwright install chromium
```

Run the suite with:

```bash
npm run test:e2e
```

The Playwright web server starts the backend using a local `playwright-test.db` database and
mock payment mode. It does not seed resident data or use real credentials. The generated
database is ignored by Git.
