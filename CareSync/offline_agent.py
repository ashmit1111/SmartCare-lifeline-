"""
CareSync+ Offline Notification Agent
=====================================
Run this in a SEPARATE console window alongside run.py.
Works 100% OFFLINE — reads local SQLite, fires Windows toast
notifications + sound alarms. No internet required.

Usage:
    python offline_agent.py

Install dependencies (once):
    pip install win10toast apscheduler
"""

import sqlite3
import os
import sys
import time
import threading
import logging
from datetime import datetime, timedelta
from apscheduler.schedulers.blocking import BlockingScheduler

logging.basicConfig(level=logging.WARNING)

# ── Try Windows-specific libs ─────────────────────────────────────────────────
try:
    from win10toast import ToastNotifier
    TOAST_OK = True
    toaster  = ToastNotifier()
except ImportError:
    TOAST_OK = False
    toaster  = None
    print("[!] win10toast not installed. Run: pip install win10toast")

try:
    import winsound
    SOUND_OK = True
except ImportError:
    SOUND_OK = False

# ── Config ────────────────────────────────────────────────────────────────────
DB_PATH        = os.path.join(os.path.dirname(__file__), 'local_db', 'caresync_local.db')
SCAN_INTERVAL  = 60   # seconds
_fired: set   = set() # track fired notifications this session


# ── Console banner ────────────────────────────────────────────────────────────
BANNER = """
  ____               ____                  _   _
 / ___|__ _ _ __ ___/ ___| _   _ _ __   __| | | |
| |   / _` | '__/ _ \\___ \\| | | | '_ \\ / _` | | |
| |__| (_| | | |  __/___) | |_| | | | | (_| | |_|
 \\____\\__,_|_|  \\___|____/ \\__, |_| |_|\\__,_| (_)
                            |___/
         Offline Notification Agent  v2.0
"""

def log(level, msg):
    ts    = datetime.now().strftime('%H:%M:%S')
    icons = {'INFO':'●','ALERT':'🔔','ALARM':'🚨','MED':'💊',
             'MISSED':'⚠️ ','OK':'✓','ERROR':'✗','ESCALATION':'🚨'}
    icon  = icons.get(level, '●')
    print(f"  [{ts}] {icon}  {msg}")


# ── Sound helpers ─────────────────────────────────────────────────────────────

def beep_normal():
    if SOUND_OK:
        winsound.Beep(880, 300)
    else:
        print('\a')

def beep_urgent():
    if SOUND_OK:
        for f in [1000, 1200, 1000, 1200]:
            winsound.Beep(f, 200)
            time.sleep(0.05)
    else:
        for _ in range(4): print('\a'); time.sleep(0.1)

def alarm_emergency():
    def _run():
        if SOUND_OK:
            for _ in range(6):
                winsound.Beep(1500, 400)
                time.sleep(0.1)
                winsound.Beep(800, 400)
                time.sleep(0.1)
        else:
            for _ in range(10): print('\a'); time.sleep(0.15)
    threading.Thread(target=_run, daemon=True).start()


# ── Toast helper ──────────────────────────────────────────────────────────────

def toast(title, message, duration=8):
    if not TOAST_OK:
        log('INFO', f"[TOAST] {title}: {message}")
        return
    def _show():
        try:
            toaster.show_toast(title, message, duration=duration, threaded=False)
        except Exception as e:
            log('ERROR', f"Toast failed: {e}")
    threading.Thread(target=_show, daemon=True).start()


# ── DB helpers ────────────────────────────────────────────────────────────────

def get_db():
    if not os.path.exists(DB_PATH):
        return None
    try:
        return sqlite3.connect(DB_PATH)
    except Exception as e:
        log('ERROR', f"DB connect failed: {e}")
        return None


def fetch_upcoming():
    conn = get_db()
    if not conn: return []
    try:
        now  = datetime.utcnow()
        soon = now + timedelta(hours=25)
        cur  = conn.cursor()
        cur.execute("""
            SELECT a.id, a.datetime, a.priority, a.acknowledged, a.status, a.reason,
                   u.name, u.phone,
                   u.emergency_contact_1_name, u.emergency_contact_1_phone,
                   u.emergency_contact_2_name, u.emergency_contact_2_phone,
                   du.name AS doctor_name, d.specialization
            FROM appointments a
            JOIN users u     ON u.id    = a.patient_id
            JOIN doctors d   ON d.id    = a.doctor_id
            JOIN users du    ON du.id   = d.user_id
            WHERE a.datetime BETWEEN ? AND ?
              AND a.status = 'Scheduled'
            ORDER BY a.datetime
        """, (now.isoformat(), soon.isoformat()))
        cols = [c[0] for c in cur.description]
        return [dict(zip(cols, r)) for r in cur.fetchall()]
    except Exception as e:
        log('ERROR', f"Upcoming query failed: {e}")
        return []
    finally:
        conn.close()


