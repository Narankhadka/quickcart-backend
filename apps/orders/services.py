from decimal import Decimal

from django.db import connection, transaction
from django.db.models import Prefetch

from apps.accounts.models import User
from apps.cart.models import Cart
from apps.inventory.models import Inventory, Warehouse
from apps.inventory.services import (
    InsufficientReservedStock,
    dispatch_stock,
    release_stock,
    reserve_stock,
    return_stock,
)

from .models import Order, OrderItem, OrderStatusHistory


class OrderError(Exception):
    pass


class OrderNotFoundError(OrderError):
    pass


def select_warehouse(*, area, cart_items):
    required_quantities = {item.product_id: item.quantity for item in cart_items}

    if not required_quantities:
        raise OrderError("Cart is empty.")

    # Fetch only the products required by the cart.
    inventory_queryset = Inventory.objects.filter(
        product_id__in=required_quantities.keys(),
    )

    # Fetch inventory for all candidate warehouses in one query.
    warehouses = (
        Warehouse.objects.filter(
            area__iexact=area.strip(),
            is_active=True,
        )
        .order_by("id")
        .prefetch_related(
            Prefetch(
                "inventory_set",
                queryset=inventory_queryset,
                to_attr="available_inventory",
            )
        )
    )

    for warehouse in warehouses:
        # Use prefetched data without additional database queries.
        available_stock = {
            inventory.product_id: inventory.available for inventory in warehouse.available_inventory
        }

        if all(
            available_stock.get(product_id, 0) >= quantity
            for product_id, quantity in required_quantities.items()
        ):
            return warehouse

    raise OrderError("No suitable warehouse found for your order.")


def _check_warehouse_active(warehouse):
    # Allow concurrent checkouts while preventing warehouse deactivation.
    table = connection.ops.quote_name(Warehouse._meta.db_table)

    with connection.cursor() as cursor:
        cursor.execute(
            f"SELECT id FROM {table} WHERE id = %s AND is_active FOR SHARE",
            [warehouse.pk],
        )

        if cursor.fetchone() is None:
            raise OrderError("Warehouse is no longer active. Please retry checkout.")


@transaction.atomic
def place_order(
    *,
    customer,
    address,
    area,
    idempotency_key,
):
    if customer.role != "customer":
        raise OrderError("Only customers can place orders.")

    cart = Cart.objects.select_for_update().filter(customer=customer).first()
    existing_order = Order.objects.filter(
        customer=customer,
        idempotency_key=idempotency_key,
    ).first()

    if existing_order is not None:
        if existing_order.address != address or existing_order.area != area:
            raise OrderError("Idempotency key already used with different details.")

        return existing_order

    if cart is None:
        raise OrderError("Cart is empty.")

    cart_items = list(cart.items.select_related("product").all())
    if not cart_items:
        raise OrderError("Cart is empty.")

    for item in cart_items:
        if not item.product.is_active:
            raise OrderError(f"Product '{item.product.name}' is no longer available.")
    warehouse = select_warehouse(area=area, cart_items=cart_items)
    _check_warehouse_active(warehouse)

    inventories = list(
        Inventory.objects.select_for_update()
        .filter(
            warehouse=warehouse,
            product_id__in=[item.product_id for item in cart_items],
        )
        .order_by("id")
    )

    inventory_map = {inventory.product_id: inventory for inventory in inventories}

    for item in cart_items:
        inventory = inventory_map.get(item.product_id)

        if inventory is None:
            raise OrderError(f"Inventory not found for {item.product.name}")

        if inventory.available < item.quantity:
            raise OrderError(f"Insufficient stock for {item.product.name}")
    for item in cart_items:
        reserve_stock(
            inventory=inventory_map[item.product_id],
            quantity=item.quantity,
            user=customer,
        )
    total = sum(
        (item.product.price * item.quantity for item in cart_items),
        Decimal("0.00"),
    )

    order = Order.objects.create(
        customer=customer,
        warehouse=warehouse,
        address=address,
        area=area,
        total=total,
        status=Order.Status.CONFIRMED,
        idempotency_key=idempotency_key,
    )

    OrderItem.objects.bulk_create(
        [
            OrderItem(
                order=order,
                inventory=inventory_map[item.product_id],
                product_name=item.product.name,
                unit_price=item.product.price,
                quantity=item.quantity,
            )
            for item in cart_items
        ]
    )

    OrderStatusHistory.objects.create(
        order=order,
        from_status="",
        to_status=Order.Status.CONFIRMED,
        changed_by=customer,
    )
    cart.items.all().delete()

    return order


@transaction.atomic
def cancel_order(*, customer, order_id):
    if customer.role != "customer":
        raise OrderError("Only customers can cancel orders.")

    order = Order.objects.select_for_update().filter(id=order_id, customer=customer).first()
    if order is None:
        raise OrderNotFoundError("Order not found.")
    if order.status != Order.Status.CONFIRMED:
        raise OrderError("Only confirmed orders can be canceled.")

    order_items = list(order.items.select_related("inventory").order_by("inventory_id"))

    try:
        for item in order_items:
            release_stock(
                inventory=item.inventory,
                quantity=item.quantity,
                user=customer,
            )
    except InsufficientReservedStock as error:
        raise OrderError("Insufficient reserved stock to cancel this order.") from error

    previous_status = order.status

    order.status = Order.Status.CANCELLED
    order.save(update_fields=["status", "updated_at"])

    OrderStatusHistory.objects.create(
        order=order,
        from_status=previous_status,
        to_status=Order.Status.CANCELLED,
        changed_by=customer,
    )
    return order


