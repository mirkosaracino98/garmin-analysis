# Analisi Garmin (corsa e bici)

Scarica le attività da Garmin Connect con l'**API Personal ufficiale** e mostra se le prestazioni
migliorano o peggiorano a parità di passo, velocità, frequenza cardiaca e potenza.

## Uso in locale

```bash
uv run garmin-sync                 # scarica le attività nuove e ricalcola le metriche
uv run streamlit run app.py        # dashboard Streamlit su http://localhost:8501
uv run garmin-sync --offline --rebuild   # rielabora i dati locali (dopo modifiche al codice)

# anteprima della web-app (stessa versione pubblicata su Vercel)
uv run garmin-export
APP_PASSWORD=una-password node scripts/dev-server.js   # http://localhost:3000
```

## Web-app su Vercel

- `web/` è una pagina statica (HTML + Plotly.js) con le stesse analisi della dashboard Streamlit.
- I dati **non sono nel repository**: ogni giorno la GitHub Action `deploy.yml` li scarica da Garmin,
  calcola le metriche (`site_data/`, senza GPS) e pubblica su Vercel.
- I dati sono serviti solo dalle funzioni in `api/`, dopo il login con la password `APP_PASSWORD`
  (cookie HttpOnly firmato, valido 30 giorni). Il deploy automatico da Git è disattivato in `vercel.json`
  perché senza la Action il sito non avrebbe dati.
- `.vercelignore` carica su Vercel solo `api/`, `web/`, `site_data/` e `vercel.json`.

Secret richiesti nel repository GitHub: `GARMIN_PERSONAL_API_KEY`, `VERCEL_TOKEN`, `VERCEL_ORG_ID`,
`VERCEL_PROJECT_ID`. Variabile d'ambiente su Vercel (Production): `APP_PASSWORD`.

Nota: GitHub sospende i workflow pianificati dei repo pubblici dopo 60 giorni senza attività;
in quel caso riattivalo dalla scheda *Actions*.

La chiave API è in `~/.config/garmin/connect-personal-api-key` (permessi 600) e scade il 05/12/2027:
creane una nuova su Garmin Connect → Impostazioni → Personal API Key e sovrascrivi il file.

## Come funziona l'analisi

Si confrontano solo i **tratti stabili** di ogni attività: dopo 10' di riscaldamento, velocità costante
(variazione < 10-12% su 30 s), pianura (±2% corsa, ±1,5% bici), in bici solo mentre si pedala.
I dati FIT (smart recording) sono ricampionati a 1 Hz.

| Metrica | Significato | Meglio se |
|---|---|---|
| Efficiency Factor | velocità (m/min) ÷ FC | sale |
| FC a parità di passo/velocità | FC mediana in fasce di 15 s/km (corsa) o 2 km/h (bici) | scende |
| Passo/velocità a parità di FC | in fasce di 5 bpm | più veloce |
| Deriva cardiaca (Pa:HR) | calo dell'EF tra 1ª e 2ª metà (≥ 30' stabili) | < 5% |
| FC a parità di potenza (corsa) | fasce di 10 W, indipendente da vento/pendenza | scende |

Le tendenze sono regressioni lineari sulla data (variazione ogni 90 giorni, con p-value),
opzionalmente al netto della temperatura.

## Struttura

- `src/garmin_analysis/sync.py` – download (con retry) e calcolo metriche
- `src/garmin_analysis/fitparse.py` – lettura FIT, ricampionamento, pendenza
- `src/garmin_analysis/metrics.py` – tratti stabili, EF, bin, deriva
- `src/garmin_analysis/export.py` – esporta le metriche in JSON per la web-app
- `app.py` – dashboard Streamlit (uso locale)
- `web/`, `api/`, `vercel.json` – web-app e funzioni Vercel
- `.github/workflows/deploy.yml` – aggiornamento giornaliero
- `data/` – dati locali (FIT, campioni, metriche) — contiene GPS, non condividerla