def fetch_missed():
    conn = get_db()
    if not conn: return []
    try:
        now = datetime.utcnow()
        cur = conn.cursor()
        cur.execute("""
            SELECT a.id, a.datetime, a.priority, u.name, du.name AS doctor_name
            FROM appointments a
            JOIN users u   ON u.id  = a.patient_id
            JOIN doctors d ON d.id  = a.doctor_id
            JOIN users du  ON du.id = d.user_id
            WHERE a.datetime < ? AND a.status = 'Scheduled'
        """, (now.isoformat(),))
        cols = [c[0] for c in cur.description]
        return [dict(zip(cols, r)) for r in cur.fetchall()]
    except Exception as e:
        log('ERROR', f"Missed query: {e}")
        return []
    finally:
        conn.close()


def mark_missed(appt_id):
    conn = get_db()
    if not conn: return
    try:
        conn.execute("UPDATE appointments SET status='Missed' WHERE id=?", (appt_id,))
        conn.commit()
    except Exception as e:
        log('ERROR', f"mark_missed {appt_id}: {e}")
    finally:
        conn.close()


def fetch_medicines():
    conn = get_db()
    if not conn: return []
    try:
        cur = conn.cursor()
        cur.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='medicine_reminders'")
        if not cur.fetchone(): return []

        now  = datetime.utcnow()
        soon = now + timedelta(minutes=6)
        today_str = now.strftime('%Y-%m-%d')

        cur.execute("""
            SELECT mr.id, mr.medicine_name, mr.dosage, mr.reminder_time,
                   mr.notes, mr.frequency, u.name AS patient_name
            FROM medicine_reminders mr
            JOIN users u ON u.id = mr.patient_id
            WHERE mr.reminder_time BETWEEN ? AND ?
              AND mr.active = 1
              AND (mr.last_sent IS NULL OR date(mr.last_sent) < ?)
        """, (now.isoformat(), soon.isoformat(), today_str))
        cols = [c[0] for c in cur.description]
        return [dict(zip(cols, r)) for r in cur.fetchall()]
    except Exception as e:
        log('ERROR', f"Medicine query: {e}")
        return []
    finally:
        conn.close()


def mark_medicine_sent(med_id):
    conn = get_db()
    if not conn: return
    try:
        conn.execute("UPDATE medicine_reminders SET last_sent=? WHERE id=?",
                     (datetime.utcnow().isoformat(), med_id))
        conn.commit()
    except Exception as e:
        log('ERROR', f"mark_medicine_sent {med_id}: {e}")
    finally:
        conn.close()


# ── Key helpers ───────────────────────────────────────────────────────────────

def key(appt_id, tag):
    return f"appt_{appt_id}_{tag}"


# ── Main check functions ──────────────────────────────────────────────────────

