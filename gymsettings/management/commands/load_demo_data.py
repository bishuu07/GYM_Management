"""python manage.py load_demo_data  -> a ready-to-explore demo gym (admin / admin123)."""
import random
from datetime import timedelta
from decimal import Decimal

from django.core.management.base import BaseCommand
from django.utils import timezone

from accounts.models import User
from attendance.models import Attendance
from branches.models import Branch
from expenses.models import Expense
from gymsettings.models import GymSettings
from members.models import BodyMeasurement, Member
from payments.services import record_payment
from plans.models import Coupon, Plan
from plans.services import create_subscription
from trainers.models import Staff
from website.models import Inquiry, Testimonial

FIRST = {"M": ["Ram", "Hari", "Bishal", "Sujan", "Aayush", "Prakash", "Nabin", "Roshan", "Kiran", "Sagar", "Bibek", "Anish"],
         "F": ["Sita", "Gita", "Anjali", "Pooja", "Sushma", "Nisha", "Asmita", "Prabha", "Rojina", "Sarita"]}
LAST = ["Shrestha", "Sharma", "Thapa", "Gurung", "Magar", "Rai", "Tamang", "Karki", "Adhikari", "Maharjan", "Basnet", "Khadka"]


class Command(BaseCommand):
    help = "Load a demo gym with members, plans, payments and attendance"

    def add_arguments(self, parser):
        parser.add_argument("--members", type=int, default=45)

    def handle(self, *args, **opts):
        random.seed(7)
        today = timezone.localdate()
        gym = GymSettings.load()
        gym.name = gym.name if gym.setup_complete else "Power House Fitness"
        gym.tagline = gym.tagline or "Train Hard. Stay Strong."
        gym.address = gym.address or "New Baneshwor, Kathmandu"
        gym.phone = gym.phone or "01-4480000"
        gym.email = gym.email or "info@powerhouse.com.np"
        gym.pan_vat_no = gym.pan_vat_no or "609876543"
        gym.setup_complete = True
        gym.save()

        branch, _ = Branch.objects.get_or_create(code="KTM", defaults={"name": "Baneshwor Branch", "address": gym.address})

        if not User.objects.filter(username="admin").exists():
            User.objects.create_superuser("admin", "admin@example.com", "admin123", role=User.OWNER, first_name="Admin")
        if not User.objects.filter(username="reception").exists():
            User.objects.create_user("reception", password="reception123", role=User.RECEPTIONIST, branch=branch,
                                     first_name="Reception")

        plans = []
        for name, cat, val, unit, price, feat, color, featured, pt in [
            ("Monthly Gym", "Gym", 1, "months", 2500, "Full gym access\nLocker\nGeneral guidance", "#00e5ff", False, False),
            ("Quarterly Gym + Cardio", "Gym + Cardio", 3, "months", 6500, "Gym + cardio\nDiet chart\nFree T-shirt", "#ff3c00", True, False),
            ("Yearly Power", "Gym + Cardio", 12, "months", 22000, "Everything included\n2 months free\nBody assessment", "#c6ff00", False, False),
            ("Ladies Morning Yoga", "Yoga", 1, "months", 2000, "Morning batch\nLadies only", "#ec4899", False, False),
            ("Personal Training", "Personal Training", 1, "months", 8000, "1-on-1 coach\nCustom workout & diet", "#a855f7", False, True),
            ("15-day Trial", "Gym", 15, "days", 1200, "Try before you commit", "#f59e0b", False, False),
        ]:
            p, _ = Plan.objects.get_or_create(name=name, defaults=dict(
                category=cat, duration_value=val, duration_unit=unit, price=price, description=feat, color=color,
                is_featured=featured, includes_pt=pt, gender="F" if "Ladies" in name else "all",
                shift="morning" if "Morning" in name else "any"))
            plans.append(p)

        Coupon.objects.get_or_create(code="DASHAIN", defaults=dict(name="Dashain Offer", discount_type="percent", value=15,
                                                                   valid_from=today, valid_to=today + timedelta(days=60)))
        Coupon.objects.get_or_create(code="STUDENT", defaults=dict(name="Student Discount", discount_type="flat", value=500,
                                                                   valid_from=today, valid_to=today + timedelta(days=365)))

        trainers = []
        for name, spec in [("Suman Gurung", "Strength & bodybuilding"), ("Rina Tamang", "Yoga & Zumba"),
                           ("Deepak Thapa", "CrossFit & HIIT")]:
            s, _ = Staff.objects.get_or_create(name=name, defaults=dict(branch=branch, phone="98" + str(random.randint(10000000, 99999999)),
                                               specialization=spec, salary=30000, pt_commission_percent=20,
                                               bio=f"Certified coach specialising in {spec.lower()}."))
            trainers.append(s)

        admin = User.objects.get(username="admin")
        created = 0
        for i in range(opts["members"]):
            g = random.choice(["M", "M", "F"])
            name = f"{random.choice(FIRST[g])} {random.choice(LAST)}"
            phone = f"98{random.randint(10000000, 99999999)}"
            joined = today - timedelta(days=random.randint(0, 400))
            m = Member.objects.create(
                full_name=name, gender=g, phone=phone, branch=branch, joined_date=joined,
                dob=today - timedelta(days=random.randint(18 * 365, 45 * 365)),
                province="Bagmati", district=random.choice(["Kathmandu", "Lalitpur", "Bhaktapur"]),
                municipality="Kathmandu Metropolitan City", ward=random.randint(1, 32), tole="Baneshwor",
                blood_group=random.choice(["A+", "B+", "O+", "AB+"]), goal=random.choice(["Weight loss", "Muscle gain", "Fitness"]),
            )
            plan = random.choice(plans)
            start = today - timedelta(days=random.randint(0, 120))
            sub = create_subscription(m, plan, start, discount=random.choice([0, 0, 0, 200, 500]), user=admin)
            sub.created_at = start
            paid = sub.final_amount if random.random() > 0.25 else (sub.final_amount * Decimal("0.5")).quantize(Decimal("1"))
            p = record_payment(m, paid, random.choice(["cash", "cash", "esewa", "khalti", "fonepay"]), sub, admin, notify=False)
            p.date = start
            p.save(update_fields=["date"])
            if plan.includes_pt:
                m.trainer = random.choice(trainers)
                m.save(update_fields=["trainer"])
            # attendance
            for d in range(min(60, (today - start).days)):
                day = today - timedelta(days=d)
                if random.random() < 0.45:
                    hour = random.choice([5, 6, 6, 7, 7, 8, 16, 17, 17, 18, 18, 19])
                    cin = timezone.make_aware(timezone.datetime(day.year, day.month, day.day, hour, random.randint(0, 59)))
                    Attendance.objects.create(member=m, branch=branch, date=day, check_in=cin,
                                              check_out=cin + timedelta(minutes=random.randint(45, 110)) if d else None,
                                              method=random.choice(["manual", "qr"]))
            w = random.randint(55, 95)
            for k in range(4):
                BodyMeasurement.objects.create(member=m, date=start + timedelta(days=k * 20), weight=w - k * random.choice([0.5, 1, 1.5]),
                                               height=random.randint(152, 185))
            m.refresh_status()
            created += 1

        for k, cat in enumerate(["rent", "electricity", "internet", "water", "maintenance", "marketing"]):
            for mth in range(6):
                Expense.objects.get_or_create(branch=branch, category=cat, date=today - timedelta(days=30 * mth + k),
                                              defaults={"amount": {"rent": 60000, "electricity": 8000}.get(cat, random.randint(1500, 6000)),
                                                        "description": f"{cat.title()} bill"})
        Testimonial.objects.get_or_create(name="Sujan K.", defaults={"text": "Lost 12 kg in 4 months. The trainers here actually care!"})
        Testimonial.objects.get_or_create(name="Anjali S.", defaults={"text": "Best ladies' morning batch in town. Clean and safe."})
        Inquiry.objects.get_or_create(name="Rabin Shahi", phone="9812345678", defaults={"message": "Do you have evening batch?"})

        self._extras(branch, trainers, admin, today)
        self.stdout.write(self.style.SUCCESS(
            f"Demo data loaded: {created} members. Login: admin / admin123  (receptionist: reception / reception123)"))

    # ---------------- newer modules ----------------
    def _extras(self, branch, trainers, admin, today):
        from datetime import time

        from challenges.models import Challenge, ChallengeEntry
        from classes.models import Booking, GymClass
        from inventory.models import Equipment, Locker, Product
        from workouts.library import ensure_library
        from workouts.models import DietItem, DietPlan, Exercise, Food, WorkoutDay, WorkoutItem, WorkoutPlan
        from workouts.suggest import suggest_for_member

        ensure_library()
        # workout + diet templates
        if not WorkoutPlan.objects.filter(is_template=True).exists():
            plan = WorkoutPlan.objects.create(name="Beginner full body (3 days)", goal="fitness", level="beginner",
                                              description="Great first program. Rest a day between sessions.")
            ex = {e.name: e for e in Exercise.objects.all()}
            for i, (title, items) in enumerate([
                ("Day 1 - Full body A", ["Goblet Squat", "Dumbbell Bench Press", "Lat Pulldown", "Plank"]),
                ("Day 2 - Full body B", ["Leg Press", "Push-up", "Seated Cable Row", "Crunch"]),
                ("Day 3 - Cardio & core", ["Treadmill Run", "Mountain Climber", "Russian Twist"]),
            ], start=1):
                day = WorkoutDay.objects.create(plan=plan, title=title, order=i)
                for j, n in enumerate(items, start=1):
                    WorkoutItem.objects.create(day=day, exercise=ex[n], sets=3, reps="10-12", order=j)
            diet = DietPlan.objects.create(name="Balanced Nepali diet (~2000 kcal)", goal="fitness", target_calories=2000,
                                           target_protein=110)
            foods = {f.name: f for f in Food.objects.all()}
            for meal, n, q in [("breakfast", "Oats with milk", 1), ("breakfast", "Boiled egg", 2),
                               ("lunch", "Dal Bhat (rice + dal)", 1), ("lunch", "Saag (leafy greens)", 1),
                               ("snack", "Kalo chana (boiled)", 1), ("dinner", "Roti / Chapati", 2),
                               ("dinner", "Chicken curry", 1)]:
                DietItem.objects.create(diet=diet, meal=meal, food=foods[n], quantity=q)
        for m in Member.objects.filter(status=Member.ACTIVE)[:5]:
            if not m.workouts.exists():
                suggest_for_member(m, admin)

        # classes + bookings
        if not GymClass.objects.exists():
            specs = [("Morning Yoga", "Yoga", "0,2,4", time(6, 30), time(7, 30), 15, "#ec4899", trainers[1]),
                     ("Zumba Party", "Zumba", "1,3", time(17, 30), time(18, 30), 25, "#f59e0b", trainers[1]),
                     ("CrossFit WOD", "CrossFit", "0,1,2,3,4", time(18, 30), time(19, 30), 12, "#ff3c00", trainers[2]),
                     ("Weekend HIIT", "HIIT", "5,6", time(8, 0), time(9, 0), 20, "#00e5ff", trainers[0])]
            for n, cat, days, st, en, cap, col, tr in specs:
                GymClass.objects.create(name=n, category=cat, days=days, start_time=st, end_time=en, capacity=cap,
                                        color=col, trainer=tr, branch=branch)
        actives = list(Member.objects.filter(status=Member.ACTIVE)[:20])
        for c in GymClass.objects.all():
            for k in range(7):
                d = today + timedelta(days=k)
                if c.runs_on(d):
                    for m in random.sample(actives, min(len(actives), random.randint(3, c.capacity))):
                        Booking.objects.get_or_create(gym_class=c, member=m, date=d)
            for k in range(1, 15):
                d = today - timedelta(days=k)
                if c.runs_on(d):
                    for m in random.sample(actives, min(len(actives), 6)):
                        Booking.objects.get_or_create(gym_class=c, member=m, date=d, defaults={"status": "attended"})

        # shop, equipment, lockers
        for n, cat, price, cost, stock in [("Whey protein scoop", "Supplement", 250, 150, 40),
                                           ("Mineral water 1L", "Drink", 40, 25, 60), ("Banana shake", "Shake", 150, 70, 20),
                                           ("Gym T-shirt", "Merchandise", 800, 450, 3), ("Pre-workout shot", "Supplement", 300, 180, 12)]:
            Product.objects.get_or_create(name=n, defaults=dict(category=cat, price=price, cost_price=cost, stock=stock))
        for n, cat, qty, cost, days_ago in [("Treadmill", "Cardio", 3, 185000, 300), ("Spin bike", "Cardio", 4, 65000, 200),
                                            ("Smith machine", "Strength machine", 1, 220000, 400),
                                            ("Dumbbell set 2.5-40 kg", "Free weights", 1, 160000, 500),
                                            ("Leg press", "Strength machine", 1, 175000, 95), ("Sound system", "Electronics", 1, 45000, 30)]:
            Equipment.objects.get_or_create(name=n, branch=branch, defaults=dict(
                category=cat, quantity=qty, cost=cost, purchase_date=today - timedelta(days=days_ago),
                last_maintenance=today - timedelta(days=min(days_ago, random.randint(10, 100)))))
        for i in range(1, 25):
            Locker.objects.get_or_create(branch=branch, number=f"{'G' if i <= 16 else 'L'}-{i}",
                                         defaults={"section": "Gents" if i <= 16 else "Ladies", "monthly_fee": 300})

        # challenges
        if not Challenge.objects.exists():
            Challenge.objects.create(title="Mangsir check-in king", metric="checkins", open_to_all=True,
                                     start_date=today.replace(day=1), end_date=today + timedelta(days=20), target=20,
                                     prize="Free protein shake every week", icon="bi-fire")
            ch = Challenge.objects.create(title="Shred 30", metric="weight_loss", start_date=today - timedelta(days=60),
                                          end_date=today + timedelta(days=10), prize="1 month free", icon="bi-graph-down-arrow")
            for m in actives[:10]:
                ChallengeEntry.objects.get_or_create(challenge=ch, member=m)

        # a member portal login to try the member side
        m = Member.objects.filter(status=Member.ACTIVE, user__isnull=True).first()
        if m and not User.objects.filter(username="member").exists():
            u = User.objects.create_user("member", password="member123", role=User.MEMBER, first_name=m.full_name.split()[0],
                                         phone="", branch=m.branch)
            m.user = u
            m.save(update_fields=["user"])
