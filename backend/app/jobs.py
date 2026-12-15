"""Background jobs run inside the API process.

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
        await asyncio.sleep(interval)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    run_consumption_once()
