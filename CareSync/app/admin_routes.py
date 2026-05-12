from flask import (Blueprint, render_template, request, redirect,
                   url_for, flash, jsonify)
from flask_login import login_required, current_user
from werkzeug.security import generate_password_hash
from datetime import datetime, timedelta
from functools import wraps
from app import db
from app.models import (User, Doctor, Appointment, Reminder,
                        MedicineReminder, AuditLog)

admin_bp = Blueprint('admin', __name__, url_prefix='/admin')


# ── Guard decorator ───────────────────────────────────────────────────────────

def admin_required(f):
    @wraps(f)
    @login_required
    def decorated(*args, **kwargs):
        if current_user.role != 'admin':
            flash('Admin access required.', 'danger')
            return redirect(url_for('main.dashboard'))
        return f(*args, **kwargs)
    return decorated


def log_action(action, target_type='', target_id=0, detail=''):
    entry = AuditLog(
        admin_id=current_user.id,
        action=action,
        target_type=target_type,
        target_id=target_id,
        detail=detail[:500]
    )
    db.session.add(entry)


# ── Dashboard ─────────────────────────────────────────────────────────────────

@admin_bp.route('/')
@admin_required
def dashboard():
    now         = datetime.utcnow()
    today_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    today_end   = today_start + timedelta(days=1)

    stats = {
        'total_patients': User.query.filter_by(role='patient').count(),
        'active_patients':User.query.filter_by(role='patient', is_active=True).count(),
        'total_doctors':  Doctor.query.count(),
        'scheduled':      Appointment.query.filter_by(status='Scheduled').count(),
        'completed':      Appointment.query.filter_by(status='Completed').count(),
        'missed':         Appointment.query.filter_by(status='Missed').count(),
        'emergency':      Appointment.query.filter_by(
                              priority='Emergency', status='Scheduled').count(),
        'medicines':      MedicineReminder.query.filter_by(active=True).count(),
    }

    todays_appts = (Appointment.query
                    .filter(Appointment.datetime.between(today_start, today_end))
                    .order_by(Appointment.datetime).all())

    recent_logs = (AuditLog.query
                   .order_by(AuditLog.timestamp.desc())
                   .limit(10).all())

    return render_template('admin/dashboard.html',
                           stats=stats,
                           todays_appts=todays_appts,
                           recent_logs=recent_logs,
                           now=now)


# ── Patients ──────────────────────────────────────────────────────────────────

@admin_bp.route('/patients')
@admin_required
def patients():
    search = request.args.get('q', '').strip()
    status = request.args.get('status', '')

    query = User.query.filter_by(role='patient')
    if search:
        query = query.filter(db.or_(
            User.name.ilike(f'%{search}%'),
            User.email.ilike(f'%{search}%'),
            User.phone.ilike(f'%{search}%')
        ))
    if status == 'active':
        query = query.filter_by(is_active=True)
    elif status == 'inactive':
        query = query.filter_by(is_active=False)

    patients = query.order_by(User.created_at.desc()).all()
    return render_template('admin/patients.html',
                           patients=patients, search=search, status=status)


@admin_bp.route('/patients/add', methods=['GET', 'POST'])
@admin_required
def add_patient():
    if request.method == 'POST':
        email = request.form.get('email', '').strip()
        if User.query.filter_by(email=email).first():
            flash('Email already registered.', 'danger')
            return redirect(url_for('admin.add_patient'))

        temp_pwd = request.form.get('password', 'CareSync@123')
        patient = User(
            name          = request.form.get('name', '').strip(),
            email         = email,
            phone         = request.form.get('phone', '').strip(),
            password_hash = generate_password_hash(temp_pwd),
            role          = 'patient',
            age           = int(request.form.get('age', 0) or 0),
            gender        = request.form.get('gender', ''),
            blood_group   = request.form.get('blood_group', ''),
            address       = request.form.get('address', ''),
            medical_history               = request.form.get('medical_history', ''),
            allergies                     = request.form.get('allergies', ''),
            emergency_contact_1_name      = request.form.get('ec1_name', ''),
            emergency_contact_1_phone     = request.form.get('ec1_phone', ''),
            emergency_contact_2_name      = request.form.get('ec2_name', ''),
            emergency_contact_2_phone     = request.form.get('ec2_phone', ''),
        )
        db.session.add(patient)
        db.session.flush()
        log_action('ADDED_PATIENT', 'user', patient.id,
                   f"New patient: {patient.name} ({email})")
        db.session.commit()

        # Welcome SMS
        try:
            from app.notifications import send_sms, sms_welcome
            send_sms(patient.phone, sms_welcome(patient.name, email, temp_pwd))
        except Exception:
            pass

        flash(f'Patient {patient.name} added. Welcome SMS sent.', 'success')
        return redirect(url_for('admin.patients'))

    return render_template('admin/add_patient.html')


