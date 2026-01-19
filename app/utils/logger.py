import logging
import sys


def setup_logging():
    """Set up logging configuration."""
    logging.basicConfig(
        level=logging.CRITICAL,
        format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
        handlers=[
            logging.StreamHandler(sys.stdout),
        ],
    )
    logger = logging.getLogger(__name__)
    return logger


def get_logger(name: str):
    """Get a configured logger instance."""
    logger = logging.getLogger(name)
    return logger