from django.shortcuts import get_object_or_404
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import status
from rest_framework.pagination import PageNumberPagination
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.permissions import IsAdminRoleOrReadOnly

from .models import Category, Product
from .serializers import (
    CategoryListResponseSerializer,
    CategorySerializer,
    ProductListResponseSerializer,
    ProductSerializer,
)


class CategoryListCreateApiView(APIView):
    permission_classes = [IsAdminRoleOrReadOnly]

    @extend_schema(
        tags=["Catalog"],
        summary="List categories",
        operation_id="category_list",
        parameters=[
            OpenApiParameter(name="page", type=int),
        ],
        responses={200: CategoryListResponseSerializer},
    )
    def get(self, request):
        categories = Category.objects.all()
        paginator = PageNumberPagination()
        paginator.page_size = 20
        page = paginator.paginate_queryset(categories, request)

        serializer = CategorySerializer(page, many=True)
        return paginator.get_paginated_response(serializer.data)

    @extend_schema(
        tags=["Catalog"],
        summary="Create a category",
        request=CategorySerializer,
        responses={201: CategorySerializer},
    )
    def post(self, request):
        serializer = CategorySerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        serializer.save()

        return Response(serializer.data, status=status.HTTP_201_CREATED)


class CategoryDetailApiView(APIView):
    permission_classes = [IsAdminRoleOrReadOnly]

    @extend_schema(
        tags=["Catalog"],
        summary="Retrieve a category",
        operation_id="category_detail",
        responses={200: CategorySerializer},
    )
    def get(self, request, pk):
        category = get_object_or_404(Category, pk=pk)
        serializer = CategorySerializer(category)
        return Response(serializer.data, status=status.HTTP_200_OK)

    @extend_schema(
        tags=["Catalog"],
        summary="Update a category",
        request=CategorySerializer,
        responses={200: CategorySerializer},
    )
    def patch(self, request, pk):
        category = get_object_or_404(Category, pk=pk)

        serializer = CategorySerializer(category, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(serializer.data)


class ProductListCreateApiView(APIView):
    permission_classes = [IsAdminRoleOrReadOnly]

    @extend_schema(
        tags=["Catalog"],
        summary="List products",
        operation_id="product_list",
        parameters=[
            OpenApiParameter(name="search", type=str),
            OpenApiParameter(name="page", type=int),
        ],
        responses={200: ProductListResponseSerializer},
    )
    def get(self, request):
        products = Product.objects.select_related("category")
        if not (request.user.is_authenticated and request.user.role == "admin"):
            products = products.filter(is_active=True)

        search = request.query_params.get("search")
        if search:
            products = products.filter(name__icontains=search)

        paginator = PageNumberPagination()
        paginator.page_size = 20
        page = paginator.paginate_queryset(products, request)

        serializer = ProductSerializer(page, many=True)
        return paginator.get_paginated_response(serializer.data)

    @extend_schema(
        tags=["Catalog"],
        summary="Create a product",
        request=ProductSerializer,
        responses={201: ProductSerializer},
    )
    def post(self, request):
        serializer = ProductSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        serializer.save()

        return Response(serializer.data, status=status.HTTP_201_CREATED)


class ProductDetailApiView(APIView):
    permission_classes = [IsAdminRoleOrReadOnly]

    @extend_schema(
        tags=["Catalog"],
        summary="Retrieve a product",
        operation_id="product_detail",
        responses={200: ProductSerializer},
    )
    def get(self, request, pk):
        products = Product.objects.select_related("category")

        if not (request.user.is_authenticated and request.user.role == "admin"):
            products = products.filter(is_active=True)
        product = get_object_or_404(products, pk=pk)
        serializer = ProductSerializer(product)

        return Response(serializer.data, status=status.HTTP_200_OK)

    @extend_schema(
        tags=["Catalog"],
        summary="Update a product",
        request=ProductSerializer,
        responses={200: ProductSerializer},
    )
    def patch(self, request, pk):
        product = get_object_or_404(Product, pk=pk)

        serializer = ProductSerializer(product, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(serializer.data, status=status.HTTP_200_OK)
