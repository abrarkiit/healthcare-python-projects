import streamlit as st
import sqlite3
import pandas as pd
import uuid
import jellyfish
import re

# ============================================================================
# SYSTEM CONFIGURATIONS & CORE DATABASE INIT
# ============================================================================
MANUAL_REVIEW_THRESHOLD = 0.70
AUTO_MERGE_THRESHOLD = 0.95
FIELD_WEIGHTS = {'ssn': 0.40, 'last_name': 0.20, 'first_name': 0.15, 'dob': 0.15, 'gender': 0.10}

def get_db_connection():
    # Using a physical local file so the database persistent state holds across Streamlit refreshes
    return sqlite3.connect("mdm_local_workspace.db", check_same_thread=False)

def validate_ssn(ssn):
    if pd.isna(ssn) or ssn is None: return None
    cleaned = re.sub(r'\D', '', str(ssn))
    return cleaned if len(cleaned) == 9 else None

def validate_data_quality(row, field_mapping):
    """
    Validates data quality for a record.
    
    Args:
        row: The data row to validate
        field_mapping: Dict with keys 'first_name', 'last_name', 'dob' containing the field names to check
    
    Returns:
        1 if data quality passes, 0 otherwise
    """
    first_name = row.get(field_mapping['first_name'])
    last_name = row.get(field_mapping['last_name'])
    dob = row.get(field_mapping['dob'])
    ssn_c = validate_ssn(row.get(field_mapping.get('ssn_field', 'ssn')))
    
    return 1 if pd.notna(first_name) and pd.notna(last_name) and ssn_c and dob else 0

def calculate_patient_match_score(p1, p2):
    scores = {}
    scores['ssn'] = 1.0 if p1['ssn'] and p2['ssn'] and p1['ssn'] == p2['ssn'] else 0.0
    scores['first_name'] = jellyfish.jaro_winkler_similarity(str(p1['first_name']), str(p2['first_name']))
    scores['last_name'] = jellyfish.jaro_winkler_similarity(str(p1['last_name']), str(p2['last_name']))
    
    if p1['dob'] and p2['dob']:
        dob_sim = jellyfish.levenshtein_distance(str(p1['dob']), str(p2['dob']))
        scores['dob'] = max(0.0, (10 - dob_sim) / 10.0)
    else:
        scores['dob'] = 0.0
        
    scores['gender'] = 1.0 if p1['gender'] and p2['gender'] and p1['gender'] == p2['gender'] else 0.0
    return round(sum(scores[f] * FIELD_WEIGHTS[f] for f in FIELD_WEIGHTS), 2)

