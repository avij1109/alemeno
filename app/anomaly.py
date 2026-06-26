import pandas as pd

DOMESTIC_ONLY_MERCHANTS = ["Swiggy", "Ola", "IRCTC"]


def flag_statistical_outliers(df: pd.DataFrame) -> pd.DataFrame:
    """
    Flag a transaction if its amount exceeds 3x the median amount
    for that account. Median (not mean) is used because mean would
    itself be skewed by the very outliers we're trying to catch.
    """
    medians = df.groupby("account_id")["amount"].median()
    df["account_median"] = df["account_id"].map(medians)
    df["is_outlier"] = df["amount"] > 3 * df["account_median"]
    return df


def flag_currency_mismatch(df: pd.DataFrame) -> pd.DataFrame:
    """
    Flag a transaction if currency is USD but the merchant is
    domestic-only (Swiggy, Ola, IRCTC) - these merchants would
    never legitimately charge in USD.
    """
    df["is_currency_mismatch"] = (
        (df["currency"] == "USD") & (df["merchant"].isin(DOMESTIC_ONLY_MERCHANTS))
    )
    return df


def flag_anomalies(df: pd.DataFrame) -> pd.DataFrame:
    """
    Run both anomaly rules and combine into a single is_anomaly flag
    plus a human-readable anomaly_reason.
    """
    df = flag_statistical_outliers(df)
    df = flag_currency_mismatch(df)

    df["is_anomaly"] = df["is_outlier"] | df["is_currency_mismatch"]

    def build_reason(row):
        reasons = []
        if row["is_outlier"]:
            reasons.append("amount > 3x account median")
        if row["is_currency_mismatch"]:
            reasons.append("USD currency on domestic-only merchant")
        return "; ".join(reasons) if reasons else None

    df["anomaly_reason"] = df.apply(build_reason, axis=1)
    return df


if __name__ == "__main__":
    from clean import clean_transactions

    df = pd.read_csv("transactions.csv")
    df = clean_transactions(df)
    df = flag_anomalies(df)

    print("Total anomalies flagged:", df["is_anomaly"].sum())
    print("\nFlagged rows:")
    print(df[df["is_anomaly"]][["txn_id", "merchant", "amount", "account_id", "currency", "anomaly_reason"]])