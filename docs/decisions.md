# QuickCart — Technical Decisions

This document records the architectural and technical decisions made during the development of QuickCart.

## 1. Project Architecture

- Selected Django and Django REST Framework for backend development.
- Selected PostgreSQL for data integrity and transaction management.
- Used a Python virtual environment to isolate project dependencies.
- Organized the project into modular Django applications.
- Used Git and GitHub for version control.
- Used environment variables to manage sensitive configuration.

## 2. Custom User Model

- Extended Django's AbstractUser to support custom authentication requirements.
- Removed username-based authentication and used email as the primary login identifier.
- Implemented a custom UserManager for user and superuser creation.
- Defined four user roles: customer, admin, packer, and rider.
- Used Django's built-in password hashing mechanism.

## 3. Authentication and Security

### Email Normalization and Authentication Consistency

- Normalize email addresses to lowercase during account creation
  and modification through Django Admin.
- Centralize email normalization in the custom UserManager.
- Support case-insensitive authentication for legacy email addresses.
- Prevent case-insensitive duplicate emails during admin validation.
- Reject authentication when multiple accounts match the same email.
- Preserve existing password validation and authentication security.

- Implemented user registration with email and password validation.
- Normalized email addresses and prevented case-insensitive duplicate registrations.
- Prevented users from assigning privileged roles during public registration.
- Selected SimpleJWT for token-based authentication.
- Configured access and refresh tokens.
- Implemented scoped authentication rate limiting of 10 requests per minute.
- Implemented case-insensitive email login using a custom
  SimpleJWT serializer.
- Preserved password case sensitivity and inactive account restrictions.
- Implemented dedicated JWT refresh throttling using
  Django REST Framework's ScopedRateThrottle.
- Limited refresh requests to 30 per minute per IP address.
- Maintained independent throttle scopes for authentication
  and token refresh.
- Return HTTP 429 with a Retry-After header when throttled.

### JWT Logout and Token Revocation

- Implemented authenticated logout using SimpleJWT token blacklisting.
- Set access token lifetime to 5 minutes.
- Set refresh token lifetime to 24 hours.
- Validate refresh token ownership before revocation.
- Preserve independent refresh tokens across multiple devices.
- Return HTTP 204 after successful logout.

### Password Validation Policy

- Require a minimum password length of 8 characters.
- Require at least one uppercase letter.
- Require at least one lowercase letter.
- Require at least one digit.
- Require at least one ASCII special character.
- Reject common and entirely numeric passwords.
- Reject passwords that are too similar to the user's email.
- Use object-level serializer validation to provide user
  information to Django's password validators.
- Centralize password complexity rules in a reusable
  custom Django password validator.
- Return field-specific HTTP 400 validation errors.

### JWT Refresh Token Rotation

- Enable refresh token rotation on every successful refresh request.
- Return both a new access token and a new refresh token.
- Blacklist the previously used refresh token after rotation.
- Reject previously rotated refresh tokens with HTTP 401.
- Require clients to replace their stored refresh token
  after every successful refresh request.
- Preserve independent refresh tokens across multiple devices.
- Maintain the existing refresh rate limit of 30 requests
  per minute per IP address.
- Remove expired token records using the SimpleJWT
  flushexpiredtokens management command.
- Schedule daily expired token cleanup in production.

### Authentication Endpoints

- POST /api/v1/auth/register/
- POST /api/v1/auth/login/
- POST /api/v1/auth/token/refresh/
- POST /api/v1/auth/logout/

### V1 Security Limitations

Existing access tokens remain valid until expiration
after logout.

Immediate session revocation and logout from all
devices are planned for V2.

## 4. Catalog Management

### Data Modeling

- Created Category and Product models.
- Established a one-to-many relationship between categories and products.
- Enforced unique category names.
- Used PROTECT to prevent deletion of categories referenced by products.
- Selected DecimalField instead of FloatField for accurate monetary calculations.
- Enforced positive product prices through a database-level CheckConstraint.
- Added a composite database index on category and is_active.
- Introduced is_active to support product deactivation without permanent deletion.

### SKU Implementation

- Added a unique Stock Keeping Unit (SKU) to identify individual products.
- Allowed products to have identical names while maintaining unique SKUs.
- Selected manually assigned SKUs for new products.
- Used staged schema and data migrations to preserve existing product records.
- Generated initial SKUs using existing product primary keys.
- Enforced SKU uniqueness and non-nullability at the database level.

