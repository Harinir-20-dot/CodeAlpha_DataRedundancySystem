from app import db
from datetime import datetime

class User(db.Model):
    __tablename__ = 'users'
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(80), unique=True, nullable=False, index=True)
    email = db.Column(db.String(120), unique=True, nullable=False, index=True)
    password_hash = db.Column(db.String(256), nullable=False)
    role = db.Column(db.String(20), default='user', nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    is_active = db.Column(db.Boolean, default=True)

    records = db.relationship('Record', backref='owner', lazy=True)
    audit_logs = db.relationship('AuditLog', backref='user', lazy=True)

    def to_dict(self):
        return {
            'id': self.id,
            'username': self.username,
            'email': self.email,
            'role': self.role,
            'created_at': self.created_at.isoformat(),
            'is_active': self.is_active
        }


class Record(db.Model):
    __tablename__ = 'records'
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(200), nullable=False, index=True)
    email = db.Column(db.String(120), nullable=False, index=True)
    phone = db.Column(db.String(20), nullable=False)
    address = db.Column(db.String(500))
    category = db.Column(db.String(50), default='general')
    fingerprint = db.Column(db.String(64), unique=True, nullable=False, index=True)
    status = db.Column(db.String(20), default='active')
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)

    duplicate_logs = db.relationship('DuplicateLog', backref='original', lazy=True)

    def to_dict(self):
        return {
            'id': self.id,
            'name': self.name,
            'email': self.email,
            'phone': self.phone,
            'address': self.address,
            'category': self.category,
            'fingerprint': self.fingerprint[:12] + '...',
            'status': self.status,
            'created_at': self.created_at.isoformat()
        }


class DuplicateLog(db.Model):
    __tablename__ = 'duplicate_log'
    id = db.Column(db.Integer, primary_key=True)
    attempted_name = db.Column(db.String(200), nullable=False)
    attempted_email = db.Column(db.String(120), nullable=False)
    attempted_phone = db.Column(db.String(20), nullable=False)
    classification = db.Column(db.String(30), nullable=False)
    confidence = db.Column(db.Float, nullable=False)
    reason = db.Column(db.String(500), nullable=False)
    original_record_id = db.Column(db.Integer, db.ForeignKey('records.id'), nullable=True)
    attempted_at = db.Column(db.DateTime, default=datetime.utcnow)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)

    def to_dict(self):
        return {
            'id': self.id,
            'attempted_name': self.attempted_name,
            'attempted_email': self.attempted_email,
            'attempted_phone': self.attempted_phone,
            'classification': self.classification,
            'confidence': self.confidence,
            'reason': self.reason,
            'original_record_id': self.original_record_id,
            'attempted_at': self.attempted_at.isoformat()
        }


class AuditLog(db.Model):
    __tablename__ = 'audit_log'
    id = db.Column(db.Integer, primary_key=True)
    action = db.Column(db.String(50), nullable=False)
    entity = db.Column(db.String(50), nullable=False)
    entity_id = db.Column(db.Integer)
    details = db.Column(db.Text)
    ip_address = db.Column(db.String(45))
    timestamp = db.Column(db.DateTime, default=datetime.utcnow)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)

    def to_dict(self):
        return {
            'id': self.id,
            'action': self.action,
            'entity': self.entity,
            'entity_id': self.entity_id,
            'details': self.details,
            'ip_address': self.ip_address,
            'timestamp': self.timestamp.isoformat()
        }
