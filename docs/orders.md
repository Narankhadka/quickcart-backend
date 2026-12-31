# Order and Checkout Management

## Overview

The Orders module allows authenticated customers to place orders,
view their order history, retrieve order details, and cancel eligible
orders.

The checkout process automatically selects a suitable warehouse,
reserves inventory, calculates order totals, and maintains historical
product information.

All inventory-sensitive operations use atomic database transactions
and row-level locking.

## Data Models

### Order

Represents a customer's purchase.

- Belongs to a customer.
- Assigned to a single warehouse.
- Supports optional rider assignment.
- Stores delivery address and area.
- Stores the backend-calculated order total.
- Maintains the current order status.
- Supports customer-specific idempotency keys.
- Tracks creation and modification timestamps.

### OrderItem

Represents an individual product within an order.

- Belongs to an order.
- References warehouse-specific inventory.
- Stores a product name snapshot.
- Stores a unit price snapshot.
- Stores the purchased quantity.
- Calculates the line total dynamically.

Historical order information remains unchanged when catalog
product names or prices are modified.

### OrderStatusHistory

Maintains an audit history of order status transitions.

- References the associated order.
- Records the previous status.
- Records the new status.
- Identifies the user responsible for the transition.
- Records the transition timestamp.

## Database Constraints

### Order Constraints

- Unique combination of customer and idempotency key.
- Order total must be greater than zero.
- Composite database index on warehouse and status.

### OrderItem Constraints

- Unique combination of order and inventory.
- Quantity must be greater than zero.
- Unit price must be greater than zero.

## API Endpoints

| Method | Endpoint | Description |
|--------|----------|-------------|
| POST | /api/v1/orders/checkout/ | Place an order |
| GET | /api/v1/orders/ | List customer orders |
| GET | /api/v1/orders/{id}/ | Retrieve order details |
| POST | /api/v1/orders/{id}/cancel/ | Cancel an order |

The customer endpoints listed above require authenticated customer access

## Order Pagination

Customer and warehouse order listing APIs use page-number pagination.

### Supported Endpoints

- GET /api/v1/orders/
- GET /api/v1/warehouse/orders/

### Pagination Rules

- Each page contains a maximum of 20 orders.
- Orders are sorted by descending ID.
- Invalid page numbers return HTTP 404.
- Customer and warehouse data isolation is preserved.

### Response Structure

- `count` — Total number of accessible orders.
- `next` — URL of the next page.
- `previous` — URL of the previous page.
- `results` — Orders belonging to the current page.

### Example Request

GET /api/v1/orders/?page=2

### Design Decision

Pagination reduces response size and memory usage as order
volume increases.

Rider order listings remain unpaginated because riders are
restricted to one active delivery at a time.


## Checkout API

### Request

```http
POST /api/v1/orders/checkout/
Authorization: Bearer <access_token>
Idempotency-Key: checkout-example-001
Content-Type: application/json
```

```json
{
    "address": "Balkumari Road",
    "area": "Thimi"
}
```

### Request Validation

| Field | Required | Maximum Length |
|-------|----------|----------------|
| address | Yes | 200 |
| area | Yes | 80 |
| Idempotency-Key | Yes | 64 |

The Idempotency-Key is supplied through an HTTP header.

Missing, blank, and oversized keys are rejected.

### Example Successful Response

HTTP 201 Created

```json
{
    "id": 1,
    "status": "confirmed",
    "warehouse_name": "Thimi Warehouse",
    "address": "Balkumari Road",
    "area": "Thimi",
    "total": "601.00",
    "items": [
        {
            "id": 1,
            "product_name": "Basmati Rice",
            "unit_price": "150.50",
            "quantity": 2,
            "line_total": "301.00"
        },
        {
            "id": 2,
            "product_name": "Fresh Milk",
            "unit_price": "100.00",
            "quantity": 3,
            "line_total": "300.00"
        }
    ],
    "created_at": "2026-01-01T10:00:00+05:45",
    "updated_at": "2026-01-01T10:00:00+05:45"
}
```