### Product Details

- Introduced an optional Brand model with unique brand names.
- Protected brands referenced by existing products using PROTECT.
- Added product descriptions, package sizes and measurement units.
- Supported grams, kilograms, milliliters, liters and pieces.
- Added optional MRP alongside the existing selling price.
- Added creation and modification timestamps.
- Preserved unknown creation dates for existing products during migration.

### Pricing and Discounts

- Retained price as the actual selling price used during checkout.
- Required MRP to be greater than or equal to the selling price.
- Calculated discount amounts and percentages dynamically.
- Used Decimal arithmetic for accurate monetary calculations.
- Exposed calculated discounts as read-only API fields.

### Product Validation

- Shared validation logic between Django Admin and DRF serializers.
- Required size and unit to be provided together.
- Enforced positive package sizes.
- Restricted piece-based quantities to whole numbers.
- Validated partial updates against existing product values.
- Added database constraints to protect product data integrity.

### Product Image Management

- Added an optional ImageField to the Product model.
- Supported one image per product.
- Managed product image uploads through Django Admin.
- Stored image paths in PostgreSQL using Django's storage system.
- Excluded uploaded media files from version control.
- Preserved compatibility with products without images.

### Image Processing and Optimization

- Used Pillow for image validation and processing.
- Accepted JPEG, PNG and WebP images.
- Limited uploaded images to 500 KB.
- Limited input resolution to 20 megapixels.
- Rejected animated and corrupted images.
- Resized images within a maximum resolution of 1200 × 1200 pixels.
- Preserved aspect ratios and avoided unnecessary upscaling.
- Corrected image orientation using EXIF metadata.
- Preserved transparency where available.
- Converted uploaded images to WebP.
- Applied progressive quality reduction from 85 to 70.
- Enforced a maximum processed image size of 200 KB.
- Generated unique filenames using UUID4.

### Image Storage and Cleanup

- Configured local media storage for development.
- Served uploaded media through Django during development.
- Used Django signals to track image replacement and deletion.
- Scheduled unused image deletion using transaction.on_commit().
- Preserved existing images when database transactions roll back.
- Checked for shared image references before deleting files.
- Avoided reprocessing existing images during unrelated admin updates.

### Product Image API

- Exposed read-only image URLs through product endpoints.
- Returned null for products without images.
- Passed request context to serializers to generate absolute URLs.
- Restricted image uploads to Django Admin.
- Limited product API updates to submitted fields to preserve
  concurrent image changes.

### Image Storage Limitations

- Production media storage configuration remains pending.
- Failed storage deletions may leave unused files.
- Rolled-back uploads may require orphaned file cleanup.

### Catalog APIs

- Used DRF APIView for explicit control over API behavior.
- Implemented category and product management endpoints.
- Exposed brand, packaging, pricing and discount information.
- Used select_related to retrieve category and brand information
  without additional queries per product.
- Preserved compatibility with existing products.

### Django Admin

- Customized Category, Brand and Product admin interfaces.
- Organized product fields into information, packaging,
  pricing, status and timestamp sections.
- Enabled product searching by name, SKU and brand name.
- Enabled filtering by category, brand and active status.
- Made product timestamps read-only.

## 5. Authorization and Permissions

- Implemented role-based access control.
- Added IsCustomer permission to restrict customer-only APIs.
- Combined authentication and role checks to control access.
- Selected IsCustomer for use in future Cart and Checkout APIs.

## 6. Inventory Management

### Warehouse Management

- Created a Warehouse model to represent physical fulfillment locations.
- Enforced unique warehouse names.
- Added is_active to support warehouse deactivation.
- Selected ForeignKey instead of ManyToManyField because each staff member can belong to only one warehouse at a time.
- Used PROTECT to prevent deletion of warehouses referenced by users or inventory.

### Warehouse Assignment Rules

- Customers cannot be assigned to warehouses.
- Packers and riders require warehouse assignments.
- Warehouse assignment is optional for administrators.
- Implemented role-based warehouse validation using the model's clean() method.
- Model validation is enforced through Django Admin forms but is not automatically executed by direct ORM save operations.

### Stock Management Service

