from datetime import timedelta
from decimal import Decimal

from django import forms
from django.contrib import messages
from django.db import transaction
from django.db.models import F, Sum
from django.urls import reverse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone

from accounts.utils import MONEY, log_activity, role_required
from branches.middleware import default_branch, for_branch
from members.models import Member
from payments.models import Charge, Payment
from payments.services import record_payment
from plans.models import add_months

from .models import Equipment, Locker, LockerAssignment, MaintenanceLog, Product, Sale, StockEntry

DATE = forms.DateInput(attrs={"type": "date"})


class EquipmentForm(forms.ModelForm):
    class Meta:
        model = Equipment
        fields = "__all__"
        widgets = {"purchase_date": DATE, "warranty_until": DATE, "last_maintenance": DATE,
                   "notes": forms.Textarea(attrs={"rows": 2})}


class ProductForm(forms.ModelForm):
    class Meta:
        model = Product
        fields = "__all__"


class LockerForm(forms.ModelForm):
    class Meta:
        model = Locker
        fields = "__all__"


def _save_form(request, form_cls, obj, title, to, **extra):
    form = form_cls(request.POST or None, request.FILES or None, instance=obj, **extra)
    if request.method == "POST" and form.is_valid():
        saved = form.save()
        log_activity(request.user, "updated" if obj else "created", saved)
        messages.success(request, f"{title} saved.")
        return redirect(to)
    return render(request, "accounts/form.html", {"form": form, "title": title, "multipart": True})


# ---------------- Equipment ----------------
@role_required("manager", "trainer")
def equipment_list(request):
    items = for_branch(Equipment.objects.filter(is_active=True), request)
    due = [e for e in items if e.maintenance_due]
    total_value = items.aggregate(v=Sum(F("cost") * F("quantity")))["v"] or 0
    return render(request, "inventory/equipment.html", {"items": items, "due": due, "total_value": total_value})


@role_required("manager")
def equipment_form(request, pk=None):
    return _save_form(request, EquipmentForm, get_object_or_404(Equipment, pk=pk) if pk else None, "Equipment",
                      "inventory:equipment", initial={"branch": default_branch(request)})


@role_required("manager", "trainer")
def maintenance_done(request, pk):
    e = get_object_or_404(Equipment, pk=pk)
    if request.method == "POST":
        cost = Decimal(request.POST.get("cost") or 0)
        MaintenanceLog.objects.create(equipment=e, work_done=request.POST.get("work_done") or "Routine service",
                                      cost=cost, done_by=request.POST.get("done_by", ""))
        e.last_maintenance = timezone.localdate()
        if request.POST.get("condition"):
            e.condition = request.POST["condition"]
        e.save(update_fields=["last_maintenance", "condition"])
        if cost > 0:
            from expenses.models import Expense

            Expense.objects.create(branch=e.branch, category="maintenance", amount=cost,
                                   description=f"Maintenance: {e.name}", created_by=request.user)
        messages.success(request, f"Maintenance logged for {e.name}.")
    return redirect("inventory:equipment")


# ---------------- Shop ----------------
@role_required(*MONEY)
def shop(request):
    today = timezone.localdate()
    products = Product.objects.filter(is_active=True)
    sales = for_branch(Sale.objects.filter(is_void=False), request).select_related("product", "member")
    month = sales.filter(date__gte=today.replace(day=1))
    profit = sum((s.total - s.product.cost_price * s.quantity) for s in month)
    return render(request, "inventory/shop.html", {
        "products": products, "low": [p for p in products if p.is_low], "sales": sales[:25],
        "today_total": sales.filter(date=today).aggregate(t=Sum("total"))["t"] or 0,
        "month_total": month.aggregate(t=Sum("total"))["t"] or 0, "month_profit": profit,
        "members": for_branch(Member.objects.exclude(status=Member.LEFT), request).order_by("full_name"),
        "methods": Payment.METHODS,
    })


@role_required("manager")
def product_form(request, pk=None):
    return _save_form(request, ProductForm, get_object_or_404(Product, pk=pk) if pk else None, "Product", "inventory:shop")


@role_required(*MONEY)
@transaction.atomic
def sell(request):
    if request.method != "POST":
        return redirect("inventory:shop")
    product = get_object_or_404(Product.objects.select_for_update(), pk=request.POST.get("product"), is_active=True)
    qty = max(1, int(request.POST.get("quantity") or 1))
    if product.stock < qty:
        messages.error(request, f"Only {product.stock} {product.name} left in stock.")
        return redirect("inventory:shop")
    member = Member.objects.filter(pk=request.POST.get("member") or None).first()
    paid_now = request.POST.get("pay") != "bill" or member is None
    method = request.POST.get("method") or "cash"
    total = product.price * qty
    sale = Sale(branch=default_branch(request) if not member else member.branch, product=product, member=member,
                quantity=qty, unit_price=product.price, total=total, paid_now=paid_now, method=method,
                sold_by=request.user)
    if member:
        sale.charge = Charge.objects.create(member=member, kind="product", amount=total,
                                            description=f"{qty} × {product.name}")
        if paid_now:
            record_payment(member, total, method, user=request.user, charge=sale.charge, remarks="Shop sale", notify=False)
    sale.save()
    product.stock -= qty
    product.save(update_fields=["stock"])
    if product.is_low:
        from notifications.services import staff_alert

        staff_alert(f"Low stock: {product.name} ({product.stock} left)", level="warning", link=reverse("inventory:shop"))
    msg = f"Sold {qty} × {product.name}."
    if member and not paid_now:
        msg += f" Added {total} to {member.full_name}'s bill."
    messages.success(request, msg)
    return redirect("inventory:shop")


