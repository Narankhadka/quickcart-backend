from drf_spectacular.utils import extend_schema
from rest_framework import generics, permissions, status
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework_simplejwt.views import TokenObtainPairView, TokenRefreshView

from .serializers import LoginSerializer, LogoutSerializer, RegisterSerializer
from .services import LogoutError, logout_user

# Create your views here.


@extend_schema(
    tags=["Authentication"],
    summary="Register a new customer",
)
class RegisterApi(generics.CreateAPIView):
    serializer_class = RegisterSerializer
    permission_classes = [permissions.AllowAny]
    throttle_scope = "auth"


@extend_schema(
    tags=["Authentication"],
    summary="Login and obtain JWT tokens",
)
class LoginApi(TokenObtainPairView):
    serializer_class = LoginSerializer
    throttle_scope = "auth"


@extend_schema(
    tags=["Authentication"],
    summary="Refresh access tokens",
)
class RefreshApi(TokenRefreshView):
    throttle_scope = "token_refresh"


@extend_schema(
    tags=["Authentication"],
    summary="Logout and blacklist refresh token",
    request=LogoutSerializer,
    responses={204: None},
)
class LogoutApi(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request):
        serializer = LogoutSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        try:
            logout_user(
                user=request.user,
                refresh=serializer.validated_data["refresh"],
            )
        except LogoutError as error:
            raise ValidationError(str(error)) from error

        return Response(status=status.HTTP_204_NO_CONTENT)
