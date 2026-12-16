"""Uploads are kept per gym: in SaaS mode a file uploaded on powerhouse.gymapp.com is saved under
media/t/powerhouse/... so gyms never share (or overwrite) each other's logos, photos or gallery.
A single-gym install (no tenant) keeps the old media/ layout."""
from django.core.files.storage import FileSystemStorage


class TenantFileSystemStorage(FileSystemStorage):
    def generate_filename(self, filename):
        from .db import current_tenant

        tenant = current_tenant()
        if tenant is not None:
            prefix = f"t/{tenant.slug}/"
            if not filename.replace("\\", "/").startswith(prefix):
                filename = prefix + filename
        return super().generate_filename(filename)
