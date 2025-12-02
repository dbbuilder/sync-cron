"""Configuration management for SyncCron."""

import os
import configparser
from dataclasses import dataclass
from pathlib import Path


@dataclass
class DatabaseConfig:
    """SQL Server database connection settings."""
    server: str
    port: int
    database: str
    username: str
    password: str
    trust_cert: bool
    connection_timeout: int

    def get_connection_string(self) -> str:
        """Build pyodbc connection string."""
        trust = "yes" if self.trust_cert else "no"
        return (
            f"DRIVER={{ODBC Driver 17 for SQL Server}};"
            f"SERVER={self.server},{self.port};"
            f"DATABASE={self.database};"
            f"UID={self.username};"
            f"PWD={self.password};"
            f"TrustServerCertificate={trust};"
            f"Connection Timeout={self.connection_timeout};"
        )


@dataclass
class ExecutorConfig:
    """Executor runtime settings."""
    timeout_seconds: int
    max_retries: int
    retry_delay_seconds: int
    log_file: str
    lock_timeout_seconds: int


@dataclass
class Config:
    """Complete SyncCron configuration."""
    database: DatabaseConfig
    executor: ExecutorConfig


def load_config(config_path: str = None) -> Config:
    """Load configuration from INI file.

    Args:
        config_path: Path to config file. Defaults to config.ini in script directory.

    Returns:
        Config object with all settings.

    Raises:
        FileNotFoundError: If config file doesn't exist.
        ValueError: If required settings are missing.
    """
    if config_path is None:
        script_dir = Path(__file__).parent
        config_path = script_dir / "config.ini"

    if not os.path.exists(config_path):
        raise FileNotFoundError(f"Configuration file not found: {config_path}")

    parser = configparser.ConfigParser()
    parser.read(config_path)

    # Database settings
    db_section = parser["database"]
    db_config = DatabaseConfig(
        server=db_section.get("server", "localhost"),
        port=db_section.getint("port", 1433),
        database=db_section.get("database", "SyncCronDB"),
        username=db_section.get("username"),
        password=db_section.get("password"),
        trust_cert=db_section.getboolean("trust_cert", True),
        connection_timeout=db_section.getint("connection_timeout", 30),
    )

    if not db_config.username or not db_config.password:
        raise ValueError("Database username and password are required")

    # Executor settings
    exec_section = parser["executor"] if "executor" in parser else {}
    exec_config = ExecutorConfig(
        timeout_seconds=int(exec_section.get("timeout_seconds", 300)),
        max_retries=int(exec_section.get("max_retries", 3)),
        retry_delay_seconds=int(exec_section.get("retry_delay_seconds", 5)),
        log_file=exec_section.get("log_file", "/var/log/sync_cron_executor.log"),
        lock_timeout_seconds=int(exec_section.get("lock_timeout_seconds", 600)),
    )

    return Config(database=db_config, executor=exec_config)


def get_executor_id() -> str:
    """Generate a unique executor ID for this instance."""
    import socket
    import os
    hostname = socket.gethostname()
    pid = os.getpid()
    return f"{hostname}:{pid}"
