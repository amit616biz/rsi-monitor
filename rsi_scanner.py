#!/usr/bin/env python3
"""
RSI Scanner — Daily 14-period RSI tracker
- Reads tickers from Google Sheets (Tickers tab)
- Fetches price history from Yahoo Finance
- Calculates RSI with Wilder's smoothing
- Writes results to RSI_History + Alerts_Log tabs
- Generates HTML dashboard and opens it in browser

Usage:
    python rsi_scanner.py              # run and open dashboard
    python rsi_scanner.py --no-browser # run silently (for scheduler)
"""

import sys, os, json, subprocess, argparse, webbrowser, tempfile
from datetime import datetime, date
from pathlib import Path

# ── Auto-install dependencies ──────────────────────────────────────────────────
def pip_install(*pkgs):
    subprocess.check_call([sys.executable, "-m", "pip", "install", *pkgs, "-q"])

try:
    import yfinance as yf
except ImportError:
    print("Installing yfinance..."); pip_install("yfinance")
    import yfinance as yf

try:
    import pandas as pd
except ImportError:
    print("Installing pandas..."); pip_install("pandas")
    import pandas as pd

try:
    import gspread
    from google.oauth2.service_account import Credentials
except ImportError:
    print("Installing gspread + google-auth..."); pip_install("gspread", "google-auth")
    import gspread
    from google.oauth2.service_account import Credentials

# ── Config ─────────────────────────────────────────────────────────────────────
CONFIG_FILE = Path(__file__).parent / "config.json"

DEFAULT_TICKERS = [
    "CBRS","APLD","BE","CIEN","STX","SNDK","ZSL","AGQ","CRWV","GEV",
    "NBIS","ANET","BITU","GXLM","ETHU","XXRP","SMCI","S","PANW","CRWD",
    "ZS","MSFT","META","GOOG","AMZN","AAPL","INTC","AMD","NVDA","AVGO",
    "TSM","MRVL","MU","BBAI","TEM","IONQ","RGTI","SOUN","AUR","PLTR",
    "SERV","COIN","ALAB","DOCU","GDRX","HOOD","IQ","ORCL","RIVN","TSLA",
    "QS","ROKU","TWLO","UBER","SCO","UCO","USO","V","VFS","W","VYGR","WDAY"
]

RSI_PERIOD = 14
SCOPES = [
    "https://spreadsheets.google.com/feeds",
    "https://www.googleapis.com/auth/spreadsheets",
    "https://www.googleapis.com/auth/drive",
]

# ── Load config ────────────────────────────────────────────────────────────────
def load_config():
    if not CONFIG_FILE.exists():
        print(f"\n❌  config.json not found at {CONFIG_FILE}")
        print("    Run setup.py first to configure your Google Sheets credentials.\n")
        sys.exit(1)
    with open(CONFIG_FILE) as f:
        return json.load(f)

# ── Google Sheets connection ───────────────────────────────────────────────────
def connect_sheets(config):
    creds = Credentials.from_service_account_file(
        config["service_account_json"], scopes=SCOPES
    )
    gc = gspread.authorize(creds)
    return gc.open_by_key(config["spreadsheet_id"])

def ensure_tabs(sh):
    """Create tabs if missing, add headers."""
    existing = [ws.title for ws in sh.worksheets()]
    tabs = {
        "Tickers":     ["Ticker", "Active", "Notes"],
        "RSI_History": ["Date", "Time", "Ticker", "RSI", "Condition", "Price"],
        "Alerts_Log":  ["Date", "Time", "Ticker", "RSI", "Alert", "Previous_RSI"],
    }
    for name, header in tabs.items():
        if name not in existing:
            ws = sh.add_worksheet(title=name, rows=2000, cols=20)
            ws.append_row(header, value_input_option="RAW")
            print(f"  ✓ Created tab: {name}")
            if name == "Tickers":
                rows = [[t, "YES", ""] for t in DEFAULT_TICKERS]
                ws.append_rows(rows, value_input_option="RAW")
                print(f"  ✓ Seeded {len(DEFAULT_TICKERS)} default tickers")

