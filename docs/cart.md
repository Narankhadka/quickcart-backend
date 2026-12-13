# Cart Management

## Overview

The Cart module allows authenticated customers to manage
products before checkout.

## Data Models

### Cart

- One cart per customer.
- Created automatically when the first product is added.
- Tracks creation and update timestamps.
- Retained after all items are removed.

### CartItem

- Belongs to a cart and a product.
- Stores product quantity.
- Prevents duplicate products within the same cart.
- Enforces positive quantity at the database level.
- Calculates line total dynamically.

## API Endpoints

| Method | Endpoint | Description |
|--------|----------|-------------|
| GET | /api/v1/cart/ | Get cart summary |
| GET | /api/v1/cart/items/ | List cart items |
| POST | /api/v1/cart/items/ | Add product |
| PATCH | /api/v1/cart/items/{id}/ | Update quantity |
| DELETE | /api/v1/cart/items/{id}/ | Remove item |

## Business Rules

- Only authenticated customers can access cart APIs.
- Customers can only access their own cart.
- Quantity must be between 1 and 50.
- Duplicate products are rejected.
- PATCH replaces the existing quantity.
- Inactive products cannot be added or updated.
- Inactive products can be removed.
- Cart operations do not modify inventory.
- Stock availability must be validated during checkout.

## Price Calculation

Line total = Current product price × Quantity

Subtotal = Sum of active product line totals

- Decimal arithmetic is used for monetary calculations.
- Prices and totals are calculated dynamically.
- Inactive products remain visible in the cart.
- Inactive products are excluded from the subtotal.
- Item and quantity counts include inactive products.
- Final prices must be validated during checkout.

## Concurrency Protection

- Database transactions use transaction.atomic().
- Cart rows are locked using select_for_update().
- Database uniqueness constraints prevent duplicate items.
- Concurrent duplicate requests are rejected.

## Architecture

- Models: Database structure and constraints.
- Serializers: Request validation and response formatting.
- Services: Business logic and transaction management.
- Views: HTTP request and response handling.
- Permissions: Customer-only access.
- URLs: API routing.

## Testing

| Category | Tests |
|----------|-------|
| API functionality and security | 29 |
| Database constraints | 3 |
| Service layer | 6 |
| Inventory integrity | 1 |
| Concurrency | 2 |
| Total | 41 |

All 41 Cart tests passed.

Complete project regression tests: 157 passed.

## Future Improvements

- Incremental quantity update APIs.
- Checkout-time stock reservation.
- Checkout idempotency.
- Additional concurrency and performance testing.
