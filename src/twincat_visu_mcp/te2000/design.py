"""Design check: house rules for readable, touch-friendly pages, as a lint with three profiles.

This is NOT a standards-compliance check. The thresholds are house rules. Where a number comes from a
published rule it is named below; everything else is a judgement that can be changed in
<data dir>/te2000.design.user.json.

Profiles
  strict     plain, calm operator screens: large targets, high contrast, no decoration, alarm colours kept
             for alarms ("high performance HMI" style)
  balanced   default: modern but disciplined
  showcase   demo / marketing screens: decoration allowed, only the hard readability limits remain

Rules
  TOUCH     an operable control is smaller than the minimum target size (one line per control type and size
            on a page, with the number of controls; hidden and disabled controls are not counted)
  FONT      text is set smaller than the minimum size
  CONTRAST  text colour against the background behind it is below the minimum contrast ratio. "Behind it" is
            the control's own background, then every control drawn earlier whose box contains the text's box (a
            card built from a rectangle or container lying under the text), then the ancestors
            (ratio as defined by WCAG 2.x; 4.5 / 3.0 for large text is its AA level, 7.0 / 4.5 its AAA level)
  BOUNDS    a control reaches beyond its parent
  OVERLAP   two operable controls with the same parent overlap
  RESERVED  alarm red / warning amber used as a fixed colour (colours set by a trigger are state colours and fine)
  DECOR     gradients and box shadows (strict: none; balanced: gradients and heavy shadows noted)
  PALETTE   more distinct strong colours on one page than the profile allows
  TYPE      more distinct font sizes on one page than the profile allows

What cannot be checked from the file is counted in "coverage" and never guessed: sizes given in %, by
anchors or by a grid cell without a known page size, colours that come from the theme, bound values.

Version history
  1.0  2026-12-05  First version.
  1.1  2026-12-06  Adversarial review 2026-12-06, batch 2: user overrides are validated (Y-F4).
  1.2  2026-12-06  Adversarial review 2026-12-06, batch 3 (precision before coverage):
                   - OVERLAP skipped every control that had a visibility attribute, also "Visible" (the Designer
                     writes it 367 times in the pages studied). Now only Collapsed / Hidden are skipped; a bound
                     visibility counts as visible (C-F5).
                   - CONTRAST read only the backgrounds of ancestors. A card is usually a rectangle or container
                     that lies UNDER the text as a sibling: its fill is now the background. Where such a layer
                     has no fixed colour the case is counted as unknown, not guessed (C-F4).
                   - TOUCH gave one line per control: 3,191 lines on the 2,467 public pages, 1,215 of them the
                     same "TcHmiCheckbox 100 x 26". Now one line per type and size on a page. Controls that are
                     hidden or disabled by a fixed value are not operable and not counted (Y consensus 4).
  1.3  2026-12-06  Coverage counts the texts whose colour is not fixed in the page (from the theme, a class or a
                   binding): "contrast_unknown_text". Before, such a text was in no count at all; the second
                   end-to-end test read "contrast on 6 texts, 0 more have a theme-defined background" for two
                   pages with eight texts (the two buttons take their colours from house theme classes).
"""

from __future__ import annotations

import colorsys
import copy
import math
import re
from pathlib import Path
from typing import Any, Optional

from ..common.fsio import read_json
from ..config import data_dir
from .lint import Finding
from .page import Control, Page, parse_file
from .schema import BINDING

