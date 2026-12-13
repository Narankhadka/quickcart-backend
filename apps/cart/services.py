from decimal import Decimal

from django.db import transaction

from .models import Cart, CartItem


class CartError(Exception):
    pass


class CartItemNotFoundError(CartError):
    pass


@transaction.atomic
def add_item_to_cart(*, customer, product, quantity):
    if customer.role != "customer":
        raise CartError("Only customers can have a cart.")
    if not product.is_active:
        raise CartError("This product is inactive.")

    if not 1 <= quantity <= 50:
        raise CartError("Quantity must be between 1 and 50.")
    cart, _ = Cart.objects.get_or_create(customer=customer)
    cart = Cart.objects.select_for_update().get(pk=cart.pk)

    if CartItem.objects.filter(cart=cart, product=product).exists():
        raise CartError("Product already in cart. Use update instead.")

    item = CartItem.objects.create(
        cart=cart,
        product=product,
        quantity=quantity,
    )
    cart.save(update_fields=["updated_at"])

    return item


@transaction.atomic
def update_cart_item(*, customer, item_id, quantity):
    if customer.role != "customer":
        raise CartError("Only customers can have a cart.")

    if not 1 <= quantity <= 50:
        raise CartError("Quantity must be between 1 and 50.")

    cart = Cart.objects.select_for_update().filter(customer=customer).first()
    if cart is None:
        raise CartItemNotFoundError("Cart item not found.")

    item = (
        CartItem.objects.filter(
            pk=item_id,
            cart=cart,
        )
        .select_related("product")
        .first()
    )

    if item is None:
        raise CartItemNotFoundError("Cart item not found.")

    if not item.product.is_active:
        raise CartError("This product is  inactive .")
    item.quantity = quantity
    item.save(update_fields=["quantity"])
    cart.save(update_fields=["updated_at"])

    return item


@transaction.atomic
def remove_cart_item(*, customer, item_id):
    if customer.role != "customer":
        raise CartError("Only customers can have a cart.")

    cart = Cart.objects.select_for_update().filter(customer=customer).first()
    if cart is None:
        raise CartItemNotFoundError("Cart item not found.")

    item = (
        CartItem.objects.filter(
            pk=item_id,
            cart=cart,
        )
        .select_related("product")
        .first()
    )

    if item is None:
        raise CartItemNotFoundError("Cart item not found.")

    item.delete()
    cart.save(update_fields=["updated_at"])

    return item


def get_cart_summary(*, customer):
    if customer.role != "customer":
        raise CartError("Only customers can use the cart.")
    items = (
        CartItem.objects.filter(cart__customer=customer).select_related("product").order_by("id")
    )
    return {
        "total_items": len(items),
        "total_quantity": sum(item.quantity for item in items),
        "subtotal": sum(
            (item.line_total for item in items if item.product.is_active),
            Decimal("0.00"),
        ),
        "items": items,
    }
