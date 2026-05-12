from flask import (Blueprint, render_template, request, redirect,
                   url_for, flash, jsonify)
from flask_login import login_user, logout_user, login_required, current_user
from werkzeug.security import generate_password_hash, check_password_hash
from datetime import datetime, timedelta
from app import db
from app.models import User, Doctor, Appointment, Reminder, MedicineReminder

main = Blueprint('main', __name__)


# ── Helpers ───────────────────────────────────────────────────────────────────

def send_booking_sms(appt, patient, doctor_name, appt_dt_str):
    try:
        from app.notifications import send_sms, sms_booking_confirmed
        msg = sms_booking_confirmed(
            patient.name, doctor_name, appt_dt_str,
            appt.priority, appt.reason
        )
        send_sms(patient.phone, msg)
    except Exception:
        pass


# ── Auth ──────────────────────────────────────────────────────────────────────

@main.route('/')
def index():
    if current_user.is_authenticated:
        return redirect(url_for('main.dashboard'))
    return redirect(url_for('main.login'))


@main.route('/login', methods=['GET', 'POST'])
def login():
    if current_user.is_authenticated:
        return redirect(url_for('main.dashboard'))

    if request.method == 'POST':
        email    = request.form.get('email', '').strip()
        password = request.form.get('password', '')
        user     = User.query.filter_by(email=email).first()

        if user and check_password_hash(user.password_hash, password):
            if not user.is_active:
                flash('Your account has been deactivated. Contact admin.', 'danger')
                return redirect(url_for('main.login'))
            login_user(user, remember=True)
            return redirect(url_for('main.dashboard'))

        flash('Invalid email or password.', 'danger')
    return render_template('login.html')


@main.route('/register', methods=['GET', 'POST'])
def register():
    if request.method == 'POST':
        name  = request.form.get('name', '').strip()
        email = request.form.get('email', '').strip()
        phone = request.form.get('phone', '').strip()
        pwd   = request.form.get('password', '')
        role  = request.form.get('role', 'patient')

        if not name or not email or not pwd:
            flash('Name, email and password are required.', 'danger')
            return redirect(url_for('main.register'))

        if User.query.filter_by(email=email).first():
            flash('Email already registered.', 'danger')
            return redirect(url_for('main.register'))

        user = User(
            name=name, email=email, phone=phone, role=role,
            password_hash=generate_password_hash(pwd)
        )
        db.session.add(user)
        db.session.flush()

        if role == 'doctor':
            spec = request.form.get('specialization', 'General').strip()
            doc  = Doctor(user_id=user.id, specialization=spec)
            db.session.add(doc)

        db.session.commit()

        # Welcome SMS
        try:
            from app.notifications import send_sms, sms_welcome
            send_sms(phone, sms_welcome(name, email, '(your chosen password)'))
        except Exception:
            pass

        flash('Account created! Please log in.', 'success')
        return redirect(url_for('main.login'))

    return render_template('register.html')


@main.route('/logout')
@login_required
def logout():
    logout_user()
    flash('You have been logged out.', 'info')
    return redirect(url_for('main.login'))


# ── Dashboard ─────────────────────────────────────────────────────────────────

@main.route('/dashboard')
@login_required
def dashboard():
    if current_user.role == 'admin':
        return redirect(url_for('admin.dashboard'))

    if current_user.role == 'doctor':
        doc = Doctor.query.filter_by(user_id=current_user.id).first()
        appointments = []
        if doc:
            appointments = (Appointment.query
                            .filter_by(doctor_id=doc.id)
                            .order_by(Appointment.datetime).all())
        return render_template('dashboard_doctor.html',
                               appointments=appointments, doc=doc,
                               today=datetime.utcnow())

    # Patient dashboard
    appointments = (Appointment.query
                    .filter_by(patient_id=current_user.id)
                    .order_by(Appointment.datetime.desc()).all())

    # Upcoming unacknowledged alerts
    now = datetime.utcnow()
    alerts = [a for a in appointments
              if a.status == 'Scheduled'
              and not a.acknowledged
              and a.priority in ('High', 'Emergency')
              and a.datetime > now]

    medicines = (MedicineReminder.query
                 .filter_by(patient_id=current_user.id, active=True)
                 .order_by(MedicineReminder.reminder_time).all())

    return render_template('dashboard_patient.html',
                           appointments=appointments,
                           alerts=alerts,
                           medicines=medicines,
                           now=now)


# ── Booking ───────────────────────────────────────────────────────────────────

