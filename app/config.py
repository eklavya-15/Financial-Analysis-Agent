"""
Configuration management for the Financial Analysis Agent.
Loads environment variables and provides settings.
"""

import os
from dataclasses import dataclass
from typing import Optional
import logging

from dotenv import load_dotenv


@dataclass
class Config:
    """Configuration settings for the Financial Analysis Agent."""

    # OpenAI API Key
    openai_api_key: str

    # Database Configuration
    db_type: str
    db_path: str
    redis_url: Optional[str]

    # API Keys for Financial Data
    yfinance_api_key: Optional[str]
    news_api_key: Optional[str]

    # Logging Configuration
    log_level: str
    log_file: str

    def __init__(self):
        """Load configuration from environment variables."""
        load_dotenv()
        self.logger = logging.getLogger(__name__)
        self.logger.info("Loading configuration from environment variables")

        self.openai_api_key = os.getenv("OPENAI_API_KEY", "")
        self.db_type = os.getenv("DB_TYPE", "sqlite")
        self.db_path = os.getenv("DB_PATH", "./data/agent_state.db")
        self.redis_url = os.getenv("REDIS_URL")
        self.yfinance_api_key = os.getenv("YFINANCE_API_KEY")
        self.news_api_key = os.getenv("NEWS_API_KEY")
        self.log_level = os.getenv("LOG_LEVEL", "INFO")
        self.log_file = os.getenv("LOG_FILE", "./logs/agent.log")
        self.logger.info(f"Log level set to {self.log_level}")
        self.logger.info(f"Log file set to {self.log_file}")

        # Validate required settings
        if not self.openai_api_key:
            self.logger.error("OPENAI_API_KEY is required")
            raise ValueError("OPENAI_API_KEY is required")
        self.logger.info("Configuration loaded successfully")

    def __str__(self) -> str:
        """String representation of the configuration."""
        return (
            f"Config("
            f"openai_api_key='{'***' if self.openai_api_key else ''}', "
            f"db_type='{self.db_type}', "
            f"db_path='{self.db_path}', "
            f"redis_url='{self.redis_url}', "
            f"yfinance_api_key='{'***' if self.yfinance_api_key else ''}', "
            f"news_api_key='{'***' if self.news_api_key else ''}', "
            f"log_level='{self.log_level}', "
            f"log_file='{self.log_file}'"
            f")"
        )