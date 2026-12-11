from django.urls import path

from .views import LoginApi, RefreshApi, RegisterApi

urlpatterns = [
    path("register/", RegisterApi.as_view(), name="register"),
    path("token/", LoginApi.as_view()),
    path("token/refresh/", RefreshApi.as_view()),
]
