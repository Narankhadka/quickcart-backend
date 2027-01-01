from io import BytesIO
from uuid import uuid4

from django.core.exceptions import ValidationError
from django.core.files.base import ContentFile
from PIL import Image, ImageOps

MAX_UPLOAD_BYTES = 500_000
MAX_OUTPUT_BYTES = 200_000
MAX_PIXELS = 20_000_000
MAX_SIZE = (1200, 1200)


def prepare_product_image(upload):
    # Limit uploaded files to 500 KB.
    if upload.size > MAX_UPLOAD_BYTES:
        raise ValidationError("Image must be 500 KB or smaller.")

    upload.seek(0)

    try:
        with Image.open(upload, formats=("JPEG", "PNG", "WEBP")) as image:
            if image.width * image.height > MAX_PIXELS:
                raise ValidationError("Image must be 20 megapixels or smaller.")

            if getattr(image, "is_animated", False):
                raise ValidationError("Use a still image.")

            # Preserve the original aspect ratio.
            image.thumbnail(MAX_SIZE, Image.Resampling.LANCZOS)

            # Correct camera orientation.
            ImageOps.exif_transpose(image, in_place=True)

            # Preserve transparency when available.
            mode = "RGBA" if image.has_transparency_data else "RGB"
            result = image.convert(mode)

    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError) as exc:
        raise ValidationError("Upload a valid JPEG, PNG or WebP image.") from exc

    # Use the highest tested quality that satisfies the storage limit.
    for quality in (85, 80, 75, 70):
        buffer = BytesIO()
        result.save(buffer, format="WEBP", quality=quality)

        data = buffer.getvalue()

        if len(data) <= MAX_OUTPUT_BYTES:
            return ContentFile(
                data,
                name=f"{uuid4().hex}.webp",
            )

    raise ValidationError("Could not reduce the image to 200 KB. Please upload a smaller image.")
