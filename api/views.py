"""REST API (v1) for a future Android / iOS app.

Auth: POST /api/v1/auth/token/ {username, password} -> {"token": "..."}; then send
`Authorization: Token <token>`. Staff see gym data; members only see /me/ endpoints.
"""
from datetime import date

from django.db.models import Q
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import mixins, permissions, status, viewsets
from rest_framework.decorators import action, api_view, permission_classes
from rest_framework.response import Response

from attendance.models import Attendance
from classes.models import BookingError, GymClass, book, cancel
from members.models import Member
from payments.models import Payment
from payments.services import record_payment
from plans.models import Plan
from plans.services import create_subscription, renewal_start_date

from .serializers import (AttendanceSerializer, BookingSerializer, GymClassSerializer, MeasurementSerializer,
                          MemberSerializer, PaymentSerializer, PlanSerializer, SubscriptionSerializer)


class IsGymStaff(permissions.BasePermission):
    def has_permission(self, request, view):
        return bool(request.user and request.user.is_authenticated and request.user.is_gym_staff)


class IsMember(permissions.BasePermission):
    def has_permission(self, request, view):
        return bool(request.user and request.user.is_authenticated and hasattr(request.user, "member_profile"))


class StaffWriteMixin:
    def get_permissions(self):
        perms = [IsGymStaff()]
        if self.request.method not in permissions.SAFE_METHODS and not self.request.user.has_role(
                "manager", "receptionist"):
            perms.append(permissions.IsAdminUser())  # owner/superuser only
        return perms


class MemberViewSet(StaffWriteMixin, viewsets.ModelViewSet):
    serializer_class = MemberSerializer

    def get_queryset(self):
        qs = Member.objects.select_related("branch")
        q = self.request.query_params.get("search")
        if q:
            qs = qs.filter(Q(full_name__icontains=q) | Q(phone__icontains=q) | Q(member_id__icontains=q))
        if self.request.query_params.get("status"):
            qs = qs.filter(status=self.request.query_params["status"])
        return qs

    def perform_destroy(self, instance):  # soft delete
        instance.is_deleted = True
        instance.save(update_fields=["is_deleted"])

    @action(detail=True, methods=["get", "post"])
    def subscriptions(self, request, pk=None):
        member = self.get_object()
        if request.method == "POST":
            plan = get_object_or_404(Plan, pk=request.data.get("plan"), is_active=True)
            sub = create_subscription(member, plan, renewal_start_date(member), request.data.get("discount") or 0,
                                      user=request.user)
            return Response(SubscriptionSerializer(sub).data, status=status.HTTP_201_CREATED)
        return Response(SubscriptionSerializer(member.subscriptions.all(), many=True).data)

    @action(detail=True, methods=["get"])
    def measurements(self, request, pk=None):
        return Response(MeasurementSerializer(self.get_object().measurements.all(), many=True).data)


class PlanViewSet(viewsets.ReadOnlyModelViewSet):
    serializer_class = PlanSerializer
    permission_classes = [permissions.IsAuthenticated]
    queryset = Plan.objects.filter(is_active=True)


class PaymentViewSet(mixins.ListModelMixin, mixins.RetrieveModelMixin, mixins.CreateModelMixin,
                     viewsets.GenericViewSet):
    serializer_class = PaymentSerializer
    permission_classes = [IsGymStaff]

    def get_queryset(self):
        qs = Payment.objects.filter(is_deleted=False).select_related("member")
        if self.request.query_params.get("date"):
            qs = qs.filter(date=self.request.query_params["date"])
        return qs

    def create(self, request, *args, **kwargs):
        if not request.user.has_role("manager", "receptionist", "accountant"):
            return Response({"detail": "Not allowed."}, status=403)
        member = get_object_or_404(Member, pk=request.data.get("member"))
        p = record_payment(member, request.data.get("amount"), request.data.get("method", "cash"),
                           user=request.user, remarks=request.data.get("remarks", ""),
                           reference=request.data.get("reference", ""))
        if p is None:
            return Response({"amount": "Must be greater than 0."}, status=400)
        return Response(PaymentSerializer(p).data, status=201)