PROFILES: dict[str, dict[str, Any]] = {
    "strict": {"touch_min_px": 48, "touch_min_mm": 12.0, "font_min_px": 14, "contrast_min": 7.0, "contrast_min_large": 4.5,
               "bounds": "WARN", "overlap": "WARN", "reserved": "WARN", "gradient": "WARN", "shadow": "WARN",
               "shadow_max_blur_px": 0, "shadow_max_layers": 0, "max_strong_colours": 4, "max_font_sizes": 4},
    "balanced": {"touch_min_px": 40, "touch_min_mm": 10.0, "font_min_px": 12, "contrast_min": 4.5, "contrast_min_large": 3.0,
                 "bounds": "WARN", "overlap": "WARN", "reserved": "INFO", "gradient": "INFO", "shadow": "INFO",
                 "shadow_max_blur_px": 24, "shadow_max_layers": 2, "max_strong_colours": 6, "max_font_sizes": 6},
    "showcase": {"touch_min_px": 32, "touch_min_mm": 8.0, "font_min_px": 10, "contrast_min": 3.0, "contrast_min_large": 3.0,
                 "bounds": "WARN", "overlap": "INFO", "reserved": None, "gradient": None, "shadow": None,
                 "shadow_max_blur_px": 0, "shadow_max_layers": 0, "max_strong_colours": 0, "max_font_sizes": 0},
}
# Colours kept for abnormal states, as hue ranges in degrees (red wraps around 0).
RESERVED_HUES = {"alarm red": ((345, 360), (0, 15)), "warning amber": ((30, 55),)}
LARGE_TEXT_PX = 24.0          # WCAG: 18 pt regular
LARGE_BOLD_PX = 18.66         # WCAG: 14 pt bold

# Controls an operator presses or types into. They paint their own themed background.
OPERABLE = {"TcHmiButton", "TcHmiToggleButton", "TcHmiStateButton", "TcHmiCheckbox", "TcHmiRadioButton", "TcHmiToggleSwitch",
            "TcHmiCombobox", "TcHmiTextbox", "TcHmiInput", "TcHmiNumericInput", "TcHmiSpinboxInput", "TcHmiPasswordInput",
            "TcHmiDateTimeInput", "TcHmiTimespanInput", "TcHmiLocalizationSelect", "TcHmiThemeSelect", "TcHmiRecipeSelect",
            "TcHmiMultiselectCombobox"}
POINTER_EVENTS = (".onpressed", ".onclick", ".onmouseclick", ".onmousedown", ".onmouseup", ".ontouchstart", ".ontouchend",
                  ".onstatepressed", ".onstatereleased", ".ontoggle")
GRIDS = {"TcHmiGrid"}
FILL = "data-tchmi-fill-color"
# Controls that paint nothing of their own when no background colour is set (Base theme): a text on top of one
# of these still shows what lies further below. Every other control without a fixed colour is themed or an
# image: the background under the text is then unknown.
# The shapes are in the list because their own style sheet says so: "fill: transparent" in Style.css of
# TcHmiRectangle, TcHmiEllipse and TcHmiPolygon (Controls 14.4.64).
SEE_THROUGH = {"TcHmiContainer", "TcHmiGrid", "TcHmiRegion", "TcHmiTextblock", "TcHmiUserControlHost", "TcHmiContent", "TcHmiView",
               "TcHmiUserControl", "TcHmiPartial", "TcHmiRectangle", "TcHmiEllipse", "TcHmiPolygon"}
TEXT_COLOR = "data-tchmi-text-color"
BACKGROUND = "data-tchmi-background-color"
COLOR_TARGETS = ("data-tchmi-background-color", "data-tchmi-fill-color", "data-tchmi-border-color", "data-tchmi-text-color",
                 "data-tchmi-stroke-color")
NAMED = {"black": (0, 0, 0), "white": (255, 255, 255), "red": (255, 0, 0), "green": (0, 128, 0), "lime": (0, 255, 0),
         "blue": (0, 0, 255), "yellow": (255, 255, 0), "orange": (255, 165, 0), "gray": (128, 128, 128), "grey": (128, 128, 128),
         "silver": (192, 192, 192), "navy": (0, 0, 128), "maroon": (128, 0, 0), "purple": (128, 0, 128), "teal": (0, 128, 128),
         "aqua": (0, 255, 255), "cyan": (0, 255, 255), "fuchsia": (255, 0, 255), "magenta": (255, 0, 255), "olive": (128, 128, 0)}
_FUNC = re.compile(r"^(rgba?|hsla?)\(\s*([^)]*)\)$", re.I)

