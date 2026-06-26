import shutil
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Depends, FastAPI, File, HTTPException, UploadFile
from sqlalchemy.orm import Session

from .db import Base, SessionLocal, engine
from . import models
from .tasks import run_pipeline

UPLOAD_DIR = Path("uploaded_files")


@asynccontextmanager
async def lifespan(app: FastAPI):
    UPLOAD_DIR.mkdir(exist_ok=True)
    Base.metadata.create_all(bind=engine)
    yield


app = FastAPI(title="Transaction Processing Pipeline", lifespan=lifespan)


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


@app.get("/jobs")
def list_jobs(status: str | None = None, db: Session = Depends(get_db)):
    query = db.query(models.Job)
    if status is not None:
        query = query.filter(models.Job.status == status)
    jobs = query.all()
    return [
        {
            "id": job.id,
            "filename": job.filename,
            "status": job.status,
            "row_count_raw": job.row_count_raw,
            "row_count_clean": job.row_count_clean,
            "created_at": job.created_at,
        }
        for job in jobs
    ]


@app.post("/jobs/upload")
def upload_csv(file: UploadFile = File(...), db: Session = Depends(get_db)):
    if not file.filename.endswith(".csv"):
        raise HTTPException(status_code=400, detail="Only .csv files are accepted")

    # Create the Job row immediately so we can return job_id right away.
    job = models.Job(filename=file.filename, status="queued")
    db.add(job)
    db.commit()
    db.refresh(job)

    save_path = UPLOAD_DIR / file.filename
    with save_path.open("wb") as buffer:
        shutil.copyfileobj(file.file, buffer)

    run_pipeline.delay(str(save_path), file.filename, job.id)

    return {"job_id": job.id}


@app.get("/jobs/{job_id}/status")
def job_status(job_id: int, db: Session = Depends(get_db)):
    job = db.get(models.Job, job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Job not found")
    response = {
        "job_id": job.id,
        "status": job.status,
        "row_count_raw": job.row_count_raw,
        "row_count_clean": job.row_count_clean,
        "error_message": job.error_message,
        "created_at": job.created_at,
    }
    if job.status == "completed":
        s = db.query(models.JobSummary).filter(models.JobSummary.job_id == job_id).first()
        if s:
            response["summary"] = {
                "total_spend_inr": s.total_spend_inr,
                "total_spend_usd": s.total_spend_usd,
                "anomaly_count": s.anomaly_count,
                "risk_level": s.risk_level,
            }
    return response


@app.get("/jobs/{job_id}/results")
def job_results(job_id: int, db: Session = Depends(get_db)):
    job = db.get(models.Job, job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Job not found")
    if job.status != "completed":
        raise HTTPException(
            status_code=400,
            detail=f"Job is not completed yet (status: {job.status})",
        )

    summary = (
        db.query(models.JobSummary).filter(models.JobSummary.job_id == job_id).first()
    )
    transactions = (
        db.query(models.Transaction).filter(models.Transaction.job_id == job_id).all()
    )

    category_breakdown: dict[str, float] = {}
    for t in transactions:
        if t.category:
            category_breakdown[t.category] = category_breakdown.get(t.category, 0.0) + (t.amount or 0.0)

    return {
        "job_id": job_id,
        "category_breakdown": category_breakdown,
        "summary": {
            "total_spend_inr": summary.total_spend_inr if summary else None,
            "total_spend_usd": summary.total_spend_usd if summary else None,
            "top_merchants": summary.top_merchants if summary else None,
            "anomaly_count": summary.anomaly_count if summary else None,
            "narrative": summary.narrative if summary else None,
            "risk_level": summary.risk_level if summary else None,
        },
        "transactions": [
            {
                "txn_id": t.txn_id,
                "date": t.date,
                "merchant": t.merchant,
                "amount": t.amount,
                "currency": t.currency,
                "status": t.status,
                "category": t.category,
                "account_id": t.account_id,
                "is_anomaly": t.is_anomaly,
                "anomaly_reason": t.anomaly_reason,
                "llm_failed": t.llm_failed,
            }
            for t in transactions
        ],
    }
