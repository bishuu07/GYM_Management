from datetime import datetime

from django.db import models, transaction
from django.utils import timezone

WEEKDAYS = [(0, "Mon"), (1, "Tue"), (2, "Wed"), (3, "Thu"), (4, "Fri"), (5, "Sat"), (6, "Sun")]


class GymClass(models.Model):
    CATEGORIES = [(c, c) for c in ("Yoga", "Zumba", "Aerobics", "CrossFit", "Kickboxing", "HIIT", "Spinning",
                                    "Pilates", "Martial Arts", "Dance", "Other")]
    name = models.CharField(max_length=80)
    category = models.CharField(max_length=20, choices=CATEGORIES, default="Yoga")
    trainer = models.ForeignKey("trainers.Staff", null=True, blank=True, on_delete=models.SET_NULL,
                                related_name="classes")
    branch = models.ForeignKey("branches.Branch", on_delete=models.PROTECT, related_name="classes")
    days = models.CharField(max_length=20, default="0,2,4", help_text="Weekdays, 0=Mon ... 6=Sun")
    start_time = models.TimeField()
    end_time = models.TimeField()
    capacity = models.PositiveSmallIntegerField(default=20)
    room = models.CharField(max_length=40, blank=True)
    color = models.CharField(max_length=9, default="#00e5ff")
    description = models.CharField(max_length=200, blank=True)
    members_only = models.BooleanField(default=True, help_text="Only members with an active plan can book")
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["start_time", "name"]
        verbose_name_plural = "classes"

    def __str__(self):
        return f"{self.name} {self.start_time:%H:%M}"

    @property
    def day_list(self):
        return [int(d) for d in self.days.split(",") if d.strip().isdigit()]

    @property
    def day_labels(self):
        names = dict(WEEKDAYS)
        return ", ".join(names[d] for d in self.day_list)

    def runs_on(self, d):
        return d.weekday() in self.day_list

    def booked_count(self, d):
        return self.bookings.filter(date=d, status__in=["booked", "attended"]).count()

    def spots_left(self, d):
        return max(0, self.capacity - self.booked_count(d))

    def has_started(self, d):
        start = timezone.make_aware(datetime.combine(d, self.start_time))
        return timezone.now() >= start


class Booking(models.Model):
    STATUSES = [("booked", "Booked"), ("waitlist", "Waitlist"), ("cancelled", "Cancelled"), ("attended", "Attended"),
                ("no_show", "No-show")]
    gym_class = models.ForeignKey(GymClass, on_delete=models.CASCADE, related_name="bookings")
    member = models.ForeignKey("members.Member", on_delete=models.CASCADE, related_name="class_bookings")
    date = models.DateField()
    status = models.CharField(max_length=10, choices=STATUSES, default="booked")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at"]
        constraints = [models.UniqueConstraint(fields=["gym_class", "member", "date"], name="one_booking_per_class_day")]

    def __str__(self):
        return f"{self.member} - {self.gym_class} {self.date}"

    @property
    def waitlist_position(self):
        if self.status != "waitlist":
            return None
        return Booking.objects.filter(gym_class=self.gym_class, date=self.date, status="waitlist",
                                      created_at__lt=self.created_at).count() + 1


class BookingError(Exception):
    pass


@transaction.atomic
def book(gym_class, member, d):
    """Book a member into a class. Full classes go to the waitlist."""
    if not gym_class.is_active or not gym_class.runs_on(d):
        raise BookingError("This class doesn't run on that day.")
    if d < timezone.localdate() or gym_class.has_started(d):
        raise BookingError("This class has already started.")
    if gym_class.members_only:
        member.refresh_status()
        if member.status != member.ACTIVE:
            raise BookingError("An active membership is needed to book classes.")
    existing = Booking.objects.select_for_update().filter(gym_class=gym_class, member=member, date=d).first()
    if existing and existing.status in ("booked", "waitlist", "attended"):
        raise BookingError("Already booked." if existing.status != "waitlist" else "Already on the waitlist.")
    status = "booked" if gym_class.spots_left(d) > 0 else "waitlist"
    if existing:
        existing.status = status
        existing.save(update_fields=["status"])
        return existing
    return Booking.objects.create(gym_class=gym_class, member=member, date=d, status=status)


@transaction.atomic
def cancel(booking):
    """Cancel and promote the first person on the waitlist."""
    was_booked = booking.status == "booked"
    booking.status = "cancelled"
    booking.save(update_fields=["status"])
    if was_booked:
        nxt = Booking.objects.filter(gym_class=booking.gym_class, date=booking.date, status="waitlist").first()
        if nxt:
            nxt.status = "booked"
            nxt.save(update_fields=["status"])
            return nxt
    return None
