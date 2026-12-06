"""Scarica le attività da Garmin Connect (API Personal ufficiale) e calcola le metriche.

Uso:
    uv run garmin-sync              # sincronizzazione incrementale + ricalcolo metriche
    uv run garmin-sync --rebuild    # rielabora tutti i FIT già scaricati
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
import time
from pathlib import Path

import pandas as pd
from garmin_personal_api import (
    GarminPersonalApiClient,
    HttpError,
    PersonalApiAuthenticator,
    resolve_api_key,
)

from .fitparse import fit_bytes_from_zip, parse_fit
from .metrics import activity_metrics, sport_of

DATA = Path(__file__).resolve().parents[2] / "data"
FIT_DIR = DATA / "fit"
SAMPLES_DIR = DATA / "samples"

SUMMARY_COLS = [
    "activityId", "activityName", "startTimeLocal", "distance", "duration", "movingDuration",
    "elevationGain", "averageHR", "maxHR", "averageSpeed", "avgPower", "normPower",
    "averageRunningCadenceInStepsPerMinute", "averageBikingCadenceInRevPerMinute",
    "activityTrainingLoad", "aerobicTrainingEffect", "anaerobicTrainingEffect", "vO2MaxValue",
    "avgGradeAdjustedSpeed", "minTemperature", "maxTemperature",
]

log = logging.getLogger("garmin-sync")


def client() -> GarminPersonalApiClient:
    with PersonalApiAuthenticator() as auth:
        token = auth.obtain_token(resolve_api_key())
    return GarminPersonalApiClient(token.access_token, timeout=60)


def with_retry(fn, *args, tries: int = 5):
    for i in range(tries):
        try:
            return fn(*args)
        except HttpError as e:
            if e.status_code in (429, 500, 502, 503, 504) and i < tries - 1:
                wait = 10 * 2**i
                log.warning("HTTP %s, riprovo tra %ss", e.status_code, wait)
                time.sleep(wait)
                continue
            raise


def fetch_activity_list(c: GarminPersonalApiClient) -> list[dict]:
    out, start = [], 0
    while True:
        page = with_retry(lambda: c.search_activities(start=start, limit=100))
        items = page if isinstance(page, list) else page.get("activityList", [])
        if not items:
            break
        out += items
        start += len(items)
        if len(items) < 100:
            break
    return out


def download_missing(c: GarminPersonalApiClient, acts: list[dict]) -> None:
    FIT_DIR.mkdir(parents=True, exist_ok=True)
    todo = [a for a in acts if sport_of(a["activityType"]["typeKey"])
            and not (FIT_DIR / f"{a['activityId']}.fit").exists()]
    log.info("Da scaricare: %d file FIT", len(todo))
    for i, a in enumerate(todo, 1):
        aid = a["activityId"]
        try:
            z = with_retry(c.download_activity, aid)
            (FIT_DIR / f"{aid}.fit").write_bytes(fit_bytes_from_zip(z))
        except Exception as e:  # un'attività rotta non deve bloccare le altre
            log.error("Attività %s non scaricata: %s", aid, e)
        if i % 25 == 0:
            log.info("  %d/%d", i, len(todo))
        time.sleep(0.4)


def build(acts: list[dict], rebuild: bool) -> None:
    SAMPLES_DIR.mkdir(parents=True, exist_ok=True)
    rows, bins = [], []
    for a in acts:
        tk = a["activityType"]["typeKey"]
        sport = sport_of(tk)
        aid = a["activityId"]
        fit = FIT_DIR / f"{aid}.fit"
        if not sport or not fit.exists():
            continue
        sp = SAMPLES_DIR / f"{aid}.parquet"
        if sp.exists() and not rebuild:
            df = pd.read_parquet(sp)
        else:
            try:
                df = parse_fit(fit.read_bytes())
            except Exception as e:
                log.error("FIT %s non leggibile: %s", aid, e)
                continue
            df.to_parquet(sp, index=False)

        flat = tk in {"track_running", "treadmill_running"}
        m, b = activity_metrics(df, sport, flat_course=flat)
        base = {k: a.get(k) for k in SUMMARY_COLS}
        base.update(sport=sport, type=tk, date=pd.to_datetime(a["startTimeLocal"]))
        rows.append({**base, **m})
        for r in b:
            bins.append({"activityId": aid, "sport": sport, "type": tk, "date": base["date"], **r})

    pd.DataFrame(rows).sort_values("date").to_parquet(DATA / "activities.parquet", index=False)
    pd.DataFrame(bins).to_parquet(DATA / "bins.parquet", index=False)
    log.info("Metriche calcolate su %d attività (%d righe di bin)", len(rows), len(bins))


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--rebuild", action="store_true", help="rielabora tutti i FIT già scaricati")
    ap.add_argument("--offline", action="store_true", help="non contattare Garmin, usa i dati locali")
    args = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(message)s", stream=sys.stdout)
    logging.getLogger("garmin_personal_api").setLevel(logging.WARNING)

    DATA.mkdir(exist_ok=True)
    list_file = DATA / "activity_list.json"
    if args.offline:
        acts = json.loads(list_file.read_text())
    else:
        with client() as c:
            acts = fetch_activity_list(c)
            list_file.write_text(json.dumps(acts))
            log.info("Attività su Garmin Connect: %d", len(acts))
            download_missing(c, acts)
    build(acts, args.rebuild)


if __name__ == "__main__":
    main()