@admin_bp.route('/patients/<int:pid>')
@admin_required
def patient_detail(pid):
    patient      = User.query.get_or_404(pid)
    appointments = (Appointment.query.filter_by(patient_id=pid)
                    .order_by(Appointment.datetime.desc()).all())
    medicines    = MedicineReminder.query.filter_by(patient_id=pid).all()
    return render_template('admin/patient_detail.html',
                           patient=patient,
                           appointments=appointments,
                           medicines=medicines)


@admin_bp.route('/patients/<int:pid>/edit', methods=['GET', 'POST'])
@admin_required
def edit_patient(pid):
    patient = User.query.get_or_404(pid)
    if request.method == 'POST':
        patient.name           = request.form.get('name', '').strip()
        patient.phone          = request.form.get('phone', '').strip()
        patient.age            = int(request.form.get('age', 0) or 0)
        patient.gender         = request.form.get('gender', '')
        patient.blood_group    = request.form.get('blood_group', '')
        patient.address        = request.form.get('address', '')
        patient.medical_history= request.form.get('medical_history', '')
        patient.allergies      = request.form.get('allergies', '')
        patient.emergency_contact_1_name  = request.form.get('ec1_name', '')
        patient.emergency_contact_1_phone = request.form.get('ec1_phone', '')
        patient.emergency_contact_2_name  = request.form.get('ec2_name', '')
        patient.emergency_contact_2_phone = request.form.get('ec2_phone', '')
        log_action('EDITED_PATIENT', 'user', pid, f"Edited {patient.name}")
        db.session.commit()
        flash('Patient updated.', 'success')
        return redirect(url_for('admin.patient_detail', pid=pid))
    return render_template('admin/edit_patient.html', patient=patient)


@admin_bp.route('/patients/<int:pid>/toggle', methods=['POST'])
@admin_required
def toggle_patient(pid):
    patient = User.query.get_or_404(pid)
    patient.is_active = not patient.is_active
    log_action(
        'ACTIVATED_PATIENT' if patient.is_active else 'DEACTIVATED_PATIENT',
        'user', pid, patient.name
    )
    db.session.commit()
    flash(f"Patient {'activated' if patient.is_active else 'deactivated'}.", 'info')
    return redirect(url_for('admin.patients'))


@admin_bp.route('/patients/<int:pid>/medicines/add', methods=['POST'])
@admin_required
def admin_add_medicine(pid):
    patient  = User.query.get_or_404(pid)
    name     = request.form.get('medicine_name', '').strip()
    dosage   = request.form.get('dosage', '').strip()
    time_str = request.form.get('reminder_time', '')
    freq     = request.form.get('frequency', 'daily')
    duration = int(request.form.get('duration_days', 30) or 30)
    notes    = request.form.get('notes', '').strip()

    try:
        reminder_dt = datetime.strptime(time_str, '%Y-%m-%dT%H:%M')
    except ValueError:
        flash('Invalid date/time.', 'danger')
        return redirect(url_for('admin.patient_detail', pid=pid))

    med = MedicineReminder(
        patient_id=pid,
        prescribed_by=current_user.id,
        medicine_name=name,
        dosage=dosage,
        reminder_time=reminder_dt,
        frequency=freq,
        duration_days=duration,
        notes=notes
    )
    db.session.add(med)
    db.session.flush()
    log_action('ADMIN_ADDED_MEDICINE', 'user', pid,
               f"{name} {dosage} for {patient.name}")
    db.session.commit()
    flash(f'Medicine {name} added for {patient.name}.', 'success')
    return redirect(url_for('admin.patient_detail', pid=pid))


@admin_bp.route('/medicines/<int:mid>/delete', methods=['POST'])
@admin_required
def admin_delete_medicine(mid):
    med = MedicineReminder.query.get_or_404(mid)
    pid = med.patient_id
    log_action('ADMIN_DELETED_MEDICINE', 'user', pid,
               f"Deleted {med.medicine_name}")
    db.session.delete(med)
    db.session.commit()
    flash('Medicine reminder deleted.', 'info')
    return redirect(url_for('admin.patient_detail', pid=pid))


