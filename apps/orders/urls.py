from django.urls import path
from rest_framework.routers import SimpleRouter

from .views import CheckoutView, OrderViewSet

router = SimpleRouter()

router.register(
    "orders",
    OrderViewSet,
    basename="orders",
)

urlpatterns = [
    path(
        "orders/checkout/",
        CheckoutView.as_view(),
        name="order-checkout",
    ),
    *router.urls,
]
