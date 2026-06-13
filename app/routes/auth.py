from flask import Blueprint, render_template, request, redirect, url_for, flash, make_response
from flask_jwt_extended import create_access_token, jwt_required, get_jwt_identity, unset_jwt_cookies
from werkzeug.security import generate_password_hash, check_password_hash
from app.models import User, AuditLog, db

bp = Blueprint('auth', __name__)


def log_action(user_id, action, entity, entity_id=None, details=None):
    log = AuditLog(
        user_id=user_id, action=action, entity=entity,
        entity_id=entity_id, details=details,
        ip_address=request.remote_addr
    )
    db.session.add(log)
    db.session.commit()


@bp.route('/')
def index():
    return redirect(url_for('auth.login'))


@bp.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        username = request.form.get('username', '').strip()
        password = request.form.get('password', '')
        user = User.query.filter_by(username=username, is_active=True).first()

        if user and check_password_hash(user.password_hash, password):
            token = create_access_token(identity=str(user.id))
            log_action(user.id, 'LOGIN', 'users', user.id, f'Login from {request.remote_addr}')
            resp = make_response(redirect(url_for('dashboard.index')))
            resp.set_cookie('access_token_cookie', token, httponly=True, samesite='Lax')
            return resp
        flash('Invalid username or password.', 'danger')
    return render_template('login.html')


@bp.route('/register', methods=['GET', 'POST'])
def register():
    if request.method == 'POST':
        username = request.form.get('username', '').strip()
        email = request.form.get('email', '').strip().lower()
        password = request.form.get('password', '')
        confirm = request.form.get('confirm_password', '')

        if password != confirm:
            flash('Passwords do not match.', 'danger')
            return render_template('register.html')

        if User.query.filter_by(username=username).first():
            flash('Username already taken.', 'danger')
            return render_template('register.html')

        if User.query.filter_by(email=email).first():
            flash('Email already registered.', 'danger')
            return render_template('register.html')

        user = User(
            username=username, email=email,
            password_hash=generate_password_hash(password),
            role='user'
        )
        db.session.add(user)
        db.session.commit()
        log_action(user.id, 'REGISTER', 'users', user.id)
        flash('Account created! Please log in.', 'success')
        return redirect(url_for('auth.login'))
    return render_template('register.html')


@bp.route('/logout')
def logout():
    resp = make_response(redirect(url_for('auth.login')))
    unset_jwt_cookies(resp)
    resp.delete_cookie('access_token_cookie')
    flash('Logged out successfully.', 'info')
    return resp
