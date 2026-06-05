# RSI Monitor 📈

**Daily 14-period RSI scanner for 62 tickers — powered by Yahoo Finance, Google Sheets, and Python.**

[![Python](https://img.shields.io/badge/python-3.9%2B-blue)](https://python.org)
[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)

---

## What it does

| Component | Role |
|-----------|------|
| **Google Sheets** | Stores your ticker list (editable), RSI history snapshots, and alerts log |
| **Python script** | Fetches Yahoo Finance prices, calculates RSI (Wilder's smoothing), writes to Sheets |
| **HTML dashboard** | Interactive UI — sortable table, sparklines, filters, email alerts |
| **Scheduler** | Runs automatically every weekday at 4:30 PM |

---

## Screenshots

> Dashboard opens in your browser automatically after each run.

- 🔴 **Oversold (RSI < 30)** — rows highlighted red  
- 🟡 **Overbought (RSI > 70)** — rows highlighted yellow  
- Sparkline trend per ticker (builds up over multiple days)  
- Email button pre-filled to `amit616biz@gmail.com` with all flagged tickers  

---

## Quick Start

### 1. Clone the repo

```bash
git clone https://github.com/amit616biz/rsi-monitor.git
cd rsi-monitor
```

### 2. Install dependencies

```bash
pip install -r requirements.txt
```

### 3. Run setup (one time only)

```bash
python setup.py
```

This walks you through:
- Creating a Google Cloud project + service account (~5 min)
- Enabling Sheets & Drive APIs
- Creating and sharing your Google Sheet
- Installing the daily scheduler for your OS

### 4. Run manually to test

```bash
python rsi_scanner.py
```

The dashboard opens in your browser automatically.

---

## Activating the Daily Scheduler

**macOS** (set up by `setup.py`):
```bash
launchctl load ~/Library/LaunchAgents/com.rsi.monitor.plist
```

**Linux** — add to crontab (`crontab -e`):
```
30 16 * * 1-5 python /path/to/rsi_scanner.py --no-browser >> /path/to/rsi_scanner.log 2>&1
```

**Windows** — `setup.py` creates `run_rsi_monitor.bat`:  
Open Task Scheduler → Create Basic Task → Daily 4:30 PM → point to the `.bat` file.

---

## Google Sheets Structure

Three tabs are created automatically on first run:

### `Tickers` — edit anytime to add/remove/pause tickers

| Ticker | Active | Notes |
|--------|--------|-------|
| AAPL   | YES    |       |
| NVDA   | YES    |       |
| CBRS   | NO     | Paused |

Set **Active = NO** to skip without deleting. Add new tickers with **Active = YES**.

### `RSI_History` — populated every run

| Date | Time | Ticker | RSI | Condition | Price |
|------|------|--------|-----|-----------|-------|
| 2026-06-05 | 16:30:00 | AAPL | 58.32 | Neutral | 211.45 |

### `Alerts_Log` — populated on RSI crossings

| Date | Time | Ticker | RSI | Alert | Previous_RSI |
|------|------|--------|-----|-------|--------------|
| 2026-06-05 | 16:30:00 | RGTI | 28.44 | ENTERED OVERSOLD | 31.20 |

---

## Default Tickers (62)

```
CBRS  APLD  BE    CIEN  STX   SNDK  ZSL   AGQ   CRWV  GEV
NBIS  ANET  BITU  GXLM  ETHU  XXRP  SMCI  S     PANW  CRWD
ZS    MSFT  META  GOOG  AMZN  AAPL  INTC  AMD   NVDA  AVGO
TSM   MRVL  MU    BBAI  TEM   IONQ  RGTI  SOUN  AUR   PLTR
SERV  COIN  ALAB  DOCU  GDRX  HOOD  IQ    ORCL  RIVN  TSLA
QS    ROKU  TWLO  UBER  SCO   UCO   USO   V     VFS   W
VYGR  WDAY
```

Edit the `Tickers` tab in your Google Sheet to customise this list at any time.

---

## Files

```
rsi-monitor/
├── rsi_scanner.py        ← Main script (run daily)
├── setup.py              ← One-time setup wizard
├── requirements.txt      ← Python dependencies
├── .gitignore            ← Excludes credentials & generated files
└── README.md             ← This file

Generated locally (not committed):
├── config.json           ← Your credentials & settings (gitignored)
├── dashboard_YYYYMMDD.html
├── dashboard_latest.html
└── rsi_scanner.log
```

---

## RSI Thresholds

| Condition | Range | Colour |
|-----------|-------|--------|
| Oversold | RSI < 30 | 🔴 Red |
| Neutral | 30 – 70 | — |
| Overbought | RSI > 70 | 🟡 Yellow |

RSI uses **Wilder's smoothing** (the original standard), not simple moving average.

---

## Troubleshooting

**`config.json not found`** → Run `python setup.py` first.

**`403 Forbidden` from Google**  → Share the spreadsheet with your service account email (Editor access).

**Ticker shows `N/A`** → Yahoo Finance doesn't carry it. Set `Active = NO` in the Tickers tab.

**Scheduler not running**  
- macOS: `launchctl list | grep rsi`  
- Linux: `crontab -l`  
- All: `tail -50 rsi_scanner.log`

---

## Security Notes

- `config.json` and all `*.json` files are in `.gitignore` — **credentials are never committed**
- The service account only has access to sheets you explicitly share with it
- No API keys are stored in code

---

## License

MIT — free to use and modify.
