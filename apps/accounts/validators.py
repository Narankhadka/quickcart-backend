from string import punctuation

from django.core.exceptions import ValidationError


class PasswordComplexityValidator:
    def validate(self, password, user=None):
        errors = []

        if not any(char.isupper() for char in password):
            errors.append("Password must contain at least one uppercase letter.")

        if not any(char.islower() for char in password):
            errors.append("Password must contain at least one lowercase letter.")

        if not any(char.isdigit() for char in password):
            errors.append("Password must contain at least one digit.")

        if not any(char in punctuation for char in password):
            errors.append("Password must contain at least one special character.")

        if errors:
            raise ValidationError(errors)

    def get_help_text(self):
        return (
            "Your password must contain at least one uppercase letter, "
            "one lowercase letter, one digit and one special character."
        )
