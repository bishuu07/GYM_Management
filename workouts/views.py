from django import forms
from django.contrib import messages
from django.db.models import Count
from django.urls import reverse
from django.shortcuts import get_object_or_404, redirect, render

from accounts.utils import STAFF, log_activity, role_required
from members.models import Member

from .library import ensure_library
from .models import (DietItem, DietPlan, Exercise, Food, MemberDiet, MemberWorkout, WorkoutDay, WorkoutItem,
                     WorkoutPlan)
from .suggest import profile, suggest_for_member

COACH = ("manager", "trainer")


class ExerciseForm(forms.ModelForm):
    class Meta:
        model = Exercise
        fields = "__all__"
        widgets = {"instructions": forms.Textarea(attrs={"rows": 3})}


class PlanForm(forms.ModelForm):
    class Meta:
        model = WorkoutPlan
        fields = ["name", "goal", "level", "description", "is_template"]
        widgets = {"description": forms.Textarea(attrs={"rows": 3})}


class DayForm(forms.ModelForm):
    class Meta:
        model = WorkoutDay
        fields = ["title"]


class ItemForm(forms.ModelForm):
    class Meta:
        model = WorkoutItem
        fields = ["exercise", "sets", "reps", "rest_seconds", "notes"]


class FoodForm(forms.ModelForm):
    class Meta:
        model = Food
        fields = "__all__"


class DietForm(forms.ModelForm):
    class Meta:
        model = DietPlan
        fields = ["name", "goal", "target_calories", "target_protein", "notes", "is_template"]
        widgets = {"notes": forms.Textarea(attrs={"rows": 3})}


class DietItemForm(forms.ModelForm):
    class Meta:
        model = DietItem
        fields = ["meal", "food", "quantity"]


@role_required(*STAFF)
def index(request):
    ensure_library()
    tab = request.GET.get("tab", "plans")
    muscle = request.GET.get("muscle", "")
    exercises = Exercise.objects.all()
    if muscle:
        exercises = exercises.filter(muscle_group=muscle)
    return render(request, "workouts/index.html", {
        "tab": tab, "muscle": muscle, "muscles": Exercise.MUSCLES, "exercises": exercises,
        "plans": WorkoutPlan.objects.filter(is_template=True).annotate(n=Count("assignments")),
        "diets": DietPlan.objects.filter(is_template=True).annotate(n=Count("assignments")),
        "foods": Food.objects.all(),
    })


def _simple_form(request, form_cls, obj, title, redirect_to, multipart=False):
    form = form_cls(request.POST or None, request.FILES or None, instance=obj)
    if request.method == "POST" and form.is_valid():
        saved = form.save()
        log_activity(request.user, "updated" if obj else "created", saved)
        messages.success(request, f"{title} saved.")
        return saved, None
    return None, render(request, "accounts/form.html", {"form": form, "title": title, "multipart": multipart})


@role_required(*COACH)
def exercise_form(request, pk=None):
    saved, resp = _simple_form(request, ExerciseForm, get_object_or_404(Exercise, pk=pk) if pk else None,
                               "Exercise", None, True)
    return redirect(reverse("workouts:index") + "?tab=exercises") if saved else resp


@role_required(*COACH)
def food_form(request, pk=None):
    saved, resp = _simple_form(request, FoodForm, get_object_or_404(Food, pk=pk) if pk else None, "Food", None)
    return redirect(reverse("workouts:index") + "?tab=foods") if saved else resp


@role_required(*COACH)
def plan_form(request, pk=None):
    saved, resp = _simple_form(request, PlanForm, get_object_or_404(WorkoutPlan, pk=pk) if pk else None,
                               "Workout plan", None)
    return redirect("workouts:plan", pk=saved.pk) if saved else resp


