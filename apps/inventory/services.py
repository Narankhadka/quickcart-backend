from django.db import transaction

from .models import Inventory, StockMovement


@transaction.atomic
def add_stock(*, warehouse, product, quantity, user):
    if quantity <= 0:
        raise ValueError("Quantity must be greater than zero.")

    inventory, _ = Inventory.objects.get_or_create(
        warehouse=warehouse,
        product=product,
    )

    inventory = Inventory.objects.select_for_update().get(pk=inventory.pk)

    inventory.available += quantity
    inventory.save(update_fields=["available"])

    StockMovement.objects.create(
        inventory=inventory,
        type=StockMovement.Type.STOCK_IN,
        quantity=quantity,
        created_by=user,
    )
    return inventory


class InsufficientReservedStock(ValueError):
    pass


@transaction.atomic
def reserve_stock(*, inventory, quantity, user):
    if quantity <= 0:
        raise ValueError("Quantity must be greater than zero.")

    inventory = Inventory.objects.select_for_update().get(pk=inventory.pk)

    if inventory.available < quantity:
        raise ValueError("Insufficient stock available.")

    inventory.available -= quantity
    inventory.reserved += quantity

    inventory.save(update_fields=["available", "reserved"])
    StockMovement.objects.create(
        inventory=inventory,
        type=StockMovement.Type.RESERVED,
        quantity=quantity,
        created_by=user,
    )
    return inventory


@transaction.atomic
def release_stock(*, inventory, quantity, user):
    if quantity <= 0:
        raise ValueError("Quantity must be greater than zero.")

    inventory = Inventory.objects.select_for_update().get(pk=inventory.pk)

    if inventory.reserved < quantity:
        raise InsufficientReservedStock("Insufficient reserved stock.")

    inventory.reserved -= quantity
    inventory.available += quantity
    inventory.save(update_fields=["available", "reserved"])
    StockMovement.objects.create(
        inventory=inventory,
        type=StockMovement.Type.RELEASED,
        quantity=quantity,
        created_by=user,
    )
    return inventory


@transaction.atomic
def dispatch_stock(*, inventory, quantity, user):
    if quantity <= 0:
        raise ValueError("Quantity must be greater than zero.")

    # lock the inventory row to prevent concurrent stock changes.
    inventory = Inventory.objects.select_for_update().get(
        pk=inventory.pk,
    )

    if inventory.reserved < quantity:
        raise InsufficientReservedStock("Insufficient reserved stock.")

    # Available stock was already reduced during checkout.
    # Dispatch only removes reserved stock.

    inventory.reserved -= quantity

    inventory.save(update_fields=["reserved"])

    StockMovement.objects.create(
        inventory=inventory,
        type=StockMovement.Type.DISPATCHED,
        quantity=quantity,
        created_by=user,
    )
    return inventory


@transaction.atomic
def return_stock(*, inventory, quantity, user):
    if quantity <= 0:
        raise ValueError("Quantity must be greater than zero.")

    # lock the inventory row to prevent concurrent updates.

    inventory = Inventory.objects.select_for_update().get(
        pk=inventory.pk,
    )
    # Return goods become available for sale again
    inventory.available += quantity
    inventory.save(update_fields=["available"])

    StockMovement.objects.create(
        inventory=inventory,
        type=StockMovement.Type.RETURNED,
        quantity=quantity,
        created_by=user,
    )
    return inventory
