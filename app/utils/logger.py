import logging
import sys


def setup_logging():
    """Set up logging configuration."""
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
        handlers=[
            logging.StreamHandler(sys.stdout),
        ],
    )
    logger = logging.getLogger(__name__)
    logger.info("Logging configuration initialized")
    return logger


def get_logger(name: str):
    """Get a configured logger instance."""
    logger = logging.getLogger(name)
    logger.info(f"Logger initialized for module: {name}")
    return logger