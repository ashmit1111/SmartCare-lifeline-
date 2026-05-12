from app import db, login_manager
from flask_login import UserMixin
from datetime import datetime


def now():
    """Use this instead of datetime.utcnow for SQLAlchemy compatibility."""
    return datetime.now()


@login_manager.user_loader
def load_user(user_id):
    return User.query.get(int(user_id))


class User(db.Model, UserMixin):
    __tablename__ = 'users'
    id                        = db.Column(db.Integer, primary_key=True)
    name                      = db.Column(db.String(100), nullable=False)
    email                     = db.Column(db.String(120), unique=True, nullable=False)
    phone                     = db.Column(db.String(20), default='')
    password_hash             = db.Column(db.String(200), nullable=False)
    role                      = db.Column(db.String(20), default='patient')
    is_active                 = db.Column(db.Boolean, default=True)
    medical_history           = db.Column(db.Text, default='')
    allergies                 = db.Column(db.String(300), default='')
    blood_group               = db.Column(db.String(10), default='')
    age                       = db.Column(db.Integer, default=0)
    gender                    = db.Column(db.String(10), default='')
    address                   = db.Column(db.Text, default='')
    emergency_contact_1_name  = db.Column(db.String(100), default='')
    emergency_contact_1_phone = db.Column(db.String(20), default='')
    emergency_contact_2_name  = db.Column(db.String(100), default='')
    emergency_contact_2_phone = db.Column(db.String(20), default='')
    created_at                = db.Column(db.DateTime, default=now)

    appointments = db.relationship('Appointment', backref='patient', lazy=True,
                                   foreign_keys='Appointment.patient_id')
    medicines    = db.relationship('MedicineReminder', backref='patient', lazy=True)

    def __repr__(self):
        return f'<User {self.name} [{self.role}]>'


class Doctor(db.Model):
    __tablename__ = 'doctors'
    id             = db.Column(db.Integer, primary_key=True)
    user_id        = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    specialization = db.Column(db.String(100), nullable=False)
    qualification  = db.Column(db.String(200), default='')
    experience_yrs = db.Column(db.Integer, default=0)
    bio            = db.Column(db.Text, default='')
    available_days = db.Column(db.String(200), default='Mon,Tue,Wed,Thu,Fri')
    start_time     = db.Column(db.String(10), default='09:00')
    end_time       = db.Column(db.String(10), default='17:00')
    slot_duration  = db.Column(db.Integer, default=30)
    fee            = db.Column(db.Integer, default=0)

    user         = db.relationship('User', backref='doctor_profile')
    appointments = db.relationship('Appointment', backref='doctor', lazy=True,
                                   foreign_keys='Appointment.doctor_id')

    def __repr__(self):
        return f'<Doctor {self.user.name if self.user else self.id}>'


class Appointment(db.Model):
    __tablename__ = 'appointments'
    id           = db.Column(db.Integer, primary_key=True)
    patient_id   = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    doctor_id    = db.Column(db.Integer, db.ForeignKey('doctors.id'), nullable=False)
    datetime     = db.Column(db.DateTime, nullable=False)
    priority     = db.Column(db.String(20), default='Normal')
    status       = db.Column(db.String(20), default='Scheduled')
    reason       = db.Column(db.String(300), default='')
    notes        = db.Column(db.Text, default='')
    acknowledged = db.Column(db.Boolean, default=False)
    created_at   = db.Column(db.DateTime, default=now)

    reminders = db.relationship('Reminder', backref='appointment', lazy=True)

    def __repr__(self):
        return f'<Appointment {self.id} [{self.status}]>'


class MedicineReminder(db.Model):
    __tablename__ = 'medicine_reminders'
    id            = db.Column(db.Integer, primary_key=True)
    patient_id    = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    prescribed_by = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=True)
    medicine_name = db.Column(db.String(100), nullable=False)
    dosage        = db.Column(db.String(100), default='')
    reminder_time = db.Column(db.DateTime, nullable=False)
    frequency     = db.Column(db.String(30), default='daily')
    duration_days = db.Column(db.Integer, default=30)
    active        = db.Column(db.Boolean, default=True)
    last_sent     = db.Column(db.DateTime, nullable=True)
    notes         = db.Column(db.String(300), default='')
    created_at    = db.Column(db.DateTime, default=now)

    prescriber = db.relationship('User', foreign_keys=[prescribed_by])

    def __repr__(self):
        return f'<Medicine {self.medicine_name}>'


class Reminder(db.Model):
    __tablename__ = 'reminders'
    id             = db.Column(db.Integer, primary_key=True)
    appointment_id = db.Column(db.Integer, db.ForeignKey('appointments.id'), nullable=False)
    scheduled_time = db.Column(db.DateTime, nullable=False)
    channel        = db.Column(db.String(20), default='email')
    sent_status    = db.Column(db.Boolean, default=False)
    is_escalation  = db.Column(db.Boolean, default=False)
    sent_at        = db.Column(db.DateTime, nullable=True)

    def __repr__(self):
        return f'<Reminder {self.id} sent={self.sent_status}>'


class AuditLog(db.Model):
    __tablename__ = 'audit_logs'
    id          = db.Column(db.Integer, primary_key=True)
    admin_id    = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    action      = db.Column(db.String(100), nullable=False)
    target_type = db.Column(db.String(50), default='')
    target_id   = db.Column(db.Integer, default=0)
    detail      = db.Column(db.String(500), default='')
    timestamp   = db.Column(db.DateTime, default=now)

    admin = db.relationship('User', foreign_keys=[admin_id])

    def __repr__(self):
        return f'<AuditLog {self.action}>'
