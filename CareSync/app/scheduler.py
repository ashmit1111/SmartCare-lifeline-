from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.interval import IntervalTrigger
from datetime import datetime, timedelta
import logging

logger = logging.getLogger(__name__)
_scheduler = None


def start_scheduler(app):
    global _scheduler
    if _scheduler and _scheduler.running:
        return

    _scheduler = BackgroundScheduler()
    _scheduler.add_job(
        func=lambda: run_reminder_check(app),
        trigger=IntervalTrigger(minutes=15),
        id='reminder_check',
        replace_existing=True
    )
    _scheduler.add_job(
        func=lambda: run_medicine_check(app),
        trigger=IntervalTrigger(minutes=5),
        id='medicine_check',
        replace_existing=True
    )
    _scheduler.start()
    logger.info("CareSync+ Scheduler started.")


# ── Appointment reminders ─────────────────────────────────────────────────────

def run_reminder_check(app):
    with app.app_context():
        from app.models import Appointment, Reminder, User, Doctor
        from app import db
        from app.notifications import (
            send_email, send_sms,
            email_reminder,
            sms_24hr_reminder, sms_escalation, sms_missed
        )

        now          = datetime.utcnow()
        window_end   = now + timedelta(hours=25)

        upcoming = Appointment.query.filter(
            Appointment.datetime.between(now, window_end),
            Appointment.status == 'Scheduled'
        ).all()

        for appt in upcoming:
            patient        = User.query.get(appt.patient_id)
            doctor_profile = Doctor.query.get(appt.doctor_id)
            if not patient or not doctor_profile:
                continue

            doctor_user = User.query.get(doctor_profile.user_id)
            doctor_name = doctor_user.name if doctor_user else 'Your Doctor'
            appt_dt_str = appt.datetime.strftime('%b %d, %Y at %I:%M %p')

            # ── T-24h email reminder ──────────────────────────────────────
            already_sent = Reminder.query.filter_by(
                appointment_id=appt.id,
                is_escalation=False,
                sent_status=True
            ).first()

            if not already_sent:
                subject, body = email_reminder(
                    patient.name, doctor_name,
                    appt_dt_str, appt.priority,
                    doctor_profile.specialization
                )
                email_ok = send_email(patient.email, subject, body)

                # Also send SMS
                sms_msg = sms_24hr_reminder(
                    patient.name, doctor_name,
                    appt.datetime.strftime('%I:%M %p'),
                    appt.priority
                )
                sms_ok = send_sms(patient.phone, sms_msg)

                reminder = Reminder(
                    appointment_id=appt.id,
                    scheduled_time=now,
                    channel='email+sms',
                    sent_status=email_ok or sms_ok,
                    sent_at=now if (email_ok or sms_ok) else None
                )
                db.session.add(reminder)
                db.session.commit()
                logger.info(f"24h reminder for appt {appt.id} — "
                            f"email:{email_ok} sms:{sms_ok}")

            # ── Escalation for High/Emergency ─────────────────────────────
            if appt.priority in ('High', 'Emergency') and not appt.acknowledged:
                sent_reminder = Reminder.query.filter_by(
                    appointment_id=appt.id,
                    is_escalation=False,
                    sent_status=True
                ).first()

                if sent_reminder and sent_reminder.sent_at:
                    hours_since = (now - sent_reminder.sent_at).total_seconds() / 3600
                    already_escalated = Reminder.query.filter_by(
                        appointment_id=appt.id,
                        is_escalation=True,
                        sent_status=True
                    ).first()

                    if hours_since >= 2 and not already_escalated:
                        _send_escalation(appt, patient, doctor_name,
                                         appt_dt_str, now, db)

        # ── Mark missed ───────────────────────────────────────────────────
        missed = Appointment.query.filter(
            Appointment.datetime < now,
            Appointment.status == 'Scheduled'
        ).all()

        for appt in missed:
            appt.status = 'Missed'
            patient = User.query.get(appt.patient_id)
            doc     = Doctor.query.get(appt.doctor_id)
            if patient and doc:
                doc_user = User.query.get(doc.user_id)
                msg = sms_missed(
                    patient.name,
                    doc_user.name if doc_user else 'Doctor',
                    appt.datetime.strftime('%b %d at %I:%M %p')
                )
                send_sms(patient.phone, msg)

        if missed:
            db.session.commit()
            logger.info(f"Marked {len(missed)} appointments as Missed.")


def _send_escalation(appt, patient, doctor_name, appt_dt_str, now, db):
    from app.models import Reminder
    from app.notifications import send_sms, sms_escalation

    contacts = [
        (patient.emergency_contact_1_name, patient.emergency_contact_1_phone),
        (patient.emergency_contact_2_name, patient.emergency_contact_2_phone),
    ]
    any_sent = False
    for c_name, c_phone in contacts:
        if c_phone:
            msg  = sms_escalation(patient.name, c_name, doctor_name,
                                  appt_dt_str, appt.priority)
            sent = send_sms(c_phone, msg)
            any_sent = any_sent or sent
            logger.info(f"Escalation to {c_name}: {'OK' if sent else 'FAIL'}")

    esc = Reminder(
        appointment_id=appt.id,
        scheduled_time=now,
        channel='sms',
        sent_status=any_sent,
        is_escalation=True,
        sent_at=now if any_sent else None
    )
    db.session.add(esc)
    db.session.commit()


# ── Medicine reminders ────────────────────────────────────────────────────────

def run_medicine_check(app):
    with app.app_context():
        from app.models import MedicineReminder, User
        from app import db
        from app.notifications import send_sms, sms_medicine

        now  = datetime.utcnow()
        soon = now + timedelta(minutes=6)

        meds = MedicineReminder.query.filter(
            MedicineReminder.reminder_time.between(now, soon),
            MedicineReminder.active == True
        ).all()

        for med in meds:
            # Skip if already sent today
            if med.last_sent:
                diff = (now - med.last_sent).total_seconds() / 3600
                if diff < 4:
                    continue

            patient = User.query.get(med.patient_id)
            if not patient:
                continue

            msg  = sms_medicine(patient.name, med.medicine_name,
                                med.dosage, med.notes)
            sent = send_sms(patient.phone, msg)

            if sent:
                med.last_sent = now
                db.session.commit()
                logger.info(f"Medicine SMS sent: {med.medicine_name} → {patient.name}")