- Introduced a service layer to separate business logic from API views.
- Implemented add_stock() for warehouse inventory updates.
- Used transaction.atomic() to ensure atomic database operations.
- Used select_for_update() to prevent concurrent stock updates from causing lost updates.
- Automatically recorded stock additions in StockMovement.
- Implemented input validation using DRF serializers.
- Restricted stock addition to administrators and assigned packers.
- Prevented stock addition to inactive warehouses.
- Added 23 automated tests covering API behavior, authorization,
  input validation, transaction rollback, and concurrent stock updates.

### Inventory Modeling

- Created an Inventory model to track stock for each warehouse-product combination.
- Separated available and reserved stock quantities.
- Enforced unique warehouse-product combinations using a database-level UniqueConstraint.
- Used PositiveIntegerField to prevent negative stock quantities.
- Used PROTECT to preserve referenced warehouse and product records.

### Stock Movement Tracking

- Created a StockMovement model to maintain stock movement history.
- Defined five movement types: stock_in, reserve, release, dispatch, and return.
- Recorded movement quantity, reason, responsible user, and creation timestamp.
- Restricted manual modification and deletion of stock movement records through Django Admin.

### Django Admin

- Customized Warehouse, Inventory, and StockMovement admin interfaces.
- Added warehouse assignment fields to the User admin interface.
- Made available and reserved stock quantities read-only in Django Admin.
- Disabled manual creation, modification, and deletion of stock movement records.

## API Documentation

- Selected drf-spectacular for OpenAPI schema generation.
- Configured Swagger UI for interactive API documentation.
- Configured ReDoc for API reference documentation.
- Used extend_schema decorators to document APIView endpoints.
- Defined separate response serializers for paginated
  catalog responses and stock management.
- Documented search and pagination parameters.
- Organized endpoints into Authentication, Catalog,
  and Inventory groups.
- Integrated JWT authentication into Swagger UI.
- Validated the OpenAPI schema with zero errors and warnings.
- Documented 12 API operations.
- All 109 automated regression tests passed.

## Demo Data Management

- Introduced a dedicated core application for shared functionality.
- Implemented a custom seed_demo management command.
- Added 5 categories, 20 products, 3 warehouses, and 9 demo users.
- Configured warehouse assignments for packers and riders.
- Reused the add_stock service to initialize inventory and stock movements.
- Used atomic transactions to maintain data integrity.
- Implemented idempotent data initialization.
- Preserved existing stock quantities and user passwords.
- Used secure password hashing without hardcoded demo credentials.
- Restricted command execution to DEBUG mode.
- Added 7 automated tests for demo data management.

### Inventory Identity Protection

- Prevent modification of existing inventory records through Django Admin.
- Preserve historical relationships between inventory, order items
  and stock movements.
- Allow the creation of new inventory records with zero stock quantities.
- Keep stock adjustments within dedicated inventory services.
- Add regression tests for inventory creation and modification restrictions.

Changing the product or warehouse of an existing inventory record
could compromise historical order and stock movement integrity.

## 7. Testing and Code Quality

- Selected pytest and pytest-django for automated testing.
- Used Ruff for code linting and formatting.
- Configured GitHub Actions for continuous integration.
- Used PostgreSQL in the CI environment.
- Verified database constraints, authentication, authorization, and model validation through automated tests.

## 8. Order and Checkout Management

### Order Architecture

- Introduced a dedicated orders application.
- Separated checkout and cancellation business logic into services.
- Used serializers for request validation and response serialization.
- Restricted customer order endpoints using IsCustomer.
- Implemented customer-specific order querysets.

### Automatic Warehouse Selection

- Selected backend-controlled warehouse allocation.
- Used case-insensitive delivery area matching.
- Required a single warehouse to fulfill the entire cart.
- Selected the lowest eligible warehouse ID for deterministic allocation.
- Deferred GPS-based allocation and split orders to future versions.

### Order Pricing and Historical Data

- Calculated order totals using backend-controlled product prices.
- Used Decimal for monetary calculations.
- Stored product names and unit prices as historical snapshots.
- Matched order item product name capacity to the catalog model.
- Preserved order items after cancellation.

### Inventory Reservation

- Reserved inventory during checkout.
- Kept cart operations independent of inventory reservations.
- Recorded reservation and release operations through StockMovement.
- Preserved physical stock during reservation and cancellation.

