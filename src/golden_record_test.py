from datetime import datetime

def create_golden_record(patient_a, patient_b):
    """
    Merges two matching patient records into a single Golden Record
    using a multi-tiered survivorship strategy.
    """
    # Define source system hierarchy (Higher number = More Trusted)
    SYSTEM_TRUST = {
        'EPIC_EHR': 3,
        'LAB_SYSTEM': 2,
        'BILLING_PORTAL': 1
    }
    
    # Helper to parse dates safely for recency checks
    def get_date(record):
        try:
            return datetime.strptime(record.get('last_updated', ''), '%Y-%m-%d %H:%M:%S')
        except ValueError:
            return datetime.min # Return oldest possible date if missing

    golden_record = {}
    
    # 1. Determine Record-Level Tie Breakers upfront
    trust_a = SYSTEM_TRUST.get(patient_a.get('source_system'), 0)
    trust_b = SYSTEM_TRUST.get(patient_b.get('source_system'), 0)
    
    recency_a = get_date(patient_a)
    recency_b = get_date(patient_b)

    # Compile a unique list of all fields present across both records
    all_fields = set(patient_a.keys()) | set(patient_b.keys())
    # Metadata fields to exclude from field-level merging logic
    meta_fields = {'source_system', 'last_updated', 'internal_id'}

    for field in sorted(all_fields):
        if field in meta_fields:
            continue
            
        val_a = patient_a.get(field)
        val_b = patient_b.get(field)

        # Rule 1: Completeness (If one is missing, take the other)
        if val_a and not val_b:
            golden_record[field] = val_a
            continue
        elif val_b and not val_a:
            golden_record[field] = val_b
            continue
        elif not val_a and not val_b:
            golden_record[field] = None
            continue

        # Rule 2: Source System Reliability Tie-Breaker
        if trust_a != trust_b:
            golden_record[field] = val_a if trust_a > trust_b else val_b
            continue

        # Rule 3: Recency Tie-Breaker (Newer data wins)
        if recency_a != recency_b:
            golden_record[field] = val_a if recency_a > recency_b else val_b
            continue

        # Rule 4: Field Length / Specificity (e.g., "Robert" wins over "Rob")
        if isinstance(val_a, str) and isinstance(val_b, str):
            golden_record[field] = val_a if len(val_a) >= len(val_b) else val_b
            continue

        # Absolute fallback: Default to Record A
        golden_record[field] = val_a

    # Append Golden Metadata
    golden_record['merged_records'] = [patient_a.get('internal_id'), patient_b.get('internal_id')]
    golden_record['golden_generated_at'] = datetime.now().strftime('%Y-%m-%d %H:%M:%S')

    return golden_record


# --- TEST DRIVE THE SURVIVORSHIP ENGINE ---
if __name__ == "__main__":
    # Record A: Older update, but comes from a highly trusted EHR system
    record_epic = {
        'internal_id': 'P-101',
        'source_system': 'EPIC_EHR',
        'last_updated': '2026-01-01 08:00:00',
        'ssn': '123-45-6789',
        'first_name': 'Robert',
        'last_name': 'Doe',
        'dob': '1984-12-11',
        'gender': 'M',
        'email': 'rob.doe12@email.com',
        'phone': '555-0199' # Has phone
    }

    # Record B: Brand new update, but from a less trusted billing portal
    record_billing = {
        'internal_id': 'P-99x',
        'source_system': 'BILLING_PORTAL',
        'last_updated': '2026-07-01 12:00:00',
        'ssn': '123-45-6789',
        'first_name': 'Rob', # Abbreviated
        'last_name': 'Doe',
        'dob': '1984-12-11',
        'gender': 'M',
        'email': 'rob.doe@email.com', # Has email which Epic lacks
        'phone': '555-019' # Has phone
    }

    golden = create_golden_record(record_epic, record_billing)
    
    print("--- GOLDEN RECORD RESULT ---")
    for k, v in golden.items():
        print(f"{k}: {v}")
