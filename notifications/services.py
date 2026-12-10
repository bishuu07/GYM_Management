"""Send SMS / email to members using editable templates."""
import json
import logging
import urllib.parse
import urllib.request

from django.conf import settings
from django.core.mail import send_mail

from gymsettings.models import GymSettings
from gymsettings.nepal import bs_str, npr

from .models import MessageLog, MessageTemplate, Notification

log = logging.getLogger(__name__)


class _SafeDict(dict):
    def __missing__(self, key):
        return "{" + key + "}"


def render_template(key, member, override_text=None, **extra):
    tpl = MessageTemplate.get_text(key)
    if tpl is None:
        return None, None
    gym = GymSettings.load()
    ctx = _SafeDict(
        name=member.full_name.split()[0],
        gym=gym.name,
        member_id=member.member_id,
        expiry=f"{bs_str(member.expiry_date)} BS" if member.expiry_date else "",
    )
    for k, v in extra.items():
        ctx[k] = npr(v, gym.currency_symbol) if k == "amount" else v
    return tpl, (override_text or tpl.text).format_map(ctx)


def send_sms(phone, text):
    """Sparrow SMS. Without a token we only log (useful for offline gyms)."""
    token = settings.SPARROW_SMS_TOKEN
    if not token:
        log.info("SMS (not sent, no gateway) to %s: %s", phone, text)
        return "logged"
    data = urllib.parse.urlencode({"token": token, "from": settings.SPARROW_SMS_FROM,
                                   "to": phone[-10:], "text": text}).encode()
    try:
        with urllib.request.urlopen("https://api.sparrowsms.com/v2/sms/", data=data, timeout=10) as r:
            body = json.loads(r.read().decode() or "{}")
            return "sent" if body.get("response_code") == 200 else f"failed:{body.get('response')}"
    except Exception as exc:  # network down / load-shedding
        log.warning("SMS failed: %s", exc)
        return "failed"


def send_whatsapp(phone, text):
    """WhatsApp Cloud API (Meta). Needs WHATSAPP_TOKEN + WHATSAPP_PHONE_ID; otherwise only logged.

    Note: Meta only delivers free-form text inside a 24h customer-service window; for cold reminders
    create an approved template in Meta Business Manager.
    """
    if not (settings.WHATSAPP_TOKEN and settings.WHATSAPP_PHONE_ID):
        log.info("WhatsApp (not sent, no API keys) to %s: %s", phone, text)
        return "logged"
    digits = "".join(c for c in phone if c.isdigit())[-10:]
    body = json.dumps({"messaging_product": "whatsapp", "to": f"977{digits}", "type": "text",
                       "text": {"body": text}}).encode()
    req = urllib.request.Request(f"https://graph.facebook.com/v19.0/{settings.WHATSAPP_PHONE_ID}/messages", data=body,
                                 headers={"Authorization": f"Bearer {settings.WHATSAPP_TOKEN}",
                                          "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            return "sent" if r.status in (200, 201) else f"failed:{r.status}"
    except Exception as exc:
        log.warning("WhatsApp failed: %s", exc)
        return "failed"


def notify_member(member, key, override_text=None, **extra):
    tpl, text = render_template(key, member, override_text=override_text, **extra)
    if not text:
        return
    gym = GymSettings.load()
    if tpl.send_sms and gym.feature_sms and member.phone:
        status = send_sms(member.phone, text)
        MessageLog.objects.create(member=member, channel="sms", key=key, to=member.phone, text=text, status=status)
    if tpl.send_whatsapp and gym.feature_whatsapp and member.phone:
        status = send_whatsapp(member.phone, text)
        MessageLog.objects.create(member=member, channel="whatsapp", key=key, to=member.phone, text=text, status=status)
    if tpl.send_email and member.email:
        try:
            send_mail(gym.name, text, settings.DEFAULT_FROM_EMAIL, [member.email], fail_silently=False)
            status = "sent"
        except Exception as exc:
            status = f"failed:{exc}"[:20]
        MessageLog.objects.create(member=member, channel="email", key=key, to=member.email, text=text, status=status)


def staff_alert(title, message="", level="info", link=""):
    return Notification.objects.create(title=title, message=message, level=level, link=link)
