"""Starter exercise library and Nepali food table (calories are typical home-cooked estimates)."""

EXERCISES = [
    # name, muscle, equipment, level, instructions
    ("Barbell Bench Press", "Chest", "Barbell", "intermediate", "Lower bar to mid-chest, press up. Keep feet flat and shoulder blades squeezed."),
    ("Dumbbell Bench Press", "Chest", "Dumbbell", "beginner", "Press dumbbells up from chest level, control the way down."),
    ("Incline Dumbbell Press", "Chest", "Dumbbell", "beginner", "Bench at 30-45 degrees, press up and slightly in."),
    ("Push-up", "Chest", "Bodyweight", "beginner", "Body straight, lower chest to floor, push back up."),
    ("Cable Fly", "Chest", "Cable", "intermediate", "Slight elbow bend, bring hands together in an arc."),
    ("Pull-up", "Back", "Bodyweight", "intermediate", "Hang, pull chin above bar, lower under control."),
    ("Lat Pulldown", "Back", "Machine", "beginner", "Pull bar to upper chest, squeeze lats, slow return."),
    ("Seated Cable Row", "Back", "Cable", "beginner", "Pull handle to belly, chest up, squeeze shoulder blades."),
    ("Barbell Row", "Back", "Barbell", "intermediate", "Hinge at hips, row bar to lower ribs."),
    ("Deadlift", "Back", "Barbell", "advanced", "Neutral spine, push floor away, lock out hips. Learn with a coach."),
    ("One-arm Dumbbell Row", "Back", "Dumbbell", "beginner", "Knee on bench, row dumbbell to hip."),
    ("Overhead Press", "Shoulders", "Barbell", "intermediate", "Press bar overhead from collarbone, brace core."),
    ("Dumbbell Shoulder Press", "Shoulders", "Dumbbell", "beginner", "Seated, press dumbbells overhead."),
    ("Lateral Raise", "Shoulders", "Dumbbell", "beginner", "Raise arms to shoulder height, slight bend in elbows."),
    ("Face Pull", "Shoulders", "Cable", "beginner", "Pull rope to face, elbows high, squeeze rear delts."),
    ("Barbell Curl", "Biceps", "Barbell", "beginner", "Curl bar up without swinging, lower slowly."),
    ("Hammer Curl", "Biceps", "Dumbbell", "beginner", "Neutral grip curls, elbows by your side."),
    ("Tricep Pushdown", "Triceps", "Cable", "beginner", "Elbows fixed, push rope/bar down to full extension."),
    ("Overhead Tricep Extension", "Triceps", "Dumbbell", "beginner", "Lower dumbbell behind head, extend up."),
    ("Bench Dips", "Triceps", "Bodyweight", "beginner", "Hands on bench behind you, dip and press up."),
    ("Barbell Back Squat", "Legs", "Barbell", "intermediate", "Bar on upper back, sit down between hips, drive up."),
    ("Goblet Squat", "Legs", "Dumbbell", "beginner", "Hold dumbbell at chest, squat deep, chest up."),
    ("Leg Press", "Legs", "Machine", "beginner", "Feet shoulder-width, lower until knees ~90 degrees, press."),
    ("Walking Lunge", "Legs", "Dumbbell", "beginner", "Step forward, back knee near floor, alternate legs."),
    ("Leg Curl", "Legs", "Machine", "beginner", "Curl heels toward glutes, control the return."),
    ("Leg Extension", "Legs", "Machine", "beginner", "Extend knees fully, squeeze quads."),
    ("Romanian Deadlift", "Glutes", "Barbell", "intermediate", "Soft knees, hinge hips back, feel hamstrings stretch."),
    ("Hip Thrust", "Glutes", "Barbell", "intermediate", "Upper back on bench, drive hips up, squeeze glutes."),
    ("Standing Calf Raise", "Legs", "Machine", "beginner", "Rise on toes, pause, lower fully."),
    ("Plank", "Core", "Bodyweight", "beginner", "Elbows under shoulders, body straight, brace."),
    ("Hanging Leg Raise", "Core", "Bodyweight", "intermediate", "Hang and raise legs without swinging."),
    ("Crunch", "Core", "Bodyweight", "beginner", "Curl shoulders off floor, exhale at top."),
    ("Russian Twist", "Core", "Bodyweight", "beginner", "Lean back, rotate side to side."),
    ("Burpee", "Full body", "Bodyweight", "beginner", "Squat, kick back to plank, push-up, jump up."),
    ("Kettlebell Swing", "Full body", "Kettlebell", "intermediate", "Hinge and snap hips to swing bell to chest height."),
    ("Mountain Climber", "Full body", "Bodyweight", "beginner", "Plank position, drive knees to chest quickly."),
    ("Treadmill Run", "Cardio", "Cardio machine", "beginner", "Steady pace you can talk at, or intervals."),
    ("Cycling", "Cardio", "Cardio machine", "beginner", "Moderate resistance, steady cadence."),
    ("Skipping Rope", "Cardio", "Other", "beginner", "Light bounces on balls of feet."),
    ("Stair Climber", "Cardio", "Cardio machine", "beginner", "Upright posture, don't lean on rails."),
]

