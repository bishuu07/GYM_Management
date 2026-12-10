from datetime import date

from django import forms
from django.contrib import messages
from django.core.paginator import Paginator
from django.db.models import Sum
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone

from accounts.utils import log_activity, role_required
from branches.middleware import default_branch, for_branch
from branches.models import Branch
from gymsettings.nepal import bs_str
from reports.exporting import export_response

from .models import Expense


class ExpenseForm(forms.ModelForm):
    class Meta:
        model = Expense
        fields = ["branch", "category", "amount", "date", "description", "bill_photo"]
        widgets = {"date": forms.DateInput(attrs={"type": "date"})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["branch"].queryset = Branch.objects.filter(is_active=True)


@role_required("manager", "accountant")
def expense_list(request):
    today = timezone.localdate()
    try:
        start = date.fromisoformat(request.GET.get("from", ""))
    except ValueError:
        start = today.replace(day=1)
    try:
        end = date.fromisoformat(request.GET.get("to", ""))
    except ValueError:
        end = today
    qs = for_branch(Expense.objects.filter(is_deleted=False, date__range=(start, end)), request)
    if request.GET.get("category"):
        qs = qs.filter(category=request.GET["category"])
    if request.GET.get("export"):
        rows = [[bs_str(e.date), e.date, e.get_category_display(), e.description, float(e.amount)] for e in qs]
        return export_response(request.GET["export"], "expenses",
                               ["Date (BS)", "Date (AD)", "Category", "Description", "Amount"], rows, "Expenses")
    by_cat = qs.values("category").annotate(total=Sum("amount")).order_by("-total")
    labels = dict(Expense.CATEGORIES)
    params = request.GET.copy()
    params.pop("page", None)
    return render(request, "expenses/list.html", {
        "page": Paginator(qs, 30).get_page(request.GET.get("page")), "start": start, "end": end,
        "total": qs.aggregate(s=Sum("amount"))["s"] or 0, "categories": Expense.CATEGORIES,
        "by_cat": [{"name": labels[r["category"]], "total": r["total"]} for r in by_cat],
        "querystring": params.urlencode(),
    })


@role_required("manager", "accountant")
def expense_form(request, pk=None):
    obj = get_object_or_404(Expense, pk=pk) if pk else None
    form = ExpenseForm(request.POST or None, request.FILES or None, instance=obj,
                       initial={"branch": default_branch(request)})
    if request.method == "POST" and form.is_valid():
        e = form.save(commit=False)
        if not pk:
            e.created_by = request.user
        e.save()
        log_activity(request.user, "updated" if pk else "created", e)
        messages.success(request, "Expense saved.")
        return redirect("expenses:list")
    return render(request, "accounts/form.html", {"form": form, "title": "Expense", "multipart": True})


@role_required("manager")
def expense_delete(request, pk):
    e = get_object_or_404(Expense, pk=pk)
    if request.method == "POST":
        e.is_deleted = True
        e.save(update_fields=["is_deleted"])
        log_activity(request.user, "deleted", e)
        messages.success(request, "Expense removed.")
    return redirect("expenses:list")
