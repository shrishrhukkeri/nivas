"""Thermal comfort. PMV (ISO 7730) for rooms with AC, IMAC for rooms without."""
import math


def heat_index(t: float, rh: float) -> float:
    """US NWS heat index in Celsius. Below 27 C it is just the air temperature."""
    if t < 27 or rh < 40:
        return t
    f = t * 9 / 5 + 32
    hi = (-42.379 + 2.04901523 * f + 10.14333127 * rh - .22475541 * f * rh - .00683783 * f * f
          - .05481717 * rh * rh + .00122874 * f * f * rh + .00085282 * f * rh * rh - .00000199 * f * f * rh * rh)
    return max(t, (hi - 32) * 5 / 9)


def pmv(ta: float, rh: float, vel: float = 0.1, met: float = 1.1, clo: float = 0.5, tr: float | None = None) -> float:
    """Predicted mean vote, ISO 7730 Annex D."""
    tr = ta if tr is None else tr
    pa = rh * 10 * math.exp(16.6536 - 4030.183 / (ta + 235))
    icl, m = 0.155 * clo, met * 58.15
    fcl = 1 + 1.29 * icl if icl <= 0.078 else 1.05 + 0.645 * icl
    hcf = 12.1 * math.sqrt(vel)
    taa, tra = ta + 273, tr + 273
    p1 = icl * fcl
    p2, p3, p4 = p1 * 3.96, p1 * 100, p1 * taa
    p5 = 308.7 - 0.028 * m + p2 * (tra / 100) ** 4
    xn = (taa + (35.5 - ta) / (3.5 * (6.45 * icl + 0.1))) / 100
    xf, hc = xn * 2, hcf
    for _ in range(150):
        if abs(xn - xf) <= 0.00015:
            break
        xf = (xf + xn) / 2
        hc = max(hcf, 2.38 * abs(100 * xf - taa) ** 0.25)
        xn = (p5 + p4 * hc - p2 * xf ** 4) / (100 + p3 * hc)
    tcl = 100 * xn - 273
    hl = (3.05 * 0.001 * (5733 - 6.99 * m - pa) + max(0, 0.42 * (m - 58.15))
          + 1.7e-5 * m * (5867 - pa) + 0.0014 * m * (34 - ta)
          + 3.96 * fcl * (xn ** 4 - (tra / 100) ** 4) + fcl * hc * (tcl - ta))
    return (0.303 * math.exp(-0.036 * m) + 0.028) * (m - hl)


def assess(t: float, rh: float, *, ac: bool, fan: bool, outdoor_mean: float, offset: float = 0.0) -> dict:
    """Comfort on one scale: -3 cold .. 0 comfortable .. +3 hot, plus a 0-100 score."""
    if ac:
        vote = pmv(t, rh, vel=0.35 if fan else 0.1)
        model = "PMV"
    else:
        # IMAC, naturally ventilated: neutral = 0.54 * outdoor mean + 12.83, 90% band is +/- 2.38 C.
        neutral = 0.54 * outdoor_mean + 12.83 + (1.8 if fan else 0.0)
        humid = 0.05 * max(0, rh - 65)
        vote = (t + humid - neutral) / 2.38 * 0.5
        model = "IMAC"
    vote = max(-3.0, min(3.0, vote + offset))
    ppd = 100 - 95 * math.exp(-0.03353 * vote ** 4 - 0.2179 * vote ** 2)
    label = ("cold" if vote < -1.5 else "cool" if vote < -0.5 else "comfortable" if vote <= 0.5
             else "warm" if vote <= 1.5 else "hot")
    return {"vote": round(vote, 2), "score": round(105 - ppd), "label": label, "model": model,
            "feels": round(heat_index(t, rh), 1)}