### Idempotency

- Required an Idempotency-Key HTTP header for checkout.
- Scoped idempotency keys to individual customers.
- Enforced a database-level unique constraint.
- Checked existing orders before validating empty carts.
- Rejected key reuse with different delivery details.
- Returned HTTP 201 for successful checkout retries.

### Transaction Management

- Used transaction.atomic() for checkout and cancellation.
- Locked cart rows to coordinate concurrent checkout requests.
- Locked inventory rows using select_for_update().
- Acquired inventory locks in deterministic ascending ID order.
- Revalidated stock after acquiring inventory locks.
- Rejected checkout when selected inventory became insufficient.
- Deferred automatic warehouse reselection during stock contention.

### Order Cancellation

- Restricted customer cancellation to confirmed orders.
- Locked order rows before validating cancellation eligibility.
- Released reserved inventory within the cancellation transaction.
- Prevented duplicate stock releases.
- Recorded cancellation status history.
- Required future warehouse transitions to follow the same
  order locking strategy.

### Error Handling

- Introduced OrderError for business rule violations.
- Introduced OrderNotFoundError for inaccessible orders.
- Introduced InsufficientReservedStock for stock release failures.
- Used exception chaining to preserve original error causes.
- Returned HTTP 404 for missing and inaccessible customer orders.

### Query Optimization

- Used select_related() for warehouse relationships.
- Used prefetch_related() for nested order items.
- Used bulk_create() for order item creation.
- Added a composite index on warehouse and order status.

### Automated Testing

- Added 66 order and checkout test cases.
- Verified customer-level data isolation.
- Verified database constraints and input boundaries.
- Verified transaction rollback after partial operations.
- Tested concurrent checkout using separate database connections.
- Tested overselling prevention.
- Tested concurrent idempotent requests.
- Tested duplicate cancellation prevention.
- Verified all 223 project tests locally.

## 9. Warehouse Order Management

- Introduced IsWarehousePacker permission.
- Restricted order access to assigned active warehouses.
- Implemented warehouse-specific order serializers.
- Excluded customer addresses and pricing from packer responses.
- Implemented confirmed-to-preparing and preparing-to-ready transitions.
- Centralized order locking and status history creation in reusable helpers.
- Used atomic transactions and row-level locking.
- Prevented concurrent cancellation and preparation from both succeeding.
- Preserved reserved inventory during preparation and packing.
- Added 19 automated warehouse order tests.

## 10. Rider Assignment

### Manual Rider Assignment

V1 uses manual rider assignment by warehouse packers.

This keeps the allocation workflow simple while allowing
warehouse staff to control delivery operations.

Automatic rider allocation is planned for future versions.

### Warehouse Isolation

Riders can only be assigned to orders belonging to their
assigned warehouse.

Warehouse identity is validated using warehouse IDs,
even when multiple warehouses serve the same area.

### Rider Availability

A rider can have only one active order at a time.

A rider is considered busy when assigned to an order
with any of the following statuses:

- READY
- OUT_FOR_DELIVERY
- DELIVERY_FAILED

Availability is calculated dynamically using the
is_rider_busy() function.

### Active Rider Account Protection

- Prevent warehouse transfers while a rider has an active order.
- Prevent role changes and account deactivation during active orders.
- Allow unrelated profile updates.
- Allow account changes after successful delivery or warehouse return.
- Reuse the existing is_rider_busy() function.
- Use form-level validation to validate multiple account fields.
- Use select_for_update() to prevent race conditions between
  rider assignment and account modifications.

These restrictions prevent administrative changes from interrupting
active delivery workflows.

### Assignment and Dispatch

Rider assignment and order dispatch are separate operations.

An assigned order remains in READY status until the rider
collects the order from the warehouse.

Inventory remains reserved until dispatch.

### Transaction Safety

Rider assignment uses transaction.atomic() and
select_for_update() to protect against concurrent assignments.

The locking order is:

1. Order row.
2. Rider user row.
3. Rider availability check.
4. Assignment update.

This ensures competing requests revalidate availability
after acquiring the required locks.

### API Response Design

Warehouse order responses include a nullable rider_id field
to expose assignment information without unnecessarily
exposing rider personal details.

## 11. Rider Order Management

### Access Control