def get_tickers(sh):
    """Read active tickers from Tickers tab."""
    ws = sh.worksheet("Tickers")
    rows = ws.get_all_records()
    tickers = [
        r["Ticker"].strip().upper()
        for r in rows
        if str(r.get("Active", "")).strip().upper() in ("YES", "Y", "1", "TRUE", "✓")
        and r.get("Ticker", "").strip()
    ]
    if not tickers:
        print("  ⚠ No active tickers in Sheets — using defaults")
        return DEFAULT_TICKERS
    return tickers

# ── RSI calculation ────────────────────────────────────────────────────────────
def calc_rsi(closes: pd.Series, period: int = 14):
    closes = closes.dropna()
    if len(closes) < period + 1:
        return None
    delta    = closes.diff().dropna()
    gain     = delta.clip(lower=0)
    loss     = -delta.clip(upper=0)
    avg_gain = gain.iloc[:period].mean()
    avg_loss = loss.iloc[:period].mean()
    for i in range(period, len(gain)):
        avg_gain = (avg_gain * (period - 1) + gain.iloc[i]) / period
        avg_loss = (avg_loss * (period - 1) + loss.iloc[i]) / period
    if avg_loss == 0:
        return 100.0
    return round(100 - (100 / (1 + avg_gain / avg_loss)), 2)

def condition(rsi):
    if rsi is None: return "N/A"
    if rsi < 30:    return "OVERSOLD"
    if rsi > 70:    return "OVERBOUGHT"
    return "Neutral"

# ── Fetch prices + calculate RSI ───────────────────────────────────────────────
def fetch_rsi(tickers):
    print(f"\n  Downloading price history for {len(tickers)} tickers...")
    results = {}
    try:
        raw = yf.download(
            tickers, period="3mo", interval="1d",
            group_by="ticker", auto_adjust=True,
            progress=False, threads=True
        )
    except Exception as e:
        print(f"  ⚠ Bulk download error: {e} — falling back to individual fetches")
        raw = None

    for ticker in tickers:
        try:
            if raw is not None and len(tickers) > 1:
                if ticker in raw.columns.get_level_values(0):
                    closes    = raw[ticker]["Close"].dropna()
                    last_price = float(closes.iloc[-1]) if len(closes) else None
                else:
                    closes, last_price = pd.Series(dtype=float), None
            else:
                df         = yf.download(ticker, period="3mo", interval="1d",
                                         auto_adjust=True, progress=False)
                closes     = df["Close"].dropna()
                last_price = float(closes.iloc[-1]) if len(closes) else None

            rsi = calc_rsi(closes)
            results[ticker] = {
                "ticker":    ticker,
                "rsi":       rsi,
                "condition": condition(rsi),
                "price":     round(last_price, 4) if last_price else None,
            }
        except Exception as e:
            results[ticker] = {
                "ticker": ticker, "rsi": None,
                "condition": "N/A", "price": None, "error": str(e),
            }

        r = results[ticker]
        flag    = " ◀ " + r["condition"] if r["condition"] in ("OVERSOLD", "OVERBOUGHT") else ""
        rsi_str = f"{r['rsi']:.2f}" if r["rsi"] is not None else "N/A  "
        print(f"    {ticker:<6}  RSI: {rsi_str:<7}{flag}")

    return list(results.values())

# ── Write to Google Sheets ─────────────────────────────────────────────────────
def write_to_sheets(sh, results, prev_rsi_map):
    now      = datetime.now()
    date_str = now.strftime("%Y-%m-%d")
    time_str = now.strftime("%H:%M:%S")

    history_ws = sh.worksheet("RSI_History")
    alerts_ws  = sh.worksheet("Alerts_Log")

    history_rows, alert_rows = [], []

    for r in results:
        if r["rsi"] is None:
            continue
        history_rows.append([
            date_str, time_str, r["ticker"],
            r["rsi"], r["condition"], r.get("price", ""),
        ])
        prev = prev_rsi_map.get(r["ticker"])
        if prev is not None:
            checks = [
                (r["rsi"] < 30  and prev >= 30,  "ENTERED OVERSOLD"),
                (r["rsi"] > 70  and prev <= 70,  "ENTERED OVERBOUGHT"),
                (r["rsi"] >= 30 and prev < 30,   "RECOVERED FROM OVERSOLD"),
                (r["rsi"] <= 70 and prev > 70,   "RECOVERED FROM OVERBOUGHT"),
            ]
            for triggered, label in checks:
                if triggered:
                    alert_rows.append([date_str, time_str, r["ticker"], r["rsi"], label, prev])

    if history_rows:
        history_ws.append_rows(history_rows, value_input_option="RAW")
        print(f"\n  ✓ Wrote {len(history_rows)} rows to RSI_History")
    if alert_rows:
        alerts_ws.append_rows(alert_rows, value_input_option="RAW")
        print(f"  ✓ Wrote {len(alert_rows)} alerts to Alerts_Log")
    else:
        print("  ✓ No new crossings detected")