def _get_locked_warehouse_order(*, packer, order_id):
    if packer.role != User.Role.PACKER or not packer.is_active:
        raise OrderError("Only active packers can manage orders.")

    if packer.warehouse_id is None or not packer.warehouse.is_active:
        raise OrderError("An active warehouse assignment is required")

    order = (
        Order.objects.select_for_update()
        .filter(
            id=order_id,
            warehouse_id=packer.warehouse_id,
        )
        .first()
    )
    if order is None:
        raise OrderNotFoundError("Order not found.")
    return order


def _change_order_status(*, order, new_status, user, failure_reason=""):
    previous_status = order.status

    order.status = new_status
    order.save(update_fields=["status", "updated_at"])

    OrderStatusHistory.objects.create(
        order=order,
        from_status=previous_status,
        to_status=new_status,
        changed_by=user,
        failure_reason=failure_reason,
    )
    return order


@transaction.atomic
def start_preparing_order(*, packer, order_id):

    order = _get_locked_warehouse_order(packer=packer, order_id=order_id)

    if order.status != Order.Status.CONFIRMED:
        raise OrderError("Only confirmed orders can be prepared.")

    return _change_order_status(
        order=order,
        new_status=Order.Status.PREPARING,
        user=packer,
    )


@transaction.atomic
def mark_order_as_ready(*, packer, order_id):
    order = _get_locked_warehouse_order(packer=packer, order_id=order_id)

    if order.status != Order.Status.PREPARING:
        raise OrderError("Only preparing orders can be marked as ready.")

    return _change_order_status(
        order=order,
        new_status=Order.Status.READY,
        user=packer,
    )


def is_rider_busy(*, rider):
    return Order.objects.filter(
        rider=rider,
        status__in=[
            Order.Status.READY,
            Order.Status.OUT_FOR_DELIVERY,
            # RIDER still holds the goods until warehouse return.
            Order.Status.DELIVERY_FAILED,
        ],
    ).exists()


@transaction.atomic
def assign_rider(*, packer, order_id, rider_id):
    order = _get_locked_warehouse_order(packer=packer, order_id=order_id)
    if order.status != Order.Status.READY:
        raise OrderError("Only ready orders can be assigned.")

    if order.rider_id is not None:
        raise OrderError("Order already has a rider.")

    rider = (
        User.objects.select_for_update()
        .filter(
            pk=rider_id,
            role=User.Role.RIDER,
            is_active=True,
            warehouse_id=order.warehouse_id,
        )
        .first()
    )
    if rider is None:
        raise OrderError("Invalid or unavailable rider.")

    if is_rider_busy(rider=rider):
        raise OrderError("Rider is already busy.")

    order.rider = rider

    order.save(update_fields=["rider", "updated_at"])

    return order


@transaction.atomic
def dispatch_order(*, rider, order_id):
    if not rider.is_active or rider.role != User.Role.RIDER:
        raise OrderError("Only active riders can dispatch orders.")

    # lock the order to prevent duplicate dispatch requests.

    order = (
        Order.objects.select_for_update()
        .filter(
            pk=order_id,
            rider=rider,
        )
        .first()
    )

    if order is None:
        raise OrderNotFoundError("Order not found.")

    if order.status != Order.Status.READY:
        raise OrderError("Only ready orders can be dispatched.")

    order_items = order.items.select_related("inventory").order_by("inventory_id")
    try:
        for item in order_items:
            dispatch_stock(
                inventory=item.inventory,
                quantity=item.quantity,
                user=rider,
            )
    except InsufficientReservedStock as error:
        raise OrderError(str(error)) from error

    return _change_order_status(
        order=order,
        new_status=Order.Status.OUT_FOR_DELIVERY,
        user=rider,
    )


@transaction.atomic
def delivery_order(*, rider, order_id):
    if not rider.is_active or rider.role != User.Role.RIDER:
        raise OrderError("Only active riders can confirm delivery.")

    # Lock the order to prevent duplicate delivery confirmation.

    order = (
        Order.objects.select_for_update()
        .filter(
            pk=order_id,
            rider=rider,
        )
        .first()
    )

    if order is None:
        raise OrderNotFoundError("Order not found.")

    if order.status != Order.Status.OUT_FOR_DELIVERY:
        raise OrderError("Only dispatched orders can be delivered.")

    return _change_order_status(
        order=order,
        new_status=Order.Status.DELIVERED,
        user=rider,
    )


@transaction.atomic
def fail_delivery(*, rider, order_id, failure_reason):
    if rider.role != User.Role.RIDER or not rider.is_active:
        raise OrderError("Only active riders can report a failed delivery.")

    valid_reasons = OrderStatusHistory.FailureReason.values

    if failure_reason not in valid_reasons:
        raise OrderError("Invalid failure reason.")

    order = (
        Order.objects.select_for_update()
        .filter(
            id=order_id,
            rider=rider,
        )
        .first()
    )

    if order is None:
        raise OrderNotFoundError("Order not found.")

    if order.status != Order.Status.OUT_FOR_DELIVERY:
        raise OrderError("Order is not out for delivery.")

    return _change_order_status(
        order=order,
        new_status=Order.Status.DELIVERY_FAILED,
        user=rider,
        failure_reason=failure_reason,
    )


@transaction.atomic
def return_order(*, packer, order_id):
    order = _get_locked_warehouse_order(
        packer=packer,
        order_id=order_id,
    )

    if order.status != Order.Status.DELIVERY_FAILED:
        raise OrderError("Only failed deliveries can be returned.")

    # Process inventory in a consistent order to reduce deadlocks.

    order_items = order.items.select_related("inventory").order_by("inventory_id")
    for item in order_items:
        return_stock(
            inventory=item.inventory,
            quantity=item.quantity,
            user=packer,
        )

    return _change_order_status(
        order=order,
        new_status=Order.Status.RETURNED,
        user=packer,
    )
