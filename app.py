"""Dashboard di analisi delle attività Garmin.  Avvio:  uv run streamlit run app.py"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st
from scipy import stats

from garmin_analysis.fitparse import compute_grade
from garmin_analysis.metrics import GRADE_WINDOW_M, steady_mask

DATA = Path(__file__).parent / "data"
st.set_page_config(page_title="Analisi Garmin", page_icon="📈", layout="wide")


# ---------------------------------------------------------------- helpers
@st.cache_data
def load(mtime: float):
    a = pd.read_parquet(DATA / "activities.parquet")
    b = pd.read_parquet(DATA / "bins.parquet")
    return a, b


def mmss(sec: float) -> str:
    if pd.isna(sec):
        return "–"
    sec = int(round(sec))
    return f"{sec // 60}:{sec % 60:02d}"


def pace_axis(fig: go.Figure, values: pd.Series, axis: str = "yaxis") -> None:
    lo, hi = np.nanmin(values), np.nanmax(values)
    ticks = np.arange(np.floor(lo / 15) * 15, hi + 15, 15)
    fig.update_layout({axis: dict(tickvals=ticks, ticktext=[mmss(t) for t in ticks], autorange="reversed")})


def trend(df: pd.DataFrame, col: str, temp_correct: bool) -> dict | None:
    """OLS value ~ giorni (+ temperatura). Ritorna pendenza per 90 giorni e p-value."""
    d = df.dropna(subset=[col, "date"])
    if temp_correct:
        d = d.dropna(subset=["temp"])
    if len(d) < 5 or d["date"].nunique() < 3:
        return None
    days = (d["date"] - d["date"].min()).dt.total_seconds() / 86400
    cols = [np.ones(len(d)), days.to_numpy()]
    if temp_correct:
        cols.append(d["temp"].to_numpy())
    X = np.column_stack(cols)
    y = d[col].to_numpy(dtype=float)
    beta, *_ = np.linalg.lstsq(X, y, rcond=None)
    dof = len(y) - X.shape[1]
    if dof <= 0:
        return None
    resid = y - X @ beta
    s2 = resid @ resid / dof
    cov = s2 * np.linalg.pinv(X.T @ X)
    se = np.sqrt(np.diag(cov))
    p = 2 * stats.t.sf(abs(beta[1] / se[1]), dof) if se[1] > 0 else np.nan
    out = {"slope90": beta[1] * 90, "p": p, "n": len(d), "x0": d["date"].min(), "beta": beta,
           "mean": y.mean()}
    if temp_correct:
        out["temp_coef"] = beta[2]
        out["temp_ref"] = d["temp"].mean()
    return out


def trend_line(fig: go.Figure, t: dict, dates: pd.Series, name="tendenza", color="#d62728", row=None):
    x = pd.to_datetime([dates.min(), dates.max()])
    days = (x - t["x0"]).total_seconds() / 86400
    y = t["beta"][0] + t["beta"][1] * days
    if "temp_coef" in t:
        y = y + t["temp_coef"] * t["temp_ref"]
    fig.add_trace(go.Scatter(x=x, y=y, mode="lines", name=name, line=dict(color=color, dash="dash", width=2)))


def verdict(t: dict | None, better_if_lower: bool, unit: str, fmt=lambda v: f"{v:+.2f}") -> str:
    if t is None:
        return "Dati insufficienti per una tendenza."
    sig = t["p"] < 0.05
    improving = (t["slope90"] < 0) == better_if_lower
    arrow = "🟢 miglioramento" if improving else "🔴 peggioramento"
    if not sig:
        arrow = "⚪ nessuna tendenza statisticamente chiara"
    return (f"{arrow} — variazione **{fmt(t['slope90'])} {unit} ogni 90 giorni** "
            f"(p = {t['p']:.3f}, n = {t['n']} attività)")


def smooth(df: pd.DataFrame, col: str, n: int = 7) -> pd.Series:
    return df[col].rolling(n, min_periods=3, center=True).median()


# ---------------------------------------------------------------- data
if not (DATA / "activities.parquet").exists():
    st.error("Nessun dato. Esegui prima `uv run garmin-sync`.")
    st.stop()
acts, bins = load((DATA / "activities.parquet").stat().st_mtime)

# ---------------------------------------------------------------- sidebar
st.sidebar.title("📈 Analisi Garmin")
sport_label = st.sidebar.radio("Sport", ["Corsa", "Bici"], horizontal=True)
sport = "run" if sport_label == "Corsa" else "bike"
A = acts[acts["sport"] == sport].copy()
B = bins[bins["sport"] == sport].copy()

types = sorted(A["type"].unique())
sel_types = st.sidebar.multiselect("Tipi di attività", types, default=types)
dmin, dmax = A["date"].min().date(), A["date"].max().date()
d0, d1 = st.sidebar.date_input("Periodo", (dmin, dmax), min_value=dmin, max_value=dmax) \
    if dmin < dmax else (dmin, dmax)
min_steady = st.sidebar.slider("Minuti minimi di tratti stabili per attività", 5, 60, 10)
temp_correct = st.sidebar.checkbox("Correggi per la temperatura", value=True,
                                   help="Il caldo alza la FC a parità di sforzo: la tendenza viene stimata "
                                        "al netto della temperatura registrata dall'orologio.")
st.sidebar.caption("Sincronizza nuovi dati con `uv run garmin-sync`")

in_range = lambda d: d["type"].isin(sel_types) & d["date"].dt.date.between(d0, d1)  # noqa: E731
A_all = A[in_range(A)]
A = A_all[A_all["steady_s"].fillna(0) >= min_steady * 60].sort_values("date")
B = B[in_range(B) & B["activityId"].isin(A["activityId"])]

speed_unit = "min/km" if sport == "run" else "km/h"

# ---------------------------------------------------------------- tabs
tabs = st.tabs(["Panoramica", "Efficienza", "FC a parità di " + ("passo" if sport == "run" else "velocità"),
                ("Passo" if sport == "run" else "Velocità") + " a parità di FC", "Deriva cardiaca"]
               + (["FC a parità di potenza", "Biomeccanica"] if sport == "run" else [])
               + ["Singola attività"])

# --- Panoramica
with tabs[0]:
    c = st.columns(4)
    c[0].metric("Attività nel periodo", len(A_all))
    c[1].metric("Con FC e tratti stabili", len(A))
    c[2].metric("Km totali", f"{A_all['distance'].sum() / 1000:,.0f}")
    c[3].metric("Ore totali", f"{A_all['duration'].sum() / 3600:,.0f}")
    if sport == "bike":
        st.info(f"{(A_all['averageHR'].isna()).sum()} uscite in bici non hanno la fascia cardio: "
                "contano nel volume ma non nelle analisi di efficienza.")
    m = A_all.set_index("date").resample("MS").agg(km=("distance", lambda s: s.sum() / 1000),
                                                   n=("activityId", "count"))
    fig = go.Figure(go.Bar(x=m.index, y=m["km"], text=m["n"], hovertemplate="%{x|%b %Y}: %{y:.0f} km, %{text} attività"))
    fig.update_layout(title="Volume mensile (km)", height=350, margin=dict(t=40, b=10))
    st.plotly_chart(fig, width="stretch")

    st.subheader("Riepilogo delle tendenze")
    rows = []
    checks = [("ef", "Efficiency Factor", False, "m/min/bpm"),
              ("decoupling_pct", "Deriva cardiaca", True, "%")]
    if sport == "run":
        checks += [("power_hr", "Potenza / FC", False, "W/bpm")]
    for col, label, lower, unit in checks:
        if col in A:
            t = trend(A, col, temp_correct)
            rows.append({"Metrica": label, "Tendenza": verdict(t, lower, unit).replace("**", "")})
    st.table(pd.DataFrame(rows))
    st.caption("Le analisi usano solo i **tratti stabili**: dopo 10 minuti di riscaldamento, velocità costante, "
               "pendenza entro ±2% (corsa) o ±1,5% (bici) e, in bici, solo mentre si pedala.")

# --- Efficienza
with tabs[1]:
    st.markdown("**Efficiency Factor** = velocità (m/min) ÷ frequenza cardiaca nei tratti stabili. "
                "Più è alto, più strada fai per battito.")
    t = trend(A, "ef", temp_correct)
    st.markdown(verdict(t, False, "m/min/bpm", lambda v: f"{v:+.3f}"))
    fig = go.Figure()
    fig.add_trace(go.Scatter(x=A["date"], y=A["ef"], mode="markers", name="attività",
                             marker=dict(color=A["temp"], colorscale="RdYlBu_r", showscale=True,
                                         colorbar=dict(title="°C"), size=8),
                             customdata=np.stack([A["activityName"], A["steady_hr"],
                                                  A["steady_pace"].map(mmss) if sport == "run"
                                                  else A["steady_kmh"].round(1)], axis=-1),
                             hovertemplate="%{x|%d/%m/%Y} %{customdata[0]}<br>EF %{y:.3f}<br>"
                                           "FC %{customdata[1]:.0f} · " + speed_unit + " %{customdata[2]}"))
    fig.add_trace(go.Scatter(x=A["date"], y=smooth(A, "ef"), mode="lines", name="mediana mobile (7)",
                             line=dict(color="black")))
    if t:
        trend_line(fig, t, A["date"])
    fig.update_layout(height=450, yaxis_title="EF", margin=dict(t=10))
    st.plotly_chart(fig, width="stretch")


# --- FC a parità di passo / velocità, e viceversa
def bin_tab(kind: str, ylab: str, better_if_lower: bool, bin_fmt, y_is_pace: bool, intro: str):
    st.markdown(intro)
    d = B[B["kind"] == kind]
    counts = d.groupby("bin")["activityId"].nunique()
    good = counts[counts >= 5].index.tolist()
    if not good:
        st.warning("Dati insufficienti.")
        return
    top = counts.loc[good].sort_values(ascending=False).index[:3].tolist()
    sel = st.multiselect("Fasce da confrontare (tra parentesi: n. attività)", good, default=sorted(top),
                         format_func=lambda b: f"{bin_fmt(b)} ({counts[b]})", key=f"{sport}_{kind}")
    fig = go.Figure()
    rows = []
    palette = ["#1f77b4", "#2ca02c", "#9467bd", "#ff7f0e", "#8c564b", "#e377c2", "#17becf"]
    for i, b in enumerate(sorted(sel)):
        g = d[d["bin"] == b].sort_values("date")
        col = palette[i % len(palette)]
        fig.add_trace(go.Scatter(x=g["date"], y=g["value"], mode="markers", name=bin_fmt(b),
                                 marker=dict(color=col, size=7, opacity=0.7),
                                 customdata=np.stack([g["n_s"] / 60, g["temp"]], axis=-1),
                                 hovertemplate="%{x|%d/%m/%Y}<br>%{y:.1f}<br>%{customdata[0]:.0f} min · %{customdata[1]:.0f}°C"))
        t = trend(g, "value", temp_correct)
        if t:
            trend_line(fig, t, g["date"], name=f"tendenza {bin_fmt(b)}", color=col)
        fmtv = (lambda v: f"{v:+.1f} s/km") if y_is_pace else (lambda v: f"{v:+.2f}")
        rows.append({"Fascia": bin_fmt(b), "Attività": len(g),
                     "Valore medio": mmss(g["value"].mean()) if y_is_pace else f"{g['value'].mean():.1f}",
                     "Tendenza": verdict(t, better_if_lower, "" if y_is_pace else ("bpm" if "FC" in ylab else "km/h"), fmtv).replace("**", "")})
    fig.update_layout(height=480, yaxis_title=ylab, margin=dict(t=10))
    if y_is_pace:
        pace_axis(fig, d.loc[d["bin"].isin(sel), "value"])
    st.plotly_chart(fig, width="stretch")
    st.table(pd.DataFrame(rows))


if sport == "run":
    pace_bin = lambda b: f"{mmss(b)}–{mmss(b + 15)} /km"  # noqa: E731
    speed_bin = lambda b: f"{b:.0f}–{b + 2:.0f} km/h"  # noqa: E731
with tabs[2]:
    bin_tab("hr_at_speed", "FC mediana (bpm)", True,
            pace_bin if sport == "run" else (lambda b: f"{b:.0f}–{b + 2:.0f} km/h"), False,
            "Per ogni fascia di " + ("passo" if sport == "run" else "velocità") +
            ", la FC mediana tenuta in quella fascia in ogni attività. **Se scende nel tempo, stai migliorando.**")
with tabs[3]:
    bin_tab("speed_at_hr", "passo (min/km)" if sport == "run" else "velocità (km/h)", sport == "run",
            lambda b: f"{b:.0f}–{b + 5:.0f} bpm", sport == "run",
            "Per ogni fascia di FC, il " + ("passo" if sport == "run" else "velocità") +
            " mediano tenuto. **Se " + ("il passo diventa più veloce" if sport == "run" else "la velocità sale") +
            " a parità di FC, stai migliorando.**")

# --- Deriva cardiaca
with tabs[4]:
    st.markdown("**Disaccoppiamento aerobico (Pa:HR)**: quanto peggiora l'EF tra prima e seconda metà dei tratti "
                "stabili (solo attività con ≥30 minuti stabili). Sotto il **5%** la base aerobica regge bene la durata.")
    d = A.dropna(subset=["decoupling_pct"])
    t = trend(d, "decoupling_pct", temp_correct)
    st.markdown(verdict(t, True, "punti %", lambda v: f"{v:+.2f}"))
    fig = go.Figure(go.Scatter(x=d["date"], y=d["decoupling_pct"], mode="markers", name="attività",
                               marker=dict(color=d["steady_s"] / 60, colorscale="Viridis", showscale=True,
                                           colorbar=dict(title="min stabili"), size=8),
                               text=d["activityName"]))
    fig.add_hline(y=5, line_dash="dot", annotation_text="5%")
    fig.add_hline(y=0, line_color="gray")
    if t:
        trend_line(fig, t, d["date"])
    fig.update_layout(height=450, yaxis_title="deriva (%)", margin=dict(t=10))
    st.plotly_chart(fig, width="stretch")

if sport == "run":
    with tabs[5]:
        bin_tab("hr_at_power", "FC mediana (bpm)", True, lambda b: f"{b:.0f}–{b + 10:.0f} W", False,
                "La potenza di corsa non dipende dal vento né (quasi) dalla pendenza: FC più bassa a parità "
                "di watt = cuore più efficiente. Utile da affiancare all'analisi sul passo.")
    with tabs[6]:
        st.markdown("Medie sui tratti stabili. Vanno lette **insieme al passo**: correndo più forte cadenza e "
                    "falcata aumentano naturalmente.")
        metr = [("steady_cad", "Cadenza (passi/min)"), ("steady_step_len", "Lunghezza passo (mm)"),
                ("steady_gct", "Tempo di contatto (ms)"), ("steady_vo", "Oscillazione verticale (mm)"),
                ("power_hr", "Potenza / FC (W/bpm)"), ("speed_per_watt", "Velocità per watt")]
        cols = st.columns(2)
        for i, (col, lab) in enumerate([m for m in metr if m[0] in A and A[m[0]].notna().sum() > 5]):
            fig = go.Figure(go.Scatter(x=A["date"], y=A[col], mode="markers", marker=dict(size=6, opacity=.6),
                                       name=lab))
            fig.add_trace(go.Scatter(x=A["date"], y=smooth(A, col), mode="lines", line=dict(color="black"),
                                     name="mediana mobile"))
            fig.update_layout(title=lab, height=300, showlegend=False, margin=dict(t=40, b=10))
            cols[i % 2].plotly_chart(fig, width="stretch")

# --- Singola attività
with tabs[-1]:
    opts = A_all.sort_values("date", ascending=False)
    if opts.empty:
        st.stop()
    aid = st.selectbox("Attività", opts["activityId"],
                       format_func=lambda i: (lambda r: f"{r['date']:%d/%m/%Y} · {r['activityName']} · "
                                              f"{r['distance'] / 1000:.1f} km")(opts.set_index('activityId').loc[i]))
    row = opts.set_index("activityId").loc[aid]
    p = DATA / "samples" / f"{aid}.parquet"
    if p.exists():
        df = pd.read_parquet(p)
        flat = row["type"] in {"track_running", "treadmill_running"}
        df["grade"] = 0.0 if flat else compute_grade(df, GRADE_WINDOW_M[sport])
        m = steady_mask(df, sport, flat) if "hr" in df else pd.Series(False, index=df.index)
        c = st.columns(4)
        c[0].metric("Minuti stabili", f"{m.sum() / 60:.0f}")
        c[1].metric("EF", f"{row['ef']:.3f}" if pd.notna(row.get("ef")) else "–")
        c[2].metric("Deriva", f"{row['decoupling_pct']:.1f}%" if pd.notna(row.get("decoupling_pct")) else "–")
        c[3].metric("Temperatura", f"{row['temp']:.0f}°C" if pd.notna(row.get("temp")) else "–")
        x = df["t"] / 60
        spd = (1000 / df["speed"].where(df["speed"] > 1)) if sport == "run" else df["speed"] * 3.6
        spd = spd.rolling(10, min_periods=1, center=True).mean()
        fig = go.Figure()
        fig.add_trace(go.Scatter(x=x, y=spd, name=speed_unit, line=dict(color="#1f77b4", width=1)))
        if "hr" in df:
            fig.add_trace(go.Scatter(x=x, y=df["hr"], name="FC", yaxis="y2", line=dict(color="#d62728", width=1)))
        # evidenzia i tratti stabili
        edges = np.flatnonzero(np.diff(np.r_[0, m.astype(int).to_numpy(), 0]))
        for s0, s1 in zip(edges[::2], edges[1::2]):
            fig.add_vrect(x0=x.iloc[s0], x1=x.iloc[s1 - 1], fillcolor="green", opacity=0.08, line_width=0)
        fig.update_layout(height=450, xaxis_title="minuti", yaxis_title=speed_unit,
                          yaxis2=dict(title="FC", overlaying="y", side="right"), margin=dict(t=10))
        if sport == "run":
            pace_axis(fig, spd.clip(upper=600))
        st.plotly_chart(fig, width="stretch")
        st.caption("In verde i tratti stabili usati nelle analisi.")
