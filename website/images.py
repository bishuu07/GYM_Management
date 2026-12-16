"""Make phone photos web friendly before saving: turn them upright (EXIF), cap the size, re-encode."""
import io
import os

from django.core.files.base import ContentFile

MAX_SIDE = 1920


def shrink(upload, max_side=MAX_SIDE, quality=85):
    """Returns a file to save. Animated GIFs and anything Pillow cannot read are kept as they are."""
    try:
        from PIL import Image, ImageOps

        upload.seek(0)
        img = Image.open(upload)
        if getattr(img, "is_animated", False):
            upload.seek(0)
            return upload
        img = ImageOps.exif_transpose(img)
        img.thumbnail((max_side, max_side))
        stem = os.path.splitext(os.path.basename(upload.name))[0][:60] or "photo"
        buf = io.BytesIO()
        transparent = img.mode in ("RGBA", "LA") or (img.mode == "P" and "transparency" in img.info)
        if transparent:
            img.save(buf, "PNG", optimize=True)
            name = f"{stem}.png"
        else:
            img.convert("RGB").save(buf, "JPEG", quality=quality, optimize=True, progressive=True)
            name = f"{stem}.jpg"
        return ContentFile(buf.getvalue(), name=name)
    except Exception:  # not an image Pillow understands - the validator already checked type and size
        upload.seek(0)
        return upload
