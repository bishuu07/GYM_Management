"""Generates the small Lottie animations used in the UI (static/lottie/*.json).

Hand-authored with code so they're tiny, license-free and work offline.
"""
import json
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand

GREEN = [0.133, 0.773, 0.369, 1]
ORANGE = [1, 0.235, 0, 1]
CYAN = [0, 0.898, 1, 1]
GREY = [0.6, 0.63, 0.65, 1]


def static(v):
    return {"a": 0, "k": v}


def anim(keys):
    """keys: [(frame, value_list), ...] with ease in/out."""
    out = []
    for i, (t, v) in enumerate(keys):
        k = {"t": t, "s": v}
        if i < len(keys) - 1:
            n = len(v)
            k["i"] = {"x": [0.4] * n, "y": [1] * n}
            k["o"] = {"x": [0.6] * n, "y": [0] * n}
        out.append(k)
    return {"a": 1, "k": out}


def transform(p=(0, 0), s=(100, 100), r=0, o=100):
    return {"ty": "tr", "p": static(list(p)), "a": static([0, 0]), "s": static(list(s)), "r": static(r),
            "o": static(o), "sk": static(0), "sa": static(0)}


def layer(ind, name, shapes, ks, op=120):
    return {"ddd": 0, "ind": ind, "ty": 4, "nm": name, "sr": 1, "ks": ks, "ao": 0, "shapes": shapes,
            "ip": 0, "op": op, "st": 0, "bm": 0}


def ks(p=(100, 100), s=None, r=None, o=None):
    return {"o": o or static(100), "r": r or static(0), "p": static([p[0], p[1], 0]) if isinstance(p, tuple) else p,
            "a": static([0, 0, 0]), "s": s or static([100, 100, 100])}


def doc(name, layers, op=120, w=200, h=200):
    return {"v": "5.7.4", "fr": 60, "ip": 0, "op": op, "w": w, "h": h, "nm": name, "ddd": 0, "assets": [],
            "layers": layers}


def success():
    circle = {"ty": "gr", "nm": "circle", "it": [
        {"ty": "el", "p": static([0, 0]), "s": static([150, 150]), "nm": "e"},
        {"ty": "tm", "s": static(0), "e": anim([(0, [0]), (28, [100])]), "o": static(0), "m": 1, "nm": "trim"},
        {"ty": "st", "c": static(GREEN), "o": static(100), "w": static(9), "lc": 2, "lj": 2, "nm": "stroke"},
        transform()]}
    tick = {"ty": "gr", "nm": "tick", "it": [
        {"ty": "sh", "nm": "path", "ks": static({"i": [[0, 0]] * 3, "o": [[0, 0]] * 3,
                                                  "v": [[-34, 2], [-10, 26], [38, -24]], "c": False})},
        {"ty": "tm", "s": static(0), "e": anim([(24, [0]), (46, [100])]), "o": static(0), "m": 1, "nm": "trim"},
        {"ty": "st", "c": static(GREEN), "o": static(100), "w": static(12), "lc": 2, "lj": 2, "nm": "stroke"},
        transform()]}
    pop = anim([(0, [70, 70, 100]), (30, [108, 108, 100]), (44, [100, 100, 100])])
    return doc("success", [layer(1, "tick", [tick], ks(s=pop), 90), layer(2, "ring", [circle], ks(s=pop), 90)], 90)


def _dumbbell(color):
    def rect(x, w, h):
        return [{"ty": "rc", "p": static([x, 0]), "s": static([w, h]), "r": static(6), "nm": "r"}]

    return {"ty": "gr", "nm": "dumbbell", "it": (
        rect(0, 110, 12) + rect(-52, 16, 62) + rect(52, 16, 62) + rect(-70, 12, 44) + rect(70, 12, 44)
        + [{"ty": "fl", "c": static(color), "o": static(100), "r": 1, "nm": "fill"}, transform()])}


def dumbbell():
    rot = anim([(0, [-14]), (30, [14]), (60, [-14])])
    pos = {"a": 1, "k": [
        {"t": 0, "s": [100, 112, 0], "i": {"x": 0.4, "y": 1}, "o": {"x": 0.6, "y": 0}},
        {"t": 30, "s": [100, 88, 0], "i": {"x": 0.4, "y": 1}, "o": {"x": 0.6, "y": 0}},
        {"t": 60, "s": [100, 112, 0]}]}
    return doc("dumbbell", [layer(1, "db", [_dumbbell(ORANGE)], ks(p=pos, r=rot), 60)], 60)


def empty():
    pos = {"a": 1, "k": [
        {"t": 0, "s": [100, 92, 0], "i": {"x": 0.4, "y": 1}, "o": {"x": 0.6, "y": 0}},
        {"t": 45, "s": [100, 80, 0], "i": {"x": 0.4, "y": 1}, "o": {"x": 0.6, "y": 0}},
        {"t": 90, "s": [100, 92, 0]}]}
    shadow_scale = anim([(0, [100, 100, 100]), (45, [70, 70, 100]), (90, [100, 100, 100])])
    shadow = {"ty": "gr", "nm": "shadow", "it": [
        {"ty": "el", "p": static([0, 0]), "s": static([110, 14]), "nm": "e"},
        {"ty": "fl", "c": static(GREY), "o": static(30), "r": 1, "nm": "f"}, transform()]}
    return doc("empty", [
        layer(1, "db", [_dumbbell(CYAN)], ks(p=pos, s=static([70, 70, 100]), o=static(80)), 90),
        layer(2, "shadow", [shadow], ks(p=(100, 150), s=shadow_scale), 90)], 90)


class Command(BaseCommand):
    help = "Write static/lottie/{success,dumbbell,empty}.json"

    def handle(self, *args, **options):
        out = Path(settings.BASE_DIR) / "static" / "lottie"
        out.mkdir(parents=True, exist_ok=True)
        for name, fn in (("success", success), ("dumbbell", dumbbell), ("empty", empty)):
            (out / f"{name}.json").write_text(json.dumps(fn(), separators=(",", ":")), encoding="utf-8")
        self.stdout.write(self.style.SUCCESS(f"Lottie files written to {out}"))
