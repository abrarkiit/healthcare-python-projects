import jellyfish
from datetime import datetime

def golden_merge_engine_with_logging(record_a, record_b):
    """
    Compares two silver-layer records, calculates and prints field-level 
    similarity scores, and constructs a unified Golden Record.
    """
    golden_record = {}
    
    # Metadata fields to skip during the merge evaluation loop
    meta_fields = {'source_system', 'last_updated', 'silver_id'}
    all_fields = (set(record_a.keys()) | set(record_b.keys())) - meta_fields

    print(f"\n=== 🔍 EVALUATING SILVER MERGE: {record_a['silver_id']} ↔ {record_b['silver_id']} ===")

    for field in sorted(all_fields):
        val_a = record_a.get(field)
        val_b = record_b.get(field)

        # --- RULE 1: COMPLETENESS ---
        if val_a and not val_b:
            print(f"[{field.upper()}] Score: N/A | Reason: Missing in Record B. Surviving Value: '{val_a}'")
            golden_record[field] = val_a
            continue
        elif val_b and not val_a:
            print(f"[{field.upper()}] Score: N/A | Reason: Missing in Record A. Surviving Value: '{val_b}'")
            golden_record[field] = val_b
            continue
        elif not val_a and not val_b:
            print(f"[{field.upper()}] Score: N/A | Reason: Both records are empty.")
            golden_record[field] = None
            continue

        str_a = str(val_a).strip()
        str_b = str(val_b).strip()

        # Exact Match Check
        if str_a.lower() == str_b.lower():
            print(f"[{field.upper()}] Score: 1.00 (Exact Match) | Surviving Value: '{val_a}'")
            golden_record[field] = val_a 
            continue

        # --- RULE 2: SCORE-BASED SURVIVORSHIP ---
        
        # Name Fields using Jaro-Winkler Similarity
        if field in ['first_name', 'last_name', 'middle_name']:
            similarity = jellyfish.jaro_winkler_similarity(str_a.lower(), str_b.lower())
            
            if similarity >= 0.85:
                # Choose the longer string if they are highly similar variations
                survivor = val_a if len(str_a) >= len(str_b) else val_b
                print(f"[{field.upper()}] Score: {similarity:.2f} (High Similarity) | Action: Kept longer variant. Surviving Value: '{survivor}'")
                golden_record[field] = survivor
            else:
                # Low similarity means conflict -> Fallback to system trust/recency
                survivor = resolve_by_source(record_a, record_b, field)
                print(f"[{field.upper()}] Score: {similarity:.2f} (Low Similarity/Conflict) | Action: Resolved by System Trust. Surviving Value: '{survivor}'")
                golden_record[field] = survivor

        # Critical Unique Identifiers (Bypass similarity strings, verify conflict)
        elif field in ['dob', 'ssn']:
            survivor = resolve_by_source(record_a, record_b, field)
            print(f"[{field.upper()}] Score: 0.00 (Data Mismatch) | Action: Critical identifier conflict resolved by System Trust. Surviving Value: '{survivor}'")
            golden_record[field] = survivor

        # General Text / Addresses / Contact Info (Using Length Metric)
        else:
            survivor = val_a if len(str_a) >= len(str_b) else val_b
            print(f"[{field.upper()}] Score: N/A (Text Length Comp) | Length A: {len(str_a)}, Length B: {len(str_b)} | Surviving Value: '{survivor}'")
            golden_record[field] = survivor

    # Append Golden Lineage Metadata
    golden_record['merged_silver_ids'] = [record_a.get('silver_id'), record_b.get('silver_id')]
    golden_record['gold_created_at'] = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
    
    return golden_record


def resolve_by_source(record_a, record_b, field):
    """Fallback resolver evaluating source system authority."""
    SYSTEM_AUTHORITY = {
        'EMR_EPIC': 3,
        'LAB_PORTAL': 2,
        'CRM_BILLING': 1
    }
    
    trust_a = SYSTEM_AUTHORITY.get(record_a.get('source_system'), 0)
    trust_b = SYSTEM_AUTHORITY.get(record_b.get('source_system'), 0)
    
    if trust_a != trust_b:
        return record_a.get(field) if trust_a > trust_b else record_b.get(field)
        
    date_a = datetime.strptime(record_a.get('last_updated', '1970-01-01 00:00:00'), '%Y-%m-%d %H:%M:%S')
    date_b = datetime.strptime(record_b.get('last_updated', '1970-01-01 00:00:00'), '%Y-%m-%d %H:%M:%S')
    
    return record_a.get(field) if date_a >= date_b else record_b.get(field)


# --- TEST EXECUTION ---
if __name__ == "__main__":
    silver_record_a = {
        'silver_id': 'SRV-001',
        'source_system': 'LAB_PORTAL',
        'last_updated': '2026-05-10 14:30:00',
        'ssn': '123-45-6789',
        'first_name': 'John',
        'last_name': 'Doe',
        'dob': '1984-12-11',
        'gender': 'M',
        'email': 'j.doe@hospital.com',
        'phone': None
    }

    silver_record_b = {
        'silver_id': 'SRV-002',
        'source_system': 'CRM_BILLING',
        'last_updated': '2026-06-01 09:15:00',
        'ssn': '123-45-6789',
        'first_name': 'Jon',
        'last_name': 'Doe',
        'dob': '1984-12-11',
        'gender': 'M',
        'email': 'jon.doe@gmail.com',
        'phone': '555-0199'
    }

    gold_record = golden_merge_engine_with_logging(silver_record_a, silver_record_b)
    
    print("\n✨ FINAL GENERATED GOLD RECORD ✨")
    for key, val in gold_record.items():
        print(f"  {key.upper()}: {val}")
