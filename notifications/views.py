from django import forms
from django.contrib import messages
from django.core.paginator import Paginator
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.http import url_has_allowed_host_and_scheme

from accounts.utils import role_required, staff_required
from members.models import Member

from .models import Festival, MessageLog, MessageTemplate, Notification
from .services import notify_member


class TemplateForm(forms.ModelForm):
    class Meta:
        model = MessageTemplate
        fields = ["text", "send_sms", "send_email", "send_whatsapp", "is_active"]
        widgets = {"text": forms.Textarea(attrs={"rows": 3})}


@staff_required
def notification_list(request):
    items = Notification.objects.all()
    page = Paginator(items, 30).get_page(request.GET.get("page"))
    return render(request, "notifications/list.html", {"page": page})


@staff_required
def open_notification(request, pk):
    n = get_object_or_404(Notification, pk=pk)
    n.is_read = True
    n.save(update_fields=["is_read"])
    if n.link and url_has_allowed_host_and_scheme(n.link, allowed_hosts={request.get_host()}):
        return redirect(n.link)
    return redirect("notifications:list")


@staff_required
def mark_all_read(request):
    Notification.objects.filter(is_read=False).update(is_read=True)
    return redirect(request.META.get("HTTP_REFERER") or "notifications:list")


@role_required("manager")
def templates(request):
    for key, _ in MessageTemplate.KEYS:
        MessageTemplate.get_text(key)
    return render(request, "notifications/templates.html", {"templates": MessageTemplate.objects.all()})


@role_required("manager")
def template_edit(request, pk):
    obj = get_object_or_404(MessageTemplate, pk=pk)
    form = TemplateForm(request.POST or None, instance=obj)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Template saved.")
        return redirect("notifications:templates")
    return render(request, "accounts/form.html", {"form": form, "title": obj.get_key_display(),
                                                  "help": "Placeholders: {name} {gym} {expiry} {amount} {days} {member_id}"})


class FestivalForm(forms.ModelForm):
    class Meta:
        model = Festival
        fields = ["name", "date", "greeting", "send_greeting", "offer_percent", "offer_days"]
        widgets = {"date": forms.DateInput(attrs={"type": "date"}), "greeting": forms.Textarea(attrs={"rows": 2})}


@role_required("manager")
def festivals(request):
    from django.utils import timezone

    form = FestivalForm(request.POST or None)
    if request.method == "POST":
        if request.POST.get("delete"):
            Festival.objects.filter(pk=request.POST["delete"]).delete()
            return redirect("notifications:festivals")
        if form.is_valid():
            form.save()
            messages.success(request, "Festival added to the calendar.")
            return redirect("notifications:festivals")
    return render(request, "notifications/festivals.html", {
        "form": form, "upcoming": Festival.objects.filter(date__gte=timezone.localdate()),
        "past": Festival.objects.filter(date__lt=timezone.localdate()).order_by("-date")[:10]})


@role_required("manager")
def message_log(request):
    page = Paginator(MessageLog.objects.select_related("member"), 50).get_page(request.GET.get("page"))
    return render(request, "notifications/log.html", {"page": page})


@role_required("manager", "receptionist", "accountant")
def send_due_reminder(request, member_pk):
    member = get_object_or_404(Member, pk=member_pk)
    notify_member(member, "due", amount=member.total_due)
    messages.success(request, f"Due reminder sent to {member.full_name}.")
    return redirect(request.META.get("HTTP_REFERER") or "payments:dues")
