from django.core.exceptions import ValidationError


def validate_product_details(*, price, mrp, size, unit):
    errors = {}

    # Validate selling price and MRP.
    if price is not None and price <= 0:
        errors["price"] = "Price must be greater than zero."

    if mrp is not None and price is not None:
        if mrp < price:
            errors["mrp"] = "MRP must be greater than or equal to the selling price."

    # Validate product size and unit.
    if size is not None:
        if size <= 0:
            errors["size"] = "Size must be greater than zero."

        elif unit == "pcs" and size % 1 != 0:
            errors["size"] = "Pieces must be a whole number."

        if not unit:
            errors["unit"] = "Unit is required when size is provided."

    elif unit:
        errors["size"] = "Size is required when unit is provided."

    if errors:
        raise ValidationError(errors)
