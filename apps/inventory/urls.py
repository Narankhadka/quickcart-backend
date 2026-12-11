from django.urls import path

from .views import StockInApiView

urlpatterns = [
    path(
        "warehouses/<int:warehouse_id>/stock/",
        StockInApiView.as_view(),
        name="stock-in",
    ),
]