class AttendanceViewSet(mixins.ListModelMixin, viewsets.GenericViewSet):
    serializer_class = AttendanceSerializer
    permission_classes = [IsGymStaff]

    def get_queryset(self):
        try:
            d = date.fromisoformat(self.request.query_params.get("date", ""))
        except ValueError:
            d = timezone.localdate()
        return Attendance.objects.filter(date=d).select_related("member")


@api_view(["POST"])
@permission_classes([IsGymStaff])
def check_in(request):
    """POST {code: member_id | phone | qr_token} or {member: id}. Toggles check-in / check-out."""
    from attendance.views import _find_member

    m = Member.objects.filter(pk=request.data.get("member")).first() if request.data.get("member") else \
        _find_member(request, request.data.get("code"))
    if not m:
        return Response({"result": "notfound"}, status=404)
    today = timezone.localdate()
    open_visit = Attendance.objects.filter(member=m, date=today, check_out__isnull=True).first()
    if open_visit:
        open_visit.check_out = timezone.now()
        open_visit.save(update_fields=["check_out"])
        return Response({"result": "checkout", "member": MemberSerializer(m).data})
    if not m.can_check_in():
        return Response({"result": "blocked", "status": m.status, "member": MemberSerializer(m).data})
    Attendance.objects.create(member=m, branch=m.branch, method=request.data.get("method", "manual"))
    return Response({"result": "checkin", "member": MemberSerializer(m).data})


class ClassViewSet(viewsets.ReadOnlyModelViewSet):
    serializer_class = GymClassSerializer
    permission_classes = [permissions.IsAuthenticated]
    queryset = GymClass.objects.filter(is_active=True).select_related("trainer")


# ----- member ("me") endpoints -----
@api_view(["GET"])
@permission_classes([IsMember])
def me(request):
    m = request.user.member_profile
    m.refresh_status()
    data = MemberSerializer(m).data
    data["subscriptions"] = SubscriptionSerializer(m.subscriptions.all()[:5], many=True).data
    data["payments"] = PaymentSerializer(m.payments.filter(is_deleted=False)[:10], many=True).data
    data["visits_this_month"] = m.attendance.filter(date__gte=timezone.localdate().replace(day=1)).count()
    data["measurements"] = MeasurementSerializer(m.measurements.all()[:10], many=True).data
    mw = m.workouts.filter(is_active=True).select_related("plan").first()
    if mw:
        wod = mw.day_for(timezone.localdate())
        data["workout_of_the_day"] = {"plan": mw.plan.name, "day": wod.title if wod else None, "items": [
            {"exercise": it.exercise.name, "sets": it.sets, "reps": it.reps, "rest_seconds": it.rest_seconds}
            for it in (wod.items.select_related("exercise") if wod else [])]}
    return Response(data)


@api_view(["GET", "POST", "DELETE"])
@permission_classes([IsMember])
def my_bookings(request):
    m = request.user.member_profile
    if request.method == "GET":
        return Response(BookingSerializer(m.class_bookings.filter(date__gte=timezone.localdate()), many=True).data)
    c = get_object_or_404(GymClass, pk=request.data.get("gym_class"))
    try:
        d = date.fromisoformat(str(request.data.get("date")))
    except ValueError:
        return Response({"date": "Use YYYY-MM-DD."}, status=400)
    if request.method == "DELETE":
        b = m.class_bookings.filter(gym_class=c, date=d).first()
        if b:
            cancel(b)
        return Response(status=204)
    try:
        b = book(c, m, d)
    except BookingError as e:
        return Response({"detail": str(e)}, status=400)
    return Response(BookingSerializer(b).data, status=201)
