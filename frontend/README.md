# Frontend

React 19 + TypeScript + Vite + Tailwind dashboard for the AI News Intelligence Platform.
See the [main README](../README.md) for what the project does and how to run it.

```bash
npm install
npm run dev     # http://localhost:5173, proxies /api to the FastAPI server on :8000
npm run build   # production build into dist/ (served by FastAPI with `make serve`)
npm run lint
```

| Folder | Contents |
|---|---|
| `src/pages/` | One file per sidebar page: Dashboard, Articles, Analyzer, Search, Topics, Models, Add data |
| `src/components/` | Shared UI pieces (cards, probability bars, entity highlighting) |
| `src/services/api.ts` | Typed client for the backend API |
| `src/lib/` | Chart helpers, formatting, theme and a small `useAsync` hook |