A dedicated IsRider permission class restricts access
to authenticated and active riders.

### Data Isolation

Orders are filtered using the authenticated rider
rather than a client-provided rider ID.

This prevents riders from accessing orders assigned
to other riders.

### Active Order Visibility

Only orders with the following statuses are visible:

- READY
- OUT_FOR_DELIVERY

Completed and inactive orders are excluded from
the active delivery workflow.

### Read-Only API Design

Rider order endpoints support list and retrieve
operations only.

Future order status transitions will use dedicated
service functions and API actions.

### Query Optimization

The API uses select_related() and prefetch_related()
to prevent N+1 database queries.

### Data Privacy

A dedicated RiderOrderSerializer exposes only the
information required for delivery operations.

## 12. Order Dispatch

### Rider-Confirmed Pickup

V1 uses rider-confirmed pickup to initiate dispatch.

The warehouse packer physically hands over the order,
and the assigned rider confirms collection through the API.

Two-step handover verification may be introduced in V2.

### Inventory Accounting

Available stock is reduced during checkout.

Dispatch reduces only reserved stock because the products
physically leave the warehouse at this stage.

This prevents duplicate stock deduction.

### Transaction Safety

The dispatch operation uses an atomic transaction
and row-level locking.

The order is locked before validating its status.
Inventory rows are processed in ascending inventory ID
order to reduce deadlock risk.

Any failure rolls back inventory changes, stock movements,
order status updates and status history.

### Authorization

Only the assigned active rider can dispatch an order.

The rider identity is obtained from the authenticated
request, while dispatch quantities are retrieved from
stored order items.

### Duplicate Dispatch Prevention

Only READY orders can transition to OUT_FOR_DELIVERY.

Repeated dispatch requests are rejected to prevent
duplicate inventory deductions.

## 13. Delivery Confirmation

### Rider-Confirmed Delivery

V1 allows the assigned rider to confirm successful
delivery after handing over the order to the customer.

Customer OTP verification may be introduced in V2.

### Status Transition

Only OUT_FOR_DELIVERY orders can transition to DELIVERED.

Delivered orders cannot be confirmed again.

### Inventory Preservation

Delivery confirmation does not modify inventory because
stock was already deducted during dispatch.

### Rider Availability

Rider availability is derived from active order statuses.

Once an order is delivered, the rider becomes available
for another assignment if no active orders remain.

The rider relationship is preserved for historical records.

### Transaction Safety

Atomic transactions and row-level locking prevent
duplicate delivery confirmation during concurrent requests.

Order status updates and history creation are performed
within the same transaction.

## 14. Failed Delivery

### Failure Reporting

Only the assigned active rider can report a delivery failure.

A failure reason is required and validated against
predefined choices.

### Failure Reason Storage

Failure reasons are stored in OrderStatusHistory
to preserve the historical context of each transition.

### Inventory Consistency

Failed deliveries do not automatically restore stock
because the products remain with the rider.

Warehouse return confirmation will handle stock restoration.

### Rider Availability

Riders remain busy while holding failed delivery products.

DELIVERY_FAILED orders remain visible until warehouse return.

### Transaction Safety

Atomic transactions and row-level locking prevent
duplicate failure reports and conflicting delivery outcomes.

Order status changes and history creation are performed
within the same transaction.

## 15. Warehouse Return Management

### Return Authorization

Only active packers assigned to the order's warehouse
can confirm product returns.

Riders cannot confirm their own returns to maintain
separation of duties.

### Inventory Restoration

Available stock increases by the returned quantity.
Reserved stock remains unchanged because it was
already deducted during dispatch.

Each returned product creates a RETURNED stock movement.

### Return Policy

V1 supports complete returns of sellable products only.

Partial returns and damaged goods management are
deferred to future versions.

### Rider Availability

Riders remain busy until warehouse return confirmation.

The original rider assignment is preserved for
historical tracking.

### Transaction and Concurrency

Atomic transactions ensure inventory restoration,
stock movements and order history are saved together.

Row-level locking prevents duplicate returns.

Inventory rows are processed in ascending ID order
to reduce deadlock risk.

### Order Pagination