@main.route('/book', methods=['GET', 'POST'])
@login_required
def book():
    doctors = Doctor.query.join(User).filter(User.is_active == True).all()

    if request.method == 'POST':
        doctor_id = int(request.form.get('doctor_id', 0))
        date_str  = request.form.get('date', '')
        time_str  = request.form.get('time', '')
        priority  = request.form.get('priority', 'Normal')
        reason    = request.form.get('reason', '').strip()

        if not doctor_id or not date_str or not time_str:
            flash('All fields are required.', 'danger')
            return redirect(url_for('main.book'))

        try:
            appt_dt = datetime.strptime(f"{date_str} {time_str}", "%Y-%m-%d %H:%M")
        except ValueError:
            flash('Invalid date/time format.', 'danger')
            return redirect(url_for('main.book'))

        if appt_dt < datetime.utcnow():
            flash('Cannot book a past date/time.', 'danger')
            return redirect(url_for('main.book'))

        # Concurrency check
        conflict = Appointment.query.filter_by(
            doctor_id=doctor_id, status='Scheduled'
        ).filter(Appointment.datetime == appt_dt).first()

        if conflict:
            flash('That slot is already booked. Please choose another time.', 'warning')
            return redirect(url_for('main.book'))

        appt = Appointment(
            patient_id=current_user.id,
            doctor_id=doctor_id,
            datetime=appt_dt,
            priority=priority,
            reason=reason
        )
        db.session.add(appt)
        db.session.commit()

        # Booking confirmation SMS
        doc      = Doctor.query.get(doctor_id)
        doc_user = User.query.get(doc.user_id) if doc else None
        send_booking_sms(appt, current_user,
                         doc_user.name if doc_user else 'Doctor',
                         appt_dt.strftime('%b %d, %Y at %I:%M %p'))

        flash('Appointment booked successfully! Confirmation SMS sent.', 'success')
        return redirect(url_for('main.dashboard'))

    return render_template('book.html', doctors=doctors,
                           today=datetime.utcnow().strftime('%Y-%m-%d'))


# ── Acknowledge ───────────────────────────────────────────────────────────────

@main.route('/acknowledge/<int:appt_id>', methods=['POST'])
@login_required
def acknowledge(appt_id):
    appt = Appointment.query.get_or_404(appt_id)
    if appt.patient_id != current_user.id:
        flash('Unauthorized.', 'danger')
        return redirect(url_for('main.dashboard'))
    appt.acknowledged = True
    db.session.commit()
    flash('Appointment acknowledged.', 'success')
    return redirect(url_for('main.dashboard'))


# ── Cancel ────────────────────────────────────────────────────────────────────

@main.route('/cancel/<int:appt_id>', methods=['POST'])
@login_required
def cancel(appt_id):
    appt = Appointment.query.get_or_404(appt_id)
    if appt.patient_id != current_user.id and current_user.role != 'doctor':
        flash('Unauthorized.', 'danger')
        return redirect(url_for('main.dashboard'))
    appt.status = 'Cancelled'
    db.session.commit()
    flash('Appointment cancelled.', 'info')
    return redirect(url_for('main.dashboard'))


# ── Profile ───────────────────────────────────────────────────────────────────

@main.route('/profile', methods=['GET', 'POST'])
@login_required
def profile():
    if request.method == 'POST':
        current_user.phone          = request.form.get('phone', '').strip()
        current_user.age            = int(request.form.get('age', 0) or 0)
        current_user.gender         = request.form.get('gender', '')
        current_user.blood_group    = request.form.get('blood_group', '')
        current_user.address        = request.form.get('address', '')
        current_user.medical_history= request.form.get('medical_history', '')
        current_user.allergies      = request.form.get('allergies', '')
        current_user.emergency_contact_1_name  = request.form.get('ec1_name', '')
        current_user.emergency_contact_1_phone = request.form.get('ec1_phone', '')
        current_user.emergency_contact_2_name  = request.form.get('ec2_name', '')
        current_user.emergency_contact_2_phone = request.form.get('ec2_phone', '')

        # Change password
        new_pwd = request.form.get('new_password', '').strip()
        if new_pwd:
            if len(new_pwd) < 6:
                flash('Password must be at least 6 characters.', 'danger')
                return redirect(url_for('main.profile'))
            current_user.password_hash = generate_password_hash(new_pwd)
            flash('Password changed successfully.', 'success')

        db.session.commit()
        flash('Profile updated successfully.', 'success')
        return redirect(url_for('main.profile'))

    return render_template('profile.html')


# ── Medicines ─────────────────────────────────────────────────────────────────

@main.route('/medicines', methods=['GET', 'POST'])
@login_required
def medicines():
    if request.method == 'POST':
        name      = request.form.get('medicine_name', '').strip()
        dosage    = request.form.get('dosage', '').strip()
        time_str  = request.form.get('reminder_time', '')
        frequency = request.form.get('frequency', 'daily')
        duration  = int(request.form.get('duration_days', 30) or 30)
        notes     = request.form.get('notes', '').strip()

        if not name or not time_str:
            flash('Medicine name and time are required.', 'danger')
            return redirect(url_for('main.medicines'))

        try:
            reminder_dt = datetime.strptime(time_str, '%Y-%m-%dT%H:%M')
        except ValueError:
            flash('Invalid date/time.', 'danger')
            return redirect(url_for('main.medicines'))

        med = MedicineReminder(
            patient_id=current_user.id,
            medicine_name=name,
            dosage=dosage,
            reminder_time=reminder_dt,
            frequency=frequency,
            duration_days=duration,
            notes=notes
        )
        db.session.add(med)
        db.session.commit()
        flash(f'Reminder set for {name}!', 'success')
        return redirect(url_for('main.medicines'))

    meds = (MedicineReminder.query
            .filter_by(patient_id=current_user.id)
            .order_by(MedicineReminder.reminder_time).all())
    return render_template('medicines.html', meds=meds)


