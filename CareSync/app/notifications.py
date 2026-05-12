import smtplib
import logging
import requests
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from flask import current_app

logger = logging.getLogger(__name__)


# ── SMS via MSG91 ─────────────────────────────────────────────────────────────

def send_sms_msg91(to_phone: str, message: str) -> bool:
    api_key   = current_app.config.get('MSG91_API_KEY', '')
    sender_id = current_app.config.get('MSG91_SENDER', 'CRSYNC')

    if not api_key:
        logger.warning("MSG91 API key not configured – skipping SMS.")
        return False

    # Remove +, spaces — MSG91 needs 91XXXXXXXXXX format
    phone = to_phone.replace('+', '').replace(' ', '').replace('-', '')
    if not phone.startswith('91') and len(phone) == 10:
        phone = '91' + phone

    try:
        resp = requests.post(
            "https://api.msg91.com/api/v5/flow/",
            headers={
                "authkey":      api_key,
                "Content-Type": "application/json"
            },
            json={
                "sender":    sender_id,
                "short_url": "0",
                "mobiles":   phone,
                "message":   message
            },
            timeout=10
        )
        if resp.status_code == 200:
            logger.info(f"MSG91 SMS sent to {phone}")
            return True
        else:
            logger.error(f"MSG91 error {resp.status_code}: {resp.text}")
            return False
    except Exception as e:
        logger.error(f"MSG91 exception: {e}")
        return False


# ── SMS via Twilio ────────────────────────────────────────────────────────────

def send_sms_twilio(to_phone: str, message: str) -> bool:
    sid   = current_app.config.get('TWILIO_SID', '')
    auth  = current_app.config.get('TWILIO_AUTH', '')
    from_ = current_app.config.get('TWILIO_PHONE', '')

    if not sid or not auth or not from_:
        logger.warning("Twilio credentials not configured – skipping SMS.")
        return False

    try:
        from twilio.rest import Client
        client = Client(sid, auth)
        client.messages.create(body=message, from_=from_, to=to_phone)
        logger.info(f"Twilio SMS sent to {to_phone}")
        return True
    except Exception as e:
        logger.error(f"Twilio exception: {e}")
        return False


# ── Unified SMS sender ────────────────────────────────────────────────────────

def send_sms(to_phone: str, message: str) -> bool:
    """Send SMS using configured provider (msg91 or twilio)."""
    if not to_phone:
        return False
    provider = current_app.config.get('SMS_PROVIDER', 'msg91')
    if provider == 'twilio':
        return send_sms_twilio(to_phone, message)
    return send_sms_msg91(to_phone, message)


# ── Email via Gmail SMTP ──────────────────────────────────────────────────────

def send_email(to_email: str, subject: str, body_html: str) -> bool:
    smtp_email    = current_app.config.get('SMTP_EMAIL', '')
    smtp_password = current_app.config.get('SMTP_PASSWORD', '')

    if not smtp_email or not smtp_password:
        logger.warning("SMTP credentials not configured – skipping email.")
        return False

    try:
        msg            = MIMEMultipart('alternative')
        msg['Subject'] = subject
        msg['From']    = smtp_email
        msg['To']      = to_email
        msg.attach(MIMEText(body_html, 'html'))

        with smtplib.SMTP('smtp.gmail.com', 587) as server:
            server.ehlo()
            server.starttls()
            server.login(smtp_email, smtp_password)
            server.sendmail(smtp_email, to_email, msg.as_string())

        logger.info(f"Email sent to {to_email}")
        return True
    except Exception as e:
        logger.error(f"Email failed to {to_email}: {e}")
        return False


# ── SMS Templates ─────────────────────────────────────────────────────────────

def sms_booking_confirmed(patient_name, doctor_name, appt_dt, priority, reason):
    return (
        f"[CareSync+] Booking Confirmed!\n"
        f"Dear {patient_name},\n"
        f"Appointment booked:\n"
        f"Doctor  : Dr. {doctor_name}\n"
        f"Date    : {appt_dt}\n"
        f"Priority: {priority}\n"
        f"Reason  : {reason or 'General'}\n"
        f"Arrive 10 mins early with reports.\n"
        f"- CareSync+ Health System"
    )

def sms_24hr_reminder(patient_name, doctor_name, appt_time, priority):
    return (
        f"[CareSync+] REMINDER - Tomorrow\n"
        f"Dear {patient_name},\n"
        f"Appointment TOMORROW:\n"
        f"Doctor  : Dr. {doctor_name}\n"
        f"Time    : {appt_time}\n"
        f"Priority: {priority}\n"
        f"Please acknowledge on CareSync+.\n"
        f"- CareSync+ Health System"
    )

def sms_1hr_reminder(patient_name, doctor_name, appt_time):
    return (
        f"[CareSync+] 1 HOUR LEFT!\n"
        f"Dear {patient_name},\n"
        f"Your appointment with Dr. {doctor_name} "
        f"is in 1 HOUR at {appt_time}.\n"
        f"Please leave now. Carry your reports.\n"
        f"- CareSync+ Health System"
    )

def sms_missed(patient_name, doctor_name, appt_dt):
    return (
        f"[CareSync+] Appointment MISSED\n"
        f"Dear {patient_name},\n"
        f"You missed your appointment with "
        f"Dr. {doctor_name} on {appt_dt}.\n"
        f"Please rebook at: caresync.local/book\n"
        f"- CareSync+ Health System"
    )

