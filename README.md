# 雙北校園營養午餐透明網 (`school-lunch-watch`)

A static, open-data web app for Taipei City and New Taipei City K–12 school parents (國小、國中、高中職).

Search your child's school to inspect its catering firms (團膳廠商), school-run kitchens (自立廚房), recent menus, and ingredient suppliers (食材供應商). Click any company to inspect its transparent 0–100 score, official hygiene credentials (HACCP, GHP, Tier-2 QC), government lunch tenders, public food-safety records, and **reverse lookup** of all other schools it serves.

## Features

- **621 K–12 Schools**: Covers 281 Taipei City and 340 New Taipei City schools (國小 + 國中 + 高中職) from MOE `fatraceschool.k12ea.gov.tw`.
- **Forward & Reverse Lookup**:
  - `School → Caterers & Ingredient Suppliers`
  - `Caterer / Supplier → All Served Schools` (including nationwide counts for caterers)
- **Official Public Data Enrichment**:
  - g0v Company Registry (`company.g0v.ronny.tw`): MOEA status, capital, address, representative, shared-address/director alerts.
  - g0v PCC (`pcc-api.openfun.app`): Recent government school lunch tender awards.
  - TFDA Open Data (`data.fda.gov.tw`): HACCP meal-box factories (`InfoId=28`), HACCP hygiene certificates (`17`), GHP ratings (`10`), Tier-2 QC (`192`), and non-conforming food imports (`52`).
  - Taipei Open Data (`data.taipei`): Catering GHP grades (`優`/`良`) and 112–113年 failed food sampling lists.
- **On-Demand Live Browser Fetch**:
  - School pages include a **即時查詢教育部最新菜單** button calling `fatraceschool.k12ea.gov.tw` directly via CORS.
  - Caterer pages include a **即時驗證官方供餐學校名單** button to verify live nationwide school counts.
- **Manual Verification & AI Research Prompt**:
  - Pre-filled official portal links, exact-quoted Google News and `site:gov.tw` search links, and a copyable prompt for your own AI assistant.

## Local Development

### 1. Run Data Pipeline (Python + `uv`)

```bash
# Run unit tests
uv run pytest

# Quick 10-school sample
uv run python -m pipeline.build --days 60 --sample 10

# Full 621-school K-12 build (uses disk cache in cache/)
uv run python -m pipeline.build --days 60 --full --ingredient-days 5
```

### 2. Run Static Web UI (Vite + TypeScript)

```bash
cd site
npm install
npm run dev       # Dev server
npm run build     # Build static site to site/dist/
npm run preview   # Preview built static site locally
```

## Deployment (GitHub Pages)

`.github/workflows/deploy.yml` builds `site/dist/` and deploys to GitHub Pages:
- **On push to `main`**: Deploys the committed static snapshot immediately.
- **Weekly schedule (Monday 02:00 Taipei time) & manual trigger**: Runs the full Python pipeline to refresh `site/public/data/`, validates the JSON schema, and deploys the updated site.

## Disclaimer

All data is compiled automatically from public Taiwan government sources. Missing sources do not mean a vendor has no violations. Please verify any record through the linked official portals.