RGBA = tuple[float, float, float, float]


def load_profile(name: str) -> dict[str, Any]:
    """Built-in profile merged with the user's overrides ({"balanced": {"touch_min_px": 44}, ...})."""
    if name not in PROFILES:
        raise ValueError(f"Unknown profile '{name}'. Available: {', '.join(PROFILES)}.")
    prof = copy.deepcopy(PROFILES[name])
    path = data_dir() / "te2000.design.user.json"
    over = read_json(path, {})
    if isinstance(over, dict) and isinstance(over.get(name), dict):
        # A wrong value must not switch a rule off without a trace (review Y-F4: "warn" in lower case gave
        # findings a level nothing counted or showed; "48px" crashed the tool).
        for k, v in over[name].items():
            if k not in prof:
                raise ValueError(f"{path}: '{k}' is not a setting of profile '{name}' (settings: {', '.join(sorted(prof))})")
            if isinstance(PROFILES[name][k], str) or PROFILES[name][k] is None:
                if v not in ("WARN", "INFO", None):
                    raise ValueError(f"{path}: {name}.{k} must be \"WARN\", \"INFO\" or null (rule off), not {v!r}")
            elif isinstance(v, bool) or not isinstance(v, (int, float)) or v < 0:
                raise ValueError(f"{path}: {name}.{k} must be a number of 0 or more, not {v!r}")
            prof[k] = v
        prof["_overrides"] = sorted(over[name])
    return prof


# ---------------------------------------------------------------------------------------------- colours

def parse_color(text: Any) -> Optional[RGBA]:
    """CSS colour text -> (r, g, b, a) with r, g, b in 0..255 and a in 0..1. None when it is not a fixed
    colour this function knows (binding expression, theme variable, unknown keyword)."""
    if not isinstance(text, str):
        return None
    s = text.strip().lower()
    if not s or "%" in s and BINDING.search(text):
        return None
    if s == "transparent":
        return (0.0, 0.0, 0.0, 0.0)
    if s in NAMED:
        r, g, b = NAMED[s]
        return (float(r), float(g), float(b), 1.0)
    if s.startswith("#"):
        h = s[1:]
        if not re.fullmatch(r"[0-9a-f]+", h) or len(h) not in (3, 4, 6, 8):
            return None
        if len(h) in (3, 4):
            h = "".join(ch * 2 for ch in h)
        vals = [int(h[i:i + 2], 16) for i in range(0, len(h), 2)]
        return (float(vals[0]), float(vals[1]), float(vals[2]), vals[3] / 255.0 if len(vals) == 4 else 1.0)
    m = _FUNC.match(s)
    if not m:
        return None
    parts = [p for p in re.split(r"[\s,/]+", m.group(2).strip()) if p]
    if len(parts) not in (3, 4):
        return None
    try:
        def num(p: str, scale: float = 1.0) -> float:
            return float(p[:-1]) / 100.0 * scale if p.endswith("%") else float(p)
        a = min(1.0, max(0.0, num(parts[3]))) if len(parts) == 4 else 1.0
        if m.group(1).startswith("rgb"):
            r, g, b = (min(255.0, max(0.0, num(p, 255.0))) for p in parts[:3])
            return (r, g, b, a)
        hue = float(parts[0].replace("deg", "")) % 360.0
        sat, lig = (min(1.0, max(0.0, float(p.rstrip("%")) / 100.0)) for p in parts[1:3])
        r, g, b = colorsys.hls_to_rgb(hue / 360.0, lig, sat)
        return (r * 255.0, g * 255.0, b * 255.0, a)
    except ValueError:
        return None


def luminance(c: RGBA) -> float:
    """Relative luminance as defined by WCAG 2.x."""
    def lin(v: float) -> float:
        v /= 255.0
        return v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4
    return 0.2126 * lin(c[0]) + 0.7152 * lin(c[1]) + 0.0722 * lin(c[2])