- Implemented page-number pagination using DRF PageNumberPagination.
- Configured a fixed page size of 20 orders.
- Applied pagination to customer and warehouse order listings.
- Preserved existing authorization and data isolation rules.
- Maintained deterministic ordering using descending order IDs.
- Excluded rider order listings from pagination.
- Added automated tests for pagination, navigation,
  invalid pages and data isolation.

  ### Checkout Query Optimization

- Identified an N+1 query problem during warehouse selection.
- Replaced per-warehouse queries with Django Prefetch.
- Used in-memory dictionaries for stock availability checks.
- Preserved deterministic warehouse selection and row locking.
- Reduced warehouse selection from 11 queries to 2 when
  checking 10 warehouses before finding sufficient stock.
- Added regression tests to prevent query count increases.

The optimization trades additional memory usage for fewer
database round trips.

### Current Test Coverage

| Module | Tests |
| --- | ---: |
| Authentication | 51 |
| Catalog | 59 |
| Product Images | 16 |
| Permissions | 5 |
| Inventory Models and Admin | 21 |
| Stock Management | 23 |
| Seed Demo Data | 7 |
| Cart Management | 41 |
| Order and Checkout | 79 |
| Warehouse Order Management | 19 |
| Rider Assignment | 57 |
| Rider Order Management | 17 |
| Order Dispatch | 22 |
| Delivery Confirmation | 19 |
| Failed Delivery | 30 |
| Warehouse Return | 24 |
| Production Settings | 6 |
| Order Pagination | 2 |
| **Total** | **498** |

### Latest Verification

- All 498 automated tests passed against isolated PostgreSQL.
- Product image upload and WebP conversion verified.
- Image size restrictions and invalid upload rejection verified.
- Image resizing and aspect ratio preservation verified.
- Product image API responses verified.
- Image replacement, removal and deletion cleanup verified.
- Transaction rollback protection verified.
- Shared image preservation verified.
- Product price updates preserve concurrent image changes.
- Product pricing and discount calculations verified.
- Product packaging validation verified.
- Partial product update validation verified.
- Product database constraints verified.
- Product query count regression tests passed.
- Admin email normalization verified.
- Legacy email authentication verified.
- Case-insensitive duplicate email protection verified.
- Warehouse deactivation restrictions verified.
- Concurrent checkout and warehouse deactivation verified.
- Active rider role modification restrictions verified.
- Active rider deactivation restrictions verified.
- Free rider account modifications verified.
- Existing inventory modification restrictions verified.
- Inventory creation with zero stock quantities verified.
- Warehouse selection query count regression tests passed.
- Production security settings verified.
- Static file collection verified.
- Password similarity validation verified.
- Password complexity requirements verified.
- Invalid registration attempts do not create user accounts.
- JWT refresh token rotation and blacklisting verified.
- Previously rotated refresh token rejection verified.
- Refresh token throttling verified with token rotation.
- Expired token cleanup command executed successfully.
- All 24 warehouse return tests passed.
- All 30 failed delivery tests passed.
- Concurrent warehouse return tests passed.
- Transaction rollback tests passed.
- Inventory restoration and warehouse isolation verified.
- Ruff linting and formatting checks passed.
- Django system checks reported no issues.
- No pending model migrations detected.
- OpenAPI schema validation completed successfully.
- Git diff whitespace checks passed.

## Production Settings and Environment Configuration

### Settings Architecture

Django settings are separated into environment-specific modules.

| File | Responsibility |
| --- | --- |
| base.py | Shared application configuration |
| development.py | Local development settings |
| production.py | Production security settings |

### Environment Selection

- manage.py defaults to development settings.
- pytest uses development settings.
- WSGI and ASGI default to production settings.
- DJANGO_SETTINGS_MODULE supports explicit environment selection.

### Production Security

- Disable DEBUG in production.
- Require explicit allowed hosts.
- Reject empty and unrestricted wildcard host configurations.
- Enable HTTPS redirection.
- Enable secure session and CSRF cookies.
- Configure HSTS through environment variables.
- Enable HSTS after successful HTTPS deployment.

### Static Files

- Configure STATIC_URL and STATIC_ROOT.
- Collect static assets using collectstatic.
- Exclude generated static files from version control.

### Environment Variables

- Store sensitive configuration outside source control.
- Provide .env.example as a configuration template.
- Exclude .env from Git.

### Automated Testing

Six automated tests cover production security settings,
invalid host configurations and configurable HSTS duration.
