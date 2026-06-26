from .celery_app import celery_app
from .pipeline import process_csv


@celery_app.task(name="app.tasks.run_pipeline")
def run_pipeline(filepath: str, filename: str, job_id: int):
    process_csv(filepath, filename, job_id=job_id)