# ============================================================================
# ENGINE PIPELINE PROCESSING LOGIC
# ============================================================================
def initialize_and_run_initial_pipeline():
    """Drops tables, seeds data, runs steps 1, 2, and 3 into the database file."""
    conn = get_db_connection()
    cursor = conn.cursor()
    
    for table in ['bronze_crm_records', 'bronze_erp_records', 'silver_customers', 'rejected_records', 'match_remediation_log', 'gold_customer_master', 'gold_customer_xref']:
        cursor.execute(f"DROP TABLE IF EXISTS {table}")

    cursor.execute("CREATE TABLE bronze_crm_records (raw_id TEXT, raw_first_name TEXT, raw_last_name TEXT, raw_ssn TEXT, raw_dob TEXT, raw_gender TEXT, source_system TEXT)")
    cursor.execute("CREATE TABLE bronze_erp_records (raw_uid TEXT, raw_fname TEXT, raw_lname TEXT, raw_tax_id TEXT, raw_birthdate TEXT, raw_sex TEXT, source_system TEXT)")
    cursor.execute("CREATE TABLE silver_customers (internal_id TEXT PRIMARY KEY, first_name TEXT, last_name TEXT, ssn TEXT, dob TEXT, gender TEXT, source_system TEXT, dq_passed INTEGER)")
    cursor.execute("CREATE TABLE rejected_records (internal_id TEXT PRIMARY KEY, first_name TEXT, last_name TEXT, ssn TEXT, dob TEXT, gender TEXT, source_system TEXT, dq_passed INTEGER)")
    cursor.execute("CREATE TABLE match_remediation_log (remediation_id INTEGER PRIMARY KEY AUTOINCREMENT, source_record_id_1 TEXT, source_record_id_2 TEXT, rule_name TEXT, rule_type TEXT, match_score REAL, review_status TEXT, assigned_steward TEXT)")
    cursor.execute("CREATE TABLE gold_customer_master (master_customer_id TEXT PRIMARY KEY, consolidated_name TEXT, consolidated_ssn TEXT,consolidated_email TEXT, consolidated_dob TEXT, consolidated_gender TEXT, merged_records TEXT)")
    cursor.execute("CREATE TABLE gold_customer_xref (xref_id INTEGER PRIMARY KEY AUTOINCREMENT, master_customer_id TEXT, source_system TEXT, source_record_id TEXT, match_rule_applied TEXT, match_type_applied TEXT, score_applied REAL)")

    cursor.execute("INSERT INTO bronze_crm_records VALUES ('CRM-01', 'Johnathan', 'Smith', '999-11-2222', '1980-05-14', 'M', 'CRM_SYSTEM')")
    cursor.execute("INSERT INTO bronze_crm_records VALUES ('CRM-02', NULL, 'ErrorRow', '000-11-2222', '1995-01-01', 'F', 'CRM_SYSTEM')") # Fails DQ
    cursor.execute("INSERT INTO bronze_crm_records VALUES ('CRM-03', 'Alice', 'Lin', '999-55-66', '1992-01-22', 'F', 'CRM_SYSTEM')")
    cursor.execute("INSERT INTO bronze_erp_records VALUES ('ERP-100', 'John', 'Smith', '999112222', '1980-05-14', 'M', 'ERP_SYSTEM')")    # Auto-Merges
    cursor.execute("INSERT INTO bronze_erp_records VALUES ('ERP-200', 'Alis', 'Lynn', '999-55-6666', '1992-01-22', 'F', 'ERP_SYSTEM')")     # Trapped for manual review
    
    # CASE 1: Typo and Transposed Birthdate (Fuzzy Score ~78%)
    cursor.execute("INSERT INTO bronze_crm_records VALUES ('CRM-90', 'Rob', 'Meyers', '999-22-3333', '1975-08-12', 'M', 'CRM_SYSTEM')")
    cursor.execute("INSERT INTO bronze_erp_records VALUES ('ERP-900', 'Robert', 'Myers', '999223333', '1975-12-08', 'M', 'ERP_SYSTEM')")
    
    # CASE 2: Name Change due to Marriage (Fuzzy Score ~74%)
    cursor.execute("INSERT INTO bronze_crm_records VALUES ('CRM-91', 'Sarah', 'Conner', '999-44-5555', '1988-11-23', 'F', 'CRM_SYSTEM')")
    cursor.execute("INSERT INTO bronze_erp_records VALUES ('ERP-901', 'Sarah', 'Hamilton', '999445555', '1988-11-23', 'F', 'ERP_SYSTEM')")

    # CASE 3: Near-Identical Twins or Family Members (Fuzzy Score ~82% - High Risk!)
    cursor.execute("INSERT INTO bronze_crm_records VALUES ('CRM-92', 'Michael', 'Green', '999-77-8888', '1963-09-09', 'M', 'CRM_SYSTEM')")
    cursor.execute("INSERT INTO bronze_erp_records VALUES ('ERP-902', 'Michelle', 'Green', '999778888', '1963-09-09', 'F', 'ERP_SYSTEM')")

    conn.commit()

    # Step 1 & 2: Process to Silver
    df_crm = pd.read_sql("SELECT * FROM bronze_crm_records", conn)
    df_erp = pd.read_sql("SELECT * FROM bronze_erp_records", conn)
    silver_records = []
    
    for _, row in df_crm.iterrows():
        ssn_c = validate_ssn(row['raw_ssn'])
        dq = validate_data_quality(row, {'first_name': 'raw_first_name', 'last_name': 'raw_last_name', 'dob': 'raw_dob', 'ssn_field': 'raw_ssn'})
        silver_records.append({'internal_id': row['raw_id'], 'first_name': row['raw_first_name'], 'last_name': row['raw_last_name'], 'ssn': ssn_c, 'dob': row['raw_dob'], 'gender': row['raw_gender'], 'source_system': row['source_system'], 'dq_passed': dq})
        
    for _, row in df_erp.iterrows():
        ssn_c = validate_ssn(row['raw_tax_id'])
        dq = validate_data_quality(row, {'first_name': 'raw_fname', 'last_name': 'raw_lname', 'dob': 'raw_birthdate', 'ssn_field': 'raw_tax_id'})
        silver_records.append({'internal_id': row['raw_uid'], 'first_name': row['raw_fname'], 'last_name': row['raw_lname'], 'ssn': ssn_c, 'dob': row['raw_birthdate'], 'gender': row['raw_sex'], 'source_system': row['source_system'], 'dq_passed': dq})

    df_silver = pd.DataFrame(silver_records)
    df_silver[df_silver['dq_passed'] == 1].to_sql('silver_customers', con=conn, if_exists='append', index=False)
    df_silver[df_silver['dq_passed'] != 1].to_sql('rejected_records', con=conn, if_exists='append', index=False)

    # Step 3: Match and Merge Evaluation Engine
    df_s = pd.read_sql("SELECT * FROM silver_customers", conn)
    records = df_s.to_dict('records')
    processed_ids = set()

    for i in range(len(records)):
        for j in range(i + 1, len(records)):
            r1, r2 = records[i], records[j]
            if r1['internal_id'] in processed_ids or r2['internal_id'] in processed_ids: continue
            score = calculate_patient_match_score(r1, r2)
            
            if score >= AUTO_MERGE_THRESHOLD:
                execute_gold_survivor_write(conn, r1, r2, 'AUTO_MERGE', score, 'AUTOMATED_PROBABILISTIC_MATCH')
                processed_ids.update([r1['internal_id'], r2['internal_id']])
            elif MANUAL_REVIEW_THRESHOLD <= score < AUTO_MERGE_THRESHOLD:
                cursor.execute("INSERT INTO match_remediation_log (source_record_id_1, source_record_id_2, rule_name, rule_type, match_score, review_status, assigned_steward) VALUES (?, ?, 'FUZZY_CLINICAL_DEMOGRAPHICS', 'FUZZY', ?, 'PENDING', 'UNASSIGNED')", (r1['internal_id'], r2['internal_id'], score))
                conn.commit()
                processed_ids.update([r1['internal_id'], r2['internal_id']])
    conn.close()

