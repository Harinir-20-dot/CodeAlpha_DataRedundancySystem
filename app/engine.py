import hashlib
import re
import unicodedata
from fuzzywuzzy import fuzz
from app.models import Record, DuplicateLog, db


# ── Validation Engine ──────────────────────────────────────────────────────────

def normalize_name(name: str) -> str:
    name = unicodedata.normalize('NFKD', name).encode('ascii', 'ignore').decode('ascii')
    name = re.sub(r'[^a-zA-Z\s]', '', name)
    return ' '.join(name.lower().split())


def validate_email(email: str) -> bool:
    pattern = r'^[a-zA-Z0-9._%+\-]+@[a-zA-Z0-9.\-]+\.[a-zA-Z]{2,}$'
    return bool(re.match(pattern, email.strip()))


def validate_phone(phone: str) -> bool:
    cleaned = re.sub(r'[\s\-\(\)\+]', '', phone)
    return bool(re.match(r'^\d{7,15}$', cleaned))


def clean_phone(phone: str) -> str:
    return re.sub(r'[\s\-\(\)\+]', '', phone)


def validate_record(data: dict) -> dict:
    """Returns {'valid': bool, 'errors': [], 'cleaned': {}}"""
    errors = []
    cleaned = {}

    name = data.get('name', '').strip()
    if not name or len(name) < 2:
        errors.append('Name must be at least 2 characters.')
    else:
        cleaned['name'] = ' '.join(name.split())

    email = data.get('email', '').strip().lower()
    if not validate_email(email):
        errors.append('Invalid email format.')
    else:
        cleaned['email'] = email

    phone = data.get('phone', '').strip()
    if not validate_phone(phone):
        errors.append('Invalid phone number (7–15 digits).')
    else:
        cleaned['phone'] = clean_phone(phone)

    cleaned['address'] = re.sub(r'\s+', ' ', data.get('address', '').strip())
    cleaned['category'] = data.get('category', 'general').strip().lower()

    return {'valid': len(errors) == 0, 'errors': errors, 'cleaned': cleaned}


# ── Fingerprint Engine ─────────────────────────────────────────────────────────

def generate_fingerprint(name: str, email: str, phone: str) -> str:
    norm = normalize_name(name)
    raw = f"{norm}|{email.lower().strip()}|{clean_phone(phone)}"
    return hashlib.sha256(raw.encode('utf-8')).hexdigest()


# ── Duplicate / Near-Duplicate Detection ──────────────────────────────────────

def classify_record(data: dict, user_id: int) -> dict:
    """
    Main classification entry point.
    Returns classification dict + whether to proceed with insert.
    """
    name = data['name']
    email = data['email']
    phone = data['phone']

    # 1. Exact fingerprint match
    fingerprint = generate_fingerprint(name, email, phone)
    existing = Record.query.filter_by(fingerprint=fingerprint).first()
    if existing:
        result = {
            'classification': 'Exact Duplicate',
            'confidence': 100.0,
            'reason': f'Fingerprint matched record ID {existing.id}',
            'allow_insert': False,
            'fingerprint': fingerprint,
            'matched_id': existing.id
        }
        _log_duplicate(data, result, user_id, existing.id)
        return result

    # 2. Email exact match (different name/phone)
    email_match = Record.query.filter_by(email=email).first()
    if email_match:
        result = {
            'classification': 'Exact Duplicate',
            'confidence': 99.0,
            'reason': f'Email already exists in record ID {email_match.id}',
            'allow_insert': False,
            'fingerprint': fingerprint,
            'matched_id': email_match.id
        }
        _log_duplicate(data, result, user_id, email_match.id)
        return result

    # 3. Near-duplicate fuzzy check
    norm_input = normalize_name(name)
    all_records = Record.query.filter_by(status='active').all()

    best_score = 0
    best_record = None
    for rec in all_records:
        norm_existing = normalize_name(rec.name)
        score = max(
            fuzz.ratio(norm_input, norm_existing),
            fuzz.token_sort_ratio(norm_input, norm_existing),
            fuzz.token_set_ratio(norm_input, norm_existing)
        )
        # Also check phone similarity
        phone_match = clean_phone(phone) == clean_phone(rec.phone)
        if phone_match:
            score = max(score, 90)
        if score > best_score:
            best_score = score
            best_record = rec

    if best_score >= 95:
        result = {
            'classification': 'Near Duplicate',
            'confidence': float(best_score),
            'reason': f'High name/data similarity ({best_score}%) with record ID {best_record.id}',
            'allow_insert': False,
            'fingerprint': fingerprint,
            'matched_id': best_record.id
        }
        _log_duplicate(data, result, user_id, best_record.id)
        return result

    if best_score >= 80:
        result = {
            'classification': 'Potential False Positive',
            'confidence': float(best_score),
            'reason': f'Moderate similarity ({best_score}%) with record ID {best_record.id} — review recommended',
            'allow_insert': True,
            'fingerprint': fingerprint,
            'matched_id': best_record.id if best_record else None
        }
        _log_duplicate(data, result, user_id, best_record.id if best_record else None)
        return result

    # 4. Unique
    return {
        'classification': 'Unique',
        'confidence': 100.0 - best_score,
        'reason': 'No matching records found',
        'allow_insert': True,
        'fingerprint': fingerprint,
        'matched_id': None
    }


def _log_duplicate(data: dict, result: dict, user_id: int, original_id):
    log = DuplicateLog(
        attempted_name=data['name'],
        attempted_email=data['email'],
        attempted_phone=data['phone'],
        classification=result['classification'],
        confidence=result['confidence'],
        reason=result['reason'],
        original_record_id=original_id,
        user_id=user_id
    )
    db.session.add(log)
    db.session.commit()


# ── Bulk Processing ────────────────────────────────────────────────────────────

def process_bulk_records(records_list: list, user_id: int) -> dict:
    summary = {
        'total': len(records_list),
        'inserted': 0,
        'exact_duplicates': 0,
        'near_duplicates': 0,
        'false_positives': 0,
        'invalid': 0,
        'errors': []
    }
    from app.models import Record

    for i, row in enumerate(records_list):
        validation = validate_record(row)
        if not validation['valid']:
            summary['invalid'] += 1
            summary['errors'].append({'row': i + 1, 'errors': validation['errors']})
            continue

        cleaned = validation['cleaned']
        result = classify_record(cleaned, user_id)

        if result['classification'] == 'Exact Duplicate':
            summary['exact_duplicates'] += 1
        elif result['classification'] == 'Near Duplicate':
            summary['near_duplicates'] += 1
        elif result['classification'] == 'Potential False Positive':
            summary['false_positives'] += 1
            if result['allow_insert']:
                _insert_record(cleaned, result['fingerprint'], user_id)
                summary['inserted'] += 1
        elif result['classification'] == 'Unique':
            _insert_record(cleaned, result['fingerprint'], user_id)
            summary['inserted'] += 1

    return summary


def _insert_record(cleaned: dict, fingerprint: str, user_id: int):
    rec = Record(
        name=cleaned['name'],
        email=cleaned['email'],
        phone=cleaned['phone'],
        address=cleaned.get('address', ''),
        category=cleaned.get('category', 'general'),
        fingerprint=fingerprint,
        user_id=user_id
    )
    db.session.add(rec)
    db.session.commit()
