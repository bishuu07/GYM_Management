from datetime import date, timedelta

from django.conf import settings
from django.db import models
from django.utils import timezone

from gymsettings.validators import validate_image


class Equipment(models.Model):
    CONDITIONS = [("good", "Good"), ("fair", "Fair"), ("repair", "Needs repair"), ("broken", "Out of order")]
    CATEGORIES = [(c, c) for c in ("Cardio", "Strength machine", "Free weights", "Rack / bench", "Accessories",
                                    "Electronics", "Furniture", "Other")]
    branch = models.ForeignKey("branches.Branch", on_delete=models.PROTECT, related_name="equipment")
    name = models.CharField(max_length=100)
    category = models.CharField(max_length=20, choices=CATEGORIES, default="Strength machine")
    brand = models.CharField(max_length=60, blank=True)
    quantity = models.PositiveIntegerField(default=1)
    purchase_date = models.DateField(null=True, blank=True)
    cost = models.DecimalField("Purchase cost", max_digits=12, decimal_places=2, default=0)
    supplier = models.CharField(max_length=100, blank=True)
    warranty_until = models.DateField(null=True, blank=True)
    condition = models.CharField(max_length=10, choices=CONDITIONS, default="good")
    last_maintenance = models.DateField(null=True, blank=True)
    maintenance_interval_days = models.PositiveIntegerField(default=90, help_text="0 = no scheduled maintenance")
    photo = models.ImageField(upload_to="equipment/", blank=True, validators=[validate_image])
    notes = models.TextField(blank=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["category", "name"]
        verbose_name_plural = "equipment"

    def __str__(self):
        return self.name

    @property
    def next_maintenance(self):
        if not self.maintenance_interval_days:
            return None
        base = self.last_maintenance or self.purchase_date
        if not base:
            return timezone.localdate()
        return base + timedelta(days=self.maintenance_interval_days)

    @property
    def maintenance_due(self):
        nm = self.next_maintenance
        return nm is not None and nm <= timezone.localdate() + timedelta(days=7)


class MaintenanceLog(models.Model):
    equipment = models.ForeignKey(Equipment, on_delete=models.CASCADE, related_name="logs")
    date = models.DateField(default=date.today)
    work_done = models.CharField(max_length=200)
    cost = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    done_by = models.CharField(max_length=80, blank=True)

    class Meta:
        ordering = ["-date"]


class Product(models.Model):
    CATEGORIES = [(c, c) for c in ("Supplement", "Drink", "Shake", "Snack", "Merchandise", "Accessory", "Other")]
    name = models.CharField(max_length=100)
    category = models.CharField(max_length=15, choices=CATEGORIES, default="Supplement")
    sku = models.CharField("Code / barcode", max_length=40, blank=True)
    price = models.DecimalField("Selling price", max_digits=10, decimal_places=2)
    cost_price = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    stock = models.IntegerField(default=0)
    low_stock_level = models.PositiveIntegerField(default=5)
    photo = models.ImageField(upload_to="products/", blank=True, validators=[validate_image])
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name

    @property
    def is_low(self):
        return self.stock <= self.low_stock_level


class StockEntry(models.Model):
    """Stock purchase / adjustment (positive adds, negative removes)."""
    product = models.ForeignKey(Product, on_delete=models.CASCADE, related_name="stock_entries")
    quantity = models.IntegerField()
    unit_cost = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    date = models.DateField(default=date.today)
    note = models.CharField(max_length=120, blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL)

    class Meta:
        ordering = ["-date", "-id"]


class Sale(models.Model):
    """Shop sale. Member sales become a Charge ("add to bill"); walk-in sales are cash income."""
    branch = models.ForeignKey("branches.Branch", on_delete=models.PROTECT, related_name="sales")
    product = models.ForeignKey(Product, on_delete=models.PROTECT, related_name="sales")
    member = models.ForeignKey("members.Member", null=True, blank=True, on_delete=models.SET_NULL, related_name="purchases")
    quantity = models.PositiveIntegerField(default=1)
    unit_price = models.DecimalField(max_digits=10, decimal_places=2)
    total = models.DecimalField(max_digits=10, decimal_places=2)
    paid_now = models.BooleanField(default=True)
    method = models.CharField(max_length=10, default="cash")
    charge = models.OneToOneField("payments.Charge", null=True, blank=True, on_delete=models.SET_NULL)
    date = models.DateField(default=date.today, db_index=True)
    sold_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL)
    is_void = models.BooleanField(default=False)

    class Meta:
        ordering = ["-date", "-id"]

    @property
    def is_walk_in(self):
        return self.member_id is None


class Locker(models.Model):
    branch = models.ForeignKey("branches.Branch", on_delete=models.PROTECT, related_name="lockers")
    number = models.CharField(max_length=10)
    section = models.CharField(max_length=20, blank=True, help_text="e.g. Gents, Ladies")
    monthly_fee = models.DecimalField(max_digits=8, decimal_places=2, default=300)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["section", "number"]
        constraints = [models.UniqueConstraint(fields=["branch", "number"], name="unique_locker_per_branch")]

    def __str__(self):
        return f"Locker {self.number}"

    @property
    def current(self):
        today = timezone.localdate()
        return self.assignments.filter(is_active=True, end_date__gte=today).select_related("member").first()


class LockerAssignment(models.Model):
    locker = models.ForeignKey(Locker, on_delete=models.CASCADE, related_name="assignments")
    member = models.ForeignKey("members.Member", on_delete=models.CASCADE, related_name="lockers")
    start_date = models.DateField(default=date.today)
    end_date = models.DateField()
    months = models.PositiveSmallIntegerField(default=1)
    key_deposit = models.DecimalField(max_digits=8, decimal_places=2, default=0)
    charge = models.OneToOneField("payments.Charge", null=True, blank=True, on_delete=models.SET_NULL)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["-start_date"]