def get_prev_rsi(sh):
    rows, prev = sh.worksheet("RSI_History").get_all_records(), {}
    for r in rows:
        t, v = r.get("Ticker", "").strip(), r.get("RSI")
        if t and v not in ("", None):
            try: prev[t] = float(v)
            except: pass
    return prev

def get_history(sh, limit=60):
    rows, by_ticker = sh.worksheet("RSI_History").get_all_records(), {}
    for r in rows:
        t, v, d = r.get("Ticker","").strip(), r.get("RSI"), r.get("Date","")
        if t and v not in ("", None):
            try: by_ticker.setdefault(t, []).append({"date": d, "rsi": float(v)})
            except: pass
    return {t: vals[-limit:] for t, vals in by_ticker.items()}

def get_alerts(sh, limit=50):
    rows = sh.worksheet("Alerts_Log").get_all_records()
    return rows[-limit:]

# ── Build HTML dashboard ───────────────────────────────────────────────────────
def build_html(results, history, alerts, spreadsheet_url, fetch_time):
    date_str   = fetch_time.strftime("%B %d, %Y")
    time_str   = fetch_time.strftime("%I:%M %p")
    oversold   = [r for r in results if r.get("rsi") is not None and r["rsi"] < 30]
    overbought = [r for r in results if r.get("rsi") is not None and r["rsi"] > 70]
    valid      = [r for r in results if r.get("rsi") is not None]
    flagged    = oversold + overbought

    import urllib.parse
    email_to   = "amit616biz@gmail.com"
    email_subj = (f"RSI Alerts {fetch_time.strftime('%m/%d/%Y')} – "
                  + (", ".join(r["ticker"] for r in flagged) if flagged else "No Flags"))
    body_lines = [f"RSI Alert Summary – {date_str} {time_str}\n"]
    if oversold:
        body_lines.append("OVERSOLD (RSI < 30):")
        for r in oversold: body_lines.append(f"  {r['ticker']}: {r['rsi']:.2f}")
        body_lines.append("")
    if overbought:
        body_lines.append("OVERBOUGHT (RSI > 70):")
        for r in overbought: body_lines.append(f"  {r['ticker']}: {r['rsi']:.2f}")
        body_lines.append("")
    body_lines += [
        f"Scanned {len(valid)}/{len(results)} tickers · {date_str}",
        "Source: Yahoo Finance · 14-period RSI · Wilder's smoothing",
    ]
    mailto = (f"mailto:{email_to}?subject={urllib.parse.quote(email_subj)}"
              f"&body={urllib.parse.quote(chr(10).join(body_lines))}")

    def chip(r):
        cls = "chip-os" if r["rsi"] < 30 else "chip-ob"
        return f'<div class="{cls}"><b>{r["ticker"]}</b><span>{r["rsi"]:.2f}</span></div>'

    flags_html    = "".join(chip(r) for r in flagged) if flagged else \
                    '<span class="no-flags">✓ No oversold or overbought tickers</span>'
    email_disabled = "" if flagged else " disabled"

    alert_rows_html = ""
    if alerts:
        for a in reversed(alerts[-20:]):
            alert_type = str(a.get("Alert", ""))
            bcls = ("badge-os" if "OVERSOLD"   in alert_type else
                    "badge-ob" if "OVERBOUGHT" in alert_type else "badge-n")
            try:    rsi_val = f"{float(a['RSI']):.2f}"
            except: rsi_val = "–"
            alert_rows_html += f"""<tr>
              <td>{a.get('Date','')}</td><td>{a.get('Time','')}</td>
              <td class="tc">{a.get('Ticker','')}</td>
              <td class="rc">{rsi_val}</td>
              <td><span class="badge {bcls}">{alert_type}</span></td>
            </tr>"""
    else:
        alert_rows_html = ('<tr><td colspan="5" style="color:var(--muted);'
                           'text-align:center;padding:20px">No alerts logged yet</td></tr>')

    rows_json    = json.dumps(results,  default=str)
    history_json = json.dumps(history,  default=str)

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>RSI Scanner – {date_str}</title>
<style>
@import url('https://fonts.googleapis.com/css2?family=Space+Mono:wght@400;700&family=DM+Sans:wght@300;400;500;600&display=swap');
:root{{
  --bg:#0a0c10;--surf:#111318;--surf2:#1a1d25;--bdr:#252933;
  --text:#e8eaf0;--muted:#6b7280;--accent:#4f9eff;
  --red:#ff4d4d;--red-bg:rgba(255,77,77,.1);--red-bd:rgba(255,77,77,.3);
  --yel:#f5c842;--yel-bg:rgba(245,200,66,.1);--yel-bd:rgba(245,200,66,.3);
  --grn:#3d8b5e;
}}
*{{box-sizing:border-box;margin:0;padding:0}}
body{{background:var(--bg);color:var(--text);font-family:'DM Sans',sans-serif;min-height:100vh}}
body::before{{content:'';position:fixed;inset:0;background:repeating-linear-gradient(0deg,transparent,transparent 2px,rgba(0,0,0,.03) 2px,rgba(0,0,0,.03) 4px);pointer-events:none;z-index:9999}}
header{{border-bottom:1px solid var(--bdr);padding:14px 28px;display:flex;align-items:center;justify-content:space-between;background:var(--surf);position:sticky;top:0;z-index:100;gap:12px;flex-wrap:wrap}}
.logo{{font-family:'Space Mono',monospace;font-size:16px;font-weight:700;letter-spacing:2px;color:var(--accent)}}
.logo span{{color:var(--muted);font-weight:400}}
.hmeta{{font-size:10px;color:var(--muted);font-family:'Space Mono',monospace}}
.hlinks{{display:flex;gap:8px}}
.hlink{{font-family:'Space Mono',monospace;font-size:10px;padding:5px 10px;border-radius:4px;border:1px solid var(--bdr);color:var(--muted);text-decoration:none;transition:all .15s}}
.hlink:hover{{border-color:var(--accent);color:var(--accent)}}
.main{{padding:20px 28px;max-width:1300px;margin:0 auto}}
.tabs{{display:flex;gap:0;border-bottom:1px solid var(--bdr);margin-bottom:20px}}
.tab{{font-family:'Space Mono',monospace;font-size:10px;padding:9px 16px;cursor:pointer;color:var(--muted);text-transform:uppercase;letter-spacing:1px;border-bottom:2px solid transparent;transition:all .15s;background:none;border-top:none;border-left:none;border-right:none}}
.tab:hover{{color:var(--text)}}.tab.active{{color:var(--accent);border-bottom-color:var(--accent)}}
.panel{{display:none}}.panel.active{{display:block}}
.stats{{display:grid;grid-template-columns:repeat(4,1fr);gap:12px;margin-bottom:18px}}
.scard{{background:var(--surf);border:1px solid var(--bdr);border-radius:8px;padding:14px 16px}}
.slabel{{font-size:10px;text-transform:uppercase;letter-spacing:1.5px;color:var(--muted);font-family:'Space Mono',monospace;margin-bottom:3px}}
.sval{{font-size:28px;font-family:'Space Mono',monospace;font-weight:700}}
.sval.r{{color:var(--red)}}.sval.y{{color:var(--yel)}}.sval.b{{color:var(--accent)}}.sval.g{{color:var(--grn)}}
.flags{{background:var(--surf);border:1px solid var(--bdr);border-radius:8px;margin-bottom:18px;overflow:hidden}}
.fhdr{{padding:11px 16px;border-bottom:1px solid var(--bdr);display:flex;align-items:center;justify-content:space-between;flex-wrap:wrap;gap:8px}}
.ftitle{{font-family:'Space Mono',monospace;font-size:10px;letter-spacing:1.5px;text-transform:uppercase;color:var(--muted)}}
.hbtns{{display:flex;gap:6px}}
.ebtn{{background:var(--accent);color:#fff;border:none;border-radius:5px;padding:6px 13px;font-family:'Space Mono',monospace;font-size:10px;letter-spacing:1px;cursor:pointer;text-transform:uppercase;text-decoration:none;display:inline-block;transition:opacity .2s}}
.ebtn:hover{{opacity:.85}}.ebtn[disabled]{{opacity:.35;pointer-events:none}}
.sbtn{{background:var(--surf2);color:var(--text);border:1px solid var(--bdr);border-radius:5px;padding:6px 13px;font-family:'Space Mono',monospace;font-size:10px;letter-spacing:1px;cursor:pointer;text-transform:uppercase;text-decoration:none;display:inline-block;transition:all .2s}}
.sbtn:hover{{border-color:var(--accent);color:var(--accent)}}
.chips{{padding:12px 16px;display:flex;flex-wrap:wrap;gap:6px;min-height:46px;align-items:center}}
.chip-os,.chip-ob{{border-radius:4px;padding:3px 8px;font-family:'Space Mono',monospace;font-size:10px;display:flex;align-items:center;gap:5px}}
.chip-os{{background:var(--red-bg);border:1px solid var(--red-bd);color:var(--red)}}
.chip-ob{{background:var(--yel-bg);border:1px solid var(--yel-bd);color:var(--yel)}}
.chip-os span,.chip-ob span{{opacity:.75}}
.no-flags{{color:var(--grn);font-family:'Space Mono',monospace;font-size:12px}}
.ctrl{{display:flex;gap:8px;margin-bottom:12px;align-items:center;flex-wrap:wrap}}
.swrap{{position:relative;flex:1;max-width:240px}}
.si{{position:absolute;left:10px;top:50%;transform:translateY(-50%);color:var(--muted);font-size:12px;pointer-events:none}}
input[type=text]{{background:var(--surf);border:1px solid var(--bdr);border-radius:6px;color:var(--text);font-family:'DM Sans',sans-serif;font-size:13px;padding:7px 9px 7px 29px;width:100%;outline:none;transition:border-color .2s}}
input[type=text]:focus{{border-color:var(--accent)}}
.fbtn{{background:var(--surf);border:1px solid var(--bdr);border-radius:5px;color:var(--muted);font-family:'Space Mono',monospace;font-size:10px;padding:6px 11px;cursor:pointer;text-transform:uppercase;letter-spacing:1px;transition:all .15s}}
.fbtn.a{{border-color:var(--accent);color:var(--accent)}}
.fbtn.ar{{border-color:var(--red);color:var(--red);background:var(--red-bg)}}
.fbtn.ay{{border-color:var(--yel);color:var(--yel);background:var(--yel-bg)}}
.twrap{{background:var(--surf);border:1px solid var(--bdr);border-radius:8px;overflow:hidden}}
table{{width:100%;border-collapse:collapse}}
thead tr{{border-bottom:2px solid var(--bdr);background:var(--surf2)}}
th{{padding:10px 14px;text-align:left;font-family:'Space Mono',monospace;font-size:10px;letter-spacing:1.2px;text-transform:uppercase;color:var(--muted);cursor:pointer;user-select:none;white-space:nowrap}}
th:hover,th.s{{color:var(--accent)}}
tbody tr{{border-bottom:1px solid var(--bdr);transition:background .1s}}
tbody tr:last-child{{border-bottom:none}}
tbody tr:hover{{background:var(--surf2)}}
tbody tr.ro{{background:var(--red-bg)}}tbody tr.ro:hover{{background:rgba(255,77,77,.15)}}
tbody tr.rb{{background:var(--yel-bg)}}tbody tr.rb:hover{{background:rgba(245,200,66,.15)}}
td{{padding:9px 14px;font-size:13px;vertical-align:middle}}
.tc{{font-family:'Space Mono',monospace;font-size:12px;font-weight:700}}
.rc{{font-family:'Space Mono',monospace;font-size:13px;font-weight:700}}
.rc.o{{color:var(--red)}}.rc.b2{{color:var(--yel)}}.rc.n{{color:#aaa}}
.bar{{width:90px;height:5px;background:var(--bdr);border-radius:3px;overflow:hidden;position:relative}}
.bar::after{{content:'';position:absolute;left:50%;top:0;bottom:0;width:1px;background:rgba(255,255,255,.1)}}
.bfill{{height:100%;border-radius:3px;transition:width .3s}}
.badge{{display:inline-flex;align-items:center;border-radius:4px;padding:2px 7px;font-size:9px;font-family:'Space Mono',monospace;font-weight:700;text-transform:uppercase;letter-spacing:.5px}}
.badge.o,.badge-os{{background:var(--red-bg);border:1px solid var(--red-bd);color:var(--red)}}
.badge.b2,.badge-ob{{background:var(--yel-bg);border:1px solid var(--yel-bd);color:var(--yel)}}
.badge.n,.badge-n{{background:transparent;border:1px solid var(--bdr);color:var(--muted)}}
.badge.u{{background:transparent;border:1px solid #333;color:#444}}
.spark{{width:80px;height:28px}}
.hist-grid{{display:grid;grid-template-columns:repeat(auto-fill,minmax(200px,1fr));gap:10px;margin-top:4px}}
.hcard{{background:var(--surf);border:1px solid var(--bdr);border-radius:7px;padding:12px 14px}}
.hcard-ticker{{font-family:'Space Mono',monospace;font-size:11px;font-weight:700;margin-bottom:6px}}
.hcard-rsi{{font-size:22px;font-family:'Space Mono',monospace;font-weight:700}}
.hcard-rsi.o{{color:var(--red)}}.hcard-rsi.b2{{color:var(--yel)}}.hcard-rsi.n{{color:var(--accent)}}
.hcard-meta{{font-size:10px;color:var(--muted);margin-top:2px}}
footer{{text-align:center;padding:14px;color:var(--muted);font-family:'Space Mono',monospace;font-size:10px;letter-spacing:1px;border-top:1px solid var(--bdr);margin-top:22px}}
</style>
</head>
<body>
<header>
  <div class="logo">RSI<span>/MONITOR</span></div>
  <div class="hmeta">14-PERIOD RSI &middot; YAHOO FINANCE &middot; {date_str} {time_str}</div>
  <div class="hlinks">
    <a class="hlink" href="https://github.com/amit616biz/rsi-monitor" target="_blank">⌥ GitHub</a>
    <a class="hlink" href="{spreadsheet_url}" target="_blank">📊 Google Sheet</a>
  </div>
</header>
<div class="main">
  <div class="stats">
    <div class="scard"><div class="slabel">Oversold &lt;30</div><div class="sval r">{len(oversold)}</div></div>
    <div class="scard"><div class="slabel">Overbought &gt;70</div><div class="sval y">{len(overbought)}</div></div>
    <div class="scard"><div class="slabel">Scanned</div><div class="sval b">{len(valid)}/{len(results)}</div></div>
    <div class="scard"><div class="slabel">Neutral</div><div class="sval g">{len(valid)-len(oversold)-len(overbought)}</div></div>
  </div>
  <div class="flags">
    <div class="fhdr">
      <div class="ftitle">⚡ Flagged Tickers</div>
      <div class="hbtns">
        <a class="ebtn" href="{mailto}"{email_disabled}>✉ Email Alerts</a>
        <a class="sbtn" href="{spreadsheet_url}" target="_blank">📊 Open Sheet</a>
      </div>
    </div>
    <div class="chips">{flags_html}</div>
  </div>
  <div class="tabs">
    <button class="tab active" onclick="showTab('dashboard')">Dashboard</button>
    <button class="tab" onclick="showTab('history')">RSI History</button>
    <button class="tab" onclick="showTab('alerts')">Alerts Log</button>
  </div>
  <div class="panel active" id="panel-dashboard">
    <div class="ctrl">
      <div class="swrap"><span class="si">⌕</span>
        <input type="text" id="search" placeholder="Search ticker..." oninput="render()">
      </div>
      <button class="fbtn a" id="fa" onclick="sf('all')">All</button>
      <button class="fbtn" id="fo" onclick="sf('o')">🔴 Oversold</button>
      <button class="fbtn" id="fb" onclick="sf('b')">🟡 Overbought</button>
    </div>
    <div class="twrap">
      <table>
        <thead><tr>
          <th onclick="srt('ticker')">Ticker <span id="sa-ticker">↕</span></th>
          <th onclick="srt('rsi')">RSI (14) <span id="sa-rsi">↓</span></th>
          <th>Bar</th><th>Trend</th>
          <th onclick="srt('condition')">Condition <span id="sa-condition">↕</span></th>
          <th onclick="srt('price')">Price <span id="sa-price">↕</span></th>
        </tr></thead>
        <tbody id="tbody"></tbody>
      </table>
    </div>
  </div>
  <div class="panel" id="panel-history">
    <div class="hist-grid" id="hist-grid"></div>
  </div>
  <div class="panel" id="panel-alerts">
    <div class="twrap">
      <table>
        <thead><tr><th>Date</th><th>Time</th><th>Ticker</th><th>RSI</th><th>Alert</th></tr></thead>
        <tbody>{alert_rows_html}</tbody>
      </table>
    </div>
  </div>
</div>
<footer>RSI MONITOR &middot; github.com/amit616biz/rsi-monitor &middot; YAHOO FINANCE &middot; 14-PERIOD RSI &middot; {date_str}</footer>
<script>
const RAW={rows_json},HISTORY={history_json};
let filt='all',sk='rsi',sd=-1;
function sparkline(ticker){{
  const pts=(HISTORY[ticker]||[]).map(h=>h.rsi).filter(v=>v!=null);
  if(pts.length<2)return'<svg class="spark"></svg>';
  const W=80,H=28,pad=2,mn=Math.min(...pts),mx=Math.max(...pts),rng=mx-mn||1;
  const xs=pts.map((_,i)=>pad+(i/(pts.length-1))*(W-pad*2));
  const ys=pts.map(v=>H-pad-((v-mn)/rng)*(H-pad*2));
  const path=xs.map((x,i)=>(i===0?'M':'L')+x.toFixed(1)+','+ys[i].toFixed(1)).join(' ');
  const last=pts[pts.length-1];
  const col=last<30?'var(--red)':last>70?'var(--yel)':'var(--accent)';
  return `<svg class="spark" viewBox="0 0 ${{W}} ${{H}}"><path d="${{path}}" fill="none" stroke="${{col}}" stroke-width="1.5" stroke-linejoin="round"/><circle cx="${{xs[xs.length-1].toFixed(1)}}" cy="${{ys[ys.length-1].toFixed(1)}}" r="2" fill="${{col}}"/></svg>`;
}}
function cond(r){{return r==null?'u':r<30?'o':r>70?'b2':'n'}}
function condLabel(c){{return c==='o'?'▼ Oversold':c==='b2'?'▲ Overbought':c==='n'?'Neutral':'N/A'}}
function barColor(r){{return r==null?'var(--bdr)':r<30?'var(--red)':r>70?'var(--yel)':'var(--accent)'}}
function render(){{
  const q=document.getElementById('search').value.toUpperCase().trim();
  let rows=[...RAW];
  if(q)rows=rows.filter(d=>d.ticker.includes(q));
  if(filt==='o')rows=rows.filter(d=>d.rsi!=null&&d.rsi<30);
  if(filt==='b')rows=rows.filter(d=>d.rsi!=null&&d.rsi>70);
  const co={{o:0,b2:1,n:2,u:3}};
  rows.sort((a,b)=>{{
    let av=sk==='ticker'?a.ticker:sk==='rsi'?(a.rsi??-1):sk==='price'?(a.price??-1):co[cond(a.rsi)];
    let bv=sk==='ticker'?b.ticker:sk==='rsi'?(b.rsi??-1):sk==='price'?(b.price??-1):co[cond(b.rsi)];
    return av<bv?-sd:av>bv?sd:0;
  }});
  document.getElementById('tbody').innerHTML=rows.map(d=>{{
    const c=cond(d.rsi),rc=c==='o'?'o':c==='b2'?'b2':c==='n'?'n':'';
    const rStr=d.rsi!=null?d.rsi.toFixed(2):'–',pStr=d.price!=null?'$'+d.price.toFixed(2):'–';
    return`<tr class="${{c==='o'?'ro':c==='b2'?'rb':''}}">
      <td class="tc">${{d.ticker}}</td>
      <td class="rc ${{rc}}">${{rStr}}</td>
      <td><div class="bar"><div class="bfill" style="width:${{d.rsi??0}}%;background:${{barColor(d.rsi)}}"></div></div></td>
      <td>${{sparkline(d.ticker)}}</td>
      <td><span class="badge ${{c}}">${{condLabel(c)}}</span></td>
      <td style="color:var(--muted);font-family:'Space Mono',monospace;font-size:11px">${{pStr}}</td>
    </tr>`;
  }}).join('');
}}
function srt(k){{
  if(sk===k)sd*=-1;else{{sk=k;sd=1;}}
  ['ticker','rsi','condition','price'].forEach(x=>{{
    const el=document.getElementById('sa-'+x);
    if(el)el.textContent=x===k?(sd===1?'↑':'↓'):'↕';
    el?.closest('th')?.classList.toggle('s',x===k);
  }});
  render();
}}
function sf(f){{
  filt=f;
  document.getElementById('fa').className='fbtn'+(f==='all'?' a':'');
  document.getElementById('fo').className='fbtn'+(f==='o'?' ar':'');
  document.getElementById('fb').className='fbtn'+(f==='b'?' ay':'');
  render();
}}
function renderHistory(){{
  const grid=document.getElementById('hist-grid');
  grid.innerHTML=RAW.filter(d=>d.rsi!=null).map(d=>{{
    const c=cond(d.rsi),rc=c==='o'?'o':c==='b2'?'b2':'n';
    const hist=HISTORY[d.ticker]||[];
    return`<div class="hcard"><div class="hcard-ticker">${{d.ticker}} ${{sparkline(d.ticker)}}</div><div class="hcard-rsi ${{rc}}">${{d.rsi.toFixed(2)}}</div><div class="hcard-meta">${{hist.length}} data point${{hist.length!==1?'s':''}} · ${{d.condition}}</div></div>`;
  }}).join('')||'<p style="color:var(--muted)">No history yet.</p>';
}}
function showTab(id){{
  document.querySelectorAll('.tab').forEach((t,i)=>t.classList.toggle('active',['dashboard','history','alerts'][i]===id));
  document.querySelectorAll('.panel').forEach(p=>p.classList.toggle('active',p.id==='panel-'+id));
  if(id==='history')renderHistory();
}}
render();
</script>
</body>
</html>"""

# ── Main ───────────────────────────────────────────────────────────────────────
def main():
    parser = argparse.ArgumentParser(description="RSI Monitor — daily RSI scanner")
    parser.add_argument("--no-browser", action="store_true", help="Skip opening browser (for scheduler)")
    args = parser.parse_args()

    print("\n" + "═"*52)
    print("  RSI MONITOR  ·  github.com/amit616biz/rsi-monitor")
    print(f"  {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    print("═"*52)

    config = load_config()

    print("\n[1/5] Connecting to Google Sheets...")
    sh = connect_sheets(config)
    ensure_tabs(sh)
    print(f"  ✓ Connected: {sh.title}")

    print("\n[2/5] Reading tickers...")
    tickers = get_tickers(sh)
    print(f"  ✓ {len(tickers)} active tickers")

    print("\n[3/5] Fetching RSI data from Yahoo Finance...")
    prev_rsi = get_prev_rsi(sh)
    results  = fetch_rsi(tickers)

    print("\n[4/5] Writing to Google Sheets...")
    write_to_sheets(sh, results, prev_rsi)

    print("\n[5/5] Building HTML dashboard...")
    history         = get_history(sh)
    alerts          = get_alerts(sh)
    fetch_time      = datetime.now()
    spreadsheet_url = f"https://docs.google.com/spreadsheets/d/{config['spreadsheet_id']}"
    html            = build_html(results, history, alerts, spreadsheet_url, fetch_time)

    out_dir   = Path(__file__).parent
    html_path = out_dir / f"dashboard_{fetch_time.strftime('%Y%m%d')}.html"
    html_path.write_text(html, encoding="utf-8")
    (out_dir / "dashboard_latest.html").write_text(html, encoding="utf-8")
    print(f"  ✓ Saved: {html_path.name}")

    if not args.no_browser:
        webbrowser.open(f"file://{html_path.resolve()}")
        print("  ✓ Opened in browser")

    v   = [r for r in results if r.get("rsi") is not None]
    os_ = [r for r in v if r["rsi"] < 30]
    ob_ = [r for r in v if r["rsi"] > 70]
    print(f"\n{'═'*52}")
    print(f"  ✅  Loaded: {len(v)}/{len(results)}  |  Oversold: {len(os_)}  |  Overbought: {len(ob_)}")
    print("═"*52 + "\n")

if __name__ == "__main__":
    main()
