"""Validate real image bytes. Logos are kept unchanged; portraits lose metadata."""
import warnings
from io import BytesIO
from pathlib import Path

from django.core.exceptions import ValidationError
from django.core.files.base import ContentFile
from PIL import Image, ImageOps, UnidentifiedImageError

MAX_BYTES = 5 * 1024 * 1024
FORMATS = {'.jpg': 'JPEG', '.jpeg': 'JPEG', '.png': 'PNG', '.webp': 'WEBP'}


def validate_image(upload):
    if not upload:
        return upload
    if upload.size > MAX_BYTES:
        raise ValidationError('The image must be 5 MB or smaller.')
    suffix = Path(upload.name).suffix.lower()
    if suffix not in FORMATS:
        raise ValidationError('Use a JPG, JPEG, PNG or WebP image.')
    try:
        upload.seek(0)
        with warnings.catch_warnings():
            warnings.simplefilter('error', Image.DecompressionBombWarning)
            with Image.open(upload) as image:
                if image.format != FORMATS[suffix] or image.width * image.height > 25000000:
                    raise ValidationError('The file contents must match its image extension and be under 25 megapixels.')
                if getattr(image, 'is_animated', False):
                    raise ValidationError('Use a still photograph or logo, not an animated image.')
                image.verify()
    except (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError, Image.DecompressionBombWarning) as exc:
        raise ValidationError('Upload a valid, undamaged image.') from exc
    finally:
        upload.seek(0)
    return upload


def portrait_file(upload):
    """Normalize orientation, strip private EXIF and cap portrait resolution."""
    validate_image(upload)
    with Image.open(upload) as image:
        image = ImageOps.exif_transpose(image).convert('RGB')
        image.thumbnail((1600, 1600))
        output = BytesIO()
        image.save(output, format='WEBP', quality=90)
    return ContentFile(output.getvalue(), name='portrait.webp')
