import math
import pandas as pd
from sqlalchemy.orm import Session

from .db import SessionLocal, engine, Base
from . import models

from .clean import clean_transactions
from .anomaly import flag_anomalies
from .llm import apply_classification
from .summary import generate_narrative_summary, compute_stats


def process_csv(filepath: str, filename: str, job_id: int = None) -> int:
    """
    Run the full pipeline (a-e) on a CSV file and persist results
    to the database. Returns the job_id.

    If job_id is provided the Job row already exists (created by the API
    before enqueueing); otherwise a new row is created here (legacy / direct use).
    """
    db: Session = SessionLocal()

    raw_df = pd.read_csv(filepath)
    row_count_raw = len(raw_df)

    if job_id is None:
        job = models.Job(
            filename=filename,
            status="processing",
            row_count_raw=row_count_raw,
        )
        db.add(job)
        db.commit()
        db.refresh(job)
    else:
        job = db.get(models.Job, job_id)
        job.status = "processing"
        job.row_count_raw = row_count_raw
        db.commit()

    try:
        # a) clean, b) anomaly detect, c) LLM classify
        df = clean_transactions(raw_df)
        df = flag_anomalies(df)
        df = apply_classification(df)

        # d) LLM narrative summary
        summary_dict = generate_narrative_summary(df)

        # persist each cleaned transaction row
        for _, row in df.iterrows():
            anomaly_reason = row["anomaly_reason"]
            if anomaly_reason is None or (
                isinstance(anomaly_reason, float) and math.isnan(anomaly_reason)
            ):
                anomaly_reason = None

            txn = models.Transaction(
                job_id=job.id,
                txn_id=row["txn_id"],
                date=row["date"],
                merchant=row["merchant"],
                amount=row["amount"],
                currency=row["currency"],
                status=row["status"],
                category=row["category"],
                account_id=row["account_id"],
                is_anomaly=bool(row["is_anomaly"]),
                anomaly_reason=anomaly_reason,
                llm_failed=bool(row["llm_failed"]),
            )
            db.add(txn)

        # persist the summary
        job_summary = models.JobSummary(
            job_id=job.id,
            total_spend_inr=summary_dict["total_spend_by_currency"].get("INR", 0),
            total_spend_usd=summary_dict["total_spend_by_currency"].get("USD", 0),
            top_merchants=summary_dict["top_3_merchants"],
            anomaly_count=summary_dict["anomaly_count"],
            narrative=summary_dict["narrative"],
            risk_level=summary_dict["risk_level"],
        )
        db.add(job_summary)

        # mark job completed
        job.status = "completed"
        job.row_count_clean = len(df)
        db.commit()
        job_id = job.id  # grab it while the session is still open

    except Exception as e:
        job.status = "failed"
        job.error_message = str(e)
        db.commit()
        job_id = job.id
        db.close()
        raise

    db.close()
    return job_id


if __name__ == "__main__":
    job_id = process_csv("transactions.csv", "transactions.csv")
    print(f"\nJob {job_id} completed and saved to database.")