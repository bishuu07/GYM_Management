from django import forms
from django.contrib import messages
from django.core.paginator import Paginator
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse

from accounts.utils import FRONT_DESK, role_required
from gymsettings.models import GymSettings
from members.models import Member
from notifications.services import staff_alert
from plans.models import Plan
from trainers.models import Staff

from .models import Facility, GalleryImage, Inquiry, Testimonial

DEFAULT_FACILITIES = [
    ("bi-heart-pulse", "Cardio Zone", "Treadmills, cycles & cross-trainers"),
    ("bi-lightning-charge", "Strength Training", "Free weights, racks and machines"),
    ("bi-person-arms-up", "Personal Training", "Certified coaches for your goals"),
    ("bi-egg-fried", "Diet Guidance", "Nepali-food-friendly meal plans"),
    ("bi-droplet", "Locker & Shower", "Clean changing rooms & lockers"),
    ("bi-p-circle", "Parking", "Bike & car parking available"),
]


class InquiryForm(forms.ModelForm):
    class Meta:
        model = Inquiry
        fields = ["name", "phone", "email", "interested_plan", "message"]
        widgets = {"message": forms.Textarea(attrs={"rows": 3})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["interested_plan"].queryset = Plan.objects.filter(is_active=True)


class InquiryUpdateForm(forms.ModelForm):
    class Meta:
        model = Inquiry
        fields = ["status", "follow_up_date", "notes"]
        widgets = {"follow_up_date": forms.DateInput(attrs={"type": "date"}), "notes": forms.Textarea(attrs={"rows": 3})}


def home(request):
    gym = GymSettings.load()
    if not gym.feature_website:
        return redirect("reports:dashboard" if request.user.is_authenticated else "accounts:login")
    form = InquiryForm(request.POST or None)
    if request.method == "POST":
        if form.is_valid():
            inq = form.save()
            staff_alert(f"New inquiry: {inq.name}", f"{inq.phone} - {inq.message[:80]}", "info",
                        reverse("website:inquiries"))
            messages.success(request, "Thank you! We will call you soon.")
            return redirect("/#join")
        messages.error(request, "Please check the form.")
    facilities = list(Facility.objects.all()) or [Facility(icon=i, title=t, text=x) for i, t, x in DEFAULT_FACILITIES]
    return render(request, "website/home.html", {
        "plans": Plan.objects.filter(is_active=True),
        "trainers": Staff.objects.filter(is_active=True, show_on_website=True, role="trainer")[:8],
        "testimonials": Testimonial.objects.filter(is_active=True)[:9],
        "gallery": GalleryImage.objects.all()[:12],
        "facilities": facilities,
        "member_count": Member.objects.exclude(status=Member.LEFT).count(),
        "trainer_count": Staff.objects.filter(is_active=True, role="trainer").count(),
        "plan_count": Plan.objects.filter(is_active=True).count(),
        "form": form,
        "timetable": _timetable(gym),
    })


def _timetable(gym):
    if not gym.feature_classes:
        return None
    from datetime import timedelta

    from django.utils import timezone

    from classes.models import GymClass
    from classes.views import build_timetable

    today = timezone.localdate()
    days = [today - timedelta(days=today.weekday()) + timedelta(days=i) for i in range(7)]
    classes = list(GymClass.objects.filter(is_active=True).select_related("trainer"))
    return {"rows": build_timetable(classes, days), "days": days} if classes else None


def robots(request):
    from django.http import HttpResponse

    return HttpResponse("User-agent: *\nDisallow: /dashboard/\nDisallow: /members/\nSitemap: /sitemap.xml\n",
                        content_type="text/plain")


def sitemap(request):
    from django.http import HttpResponse

    url = request.build_absolute_uri("/")
    return HttpResponse(f'<?xml version="1.0" encoding="UTF-8"?><urlset xmlns="http://www.sitemaps.org/schemas/'
                        f'sitemap/0.9"><url><loc>{url}</loc><priority>1.0</priority></url></urlset>',
                        content_type="application/xml")


@role_required(*FRONT_DESK)
def inquiries(request):
    qs = Inquiry.objects.select_related("interested_plan")
    if request.GET.get("status"):
        qs = qs.filter(status=request.GET["status"])
    return render(request, "website/inquiries.html", {"page": Paginator(qs, 30).get_page(request.GET.get("page")),
                                                      "statuses": Inquiry.STATUSES})


@role_required(*FRONT_DESK)
def inquiry_edit(request, pk):
    inq = get_object_or_404(Inquiry, pk=pk)
    form = InquiryUpdateForm(request.POST or None, instance=inq)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Inquiry updated.")
        return redirect("website:inquiries")
    return render(request, "accounts/form.html", {"form": form, "title": f"Inquiry: {inq.name} ({inq.phone})",
                                                  "help": inq.message})


@role_required(*FRONT_DESK)
def inquiry_convert(request, pk):
    inq = get_object_or_404(Inquiry, pk=pk)
    inq.status = "converted"
    inq.save(update_fields=["status"])
    return redirect(f"{reverse('members:add')}?name={inq.name}&phone={inq.phone}&email={inq.email}"
                    f"&plan={inq.interested_plan_id or ''}")
