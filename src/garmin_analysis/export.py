"""Esporta le metriche in JSON per la web-app (cartella site_data/, mai committata).

Non include coordinate GPS: solo metriche per attività, bin e serie temporali
ridotte (velocità, FC, tratti stabili) per la vista di dettaglio.
"""

from __future__ import annotations

import json
import math
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

from .fitparse import compute_grade
from .metrics import GRADE_WINDOW_M, steady_mask
from .sync import DATA, SAMPLES_DIR

OUT = DATA.parent / "site_data"
DETAIL_STEP_S = 5

ACT_COLS = {
    "activityId": "id", "activityName": "name", "type": "type", "sport": "sport",
    "distance": "distance", "duration": "duration", "averageHR": "avg_hr",
    "steady_s": "steady_s", "ef": "ef", "decoupling_pct": "decoupling", "temp": "temp",
    "steady_hr": "steady_hr", "steady_pace": "steady_pace", "steady_kmh": "steady_kmh",
    "power_hr": "power_hr", "speed_per_watt": "speed_per_watt", "steady_cad": "cad",
    "steady_step_len": "step_len", "steady_gct": "gct", "steady_vo": "vo",
}


def clean(v):
    if v is None:
        return None
    if isinstance(v, float) and (math.isnan(v) or math.isinf(v)):
        return None
    if isinstance(v, float):
        return round(v, 4)
    if hasattr(v, "item"):
        return clean(v.item())
    return v


def export_detail(aid: int, row: pd.Series, out_dir: Path) -> None:
    p = SAMPLES_DIR / f"{aid}.parquet"
    if not p.exists():
        return
    df = pd.read_parquet(p)
    if df.empty or "speed" not in df:
        return
    sport = row["sport"]
    flat = row["type"] in {"track_running", "treadmill_running"}
    df["grade"] = 0.0 if flat else compute_grade(df, GRADE_WINDOW_M[sport])
    steady = steady_mask(df, sport, flat) if "hr" in df else pd.Series(False, index=df.index)
    df["steady"] = steady.astype(int)
    g = df.groupby((df["t"] // DETAIL_STEP_S).astype(int))
    d = pd.DataFrame({
        "t": g["t"].first() / 60,
        "speed": g["speed"].mean(),
        "hr": g["hr"].mean() if "hr" in df else None,
        "steady": g["steady"].max(),
    })
    payload = {
        "t": [round(x, 2) for x in d["t"]],
        "speed": [clean(round(x, 3)) for x in d["speed"]],
        "hr": [clean(round(x, 1)) for x in d["hr"]] if "hr" in df else [],
        "steady": d["steady"].astype(int).tolist(),
    }
    (out_dir / f"{aid}.json").write_text(json.dumps(payload, separators=(",", ":")))


def main() -> None:
    acts = pd.read_parquet(DATA / "activities.parquet")
    bins = pd.read_parquet(DATA / "bins.parquet")
    OUT.mkdir(exist_ok=True)
    detail_dir = OUT / "detail"
    detail_dir.mkdir(exist_ok=True)

    out_acts = []
    for _, r in acts.iterrows():
        a = {new: clean(r.get(old)) for old, new in ACT_COLS.items()}
        a["date"] = pd.Timestamp(r["date"]).strftime("%Y-%m-%dT%H:%M:%S")
        out_acts.append(a)
        export_detail(int(r["activityId"]), r, detail_dir)

    out_bins = [
        [int(b.activityId), b.kind, clean(float(b.bin)), clean(float(b.value)), int(b.n_s)]
        for b in bins.itertuples()
    ]
    payload = {
        "generated": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "activities": out_acts,
        "bins": {"cols": ["id", "kind", "bin", "value", "n_s"], "rows": out_bins},
    }
    (OUT / "dashboard.json").write_text(json.dumps(payload, separators=(",", ":")))
    print(f"Esportate {len(out_acts)} attività e {len(out_bins)} bin in {OUT}")


if __name__ == "__main__":
    main()