def execute_gold_survivor_write(conn, r1, r2, match_type, score, rule_name):
    final_fname = r1['first_name'] if len(str(r1['first_name'])) >= len(str(r2['first_name'])) else r2['first_name']
    final_lname = r1['last_name'] if len(str(r1['last_name'])) >= len(str(r2['last_name'])) else r2['last_name']
    
    master_id = f"GOLD_VAL_{uuid.uuid4().hex[:8].upper()}"
    cursor = conn.cursor()
    cursor.execute("INSERT INTO gold_customer_master VALUES (?, ?, ?, NULL, ?, ?, ?)", (master_id, f"{final_fname} {final_lname}", r1['ssn'], r1['dob'], r1['gender'], str([r1['internal_id'], r2['internal_id']])))
    cursor.execute("INSERT INTO gold_customer_xref VALUES (NULL, ?, ?, ?, ?, ?, ?)", (master_id, r1['source_system'], r1['internal_id'], rule_name, match_type, score))
    cursor.execute("INSERT INTO gold_customer_xref VALUES (NULL, ?, ?, ?, ?, ?, ?)", (master_id, r2['source_system'], r2['internal_id'], rule_name, match_type, score))
    conn.commit()

def step_4_asynchronous_manual_review_pipeline():
    """Scans for user-approved tasks and resolves them into the Gold Target Layer."""
    conn = get_db_connection()
    cursor = conn.cursor()
    df_review = pd.read_sql("SELECT * FROM match_remediation_log WHERE review_status = 'APPROVED_MERGE'", conn)
    
    for _, task in df_review.iterrows():
        r1 = pd.read_sql(f"SELECT * FROM silver_customers WHERE internal_id='{task['source_record_id_1']}'", conn).to_dict('records')[0]
        r2 = pd.read_sql(f"SELECT * FROM silver_customers WHERE internal_id='{task['source_record_id_2']}'", conn).to_dict('records')[0]
        
        execute_gold_survivor_write(conn, r1, r2, 'FUZZY_MANUAL', task['match_score'], task['rule_name'])
        cursor.execute("UPDATE match_remediation_log SET review_status = 'PROCESSED' WHERE remediation_id = ?", (int(task['remediation_id']),))
    conn.commit()
    conn.close()

# ============================================================================
# STREAMLIT USER INTERFACE VIEW
# ============================================================================
st.set_page_config(page_title="Medical Master Data Steward Portal", layout="wide")
st.title("🏥 Medical Master Data Steward Portal")
st.subheader("Dual-Threshold Match Remediation Workdesk")

