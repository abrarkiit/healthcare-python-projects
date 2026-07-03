import jellyfish

def calculate_patient_match_score_v2(patient_a, patient_b):
    # 1. Define base field weights
    base_weights = {
        'ssn': 0.40,
        'last_name': 0.20,
        'first_name': 0.15,
        'dob': 0.15,
        'gender': 0.10
    }
    
    scores = {}
    available_weights = 0.0

    # Helper function to safely clean and extract strings
    def clean_val(patient, field):
        val = patient.get(field)
        return str(val).strip().upper() if val is not None else None

    # Clean data upfront
    a_ssn, b_ssn = clean_val(patient_a, 'ssn'), clean_val(patient_b, 'ssn')
    a_first, b_first = clean_val(patient_a, 'first_name'), clean_val(patient_b, 'first_name')
    a_last, b_last = clean_val(patient_a, 'last_name'), clean_val(patient_b, 'last_name')
    a_dob, b_dob = clean_val(patient_a, 'dob'), clean_val(patient_b, 'dob')
    a_gender, b_gender = clean_val(patient_a, 'gender'), clean_val(patient_b, 'gender')

    # 2. Match SSN (Exact)
    if a_ssn and b_ssn:
        scores['ssn'] = 1.0 if a_ssn == b_ssn else 0.0
        available_weights += base_weights['ssn']

    # 3. Match First Name (Jaro-Winkler)
    if a_first and b_first:
        scores['first_name'] = jellyfish.jaro_winkler_similarity(a_first, b_first)
        available_weights += base_weights['first_name']

    # 4. Match Last Name (Jaro-Winkler)
    if a_last and b_last:
        scores['last_name'] = jellyfish.jaro_winkler_similarity(a_last, b_last)
        available_weights += base_weights['last_name']

    # 5. Match DOB (Levenshtein)
    if a_dob and b_dob:
        dob_sim = jellyfish.levenshtein_distance(a_dob, b_dob)
        max_len = max(len(a_dob), len(b_dob), 1)
        scores['dob'] = max(0.0, (max_len - dob_sim) / max_len)
        available_weights += base_weights['dob']

    # 6. Match Gender (Exact)
    if a_gender and b_gender:
        scores['gender'] = 1.0 if a_gender == b_gender else 0.0
        available_weights += base_weights['gender']

    # 7. Dynamically Normalize Score based on available data
    if available_weights == 0:
        return 0.0, scores

    weighted_sum = sum(scores[field] * base_weights[field] for field in scores)
    final_score = weighted_sum / available_weights

    return round(final_score, 2), scores

if __name__ == "__main__":
    # Example patient records for testing
    patient_a = {
        'ssn': '123-45-6789',
        'first_name': 'John',
        'last_name': 'Doe',
        'dob': '1984-12-11',
        'gender': 'M'
    }

    patient_b = {
        'ssn': '123-45-6789',
        'first_name': 'Jon',
        'last_name': 'Doe',
        'dob': '1984-12-11',
        'gender': 'M'
    }

    score, individual_scores = calculate_patient_match_score_v2(patient_a, patient_b)
    print(f"Final Match Score: {score}")
    print("Individual Scores:")
    for field, score in individual_scores.items():
        print(f"  {field.capitalize()}: {score}")