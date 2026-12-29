from drf_spectacular.utils import extend_schema
from rest_framework import generics, permissions
from rest_framework_simplejwt.views import TokenObtainPairView, TokenRefreshView

from .serializers import LoginSerializer, RegisterSerializer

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
