#!/usr/bin/env python3
"""
setup.py — One-time setup for RSI Monitor
Run this ONCE to configure Google Sheets and the daily scheduler.
"""

import json, sys, subprocess, os, webbrowser, platform
from pathlib import Path

CONFIG_FILE = Path(__file__).parent / "config.json"

def pip_install(*pkgs):
    subprocess.check_call([sys.executable, "-m", "pip", "install", *pkgs, "-q"])

try:
    import gspread
    from google.oauth2.service_account import Credentials
except ImportError:
    print("Installing dependencies..."); pip_install("gspread", "google-auth")
    import gspread
    from google.oauth2.service_account import Credentials

SCOPES = [
    "https://spreadsheets.google.com/feeds",
    "https://www.googleapis.com/auth/spreadsheets",
    "https://www.googleapis.com/auth/drive",
]

def ask(prompt, default=None):
    suffix = f" [{default}]" if default else ""
    val = input(f"{prompt}{suffix}: ").strip()
    return val or default

def main():
    print("""
╔══════════════════════════════════════════════════════════╗
║         RSI MONITOR — ONE-TIME SETUP                    ║
║         github.com/amit616biz/rsi-monitor               ║
╚══════════════════════════════════════════════════════════╝
""")

    if CONFIG_FILE.exists():
        if ask("config.json already exists. Reconfigure?", "no").lower() not in ("yes","y"):
            print("Skipped."); return

    script_dir  = Path(__file__).parent.resolve()
    script_path = script_dir / "rsi_scanner.py"
    python_path = sys.executable

    # ── Step 1: Google Cloud ──────────────────────────────────────────────────
    print("""
STEP 1 — Google Cloud Project & Service Account
────────────────────────────────────────────────
Opening Google Cloud Console in your browser...

  1. Select a project → New Project  →  Name: RSI-Monitor  →  Create
  2. APIs & Services → Library → Enable:
       • Google Sheets API
       • Google Drive API
  3. APIs & Services → Credentials → + Create Credentials → Service Account
       Name: rsi-monitor-sa  →  Create & Continue  →  Done
  4. Click your service account → Keys tab → Add Key → JSON → Create
       (A JSON file downloads — move it into this folder)
""")
    webbrowser.open("https://console.cloud.google.com/apis/credentials")
    input("  Press Enter once you've downloaded the service account JSON key...")

    # Auto-detect JSON in directory
    json_files = [f for f in script_dir.glob("*.json") if f.name != "config.json"]
    if json_files:
        print(f"\n  Found {len(json_files)} JSON file(s) in {script_dir}:")
        for i, f in enumerate(json_files): print(f"    [{i+1}] {f.name}")
        sa_path = str(json_files[int(ask("  Which file?", "1")) - 1])
    else:
        sa_path = ask("\n  Full path to service account JSON")

    try:
        with open(sa_path) as f: sa_data = json.load(f)
        client_email = sa_data.get("client_email", "")
        print(f"\n  ✓ Service account: {client_email}")
    except Exception as e:
        print(f"\n  ❌ Could not read JSON: {e}"); sys.exit(1)

    # ── Step 2: Create Spreadsheet ────────────────────────────────────────────
    print("""
STEP 2 — Create the Google Sheet
──────────────────────────────────
  1. Click the link to create a new spreadsheet
  2. Name it: RSI Monitor
  3. Copy the ID from the URL:
     https://docs.google.com/spreadsheets/d/ >>>SPREADSHEET_ID<<< /edit
""")
    webbrowser.open("https://sheets.google.com/create")
    spreadsheet_id = ask("  Paste the Spreadsheet ID")

    # ── Step 3: Share sheet ───────────────────────────────────────────────────
    print(f"""
STEP 3 — Share the Sheet with your Service Account
────────────────────────────────────────────────────
  1. Open your RSI Monitor spreadsheet (opening now...)
  2. Click Share (top right)
  3. Add this email with Editor access:
       👉  {client_email}
""")
    webbrowser.open(f"https://docs.google.com/spreadsheets/d/{spreadsheet_id}")
    input("  Press Enter after sharing the sheet...")

    # ── Test connection ───────────────────────────────────────────────────────
    print("\n  Testing Google Sheets connection...")
    try:
        creds = Credentials.from_service_account_file(sa_path, scopes=SCOPES)
        gc    = gspread.authorize(creds)
        sh    = gc.open_by_key(spreadsheet_id)
        print(f"  ✓ Connected to: {sh.title}")
    except Exception as e:
        print(f"  ❌ Connection failed: {e}")
        print("     Make sure you shared the sheet with the service account email.")
        sys.exit(1)

    # ── Save config ───────────────────────────────────────────────────────────
    config = {
        "service_account_json":   sa_path,
        "spreadsheet_id":         spreadsheet_id,
        "spreadsheet_url":        f"https://docs.google.com/spreadsheets/d/{spreadsheet_id}",
        "email_to":               "amit616biz@gmail.com",
        "rsi_period":             14,
        "oversold_threshold":     30,
        "overbought_threshold":   70,
    }
    with open(CONFIG_FILE, "w") as f:
        json.dump(config, f, indent=2)
    print(f"  ✓ Saved: {CONFIG_FILE}")

    # ── Step 4: Scheduler ─────────────────────────────────────────────────────
    print("""
STEP 4 — Daily Scheduler (4:30 PM weekdays)
────────────────────────────────────────────""")

    system = platform.system()

    if system == "Darwin":
        plist_content = f"""<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key><string>com.rsi.monitor</string>
  <key>ProgramArguments</key>
  <array>
    <string>{python_path}</string>
    <string>{script_path}</string>
    <string>--no-browser</string>
  </array>
  <key>StartCalendarInterval</key>
  <dict>
    <key>Hour</key><integer>16</integer>
    <key>Minute</key><integer>30</integer>
  </dict>
  <key>StandardOutPath</key><string>{script_dir}/rsi_scanner.log</string>
  <key>StandardErrorPath</key><string>{script_dir}/rsi_scanner_error.log</string>
</dict>
</plist>"""
        plist_path = Path.home() / "Library/LaunchAgents/com.rsi.monitor.plist"
        plist_path.write_text(plist_content)
        print(f"  ✓ Created: {plist_path}")
        print(f"\n  To activate:")
        print(f"    launchctl load {plist_path}")
        print(f"  To stop:")
        print(f"    launchctl unload {plist_path}")

    elif system == "Linux":
        cron = f"30 16 * * 1-5 {python_path} {script_path} --no-browser >> {script_dir}/rsi_scanner.log 2>&1"
        print(f"\n  Run:  crontab -e")
        print(f"  Add:  {cron}")

    elif system == "Windows":
        bat = f'@echo off\n"{python_path}" "{script_path}" --no-browser >> "{script_dir}\\rsi_scanner.log" 2>&1\n'
        bat_path = script_dir / "run_rsi_monitor.bat"
        bat_path.write_text(bat)
        print(f"  ✓ Created: {bat_path}")
        print("  Open Task Scheduler → Create Basic Task → Daily 4:30 PM")
        print(f"  Action: Start a program → {bat_path}")

    print(f"""
╔══════════════════════════════════════════════════════════╗
║                ✅  SETUP COMPLETE                       ║
╚══════════════════════════════════════════════════════════╝

  Test run now:
    python rsi_scanner.py

  Files created:
    Config:    {CONFIG_FILE}
    Log:       {script_dir}/rsi_scanner.log
    Dashboard: {script_dir}/dashboard_latest.html
    Repo:      https://github.com/amit616biz/rsi-monitor
""")

if __name__ == "__main__":
    main()
