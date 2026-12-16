from django import template
from django.utils.translation import get_language

from gymsettings import nepal
from gymsettings.models import GymSettings

register = template.Library()


@register.filter
def money(value):
    gym = GymSettings.load()
    out = nepal.npr(value, gym.currency_symbol)
    return nepal.nepali_digits(out) if get_language() == "ne" else out


@register.filter
def bs(value):
    return nepal.bs_str(value)


@register.filter
def gdate(value):
    """Render a date following the gym's BS/AD preference."""
    if not value:
        return ""
    gym = GymSettings.load()
    ad = value.strftime("%Y-%m-%d")
    bs_val = nepal.bs_str(value)
    if gym.date_mode == "AD":
        out = ad
    elif gym.date_mode == "BS":
        out = f"{bs_val} BS"
    else:
        out = f"{bs_val} BS ({ad})"
    return nepal.nepali_digits(out) if get_language() == "ne" else out


@register.filter
def ne_digits(value):
    return nepal.nepali_digits(value) if get_language() == "ne" else value


@register.filter
def has_role(user, roles):
    return getattr(user, "has_role", lambda *a: False)(*roles.split(","))


@register.simple_tag(takes_context=True)
def active(context, prefix):
    path = context["request"].path_info
    return "active" if path.startswith(prefix) else ""


@register.simple_tag
def asset(key):
    """Local copy of a front-end library if downloaded (offline mode), else the CDN URL."""
    from pathlib import Path

    from django.conf import settings
    from django.templatetags.static import static

    from gymsettings.assets import ASSETS

    cdn, rel = ASSETS[key]
    if settings.OFFLINE_ASSETS and (Path(settings.BASE_DIR) / "static" / "vendor" / rel).exists():
        return static(f"vendor/{rel}")
    return cdn


@register.filter
def split_pairs(value):
    """'a:A,b:B' -> [('a','A'), ('b','B')] for small inline menus."""
    return [tuple(p.split(":", 1)) for p in value.split(",")]


@register.filter
def wa_link(phone, text=""):
    """WhatsApp click-to-chat link for a Nepali number."""
    from urllib.parse import quote

    digits = "".join(c for c in str(phone) if c.isdigit())[-10:]
    return f"https://wa.me/977{digits}?text={quote(text)}"


@register.filter
def viber_link(phone):
    digits = "".join(c for c in str(phone) if c.isdigit())[-10:]
    return f"viber://chat?number=%2B977{digits}"


@register.filter
def percent(value, total):
    try:
        return max(0, min(100, round(float(value) / float(total) * 100)))
    except (TypeError, ZeroDivisionError, ValueError):
        return 0