def contrast(a: RGBA, b: RGBA) -> float:
    """Contrast ratio of two opaque colours, 1.0 .. 21.0 (WCAG 2.x)."""
    la, lb = luminance(a), luminance(b)
    hi, lo = max(la, lb), min(la, lb)
    return (hi + 0.05) / (lo + 0.05)


def over(top: RGBA, bottom: RGBA) -> RGBA:
    """`top` (with its alpha) painted over an opaque `bottom`."""
    a = top[3]
    return (top[0] * a + bottom[0] * (1 - a), top[1] * a + bottom[1] * (1 - a), top[2] * a + bottom[2] * (1 - a), 1.0)


def hue_sat(c: RGBA) -> tuple[float, float, float]:
    """(hue in degrees, saturation 0..1, value 0..1)."""
    h, s, v = colorsys.rgb_to_hsv(c[0] / 255.0, c[1] / 255.0, c[2] / 255.0)
    return h * 360.0, s, v


def reserved_name(c: RGBA) -> Optional[str]:
    h, s, v = hue_sat(c)
    if s < 0.55 or v < 0.5 or c[3] < 0.5:
        return None
    for name, ranges in RESERVED_HUES.items():
        if any(lo <= h <= hi for lo, hi in ranges):
            return name
    return None


def _colours_of(value: Any) -> list[RGBA]:
    """Fixed colours of a Color value: one for a solid colour, the stop colours of a gradient."""
    if not isinstance(value, dict):
        return []
    if "color" in value:
        c = parse_color(value.get("color"))
        return [c] if c else []
    out = []
    for sp in value.get("stopPoints") or []:
        c = parse_color(sp.get("color")) if isinstance(sp, dict) else None
        if c is None:
            return []
        out.append(c)
    return out


def _script_value(c: Control, target: str) -> Any:
    s = c.script(target)
    return s.value if s is not None and s.valid else None


# --------------------------------------------------------------------------------------------- geometry

def _len(c: Control, name: str, parent: Optional[float]) -> Optional[float]:
    """Length attribute in px. None when unset, bound, or in a unit that needs an unknown parent size."""
    v = c.attrs.get(f"data-tchmi-{name}")
    if v is None or v == "" or BINDING.search(v):
        return None
    try:
        n = float(v)
    except ValueError:
        return None
    unit = (c.attrs.get(f"data-tchmi-{name}-unit") or "px").strip().lower()
    if unit == "px":
        return n
    if unit == "%" and parent is not None:
        return n / 100.0 * parent
    return None


def _axis(c: Control, start: str, size: str, end: str, parent: Optional[float]) -> tuple[Optional[float], Optional[float]]:
    a, s, b = _len(c, start, parent), _len(c, size, parent), _len(c, end, parent)
    if s is None and a is not None and b is not None and parent is not None:
        s = parent - a - b
    if a is None and b is not None and s is not None and parent is not None:
        a = parent - b - s
    return a, s


def layout(page: Page, page_size: Optional[tuple[float, float]] = None) -> dict[int, dict[str, Any]]:
    """id(control) -> {"x","y","w","h" (px relative to the parent, None when unknown), "in_grid"}."""
    out: dict[int, dict[str, Any]] = {}

    def go(c: Control, pw: Optional[float], ph: Optional[float], in_grid: bool) -> None:
        x, w = _axis(c, "left", "width", "right", pw)
        y, h = _axis(c, "top", "height", "bottom", ph)
        if c.parent is None and page_size:
            w = w if w is not None else float(page_size[0])
            h = h if h is not None else float(page_size[1])
        out[id(c)] = {"x": x, "y": y, "w": w, "h": h, "in_grid": in_grid}
        grid = c.stype in GRIDS
        for k in c.children:
            go(k, None if grid else w, None if grid else h, grid)

    for root in page.roots:
        if isinstance(root, Control):
            go(root, float(page_size[0]) if page_size else None, float(page_size[1]) if page_size else None, False)
    return out


