import jellyfish  # Run: pip install jellyfish

def calculate_patient_match_score(patient_a, patient_b):
    # 1. Define Field Weights (Must sum up to 1.0)
    weights = {
        'ssn': 0.40,
        'last_name': 0.20,
        'first_name': 0.15,
        'dob': 0.15,
        'gender': 0.10
    }
    
    scores = {}

    # 2. Calculate SSN Score (Exact match only)
    if patient_a['ssn'] and patient_b['ssn']:
        scores['ssn'] = 1.0 if patient_a['ssn'] == patient_b['ssn'] else 0.0
    else:
        scores['ssn'] = 0.0  # Missing data penalized or handled neutrally

    # 3. Calculate Name Scores using Jaro-Winkler (Excellent for typos and prefixes)
    scores['first_name'] = jellyfish.jaro_winkler_similarity(patient_a['first_name'], patient_b['first_name'])
    scores['last_name'] = jellyfish.jaro_winkler_similarity(patient_a['last_name'], patient_b['last_name'])

    # 4. Calculate Date of Birth Score using Levenshtein Distance
    # (Catches keystroke swaps like 1984-12-11 vs 1984-11-12)
    dob_sim = jellyfish.levenshtein_distance(patient_a['dob'], patient_b['dob'])
    # Convert edit distance to a 0 to 1 similarity ratio (DOB string length is 10)
    scores['dob'] = max(0.0, (10 - dob_sim) / 10.0)

    # 5. Calculate Gender Score (Exact match only)
    scores['gender'] = 1.0 if patient_a['gender'] == patient_b['gender'] else 0.0

    # 6. Apply Weights to calculate the Final Aggregated Score
    final_score = (
        (scores['ssn'] * weights['ssn']) +
        (scores['last_name'] * weights['last_name']) +
        (scores['first_name'] * weights['first_name']) +
        (scores['dob'] * weights['dob']) +
        (scores['gender'] * weights['gender'])
    )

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

    score, individual_scores = calculate_patient_match_score(patient_a, patient_b)
    print(f"Final Match Score: {score}")
    print("Individual Scores:")
    for field, score in individual_scores.items():
        print(f"  {field.capitalize()}: {score}")