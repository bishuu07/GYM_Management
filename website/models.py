from django.db import models

from gymsettings.validators import nepal_phone, validate_image


class Inquiry(models.Model):
    STATUSES = [("new", "New"), ("contacted", "Contacted"), ("visited", "Visited"),
                ("converted", "Became member"), ("lost", "Not interested")]
    name = models.CharField(max_length=120)
    phone = models.CharField(max_length=15, validators=[nepal_phone])
    email = models.EmailField(blank=True)
    interested_plan = models.ForeignKey("plans.Plan", null=True, blank=True, on_delete=models.SET_NULL)
    message = models.TextField(blank=True)
    status = models.CharField(max_length=10, choices=STATUSES, default="new")
    follow_up_date = models.DateField(null=True, blank=True)
    notes = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        verbose_name_plural = "inquiries"

    def __str__(self):
        return self.name


class Testimonial(models.Model):
    name = models.CharField(max_length=80)
    text = models.TextField()
    photo = models.ImageField(upload_to="website/", blank=True, validators=[validate_image])
    is_active = models.BooleanField(default=True)


class GalleryAlbum(models.Model):
    """A set of photos - an event, a competition, a festival celebration... shareable by link."""
    title = models.CharField(max_length=120)
    slug = models.SlugField(max_length=140, unique=True, allow_unicode=True)
    description = models.TextField(blank=True)
    event_date = models.DateField(null=True, blank=True)
    cover = models.ForeignKey("GalleryImage", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    is_public = models.BooleanField("Show on the website", default=True,
                                    help_text="Off = only staff can see it (draft / private memories)")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-event_date", "-created_at"]

    def __str__(self):
        return self.title

    def save(self, *args, **kwargs):
        if not self.slug:
            from django.utils.text import slugify

            base = slugify(self.title, allow_unicode=True)[:120] or "album"
            slug, n = base, 2
            while GalleryAlbum.objects.filter(slug=slug).exclude(pk=self.pk).exists():
                slug, n = f"{base}-{n}", n + 1
            self.slug = slug
        super().save(*args, **kwargs)

    def get_absolute_url(self):
        from django.urls import reverse

        return reverse("website:album", args=[self.slug])

    @property
    def cover_image(self):
        return self.cover or self.images.first()


class GalleryImage(models.Model):
    album = models.ForeignKey(GalleryAlbum, null=True, blank=True, on_delete=models.CASCADE, related_name="images")
    image = models.ImageField(upload_to="gallery/", validators=[validate_image])
    caption = models.CharField(max_length=120, blank=True)
    order = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True, null=True)

    class Meta:
        ordering = ["order", "-id"]

    def __str__(self):
        return self.caption or self.image.name


class Facility(models.Model):
    icon = models.CharField(max_length=40, default="bi-lightning-charge", help_text="Bootstrap icon class")
    title = models.CharField(max_length=60)
    text = models.CharField(max_length=200, blank=True)
    order = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["order"]
        verbose_name_plural = "facilities"
