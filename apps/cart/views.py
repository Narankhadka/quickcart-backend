from drf_spectacular.utils import extend_schema, extend_schema_view
from rest_framework import mixins, status, viewsets
from rest_framework.exceptions import NotFound, ValidationError
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.permissions import IsCustomer

from .models import CartItem
from .serializers import (
    CartItemCreateSerializer,
    CartItemResponseSerializer,
    CartItemUpdateSerializer,
    CartSummarySerializer,
)
from .services import (
    CartError,
    CartItemNotFoundError,
    add_item_to_cart,
    get_cart_summary,
    remove_cart_item,
    update_cart_item,
)


@extend_schema(tags=["Cart"])
@extend_schema_view(
    list=extend_schema(summary="List cart items"),
)
class CartViewSet(mixins.ListModelMixin, viewsets.GenericViewSet):
    serializer_class = CartItemResponseSerializer
    permission_classes = [IsCustomer]
    lookup_value_regex = r"[0-9]+"

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return CartItem.objects.none()

        return (
            CartItem.objects.filter(cart__customer=self.request.user)
            .select_related("product")
            .order_by("id")
        )

    @extend_schema(
        summary="Add product to cart",
        request=CartItemCreateSerializer,
        responses={201: CartItemResponseSerializer},
    )
    def create(self, request):
        serializer = CartItemCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        try:
            item = add_item_to_cart(
                customer=request.user,
                product=serializer.validated_data["product"],
                quantity=serializer.validated_data["quantity"],
            )
        except CartError as error:
            raise ValidationError(str(error)) from error

        return Response(
            CartItemResponseSerializer(item).data,
            status=status.HTTP_201_CREATED,
        )

    @extend_schema(
        summary="Update cart item quantity",
        request=CartItemUpdateSerializer,
        responses={200: CartItemResponseSerializer},
    )
    def partial_update(self, request, pk=None):
        serializer = CartItemUpdateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        try:
            item = update_cart_item(
                customer=request.user,
                item_id=pk,
                quantity=serializer.validated_data["quantity"],
            )
        except CartItemNotFoundError as error:
            raise NotFound(str(error)) from error
        except CartError as error:
            raise ValidationError(str(error)) from error

        return Response(
            CartItemResponseSerializer(item).data,
            status=status.HTTP_200_OK,
        )

    @extend_schema(
        summary="Remove item from cart",
        request=None,
        responses={204: None},
    )
    def destroy(self, request, pk=None):
        try:
            remove_cart_item(
                customer=request.user,
                item_id=pk,
            )
        except CartItemNotFoundError as error:
            raise NotFound(str(error)) from error
        except CartError as error:
            raise ValidationError(str(error)) from error

        return Response(status=status.HTTP_204_NO_CONTENT)


class CartSummaryView(APIView):
    permission_classes = [IsCustomer]

    @extend_schema(
        tags=["Cart"],
        summary="Get cart summary",
        responses={200: CartSummarySerializer},
    )
    def get(self, request):
        summary = get_cart_summary(customer=request.user)

        serializer = CartSummarySerializer(summary)

        return Response(
            serializer.data,
            status=status.HTTP_200_OK,
        )
