from rest_framework.routers import SimpleRouter

from .views import CartViewSet

router = SimpleRouter()

router.register("cart/items", CartViewSet, basename="cart-items")

urlpatterns = router.urls
