"""One rule for every people count shown in public (owner decision, 2026-12-26).

- 0 stays 0 (nobody to re-identify; empty states rely on a real 0).
- 1 to 4 becomes the string "<5".
- 5 or more is rounded to the nearest 5 (7 -> 5, 8 -> 10, 356 -> 355).

Why the rounding: with exact totals, a hidden "<5" could be worked out by subtraction
(total 356 - male 175 - female 178 = 3). Once every figure is a multiple of 5, the
difference no longer pins down the hidden group.

Not for money or karma sums, and not for lists the viewer is already allowed to see by name.
Kept free of imports so app.py, elemental_core and explore_core can all use it.
"""

HIDDEN = "<5"


def public_count(value):
    """The public form of a people count. Anything that is not a plain int passes through."""
    if not isinstance(value, int) or isinstance(value, bool) or value <= 0:
        return value
    if value < 5:
        return HIDDEN
    return 5 * ((value + 2) // 5)


def public_share(part, whole, digits=None):
    """A percentage worked out from the public (rounded) counts, so it cannot give back the
    exact figure. None when either side is hidden or zero."""
    p, w = public_count(part), public_count(whole)
    if not isinstance(p, int) or not isinstance(w, int) or w == 0:
        return None
    share = 100 * p / w
    return round(share, digits) if digits is not None else int(share + 0.5)
