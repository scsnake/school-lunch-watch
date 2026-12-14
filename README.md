# 雙北校園營養午餐透明網 (`school-lunch-watch`)

Live site: **https://scsnake.github.io/school-lunch-watch/**

A static, open-data web app for Taipei City and New Taipei City K–12 parents (國小、國中、高中職).

Search a school to view its catering firms (團膳廠商), school-run kitchens (自立廚房), recent menus, and ingredient suppliers (食材供應商). Open any company to inspect its transparent 0–100 score, official hygiene credentials (HACCP, GHP, Tier-2 QC), government lunch tenders, public food-safety records, and **reverse lookup** of all other schools it serves.

## Features

- **621 K–12 Schools**: Covers 281 Taipei City and 340 New Taipei City schools (國小 + 國中 + 高中職) from MOE `fatraceschool.k12ea.gov.tw`.
- **Forward & Reverse Lookup**: `School → Caterers & Suppliers` and `Caterer / Supplier → All Served Schools` (including nationwide counts).
- **Official Public Data Enrichment**:
  - g0v Company Registry (`company.g0v.ronny.tw`) & g0v PCC lunch tenders (`pcc-api.openfun.app`)
  - TFDA Open Data (`data.fda.gov.tw`): HACCP factories (`28`), HACCP certificates (`17`), GHP ratings (`10`), Tier-2 QC (`192`), non-conforming imports (`52`)
  - Taipei Open Data (`data.taipei`): Catering GHP grades (`優`/`良`) and 112–113年 failed food sampling lists
  - Taipei School Lunch Demerits (`data/taipei_checkpo.json`): 7-semester snapshot (`112-1` to `115-1`) from `eatingright.tp.edu.tw/checkpo/` (SSO-gated; refreshed manually)
- **Live Browser Fetch**: One-click buttons on School and Caterer pages fetch today's menus and live served schools directly from `fatraceschool.k12ea.gov.tw` via CORS.
- **Manual Check & AI Agent Prompts**: Pre-filled official links, exact-quoted Google News / `site:gov.tw` searches, and copy-paste prompts for both one-time deep research and weekly recurring monitors (Muse, GrokBot, Claude Duet).

## Local Development

```bash
# Python data pipeline (managed with uv)
uv run pytest
uv run python -m pipeline.build --days 60 --sample 10
uv run python -m pipeline.build --days 60 --full --ingredient-days 5

# Optional: refresh Taipei checkpo demerit snapshot (opens Chrome for Taipei SSO login)
uv run --with playwright python scripts/fetch_taipei_checkpo.py

# Static web UI (Vite + TypeScript)
cd site
npm install
npm run dev      # dev server
npm run build    # build static bundle to site/dist/
npm run preview  # preview built bundle locally
```

## Deployment & Data Refresh

[`.github/workflows/deploy.yml`](.github/workflows/deploy.yml) builds and deploys `site/dist/` to GitHub Pages on every push to `main` and manual `workflow_dispatch`. Because `fatraceschool.k12ea.gov.tw` returns `HTTP 403` to GitHub-hosted US runner IPs and `eatingright.tp.edu.tw/checkpo/` requires Taipei Education SSO login (`ldap.tp.edu.tw`), run `pipeline.build` and `scripts/fetch_taipei_checkpo.py` from Taiwan and push the updated `data/` and `site/public/data/` files to `main`.

## Disclaimer & License

All records are compiled automatically from public Taiwan government data. Missing or unavailable sources do not imply a vendor has no violations; verify critical decisions via the linked official portals.

Code is released under the [MIT License](LICENSE).
