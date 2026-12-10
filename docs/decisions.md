# QuickCart — Technical Decisions

This document records the architectural and technical decisions made during the development of QuickCart.

## Day 1 — Project Initialization

- Selected Django and Django REST Framework for backend development.
- Selected PostgreSQL as the relational database for data integrity and transaction management.
- Used a Python virtual environment to isolate project dependencies.
- Organized the project into modular Django applications.
- Used Git and GitHub for version control.
- Used environment variables to manage sensitive configuration.

## Day 2 — Custom User Model

- Extended Django's AbstractUser to support custom authentication requirements.
- Removed username-based authentication and used email as the primary login identifier.
- Implemented a custom UserManager for user and superuser creation.
- Defined four user roles: customer, admin, packer, and rider.
- Used Django's built-in password hashing mechanism.

## Day 8 — Authentication and Security

Implemented ahead of the original development schedule.

- Implemented user registration with email and password validation.
- Normalized email addresses and prevented case-insensitive duplicate registrations.
- Prevented users from assigning privileged roles during public registration.
- Selected SimpleJWT for token-based authentication.
- Configured access and refresh tokens.
- Set the access token lifetime to 30 minutes.
- Implemented scoped authentication rate limiting of 10 requests per minute.
- Used pytest and pytest-django for automated testing.
- Successfully verified 20 automated authentication tests.

## Day 3 — Catalog Models

- Created Category and Product models.
- Established a one-to-many relationship between categories and products.
- Enforced unique category names.
- Used PROTECT to prevent deletion of categories referenced by products.
- Selected DecimalField instead of FloatField for accurate monetary calculations.
- Enforced positive product prices through a database-level CheckConstraint.
- Added a composite database index on category and is_active.
- Introduced is_active to support product deactivation without permanent deletion.

## Day 9 — Customer Permission

- Added IsCustomer permission to restrict customer-only APIs.
- Used authentication and role checks to control access.
- Added 5 permission tests covering anonymous users and all four roles.
- All 67 automated tests passed.
- IsCustomer will be used in the Cart and Checkout APIs.

### SKU Implementation

- Added a unique Stock Keeping Unit (SKU) to identify individual products.
- Allowed products to have identical names while maintaining unique SKUs.
- Selected manually assigned SKUs for new products.
- Used staged schema and data migrations to preserve existing product records.
- Generated initial SKUs using existing product primary keys.
- Enforced SKU uniqueness and non-nullability at the database level.

### Django Admin

- Customized Category and Product admin interfaces.
- Displayed product IDs, names, SKUs, categories, prices, and active status.
- Enabled product searching by name and SKU.
- Enabled filtering by category and active status.

### Verification

- Passed all seven manual catalog model tests.
- Passed all 20 existing automated authentication tests.
- Django system checks reported no issues.
- No pending model migrations were detected.

### Roadmap Improvements

SKU support, staged data migrations, and customized Django Admin were added as practical improvements beyond the original Day 3 implementation.
