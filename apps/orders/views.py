from drf_spectacular.utils import (
    OpenApiParameter,
    extend_schema,
    extend_schema_view,
)
from rest_framework import mixins, status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import NotFound, ValidationError
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.permissions import IsCustomer, IsRider, IsWarehousePacker

from .models import Order
from .pagination import OrderPagination
from .serializers import (
    AssignRiderSerializer,
    CheckoutSerializer,
    FailedDeliverySerializer,
    OrderSerializer,
    RiderOrderSerializer,
    WarehouseOrderSerializer,
)
from .services import (
    OrderError,
    OrderNotFoundError,
    assign_rider,
    cancel_order,
    delivery_order,
    dispatch_order,
    fail_delivery,
    mark_order_as_ready,
    place_order,
    return_order,
    start_preparing_order,
)


class CheckoutView(APIView):
    permission_classes = [IsCustomer]

    @extend_schema(
        tags=["Orders"],
        summary="Place an order",
        request=CheckoutSerializer,
        parameters=[
            OpenApiParameter(
                name="Idempotency-Key",
                type=str,
                location=OpenApiParameter.HEADER,
                required=True,
                description="Unique key for each checkout request.",
            ),
        ],
        responses={201: OrderSerializer},
    )
    def post(self, request):
        idempotency_key = request.headers.get("Idempotency-Key", "").strip()

        if not idempotency_key:
            raise ValidationError({"Idempotency-Key": "This header is required."})

        if len(idempotency_key) > 64:
            raise ValidationError({"Idempotency-Key": "Must not exceed 64 characters."})

        serializer = CheckoutSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        try:
            order = place_order(
                customer=request.user,
                address=serializer.validated_data["address"],
                area=serializer.validated_data["area"],
                idempotency_key=idempotency_key,
            )
        except OrderError as error:
            raise ValidationError(str(error)) from error

        return Response(
            OrderSerializer(order).data,
            status=status.HTTP_201_CREATED,
        )


@extend_schema(tags=["Orders"])
@extend_schema_view(
    list=extend_schema(summary="List my orders"),
    retrieve=extend_schema(summary="Get order details"),
)
class OrderViewSet(
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    viewsets.GenericViewSet,
):
    serializer_class = OrderSerializer
    pagination_class = OrderPagination
    permission_classes = [IsCustomer]
    lookup_value_regex = r"[0-9]+"

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return Order.objects.none()

        return (
            Order.objects.filter(customer=self.request.user)
            .select_related("warehouse")
            .prefetch_related("items")
            .order_by("-id")
        )

    @extend_schema(
        summary="Cancel an order",
        request=None,
        responses={200: OrderSerializer},
    )
    @action(detail=True, methods=["post"])
    def cancel(self, request, pk=None):
        try:
            order = cancel_order(
                customer=request.user,
                order_id=pk,
            )
        except OrderNotFoundError as error:
            raise NotFound(str(error)) from error

        except OrderError as error:
            raise ValidationError(str(error)) from error

        return Response(
            OrderSerializer(order).data,
            status=status.HTTP_200_OK,
        )


