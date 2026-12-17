"""Background jobs run inside the API process.

stock audits: on the same schedule, draft this month's audit for every active
location that has none (services/stock_audit.create_monthly_audits).

consumption: every CONSUMPTION_JOB_MINUTES, take finished weeks' class use out of
stock (services/consumption.consume_due). It is idempotent and skips rows another
worker holds, so several API workers can run it at once. Not started against a
`_test` database. Run once by hand: `python -m app.jobs`.
"""

import asyncio
import logging
from datetime import date

from sqlmodel import Session

from app.core.config import settings
from app.core.db import engine
from app.services.consumption import consume_due
from app.services.stock_audit import create_monthly_audits

logger = logging.getLogger(__name__)


def run_consumption_once() -> None:
    with Session(engine) as session:
        totals = consume_due(session, date.today(), user_id=None)
        session.commit()
    if totals.requests:
        logger.info(
            "Consumption: %s requests, %s transactions, %s shortfall lines",
            totals.requests,
            totals.transactions,
            totals.shortfall_lines,
        )


def run_audits_once() -> None:
    """Draft this month's stock audit for every active location that has none."""
    with Session(engine) as session:
        created = create_monthly_audits(session, date.today())
        session.commit()
    if created:
        logger.info("Stock audits: created %s draft audit(s) for this month", created)


def consumption_enabled() -> bool:
    return settings.CONSUMPTION_JOB_MINUTES > 0 and not settings.POSTGRES_DB.endswith(
        "_test"
    )


async def consumption_loop() -> None:
    interval = settings.CONSUMPTION_JOB_MINUTES * 60
    while True:
        try:
            await asyncio.to_thread(run_consumption_once)
        except Exception:  # keep the loop alive; the next run retries
            logger.exception("Consumption job failed")
        try:
            await asyncio.to_thread(run_audits_once)
        except Exception:
            logger.exception("Stock audit job failed")
        await asyncio.sleep(interval)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    run_consumption_once()
    run_audits_once()
