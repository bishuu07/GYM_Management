"""eSewa ePay v2 and Khalti ePayment (KPG-2) helpers. Test credentials by default."""
import base64
import hashlib
import hmac
import json
import urllib.request

from django.conf import settings


# ---------------- eSewa ----------------
def esewa_signature(message):
    digest = hmac.new(settings.ESEWA_SECRET_KEY.encode(), message.encode(), hashlib.sha256).digest()
    return base64.b64encode(digest).decode()


def esewa_form_fields(online, success_url, failure_url):
    total = f"{online.amount:.2f}".rstrip("0").rstrip(".")
    fields = {
        "amount": total,
        "tax_amount": "0",
        "total_amount": total,
        "transaction_uuid": online.uuid,
        "product_code": settings.ESEWA_PRODUCT_CODE,
        "product_service_charge": "0",
        "product_delivery_charge": "0",
        "success_url": success_url,
        "failure_url": failure_url,
        "signed_field_names": "total_amount,transaction_uuid,product_code",
    }
    msg = ",".join(f"{k}={fields[k]}" for k in fields["signed_field_names"].split(","))
    fields["signature"] = esewa_signature(msg)
    return fields


def esewa_decode_response(data_b64):
    """Decode + verify the base64 JSON eSewa sends to success_url. Returns dict or None."""
    try:
        data = json.loads(base64.b64decode(data_b64).decode())
    except Exception:
        return None
    names = data.get("signed_field_names", "")
    msg = ",".join(f"{k}={data.get(k, '')}" for k in names.split(","))
    if not hmac.compare_digest(esewa_signature(msg), data.get("signature", "")):
        return None
    return data


# ---------------- Khalti ----------------
def _khalti_post(endpoint, payload):
    req = urllib.request.Request(
        settings.KHALTI_API_URL + endpoint,
        data=json.dumps(payload).encode(),
        headers={"Authorization": f"Key {settings.KHALTI_SECRET_KEY}", "Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=15) as r:
        return json.loads(r.read().decode())


def khalti_initiate(online, return_url, website_url, member):
    return _khalti_post("epayment/initiate/", {
        "return_url": return_url,
        "website_url": website_url,
        "amount": int(online.amount * 100),  # paisa
        "purchase_order_id": online.uuid,
        "purchase_order_name": f"Membership {online.subscription.plan.name}",
        "customer_info": {"name": member.full_name, "phone": member.phone, "email": member.email or ""},
    })


def khalti_lookup(pidx):
    return _khalti_post("epayment/lookup/", {"pidx": pidx})
