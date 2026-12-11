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

- Implemented user registration with email and password validation.
- Normalized email addresses and prevented case-insensitive duplicate registrations.
- Prevented users from assigning privileged roles during public registration.
- Selected SimpleJWT for token-based authentication.
- Configured access and refresh tokens.
- Set the access token lifetime to 30 minutes.
- Implemented scoped authentication rate limiting of 10 requests per minute.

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

### Catalog APIs

- Used DRF APIView for explicit control over API behavior.
- Implemented category and product management endpoints.
- Optimized product queries using select_related to reduce unnecessary database queries.

### Django Admin

- Customized Category and Product admin interfaces.
- Displayed product IDs, names, SKUs, categories, prices, and active status.
- Enabled product searching by name and SKU.
- Enabled filtering by category and active status.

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

## 7. Testing and Code Quality

- Selected pytest and pytest-django for automated testing.
- Used Ruff for code linting and formatting.
- Configured GitHub Actions for continuous integration.
- Used PostgreSQL in the CI environment.
- Verified database constraints, authentication, authorization, and model validation through automated tests.

### Current Test Coverage

| Module | Tests |
| --- | ---: |
| Authentication | 20 |
| Catalog | 42 |
| Permissions | 5 |
| Inventory Models | 19 |
| Stock Management | 23 |
| Seed Demo Data | 7 |
| **Total** | **116** |

### Latest Verification

- All 109 automated tests passed.
- Ruff linting and formatting completed successfully.
- Django system checks reported no issues.
- No pending model migrations detected.
