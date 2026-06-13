from flask import Blueprint, render_template, request, redirect, url_for
from flask_jwt_extended import decode_token
from app.models import User, Record, DuplicateLog, AuditLog, db
from sqlalchemy import func
import json

bp = Blueprint('dashboard', __name__)


def get_current_user():
    token = request.cookies.get('access_token_cookie')
    if not token:
        return None
    try:
        data = decode_token(token)
        return User.query.get(int(data['sub']))
    except Exception:
        return None


@bp.route('/dashboard')
def index():
    user = get_current_user()
    if not user:
        return redirect(url_for('auth.login'))

    total = Record.query.count()
    unique = Record.query.filter_by(status='active').count()

    dup_counts = db.session.query(
        DuplicateLog.classification, func.count(DuplicateLog.id)
    ).group_by(DuplicateLog.classification).all()
    dup_map = {k: v for k, v in dup_counts}

    exact_dups = dup_map.get('Exact Duplicate', 0)
    near_dups = dup_map.get('Near Duplicate', 0)
    false_pos = dup_map.get('Potential False Positive', 0)

    recent = AuditLog.query.order_by(AuditLog.timestamp.desc()).limit(10).all()

    # Chart data: records per day (last 7 days)
    from datetime import datetime, timedelta
    labels, counts = [], []
    for i in range(6, -1, -1):
        day = datetime.utcnow().date() - timedelta(days=i)
        c = Record.query.filter(func.date(Record.created_at) == day).count()
        labels.append(day.strftime('%b %d'))
        counts.append(c)

    return render_template('dashboard.html',
        user=user,
        total=total,
        unique=unique,
        exact_dups=exact_dups,
        near_dups=near_dups,
        false_pos=false_pos,
        recent=recent,
        chart_labels=json.dumps(labels),
        chart_counts=json.dumps(counts)
    )
