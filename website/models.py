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


class GalleryImage(models.Model):
    image = models.ImageField(upload_to="gallery/", validators=[validate_image])
    caption = models.CharField(max_length=120, blank=True)
    order = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["order", "-id"]


class Facility(models.Model):
    icon = models.CharField(max_length=40, default="bi-lightning-charge", help_text="Bootstrap icon class")
    title = models.CharField(max_length=60)
    text = models.CharField(max_length=200, blank=True)
    order = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["order"]
        verbose_name_plural = "facilities"
