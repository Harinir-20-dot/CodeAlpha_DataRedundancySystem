from flask import Blueprint, render_template, request, redirect, url_for, flash, jsonify
from flask_jwt_extended import decode_token
from app.models import User, Record, DuplicateLog, AuditLog, db
from app.engine import validate_record, classify_record, process_bulk_records
import pandas as pd
import io, json

bp = Blueprint('records', __name__)


def get_current_user():
    token = request.cookies.get('access_token_cookie')
    if not token:
        return None
    try:
        from flask_jwt_extended import decode_token as dt
        data = dt(token)
        return User.query.get(int(data['sub']))
    except Exception:
        return None


def audit(user_id, action, entity, entity_id=None, details=None):
    log = AuditLog(user_id=user_id, action=action, entity=entity,
                   entity_id=entity_id, details=details,
                   ip_address=request.remote_addr)
    db.session.add(log)
    db.session.commit()


# ── Add Record ────────────────────────────────────────────────────────────────

@bp.route('/records/add', methods=['GET', 'POST'])
def add():
    user = get_current_user()
    if not user:
        return redirect(url_for('auth.login'))

    result = None
    if request.method == 'POST':
        data = {
            'name': request.form.get('name', ''),
            'email': request.form.get('email', ''),
            'phone': request.form.get('phone', ''),
            'address': request.form.get('address', ''),
            'category': request.form.get('category', 'general')
        }

        validation = validate_record(data)
        if not validation['valid']:
            flash(' | '.join(validation['errors']), 'danger')
            return render_template('add_record.html', user=user, result=result, form=data)

        cleaned = validation['cleaned']
        result = classify_record(cleaned, user.id)

        if result['allow_insert']:
            rec = Record(
                name=cleaned['name'], email=cleaned['email'],
                phone=cleaned['phone'], address=cleaned.get('address', ''),
                category=cleaned.get('category', 'general'),
                fingerprint=result['fingerprint'],
                user_id=user.id
            )
            db.session.add(rec)
            db.session.commit()
            audit(user.id, 'INSERT', 'records', rec.id, f"Added: {cleaned['name']}")
            flash(f"Record added! Classification: {result['classification']}", 'success')
        else:
            flash(f"Rejected — {result['classification']}: {result['reason']}", 'warning')

    return render_template('add_record.html', user=user, result=result, form={})


# ── List Records ──────────────────────────────────────────────────────────────

@bp.route('/records')
def list_records():
    user = get_current_user()
    if not user:
        return redirect(url_for('auth.login'))

    q = request.args.get('q', '').strip()
    page = request.args.get('page', 1, type=int)

    query = Record.query
    if q:
        query = query.filter(
            (Record.name.ilike(f'%{q}%')) |
            (Record.email.ilike(f'%{q}%')) |
            (Record.phone.ilike(f'%{q}%'))
        )

    pagination = query.order_by(Record.created_at.desc()).paginate(page=page, per_page=15, error_out=False)
    return render_template('records.html', user=user, records=pagination.items,
                           pagination=pagination, q=q)


# ── Edit Record ───────────────────────────────────────────────────────────────

@bp.route('/records/edit/<int:rid>', methods=['GET', 'POST'])
def edit(rid):
    user = get_current_user()
    if not user:
        return redirect(url_for('auth.login'))

    rec = Record.query.get_or_404(rid)
    is_admin = (str(user.role).lower() == 'admin')
    if rec.user_id != user.id and not is_admin:
        flash(f'Access denied. Your role={user.role}', 'danger')
        return redirect(url_for('records.list_records'))

    if request.method == 'POST':
        data = {
            'name': request.form.get('name', ''),
            'email': request.form.get('email', ''),
            'phone': request.form.get('phone', ''),
            'address': request.form.get('address', ''),
            'category': request.form.get('category', 'general')
        }
        validation = validate_record(data)
        if not validation['valid']:
            flash(' | '.join(validation['errors']), 'danger')
        else:
            cleaned = validation['cleaned']
            from app.engine import generate_fingerprint
            new_fp = generate_fingerprint(cleaned['name'], cleaned['email'], cleaned['phone'])
            existing = Record.query.filter(Record.fingerprint == new_fp, Record.id != rid).first()
            if existing:
                flash(f'Update rejected — fingerprint matches record #{existing.id}', 'warning')
            else:
                rec.name = cleaned['name']
                rec.email = cleaned['email']
                rec.phone = cleaned['phone']
                rec.address = cleaned.get('address', '')
                rec.category = cleaned.get('category', 'general')
                rec.fingerprint = new_fp
                db.session.commit()
                audit(user.id, 'UPDATE', 'records', rec.id, f"Updated: {rec.name}")
                flash('Record updated.', 'success')
                return redirect(url_for('records.list_records'))

    return render_template('edit_record.html', user=user, rec=rec)