@role_required("manager")
def restock(request, pk):
    p = get_object_or_404(Product, pk=pk)
    if request.method == "POST":
        qty = int(request.POST.get("quantity") or 0)
        cost = Decimal(request.POST.get("unit_cost") or p.cost_price)
        if qty:
            StockEntry.objects.create(product=p, quantity=qty, unit_cost=cost, note=request.POST.get("note", ""),
                                      created_by=request.user)
            Product.objects.filter(pk=p.pk).update(stock=F("stock") + qty)
            if qty > 0 and request.POST.get("as_expense"):
                from expenses.models import Expense

                Expense.objects.create(branch=default_branch(request), category="other", amount=cost * qty,
                                       description=f"Stock purchase: {qty} × {p.name}", created_by=request.user)
            messages.success(request, f"Stock updated for {p.name}.")
    return redirect("inventory:shop")


@role_required("manager")
def void_sale(request, pk):
    s = get_object_or_404(Sale, pk=pk)
    if request.method == "POST" and not s.is_void:
        s.is_void = True
        s.save(update_fields=["is_void"])
        Product.objects.filter(pk=s.product_id).update(stock=F("stock") + s.quantity)
        if s.charge:
            s.charge.is_deleted = True
            s.charge.save(update_fields=["is_deleted"])
            s.charge.payments.update(is_deleted=True)
        messages.success(request, "Sale voided and stock returned.")
    return redirect("inventory:shop")


# ---------------- Lockers ----------------
@role_required("manager", "receptionist")
def lockers(request):
    items = list(for_branch(Locker.objects.filter(is_active=True), request))
    return render(request, "inventory/lockers.html", {
        "lockers": items, "free": sum(1 for l in items if not l.current),
        "members": for_branch(Member.objects.filter(status=Member.ACTIVE), request).order_by("full_name"),
        "expiring": LockerAssignment.objects.filter(is_active=True, end_date__range=(
            timezone.localdate(), timezone.localdate() + timedelta(days=7))).select_related("member", "locker"),
    })


@role_required("manager")
def locker_form(request, pk=None):
    return _save_form(request, LockerForm, get_object_or_404(Locker, pk=pk) if pk else None, "Locker",
                      "inventory:lockers", initial={"branch": default_branch(request)})


@role_required("manager")
def locker_bulk(request):
    """Create lockers 1..N in one go."""
    if request.method == "POST":
        branch = default_branch(request)
        count = min(200, int(request.POST.get("count") or 0))
        fee = Decimal(request.POST.get("fee") or 300)
        section = request.POST.get("section", "")
        prefix = request.POST.get("prefix", "")
        made = 0
        for i in range(1, count + 1):
            _, created = Locker.objects.get_or_create(branch=branch, number=f"{prefix}{i}",
                                                      defaults={"monthly_fee": fee, "section": section})
            made += created
        messages.success(request, f"{made} lockers created.")
    return redirect("inventory:lockers")


@role_required("manager", "receptionist")
@transaction.atomic
def locker_assign(request, pk):
    locker = get_object_or_404(Locker, pk=pk)
    if request.method == "POST":
        if locker.current:
            messages.error(request, "Locker is already taken.")
            return redirect("inventory:lockers")
        member = get_object_or_404(Member, pk=request.POST.get("member"))
        months = max(1, int(request.POST.get("months") or 1))
        start = timezone.localdate()
        fee = locker.monthly_fee * months
        charge = Charge.objects.create(member=member, kind="locker", amount=fee,
                                       description=f"Locker {locker.number} × {months} month(s)")
        LockerAssignment.objects.create(locker=locker, member=member, start_date=start, months=months,
                                        end_date=add_months(start, months) - timedelta(days=1), charge=charge,
                                        key_deposit=Decimal(request.POST.get("deposit") or 0))
        if request.POST.get("paid"):
            record_payment(member, fee, request.POST.get("method") or "cash", user=request.user, charge=charge,
                           remarks="Locker fee", notify=False)
        messages.success(request, f"Locker {locker.number} given to {member.full_name} (fee {fee}).")
    return redirect("inventory:lockers")


@role_required("manager", "receptionist")
def locker_release(request, pk):
    a = get_object_or_404(LockerAssignment, pk=pk)
    if request.method == "POST":
        a.is_active = False
        a.end_date = min(a.end_date, timezone.localdate())
        a.save(update_fields=["is_active", "end_date"])
        messages.success(request, f"Locker {a.locker.number} is free now. Return key deposit: {a.key_deposit}.")
    return redirect("inventory:lockers")
