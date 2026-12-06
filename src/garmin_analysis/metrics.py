"""Calcolo delle metriche di efficienza per attività.

Idea di base: confrontare sessioni diverse solo su tratti "stabili" e
confrontabili (pianura, velocità costante, dopo il riscaldamento), così che
le differenze di frequenza cardiaca a parità di passo/velocità riflettano la
forma fisica e non il percorso.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from .fitparse import compute_grade

GRADE_WINDOW_M = {"run": 40.0, "bike": 100.0}

RUN_TYPES = {"running", "track_running", "treadmill_running", "trail_running"}
BIKE_TYPES = {"road_biking", "cycling", "gravel_cycling", "mountain_biking", "indoor_cycling", "virtual_ride"}


def sport_of(type_key: str) -> str | None:
    if type_key in RUN_TYPES:
        return "run"
    if type_key in BIKE_TYPES:
        return "bike"
    return None


@dataclass(frozen=True)
class SteadyParams:
    warmup_s: int
    min_speed: float      # m/s
    max_cv: float         # coeff. di variazione della velocità su 30 s
    max_grade: float      # %
    min_bin_s: int        # secondi minimi in un bin per considerarlo
    bin_speed: float      # ampiezza bin (s/km per la corsa, km/h per la bici)
    bin_hr: int           # ampiezza bin FC (bpm)


PARAMS = {
    "run": SteadyParams(warmup_s=600, min_speed=1.8, max_cv=0.10, max_grade=2.0,
                        min_bin_s=90, bin_speed=15, bin_hr=5),
    "bike": SteadyParams(warmup_s=600, min_speed=4.0, max_cv=0.12, max_grade=1.5,
                         min_bin_s=120, bin_speed=2, bin_hr=5),
}


def steady_mask(df: pd.DataFrame, sport: str, flat_course: bool = False) -> pd.Series:
    p = PARAMS[sport]
    speed = df["speed"]
    roll = speed.rolling(30, center=True, min_periods=20)
    cv = roll.std() / roll.mean()
    m = (
        (df["t"] >= p.warmup_s)
        & speed.gt(p.min_speed)
        & cv.lt(p.max_cv)
        & df.get("hr", pd.Series(np.nan, index=df.index)).between(80, 215)
    )
    if not flat_course:
        m &= df["grade"].abs().le(p.max_grade)
    if sport == "bike" and "cad" in df and df["cad"].notna().mean() > 0.5:
        # escludi i tratti a ruota libera: la FC cala senza pedalare
        m &= df["cad"].rolling(10, center=True, min_periods=5).min().gt(40)
    return m.fillna(False)


def activity_metrics(df: pd.DataFrame, sport: str, flat_course: bool = False) -> tuple[dict, list[dict]]:
    """Ritorna (metriche riassuntive, righe dei bin) per una singola attività."""
    p = PARAMS[sport]
    out: dict = {}
    if df.empty or "hr" not in df or df["hr"].notna().mean() < 0.5 or "speed" not in df:
        return {"steady_s": 0}, []
    df = df.copy()
    df["grade"] = 0.0 if flat_course else compute_grade(df, min_dist=GRADE_WINDOW_M[sport])

    m = steady_mask(df, sport, flat_course)
    s = df[m]
    out["steady_s"] = int(len(s))
    out["temp"] = float(df["temp"].median()) if "temp" in df else np.nan
    if len(s) < 300:
        return out, []

    spd_mmin = s["speed"] * 60
    out["ef"] = float(spd_mmin.mean() / s["hr"].mean())          # m/min per battito
    out["steady_hr"] = float(s["hr"].mean())
    out["steady_speed"] = float(s["speed"].mean())
    if sport == "run":
        out["steady_pace"] = 1000 / out["steady_speed"]
        if "power" in s and s["power"].notna().mean() > 0.8:
            out["steady_power"] = float(s["power"].mean())
            out["power_hr"] = out["steady_power"] / out["steady_hr"]
            out["speed_per_watt"] = float(s["speed"].mean() / s["power"].mean())
        for c in ("cad", "step_len", "gct", "vo"):
            if c in s and s[c].notna().mean() > 0.8:
                out[f"steady_{c}"] = float(s[c].mean())
        if "steady_cad" in out:
            out["steady_cad"] *= 2  # il FIT registra i passi per minuto di un piede
    else:
        out["steady_kmh"] = out["steady_speed"] * 3.6
        if "cad" in s and s["cad"].notna().mean() > 0.8:
            out["steady_cad"] = float(s["cad"].mean())

    # Disaccoppiamento aerobico (Pa:HR): EF prima metà vs seconda metà dei tratti stabili
    if len(s) >= 1800:
        half = len(s) // 2
        a, b = s.iloc[:half], s.iloc[half:]
        ef1 = a["speed"].mean() / a["hr"].mean()
        ef2 = b["speed"].mean() / b["hr"].mean()
        out["decoupling_pct"] = float((ef1 - ef2) / ef1 * 100)

    bins: list[dict] = []
    if sport == "run":
        pace = 1000 / s["speed"]
        key = (pace // p.bin_speed) * p.bin_speed
        for k, g in s.groupby(key):
            if len(g) >= p.min_bin_s:
                bins.append({"kind": "hr_at_speed", "bin": float(k), "value": float(g["hr"].median()), "n_s": len(g)})
        if "power" in s and s["power"].notna().mean() > 0.8:
            pk = (s["power"] // 10) * 10
            for k, g in s.groupby(pk):
                if len(g) >= p.min_bin_s:
                    bins.append({"kind": "hr_at_power", "bin": float(k), "value": float(g["hr"].median()), "n_s": len(g)})
    else:
        kmh = s["speed"] * 3.6
        key = (kmh // p.bin_speed) * p.bin_speed
        for k, g in s.groupby(key):
            if len(g) >= p.min_bin_s:
                bins.append({"kind": "hr_at_speed", "bin": float(k), "value": float(g["hr"].median()), "n_s": len(g)})

    hk = (s["hr"] // p.bin_hr) * p.bin_hr
    for k, g in s.groupby(hk):
        if len(g) >= p.min_bin_s:
            v = 1000 / g["speed"].median() if sport == "run" else g["speed"].median() * 3.6
            bins.append({"kind": "speed_at_hr", "bin": float(k), "value": float(v), "n_s": len(g)})
    for b in bins:
        b["temp"] = out["temp"]
    return out, bins
