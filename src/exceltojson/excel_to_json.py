
import json
from pathlib import Path
from typing import Optional
import numpy as np
import pandas as pd

def normalize_for_json(value):
    """Convert pandas and numpy values into plain Python values that JSON can handle."""
    if value is None:
        return None

    if isinstance(value, (str, int, float, bool)):
        return value

    if isinstance(value, (np.integer, np.floating, np.bool_)):
        return value.item()

    if isinstance(value, pd.Timestamp):
        return value.to_pydatetime().isoformat()

    if isinstance(value, pd.Timedelta):
        return str(value)

    if isinstance(value, dict):
        return {str(key): normalize_for_json(item) for key, item in value.items()}

    if isinstance(value, (list, tuple)):
        return [normalize_for_json(item) for item in value]

    if hasattr(value, "tolist"):
        try:
            return normalize_for_json(value.tolist())
        except Exception:
            pass

    if hasattr(value, "to_pydatetime"):
        try:
            return normalize_for_json(value.to_pydatetime())
        except Exception:
            pass

    if pd.isna(value):
        return None

    return str(value)

def get_data_dir() -> Path:
    """Return the workspace data directory."""
    return Path(__file__).resolve().parents[2] / "data"

def find_excel_file(data_dir: Optional[Path] = None) -> Optional[Path]:
    """Locate the first Excel or CSV file in the data folder."""
    data_dir = data_dir or get_data_dir()
    for pattern in ("*.xlsx", "*.xls", "*.csv"):
        matches = sorted(data_dir.glob(pattern))
        if matches:
            return matches[0]
    return None

def find_header_row(df: pd.DataFrame) -> int:
    """Find the row that looks like the actual header row in the sheet."""
    for index, row in df.iterrows():
        values = [str(value).strip().upper() for value in row.tolist() if pd.notna(value)]
        if any(token in values for token in ["PATIENT_ID", "ENCOUNTER_ID", "CUSTOMER_ID", "ID", "NAME", "FIRST_NAME", "LAST_NAME"]):
            return index
    return df.index[0]

def normalize_headers(headers: list[str]) -> list[str]:
    """Clean and make header names safe and unique."""
    normalized = []
    seen = {}

    for header in headers:
        cleaned = str(header).strip().upper().replace(" ", "_")
        if cleaned in seen:
            seen[cleaned] += 1
            normalized.append(f"{cleaned}_{seen[cleaned]}")
        else:
            seen[cleaned] = 0
            normalized.append(cleaned)

    return normalized

def clean_data_rows(df: pd.DataFrame) -> pd.DataFrame:
    """Remove blank rows, footer-like rows, and clean string values."""
    if df.empty:
        return df

    first_column = df.columns[0]
    df = df[~df[first_column].astype(str).str.upper().isin({"TOTAL", "NOTICE", "FOOTNOTE", "CONFIDENTIAL", first_column})]
    df = df.dropna(subset=[first_column])

    for column in df.columns:
        df[column] = df[column].apply(lambda value: value.strip() if isinstance(value, str) else value)

    return df

def clean_and_parse_excel_sheet(df_raw: pd.DataFrame) -> list[dict]:
    """Convert a worksheet into a list of JSON-friendly dictionaries."""
    df_clean = df_raw.copy().dropna(how="all").dropna(axis=1, how="all")
    if df_clean.empty:
        return []

    header_row_index = find_header_row(df_clean)
    headers = normalize_headers(df_clean.iloc[header_row_index].tolist())

    data_rows = df_clean.iloc[header_row_index + 1 :].copy()
    data_rows.columns = headers
    data_rows = clean_data_rows(data_rows)

    final_frame = data_rows.replace({np.nan: None, "NAT": None, "NONE": None, "NAN": None})
    return final_frame.to_dict(orient="records")

def convert_excel_to_json(excel_path: Optional[Path] = None, output_dir: Optional[Path] = None) -> Path:
    """Read an Excel or CSV file from the data folder and write a JSON file next to it."""
    input_path = Path(excel_path) if excel_path else find_excel_file()
    if input_path is None:
        raise FileNotFoundError("No Excel or CSV file found in the /data folder.")

    input_path = input_path.resolve()
    output_dir = Path(output_dir) if output_dir else input_path.parent
    output_dir.mkdir(parents=True, exist_ok=True)

    if input_path.suffix.lower() in {".xlsx", ".xls"}:
        workbook_sheets = {}
        excel_file = pd.ExcelFile(input_path)
        for sheet_name in excel_file.sheet_names:
            sheet_frame = pd.read_excel(input_path, sheet_name=sheet_name, header=None)
            workbook_sheets[sheet_name] = clean_and_parse_excel_sheet(sheet_frame)
    else:
        csv_frame = pd.read_csv(input_path)
        workbook_sheets = {input_path.stem: clean_and_parse_excel_sheet(csv_frame)}

    output_path = output_dir / f"{input_path.stem}.json"
    serializable_payload = normalize_for_json(workbook_sheets)
    output_path.write_text(json.dumps(serializable_payload, indent=2, ensure_ascii=False), encoding="utf-8")
    return output_path

if __name__ == "__main__":
    output_file = convert_excel_to_json()
    print(f"Saved JSON file to: {output_file}")