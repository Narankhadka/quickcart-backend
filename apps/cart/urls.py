from django.urls import path
from rest_framework.routers import SimpleRouter

from .views import CartSummaryView, CartViewSet

router = SimpleRouter()

router.register("cart/items", CartViewSet, basename="cart-items")

urlpatterns = [
    path("cart/", CartSummaryView.as_view(), name="cart-summary"),
    *router.urls,
]