# Sidebar utilities
with st.sidebar:
    st.header("Pipeline Controls")
    if st.button("Reset & Reload Source Data Engine"):
        initialize_and_run_initial_pipeline()
        st.success("Database Reset and Match Engine re-run completely!")
    st.info("Fuzzy Score Bounds:\n* Auto-Merge: ≥ 0.85\n* Review Queue: 0.70 to 0.84")

conn = get_db_connection()

# Tab Layout Split
tab1, tab2, tab3, tab4 = st.tabs(["📥 Pending Review Queue", "🏆 Golden Master Records", "🗺️ Lineage XREF Table", "🚫 Rejected Records"])

with tab1:
    # 1. Query pending exceptions from the remediation log
    df_pending = pd.read_sql("SELECT * FROM match_remediation_log WHERE review_status = 'PENDING'", conn)
    
    if df_pending.empty:
        st.success("🎉 Excellent work! The remediation queue is currently empty.")
    else:
        st.warning(f"⚠️ Attention Required: There are {len(df_pending)} matching tasks awaiting clinical verification.")
        
        # 2. Loop through each pending review task
        for idx, row in df_pending.iterrows():
            rem_id = row['remediation_id']
            id1 = row['source_record_id_1']
            id2 = row['source_record_id_2']
            score = row['match_score']
            
            # Fetch full silver profiles for structural side-by-side comparison
            p1_list = pd.read_sql(f"SELECT * FROM silver_customers WHERE internal_id='{id1}'", conn).to_dict('records')
            p2_list = pd.read_sql(f"SELECT * FROM silver_customers WHERE internal_id='{id2}'", conn).to_dict('records')
            
            # Ensure records exist before trying to render them to prevent crashes
            if p1_list and p2_list:
                p1 = p1_list[0]  # Safely extract flat dictionary out of the returned list
                p2 = p2_list[0]  # Safely extract flat dictionary out of the returned list
                
                # Render an isolated UI card for the current matching task
                with st.container(border=True):
                    col_header, col_score = st.columns([3, 1])
                    col_header.markdown(f"### 📋 Match Review Task #{rem_id}")
                    col_score.metric(label="Fuzzy Match Confidence", value=f"{score * 100:.1f}%")
                    st.write("Review the patient profile demographic data below to determine if these entries represent the same individual.")
                    
                    # Create two side-by-side columns to compare profiles visually
                    col1, col2 = st.columns(2)
                    
                    with col1:
                        st.info(f"**Patient Record A (Source: {p1['source_system']})**")
                        # Hide the internal pipeline flags for a cleaner UI layout
                        clean_p1 = {k: v for k, v in p1.items() if k != 'dq_passed'}
                        st.json(clean_p1)
                        
                    with col2:
                        st.success(f"**Patient Record B (Source: {p2['source_system']})**")
                        clean_p2 = {k: v for k, v in p2.items() if k != 'dq_passed'}
                        st.json(clean_p2)
                    
                    # Action buttons to process the matching task
                    btn_approve, btn_reject, _ = st.columns([1, 1, 2])
                    
                    # Action A: Approve and push immediately to Golden Master table
                    if btn_approve.button("✅ Approve Merge", key=f"app_{rem_id}", type="primary"):
                        cursor = conn.cursor()
                        # Update task log status to allow step 4 to catch it
                        cursor.execute("""
                            UPDATE match_remediation_log 
                            SET review_status = 'APPROVED_MERGE', assigned_steward = 'DATA_STEWARD_UI' 
                            WHERE remediation_id = ?
                        """, (rem_id,))
                        conn.commit()
                        
                        # Trigger Step 4 Asynchronous Engine to execute survivorship and write to Gold Layer
                        step_4_asynchronous_manual_review_pipeline()
                        
                        st.success(f"Task #{rem_id} successfully merged into Gold Layer!")
                        st.rerun() # Refresh layout to remove processed task
                        
                    # Action B: Reject and isolate records permanently
                    if btn_reject.button("❌ Reject / Keep Separate", key=f"rej_{rem_id}"):
                        cursor = conn.cursor()
                        cursor.execute("""
                            UPDATE match_remediation_log 
                            SET review_status = 'REJECTED_SPLIT', assigned_steward = 'DATA_STEWARD_UI' 
                            WHERE remediation_id = ?
                        """, (rem_id,))
                        conn.commit()
                        
                        st.error(f"Task #{rem_id} split. Profiles marked as separate individuals.")
                        st.rerun() # Refresh layout to remove processed task


