"""Nepal-specific helpers: BS dates, NPR formatting, amount in words, fiscal year."""
import datetime
from decimal import Decimal

import nepali_datetime

NEPALI_DIGITS = str.maketrans("0123456789", "०१२३४५६७८९")
BS_MONTHS = [
    "Baisakh", "Jestha", "Ashadh", "Shrawan", "Bhadra", "Ashwin",
    "Kartik", "Mangsir", "Poush", "Magh", "Falgun", "Chaitra",
]


def to_bs(d):
    if d is None:
        return None
    if isinstance(d, datetime.datetime):
        d = d.date()
    try:
        return nepali_datetime.date.from_datetime_date(d)
    except Exception:  # out of supported range
        return None


def bs_str(d):
    bs = to_bs(d)
    return bs.strftime("%Y-%m-%d") if bs else ""


def bs_to_ad(year, month, day):
    return nepali_datetime.date(year, month, day).to_datetime_date()


def bs_month_range(year, month):
    """Return (start_ad, end_ad) for a BS month."""
    start = nepali_datetime.date(year, month, 1)
    if month == 12:
        nxt = nepali_datetime.date(year + 1, 1, 1)
    else:
        nxt = nepali_datetime.date(year, month + 1, 1)
    return start.to_datetime_date(), nxt.to_datetime_date() - datetime.timedelta(days=1)


def fiscal_year(d=None):
    """Nepal FY runs Shrawan 1 -> Ashadh end. Returns (label, start_ad, end_ad)."""
    d = d or datetime.date.today()
    bs = to_bs(d)
    start_year = bs.year if bs.month >= 4 else bs.year - 1
    start = nepali_datetime.date(start_year, 4, 1).to_datetime_date()
    end = nepali_datetime.date(start_year + 1, 4, 1).to_datetime_date() - datetime.timedelta(days=1)
    return f"{start_year}/{str(start_year + 1)[-2:]}", start, end


def nepali_digits(value):
    return str(value).translate(NEPALI_DIGITS)


def npr(value, symbol="Rs.", decimals=False):
    """Format with Nepali/Indian grouping: 150000 -> Rs. 1,50,000"""
    try:
        value = Decimal(value or 0)
    except Exception:
        return value
    negative = value < 0
    value = abs(value)
    whole = int(value)
    frac = value - whole
    s = str(whole)
    if len(s) > 3:
        head, tail = s[:-3], s[-3:]
        groups = []
        while len(head) > 2:
            groups.insert(0, head[-2:])
            head = head[:-2]
        if head:
            groups.insert(0, head)
        s = ",".join(groups) + "," + tail
    if decimals or frac:
        s += f"{frac:.2f}"[1:]
    return f"{'-' if negative else ''}{symbol} {s}".strip()


_ONES = ["", "One", "Two", "Three", "Four", "Five", "Six", "Seven", "Eight", "Nine", "Ten",
         "Eleven", "Twelve", "Thirteen", "Fourteen", "Fifteen", "Sixteen", "Seventeen",
         "Eighteen", "Nineteen"]
_TENS = ["", "", "Twenty", "Thirty", "Forty", "Fifty", "Sixty", "Seventy", "Eighty", "Ninety"]


def _two(n):
    if n < 20:
        return _ONES[n]
    return (_TENS[n // 10] + " " + _ONES[n % 10]).strip()


def _three(n):
    h, r = divmod(n, 100)
    parts = []
    if h:
        parts.append(_ONES[h] + " Hundred")
    if r:
        parts.append(_two(r))
    return " ".join(parts)


def amount_in_words(amount):
    """English words using the Nepali system (lakh, crore)."""
    amount = Decimal(amount or 0).quantize(Decimal("0.01"))
    rupees = int(amount)
    paisa = int((amount - rupees) * 100)
    if rupees == 0:
        words = "Zero"
    else:
        parts = []
        crore, rupees_r = divmod(rupees, 10_000_000)
        lakh, rupees_r = divmod(rupees_r, 100_000)
        thousand, rest = divmod(rupees_r, 1000)
        if crore:
            parts.append(amount_in_words_int(crore) + " Crore")
        if lakh:
            parts.append(_two(lakh) + " Lakh")
        if thousand:
            parts.append(_two(thousand) + " Thousand")
        if rest:
            parts.append(_three(rest))
        words = " ".join(parts)
    result = f"Rupees {words}"
    if paisa:
        result += f" and {_two(paisa)} Paisa"
    return result + " Only"


def amount_in_words_int(n):
    return amount_in_words(n).replace("Rupees ", "").replace(" Only", "")


_NE_ONES = ["शून्य", "एक", "दुई", "तीन", "चार", "पाँच", "छ", "सात", "आठ", "नौ"]


def amount_in_words_nepali(amount):
    """Short Nepali form: digit-based with units (e.g. १ लाख ५० हजार)."""
    rupees = int(Decimal(amount or 0))
    crore, r = divmod(rupees, 10_000_000)
    lakh, r = divmod(r, 100_000)
    thousand, r = divmod(r, 1000)
    hundred, r = divmod(r, 100)
    parts = []
    for val, unit in ((crore, "करोड"), (lakh, "लाख"), (thousand, "हजार"), (hundred, "सय")):
        if val:
            parts.append(f"{nepali_digits(val)} {unit}")
    if r or not parts:
        parts.append(nepali_digits(r))
    return "रु. " + " ".join(parts) + " मात्र"