def _is_operable(c: Control) -> bool:
    if c.stype in OPERABLE:
        return True
    trig = _script_value(c, "data-tchmi-trigger")
    for t in trig if isinstance(trig, list) else []:
        ev = t.get("event") if isinstance(t, dict) else None
        if isinstance(ev, str) and ev.lower().endswith(POINTER_EVENTS) and (ev.startswith("%ctx%owner") or ev.split(".on")[0] == (c.id or "")):
            return True
    return False


def _hidden(c: Control) -> bool:
    """Hidden by a fixed value. A bound visibility counts as visible: the control is shown in some state, and
    that is the state the rules are about."""
    return c.attrs.get("data-tchmi-visibility") in ("Collapsed", "Hidden")


def _hidden_or_inside_hidden(c: Control) -> bool:
    cur: Optional[Control] = c
    while cur is not None:
        if _hidden(cur):
            return True
        cur = cur.parent
    return False


def _disabled(c: Control) -> bool:
    """Disabled by a fixed value on the control or an ancestor (a bound is-enabled counts as enabled)."""
    cur: Optional[Control] = c
    while cur is not None:
        if (cur.attrs.get("data-tchmi-is-enabled") or "").strip().lower() == "false":
            return True
        cur = cur.parent
    return False


def absolute_boxes(page: Page, lay: dict[int, dict[str, Any]]) -> dict[int, Optional[tuple[float, float, float, float]]]:
    """id(control) -> (x, y, w, h) in px from the page's top left corner, or None when any part of the way
    there is unknown (% or anchors without a page size, a grid cell, a bound value)."""
    out: dict[int, Optional[tuple[float, float, float, float]]] = {}
    for c in page.controls():                       # parents come before their children
        g = lay[id(c)]
        if c.parent is None:
            out[id(c)] = (0.0, 0.0, g["w"], g["h"]) if None not in (g["w"], g["h"]) else None
            continue
        p = out.get(id(c.parent))
        if p is None or g["in_grid"] or None in (g["x"], g["y"], g["w"], g["h"]):
            # the page root may have no size of its own: its children still sit at their own left / top
            if c.parent.parent is None and not g["in_grid"] and None not in (g["x"], g["y"], g["w"], g["h"]):
                out[id(c)] = (g["x"], g["y"], g["w"], g["h"])
            else:
                out[id(c)] = None
            continue
        out[id(c)] = (p[0] + g["x"], p[1] + g["y"], g["w"], g["h"])
    return out


def _contains(outer: tuple[float, float, float, float], inner: tuple[float, float, float, float]) -> bool:
    return (outer[0] <= inner[0] + 0.5 and outer[1] <= inner[1] + 0.5
            and outer[0] + outer[2] >= inner[0] + inner[2] - 0.5 and outer[1] + outer[3] >= inner[1] + inner[3] - 0.5)


# ------------------------------------------------------------------------------------------------ check