@role_required(*STAFF)
def plan_detail(request, pk):
    plan = get_object_or_404(WorkoutPlan.objects.prefetch_related("days__items__exercise"), pk=pk)
    can_edit = request.user.has_role(*COACH)
    if request.method == "POST" and can_edit:
        action = request.POST.get("action")
        if action == "add_day":
            form = DayForm(request.POST)
            if form.is_valid():
                WorkoutDay.objects.create(plan=plan, title=form.cleaned_data["title"], order=plan.days.count() + 1)
        elif action == "add_item":
            day = get_object_or_404(WorkoutDay, pk=request.POST.get("day"), plan=plan)
            form = ItemForm(request.POST)
            if form.is_valid():
                item = form.save(commit=False)
                item.day, item.order = day, day.items.count() + 1
                item.save()
            else:
                messages.error(request, "Check the exercise row.")
        elif action == "del_item":
            WorkoutItem.objects.filter(pk=request.POST.get("item"), day__plan=plan).delete()
        elif action == "del_day":
            WorkoutDay.objects.filter(pk=request.POST.get("day"), plan=plan).delete()
        return redirect("workouts:plan", pk=pk)
    return render(request, "workouts/plan_detail.html", {
        "plan": plan, "item_form": ItemForm(), "day_form": DayForm(), "can_edit": can_edit,
        "exercises": Exercise.objects.all(), "members": plan.assignments.filter(is_active=True).select_related("member"),
    })


@role_required(*COACH)
def plan_copy(request, pk):
    src = get_object_or_404(WorkoutPlan, pk=pk)
    days = list(src.days.prefetch_related("items"))
    src.pk, src.name, src.is_template = None, f"{src.name} (copy)", True
    src.save()
    for d in days:
        items = list(d.items.all())
        d.pk, d.plan = None, src
        d.save()
        for it in items:
            it.pk, it.day = None, d
            it.save()
    return redirect("workouts:plan", pk=src.pk)


@role_required(*COACH)
def diet_form(request, pk=None):
    saved, resp = _simple_form(request, DietForm, get_object_or_404(DietPlan, pk=pk) if pk else None, "Diet plan", None)
    return redirect("workouts:diet", pk=saved.pk) if saved else resp


@role_required(*STAFF)
def diet_detail(request, pk):
    diet = get_object_or_404(DietPlan, pk=pk)
    can_edit = request.user.has_role(*COACH)
    if request.method == "POST" and can_edit:
        if request.POST.get("action") == "del":
            DietItem.objects.filter(pk=request.POST.get("item"), diet=diet).delete()
        else:
            form = DietItemForm(request.POST)
            if form.is_valid():
                item = form.save(commit=False)
                item.diet = diet
                item.save()
        return redirect("workouts:diet", pk=pk)
    meals = []
    items = list(diet.items.select_related("food"))
    for key, label in DietItem.MEALS:
        rows = [i for i in items if i.meal == key]
        if rows:
            meals.append({"label": label, "rows": rows, "kcal": sum(r.calories for r in rows)})
    return render(request, "workouts/diet_detail.html", {
        "diet": diet, "meals": meals, "totals": diet.totals(), "form": DietItemForm(), "can_edit": can_edit,
        "members": diet.assignments.filter(is_active=True).select_related("member"),
    })


@role_required(*COACH)
def assign(request, member_pk):
    member = get_object_or_404(Member, pk=member_pk)
    if request.method == "POST":
        if request.POST.get("plan"):
            plan = get_object_or_404(WorkoutPlan, pk=request.POST["plan"])
            member.workouts.update(is_active=False)
            MemberWorkout.objects.create(member=member, plan=plan, assigned_by=request.user)
            messages.success(request, f"Workout '{plan.name}' assigned.")
        if request.POST.get("diet"):
            diet = get_object_or_404(DietPlan, pk=request.POST["diet"])
            member.diets.update(is_active=False)
            MemberDiet.objects.create(member=member, diet=diet)
            messages.success(request, f"Diet '{diet.name}' assigned.")
    return redirect(reverse("members:detail", args=[member_pk]) + "#training")


@role_required(*COACH)
def suggest(request, member_pk):
    member = get_object_or_404(Member, pk=member_pk)
    if request.method == "POST":
        plan, diet, p = suggest_for_member(member, request.user)
        log_activity(request.user, "suggested", member, f"{plan.name} / {diet.name}")
        messages.success(request, f"Suggested & assigned: {plan.name} + {diet.name} "
                                  f"(BMI {p['bmi']}, {p['calories']} kcal, {p['protein']} g protein/day)."
                         + ("" if p["measured"] else " Tip: add a body measurement for a more accurate plan."))
    return redirect(reverse("members:detail", args=[member_pk]) + "#training")


@role_required(*STAFF)
def preview(request, member_pk):
    """JSON preview of what the engine would suggest (used on the profile page)."""
    from django.http import JsonResponse

    return JsonResponse(profile(get_object_or_404(Member, pk=member_pk)))
