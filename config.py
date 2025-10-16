"""Configuration management for the Human-in-the-Loop system."""

import os
from typing import Optional
from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    """Application settings."""
    
    # Database Configuration
    database_url: str = "sqlite:///./human_in_loop.db"
    redis_url: str = "redis://localhost:6379/0"
    
    # API Configuration
    api_host: str = "0.0.0.0"
    api_port: int = 8000
    secret_key: str = "your-secret-key-here"
    
    # Slack Integration
    slack_bot_token: Optional[str] = None
    slack_signing_secret: Optional[str] = None
    
    # Gmail Integration
    gmail_credentials_file: str = "credentials.json"
    gmail_token_file: str = "token.json"
    
    # System Configuration
    default_timeout: int = 3600  # 1 hour
    max_retries: int = 3
    retry_delay: int = 60  # 1 minute
    
    # Logging
    log_level: str = "INFO"
    log_format: str = "json"
    
    class Config:
        env_file = ".env"
        case_sensitive = False


# Global settings instance
settings = Settings()
