from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import RegexValidator

ALLOWED_IMAGE_EXT = (".jpg", ".jpeg", ".png", ".webp", ".gif")


def validate_image(file):
    """Limit uploaded images by size and extension."""
    name = (getattr(file, "name", "") or "").lower()
    if name and not name.endswith(ALLOWED_IMAGE_EXT):
        raise ValidationError("Only JPG, PNG, WEBP or GIF images are allowed.")
    size = getattr(file, "size", 0) or 0
    if size > settings.MAX_UPLOAD_SIZE:
        raise ValidationError("Image is too large (max 5 MB).")


nepal_phone = RegexValidator(
    regex=r"^(\+977[- ]?)?9[78]\d{8}$",
    message="Enter a valid Nepali mobile number (98XXXXXXXX or 97XXXXXXXX).",
)
