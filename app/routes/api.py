from flask import Blueprint, jsonify, request
from flask_jwt_extended import jwt_required, get_jwt_identity, create_access_token
from werkzeug.security import check_password_hash
from app.models import User, Record, DuplicateLog, AuditLog, db
from app.engine import validate_record, classify_record, generate_fingerprint
from sqlalchemy import func

bp = Blueprint('api', __name__, url_prefix='/api/v1')


def current_user():
    return User.query.get(int(get_jwt_identity()))


# ── Auth ──────────────────────────────────────────────────────────────────────

@bp.route('/auth/login', methods=['POST'])
def api_login():
    d = request.get_json() or {}
    user = User.query.filter_by(username=d.get('username'), is_active=True).first()
    if user and check_password_hash(user.password_hash, d.get('password', '')):
        token = create_access_token(identity=str(user.id))
        return jsonify({'token': token, 'user': user.to_dict()})
    return jsonify({'error': 'Invalid credentials'}), 401


# ── Records CRUD ──────────────────────────────────────────────────────────────

@bp.route('/records', methods=['GET'])
@jwt_required()
def get_records():
    q = request.args.get('q', '')
    page = request.args.get('page', 1, type=int)
    query = Record.query
    if q:
        query = query.filter(
            (Record.name.ilike(f'%{q}%')) |
            (Record.email.ilike(f'%{q}%'))
        )
    pagination = query.order_by(Record.created_at.desc()).paginate(page=page, per_page=20, error_out=False)
    return jsonify({
        'records': [r.to_dict() for r in pagination.items],
        'total': pagination.total,
        'pages': pagination.pages,
        'current_page': page
    })


@bp.route('/records', methods=['POST'])
@jwt_required()
def create_record():
    user = current_user()
    data = request.get_json() or {}

    validation = validate_record(data)
    if not validation['valid']:
        return jsonify({'error': 'Validation failed', 'details': validation['errors']}), 400

    cleaned = validation['cleaned']
    result = classify_record(cleaned, user.id)

    if not result['allow_insert']:
        return jsonify({
            'error': 'Record rejected',
            'classification': result['classification'],
            'confidence': result['confidence'],
            'reason': result['reason']
        }), 409

    rec = Record(
        name=cleaned['name'], email=cleaned['email'],
        phone=cleaned['phone'], address=cleaned.get('address', ''),
        category=cleaned.get('category', 'general'),
        fingerprint=result['fingerprint'],
        user_id=user.id
    )
    db.session.add(rec)
    db.session.commit()
    return jsonify({'record': rec.to_dict(), 'classification': result}), 201


@bp.route('/records/<int:rid>', methods=['GET'])
@jwt_required()
def get_record(rid):
    rec = Record.query.get_or_404(rid)
    return jsonify(rec.to_dict())


@bp.route('/records/<int:rid>', methods=['DELETE'])
@jwt_required()
def delete_record(rid):
    user = current_user()
    rec = Record.query.get_or_404(rid)
    is_admin = (str(user.role).lower() == 'admin')
    if rec.user_id != user.id and not is_admin:
        return jsonify({'error': 'Access denied', 'your_role': user.role}), 403
    db.session.delete(rec)
    db.session.commit()
    return jsonify({'message': 'Deleted'})


# ── Duplicate Detection ───────────────────────────────────────────────────────

@bp.route('/detect', methods=['POST'])
@jwt_required()
def detect():
    user = current_user()
    data = request.get_json() or {}
    validation = validate_record(data)
    if not validation['valid']:
        return jsonify({'error': 'Validation failed', 'details': validation['errors']}), 400
    result = classify_record(validation['cleaned'], user.id)
    return jsonify(result)


# ── Reports ───────────────────────────────────────────────────────────────────

@bp.route('/reports/summary', methods=['GET'])
@jwt_required()
def summary():
    total = Record.query.count()
    unique = Record.query.filter_by(status='active').count()
    dup_counts = db.session.query(
        DuplicateLog.classification, func.count(DuplicateLog.id)
    ).group_by(DuplicateLog.classification).all()
    return jsonify({
        'total_records': total,
        'unique_records': unique,
        'duplicate_stats': {k: v for k, v in dup_counts}
    })


@bp.route('/audit', methods=['GET'])
@jwt_required()
def audit_logs():
    user = current_user()
    if user.role != 'admin':
        return jsonify({'error': 'Admin only'}), 403
    logs = AuditLog.query.order_by(AuditLog.timestamp.desc()).limit(100).all()
    return jsonify([l.to_dict() for l in logs])