## Checkout Workflow

1. Validate the customer role.
2. Lock the customer's cart row.
3. Check for an existing order using the idempotency key.
4. Validate cart contents.
5. Reject inactive products.
6. Automatically select an eligible warehouse.
7. Lock the required inventory rows in ascending ID order.
8. Revalidate available stock.
9. Reserve inventory.
10. Calculate the order total using Decimal.
11. Create the order.
12. Create order items using bulk_create().
13. Store product name and unit price snapshots.
14. Record the initial order status history.
15. Remove purchased cart items.
16. Return the confirmed order.

The cart object remains available for future purchases.

## Automatic Warehouse Selection

The backend automatically selects a warehouse based on the
customer's delivery area and inventory availability.

### Selection Rules

- The warehouse must be active.
- The warehouse area must match the requested area.
- Area matching is case-insensitive.
- A single warehouse must fulfill the entire order.
- Every product must have sufficient available stock.
- The lowest eligible warehouse ID is selected.
- Checkout is rejected when no eligible warehouse exists.

If inventory becomes insufficient after warehouse selection,
checkout is rejected during stock revalidation.

V1 does not automatically retry another warehouse during
inventory contention.

## Inventory Reservation

Adding products to a cart does not reserve inventory.

Inventory is reserved during successful checkout.

### Example

| Operation | Available | Reserved | Physical Stock |
|-----------|-----------|----------|----------------|
| Initial stock | 20 | 0 | 20 |
| Checkout of 6 units | 14 | 6 | 20 |
| Cancellation | 20 | 0 | 20 |

Physical stock is calculated using:

```text
Physical Stock = Available + Reserved
```

Each successful reservation creates a RESERVED stock movement.

Each successful stock release creates a RELEASED stock movement.

## Price Calculation

Product prices are retrieved from the database during checkout.

```text
Line Total = Unit Price × Quantity

Order Total = Sum of all Line Totals
```

Python Decimal is used for monetary calculations.

Customer-supplied prices, totals, warehouse assignments, and
order statuses do not determine the resulting order.

## Idempotency

The checkout endpoint supports idempotent requests to prevent
duplicate orders caused by network retries or repeated submissions.

### Rules

- Each intended purchase requires a new idempotency key.
- Keys are scoped to individual customers.
- Leading and trailing whitespace is removed from keys.
- Matching retries return the existing order.
- Matching retries return HTTP 201.
- Reusing a key with a different address or area returns HTTP 400.
- Different customers may use the same key.
- Retrying a successful checkout does not reserve stock again.
- Retrying a checkout does not remove newly added cart items.
- Retrying a cancelled order returns its current cancelled state.

A database-level unique constraint provides additional protection
against duplicate customer and idempotency key combinations.

## Order Statuses

| Status | Description |
|--------|-------------|
| confirmed | Order placed and inventory reserved |
| preparing | Warehouse preparation in progress |
| ready | Order ready for dispatch |
| out_for_delivery | Order dispatched for delivery |
| delivered | Order successfully delivered |
| cancelled | Order cancelled |
| delivery_failed | Delivery attempt failed |
| returned | Order returned |

V1 currently implements order confirmation and customer cancellation.

The remaining operational transitions are planned for future
development.

## Order Cancellation

### Request

```http
POST /api/v1/orders/{id}/cancel/
Authorization: Bearer <access_token>
```

No request body is required.

Successful cancellation returns HTTP 200 with the updated order.

### Cancellation Policy

Customers may cancel an order only while its status is confirmed.

| Current Status | Customer Cancellation |
|----------------|-----------------------|
| confirmed | Allowed |
| preparing | Rejected |
| ready | Rejected |
| out_for_delivery | Rejected |
| delivered | Rejected |
| cancelled | Rejected |
| delivery_failed | Rejected |
| returned | Rejected |

### Cancellation Workflow

1. Validate the customer role.
2. Lock the customer's order row.
3. Validate order ownership.
4. Verify that the order is confirmed.
5. Retrieve order items in ascending inventory ID order.
6. Lock and release reserved inventory.
7. Create RELEASED stock movements.
8. Update the order status to cancelled.
9. Record the order status transition.
10. Return the updated order.

