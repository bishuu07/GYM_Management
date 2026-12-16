from django import forms
from django.contrib import messages
from django.core.paginator import Paginator
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from accounts.utils import FRONT_DESK, log_activity, role_required
from gymsettings.models import GymSettings
from members.models import Member
from notifications.services import staff_alert
from plans.models import Plan
from trainers.models import Staff

from .forms import AlbumForm, DesignForm, UploadForm
from .models import Facility, GalleryAlbum, GalleryImage, Inquiry, Testimonial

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


def _public_gallery():
    """Photos visitors may see: loose photos plus those in public albums."""
    from django.db.models import Q

    return GalleryImage.objects.filter(Q(album__isnull=True) | Q(album__is_public=True))


def _is_staff(request):
    return request.user.is_authenticated and request.user.is_gym_staff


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
    layout = gym.site_layout if gym.site_layout in dict(GymSettings.LAYOUTS) else "classic"
    preview = request.GET.get("layout")  # staff can try a layout before saving it
    if preview and _is_staff(request) and preview in dict(GymSettings.LAYOUTS):
        layout = preview
    facilities = list(Facility.objects.all()) or [Facility(icon=i, title=t, text=x) for i, t, x in DEFAULT_FACILITIES]
    sections = gym.section_list
    return render(request, "website/home.html", {
        "layout": layout,
        "layout_template": f"website/layouts/{layout}.html",
        "sections": sections,
        "preview": layout != gym.site_layout,
        "plans": Plan.objects.filter(is_active=True),
        "trainers": Staff.objects.filter(is_active=True, show_on_website=True, role="trainer")[:8],
        "testimonials": Testimonial.objects.filter(is_active=True)[:9],
        "gallery": _public_gallery()[:12] if "gallery" in sections else [],
        "has_albums": GalleryAlbum.objects.filter(is_public=True).exists(),
        "facilities": facilities,
        "member_count": Member.objects.exclude(status=Member.LEFT).count(),
        "trainer_count": Staff.objects.filter(is_active=True, role="trainer").count(),
        "plan_count": Plan.objects.filter(is_active=True).count(),
        "form": form,
        "timetable": _timetable(gym) if "classes" in sections else None,
    })


# ---------------- public gallery ----------------

def gallery(request):
    if not GymSettings.load().feature_website:
        raise Http404
    albums = GalleryAlbum.objects.filter(is_public=True).select_related("cover")
    return render(request, "website/gallery.html", {
        "albums": albums, "loose": GalleryImage.objects.filter(album__isnull=True),
        "og_title": f"Gallery · {GymSettings.load().name}"})


def album(request, slug):
    gym = GymSettings.load()
    a = get_object_or_404(GalleryAlbum.objects.select_related("cover"), slug=slug)
    if not gym.feature_website or (not a.is_public and not _is_staff(request)):
        raise Http404
    cover = a.cover_image
    return render(request, "website/album.html", {
        "album": a, "images": a.images.all(), "share_url": request.build_absolute_uri(a.get_absolute_url()),
        "og_title": f"{a.title} · {gym.name}", "og_description": a.description or gym.tagline,
        "og_image": request.build_absolute_uri(cover.image.url) if cover else "",
    })


# ---------------- owner / manager: website design + gallery ----------------

LAYOUT_INFO = {
    "classic": "Dark, bold and animated: big headline, moving particles and typing text. The original look.",
    "minimal": "Clean and calm: lots of white space, simple cards and a quiet, centred header.",
    "split": "Headline on one side, your cover photo on the other. Sections alternate background.",
    "showcase": "Photo first: a full-screen cover photo and a big photo wall. Best when you have good pictures.",
}


@role_required("manager")
def design(request):
    gym = GymSettings.load()
    form = DesignForm(request.POST or None, request.FILES or None, instance=gym)
    if request.method == "POST":
        if form.is_valid():
            form.save()
            log_activity(request.user, "updated", gym, "Website design")
            messages.success(request, "Website design saved.")
            return redirect("website:design")
        messages.error(request, "Please check the form.")
    labels = dict(GymSettings.SECTIONS)
    raw = request.POST.get("site_sections", "") if form.is_bound else gym.site_sections
    enabled = [s for s in raw.split(",") if s in labels]
    sections = [(k, labels[k], True) for k in enabled] + [
        (k, label, False) for k, label in GymSettings.SECTIONS if k not in enabled]
    return render(request, "website/design.html", {
        "form": form, "sections": sections, "palettes": GymSettings.PALETTES,
        "layouts": [(k, label, LAYOUT_INFO[k]) for k, label in GymSettings.LAYOUTS],
    })


@role_required("manager")
def gallery_manage(request):
    form = AlbumForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        a = form.save()
        messages.success(request, f"Album '{a.title}' created. Now add photos.")
        return redirect("website:album_manage", pk=a.pk)
    albums = GalleryAlbum.objects.select_related("cover").prefetch_related("images")
    return render(request, "website/gallery_manage.html", {
        "form": form, "albums": albums, "loose": GalleryImage.objects.filter(album__isnull=True)})


@role_required("manager")
def album_manage(request, pk):
    a = get_object_or_404(GalleryAlbum, pk=pk)
    form = AlbumForm(instance=a)
    upload = UploadForm()
    if request.method == "POST":
        if request.POST.get("action") == "upload":
            upload = UploadForm(request.POST, request.FILES)
            if upload.is_valid():
                n = len(upload.save(a))
                log_activity(request.user, "created", a, f"{n} photo(s) added")
                messages.success(request, f"{n} photo{'s' if n != 1 else ''} added.")
                return redirect("website:album_manage", pk=a.pk)
        else:
            form = AlbumForm(request.POST, instance=a)
            if form.is_valid():
                form.save()
                messages.success(request, "Album saved.")
                return redirect("website:album_manage", pk=a.pk)
    return render(request, "website/album_manage.html", {
        "album": a, "form": form, "upload": upload, "images": a.images.all(),
        "share_url": request.build_absolute_uri(a.get_absolute_url())})


@require_POST
@role_required("manager")
def photo_action(request, pk):
    img = get_object_or_404(GalleryImage, pk=pk)
    a = img.album
    action = request.POST.get("action")
    if action == "delete":
        img.image.delete(save=False)
        img.delete()
        messages.success(request, "Photo deleted.")
    elif action == "cover" and a:
        a.cover = img
        a.save(update_fields=["cover"])
        messages.success(request, "Cover photo set.")
    elif action == "caption":
        img.caption = (request.POST.get("caption") or "")[:120]
        img.save(update_fields=["caption"])
        messages.success(request, "Caption saved.")
    return redirect("website:album_manage", pk=a.pk) if a else redirect("website:gallery_manage")


@require_POST
@role_required("manager")
def album_delete(request, pk):
    a = get_object_or_404(GalleryAlbum, pk=pk)
    for img in a.images.all():
        img.image.delete(save=False)
    title = a.title
    a.delete()
    messages.success(request, f"Album '{title}' and its photos were deleted.")
    return redirect("website:gallery_manage")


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

    urls = [request.build_absolute_uri(reverse("website:home")), request.build_absolute_uri(reverse("website:gallery"))]
    urls += [request.build_absolute_uri(a.get_absolute_url()) for a in GalleryAlbum.objects.filter(is_public=True)]
    body = "".join(f"<url><loc>{u}</loc></url>" for u in urls)
    return HttpResponse(f'<?xml version="1.0" encoding="UTF-8"?><urlset xmlns="http://www.sitemaps.org/schemas/'
                        f'sitemap/0.9">{body}</urlset>', content_type="application/xml")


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