def check_page(page: Page, profile: dict[str, Any], page_size: Optional[tuple[float, float]] = None,
               px_per_mm: Optional[float] = None) -> dict[str, Any]:
    """Run every rule on one page. Returns {"findings": [Finding], "coverage": {...}}.

    page_size   (width, height) in px of the area the page is shown in; lets sizes in % and by anchors resolve
    px_per_mm   pixel density of the panel; when given, the touch minimum in mm is applied too. It only holds
                when the HMI is shown unscaled (browser zoom 100 %, no viewport scaling)."""
    name = Path(page.path).name
    out: list[Finding] = []
    cov = {"controls": 0, "operable": 0, "not_operable_now": 0, "touch_checked": 0, "touch_unknown_size": 0, "touch_too_small": 0,
           "font_checked": 0, "contrast_checked": 0, "contrast_unknown_background": 0, "contrast_unknown_text": 0, "bounds_checked": 0}

    def add(level: Optional[str], rule: str, c: Optional[Control], msg: str) -> None:
        if level:
            out.append(Finding(level, rule, name, c.line if c else 1, c.label if c else "-", msg))

    if page.root is None:
        return {"findings": out, "coverage": cov}
    lay = layout(page, page_size)
    touch_min = float(profile["touch_min_px"])
    touch_note = f"{touch_min:g} px"
    if px_per_mm and profile.get("touch_min_mm"):
        by_mm = float(profile["touch_min_mm"]) * px_per_mm
        if by_mm > touch_min:
            touch_min, touch_note = by_mm, f"{profile['touch_min_mm']:g} mm = {by_mm:.0f} px on this panel"
    strong: dict[tuple[int, int, int], str] = {}
    font_sizes: set[float] = set()
    order = list(page.controls())                   # document order = the order the controls are painted in
    index = {id(c): i for i, c in enumerate(order)}
    box = absolute_boxes(page, lay)
    small: dict[tuple[str, float, float], list[Control]] = {}       # TOUCH: (type, w, h) -> controls, in document order

    for c in order:
        cov["controls"] += 1
        g = lay[id(c)]
        operable = _is_operable(c)
        # TOUCH (reported after the loop, one line per type and size)
        if operable and (_hidden_or_inside_hidden(c) or _disabled(c)):
            cov["not_operable_now"] += 1            # hidden or disabled by a fixed value: nobody presses it
        elif operable:
            cov["operable"] += 1
            if g["w"] is None or g["h"] is None:
                cov["touch_unknown_size"] += 1
            else:
                cov["touch_checked"] += 1
                if min(g["w"], g["h"]) < touch_min - 0.5:
                    small.setdefault((c.stype, g["w"], g["h"]), []).append(c)
        # BOUNDS
        p = c.parent
        if p is not None and not g["in_grid"]:
            pg_ = lay[id(p)]
            if None not in (g["x"], g["y"], g["w"], g["h"], pg_["w"], pg_["h"]):
                cov["bounds_checked"] += 1
                beyond = max(-g["x"], -g["y"], g["x"] + g["w"] - pg_["w"], g["y"] + g["h"] - pg_["h"])
                if beyond > 0.5:
                    add(profile["bounds"], "BOUNDS", c, f"reaches {beyond:g} px beyond its parent {p.label} "
                                                        f"({pg_['w']:g} x {pg_['h']:g} px)")
        # FONT (+ sizes for TYPE)
        size_px = None
        for k, v in c.attrs.items():
            if not k.endswith("font-size") or BINDING.search(v):
                continue
            try:
                n = float(v)
            except ValueError:
                continue
            unit = (c.attrs.get(k + "-unit") or "px").strip().lower()
            px = {"px": n, "pt": n * 96.0 / 72.0, "em": n * 16.0, "rem": n * 16.0}.get(unit)
            if px is None:
                continue
            cov["font_checked"] += 1
            font_sizes.add(round(px, 1))
            if k == "data-tchmi-text-font-size":
                size_px = px
            if px < float(profile["font_min_px"]) - 0.05:
                add("WARN", "FONT", c, f"{k.replace('data-tchmi-', '')} is {px:g} px; the minimum is {profile['font_min_px']:g} px")
        # colours: RESERVED, DECOR, PALETTE
        for target in COLOR_TARGETS:
            val = _script_value(c, target)
            cols = _colours_of(val)
            if isinstance(val, dict) and "stopPoints" in val:
                add(profile["gradient"], "DECOR", c, f"{target.replace('data-tchmi-', '')} is a gradient")
            for col in cols:
                if col[3] >= 0.5 and hue_sat(col)[1] >= 0.5 and hue_sat(col)[2] >= 0.35:
                    strong.setdefault((round(col[0] / 8), round(col[1] / 8), round(col[2] / 8)), c.label)
                res = reserved_name(col)
                if res and target != "data-tchmi-border-color":
                    add(profile["reserved"], "RESERVED", c, f"{target.replace('data-tchmi-', '')} is a fixed {res}; this profile keeps "
                                                            f"it for abnormal states (set it from a trigger or binding instead)")
        shadows = _script_value(c, "data-tchmi-box-shadow")
        if isinstance(shadows, list) and shadows and profile["shadow"]:
            blur = max([float(s.get("blur") or 0) for s in shadows if isinstance(s, dict) and isinstance(s.get("blur"), (int, float))] + [0.0])
            if len(shadows) > profile["shadow_max_layers"] or blur > profile["shadow_max_blur_px"]:
                add(profile["shadow"], "DECOR", c, f"box shadow with {len(shadows)} layer(s), blur {blur:g} px "
                                                   f"(profile allows {profile['shadow_max_layers']} layer(s), blur {profile['shadow_max_blur_px']} px)")
        # CONTRAST
        fg = _colours_of(_script_value(c, TEXT_COLOR))
        if len(fg) == 1:
            bg = _background(c, operable, _lower_layers(c, order, index, box))
            if bg is None:
                cov["contrast_unknown_background"] += 1
            else:
                cov["contrast_checked"] += 1
                worst = min(contrast(over(fg[0], b), b) for b in bg)
                bold = c.attrs.get("data-tchmi-text-font-weight", "").lower() == "bold"
                large = size_px is not None and (size_px >= LARGE_TEXT_PX or (bold and size_px >= LARGE_BOLD_PX))
                need = float(profile["contrast_min_large"] if large else profile["contrast_min"])
                if worst < need - 0.005:
                    add("WARN", "CONTRAST", c, f"text contrast is {worst:.2f}:1; the minimum is {need:g}:1"
                                               + (" for large text" if large else ""))
        elif c.attrs.get("data-tchmi-text"):
            cov["contrast_unknown_text"] += 1       # a text whose colour comes from the theme, a class or a binding

    # TOUCH: one line per control type and size, so twelve equal checkboxes are one finding, not twelve
    for (stype, w, h), ctrls in small.items():
        cov["touch_too_small"] += len(ctrls)
        if len(ctrls) == 1:
            add("WARN", "TOUCH", ctrls[0], f"{stype} is {w:g} x {h:g} px; the minimum target is {touch_note}")
        else:
            names = ", ".join(k.label for k in ctrls[:6]) + (f" and {len(ctrls) - 6} more" if len(ctrls) > 6 else "")
            add("WARN", "TOUCH", ctrls[0], f"{len(ctrls)} {stype} are {w:g} x {h:g} px; the minimum target is {touch_note} ({names})")

    # OVERLAP: operable siblings
    if profile["overlap"]:
        for parent in page.controls():
            kids = [k for k in parent.children if _is_operable(k) and not _hidden(k) and not lay[id(k)]["in_grid"]
                    and None not in (lay[id(k)]["x"], lay[id(k)]["y"], lay[id(k)]["w"], lay[id(k)]["h"])]
            for i, a in enumerate(kids):
                ga = lay[id(a)]
                for b in kids[i + 1:]:
                    gb = lay[id(b)]
                    ox = min(ga["x"] + ga["w"], gb["x"] + gb["w"]) - max(ga["x"], gb["x"])
                    oy = min(ga["y"] + ga["h"], gb["y"] + gb["h"]) - max(ga["y"], gb["y"])
                    if ox > 0.5 and oy > 0.5:
                        add(profile["overlap"], "OVERLAP", a, f"overlaps {b.label} by {ox:g} x {oy:g} px")
    if profile["max_strong_colours"] and len(strong) > profile["max_strong_colours"]:
        add("INFO", "PALETTE", None, f"{len(strong)} distinct strong colours on this page; the profile aims for at most "
                                     f"{profile['max_strong_colours']} (first used by: {', '.join(list(strong.values())[:8])})")
    if profile["max_font_sizes"] and len(font_sizes) > profile["max_font_sizes"]:
        add("INFO", "TYPE", None, f"{len(font_sizes)} distinct font sizes ({', '.join(f'{x:g}' for x in sorted(font_sizes))} px); "
                                  f"the profile aims for at most {profile['max_font_sizes']}")
    return {"findings": out, "coverage": cov}