# ── Doctors ───────────────────────────────────────────────────────────────────

@admin_bp.route('/doctors')
@admin_required
def doctors():
    search  = request.args.get('q', '').strip()
    doctors = Doctor.query.join(User)
    if search:
        doctors = doctors.filter(db.or_(
            User.name.ilike(f'%{search}%'),
            Doctor.specialization.ilike(f'%{search}%')
        ))
    doctors = doctors.all()
    return render_template('admin/doctors.html', doctors=doctors, search=search)


@admin_bp.route('/doctors/add', methods=['GET', 'POST'])
@admin_required
def add_doctor():
    if request.method == 'POST':
        email = request.form.get('email', '').strip()
        if User.query.filter_by(email=email).first():
            flash('Email already registered.', 'danger')
            return redirect(url_for('admin.add_doctor'))

        temp_pwd = request.form.get('password', 'CareSync@123')
        user = User(
            name=request.form.get('name', '').strip(),
            email=email,
            phone=request.form.get('phone', '').strip(),
            password_hash=generate_password_hash(temp_pwd),
            role='doctor'
        )
        db.session.add(user)
        db.session.flush()

        doc = Doctor(
            user_id        = user.id,
            specialization = request.form.get('specialization', 'General'),
            qualification  = request.form.get('qualification', ''),
            experience_yrs = int(request.form.get('experience_yrs', 0) or 0),
            bio            = request.form.get('bio', ''),
            available_days = request.form.get('available_days', 'Mon,Tue,Wed,Thu,Fri'),
            start_time     = request.form.get('start_time', '09:00'),
            end_time       = request.form.get('end_time', '17:00'),
            slot_duration  = int(request.form.get('slot_duration', 30)),
            fee            = int(request.form.get('fee', 0) or 0),
        )
        db.session.add(doc)
        db.session.flush()
        log_action('ADDED_DOCTOR', 'doctor', doc.id,
                   f"Dr. {user.name} ({doc.specialization})")
        db.session.commit()
        flash(f'Dr. {user.name} added successfully.', 'success')
        return redirect(url_for('admin.doctors'))

    return render_template('admin/add_doctor.html')


@admin_bp.route('/doctors/<int:did>')
@admin_required
def doctor_detail(did):
    doc   = Doctor.query.get_or_404(did)
    appts = (Appointment.query.filter_by(doctor_id=did)
             .order_by(Appointment.datetime.desc()).all())
    return render_template('admin/doctor_detail.html', doc=doc, appointments=appts)


@admin_bp.route('/doctors/<int:did>/edit', methods=['GET', 'POST'])
@admin_required
def edit_doctor(did):
    doc = Doctor.query.get_or_404(did)
    if request.method == 'POST':
        doc.user.name      = request.form.get('name', '').strip()
        doc.user.phone     = request.form.get('phone', '').strip()
        doc.specialization = request.form.get('specialization', '')
        doc.qualification  = request.form.get('qualification', '')
        doc.experience_yrs = int(request.form.get('experience_yrs', 0) or 0)
        doc.bio            = request.form.get('bio', '')
        doc.available_days = request.form.get('available_days', '')
        doc.start_time     = request.form.get('start_time', '09:00')
        doc.end_time       = request.form.get('end_time', '17:00')
        doc.slot_duration  = int(request.form.get('slot_duration', 30))
        doc.fee            = int(request.form.get('fee', 0) or 0)
        log_action('EDITED_DOCTOR', 'doctor', did, f"Dr. {doc.user.name}")
        db.session.commit()
        flash('Doctor updated.', 'success')
        return redirect(url_for('admin.doctor_detail', did=did))
    return render_template('admin/edit_doctor.html', doc=doc)


@admin_bp.route('/doctors/<int:did>/toggle', methods=['POST'])
@admin_required
def toggle_doctor(did):
    doc = Doctor.query.get_or_404(did)
    doc.user.is_active = not doc.user.is_active
    log_action(
        'ACTIVATED_DOCTOR' if doc.user.is_active else 'DEACTIVATED_DOCTOR',
        'doctor', did, f"Dr. {doc.user.name}"
    )
    db.session.commit()
    flash(f"Doctor {'activated' if doc.user.is_active else 'deactivated'}.", 'info')
    return redirect(url_for('admin.doctors'))


