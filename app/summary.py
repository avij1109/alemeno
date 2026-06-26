import json
import pandas as pd
from .llm import get_client
from .retry import call_with_retry


def compute_stats(df: pd.DataFrame) -> dict:
    """
    Compute the hard numbers ourselves in Python - these are facts,
    not something the LLM should guess. The LLM only writes the
    narrative sentence and risk_level, using these real numbers.
    """
    total_by_currency = df.groupby("currency")["amount"].sum().to_dict()

    top_merchants = (
        df.groupby("merchant")["amount"]
        .sum()
        .sort_values(ascending=False)
        .head(3)
        .to_dict()
    )

    anomaly_count = int(df["is_anomaly"].sum())

    return {
        "total_spend_by_currency": total_by_currency,
        "top_3_merchants": top_merchants,
        "anomaly_count": anomaly_count,
    }


def generate_narrative_summary(df: pd.DataFrame) -> dict:
    """
    Make ONE LLM call (with retry). Pass it the real computed stats,
    ask it only to write a short narrative and assess risk_level.
    Returns the full structured summary dict. If all retries fail,
    returns the stats with llm_failed=True and no narrative, per spec
    (don't crash the whole job).
    """
    stats = compute_stats(df)

    prompt = f"""You are summarising financial transaction data for a report.

Here are the real computed statistics:
- Total spend by currency: {stats['total_spend_by_currency']}
- Top 3 merchants by spend: {stats['top_3_merchants']}
- Number of anomalies detected: {stats['anomaly_count']}
- Total transactions: {len(df)}

Based ONLY on these numbers, return a JSON object with exactly these fields:
{{
  "narrative": "a 2-3 sentence plain-English summary of the spending pattern",
  "risk_level": "low" or "medium" or "high"
}}

Use anomaly_count relative to total transactions to judge risk_level
(e.g. very few anomalies relative to total = low risk, a high proportion = high risk).
Return ONLY the raw JSON object, no markdown, no explanation."""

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

    llm_part, error = call_with_retry(make_call)

    if error:
        print(f"Narrative summary failed after retries: {error}")
        return {
            **stats,
            "narrative": None,
            "risk_level": None,
            "llm_failed": True,
        }

    return {
        **stats,
        "narrative": llm_part["narrative"],
        "risk_level": llm_part["risk_level"],
        "llm_failed": False,
    }


if __name__ == "__main__":
    from clean import clean_transactions
    from anomaly import flag_anomalies
    from llm import apply_classification

    df = pd.read_csv("transactions.csv")
    df = clean_transactions(df)
    df = flag_anomalies(df)
    df = apply_classification(df)

    summary = generate_narrative_summary(df)
    print(json.dumps(summary, indent=2))