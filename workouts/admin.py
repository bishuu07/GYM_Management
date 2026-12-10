from django.contrib import admin

from .models import DietItem, DietPlan, Exercise, Food, MemberDiet, MemberWorkout, WorkoutDay, WorkoutItem, WorkoutPlan

for m in (Exercise, WorkoutPlan, WorkoutDay, WorkoutItem, MemberWorkout, Food, DietPlan, DietItem, MemberDiet):
    admin.site.register(m)
