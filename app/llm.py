import os
import json
from dotenv import load_dotenv
from groq import Groq
from .retry import call_with_retry

load_dotenv()

VALID_CATEGORIES = [
    "Food", "Shopping", "Travel", "Transport",
    "Utilities", "Cash Withdrawal", "Entertainment", "Other"
]

_client = None

def get_client():
    """Lazily create the Gemini client so importing this file doesn't require a key."""
    global _client
    if _client is None:
        api_key = os.environ.get("GROQ_API_KEY")
        _client = Groq(api_key=api_key)
    return _client


def classify_transactions(rows: list[dict]):
    """
    rows: list of dicts, each with at least 'txn_id' and 'merchant'.
    Returns: dict mapping txn_id -> category string, or None if the
    LLM call failed after all retries (caller should mark llm_failed).
    Makes exactly ONE LLM call for the whole batch.
    """
    if not rows:
        return {}

    txn_list_text = "\n".join(
        f"- txn_id: {r['txn_id']}, merchant: {r['merchant']}, amount: {r['amount']}, notes: {r.get('notes', '')}"
        for r in rows
    )

    prompt = f"""You are classifying financial transactions into categories.

Valid categories (use EXACTLY one of these per transaction): {', '.join(VALID_CATEGORIES)}

Transactions to classify:
{txn_list_text}

Return ONLY a JSON object mapping each txn_id to one category, like this:
{{"TXN1001": "Food", "TXN1002": "Shopping"}}

No explanation, no markdown formatting, just the raw JSON object."""

    def make_call():
        response = get_client().chat.completions.create(
            model="openai/gpt-oss-120b",
            messages=[{"role": "user", "content": prompt}]
        )
        text = response.choices[0].message.content.strip()
        if text.startswith("```"):
            text = text.strip("`")
            text = text.replace("json", "", 1).strip()
        return json.loads(text)

    result, error = call_with_retry(make_call)

    if error:
        print(f"Classification failed after retries: {error}")
        return None

    return result


def apply_classification(df):
    """
    Find rows where category == 'Uncategorised', batch them into
    one LLM call, and overwrite their category with the LLM's answer.
    Rows that already have a real category are left untouched.
    If the LLM call fails after all retries, leave those rows as
    Uncategorised and mark them llm_failed, per spec (don't crash the job).
    """
    to_classify = df[df["category"] == "Uncategorised"]

    if to_classify.empty:
        print("No rows need classification.")
        df["llm_failed"] = False
        return df

    rows_as_dicts = to_classify.to_dict(orient="records")
    category_map = classify_transactions(rows_as_dicts)

    if category_map is None:
        print("LLM classification batch failed - leaving rows as Uncategorised.")
        df["llm_failed"] = df["category"] == "Uncategorised"
        return df

    df["llm_failed"] = False

    def update_category(row):
        if row["category"] == "Uncategorised" and row["txn_id"] in category_map:
            return category_map[row["txn_id"]]
        return row["category"]

    df["category"] = df.apply(update_category, axis=1)
    return df


if __name__ == "__main__":
    import pandas as pd
    from clean import clean_transactions
    from anomaly import flag_anomalies

    df = pd.read_csv("transactions.csv")
    df = clean_transactions(df)
    df = flag_anomalies(df)

    print("Before classification:")
    print(df["category"].value_counts())

    df = apply_classification(df)

    print("\nAfter classification:")
    print(df["category"].value_counts())
    print("\nAny llm_failed rows?", df["llm_failed"].sum())