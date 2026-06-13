import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pytest
from app import create_app, db
from app.engine import (
    validate_record, generate_fingerprint, normalize_name,
    validate_email, validate_phone, clean_phone
)


@pytest.fixture
def app():
    app = create_app()
    app.config['TESTING'] = True
    app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///:memory:'
    with app.app_context():
        db.create_all()
        yield app
        db.drop_all()


@pytest.fixture
def client(app):
    return app.test_client()


# ── Validation Tests ──────────────────────────────────────────────────────────

class TestValidation:
    def test_valid_email(self):
        assert validate_email('user@example.com') is True
        assert validate_email('user.name+tag@domain.co.in') is True

    def test_invalid_email(self):
        assert validate_email('notanemail') is False
        assert validate_email('@nodomain.com') is False
        assert validate_email('user@') is False

    def test_valid_phone(self):
        assert validate_phone('9876543210') is True
        assert validate_phone('+91 98765 43210') is True
        assert validate_phone('(040) 2345-6789') is True

    def test_invalid_phone(self):
        assert validate_phone('123') is False
        assert validate_phone('abcdefghij') is False

    def test_clean_phone(self):
        assert clean_phone('+91-9876-543210') == '919876543210'
        assert clean_phone('(040) 2345-6789') == '04023456789'

    def test_valid_record(self):
        r = validate_record({'name': 'Harini Raj', 'email': 'harini@example.com', 'phone': '9876543210'})
        assert r['valid'] is True
        assert r['cleaned']['name'] == 'Harini Raj'
        assert r['cleaned']['email'] == 'harini@example.com'

    def test_invalid_record_short_name(self):
        r = validate_record({'name': 'H', 'email': 'h@x.com', 'phone': '9876543210'})
        assert r['valid'] is False
        assert any('Name' in e for e in r['errors'])

    def test_invalid_record_bad_email(self):
        r = validate_record({'name': 'Test User', 'email': 'notvalid', 'phone': '9876543210'})
        assert r['valid'] is False

    def test_name_normalization(self):
        assert normalize_name('HARINI R') == 'harini r'
        assert normalize_name('  Harini   Raj  ') == 'harini raj'
        assert normalize_name('Harini-Raj!') == 'hariniraj'


# ── Fingerprint Tests ─────────────────────────────────────────────────────────

class TestFingerprint:
    def test_same_input_same_fingerprint(self):
        fp1 = generate_fingerprint('Harini Raj', 'harini@example.com', '9876543210')
        fp2 = generate_fingerprint('Harini Raj', 'harini@example.com', '9876543210')
        assert fp1 == fp2

    def test_different_input_different_fingerprint(self):
        fp1 = generate_fingerprint('Harini Raj', 'harini@example.com', '9876543210')
        fp2 = generate_fingerprint('Ravi Kumar', 'ravi@example.com', '8765432109')
        assert fp1 != fp2

    def test_case_insensitive_name(self):
        fp1 = generate_fingerprint('harini raj', 'harini@example.com', '9876543210')
        fp2 = generate_fingerprint('HARINI RAJ', 'harini@example.com', '9876543210')
        assert fp1 == fp2

    def test_fingerprint_is_64_chars(self):
        fp = generate_fingerprint('Test User', 'test@example.com', '1234567890')
        assert len(fp) == 64


# ── API Tests ─────────────────────────────────────────────────────────────────

class TestAPI:
    def test_login_success(self, client):
        resp = client.post('/api/v1/auth/login', json={'username': 'admin', 'password': 'admin123'})
        assert resp.status_code == 200
        data = resp.get_json()
        assert 'token' in data

    def test_login_wrong_password(self, client):
        resp = client.post('/api/v1/auth/login', json={'username': 'admin', 'password': 'wrong'})
        assert resp.status_code == 401

    def test_records_requires_auth(self, client):
        resp = client.get('/api/v1/records')
        assert resp.status_code == 401

    def test_create_and_detect_duplicate(self, client):
        login = client.post('/api/v1/auth/login', json={'username': 'admin', 'password': 'admin123'})
        token = login.get_json()['token']
        headers = {'Authorization': f'Bearer {token}'}

        payload = {'name': 'Priya Sharma', 'email': 'priya@test.com', 'phone': '7654321098'}
        r1 = client.post('/api/v1/records', json=payload, headers=headers)
        assert r1.status_code == 201

        r2 = client.post('/api/v1/records', json=payload, headers=headers)
        assert r2.status_code == 409
        assert 'Duplicate' in r2.get_json()['classification']

    def test_summary_endpoint(self, client):
        login = client.post('/api/v1/auth/login', json={'username': 'admin', 'password': 'admin123'})
        token = login.get_json()['token']
        resp = client.get('/api/v1/reports/summary', headers={'Authorization': f'Bearer {token}'})
        assert resp.status_code == 200
        data = resp.get_json()
        assert 'total_records' in data


if __name__ == '__main__':
    pytest.main([__file__, '-v'])