# write code to display the golden record in tab2.
with tab2:
    st.markdown("### 🏆 Production Golden Master Records (Gold Layer)")
    st.markdown("This represents the single source of truth for patients across all integrated systems.")
    
    # 1. Fetch live consolidated records from the Gold table
    df_gold = pd.read_sql("SELECT * FROM gold_customer_master", conn)
    
    if df_gold.empty:
        st.info("No master records generated yet. Run the pipeline engine or approve pending tasks.")
    else:
        # 2. Clean up column headers for a professional dashboard look
        df_gold_display = df_gold.rename(columns={
            'master_customer_id': 'Golden Master ID',
            'consolidated_name': 'Patient Full Name',
            'consolidated_ssn': 'Consolidated SSN',
            'consolidated_email': 'Consolidated Email',
            'consolidated_dob': 'Date of Birth',
            'consolidated_gender': 'Gender',
            'merged_records': 'Contributing Source IDs'
        })
        
        # 3. Render the interactive, searchable, and sortable data table
        st.dataframe(
            df_gold_display, 
            use_container_width=True, 
            hide_index=True
        )
        
        # 4. Add a quick metrics counter below the table for operational overview
        st.metric(label="Total Unique Unified Patients", value=len(df_gold))


with tab3:
    st.markdown("### 🗺️ Source Mapping Identity Boundary Logs (XREF Map)")
    st.markdown("This cross-reference matrix provides a complete audit trail, linking master profiles back to their original source systems.")
    
    # 1. Run a SQL Join to pull the lineage data alongside the patient names
    query_xref = """
        SELECT 
            x.xref_id,
            x.master_customer_id,
            m.consolidated_name,
            x.source_system,
            x.source_record_id,
            x.match_rule_applied,
            x.match_type_applied,
            x.score_applied
        FROM gold_customer_xref x
        JOIN gold_customer_master m ON x.master_customer_id = m.master_customer_id
    """
    df_xref = pd.read_sql(query_xref, conn)
    
    if df_xref.empty:
        st.info("No cross-reference maps generated yet. Merged records will appear here automatically.")
    else:
        # 2. Clean up table headers for a professional data steward layout
        df_xref_display = df_xref.rename(columns={
            'xref_id': 'XREF ID',
            'master_customer_id': 'Golden Master ID',
            'consolidated_name': 'Patient Master Name',
            'source_system': 'Origin System',
            'source_record_id': 'Original Source ID',
            'match_rule_applied': 'Match Rule Trigger',
            'match_type_applied': 'Resolution Type',
            'score_applied': 'Final Match Score'
        })
        
        # 3. Format the score column visually into a clean percentage layout
        df_xref_display['Final Match Score'] = df_xref_display['Final Match Score'].apply(lambda x: f"{x * 100:.1f}%")
        
        # 4. Render the interactive data table
        st.dataframe(
            df_xref_display, 
            use_container_width=True, 
            hide_index=True
        )
        
        # 5. Provide a quick filtering utility for audit purposes
        st.markdown("#### 🔍 Filter Lineage by Resolution Path")
        filter_col1, filter_col2 = st.columns(2)
        
        total_auto = len(df_xref[df_xref['match_type_applied'] == 'AUTO_MERGE'])
        total_manual = len(df_xref[df_xref['match_type_applied'] == 'FUZZY_MANUAL'])
        
        filter_col1.metric(label="Automated Merges Maintained", value=total_auto)
        filter_col2.metric(label="Human Steward Overrides Logged", value=total_manual)

with tab4:
    st.markdown("### 🚫 Rejected / Failed Data Quality Records")
    st.markdown("Records that failed initial data quality checks and were not promoted to Silver.")
    df_rejected = pd.read_sql("SELECT * FROM rejected_records", conn)
    if df_rejected.empty:
        st.info("No rejected records found. All seeded records passed DQ or were processed.")
    else:
        st.dataframe(
            df_rejected.rename(columns={
                'internal_id': 'Source ID',
                'first_name': 'First Name',
                'last_name': 'Last Name',
                'ssn': 'Cleaned SSN',
                'dob': 'Date of Birth',
                'gender': 'Gender',
                'source_system': 'Source System',
                'dq_passed': 'DQ Passed'
            }),
            use_container_width=True,
            hide_index=True
        )