def sms_escalation(patient_name, contact_name, doctor_name, appt_dt, priority):
    return (
        f"[CareSync+ ALERT]\n"
        f"Dear {contact_name},\n"
        f"{patient_name} has an UNACKNOWLEDGED "
        f"{priority} appointment:\n"
        f"Dr. {doctor_name} at {appt_dt}.\n"
        f"Please check on them IMMEDIATELY!\n"
        f"- CareSync+ Emergency Alert"
    )

def sms_medicine(patient_name, medicine_name, dosage, notes):
    return (
        f"[CareSync+] Medicine Reminder\n"
        f"Dear {patient_name},\n"
        f"Time to take: {medicine_name}\n"
        f"Dosage: {dosage}\n"
        f"{('Note: ' + notes) if notes else ''}\n"
        f"Do NOT skip your dose!\n"
        f"- CareSync+ Health System"
    )

def sms_cancelled(patient_name, doctor_name, appt_dt, hospital_phone):
    return (
        f"[CareSync+] Appointment Cancelled\n"
        f"Dear {patient_name},\n"
        f"Your appointment with Dr. {doctor_name} "
        f"on {appt_dt} has been cancelled.\n"
        f"Rebook: caresync.local/book\n"
        f"Help: {hospital_phone}\n"
        f"- CareSync+ Health System"
    )

def sms_rescheduled(patient_name, doctor_name, old_dt, new_dt):
    return (
        f"[CareSync+] Appointment Rescheduled\n"
        f"Dear {patient_name},\n"
        f"Dr. {doctor_name} appointment rescheduled:\n"
        f"OLD: {old_dt}\n"
        f"NEW: {new_dt}\n"
        f"Please update your schedule.\n"
        f"- CareSync+ Health System"
    )

def sms_welcome(patient_name, email, temp_password):
    return (
        f"[CareSync+] Welcome!\n"
        f"Dear {patient_name},\n"
        f"Your account is ready.\n"
        f"Email: {email}\n"
        f"Temp Password: {temp_password}\n"
        f"Login: caresync.local\n"
        f"Change password after first login!\n"
        f"- CareSync+ Health System"
    )


# ── Email Templates ───────────────────────────────────────────────────────────

def email_reminder(patient_name, doctor_name, appt_dt, priority, spec):
    priority_color = {
        'Emergency': '#ef4444',
        'High':      '#f59e0b',
        'Normal':    '#10b981'
    }.get(priority, '#10b981')

    subject = f"[CareSync+] Reminder: {priority} appointment – {appt_dt}"
    body = f"""
    <div style="font-family:sans-serif;max-width:540px;margin:auto;
      padding:28px;border:1px solid #1e2e44;border-radius:14px;background:#0f1520;color:#e2e8f0">
      <div style="font-size:22px;font-weight:700;color:#06b6d4;margin-bottom:4px">CareSync+</div>
      <div style="font-size:12px;color:#64748b;margin-bottom:24px">Your Intelligent Healthcare Companion</div>

      <h2 style="font-size:18px;margin-bottom:16px">Appointment Reminder</h2>
      <p style="color:#94a3b8;margin-bottom:20px">Dear <strong style="color:#e2e8f0">{patient_name}</strong>,</p>
      <p style="color:#94a3b8;margin-bottom:20px">This is a reminder for your upcoming appointment:</p>

      <table style="width:100%;border-collapse:collapse;margin-bottom:20px">
        <tr style="border-bottom:1px solid #1e2e44">
          <td style="padding:10px;color:#64748b;width:120px">Doctor</td>
          <td style="padding:10px;font-weight:600">Dr. {doctor_name}</td>
        </tr>
        <tr style="border-bottom:1px solid #1e2e44;background:#141d2b">
          <td style="padding:10px;color:#64748b">Specialization</td>
          <td style="padding:10px">{spec}</td>
        </tr>
        <tr style="border-bottom:1px solid #1e2e44">
          <td style="padding:10px;color:#64748b">Date & Time</td>
          <td style="padding:10px;font-weight:600">{appt_dt}</td>
        </tr>
        <tr style="background:#141d2b">
          <td style="padding:10px;color:#64748b">Priority</td>
          <td style="padding:10px">
            <span style="background:{priority_color};color:#fff;padding:3px 12px;
              border-radius:999px;font-size:12px;font-weight:700">{priority}</span>
          </td>
        </tr>
      </table>

      <div style="background:#1a2538;border:1px solid #1e2e44;border-radius:10px;
        padding:14px;margin-bottom:20px;font-size:13px;color:#94a3b8">
        📋 Please carry your previous medical reports and prescriptions.<br>
        ⏰ Arrive at least 10 minutes before your appointment time.
      </div>

      <a href="http://localhost:5000/dashboard"
        style="display:inline-block;background:#3b82f6;color:#fff;
        padding:10px 24px;border-radius:8px;text-decoration:none;font-weight:600">
        Acknowledge Appointment →
      </a>

      <hr style="border:none;border-top:1px solid #1e2e44;margin:24px 0">
      <div style="color:#4a6280;font-size:12px">
        CareSync+ Health System — Automated Reminder<br>
        Do not reply to this email.
      </div>
    </div>"""
    return subject, body
