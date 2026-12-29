from django.urls import path

from .views import LoginApi, LogoutApi, RefreshApi, RegisterApi

urlpatterns = [
    path("register/", RegisterApi.as_view(), name="register"),
    path("login/", LoginApi.as_view()),
    path("token/refresh/", RefreshApi.as_view()),
    path("logout/", LogoutApi.as_view(), name="logout"),
]
