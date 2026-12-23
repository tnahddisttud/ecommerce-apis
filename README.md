# E-Commerce APIs (REST + GraphQL + SOAP)

A lightweight, Docker Compose-ready set of three toy microservices representing an e-commerce backend. Built for teaching **Enterprise Integration for AI Apps** in a 30-minute hands-on session.

## Services & Ports

| Service | Protocol | Port | Endpoint | Enterprise Trap Simulated |
|---|---|---|---|---|
| `keycloak` | Login server | `8190` | `http://localhost:8190` (`admin` / `admin`, realm **shop**) | Signs people in and issues tokens |
| `orders-rest-api` | REST (JSON) | `8001` | `GET http://localhost:8001/orders` | Bloated ERP payload, PII fields (`customer_ssn_last4`, `shipping_address_raw`), string numbers (`"129.99"`) |
| `catalog-graphql-api` | GraphQL | `8002` | `POST http://localhost:8002/graphql` (GraphiQL UI in browser) | HTTP `200 OK` still returns `errors[]` for restricted/missing SKUs (`SKU-RESTRICTED`) |
| `billing-soap-api` | SOAP 1.1 / WSDL | `8003` | `http://localhost:8003/ws/RefundService?wsdl` | WS-Security (`INTG01` / `demo-secret`), `ResultCd="E"` inside HTTP `200 OK`, amounts in cents (`12999`), idempotent `ClientRef` |

## Quick Start (1 Command)

Make sure Docker Desktop is running, then run:

```bash
docker compose up --build
```

Verify all 3 services are healthy:

- REST health: `http://localhost:8001/health` (Swagger docs at `http://localhost:8001/docs`)
- GraphQL playground: `http://localhost:8002/graphql`
- SOAP WSDL: `http://localhost:8003/ws/RefundService?wsdl`

Stop everything cleanly when done:

```bash
docker compose down
```

## Seed Test Data

| Entity | ID | Details |
|---|---|---|
| Order | `ORD-1001` | `Noise-Canceling Headset` (`SKU-HEADSET-3`), `CUST-101`, `$129.99`, `DELIVERED`, refundable |
| Order | `ORD-1002` | `ProBook 14 Laptop` (`SKU-LAPTOP-1`), `CUST-102`, `$899.00`, `SHIPPED`, refundable |
| Order | `ORD-1003` | `Cloud Architecture E-Book` (`SKU-EBOOK-9`), `CUST-101`, `$29.00`, `DELIVERED`, **non-refundable** (`RF-104`) |
| Customer | `CUST-101` | `Asha Verma`, `GOLD` tier, `1450` loyalty points |
| Customer | `CUST-102` | `Rohan Mehta`, `SILVER` tier, `320` loyalty points |
| Product | `SKU-HEADSET-3` | Out of stock (`stockQty: 0`) |
| Product | `SKU-LAPTOP-1` | In stock (`stockQty: 12`, `$899.00`) |
| Product | `SKU-RESTRICTED` | Triggers GraphQL `errors[]` inside HTTP `200 OK` |

## Sign-In and Roles (Orders REST API only)

Every `/orders` call needs a Keycloak token. The code is in `orders-rest-api/auth.py`.

| Endpoint | `user` | `manager` |
|---|---|---|
| `GET /orders` | Yes | Yes |
| `POST /orders/{order_id}/refund-request` | Yes | Yes |
| `POST /orders/{order_id}/refund-approval` | No | Yes, but not for their own request |

No valid token gives `401`. A valid token without the role gives `403`.

| Username | Password | Role |
|---|---|---|
| `sam` | `demo123` | `user` |
| `fiona` | `demo123` | `manager` |

The Session 3 code (`enterprise-ai-integration`) looks up single orders without a token, so it does not work with this version. To run Session 3 as it was, use commit `905d146`.

To undo refunds between demos, restart the API: `docker compose restart orders-rest-api`.
