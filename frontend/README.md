# Frontend (T2)

Local React + TypeScript + Vite UI for the reconciliation API.

## Setup

```bash
npm install --prefix frontend
```

## Development

Start the API separately on `127.0.0.1:8000`, then run:

```bash
npm run dev --prefix frontend
```

Vite proxies `/api/*` to `http://127.0.0.1:8000`.

## Checks

```bash
npm test --prefix frontend
npm run build --prefix frontend
```

## Notes

- The UI reads same-origin `/api/samples` and `/api/rejections`.
- If the database is missing, it shows an actionable `make pipeline` message.
- Export downloads the current filtered view as CSV.
