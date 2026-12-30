from contextlib import asynccontextmanager
from pathlib import Path
import csv
import os
import sqlite3
from typing import Optional

from fastapi import FastAPI, HTTPException, Query, status
from pydantic import BaseModel, ConfigDict, Field, field_validator
from fastapi.responses import RedirectResponse

BASE_DIR = Path(__file__).resolve().parent.parent
DB_PATH = Path(os.getenv("INVENTORY_DB_PATH", BASE_DIR / "inventory.db"))
CSV_PATH = Path(os.getenv("INVENTORY_CSV_PATH", BASE_DIR / "data" / "practice-data.csv"))
ALLOWED_ROLES = {"owner", "requester", "agent"}


class ProductCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    sku: str = Field(min_length=1, max_length=50)
    name: str = Field(min_length=1, max_length=120)
    quantity: int = Field(ge=0)
    reorder_level: int = Field(ge=0)
    role: str

    @field_validator("sku", "name")
    @classmethod
    def strip_nonempty(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("must not be blank")
        return value

    @field_validator("role")
    @classmethod
    def validate_role(cls, value: str) -> str:
        value = value.strip().lower()
        if value not in ALLOWED_ROLES:
            raise ValueError(f"role must be one of: {', '.join(sorted(ALLOWED_ROLES))}")
        return value


class ProductPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    sku: Optional[str] = Field(default=None, min_length=1, max_length=50)
    name: Optional[str] = Field(default=None, min_length=1, max_length=120)
    quantity: Optional[int] = Field(default=None, ge=0)
    reorder_level: Optional[int] = Field(default=None, ge=0)
    role: Optional[str] = None

    @field_validator("sku", "name")
    @classmethod
    def strip_nonempty_optional(cls, value):
        if value is None:
            return value
        value = value.strip()
        if not value:
            raise ValueError("must not be blank")
        return value

    @field_validator("role")
    @classmethod
    def validate_optional_role(cls, value):
        if value is None:
            return value
        value = value.strip().lower()
        if value not in ALLOWED_ROLES:
            raise ValueError(f"role must be one of: {', '.join(sorted(ALLOWED_ROLES))}")
        return value


def connect():
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def initialize_database():
    with connect() as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS products (
                record_id INTEGER PRIMARY KEY AUTOINCREMENT,
                sku TEXT NOT NULL,
                name TEXT NOT NULL,
                quantity INTEGER NOT NULL CHECK (quantity >= 0),
                reorder_level INTEGER NOT NULL CHECK (reorder_level >= 0),
                role TEXT NOT NULL CHECK (role IN ('owner', 'requester', 'agent'))
            )
        """)
        count = conn.execute("SELECT COUNT(*) FROM products").fetchone()[0]
        if count == 0 and CSV_PATH.exists():
            with CSV_PATH.open("r", newline="", encoding="utf-8-sig") as source:
                reader = csv.DictReader(source)
                rows = [
                    (r["sku"].strip(), r["name"].strip(), int(r["quantity"]),
                     int(r["reorder_level"]), r["role"].strip().lower())
                    for r in reader
                ]
            conn.executemany(
                "INSERT INTO products (sku, name, quantity, reorder_level, role) VALUES (?, ?, ?, ?, ?)",
                rows,
            )


def row_to_dict(row):
    return dict(row)


@asynccontextmanager
async def lifespan(app: FastAPI):
    initialize_database()
    yield


app = FastAPI(
    title="Inventory Management API",
    version="1.0.0",
    description="Practice API built from the supplied fictional inventory CSV.",
    lifespan=lifespan,
)


@app.get("/", include_in_schema=False)
def root():
    return RedirectResponse(url="/docs", status_code=status.HTTP_307_TEMPORARY_REDIRECT)


@app.get("/health", tags=["System"])
def health_check():
    return {"status": "ok"}


@app.get("/products", tags=["Products"])
def list_products(
    sku: Optional[str] = Query(default=None, description="Exact SKU filter"),
    low_stock: bool = Query(default=False, description="Only quantity <= reorder_level"),
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
):
    clauses, params = [], []
    if sku:
        clauses.append("sku = ?")
        params.append(sku)
    if low_stock:
        clauses.append("quantity <= reorder_level")
    where = (" WHERE " + " AND ".join(clauses)) if clauses else ""
    with connect() as conn:
        total = conn.execute("SELECT COUNT(*) FROM products" + where, params).fetchone()[0]
        rows = conn.execute(
            "SELECT * FROM products" + where + " ORDER BY record_id LIMIT ? OFFSET ?",
            [*params, limit, offset],
        ).fetchall()
    return {"items": [row_to_dict(r) for r in rows], "total": total, "limit": limit, "offset": offset}


@app.get("/products/{record_id}", tags=["Products"])
def get_product(record_id: int):
    with connect() as conn:
        row = conn.execute("SELECT * FROM products WHERE record_id = ?", (record_id,)).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Product record not found")
    return row_to_dict(row)


@app.post("/products", status_code=status.HTTP_201_CREATED, tags=["Products"])
def create_product(product: ProductCreate):
    with connect() as conn:
        cursor = conn.execute(
            "INSERT INTO products (sku, name, quantity, reorder_level, role) VALUES (?, ?, ?, ?, ?)",
            (product.sku, product.name, product.quantity, product.reorder_level, product.role),
        )
        row = conn.execute("SELECT * FROM products WHERE record_id = ?", (cursor.lastrowid,)).fetchone()
    return row_to_dict(row)


@app.patch("/products/{record_id}", tags=["Products"])
def update_product(record_id: int, changes: ProductPatch):
    updates = changes.model_dump(exclude_unset=True)
    if not updates:
        raise HTTPException(status_code=400, detail="At least one field must be provided")
    # Explicit null is not valid for the non-nullable fields.
    if any(value is None for value in updates.values()):
        raise HTTPException(status_code=422, detail="Fields cannot be null")
    with connect() as conn:
        existing = conn.execute("SELECT * FROM products WHERE record_id = ?", (record_id,)).fetchone()
        if existing is None:
            raise HTTPException(status_code=404, detail="Product record not found")
        assignments = ", ".join(f"{field} = ?" for field in updates)
        conn.execute(
            f"UPDATE products SET {assignments} WHERE record_id = ?",
            [*updates.values(), record_id],
        )
        updated = conn.execute("SELECT * FROM products WHERE record_id = ?", (record_id,)).fetchone()
    return row_to_dict(updated)
