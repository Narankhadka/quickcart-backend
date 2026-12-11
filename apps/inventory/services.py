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
