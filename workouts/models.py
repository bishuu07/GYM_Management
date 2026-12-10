from datetime import date
from decimal import Decimal

from django.conf import settings
from django.db import models

from gymsettings.validators import validate_image


class Exercise(models.Model):
    MUSCLES = [(m, m) for m in ("Chest", "Back", "Shoulders", "Biceps", "Triceps", "Legs", "Glutes", "Core",
                                 "Full body", "Cardio")]
    EQUIPMENT = [(e, e) for e in ("Barbell", "Dumbbell", "Machine", "Cable", "Bodyweight", "Kettlebell", "Band",
                                   "Cardio machine", "Other")]
    name = models.CharField(max_length=100, unique=True)
    muscle_group = models.CharField(max_length=20, choices=MUSCLES)
    equipment = models.CharField(max_length=20, choices=EQUIPMENT, default="Bodyweight")
    level = models.CharField(max_length=12, choices=[("beginner", "Beginner"), ("intermediate", "Intermediate"),
                                                     ("advanced", "Advanced")], default="beginner")
    instructions = models.TextField(blank=True)
    image = models.ImageField("Image / GIF", upload_to="exercises/", blank=True, validators=[validate_image])
    video_url = models.URLField("YouTube / video link", blank=True)

    class Meta:
        ordering = ["muscle_group", "name"]

    def __str__(self):
        return self.name


class WorkoutPlan(models.Model):
    GOALS = [("weight_loss", "Weight loss"), ("muscle_gain", "Muscle gain"), ("strength", "Strength"),
             ("fitness", "General fitness")]
    LEVELS = [("beginner", "Beginner"), ("intermediate", "Intermediate"), ("advanced", "Advanced")]
    name = models.CharField(max_length=100)
    goal = models.CharField(max_length=15, choices=GOALS, default="fitness")
    level = models.CharField(max_length=12, choices=LEVELS, default="beginner")
    description = models.TextField(blank=True)
    is_template = models.BooleanField(default=True, help_text="Templates can be assigned to many members")
    generated = models.BooleanField(default=False, help_text="Made by the smart suggestion engine")
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-is_template", "name"]

    def __str__(self):
        return self.name


class WorkoutDay(models.Model):
    plan = models.ForeignKey(WorkoutPlan, on_delete=models.CASCADE, related_name="days")
    order = models.PositiveSmallIntegerField(default=1)
    title = models.CharField(max_length=60, help_text="e.g. Day 1 - Push")

    class Meta:
        ordering = ["order", "id"]

    def __str__(self):
        return self.title


class WorkoutItem(models.Model):
    day = models.ForeignKey(WorkoutDay, on_delete=models.CASCADE, related_name="items")
    exercise = models.ForeignKey(Exercise, on_delete=models.PROTECT)
    sets = models.PositiveSmallIntegerField(default=3)
    reps = models.CharField(max_length=20, default="10-12", help_text="e.g. 8-12, 15, 30 sec")
    rest_seconds = models.PositiveSmallIntegerField(default=60)
    notes = models.CharField(max_length=120, blank=True)
    order = models.PositiveSmallIntegerField(default=1)

    class Meta:
        ordering = ["order", "id"]


class MemberWorkout(models.Model):
    member = models.ForeignKey("members.Member", on_delete=models.CASCADE, related_name="workouts")
    plan = models.ForeignKey(WorkoutPlan, on_delete=models.CASCADE, related_name="assignments")
    start_date = models.DateField(default=date.today)
    is_active = models.BooleanField(default=True)
    notes = models.CharField(max_length=200, blank=True)
    assigned_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL)

    class Meta:
        ordering = ["-start_date", "-id"]

    def day_for(self, d):
        """Workout of the day: rotate through the plan's days."""
        days = list(self.plan.days.all())
        if not days:
            return None
        return days[(d - self.start_date).days % len(days)]


class Food(models.Model):
    name = models.CharField(max_length=80, unique=True)
    name_ne = models.CharField("Nepali name", max_length=80, blank=True)
    serving = models.CharField(max_length=40, help_text="e.g. 1 plate, 100 g, 1 piece")
    calories = models.PositiveIntegerField()
    protein = models.DecimalField("Protein (g)", max_digits=5, decimal_places=1, default=0)
    carbs = models.DecimalField("Carbs (g)", max_digits=5, decimal_places=1, default=0)
    fat = models.DecimalField("Fat (g)", max_digits=5, decimal_places=1, default=0)
    is_veg = models.BooleanField(default=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return f"{self.name} ({self.serving})"


class DietPlan(models.Model):
    name = models.CharField(max_length=100)
    goal = models.CharField(max_length=15, choices=WorkoutPlan.GOALS, default="fitness")
    target_calories = models.PositiveIntegerField(null=True, blank=True)
    target_protein = models.PositiveIntegerField("Target protein (g)", null=True, blank=True)
    notes = models.TextField(blank=True)
    is_template = models.BooleanField(default=True)
    generated = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-is_template", "name"]

    def __str__(self):
        return self.name

    def totals(self):
        t = {"calories": Decimal(0), "protein": Decimal(0), "carbs": Decimal(0), "fat": Decimal(0)}
        for item in self.items.select_related("food"):
            for k in t:
                t[k] += Decimal(getattr(item.food, k)) * item.quantity
        return {k: round(v) for k, v in t.items()}


class DietItem(models.Model):
    MEALS = [("early", "Early morning"), ("breakfast", "Breakfast"), ("lunch", "Lunch (Khaja/Bhat)"),
             ("snack", "Evening snack"), ("dinner", "Dinner"), ("pre", "Pre-workout"), ("post", "Post-workout")]
    diet = models.ForeignKey(DietPlan, on_delete=models.CASCADE, related_name="items")
    meal = models.CharField(max_length=10, choices=MEALS)
    food = models.ForeignKey(Food, on_delete=models.PROTECT)
    quantity = models.DecimalField(max_digits=4, decimal_places=1, default=1, help_text="Number of servings")

    class Meta:
        ordering = ["id"]

    @property
    def calories(self):
        return round(self.food.calories * self.quantity)


class MemberDiet(models.Model):
    member = models.ForeignKey("members.Member", on_delete=models.CASCADE, related_name="diets")
    diet = models.ForeignKey(DietPlan, on_delete=models.CASCADE, related_name="assignments")
    start_date = models.DateField(default=date.today)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["-start_date", "-id"]
