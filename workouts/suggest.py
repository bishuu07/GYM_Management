"""Smart (rule-based) workout + diet suggestions from a member's goal, BMI, age and gender.

Works fully offline - no external AI service is needed. The rules follow common coaching practice:
- calories: Mifflin-St Jeor BMR x activity, minus 20% for fat loss / plus 10% for muscle gain
- protein: 1.6-2.0 g per kg bodyweight
- split: full-body 3x/week for beginners, upper/lower or push/pull/legs for experienced lifters,
  circuits + cardio for fat loss
"""
from datetime import timedelta
from decimal import Decimal

from django.db import transaction
from django.utils import timezone

from .library import ensure_library
from .models import DietItem, DietPlan, Exercise, Food, MemberDiet, MemberWorkout, WorkoutDay, WorkoutItem, WorkoutPlan

SPLITS = {
    "beginner": [
        ("Full body A", [("Goblet Squat", 3, "10-12"), ("Dumbbell Bench Press", 3, "10-12"), ("Lat Pulldown", 3, "10-12"),
                         ("Dumbbell Shoulder Press", 2, "10-12"), ("Plank", 3, "30 sec")]),
        ("Full body B", [("Leg Press", 3, "12"), ("Push-up", 3, "8-12"), ("Seated Cable Row", 3, "10-12"),
                         ("Walking Lunge", 2, "10 each"), ("Crunch", 3, "15")]),
        ("Full body C", [("Romanian Deadlift", 3, "10"), ("Incline Dumbbell Press", 3, "10-12"),
                         ("One-arm Dumbbell Row", 3, "10 each"), ("Lateral Raise", 3, "12-15"), ("Russian Twist", 3, "20")]),
    ],
    "muscle_gain": [
        ("Push (chest, shoulders, triceps)", [("Barbell Bench Press", 4, "6-10"), ("Incline Dumbbell Press", 3, "8-12"),
                                              ("Overhead Press", 3, "8-10"), ("Lateral Raise", 3, "12-15"),
                                              ("Tricep Pushdown", 3, "10-12")]),
        ("Pull (back, biceps)", [("Pull-up", 4, "6-10"), ("Barbell Row", 3, "8-10"), ("Seated Cable Row", 3, "10-12"),
                                 ("Face Pull", 3, "15"), ("Barbell Curl", 3, "10-12"), ("Hammer Curl", 2, "12")]),
        ("Legs & core", [("Barbell Back Squat", 4, "6-10"), ("Romanian Deadlift", 3, "8-10"), ("Leg Press", 3, "10-12"),
                         ("Leg Curl", 3, "12"), ("Standing Calf Raise", 4, "15"), ("Hanging Leg Raise", 3, "12")]),
    ],
    "strength": [
        ("Squat day", [("Barbell Back Squat", 5, "5"), ("Romanian Deadlift", 3, "6-8"), ("Walking Lunge", 3, "8 each"),
                       ("Plank", 3, "45 sec")]),
        ("Bench day", [("Barbell Bench Press", 5, "5"), ("Overhead Press", 3, "6"), ("Pull-up", 4, "6-8"),
                       ("Tricep Pushdown", 3, "10")]),
        ("Deadlift day", [("Deadlift", 5, "3-5"), ("Barbell Row", 4, "6-8"), ("Hip Thrust", 3, "8"),
                          ("Hanging Leg Raise", 3, "10")]),
    ],
    "weight_loss": [
        ("Circuit A + cardio", [("Burpee", 3, "12"), ("Goblet Squat", 3, "15"), ("Push-up", 3, "10-15"),
                                ("Kettlebell Swing", 3, "15"), ("Mountain Climber", 3, "30 sec"),
                                ("Treadmill Run", 1, "20 min")]),
        ("Circuit B + cardio", [("Walking Lunge", 3, "12 each"), ("Lat Pulldown", 3, "15"), ("Dumbbell Shoulder Press", 3, "12"),
                                ("Russian Twist", 3, "20"), ("Skipping Rope", 5, "1 min"), ("Cycling", 1, "20 min")]),
        ("Steady cardio + core", [("Stair Climber", 1, "15 min"), ("Treadmill Run", 1, "20 min"), ("Plank", 3, "45 sec"),
                                  ("Crunch", 3, "20")]),
    ],
}

GOAL_MAP = {"weight loss": "weight_loss", "fat loss": "weight_loss", "lose": "weight_loss",
            "muscle": "muscle_gain", "gain": "muscle_gain", "bulk": "muscle_gain", "strength": "strength",
            "power": "strength"}


def detect_goal(member, bmi=None):
    text = (member.goal or "").lower()
    for key, goal in GOAL_MAP.items():
        if key in text:
            return goal
    if bmi and bmi >= 27:
        return "weight_loss"
    if bmi and bmi < 19:
        return "muscle_gain"
    return "fitness"


def profile(member):
    m = member.measurements.order_by("-date").first()
    weight = float(m.weight) if m else (70.0 if member.gender != "F" else 58.0)
    height = float(m.height) if m and m.height else (170.0 if member.gender != "F" else 157.0)
    age = member.age or 25
    bmi = round(weight / ((height / 100) ** 2), 1)
    bmr = 10 * weight + 6.25 * height - 5 * age + (-161 if member.gender == "F" else 5)
    visits = member.attendance.filter(date__gte=timezone.localdate() - timedelta(days=90)).count()
    level = "beginner" if visits < 24 else "intermediate"
    goal = detect_goal(member, bmi)
    factor = {"weight_loss": 0.8, "muscle_gain": 1.1, "strength": 1.05}.get(goal, 1.0)
    calories = int(round(bmr * 1.55 * factor / 50) * 50)
    protein = int(weight * (2.0 if goal in ("muscle_gain", "strength") else 1.6))
    return {"weight": weight, "height": height, "age": age, "bmi": bmi, "bmr": int(bmr), "goal": goal,
            "level": level, "calories": calories, "protein": protein, "measured": bool(m)}


