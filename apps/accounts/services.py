from rest_framework_simplejwt.exceptions import TokenError
from rest_framework_simplejwt.tokens import RefreshToken


class LogoutError(Exception):
    pass


def logout_user(*, user, refresh):
    try:
        token = RefreshToken(refresh)
    except TokenError as error:
        raise LogoutError("Invalid or expired refresh token.") from error

    # Prevent users from revoking another user's refresh token.
    if str(token.get("user_id")) != str(user.pk):
        raise LogoutError("Refresh token does not belong to this user.")

    token.blacklist()