Duplicate cancellations are rejected.

Cancelled order items remain available for historical reference.

Released products are not automatically restored to the cart.

## Transactions and Concurrency

Checkout and cancellation use transaction.atomic() to maintain
database consistency.

### Warehouse Availability Protection

Checkout revalidates the selected warehouse before reserving inventory.

A PostgreSQL FOR SHARE lock allows multiple checkout transactions
to access the same warehouse concurrently while preventing
conflicting warehouse updates.

Warehouse deactivation uses an exclusive row lock and checks
for unresolved orders before proceeding.

If warehouse deactivation completes before checkout acquires
its shared lock, checkout is rejected without modifying inventory
or cart contents.

Warehouse deactivation is permitted only when no unresolved
orders remain.

The system uses select_for_update() to lock rows during
concurrency-sensitive operations.

### Checkout Protection

- Cart locking coordinates simultaneous checkout requests.
- Inventory locking protects stock availability.
- Stock is revalidated after inventory locks are acquired.
- Deterministic lock ordering reduces deadlock risk.
- Idempotency prevents duplicate checkout processing.

### Cancellation Protection

- Order locking prevents simultaneous successful cancellations.
- Inventory rows are locked during stock release.
- Reserved stock is validated before release.
- Failed cancellation operations roll back all related changes.

Future warehouse status transitions must acquire the same order
row lock before validating and updating order status.

## Transaction Rollback

If an operation fails during checkout, the transaction rolls back
changes to inventory, stock movements, orders, order items,
status history, and cart contents.

If an operation fails during cancellation, previously released
stock and order status changes are rolled back.

## Authentication and Authorization

- JWT authentication is required.
- Only customers may access customer order endpoints.
- Customers can retrieve only their own orders.
- Customers can cancel only their own eligible orders.
- Accessing another customer's order returns HTTP 404.
- Internal inventory identifiers are excluded from responses.
- Idempotency keys are excluded from responses.

## HTTP Response Codes

| Status Code | Meaning |
|-------------|---------|
| 200 | Successful retrieval or cancellation |
| 201 | Successful checkout or matching retry |
| 400 | Invalid request or business rule violation |
| 401 | Authentication required |
| 403 | Insufficient permissions |
| 404 | Order unavailable to the requesting customer |
| 405 | Unsupported HTTP method |

## Query Optimization

- select_related() retrieves related warehouse information.
- prefetch_related() retrieves order items for order listings.
- bulk_create() inserts order items efficiently.
- A composite warehouse and status index supports future
  warehouse order queries.

  ### Warehouse Selection Optimization

Previously, warehouse selection executed a separate inventory
query for each candidate warehouse, causing an N+1 query problem.

The implementation now uses Django's `Prefetch` and
`prefetch_related()` to retrieve inventory for all candidate
warehouses in a single additional query.

### Query Comparison

When only the last warehouse has sufficient stock:

| Warehouses | Before | After |
| --- | ---: | ---: |
| 2 | 3 | 2 |
| 10 | 11 | 2 |

### Benefits

- Eliminates per-warehouse inventory queries.
- Maintains a constant query count for non-empty candidate sets.
- Preserves warehouse selection priority.
- Preserves transactional inventory locking and stock validation.

### Trade-off

Prefetching loads matching inventory records into memory
for all candidate warehouses, even when the first warehouse
has sufficient stock.

### Regression Testing

Automated tests use `django_assert_num_queries(2)` to verify
warehouse selection with 2 and 10 candidate warehouses.

## Service Layer

### Order Services

Located in `apps/orders/services.py`.

| Function | Responsibility |
|----------|----------------|
| select_warehouse() | Select an eligible warehouse |
| place_order() | Process checkout and create an order |
| cancel_order() | Cancel an eligible customer order |

### Inventory Services

Located in `apps/inventory/services.py`.

