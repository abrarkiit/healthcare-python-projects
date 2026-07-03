import pandas as pd
import numpy as np


def _clean_header_value(value) -> str:
    if pd.isna(value):
        return ""
    return str(value).strip().upper().replace(" ", "_")


def clean_and_parse_excel_sheet(df_raw: pd.DataFrame) -> list:
    """
    Cleans raw Excel structures by stripping metadata notes, matching true headers,
    and removing mid-page labels or blank blocks dynamically.
    """
    df_clean = df_raw.copy()
    df_clean = df_clean.dropna(how='all').dropna(axis=1, how='all')

    if df_clean.empty:
        return []

    # 1. Find the real header row by looking for common identifier-like values
    header_row_index = None
    for idx, row in df_clean.iterrows():
        header_values = [str(v).strip().upper() for v in row.tolist() if pd.notna(v)]
        if any(token in header_values for token in ['PATIENT_ID', 'ENCOUNTER_ID', 'CUSTOMER_ID', 'ID', 'NAME']):
            header_row_index = idx
            break

    if header_row_index is None:
        header_row_index = df_clean.index[0]

    # 2. Capture headers and the rows below them
    raw_headers = df_clean.iloc[header_row_index].tolist()
    headers = [_clean_header_value(h) for h in raw_headers]

    df_data_rows = df_clean.iloc[header_row_index + 1 :].copy()
    df_data_rows.columns = headers

    # 3. Make sure headers are unique
    seen = {}
    unique_columns = []
    for col in headers:
        if col in seen:
            seen[col] += 1
            unique_columns.append(f"{col}_{seen[col]}")
        else:
            seen[col] = 0
            unique_columns.append(col)
    df_data_rows.columns = unique_columns

    # 4. Drop rows that are blank or look like repeated headers/footers
    first_col_name = unique_columns[0]
    if first_col_name in df_data_rows.columns:
        df_data_rows = df_data_rows[~df_data_rows[first_col_name].astype(str).str.upper().isin({first_col_name, 'TOTAL', 'NOTICE', 'FOOTNOTE', 'CONFIDENTIAL'})]
        df_data_rows = df_data_rows.dropna(subset=[first_col_name])

    # 5. Clean values
    for col in df_data_rows.columns:
        df_data_rows[col] = df_data_rows[col].apply(lambda value: value.strip() if isinstance(value, str) else value)

    df_final = df_data_rows.replace({np.nan: None, 'NAT': None, 'NONE': None, 'NAN': None})
    df_final = df_final.applymap(lambda value: value.to_pydatetime().isoformat() if isinstance(value, pd.Timestamp) else value)

    return df_final.to_dict(orient='records')