FOODS = [
    # name, nepali, serving, kcal, protein, carbs, fat, veg
    ("Dal Bhat (rice + dal)", "दाल भात", "1 plate", 550, 16, 100, 8, True),
    ("Plain rice", "भात", "1 cup cooked", 205, 4, 45, 0.4, True),
    ("Dal (lentil soup)", "दाल", "1 bowl", 150, 9, 22, 3, True),
    ("Tarkari (mixed veg curry)", "तरकारी", "1 bowl", 120, 3, 14, 6, True),
    ("Saag (leafy greens)", "साग", "1 bowl", 70, 3, 6, 4, True),
    ("Roti / Chapati", "रोटी", "1 piece", 105, 3, 18, 2.5, True),
    ("Dhido (millet)", "ढिंडो", "1 bowl", 250, 6, 50, 2, True),
    ("Chiura (beaten rice)", "चिउरा", "1 cup", 220, 4, 48, 1, True),
    ("Kalo chana (boiled)", "कालो चना", "1 cup", 270, 15, 45, 4, True),
    ("Chana masala", "चना", "1 bowl", 240, 11, 32, 8, True),
    ("Rajma / Simi", "राजमा", "1 bowl", 220, 13, 35, 3, True),
    ("Sattu drink", "सातु", "1 glass (50 g)", 200, 11, 33, 3, True),
    ("Paneer", "पनिर", "100 g", 265, 18, 4, 20, True),
    ("Curd / Dahi", "दही", "1 cup", 150, 9, 11, 8, True),
    ("Milk (full cream)", "दूध", "1 glass", 150, 8, 12, 8, True),
    ("Boiled egg", "उसिनेको अण्डा", "1 egg", 78, 6, 0.6, 5, False),
    ("Egg omelette (2 eggs)", "अम्लेट", "1 plate", 190, 13, 2, 15, False),
    ("Chicken curry", "कुखुराको मासु", "1 bowl (150 g)", 280, 30, 6, 15, False),
    ("Grilled chicken breast", "चिकेन ब्रेस्ट", "150 g", 250, 46, 0, 5, False),
    ("Fish curry", "माछा", "1 bowl", 230, 25, 5, 12, False),
    ("Buff / mutton sekuwa", "सेकुवा", "100 g", 250, 26, 2, 15, False),
    ("Momo (chicken, steamed)", "मःम", "10 pieces", 420, 22, 50, 14, False),
    ("Veg momo (steamed)", "भेज मःम", "10 pieces", 350, 10, 55, 9, True),
    ("Banana", "केरा", "1 medium", 105, 1.3, 27, 0.4, True),
    ("Apple", "स्याउ", "1 medium", 95, 0.5, 25, 0.3, True),
    ("Seasonal fruit (orange/guava)", "फलफूल", "1 piece", 60, 1, 15, 0.2, True),
    ("Peanuts (roasted)", "बदाम", "30 g", 170, 7, 5, 14, True),
    ("Oats with milk", "ओट्स", "1 bowl", 300, 12, 45, 8, True),
    ("Whey protein", "ह्वे प्रोटिन", "1 scoop", 120, 24, 3, 1.5, True),
    ("Green salad + cucumber", "सलाद", "1 plate", 40, 2, 8, 0.3, True),
    ("Milk tea (chiya)", "दूध चिया", "1 cup", 90, 2, 12, 3, True),
    ("Black coffee / green tea", "कालो चिया", "1 cup", 5, 0, 1, 0, True),
    ("Sel roti", "सेल रोटी", "1 piece", 200, 3, 32, 7, True),
    ("Aloo tarkari", "आलु तरकारी", "1 bowl", 180, 3, 25, 8, True),
]


def ensure_library():
    """Create the starter library once (safe to call any time)."""
    from .models import Exercise, Food

    if not Exercise.objects.exists():
        Exercise.objects.bulk_create([Exercise(name=n, muscle_group=m, equipment=e, level=l, instructions=i)
                                      for n, m, e, l, i in EXERCISES])
    if not Food.objects.exists():
        Food.objects.bulk_create([Food(name=n, name_ne=ne, serving=s, calories=c, protein=p, carbs=cb, fat=f, is_veg=v)
                                  for n, ne, s, c, p, cb, f, v in FOODS])