| Function | Responsibility |
|----------|----------------|
| add_stock() | Increase available inventory |
| reserve_stock() | Move available stock into reserved stock |
| release_stock() | Restore reserved stock to available stock |

## Automated Testing

Order tests are located in `tests/test_orders.py`.

The module contains 66 automated test cases covering:

- Successful checkout.
- Price calculations and historical snapshots.
- Automatic warehouse selection.
- Inventory reservation and release.
- Stock movement records.
- Cart clearing and preservation.
- Idempotency and duplicate request prevention.
- Authentication and authorization.
- Customer data isolation.
- Request validation and boundary conditions.
- Order cancellation.
- Database constraints.
- Transaction rollback.
- Concurrent checkout.
- Overselling prevention.
- Concurrent cancellation.

Run order tests:

```bash
pytest tests/test_orders.py -v
```

Run the complete test suite:

```bash
pytest -q
```

PostgreSQL is used to verify transaction and row-level
locking behavior.

## Warehouse Order Management

Assigned warehouse packers can retrieve and process orders
belonging to their active warehouse.

### API Endpoints

| Method | Endpoint | Description |
|--------|----------|-------------|
| GET | /api/v1/warehouse/orders/ | List warehouse orders |
| GET | /api/v1/warehouse/orders/{id}/ | Retrieve order |
| POST | /api/v1/warehouse/orders/{id}/prepare/ | Start preparation |
| POST | /api/v1/warehouse/orders/{id}/ready/ | Complete packing |

### Status Transitions

| Current Status | Next Status | Actor |
|----------------|-------------|-------|
| Confirmed | Preparing | Packer |
| Preparing | Ready | Packer |

### Business Rules

- Only assigned packers of active warehouses can access orders.
- Packers cannot access orders from other warehouses.
- Invalid and duplicate status transitions are rejected.
- Customer cancellation is rejected after preparation begins.
- Inventory remains reserved during preparation and packing.
- Every successful transition records status history.
- Customer addresses and pricing details are excluded from packer responses.

### Concurrency and Transaction Safety

- Order rows are locked using select_for_update().
- Status transitions execute within atomic transactions.
- Failed history creation rolls back status changes.
- Concurrent cancellation and preparation cannot both succeed.

### Automated Testing

Added 19 automated tests covering permissions, warehouse
isolation, status transitions, inventory preservation,
transaction rollback and concurrent order processing.

## Rider Assignment

Warehouse packers can manually assign an available rider to a ready order.

### API Endpoint

POST /api/v1/warehouse/orders/{id}/assign-rider/

### Request Body

    {
        "rider_id": 23
    }

### Business Rules

- Only authorized warehouse packers can assign riders.
- The order must belong to the packer's warehouse.
- The order must be in READY status.
- The order must not already have a rider.
- The rider must exist and be active.
- The user must have the RIDER role.
- The rider must belong to the same warehouse as the order.
- A rider can have only one active order at a time.

### Rider Availability

A rider is considered busy when assigned to an order
with either of the following statuses:

- READY
- OUT_FOR_DELIVERY

Availability is calculated dynamically from existing orders.

### Assignment Behavior

- The assigned rider is saved on the order.
- The order remains in READY status.
- Available and reserved inventory remain unchanged.
- No stock movement is created.
- No order status history entry is created.
- Warehouse order responses include rider_id.
- Unassigned orders return rider_id as null.

### Concurrency Protection

Rider assignment runs inside transaction.atomic().

The service locks the order row first, followed by the rider
row using select_for_update().

Rider availability is checked after acquiring the rider lock.

This protects against concurrent assignment of different
riders to the same order and assignment of the same rider
to multiple active orders.

### HTTP Response Codes

| Status | Description |
|--------|-------------|
| 200 | Rider assigned successfully |
| 400 | Invalid input, unavailable rider or invalid order state |
| 401 | Authentication required |
| 403 | Insufficient permissions |
| 404 | Order not found or outside the assigned warehouse |

### Automated Testing

File: tests/test_rider_assignment.py

