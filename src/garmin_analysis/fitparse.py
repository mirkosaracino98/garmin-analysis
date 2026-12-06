"""Lettura dei file FIT in un DataFrame a 1 Hz."""

from __future__ import annotations

import io
import zipfile

import fitdecode
import numpy as np
import pandas as pd

SEMICIRCLE_TO_DEG = 180.0 / 2**31

FIELDS = {
    "timestamp": "ts",
    "distance": "dist",
    "enhanced_speed": "speed",
    "speed": "speed_raw",
    "enhanced_altitude": "alt",
    "altitude": "alt_raw",
    "heart_rate": "hr",
    "cadence": "cad",
    "fractional_cadence": "cad_frac",
    "power": "power",
    "temperature": "temp",
    "step_length": "step_len",
    "vertical_oscillation": "vo",
    "stance_time": "gct",
    "position_lat": "lat",
    "position_long": "lon",
}


def fit_bytes_from_zip(content: bytes) -> bytes:
    with zipfile.ZipFile(io.BytesIO(content)) as z:
        name = next(n for n in z.namelist() if n.lower().endswith(".fit"))
        return z.read(name)


def parse_fit(fit: bytes) -> pd.DataFrame:
    rows = []
    with fitdecode.FitReader(io.BytesIO(fit), check_crc=fitdecode.CrcCheck.DISABLED) as fr:
        for frame in fr:
            if not (isinstance(frame, fitdecode.FitDataMessage) and frame.name == "record"):
                continue
            row = {}
            for f in frame.fields:
                key = FIELDS.get(f.name)
                if key is not None and f.value is not None:
                    row[key] = f.value
            if "ts" in row:
                rows.append(row)
    if not rows:
        return pd.DataFrame()

    df = pd.DataFrame(rows)
    df["ts"] = pd.to_datetime(df["ts"], utc=True)
    df = df.drop_duplicates("ts").sort_values("ts").reset_index(drop=True)

    if "speed" not in df and "speed_raw" in df:
        df["speed"] = df["speed_raw"]
    if "alt" not in df and "alt_raw" in df:
        df["alt"] = df["alt_raw"]
    if "cad" in df and "cad_frac" in df:
        df["cad"] = df["cad"] + df["cad_frac"].fillna(0)
    for c in ("lat", "lon"):
        if c in df:
            df[c] = df[c] * SEMICIRCLE_TO_DEG
    df = df.drop(columns=[c for c in ("speed_raw", "alt_raw", "cad_frac") if c in df])

    for c in df.columns:
        if c != "ts":
            df[c] = pd.to_numeric(df[c], errors="coerce").astype("float64")

    # Lo "smart recording" registra un punto ogni 1-10 s: ricampiono a 1 Hz
    # interpolando i buchi brevi; i buchi lunghi (pause) restano vuoti e vengono scartati.
    t0 = df["ts"].iloc[0]
    df = df.set_index("ts").resample("1s").mean()
    df = df.interpolate(method="time", limit=10, limit_area="inside")
    df = df.dropna(how="all").reset_index()
    df["t"] = (df["ts"] - t0).dt.total_seconds()
    for c in df.columns:
        if c != "ts":
            df[c] = df[c].astype("float32")
    return df


def compute_grade(df: pd.DataFrame, min_dist: float = 30.0) -> pd.Series:
    """Pendenza (%) su una finestra centrata di almeno ~min_dist metri."""
    if "alt" not in df or "dist" not in df or df["alt"].isna().all():
        return pd.Series(np.nan, index=df.index, dtype="float32")
    alt = df["alt"].interpolate(limit_direction="both").rolling(15, center=True, min_periods=1).mean()
    dist = df["dist"].interpolate(limit_direction="both").to_numpy()
    alt = alt.to_numpy()
    n = len(df)
    half = min_dist / 2
    lo = np.searchsorted(dist, dist - half, side="left")
    hi = np.searchsorted(dist, dist + half, side="right") - 1
    lo = np.clip(lo, 0, n - 1)
    hi = np.clip(hi, 0, n - 1)
    dd = dist[hi] - dist[lo]
    with np.errstate(invalid="ignore", divide="ignore"):
        g = np.where(dd >= min_dist * 0.8, (alt[hi] - alt[lo]) / dd * 100, np.nan)
    return pd.Series(np.clip(g, -30, 30), index=df.index, dtype="float32")