def _set_colour(c: Control, target: str) -> Any:
    """What a colour attribute is set to: the value of its JSON block, or the attribute text when it is given
    as text (the Designer writes a binding that way: data-tchmi-fill-color="%s%...%/s%"). None when not set.
    A text is never a fixed colour here, so the caller counts it as unknown instead of as not set."""
    val = _script_value(c, target)
    if val is None and (c.attrs.get(target) or "").strip():
        return c.attrs[target]
    return val


def _lower_layers(c: Control, order: list[Control], index: dict[int, int],
                  box: dict[int, Optional[tuple[float, float, float, float]]]) -> list[tuple[Control, bool]]:
    """What lies under `c`, from the top layer down, as (control, is an ancestor): its ancestors, and every
    control that is painted before `c`, is not an ancestor, is not hidden, and whose box contains the box of
    `c` (a card made from a rectangle, a coloured container next to it). Controls are painted in document
    order, so a later control lies above an earlier one. Without a known box for `c` only the ancestors."""
    ancestors: list[Control] = []
    cur = c.parent
    while cur is not None:
        ancestors.append(cur)
        cur = cur.parent
    out = [(a, True) for a in ancestors]
    own = box.get(id(c))
    if own is not None:
        chain = {id(a) for a in ancestors}
        for k in order[:index[id(c)]]:
            b = box.get(id(k))
            if id(k) not in chain and b is not None and _contains(b, own) and not _hidden_or_inside_hidden(k):
                out.append((k, False))
    return sorted(out, key=lambda item: index[id(item[0])], reverse=True)


