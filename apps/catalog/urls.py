from django.urls import path

from .views import (
    CategoryDetailApiView,
    CategoryListCreateApiView,
    ProductDetailApiView,
    ProductListCreateApiView,
)

urlpatterns = [
    path("categories/", CategoryListCreateApiView.as_view(), name="category-list"),
    path("categories/<int:pk>/", CategoryDetailApiView.as_view(), name="category-detail"),
    path("products/", ProductListCreateApiView.as_view(), name="product-list"),
    path("products/<int:pk>/", ProductDetailApiView.as_view(), name="product-detail"),
]