# ── Delete Record ─────────────────────────────────────────────────────────────

@bp.route('/records/delete/<int:rid>', methods=['POST'])
def delete(rid):
    user = get_current_user()
    if not user:
        return redirect(url_for('auth.login'))

    rec = Record.query.get_or_404(rid)
    is_admin = (str(user.role).lower() == 'admin')
    if rec.user_id != user.id and not is_admin:
        flash(f'Access denied. Your role={user.role}', 'danger')
        return redirect(url_for('records.list_records'))

    audit(user.id, 'DELETE', 'records', rec.id, f"Deleted: {rec.name}")
    db.session.delete(rec)
    db.session.commit()
    flash('Record deleted.', 'info')
    return redirect(url_for('records.list_records'))


# ── Bulk Upload ───────────────────────────────────────────────────────────────

@bp.route('/records/bulk', methods=['GET', 'POST'])
def bulk_upload():
    user = get_current_user()
    if not user:
        return redirect(url_for('auth.login'))

    summary = None
    if request.method == 'POST':
        f = request.files.get('file')
        if not f:
            flash('No file selected.', 'danger')
            return render_template('bulk_upload.html', user=user, summary=None)

        filename = f.filename.lower()
        try:
            if filename.endswith('.csv'):
                df = pd.read_csv(io.BytesIO(f.read()))
            elif filename.endswith(('.xlsx', '.xls')):
                df = pd.read_excel(io.BytesIO(f.read()))
            else:
                flash('Only CSV or Excel files accepted.', 'danger')
                return render_template('bulk_upload.html', user=user, summary=None)

            df.columns = [c.lower().strip() for c in df.columns]
            required = {'name', 'email', 'phone'}
            if not required.issubset(set(df.columns)):
                flash(f'File must have columns: {required}', 'danger')
                return render_template('bulk_upload.html', user=user, summary=None)

            records_list = df.fillna('').to_dict(orient='records')
            summary = process_bulk_records(records_list, user.id)
            audit(user.id, 'BULK_UPLOAD', 'records', details=json.dumps(summary))
            flash(f"Processed {summary['total']} records. Inserted: {summary['inserted']}", 'success')

        except Exception as e:
            flash(f'Error processing file: {str(e)}', 'danger')

    return render_template('bulk_upload.html', user=user, summary=summary)


# ── Duplicate Report ──────────────────────────────────────────────────────────

@bp.route('/records/duplicates')
def duplicates():
    user = get_current_user()
    if not user:
        return redirect(url_for('auth.login'))

    page = request.args.get('page', 1, type=int)
    logs = DuplicateLog.query.order_by(DuplicateLog.attempted_at.desc()).paginate(page=page, per_page=20, error_out=False)
    return render_template('duplicates.html', user=user, logs=logs.items, pagination=logs)


# ── Audit Logs ────────────────────────────────────────────────────────────────

@bp.route('/audit')
def audit_log():
    user = get_current_user()
    is_admin = bool(user) and (str(user.role).lower() == 'admin')
    if not is_admin:
        flash('Admin access required.', 'danger')
        return redirect(url_for('dashboard.index'))

    page = request.args.get('page', 1, type=int)
    logs = AuditLog.query.order_by(AuditLog.timestamp.desc()).paginate(page=page, per_page=25, error_out=False)
    return render_template('audit.html', user=user, logs=logs.items, pagination=logs)
