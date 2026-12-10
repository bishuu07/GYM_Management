from rest_framework import serializers

from attendance.models import Attendance
from classes.models import Booking, GymClass
from members.models import BodyMeasurement, Member
from payments.models import Payment
from plans.models import Plan, Subscription


class PlanSerializer(serializers.ModelSerializer):
    duration_label = serializers.CharField(read_only=True)

    class Meta:
        model = Plan
        fields = ["id", "name", "category", "duration_value", "duration_unit", "duration_label", "price",
                  "shift", "gender", "includes_pt", "is_featured", "is_active", "color"]


class SubscriptionSerializer(serializers.ModelSerializer):
    plan_name = serializers.CharField(source="plan.name", read_only=True)
    paid = serializers.DecimalField(max_digits=10, decimal_places=2, read_only=True)
    due = serializers.DecimalField(max_digits=10, decimal_places=2, read_only=True)

    class Meta:
        model = Subscription
        fields = ["id", "plan", "plan_name", "start_date", "end_date", "price", "admission_fee", "discount",
                  "vat_amount", "final_amount", "paid", "due", "status"]
        read_only_fields = ["end_date", "price", "admission_fee", "vat_amount", "final_amount", "status"]


class MemberSerializer(serializers.ModelSerializer):
    days_left = serializers.IntegerField(read_only=True)
    expiry_date = serializers.DateField(read_only=True)
    total_due = serializers.DecimalField(max_digits=10, decimal_places=2, read_only=True)
    current_plan = serializers.SerializerMethodField()

    class Meta:
        model = Member
        fields = ["id", "member_id", "full_name", "gender", "dob", "phone", "email", "branch", "status", "goal",
                  "blood_group", "joined_date", "photo", "days_left", "expiry_date", "total_due", "current_plan",
                  "qr_token"]
        read_only_fields = ["member_id", "status", "qr_token"]

    def get_current_plan(self, obj):
        sub = obj.current_subscription
        return sub.plan.name if sub else None


class PaymentSerializer(serializers.ModelSerializer):
    member_name = serializers.CharField(source="member.full_name", read_only=True)

    class Meta:
        model = Payment
        fields = ["id", "invoice_no", "member", "member_name", "subscription", "kind", "amount", "method", "date",
                  "reference", "remarks"]
        read_only_fields = ["invoice_no", "kind", "date"]


class AttendanceSerializer(serializers.ModelSerializer):
    member_name = serializers.CharField(source="member.full_name", read_only=True)

    class Meta:
        model = Attendance
        fields = ["id", "member", "member_name", "date", "check_in", "check_out", "method"]


class MeasurementSerializer(serializers.ModelSerializer):
    bmi = serializers.FloatField(read_only=True)

    class Meta:
        model = BodyMeasurement
        fields = ["id", "date", "weight", "height", "chest", "waist", "arms", "body_fat", "bmi"]


class GymClassSerializer(serializers.ModelSerializer):
    trainer_name = serializers.CharField(source="trainer.name", read_only=True, default=None)
    day_list = serializers.ListField(read_only=True)

    class Meta:
        model = GymClass
        fields = ["id", "name", "category", "trainer_name", "day_list", "start_time", "end_time", "capacity", "room"]


class BookingSerializer(serializers.ModelSerializer):
    class_name = serializers.CharField(source="gym_class.name", read_only=True)

    class Meta:
        model = Booking
        fields = ["id", "gym_class", "class_name", "date", "status", "waitlist_position"]
