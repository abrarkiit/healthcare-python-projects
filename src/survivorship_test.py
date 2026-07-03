import jellyfish
from datetime import datetime

def golden_merge_engine(record_a, record_b):
    """
    Compares two silver-layer records, calculates field-level similarity scores,
    and constructs a unified Golden Record based on those scores.
    """
    golden_record = {}
    
    # 1. Define metadata fields to skip during the merge evaluation loop
    meta_fields = {'source_system', 'last_updated', 'silver_id'}
    all_fields = (set(record_a.keys()) | set(record_b.keys())) - meta_fields

    for field in sorted(all_fields):
        val_a = record_a.get(field)
        val_b = record_b.get(field)

        # --- RULE 1: COMPLETENESS ---
        # If one record completely lacks data for a field, take the populated one.
        if val_a and not val_b:
            golden_record[field] = val_a
            continue
        elif val_b and not val_a:
            golden_record[field] = val_b
            continue
        elif not val_a and not val_b:
            golden_record[field] = None
            continue

        # Convert to string and clean for comparison
        str_a = str(val_a).strip()
        str_b = str(val_b).strip()

        # If they are exactly the same text (ignoring case), case doesn't matter
        if str_a.lower() == str_b.lower():
            golden_record[field] = val_a  # Retain original casing
            continue

        # --- RULE 2: SCORE-BASED SURVIVORSHIP ---
        # Evaluate different strategies based on data types
        
        # Text/Name Fields (e.g., Jon vs John, Robert vs Rob)
        if field in ['first_name', 'last_name', 'middle_name']:
            # Calculate Jaro-Winkler Similarity (0.0 to 1.0)
            similarity = jellyfish.jaro_winkler_similarity(str_a.lower(), str_b.lower())
            
            # If they are highly similar variations, choose the longer, less abbreviated name
            if similarity >= 0.85:
                golden_record[field] = val_a if len(str_a) >= len(str_b) else val_b
            else:
                # If similarity is low, they might be entirely different people or a severe typo.
                # Fall back to the record from the more trusted source system.
                golden_record[field] = resolve_by_source(record_a, record_b, field)

        # Date of Birth (DOB) or Identifiers (SSN)
        elif field in ['dob', 'ssn']:
            # For critical identifiers, variations mean a data conflict.
            # We bypass string similarity and resolve immediately by system trust or recency.
            golden_record[field] = resolve_by_source(record_a, record_b, field)

        # General Text / Addresses / Contact Info
        else:
            # For addresses or emails, lean toward the longest string (most detailed)
            golden_record[field] = val_a if len(str_a) >= len(str_b) else val_b

    # 2. Append Golden Lineage Metadata
    golden_record['merged_silver_ids'] = [record_a.get('silver_id'), record_b.get('silver_id')]
    golden_record['gold_created_at'] = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
    
    return golden_record


def resolve_by_source(record_a, record_b, field):
    """
    Fallback resolver that evaluates source system authority and data recency.
    """
    SYSTEM_AUTHORITY = {
        'EMR_EPIC': 3,
        'LAB_PORTAL': 2,
        'CRM_BILLING': 1
    }
    
    trust_a = SYSTEM_AUTHORITY.get(record_a.get('source_system'), 0)
    trust_b = SYSTEM_AUTHORITY.get(record_b.get('source_system'), 0)
    
    # Trust higher-ranking source system first
    if trust_a != trust_b:
        return record_a.get(field) if trust_a > trust_b else record_b.get(field)
        
    # If source systems are equal, use the most recently updated record
    date_a = datetime.strptime(record_a.get('last_updated', '1970-01-01 00:00:00'), '%Y-%m-%d %H:%M:%S')
    date_b = datetime.strptime(record_b.get('last_updated', '1970-01-01 00:00:00'), '%Y-%m-%d %H:%M:%S')
    
    return record_a.get(field) if date_a >= date_b else record_b.get(field)


# --- RUNNING THE TEST ---
if __name__ == "__main__":
    # Silver Record 1: Has full first name, but missing phone number
    silver_record_a = {
        'silver_id': 'SRV-001',
        'source_system': 'LAB_PORTAL',
        'last_updated': '2026-05-10 14:30:00',
        'ssn': '123-45-6789',
        'first_name': 'John',  # Longer variant
        'last_name': 'Doe',
        'dob': '1984-12-11',
        'gender': 'M',
        'email': 'j.doe@hospital.com',
        'phone': None  # Missing data
    }

    # Silver Record 2: Has nickname variation, but contains the phone number
    silver_record_b = {
        'silver_id': 'SRV-002',
        'source_system': 'CRM_BILLING',
        'last_updated': '2026-06-01 09:15:00',
        'ssn': '123-45-6789',
        'first_name': 'Jon',   # Shorter typo/nickname variant
        'last_name': 'Doe',
        'dob': '1984-12-11',
        'gender': 'M',
        'email': 'jon.doe@gmail.com', # Longer, more descriptive email
        'phone': '555-0199' # Populate data missing from record A
    }

    # Generate the Gold Record
    gold_record = golden_merge_engine(silver_record_a, silver_record_b)
    
    print("✨ GENERATED GOLD RECORD ✨")
    for key, val in gold_record.items():
        print(f"  {key.upper()}: {val}")
