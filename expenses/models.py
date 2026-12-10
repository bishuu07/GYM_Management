from datetime import date

from django.conf import settings
from django.db import models

from gymsettings.validators import validate_image


class Expense(models.Model):
    CATEGORIES = [(c.lower(), c) for c in ("Rent", "Electricity", "Water", "Internet", "Salary",
                                            "Equipment", "Maintenance", "Marketing", "Cleaning", "Other")]

    branch = models.ForeignKey("branches.Branch", on_delete=models.PROTECT, related_name="expenses")
    category = models.CharField(max_length=15, choices=CATEGORIES)
    amount = models.DecimalField(max_digits=10, decimal_places=2)
    date = models.DateField(default=date.today, db_index=True)
    description = models.CharField(max_length=200, blank=True)
    bill_photo = models.ImageField(upload_to="bills/", blank=True, validators=[validate_image])
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL)
    is_deleted = models.BooleanField(default=False)

    class Meta:
        ordering = ["-date", "-id"]

    def __str__(self):
        return f"{self.get_category_display()} {self.amount}"