35 automated test cases cover assignment, input validation,
permissions, warehouse isolation, rider availability,
inventory preservation, transaction rollback and concurrent
assignment requests.
## Rider Order Management

Active riders can view assigned orders and perform
dedicated actions to confirm pickup and successful delivery.

### API Endpoints

| Method | Endpoint | Description |
|--------|----------|-------------|
| GET | /api/v1/rider/orders/ | List assigned active orders |
| GET | /api/v1/rider/orders/{id}/ | Retrieve assigned order details |

### Business Rules

- Only authenticated active riders can access these endpoints.
- Riders can only access their own assigned orders.
- Only READY, OUT_FOR_DELIVERY and DELIVERY_FAILED orders are visible.
- Unassigned orders are excluded.
- Orders assigned to other riders return HTTP 404.
- Generic order modification is prohibited.

### Response Fields

- Order ID
- Order status
- Warehouse name
- Delivery address
- Delivery area
- Order items
- Creation timestamp

Product prices, order totals, idempotency keys and
internal inventory details are excluded.

### Query Optimization

The API uses select_related() for warehouse information
and prefetch_related() for order items to prevent N+1 queries.

### Automated Testing

17 automated test cases cover permissions, order visibility,
data isolation, response fields, read-only access and
database query optimization.

## Order Dispatch

Order dispatch occurs when the assigned rider confirms
physical collection of an order from the warehouse.

### API Endpoint

POST /api/v1/rider/orders/{id}/dispatch/

No request body is required.

### Business Rules

- Only active riders can dispatch orders.
- Riders can dispatch only their assigned orders.
- The order must be in READY status.
- Sufficient reserved inventory must exist.
- Duplicate dispatch requests are rejected.

### Status Transition

READY → OUT_FOR_DELIVERY

### Inventory Management

Dispatch reduces reserved stock while keeping available
stock unchanged.

| Inventory | Before | After |
|-----------|-------:|------:|
| Available | 95 | 95 |
| Reserved | 5 | 2 |
| Physical | 100 | 97 |

A DISPATCHED stock movement is recorded for each order item.

### Transaction Safety

- The complete dispatch operation runs inside an atomic transaction.
- The order row is locked before status validation.
- Inventory rows are processed in ascending inventory ID order.
- Any failure rolls back all database changes.

### Audit History

Each successful dispatch records the status transition,
assigned rider and timestamp in OrderStatusHistory.

### HTTP Response Codes

| Status | Description |
|--------|-------------|
| 200 | Order dispatched successfully |
| 400 | Invalid status or insufficient reserved stock |
| 401 | Authentication required |
| 403 | Insufficient permissions |
| 404 | Order not found or not assigned to the rider |

### Automated Testing

22 automated test cases cover dispatch validation,
permissions, inventory deduction, duplicate requests,
transaction rollback and concurrent dispatch.

Test file: tests/test_order_dispatch.py

## Delivery Confirmation

Delivery confirmation records the successful handover
of an order to the customer.

### API Endpoint

POST /api/v1/rider/orders/{id}/deliver/

No request body is required.

### Business Rules

- Only authenticated active riders can confirm delivery.
- Riders can confirm only their assigned orders.
- The order must be in OUT_FOR_DELIVERY status.
- Duplicate delivery confirmations are rejected.
- Rider assignment is preserved for historical records.

### Status Transition

OUT_FOR_DELIVERY → DELIVERED

### Inventory Management

Delivery confirmation does not modify inventory.

Stock was already deducted during dispatch.
No additional stock movement is created.

### Rider Availability

A rider is considered busy when assigned to an order
with any of the following statuses:

- READY
- OUT_FOR_DELIVERY
- DELIVERY_FAILED

Availability is calculated dynamically from existing orders.

### Active Rider Account Restrictions

Administrators cannot transfer, deactivate or change the role
of a rider with an active order through Django Admin.

Restricted order statuses:

- READY
- OUT_FOR_DELIVERY
- DELIVERY_FAILED

Account changes are permitted when no active orders remain.
Unrelated profile updates remain allowed.

### Transaction Safety

