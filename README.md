# Northstar Product Management

A FastAPI and PostgreSQL product catalog API with a server-rendered Jinja2 dashboard. The dashboard uses plain HTML and CSS; the existing JSON API remains available.

## Features

- Database-backed dashboard totals, average price, recent products, and low stock list
- Product search, price filters, sorting, and pagination
- Create, edit, and confirmed delete forms with server-side validation
- Existing REST endpoints for product CRUD at `/products`
- Alembic migrations retained under `day1/alembic`

## Requirements

- Python 3.10 or newer
- PostgreSQL

## Setup

From the repository root, create and activate a virtual environment, then install dependencies:

```powershell
cd day1
py -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

Create a `.env` file in `day1` (or in the process working directory) with your own values:

```dotenv
DATABASE_URL=postgresql+psycopg://USER:PASSWORD@localhost:5432/product_management
JWT_SECRET_KEY=replace-with-a-long-random-secret
```

The database named in `DATABASE_URL` must exist. Apply migrations and start the app from `day1`:

```powershell
alembic upgrade head
uvicorn main:app --reload
```

Open `http://127.0.0.1:8000/dashboard` for the dashboard, `/docs` for the REST API documentation, and `/products` for the JSON API. The `brand` field is optional in the dashboard and uses the existing nullable column added by the current Alembic migration.

## Routes

| Method | Route | Purpose |
| --- | --- | --- |
| GET | `/dashboard` | Overview and inventory summary |
| GET | `/dashboard/products` | Searchable, filterable catalog |
| GET/POST | `/dashboard/products/new` | Create product |
| GET/POST | `/dashboard/products/{id}/edit` | Update product |
| GET/POST | `/dashboard/products/{id}/delete` | Confirm and delete product |
| GET/POST/PUT/PATCH/DELETE | `/products...` | Existing JSON REST API |

## Notes

The app requires both `DATABASE_URL` and `JWT_SECRET_KEY` because the existing database and security modules load them at import time. No credentials or secrets are committed. PostgreSQL schema changes are managed by the existing Alembic migrations; the dashboard adds no schema changes.
