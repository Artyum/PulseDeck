from __future__ import annotations

import logging
import sys
import time

from app.config import get_settings
from app.logging_setup import setup_logging
from app.services.demo_seed import reset_demo, seconds_until_daily_reset

logger = logging.getLogger("pulsedeck.demo")


def main() -> int:
    setup_logging()
    if not get_settings().demo_mode:
        logger.error("demo_reset requires ENVIRONMENT=demo")
        return 1
    logger.info("Demo reset worker started")
    while True:
        delay = seconds_until_daily_reset()
        logger.info("Next demo reset in %.0f seconds", delay)
        time.sleep(delay)
        try:
            reset_demo()
        except Exception:
            logger.exception("Demo reset failed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