# ── Appointments ──────────────────────────────────────────────────────────────

@admin_bp.route('/appointments')
@admin_required
def appointments():
    status   = request.args.get('status', '')
    priority = request.args.get('priority', '')
    search   = request.args.get('q', '').strip()

    query = Appointment.query.join(User, Appointment.patient_id == User.id)
    if status:
        query = query.filter(Appointment.status == status)
    if priority:
        query = query.filter(Appointment.priority == priority)
    if search:
        query = query.filter(User.name.ilike(f'%{search}%'))

    appts    = query.order_by(Appointment.datetime.desc()).all()
    doctors  = Doctor.query.join(User).filter(User.is_active == True).all()
    patients = User.query.filter_by(role='patient', is_active=True).all()

    return render_template('admin/appointments.html',
                           appointments=appts, doctors=doctors,
                           patients=patients, status=status,
                           priority=priority, search=search,
                           today=datetime.utcnow().strftime('%Y-%m-%d'))


@admin_bp.route('/appointments/add', methods=['POST'])
@admin_required
def add_appointment():
    patient_id = int(request.form.get('patient_id', 0))
    doctor_id  = int(request.form.get('doctor_id', 0))
    date_str   = request.form.get('date', '')
    time_str   = request.form.get('time', '')
    priority   = request.form.get('priority', 'Normal')
    reason     = request.form.get('reason', '').strip()

    try:
        appt_dt = datetime.strptime(f"{date_str} {time_str}", "%Y-%m-%d %H:%M")
    except ValueError:
        flash('Invalid date/time.', 'danger')
        return redirect(url_for('admin.appointments'))

    conflict = Appointment.query.filter_by(
        doctor_id=doctor_id, status='Scheduled'
    ).filter(Appointment.datetime == appt_dt).first()

    if conflict:
        flash('That slot is already booked.', 'warning')
        return redirect(url_for('admin.appointments'))

    appt = Appointment(
        patient_id=patient_id, doctor_id=doctor_id,
        datetime=appt_dt, priority=priority, reason=reason
    )
    db.session.add(appt)
    db.session.flush()
    log_action('ADMIN_BOOKED_APPOINTMENT', 'appointment', appt.id,
               f"Patient {patient_id} with Doctor {doctor_id} at {appt_dt}")
    db.session.commit()

    # Booking SMS
    try:
        patient  = User.query.get(patient_id)
        doc      = Doctor.query.get(doctor_id)
        doc_user = User.query.get(doc.user_id) if doc else None
        from app.notifications import send_sms, sms_booking_confirmed
        msg = sms_booking_confirmed(
            patient.name,
            doc_user.name if doc_user else 'Doctor',
            appt_dt.strftime('%b %d, %Y at %I:%M %p'),
            priority, reason
        )
        send_sms(patient.phone, msg)
    except Exception:
        pass

    flash('Appointment booked. SMS sent to patient.', 'success')
    return redirect(url_for('admin.appointments'))


@admin_bp.route('/appointments/<int:aid>/status', methods=['POST'])
@admin_required
def update_status(aid):
    appt       = Appointment.query.get_or_404(aid)
    new_status = request.form.get('status', '')
    if new_status in ('Scheduled', 'Completed', 'Missed', 'Cancelled'):
        old = appt.status
        appt.status = new_status
        log_action('UPDATED_STATUS', 'appointment', aid,
                   f"{old} → {new_status}")
        db.session.commit()

        # Cancellation SMS
        if new_status == 'Cancelled':
            try:
                from app.notifications import send_sms, sms_cancelled
                from flask import current_app
                patient  = User.query.get(appt.patient_id)
                doc      = Doctor.query.get(appt.doctor_id)
                doc_user = User.query.get(doc.user_id) if doc else None
                msg = sms_cancelled(
                    patient.name,
                    doc_user.name if doc_user else 'Doctor',
                    appt.datetime.strftime('%b %d at %I:%M %p'),
                    current_app.config.get('HOSPITAL_PHONE', '')
                )
                send_sms(patient.phone, msg)
            except Exception:
                pass

        flash(f'Status updated to {new_status}.', 'success')
    return redirect(url_for('admin.appointments'))


