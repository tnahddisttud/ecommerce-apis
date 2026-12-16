"""Toy E-Commerce Catalog & Customer GraphQL API (Port 8002).

Demonstrates GraphQL queries via Strawberry + FastAPI and simulates the
classic GraphQL trap: business/auth failures still return HTTP 200 OK with
an `errors` array in the JSON body.
"""

import strawberry
from fastapi import FastAPI
from strawberry.fastapi import GraphQLRouter


@strawberry.type
class Product:
    sku: str
    name: str
    price_usd: float
    in_stock: bool
    stock_qty: int
    warehouse: str


@strawberry.type
class Customer:
    customer_id: str
    name: str
    tier: str
    loyalty_points: int
    recent_order_ids: list[str]


PRODUCTS_DB: dict[str, Product] = {
    "SKU-LAPTOP-1": Product(
        sku="SKU-LAPTOP-1",
        name="ProBook 14 Laptop",
        price_usd=899.00,
        in_stock=True,
        stock_qty=12,
        warehouse="BLR-01",
    ),
    "SKU-MOUSE-2": Product(
        sku="SKU-MOUSE-2",
        name="Ergonomic Wireless Mouse",
        price_usd=49.50,
        in_stock=True,
        stock_qty=45,
        warehouse="BLR-01",
    ),
    "SKU-HEADSET-3": Product(
        sku="SKU-HEADSET-3",
        name="Noise-Canceling Headset",
        price_usd=129.99,
        in_stock=False,
        stock_qty=0,
        warehouse="DEL-02",
    ),
    "SKU-EBOOK-9": Product(
        sku="SKU-EBOOK-9",
        name="Cloud Architecture E-Book (Digital)",
        price_usd=29.00,
        in_stock=True,
        stock_qty=999,
        warehouse="DIGITAL",
    ),
}

CUSTOMERS_DB: dict[str, Customer] = {
    "CUST-101": Customer(
        customer_id="CUST-101",
        name="Asha Verma",
        tier="GOLD",
        loyalty_points=1450,
        recent_order_ids=["ORD-1001", "ORD-1003"],
    ),
    "CUST-102": Customer(
        customer_id="CUST-102",
        name="Rohan Mehta",
        tier="SILVER",
        loyalty_points=320,
        recent_order_ids=["ORD-1002"],
    ),
}


@strawberry.type
class Query:
    @strawberry.field
    async def product(self, sku: str) -> Product | None:
        normalized_sku = sku.strip().upper()
        # Simulates an enterprise nested auth failure inside an HTTP 200 OK response
        if normalized_sku == "SKU-RESTRICTED":
            raise PermissionError("FORBIDDEN: SKU-RESTRICTED is an internal SKU.")
        item = PRODUCTS_DB.get(normalized_sku)
        if not item:
            raise ValueError(f"Product '{normalized_sku}' was not found in catalog.")
        return item

    @strawberry.field
    async def products(self) -> list[Product]:
        return list(PRODUCTS_DB.values())

    @strawberry.field
    async def customer(self, customer_id: str) -> Customer | None:
        normalized_id = customer_id.strip().upper()
        customer = CUSTOMERS_DB.get(normalized_id)
        if not customer:
            raise ValueError(f"Customer '{normalized_id}' was not found.")
        return customer


schema = strawberry.Schema(query=Query)
graphql_router = GraphQLRouter(schema)

app = FastAPI(title="Toy E-Commerce Catalog GraphQL API", version="1.0.0")
app.include_router(graphql_router, prefix="/graphql")


@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok", "service": "catalog-graphql-api"}
