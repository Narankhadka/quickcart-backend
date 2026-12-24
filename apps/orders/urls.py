from django.urls import path
from rest_framework.routers import SimpleRouter

from .views import (
    CheckoutView,
    OrderViewSet,
    RiderOrderViewSet,
    WarehouseOrderViewSet,
)

router = SimpleRouter()

router.register(
    "orders",
    OrderViewSet,
    basename="orders",
)
router.register(
    "warehouse/orders",
    WarehouseOrderViewSet,
    basename="warehouse-orders",
)
# Expose rider -specific order endpoints under a separate URL prefix.
router.register("rider/orders", RiderOrderViewSet, basename="rider-orders")


urlpatterns = [
    path(
        "orders/checkout/",
        CheckoutView.as_view(),
        name="order-checkout",
    ),
    *router.urls,
]
