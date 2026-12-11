from django.shortcuts import get_object_or_404
from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.exceptions import PermissionDenied
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import Warehouse
from .serializers import StockInResponseSerializer, StockInSerializer
from .services import add_stock


class StockInApiView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(
        tags=["Inventory"],
        summary="Add stock to a warehouse",
        request=StockInSerializer,
        responses={201: StockInResponseSerializer},
    )
    def post(self, request, warehouse_id):
        warehouse = get_object_or_404(Warehouse, pk=warehouse_id, is_active=True)
        user = request.user

        is_admin = user.role == "admin"

        is_assigned_packer = user.role == "packer" and user.warehouse_id == warehouse.pk
        if not (is_admin or is_assigned_packer):
            raise PermissionDenied("You cannot add stock to this warehouse.")

        serializer = StockInSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        assert isinstance(data, dict)

        inventory = add_stock(
            warehouse=warehouse,
            product=data["product"],
            quantity=data["quantity"],
            user=user,
        )

        return Response(
            {
                "message": "Stock added successfully.",
                "warehouse": warehouse.pk,
                "product": inventory.product_id,
                "available": inventory.available,
                "reserved": inventory.reserved,
            },
            status=status.HTTP_201_CREATED,
        )
