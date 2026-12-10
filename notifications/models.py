from django.db import models


class MessageTemplate(models.Model):
    KEYS = [
        ("welcome", "Welcome on joining"),
        ("expiry_7", "Expiry reminder - 7 days"),
        ("expiry_3", "Expiry reminder - 3 days"),
        ("expiry_0", "Expiry reminder - today"),
        ("payment", "Payment received"),
        ("birthday", "Birthday wish"),
        ("absent", "Absent 7+ days"),
        ("festival", "Festival greeting"),
        ("due", "Due reminder"),
        ("class_booked", "Class booking confirmed"),
        ("waitlist_promoted", "Moved from waitlist to class"),
        ("challenge", "Challenge announcement"),
    ]
    key = models.CharField(max_length=20, choices=KEYS, unique=True)
    text = models.TextField(help_text="Placeholders: {name} {gym} {expiry} {amount} {days} {member_id}")
    send_sms = models.BooleanField(default=True)
    send_email = models.BooleanField(default=True)
    send_whatsapp = models.BooleanField(default=False, help_text="Needs WhatsApp Cloud API keys in .env")
    is_active = models.BooleanField(default=True)

    def __str__(self):
        return self.get_key_display()

    DEFAULTS = {
        "welcome": "Namaste {name}! Welcome to {gym}. Your member ID is {member_id}. Let's get stronger together!",
        "expiry_7": "Hi {name}, your {gym} membership expires on {expiry} (7 days left). Renew early to keep training!",
        "expiry_3": "Hi {name}, only 3 days left on your {gym} membership (expires {expiry}). Please renew.",
        "expiry_0": "Hi {name}, your {gym} membership expires today. Renew now to avoid interruption.",
        "payment": "Dear {name}, we received {amount} at {gym}. Thank you!",
        "birthday": "Happy Birthday {name}! Wishing you a strong & healthy year ahead. - {gym}",
        "absent": "Hi {name}, we miss you at {gym}! It's been {days} days. Come back and crush it!",
        "festival": "{gym} wishes you and your family a very happy {festival}!",
        "due": "Dear {name}, you have a due of {amount} at {gym}. Please clear it at the reception.",
        "class_booked": "Hi {name}, your {class_name} class on {date} at {gym} is booked. See you there!",
        "waitlist_promoted": "Good news {name}! A spot opened up - you're now booked for {class_name} on {date}.",
        "challenge": "{name}, a new challenge has started at {gym}: {challenge}. Join from your member portal!",
    }

    @classmethod
    def get_text(cls, key):
        obj = cls.objects.filter(key=key, is_active=True).first()
        if obj:
            return obj
        if not cls.objects.filter(key=key).exists():
            return cls.objects.create(key=key, text=cls.DEFAULTS[key])
        return None


class Notification(models.Model):
    """In-app notification for staff (bell icon)."""

    LEVELS = [("info", "Info"), ("warning", "Warning"), ("success", "Success"), ("danger", "Danger")]
    title = models.CharField(max_length=120)
    message = models.TextField(blank=True)
    level = models.CharField(max_length=10, choices=LEVELS, default="info")
    link = models.CharField(max_length=200, blank=True)
    is_read = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]


class MessageLog(models.Model):
    member = models.ForeignKey("members.Member", null=True, on_delete=models.SET_NULL)
    channel = models.CharField(max_length=10)  # sms / email
    key = models.CharField(max_length=20, blank=True)
    to = models.CharField(max_length=120)
    text = models.TextField()
    status = models.CharField(max_length=20, default="sent")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]


class Festival(models.Model):
    """Festival calendar: greeting goes out automatically on the day (run_daily); optional offer coupon."""
    name = models.CharField(max_length=60)
    date = models.DateField(help_text="AD date (use the BS button to pick from the Nepali calendar)")
    greeting = models.TextField(blank=True, help_text="Leave empty to use the Festival greeting template. "
                                                      "Placeholders: {name} {gym} {festival}")
    send_greeting = models.BooleanField(default=True)
    offer_percent = models.PositiveSmallIntegerField(default=0, help_text="Create a coupon with this % off (0 = none)")
    offer_days = models.PositiveSmallIntegerField(default=10, help_text="How long the festival offer is valid")
    sent = models.BooleanField(default=False, editable=False)

    class Meta:
        ordering = ["date"]

    def __str__(self):
        return f"{self.name} {self.date}"
