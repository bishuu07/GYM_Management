from django import forms
from django.contrib import messages
from django.urls import reverse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.http import url_has_allowed_host_and_scheme

from accounts.utils import log_activity, role_required, staff_required

from .models import Branch


class BranchForm(forms.ModelForm):
    class Meta:
        model = Branch
        fields = ["name", "code", "address", "phone", "is_active"]


@role_required()
def branch_list(request):
    return render(request, "branches/list.html", {"branches": Branch.objects.all()})


@role_required()
def branch_form(request, pk=None):
    obj = get_object_or_404(Branch, pk=pk) if pk else None
    form = BranchForm(request.POST or None, instance=obj)
    if request.method == "POST" and form.is_valid():
        branch = form.save()
        log_activity(request.user, "updated" if pk else "created", branch)
        messages.success(request, "Branch saved.")
        return redirect("branches:list")
    return render(request, "accounts/form.html", {"form": form, "title": "Branch"})


@staff_required
def switch(request):
    branch_id = request.POST.get("branch") or request.GET.get("branch")
    if branch_id and branch_id != "all":
        request.session["branch_id"] = int(branch_id)
    else:
        request.session.pop("branch_id", None)
    nxt = request.META.get("HTTP_REFERER") or reverse("reports:dashboard")
    if not url_has_allowed_host_and_scheme(nxt, allowed_hosts={request.get_host()}):
        nxt = reverse("reports:dashboard")
    return redirect(nxt)
