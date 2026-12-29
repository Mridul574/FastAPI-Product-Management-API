from typing import Literal
from pathlib import Path
from datetime import datetime

from fastapi import Depends, FastAPI, Form, HTTPException, Query, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import func, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from database import get_db
from models import Product as dbProduct

app = FastAPI(title="Product Management API")
APP_DIR = Path(__file__).resolve().parent
app.mount("/static", StaticFiles(directory=APP_DIR / "static"), name="static")
templates = Jinja2Templates(directory=APP_DIR / "templates")


class Product(BaseModel):
    id: int
    name: str
    price: float
    quantity: int


class CreateProduct(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    price: float = Field(gt=0)
    quantity: int = Field(ge=0)


class ProductResponse(BaseModel):
    id: int
    name: str
    price: float
    quantity: int

    model_config = ConfigDict(from_attributes=True)


class UpdateProduct(BaseModel):
    name: str | None = Field(default=None, min_length=0, max_length=100)
    price: float | None = Field(default=None, gt=0)
    quantity: int | None = Field(default=None, ge=0)

    @field_validator("name", "price", "quantity", mode="before")
    @classmethod
    def value_not_null(cls, value):
        if value is None:
            raise ValueError("value can't be None")
        return value


def dashboard_context(request: Request, active: str, **values):
    return {"request": request, "active": active, **values}


def validate_product_form(name: str, price: str, quantity: str, brand: str | None):
    errors = {}
    clean_name = name.strip()
    if not clean_name:
        errors["name"] = "Enter a product name."
    elif len(clean_name) > 100:
        errors["name"] = "Product name must be 100 characters or fewer."
    try:
        clean_price = float(price)
        if clean_price <= 0:
            raise ValueError
    except (TypeError, ValueError):
        clean_price = None
        errors["price"] = "Enter a price greater than 0."
    try:
        clean_quantity = int(quantity)
        if clean_quantity < 0:
            raise ValueError
    except (TypeError, ValueError):
        clean_quantity = None
        errors["quantity"] = "Enter a whole number of 0 or more."
    clean_brand = (brand or "").strip() or None
    return {"name": clean_name, "price": clean_price, "quantity": clean_quantity, "brand": clean_brand}, errors


@app.get("/", include_in_schema=False)
def home():
    return RedirectResponse(url="/dashboard", status_code=303)


@app.get("/dashboard", response_class=HTMLResponse, name="dashboard")
def dashboard(request: Request, db: Session = Depends(get_db)):
    total_products = db.scalar(select(func.count(dbProduct.id))) or 0
    total_quantity = db.scalar(select(func.coalesce(func.sum(dbProduct.quantity), 0))) or 0
    average_price = db.scalar(select(func.avg(dbProduct.price)))
    recent_products = db.scalars(select(dbProduct).order_by(dbProduct.id.desc()).limit(5)).all()
    low_stock = db.scalars(select(dbProduct).where(dbProduct.quantity <= 5).order_by(dbProduct.quantity.asc()).limit(5)).all()
    return templates.TemplateResponse(request=request, name="dashboard.html", context=dashboard_context(
        request, "dashboard", current_date=datetime.now().strftime("%A, %B %d").upper(),
        total_products=total_products, total_quantity=total_quantity,
        average_price=average_price, recent_products=recent_products, low_stock=low_stock,
    ))


@app.get("/dashboard/products", response_class=HTMLResponse, name="dashboard_products")
def dashboard_products(
    request: Request,
    name: str = "",
    min_price: float | None = None,
    max_price: float | None = None,
    sort_by: Literal["id", "name", "price", "quantity"] = "id",
    order: Literal["asc", "desc"] = "desc",
    page: int = Query(default=1, ge=1),
    db: Session = Depends(get_db),
):
    query = select(dbProduct)
    count_query = select(func.count(dbProduct.id))
    if name.strip():
        condition = dbProduct.name.ilike(f"%{name.strip()}%")
        query, count_query = query.where(condition), count_query.where(condition)
    if min_price is not None:
        condition = dbProduct.price >= min_price
        query, count_query = query.where(condition), count_query.where(condition)
    if max_price is not None:
        condition = dbProduct.price <= max_price
        query, count_query = query.where(condition), count_query.where(condition)
    sort_columns = {"id": dbProduct.id, "name": dbProduct.name, "price": dbProduct.price, "quantity": dbProduct.quantity}
    column = sort_columns[sort_by]
    query = query.order_by(column.asc() if order == "asc" else column.desc())
    page_size = 10
    total = db.scalar(count_query) or 0
    total_pages = max(1, (total + page_size - 1) // page_size)
    page = min(page, total_pages)
    products = db.scalars(query.offset((page - 1) * page_size).limit(page_size)).all()
    return templates.TemplateResponse(request=request, name="products.html", context=dashboard_context(
        request, "products", products=products, name=name, min_price=min_price,
        max_price=max_price, sort_by=sort_by, order=order, page=page,
        total=total, total_pages=total_pages,
    ))


@app.get("/dashboard/products/new", response_class=HTMLResponse, name="add_product_page")
def add_product_page(request: Request):
    return templates.TemplateResponse(request=request, name="add_product.html", context=dashboard_context(request, "products", values={}, errors={}))


@app.post("/dashboard/products/new", response_class=HTMLResponse, name="create_product_form")
def create_product_form(
    request: Request,
    name: str = Form(""), price: str = Form(""), quantity: str = Form(""), brand: str = Form(""),
    db: Session = Depends(get_db),
):
    values, errors = validate_product_form(name, price, quantity, brand)
    if errors:
        return templates.TemplateResponse(request=request, name="add_product.html", context=dashboard_context(request, "products", values=values, errors=errors), status_code=422)
    try:
        db.add(dbProduct(**values))
        db.commit()
    except SQLAlchemyError:
        db.rollback()
        return templates.TemplateResponse(request=request, name="add_product.html", context=dashboard_context(request, "products", values=values, errors={"form": "The product could not be saved. Please try again."}), status_code=500)
    return RedirectResponse(url="/dashboard/products?created=1", status_code=303)


@app.get("/dashboard/products/{product_id}/edit", response_class=HTMLResponse, name="edit_product_page")
def edit_product_page(product_id: int, request: Request, db: Session = Depends(get_db)):
    product = db.get(dbProduct, product_id)
    if product is None:
        raise HTTPException(status_code=404, detail="Product not found")
    values = {"name": product.name, "price": product.price, "quantity": product.quantity, "brand": product.brand or ""}
    return templates.TemplateResponse(request=request, name="edit_product.html", context=dashboard_context(request, "products", product=product, values=values, errors={}))


@app.post("/dashboard/products/{product_id}/edit", response_class=HTMLResponse, name="update_product_form")
def update_product_form(
    product_id: int, request: Request,
    name: str = Form(""), price: str = Form(""), quantity: str = Form(""), brand: str = Form(""),
    db: Session = Depends(get_db),
):
    product = db.get(dbProduct, product_id)
    if product is None:
        raise HTTPException(status_code=404, detail="Product not found")
    values, errors = validate_product_form(name, price, quantity, brand)
    if errors:
        return templates.TemplateResponse(request=request, name="edit_product.html", context=dashboard_context(request, "products", product=product, values=values, errors=errors), status_code=422)
    try:
        for key, value in values.items():
            setattr(product, key, value)
        db.commit()
    except SQLAlchemyError:
        db.rollback()
        return templates.TemplateResponse(request=request, name="edit_product.html", context=dashboard_context(request, "products", product=product, values=values, errors={"form": "The product could not be updated. Please try again."}), status_code=500)
    return RedirectResponse(url="/dashboard/products?updated=1", status_code=303)


@app.get("/dashboard/products/{product_id}/delete", response_class=HTMLResponse, name="delete_product_page")
def delete_product_page(product_id: int, request: Request, db: Session = Depends(get_db)):
    product = db.get(dbProduct, product_id)
    if product is None:
        raise HTTPException(status_code=404, detail="Product not found")
    return templates.TemplateResponse(request=request, name="delete_product.html", context=dashboard_context(request, "products", product=product))


@app.post("/dashboard/products/{product_id}/delete", name="delete_product_form")
def delete_product_form(product_id: int, db: Session = Depends(get_db)):
    product = db.get(dbProduct, product_id)
    if product is None:
        raise HTTPException(status_code=404, detail="Product not found")
    try:
        db.delete(product)
        db.commit()
    except SQLAlchemyError:
        db.rollback()
        raise HTTPException(status_code=500, detail="Could not delete product")
    return RedirectResponse(url="/dashboard/products?deleted=1", status_code=303)


# Existing JSON REST API routes and response models remain available.
@app.post("/products", response_model=ProductResponse, status_code=201)
def create_product(product: CreateProduct, db: Session = Depends(get_db)):
    new_product = dbProduct(name=product.name, price=product.price, quantity=product.quantity)
    db.add(new_product)
    db.commit()
    db.refresh(new_product)
    return new_product


@app.get("/products", response_model=list[ProductResponse])
def get_products(
    min_price: float | None = None, max_price: float | None = None, name: str | None = None,
    sort_by: Literal["price", "name", "quantity"] = "price", order: Literal["asc", "desc"] = "asc",
    limit: int = Query(default=10, ge=1), offset: int = Query(default=0, ge=0), db: Session = Depends(get_db),
):
    query = select(dbProduct)
    if min_price is not None:
        query = query.where(dbProduct.price >= min_price)
    if max_price is not None:
        query = query.where(dbProduct.price <= max_price)
    if name is not None:
        query = query.where(dbProduct.name.ilike(f"%{name}%"))
    sort_columns = {"price": dbProduct.price, "name": dbProduct.name, "quantity": dbProduct.quantity}
    column = sort_columns[sort_by]
    query = query.order_by(column.asc() if order == "asc" else column.desc()).offset(offset).limit(min(limit, 50))
    return db.scalars(query).all()


@app.get("/products/{product_id}", response_model=ProductResponse)
def get_product(product_id: int, db: Session = Depends(get_db)):
    product = db.get(dbProduct, product_id)
    if product is None:
        raise HTTPException(status_code=404, detail="Not found")
    return product


@app.put("/products/{product_id}", response_model=ProductResponse)
def put_product(product_id: int, product: CreateProduct, db: Session = Depends(get_db)):
    existing_product = db.get(dbProduct, product_id)
    if existing_product is None:
        raise HTTPException(status_code=404, detail="not found")
    existing_product.name, existing_product.price, existing_product.quantity = product.name, product.price, product.quantity
    db.commit()
    db.refresh(existing_product)
    return existing_product


@app.patch("/products/{product_id}", response_model=ProductResponse)
def patch_product(product_id: int, product: UpdateProduct, db: Session = Depends(get_db)):
    existing_product = db.get(dbProduct, product_id)
    if existing_product is None:
        raise HTTPException(status_code=404, detail="not found")
    for key, value in product.model_dump(exclude_unset=True).items():
        setattr(existing_product, key, value)
    db.commit()
    db.refresh(existing_product)
    return existing_product


@app.delete("/products/{product_id}")
def delete_product(product_id: int, db: Session = Depends(get_db)):
    existing_product = db.get(dbProduct, product_id)
    if existing_product is None:
        raise HTTPException(status_code=404, detail="not found")
    db.delete(existing_product)
    db.commit()
    return {"message": "deleted successfully"}