Delivery confirmation uses atomic transactions
and order-level row locking.

The status update and history creation are rolled
back together if an operation fails.

### HTTP Response Codes

| Status | Description |
|--------|-------------|
| 200 | Delivery confirmed successfully |
| 400 | Invalid order status or duplicate confirmation |
| 401 | Authentication required |
| 403 | Insufficient permissions |
| 404 | Order not found or assigned to another rider |

### Automated Testing

19 automated test cases cover permissions, ownership,
status transitions, inventory preservation, rider
availability, rollback and concurrent confirmation.

Test file: tests/test_delivery_confirmation.py

## Failed Delivery

An assigned rider can report a failed delivery when the
customer cannot receive the order.

### API Endpoint

POST /api/v1/rider/orders/{id}/fail-delivery/

### Request Body

```json
{
  "failure_reason": "customer_refused"
}
```

### Supported Failure Reasons

- customer_unavailable
- customer_refused
- incorrect_address
- customer_unreachable
- other

### Business Rules

- Only authenticated active riders can report failure.
- Riders can only report failure for their assigned orders.
- Only OUT_FOR_DELIVERY orders can transition to DELIVERY_FAILED.
- A valid failure reason is required.
- Duplicate failure reports are rejected.
- Failed orders remain visible to the assigned rider.
- The rider remains busy until warehouse return.

### Status Transition

OUT_FOR_DELIVERY → DELIVERY_FAILED

### Inventory Behavior

Reporting a failed delivery does not modify available
or reserved inventory.

The rider still holds the dispatched products.
Stock restoration requires a separate warehouse
return confirmation.

### Transaction Safety

The service uses transaction.atomic() and select_for_update()
to prevent conflicting delivery outcomes.

Order status and history updates are performed within
the same transaction.

### HTTP Responses

| Status | Description |
| --- | --- |
| 200 | Failure reported successfully |
| 400 | Invalid reason or order status |
| 401 | Authentication required |
| 403 | Insufficient permissions |
| 404 | Order not found or assigned to another rider |

### Automated Testing

30 automated tests cover failure reasons, permissions,
ownership, inventory preservation, invalid transitions,
duplicate requests, rollback and concurrency.

Test file: tests/test_failed_delivery.py

## Warehouse Return Management

Warehouse packers can confirm the physical return of
products following a failed delivery.

### API Endpoint

POST /api/v1/warehouse/orders/{id}/return/

No request body is required.

### Business Rules

- Only active warehouse packers can confirm returns.
- Packers can only manage their assigned warehouse.
- Only DELIVERY_FAILED orders can be returned.
- All products must be physically received and sellable.
- Duplicate returns are rejected.
- Partial and damaged returns are deferred to V2.

### Status Transition

DELIVERY_FAILED → RETURNED

### Inventory Restoration

- Increase available stock by the returned quantity.
- Keep reserved stock unchanged.
- Create a RETURNED stock movement for each product.
- Record the packer responsible for receiving the goods.

### Rider Availability

The rider becomes available for another assignment
when no active orders remain.

The original rider assignment is preserved for audit purposes.

### Transaction Safety

- Atomic inventory and order updates.
- Order-level locking to prevent duplicate returns.
- Inventory row locking in deterministic order.
- Complete rollback if any operation fails.

### Service Functions

- return_order()
- return_stock()

### HTTP Responses

| Status | Description |
| --- | --- |
| 200 | Return confirmed successfully |
| 400 | Invalid status or duplicate return |
| 401 | Authentication required |
| 403 | Insufficient permissions |
| 404 | Order missing or belongs to another warehouse |

### Automated Testing

24 automated tests cover inventory restoration,
authorization, warehouse isolation, duplicate prevention,
multiple products, rollback and concurrent returns.

Test file: tests/test_warehouse_return.py

## Future Improvements

- Dispatch inventory management.
- Delivery tracking.
- Failed delivery handling.
--Partial warehouse returns.
- Damaged goods management.
- Returned product quality inspection records.
- GPS-based warehouse selection.
- Split-order fulfillment.
