"""Seed the DB with demo records including duplicates and near-duplicates."""
import sys, os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from app import create_app, db
from app.engine import validate_record, classify_record, generate_fingerprint
from app.models import Record, User

app = create_app()

SEED_RECORDS = [
    {'name': 'Harini Rajesh', 'email': 'harini@example.com', 'phone': '9876543210', 'category': 'customer'},
    {'name': 'Ravi Kumar', 'email': 'ravi.kumar@example.com', 'phone': '8765432109', 'category': 'employee'},
    {'name': 'Priya Sharma', 'email': 'priya.s@example.com', 'phone': '7654321098', 'category': 'customer'},
    {'name': 'Arjun Mehta', 'email': 'arjun@example.com', 'phone': '6543210987', 'category': 'vendor'},
    {'name': 'Deepa Nair', 'email': 'deepa.nair@example.com', 'phone': '5432109876', 'category': 'employee'},
    {'name': 'Vikram Singh', 'email': 'vikram@example.com', 'phone': '4321098765', 'category': 'customer'},
    {'name': 'Ananya Reddy', 'email': 'ananya.r@example.com', 'phone': '3210987654', 'category': 'general'},
    {'name': 'Karthik Raj', 'email': 'karthik@example.com', 'phone': '2109876543', 'category': 'employee'},
    # Near-duplicate attempts (will be logged but not inserted)
    {'name': 'HARINI R', 'email': 'harini2@example.com', 'phone': '9876543210'},
    {'name': 'Harini Raj', 'email': 'harini3@example.com', 'phone': '9876543210'},
    # Exact duplicate attempt
    {'name': 'Ravi Kumar', 'email': 'ravi.kumar@example.com', 'phone': '8765432109'},
]

with app.app_context():
    admin = User.query.filter_by(username='admin').first()
    for row in SEED_RECORDS:
        v = validate_record(row)
        if not v['valid']:
            print(f"Invalid: {row} — {v['errors']}")
            continue
        c = v['cleaned']
        result = classify_record(c, admin.id)
        if result['allow_insert']:
            from app.models import Record
            rec = Record(
                name=c['name'], email=c['email'], phone=c['phone'],
                address=c.get('address', ''), category=c.get('category', 'general'),
                fingerprint=result['fingerprint'], user_id=admin.id
            )
            db.session.add(rec)
            db.session.commit()
            print(f"✓ Inserted: {c['name']} ({result['classification']})")
        else:
            print(f"✗ Rejected: {c['name']} — {result['classification']} ({result['confidence']:.0f}%)")

print("\nSeed complete.")