def check_appointments():
    now = datetime.utcnow()

    # ── Upcoming reminders ────────────────────────────────────────────────────
    for a in fetch_upcoming():
        appt_dt  = datetime.fromisoformat(a['datetime'])
        mins     = (appt_dt - now).total_seconds() / 60
        priority = a['priority']
        pname    = a['name']
        dname    = a['doctor_name']
        dt_str   = appt_dt.strftime('%b %d at %I:%M %p')

        # ── T-24h ──────────────────────────────────────────────────────────
        if 1400 <= mins <= 1460:
            k = key(a['id'], '24h')
            if k not in _fired:
                _fired.add(k)
                toast(
                    f"CareSync+ Reminder [{priority}]",
                    f"Hi {pname}! Appointment with Dr. {dname} TOMORROW at {appt_dt.strftime('%I:%M %p')}. Please prepare.",
                    duration=10
                )
                beep_normal() if priority == 'Normal' else beep_urgent()
                log('ALERT', f"24hr → {pname} | Dr. {dname} | {dt_str} [{priority}]")

        # ── T-1h ───────────────────────────────────────────────────────────
        elif 55 <= mins <= 65:
            k = key(a['id'], '1h')
            if k not in _fired:
                _fired.add(k)
                toast(
                    f"CareSync+ — 1 Hour Left! [{priority}]",
                    f"{pname}, your appointment with Dr. {dname} is in 1 HOUR at {appt_dt.strftime('%I:%M %p')}. Leave now!",
                    duration=12
                )
                beep_urgent()
                log('ALERT', f"1hr   → {pname} | Dr. {dname} | {dt_str} [{priority}]")

        # ── T-15min ────────────────────────────────────────────────────────
        elif 10 <= mins <= 20:
            k = key(a['id'], '15m')
            if k not in _fired:
                _fired.add(k)
                toast(
                    f"⚠️ CareSync+ — 15 Minutes! [{priority}]",
                    f"URGENT: {pname}, appointment with Dr. {dname} in 15 MINUTES! Head to reception now.",
                    duration=15
                )
                beep_urgent()
                log('ALARM', f"15min → {pname} | Dr. {dname} | {dt_str} [{priority}]")

        # ── Emergency escalation ───────────────────────────────────────────
        if priority in ('High', 'Emergency') and not a['acknowledged'] and 0 <= mins <= 30:
            k = key(a['id'], 'esc')
            if k not in _fired:
                _fired.add(k)
                alarm_emergency()
                toast(
                    "🚨 CareSync+ EMERGENCY ESCALATION",
                    f"{pname} has UNACKNOWLEDGED {priority} appointment with Dr. {dname} in {int(mins)} min! Check on them NOW.",
                    duration=20
                )
                log('ESCALATION', f"ALARM → {pname} | {priority} | {int(mins)} min left")

                # Print emergency contacts
                print()
                print("  " + "─"*56)
                print(f"  🚨  EMERGENCY — CALL THESE CONTACTS NOW:")
                if a['emergency_contact_1_name']:
                    print(f"       1. {a['emergency_contact_1_name']} → {a['emergency_contact_1_phone']}")
                if a['emergency_contact_2_name']:
                    print(f"       2. {a['emergency_contact_2_name']} → {a['emergency_contact_2_phone']}")
                print("  " + "─"*56)
                print()

    # ── Missed appointments ───────────────────────────────────────────────────
    for m in fetch_missed():
        k = key(m['id'], 'missed')
        if k not in _fired:
            _fired.add(k)
            mark_missed(m['id'])
            toast(
                "CareSync+ — Appointment Missed",
                f"{m['name']} MISSED appointment with Dr. {m['doctor_name']}. Priority: {m['priority']}. Please reschedule.",
                duration=12
            )
            beep_urgent()
            log('MISSED', f"{m['name']} | Dr. {m['doctor_name']} | {m['priority']}")


def check_medicines():
    for med in fetch_medicines():
        k = f"med_{med['id']}_{datetime.utcnow().strftime('%Y%m%d_%H')}"
        if k not in _fired:
            _fired.add(k)
            toast(
                "💊 CareSync+ — Medicine Time!",
                f"{med['patient_name']}, time to take {med['medicine_name']} ({med['dosage'] or 'as prescribed'})."
                + (f" {med['notes']}" if med['notes'] else ''),
                duration=12
            )
            beep_normal()
            mark_medicine_sent(med['id'])
            log('MED', f"{med['patient_name']} | {med['medicine_name']} {med['dosage']}")


def heartbeat():
    db_ok = '✓ FOUND' if os.path.exists(DB_PATH) else '✗ NOT FOUND'
    log('OK', f"Agent alive | DB: {db_ok} | Fired: {len(_fired)} notifications this session")


# ── Entry point ───────────────────────────────────────────────────────────────

def main():
    print(BANNER)
    print(f"  Database      : {DB_PATH}")
    print(f"  Scan interval : every {SCAN_INTERVAL} seconds")
    print(f"  Toast support : {'YES ✓' if TOAST_OK else 'NO ✗ (pip install win10toast)'}")
    print(f"  Sound support : {'YES ✓' if SOUND_OK else 'NO ✗ (Windows only)'}")
    print()
    print("  " + "="*56)
    print("  Press Ctrl+C to stop.")
    print("  " + "="*56)
    print()

    if not os.path.exists(DB_PATH):
        log('ERROR', "Database not found!")
        log('INFO',  "Start run.py first (it creates the DB), then restart this agent.")
        input("\n  Press Enter to exit...")
        sys.exit(1)

    log('INFO', "Initial scan starting...")
    check_appointments()
    check_medicines()
    heartbeat()

    scheduler = BlockingScheduler(timezone='UTC')
    scheduler.add_job(check_appointments, 'interval', seconds=SCAN_INTERVAL, id='appts')
    scheduler.add_job(check_medicines,    'interval', seconds=SCAN_INTERVAL, id='meds')
    scheduler.add_job(heartbeat,          'interval', minutes=5,             id='hb')

    try:
        scheduler.start()
    except (KeyboardInterrupt, SystemExit):
        print()
        log('INFO', "Agent stopped. Goodbye.")


if __name__ == '__main__':
    main()