@extend_schema(tags=["Warehouse Orders"])
@extend_schema_view(
    list=extend_schema(summary="List assigned warehouse orders"),
    retrieve=extend_schema(summary="Get warehouse order details"),
)
class WarehouseOrderViewSet(
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    viewsets.GenericViewSet,
):
    permission_classes = [IsWarehousePacker]
    serializer_class = WarehouseOrderSerializer
    pagination_class = OrderPagination

    lookup_value_regex = r"[0-9]+"

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return Order.objects.none()

        return (
            Order.objects.filter(
                warehouse_id=self.request.user.warehouse_id,
            )
            .prefetch_related("items")
            .order_by("-id")
        )

    @extend_schema(
        summary="Start preparing an order",
        request=None,
        responses={200: WarehouseOrderSerializer},
    )
    @action(detail=True, methods=["post"])
    def prepare(self, request, pk=None):
        try:
            order = start_preparing_order(
                packer=request.user,
                order_id=pk,
            )
        except OrderNotFoundError as error:
            raise NotFound(str(error)) from error
        except OrderError as error:
            raise ValidationError(str(error)) from error

        return Response(WarehouseOrderSerializer(order).data)

    @extend_schema(
        summary="Mark an order as ready",
        request=None,
        responses={200: WarehouseOrderSerializer},
    )
    @action(detail=True, methods=["post"])
    def ready(self, request, pk=None):
        try:
            order = mark_order_as_ready(
                packer=request.user,
                order_id=pk,
            )
        except OrderNotFoundError as error:
            raise NotFound(str(error)) from error
        except OrderError as error:
            raise ValidationError(str(error)) from error

        return Response(WarehouseOrderSerializer(order).data)

    @extend_schema(
        summary="Assign a rider to a ready order.",
        request=AssignRiderSerializer,
        responses={200: WarehouseOrderSerializer},
    )
    @action(detail=True, methods=["post"], url_path="assign-rider")
    def assign_rider(self, request, pk=None):
        serializer = AssignRiderSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        try:
            order = assign_rider(
                packer=request.user,
                order_id=pk,
                rider_id=serializer.validated_data["rider_id"],
            )
        except OrderNotFoundError as error:
            raise NotFound(str(error)) from error
        except OrderError as error:
            raise ValidationError(str(error)) from error

        return Response(WarehouseOrderSerializer(order).data)

    @extend_schema(
        summary="Confirm warehouse return of a failed delivery",
        request=None,
        responses={200: WarehouseOrderSerializer},
    )
    @action(detail=True, methods=["post"], url_path="return")
    def confirm_return(self, request, pk=None):
        try:
            order = return_order(
                packer=request.user,
                order_id=pk,
            )
        except OrderNotFoundError as error:
            raise NotFound(str(error)) from error
        except OrderError as error:
            raise ValidationError(str(error)) from error

        return Response(WarehouseOrderSerializer(order).data)


@extend_schema(tags=["Rider Orders"])
@extend_schema_view(
    list=extend_schema(summary="List my assigned orders"),
    retrieve=extend_schema(summary="Get assigned order details"),
)
class RiderOrderViewSet(
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    viewsets.GenericViewSet,
):
    permission_classes = [IsRider]
    serializer_class = RiderOrderSerializer
    lookup_value_regex = r"[0-9]+"

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return Order.objects.none()

        return (
            Order.objects.filter(
                rider=self.request.user,
                status__in=[
                    Order.Status.READY,
                    Order.Status.OUT_FOR_DELIVERY,
                    Order.Status.DELIVERY_FAILED,
                ],
            )
            .select_related("warehouse")
            .prefetch_related("items")
            .order_by("-id")
        )

    @extend_schema(
        summary="Confirm order pickup and start delivery",
        request=None,
        responses={200: RiderOrderSerializer},
    )
    @action(detail=True, methods=["post"], url_path="dispatch")
    def confirm_pickup(self, request, pk=None):
        try:
            order = dispatch_order(
                rider=request.user,
                order_id=pk,
            )
        except OrderNotFoundError as error:
            raise NotFound(str(error)) from error
        except OrderError as error:
            raise ValidationError(str(error)) from error

        return Response(RiderOrderSerializer(order).data)

    @extend_schema(
        summary="Confirm successful order delivery",
        request=None,
        responses={200: RiderOrderSerializer},
    )
    @action(detail=True, methods=["post"], url_path="deliver")
    def confirm_delivery(self, request, pk=None):
        try:
            # Only the authenticated rider can confirm delivery.
            order = delivery_order(
                rider=request.user,
                order_id=pk,
            )
        except OrderNotFoundError as error:
            raise NotFound(str(error)) from error
        except OrderError as error:
            raise ValidationError(str(error)) from error

        return Response(RiderOrderSerializer(order).data)

    @extend_schema(
        summary="Report failed delivery",
        request=FailedDeliverySerializer,
        responses={200: RiderOrderSerializer},
    )
    @action(detail=True, methods=["post"], url_path="fail-delivery")
    def report_failed_delivery(self, request, pk=None):
        serializer = FailedDeliverySerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        try:
            order = fail_delivery(
                rider=request.user,
                order_id=pk,
                failure_reason=serializer.validated_data["failure_reason"],
            )

        except OrderNotFoundError as error:
            raise NotFound(str(error)) from error

        except OrderError as error:
            raise ValidationError(str(error)) from error

        return Response(RiderOrderSerializer(order).data)
