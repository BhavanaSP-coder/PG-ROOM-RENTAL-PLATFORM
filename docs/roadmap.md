# Roadmap

The starter is phase 0. Each later phase can be asked for and built on its own.

| Phase | What gets built | Status |
|---|---|---|
| 0. Starter | Folder structure, landing page, branch comparison and dashboard previews | Done |
| 1. Backend foundation | FastAPI app, SQLite database, tables from `data-model.md`, demo data for the two branches, API for branches and rooms. The frontend reads real data through `assets/js/data.js` instead of `sample-data.js`. | Done |
| 2. Accounts and roles | Sign in and sign out, password hashing, owner and resident roles checked on the server | Done |
| 3. Rooms and availability | Live availability, owner room status and maintenance screen | Core screens done; branch and price editing remain API-only |
| 4. Booking | Resident requests, owner approval and move-in actions, double-booking protection | Screens and API done |
| 5. Residents and occupancy | Resident list and move-out action | Resident screen and API done |
| 6. Rent and payments | Rent ledger, mock flow and hosted checkout | Screens and mock API done; Razorpay checkout and server verification implemented; merchant round-trip still needs sandbox validation |
| 7. Announcements and help center | Notices per branch, resident requests and owner replies | Screens and API done |
| 8. Tests and polish | Backend coverage plus refreshed responsive UI, loading, empty and error states | Backend suite plus Playwright auth smoke checks; UI refreshed |

## Where things stand

- Public branch discovery and dashboards read live data when the backend is running.
- Resident screens cover booking requests, rent and mock or Razorpay payments, notices, password reset, and help requests.
- Owner screens cover booking decisions and move-ins, resident move-outs, room maintenance, rent collection, notices, and help replies.
- Branch editing, room creation and price editing remain API-only.
- Validate Razorpay with an authorized sandbox merchant before production use; mock payments do not move money.
- Optional outbound email/SMS requires the durable notification worker to be running.