@admin_bp.route('/appointments/<int:aid>/reschedule', methods=['POST'])
@admin_required
def reschedule(aid):
    appt     = Appointment.query.get_or_404(aid)
    date_str = request.form.get('date', '')
    time_str = request.form.get('time', '')

    try:
        new_dt = datetime.strptime(f"{date_str} {time_str}", "%Y-%m-%d %H:%M")
    except ValueError:
        flash('Invalid date/time.', 'danger')
        return redirect(url_for('admin.appointments'))

    old_dt       = appt.datetime
    appt.datetime= new_dt
    appt.status  = 'Scheduled'
    log_action('RESCHEDULED', 'appointment', aid,
               f"{old_dt.strftime('%b %d %H:%M')} → {new_dt.strftime('%b %d %H:%M')}")
    db.session.commit()

    # Reschedule SMS
    try:
        from app.notifications import send_sms, sms_rescheduled
        patient  = User.query.get(appt.patient_id)
        doc      = Doctor.query.get(appt.doctor_id)
        doc_user = User.query.get(doc.user_id) if doc else None
        msg = sms_rescheduled(
            patient.name,
            doc_user.name if doc_user else 'Doctor',
            old_dt.strftime('%b %d at %I:%M %p'),
            new_dt.strftime('%b %d at %I:%M %p')
        )
        send_sms(patient.phone, msg)
    except Exception:
        pass

    flash('Appointment rescheduled. SMS sent to patient.', 'success')
    return redirect(url_for('admin.appointments'))


@admin_bp.route('/appointments/<int:aid>/priority', methods=['POST'])
@admin_required
def change_priority(aid):
    appt     = Appointment.query.get_or_404(aid)
    new_prio = request.form.get('priority', '')
    if new_prio in ('Normal', 'High', 'Emergency'):
        old = appt.priority
        appt.priority = new_prio
        log_action('CHANGED_PRIORITY', 'appointment', aid,
                   f"{old} → {new_prio}")
        db.session.commit()
        flash(f'Priority changed to {new_prio}.', 'success')
    return redirect(url_for('admin.appointments'))


# ── Reports ───────────────────────────────────────────────────────────────────

@admin_bp.route('/reports')
@admin_required
def reports():
    # Last 7 days
    days_data = []
    for i in range(6, -1, -1):
        d     = (datetime.utcnow() - timedelta(days=i)).date()
        start = datetime.combine(d, datetime.min.time())
        end   = start + timedelta(days=1)
        count = Appointment.query.filter(
            Appointment.datetime.between(start, end)
        ).count()
        days_data.append({'date': d.strftime('%b %d'), 'count': count})

    priority_data = {
        'Emergency': Appointment.query.filter_by(priority='Emergency').count(),
        'High':      Appointment.query.filter_by(priority='High').count(),
        'Normal':    Appointment.query.filter_by(priority='Normal').count(),
    }
    status_data = {
        'Scheduled':  Appointment.query.filter_by(status='Scheduled').count(),
        'Completed':  Appointment.query.filter_by(status='Completed').count(),
        'Missed':     Appointment.query.filter_by(status='Missed').count(),
        'Cancelled':  Appointment.query.filter_by(status='Cancelled').count(),
    }

    from sqlalchemy import func
    top_doctors = (db.session.query(
                       Doctor,
                       func.count(Appointment.id).label('cnt'))
                   .join(Appointment, Appointment.doctor_id == Doctor.id)
                   .group_by(Doctor.id)
                   .order_by(func.count(Appointment.id).desc())
                   .limit(5).all())

    return render_template('admin/reports.html',
                           days_data=days_data,
                           priority_data=priority_data,
                           status_data=status_data,
                           top_doctors=top_doctors)


# ── Audit log ─────────────────────────────────────────────────────────────────

@admin_bp.route('/audit')
@admin_required
def audit():
    logs = (AuditLog.query
            .order_by(AuditLog.timestamp.desc())
            .limit(150).all())
    return render_template('admin/audit.html', logs=logs)


# ── API stats ─────────────────────────────────────────────────────────────────

@admin_bp.route('/api/stats')
@admin_required
def api_stats():
    return jsonify({
        'patients':  User.query.filter_by(role='patient').count(),
        'doctors':   Doctor.query.count(),
        'scheduled': Appointment.query.filter_by(status='Scheduled').count(),
        'emergency': Appointment.query.filter_by(
                         priority='Emergency', status='Scheduled').count(),
    })
