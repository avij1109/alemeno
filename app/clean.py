import pandas as pd
import uuid
def clean_dates(df: pd.DataFrame) -> pd.DataFrame:
    """
    Normalise the 'date' column to ISO 8601 (YYYY-MM-DD).
    Handles three formats seen in the raw data:
      - DD-MM-YYYY   e.g. 04-09-2024
      - YYYY/MM/DD   e.g. 2024/02/05
      - YYYY-MM-DD   already ISO, left as-is
    """
    def parse_one(raw: str) -> str:
        raw = raw.strip()
        if "/" in raw:
            # YYYY/MM/DD
            return pd.to_datetime(raw, format="%Y/%m/%d").strftime("%Y-%m-%d")
        elif raw.count("-") == 2 and len(raw.split("-")[0]) == 4:
            # already YYYY-MM-DD
            return raw
        else:
            # DD-MM-YYYY
            return pd.to_datetime(raw, format="%d-%m-%Y").strftime("%Y-%m-%d")

    df["date"] = df["date"].apply(parse_one)
    return df
def clean_amount(df: pd.DataFrame) -> pd.DataFrame:
    """
    Convert 'amount' to a proper float.
    Strips a leading '$' if present; otherwise just converts to float.
    """
    def parse_one(raw: str) -> float:
        raw = raw.strip().replace("$", "")
        return float(raw)

    df["amount"] = df["amount"].apply(parse_one)
    return df
def clean_currency(df: pd.DataFrame) -> pd.DataFrame:
    """
    Normalise currency casing: 'inr' -> 'INR', 'usd' -> 'USD', etc.
    """
    df["currency"] = df["currency"].str.strip().str.upper()
    return df


def clean_status(df: pd.DataFrame) -> pd.DataFrame:
    """
    Normalise status casing: 'success' -> 'SUCCESS', 'failed' -> 'FAILED', etc.
    """
    df["status"] = df["status"].str.strip().str.upper()
    return df
def clean_category(df: pd.DataFrame) -> pd.DataFrame:
    """
    Fill missing categories with 'Uncategorised'.
    This is a placeholder - the LLM classification step (later) will
    overwrite 'Uncategorised' rows with a real category.
    """
    df["category"] = df["category"].fillna("Uncategorised")
    return df
def clean_txn_id(df: pd.DataFrame) -> pd.DataFrame:
    """
    Generate a placeholder txn_id for rows where it's missing.
    Format: GEN-xxxxxxxx (random hex), so it's visually distinct
    from real IDs like TXN1054 and won't collide with them.
    """
    def fill_if_missing(val):
        if pd.isna(val):
            return f"GEN-{uuid.uuid4().hex[:8]}"
        return val

    df["txn_id"] = df["txn_id"].apply(fill_if_missing)
    return df
def remove_duplicates(df: pd.DataFrame) -> pd.DataFrame:
    """
    Remove exact duplicate rows (every column matches).
    Does NOT dedupe on txn_id alone, since two different
    transactions could coincidentally share an id.
    """
    before = len(df)
    df = df.drop_duplicates()
    after = len(df)
    print(f"Removed {before - after} duplicate rows ({before} -> {after})")
    return df
def clean_transactions(df: pd.DataFrame) -> pd.DataFrame:
    """Run the full cleaning pipeline in the correct order."""
    df = clean_dates(df)
    df = clean_amount(df)
    df = clean_currency(df)
    df = clean_status(df)
    df = clean_category(df)
    df = clean_txn_id(df)
    df = remove_duplicates(df)
    return df

if __name__ == "__main__":
    df = pd.read_csv("transactions.csv")
    df = clean_transactions(df)
    print("Final cleaned shape:", df.shape)
    print(df)