def _workout_for(member, p, user):
    if p["goal"] == "weight_loss":
        key = "weight_loss"
    elif p["level"] != "beginner" and p["goal"] in ("muscle_gain", "strength"):
        key = p["goal"]
    else:
        key = "beginner"
    plan = WorkoutPlan.objects.create(
        name=f"{member.full_name.split()[0]}'s {dict(WorkoutPlan.GOALS).get(p['goal'], 'Fitness')} plan",
        goal=p["goal"] if p["goal"] in dict(WorkoutPlan.GOALS) else "fitness", level=p["level"],
        description=(f"Auto-suggested from BMI {p['bmi']}, goal '{p['goal'].replace('_', ' ')}', level {p['level']}. "
                     f"Train 3-6 days a week rotating these days; add weight when all reps feel easy."),
        is_template=False, generated=True, created_by=user)
    names = {e.name: e for e in Exercise.objects.all()}
    for order, (title, items) in enumerate(SPLITS[key], start=1):
        day = WorkoutDay.objects.create(plan=plan, order=order, title=f"Day {order} - {title}")
        for i, (ex, sets, reps) in enumerate(items, start=1):
            if ex in names:
                rest = 120 if key == "strength" else (30 if key == "weight_loss" else 75)
                WorkoutItem.objects.create(day=day, exercise=names[ex], sets=sets, reps=reps, rest_seconds=rest, order=i)
    return plan


MEAL_TEMPLATE = {
    "weight_loss": [("early", "Black coffee / green tea", 1), ("breakfast", "Boiled egg", 2), ("breakfast", "Oats with milk", 1),
                    ("lunch", "Dal Bhat (rice + dal)", 0.8), ("lunch", "Saag (leafy greens)", 1),
                    ("lunch", "Green salad + cucumber", 1), ("snack", "Kalo chana (boiled)", 0.5),
                    ("snack", "Seasonal fruit (orange/guava)", 1), ("dinner", "Roti / Chapati", 2),
                    ("dinner", "Grilled chicken breast", 1), ("dinner", "Tarkari (mixed veg curry)", 1)],
    "muscle_gain": [("breakfast", "Oats with milk", 1), ("breakfast", "Boiled egg", 3), ("breakfast", "Banana", 2),
                    ("lunch", "Dal Bhat (rice + dal)", 1.2), ("lunch", "Chicken curry", 1), ("lunch", "Curd / Dahi", 1),
                    ("pre", "Peanuts (roasted)", 1), ("post", "Whey protein", 1), ("post", "Banana", 1),
                    ("snack", "Sattu drink", 1), ("dinner", "Roti / Chapati", 3), ("dinner", "Paneer", 1),
                    ("dinner", "Dal (lentil soup)", 1)],
    "fitness": [("breakfast", "Oats with milk", 1), ("breakfast", "Boiled egg", 2), ("lunch", "Dal Bhat (rice + dal)", 1),
                ("lunch", "Tarkari (mixed veg curry)", 1), ("snack", "Chana masala", 1), ("snack", "Apple", 1),
                ("dinner", "Roti / Chapati", 2), ("dinner", "Fish curry", 1), ("dinner", "Saag (leafy greens)", 1)],
}


def _diet_for(member, p):
    tpl = MEAL_TEMPLATE.get(p["goal"], MEAL_TEMPLATE["fitness" if p["goal"] != "strength" else "muscle_gain"])
    foods = {f.name: f for f in Food.objects.all()}
    base = sum(foods[n].calories * q for _, n, q in tpl if n in foods) or 1
    scale = Decimal(str(round(p["calories"] / base, 1)))  # scale servings to hit the calorie target
    scale = min(max(scale, Decimal("0.6")), Decimal("1.8"))
    diet = DietPlan.objects.create(
        name=f"{member.full_name.split()[0]}'s diet (~{p['calories']} kcal)", goal=p["goal"] if p["goal"] != "strength" else "muscle_gain",
        target_calories=p["calories"], target_protein=p["protein"], is_template=False, generated=True,
        notes="Auto-suggested Nepali-food plan. Drink 3+ litres of water. Swap chicken/fish/egg with paneer, "
              "chana or rajma for a vegetarian version.")
    for meal, name, qty in tpl:
        if name in foods:
            DietItem.objects.create(diet=diet, meal=meal, food=foods[name],
                                    quantity=(Decimal(str(qty)) * scale).quantize(Decimal("0.5")) or Decimal("0.5"))
    return diet


@transaction.atomic
def suggest_for_member(member, user=None, assign=True):
    ensure_library()
    p = profile(member)
    plan = _workout_for(member, p, user)
    diet = _diet_for(member, p)
    if assign:
        member.workouts.update(is_active=False)
        member.diets.update(is_active=False)
        MemberWorkout.objects.create(member=member, plan=plan, assigned_by=user, notes="Smart suggestion")
        MemberDiet.objects.create(member=member, diet=diet)
    return plan, diet, p