@main.route('/medicines/toggle/<int:med_id>', methods=['POST'])
@login_required
def toggle_medicine(med_id):
    med = MedicineReminder.query.get_or_404(med_id)
    if med.patient_id != current_user.id:
        flash('Unauthorized.', 'danger')
        return redirect(url_for('main.medicines'))
    med.active = not med.active
    db.session.commit()
    flash(f"{'Activated' if med.active else 'Paused'} {med.medicine_name}.", 'info')
    return redirect(url_for('main.medicines'))


@main.route('/medicines/delete/<int:med_id>', methods=['POST'])
@login_required
def delete_medicine(med_id):
    med = MedicineReminder.query.get_or_404(med_id)
    if med.patient_id != current_user.id:
        flash('Unauthorized.', 'danger')
        return redirect(url_for('main.medicines'))
    db.session.delete(med)
    db.session.commit()
    flash('Medicine reminder deleted.', 'info')
    return redirect(url_for('main.medicines'))


# ── Doctor: mark completed, add notes ────────────────────────────────────────

@main.route('/complete/<int:appt_id>', methods=['POST'])
@login_required
def complete_appointment(appt_id):
    if current_user.role != 'doctor':
        flash('Unauthorized.', 'danger')
        return redirect(url_for('main.dashboard'))
    appt = Appointment.query.get_or_404(appt_id)
    appt.status = 'Completed'
    appt.notes  = request.form.get('notes', '').strip()
    db.session.commit()
    flash('Appointment marked as completed.', 'success')
    return redirect(url_for('main.dashboard'))


# ── Doctor: prescribe medicine ────────────────────────────────────────────────

@main.route('/prescribe/<int:appt_id>', methods=['POST'])
@login_required
def prescribe(appt_id):
    if current_user.role != 'doctor':
        flash('Unauthorized.', 'danger')
        return redirect(url_for('main.dashboard'))

    appt      = Appointment.query.get_or_404(appt_id)
    name      = request.form.get('medicine_name', '').strip()
    dosage    = request.form.get('dosage', '').strip()
    time_str  = request.form.get('reminder_time', '')
    frequency = request.form.get('frequency', 'daily')
    duration  = int(request.form.get('duration_days', 7) or 7)
    notes     = request.form.get('notes', '').strip()

    if not name or not time_str:
        flash('Medicine name and time required.', 'danger')
        return redirect(url_for('main.dashboard'))

    try:
        reminder_dt = datetime.strptime(time_str, '%Y-%m-%dT%H:%M')
    except ValueError:
        flash('Invalid time.', 'danger')
        return redirect(url_for('main.dashboard'))

    med = MedicineReminder(
        patient_id=appt.patient_id,
        prescribed_by=current_user.id,
        medicine_name=name,
        dosage=dosage,
        reminder_time=reminder_dt,
        frequency=frequency,
        duration_days=duration,
        notes=notes
    )
    db.session.add(med)
    db.session.commit()
    flash(f'Medicine {name} prescribed successfully.', 'success')
    return redirect(url_for('main.dashboard'))


# ── API: booked slots ─────────────────────────────────────────────────────────

@main.route('/api/slots')
@login_required
def api_slots():
    doctor_id = request.args.get('doctor_id', type=int)
    date_str  = request.args.get('date', '')
    if not doctor_id or not date_str:
        return jsonify([])
    try:
        target_date = datetime.strptime(date_str, '%Y-%m-%d').date()
    except ValueError:
        return jsonify([])

    booked = Appointment.query.filter_by(
        doctor_id=doctor_id, status='Scheduled'
    ).all()
    taken = [a.datetime.strftime('%H:%M')
             for a in booked if a.datetime.date() == target_date]
    return jsonify(taken)


# ── API: dashboard stats ──────────────────────────────────────────────────────

@main.route('/api/my_stats')
@login_required
def api_my_stats():
    if current_user.role != 'patient':
        return jsonify({})
    appts = Appointment.query.filter_by(patient_id=current_user.id).all()
    return jsonify({
        'scheduled':  sum(1 for a in appts if a.status == 'Scheduled'),
        'completed':  sum(1 for a in appts if a.status == 'Completed'),
        'missed':     sum(1 for a in appts if a.status == 'Missed'),
        'medicines':  MedicineReminder.query.filter_by(
                          patient_id=current_user.id, active=True).count()
    })