def _background(c: Control, operable: bool, lower: Optional[list[tuple[Control, bool]]] = None) -> Optional[list[RGBA]]:
    """Opaque colour(s) behind a control's text: its own background, then the layers under it from the top
    down (`lower`, see _lower_layers; without it the ancestors), with half-transparent layers blended.
    None when it cannot be told from the file: no fixed colour down to the root, an operable control without
    its own background (themed), a layer whose colour is bound, a layer under the text that is themed or an
    image, or one that sets a z-index (its place in the stack is then not the document order).
    A gradient yields each of its stop colours."""
    if lower is None:
        lower = []
        cur = c.parent
        while cur is not None:
            lower.append((cur, True))
            cur = cur.parent
    layers: list[list[RGBA]] = []
    done = False
    for n, (cur, in_chain) in enumerate([(c, True)] + lower):
        # a shape under the text paints its fill over its background; both count, the fill first
        vals = [v for v in ((_set_colour(cur, FILL) if not in_chain else None), _set_colour(cur, BACKGROUND)) if v is not None]
        if not vals and n == 0 and operable:
            return None                      # themed background of the control itself
        if not in_chain:
            if (cur.attrs.get("data-tchmi-zindex") or "").strip():
                return None                  # its place in the stack is not the document order
            if not vals and cur.stype not in SEE_THROUGH:
                return None                  # themed control or image under the text
        for val in vals:
            cols = _colours_of(val)
            if not cols:
                return None                  # a colour is set but is not a fixed colour
            layers.append(cols)
            if all(x[3] >= 0.999 for x in cols):
                done = True
                break
        if done:
            break
    else:
        return None
    result = layers[-1]
    for cols in reversed(layers[:-1]):
        result = [over(t, b) for t in cols for b in result][:16]
    return result


def panel_px_per_mm(width_px: float, height_px: float, diagonal_inch: float) -> float:
    """Pixel density of a panel from its resolution and diagonal."""
    if diagonal_inch <= 0:
        raise ValueError("diagonal_inch must be greater than 0")
    return math.hypot(width_px, height_px) / (diagonal_inch * 25.4)


def check_file(path: Path, profile: dict[str, Any], page_size: Optional[tuple[float, float]] = None,
               px_per_mm: Optional[float] = None) -> dict[str, Any]:
    return check_page(parse_file(path), profile, page_size, px_per_mm)
