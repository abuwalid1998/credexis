"""Background job execution: Celery in production, thread/sync for dev & tests."""
from __future__ import annotations

import logging
import threading

from celery import Celery

from app.core.config import settings
from app.core.database import SessionLocal

log = logging.getLogger(__name__)

celery_app = Celery("credexis", broker=settings.redis_url, backend=settings.redis_url)
celery_app.conf.update(task_acks_late=True, worker_prefetch_multiplier=1, task_serializer="json",
                       accept_content=["json"], result_expires=3600, task_default_queue="credexis",
                       broker_connection_retry_on_startup=True)


def _job(name: str, *args):
    from app.ai import agents, rag
    from app.services import workflow

    db = SessionLocal()
    try:
        if name == "credit_overview":
            app_id = args[0]
            try:
                agents.run_credit_overview(db, app_id)
            finally:
                workflow.after_intake(db, app_id)
        elif name == "credit_overview_only":
            agents.run_credit_overview(db, args[0])
        elif name == "contracts":
            agents.run_contract_generation(db, args[0])
        elif name == "qc_precheck":
            agents.run_qc_precheck(db, args[0])
        elif name == "index_document":
            rag.index_document(db, args[0])
        elif name == "loan_performance":
            from app.services.reports import refresh_performance

            refresh_performance(db)
        else:
            raise ValueError(f"Unknown job {name}")
    except Exception:  # noqa: BLE001
        log.exception("Background job %s%s failed", name, args)
        db.rollback()
    finally:
        db.close()


@celery_app.task(name="credexis.run_job", bind=True, max_retries=2, default_retry_delay=30)
def run_job(self, name: str, *args):
    _job(name, *args)


def dispatch(name: str, *args) -> None:
    mode = settings.task_mode
    if mode == "celery":
        run_job.delay(name, *args)
    elif mode == "sync":
        _job(name, *args)
    else:
        threading.Thread(target=_job, args=(name, *args), daemon=True).start()
