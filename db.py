"""Database connection and operations for SyncCron."""

import time
import logging
from typing import Optional, List, Tuple
from dataclasses import dataclass
from contextlib import contextmanager

import pyodbc

from config import Config, DatabaseConfig

logger = logging.getLogger(__name__)


@dataclass
class Job:
    """Represents a cron job."""
    job_id: int
    job_name: str
    description: Optional[str]


@dataclass
class JobStep:
    """Represents a step within a job."""
    step_id: int
    step_order: int
    step_name: Optional[str]
    command: str
    arguments: Optional[str]
    timeout_seconds: int


class DatabaseConnection:
    """Manages SQL Server database connection with retry logic."""

    def __init__(self, config: Config):
        self.config = config
        self.db_config = config.database
        self.connection: Optional[pyodbc.Connection] = None

    def connect(self) -> pyodbc.Connection:
        """Establish database connection with retry logic.

        Returns:
            Active pyodbc connection.

        Raises:
            pyodbc.Error: If connection fails after all retries.
        """
        max_retries = self.config.executor.max_retries
        retry_delay = self.config.executor.retry_delay_seconds
        last_error = None

        for attempt in range(1, max_retries + 1):
            try:
                conn_str = self.db_config.get_connection_string()
                self.connection = pyodbc.connect(conn_str)
                logger.info("Database connection established")
                return self.connection
            except pyodbc.Error as e:
                last_error = e
                logger.warning(
                    f"Database connection attempt {attempt}/{max_retries} failed: {e}"
                )
                if attempt < max_retries:
                    time.sleep(retry_delay)

        logger.error(f"Failed to connect to database after {max_retries} attempts")
        raise last_error

    def close(self):
        """Close database connection."""
        if self.connection:
            self.connection.close()
            self.connection = None
            logger.info("Database connection closed")

    @contextmanager
    def get_cursor(self):
        """Context manager for database cursor."""
        if not self.connection:
            self.connect()
        cursor = self.connection.cursor()
        try:
            yield cursor
        finally:
            cursor.close()


class JobRepository:
    """Database operations for job management."""

    def __init__(self, db: DatabaseConnection):
        self.db = db

    def get_and_lock_due_jobs(self, executor_id: str) -> List[Job]:
        """Atomically get and lock all due jobs.

        Args:
            executor_id: Unique identifier for this executor instance.

        Returns:
            List of jobs that are now locked for execution.
        """
        lock_timeout = self.db.config.executor.lock_timeout_seconds

        with self.db.get_cursor() as cursor:
            cursor.execute(
                "EXEC usp_GetAndLockDueJobs @ExecutorID=?, @LockTimeoutSeconds=?",
                executor_id,
                lock_timeout,
            )
            rows = cursor.fetchall()

            jobs = []
            for row in rows:
                jobs.append(Job(
                    job_id=row.JobID,
                    job_name=row.JobName,
                    description=row.Description,
                ))
            return jobs

    def get_job_steps(self, job_id: int) -> List[JobStep]:
        """Get all steps for a job in execution order.

        Args:
            job_id: The job ID.

        Returns:
            List of job steps ordered by step_order.
        """
        with self.db.get_cursor() as cursor:
            cursor.execute("EXEC usp_GetJobSteps @JobID=?", job_id)
            rows = cursor.fetchall()

            steps = []
            for row in rows:
                steps.append(JobStep(
                    step_id=row.StepID,
                    step_order=row.StepOrder,
                    step_name=row.StepName,
                    command=row.Command,
                    arguments=row.Arguments,
                    timeout_seconds=row.TimeoutSeconds or 300,
                ))
            return steps

    def update_schedule_after_run(self, job_id: int):
        """Update LastRunTime and calculate NextRunTime.

        Args:
            job_id: The job ID.
        """
        with self.db.get_cursor() as cursor:
            cursor.execute("EXEC usp_UpdateScheduleAfterRun @JobID=?", job_id)
            self.db.connection.commit()

    def start_history(
        self, job_id: int, executor_id: str, total_steps: int
    ) -> int:
        """Create a new history record for job execution.

        Args:
            job_id: The job ID.
            executor_id: The executor instance ID.
            total_steps: Total number of steps in the job.

        Returns:
            The new history record ID.
        """
        with self.db.get_cursor() as cursor:
            cursor.execute(
                """
                DECLARE @HistoryID BIGINT;
                EXEC usp_StartJobHistory @JobID=?, @ExecutorID=?, @TotalSteps=?,
                    @HistoryID=@HistoryID OUTPUT;
                SELECT @HistoryID AS HistoryID;
                """,
                job_id,
                executor_id,
                total_steps,
            )
            row = cursor.fetchone()
            self.db.connection.commit()
            return row.HistoryID

    def complete_history(
        self,
        history_id: int,
        exit_code: int,
        status: str,
        output_log: str,
        error_log: str,
        steps_completed: int,
    ):
        """Update history record with execution results.

        Args:
            history_id: The history record ID.
            exit_code: Final exit code (0 for success).
            status: Status string (Success, Failed, Timeout).
            output_log: Captured stdout.
            error_log: Captured stderr.
            steps_completed: Number of steps that completed.
        """
        with self.db.get_cursor() as cursor:
            cursor.execute(
                """EXEC usp_CompleteJobHistory
                    @HistoryID=?, @ExitCode=?, @Status=?,
                    @OutputLog=?, @ErrorLog=?, @StepsCompleted=?""",
                history_id,
                exit_code,
                status,
                output_log,
                error_log,
                steps_completed,
            )
            self.db.connection.commit()

    def unlock_job(self, job_id: int):
        """Release lock on a job.

        Args:
            job_id: The job ID.
        """
        with self.db.get_cursor() as cursor:
            cursor.execute("EXEC usp_UnlockJob @JobID=?", job_id)
            self.db.connection.commit()

    def trigger_job(self, job_id: int):
        """Manually trigger a job by setting NextRunTime to now.

        Args:
            job_id: The job ID.
        """
        with self.db.get_cursor() as cursor:
            cursor.execute("EXEC usp_TriggerJob @JobID=?", job_id)
            self.db.connection.commit()

    def get_history(
        self, job_id: Optional[int] = None, limit: int = 20
    ) -> List[Tuple]:
        """Get recent execution history.

        Args:
            job_id: Optional job ID to filter by.
            limit: Maximum number of records to return.

        Returns:
            List of history records.
        """
        with self.db.get_cursor() as cursor:
            cursor.execute("EXEC usp_GetJobHistory @JobID=?, @Limit=?", job_id, limit)
            return cursor.fetchall()


def get_connection(config: Config) -> DatabaseConnection:
    """Create and return a database connection.

    Args:
        config: Application configuration.

    Returns:
        Connected DatabaseConnection instance.
    """
    db = DatabaseConnection(config)
    db.connect()
    return db
