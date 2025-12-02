#!/usr/bin/env python3
"""
SyncCron - Database-Driven Cron Job Executor

This script is triggered by the system cron every minute. It:
1. Queries SQL Server for enabled jobs where NextRunTime <= now
2. Locks jobs atomically to prevent concurrent execution
3. Executes job steps sequentially
4. Logs all execution results to the database
"""

import argparse
import logging
import subprocess
import sys
import os
from datetime import datetime
from typing import Optional

from config import load_config, get_executor_id, Config
from db import DatabaseConnection, JobRepository, Job, JobStep

# Configure logging
logger = logging.getLogger("sync_cron")


def setup_logging(log_file: str, verbose: bool = False):
    """Configure logging to file and optionally console.

    Args:
        log_file: Path to log file.
        verbose: If True, also log to console.
    """
    log_level = logging.DEBUG if verbose else logging.INFO
    logger.setLevel(log_level)

    # File handler
    try:
        file_handler = logging.FileHandler(log_file)
        file_handler.setLevel(log_level)
        file_formatter = logging.Formatter(
            "%(asctime)s - %(levelname)s - %(message)s"
        )
        file_handler.setFormatter(file_formatter)
        logger.addHandler(file_handler)
    except (PermissionError, FileNotFoundError) as e:
        # Fall back to console only if can't write to file
        print(f"Warning: Cannot write to log file {log_file}: {e}", file=sys.stderr)

    # Console handler (always for errors, optionally for all)
    console_handler = logging.StreamHandler()
    console_handler.setLevel(logging.DEBUG if verbose else logging.ERROR)
    console_formatter = logging.Formatter("%(levelname)s: %(message)s")
    console_handler.setFormatter(console_formatter)
    logger.addHandler(console_handler)


def execute_step(step: JobStep, job_timeout: int) -> tuple[int, str, str]:
    """Execute a single job step.

    Args:
        step: The job step to execute.
        job_timeout: Maximum execution time in seconds.

    Returns:
        Tuple of (exit_code, stdout, stderr).
    """
    timeout = min(step.timeout_seconds, job_timeout)
    cmd = step.command
    if step.arguments:
        cmd = f"{cmd} {step.arguments}"

    logger.debug(f"Executing step {step.step_order}: {cmd}")

    try:
        result = subprocess.run(
            cmd,
            shell=True,
            capture_output=True,
            text=True,
            timeout=timeout,
        )
        return result.returncode, result.stdout, result.stderr

    except subprocess.TimeoutExpired:
        logger.warning(f"Step {step.step_order} timed out after {timeout}s")
        return -1, "", f"Step timed out after {timeout} seconds"

    except Exception as e:
        logger.error(f"Step {step.step_order} execution error: {e}")
        return -1, "", str(e)


def execute_job(
    job: Job,
    repo: JobRepository,
    executor_id: str,
    config: Config,
    dry_run: bool = False,
) -> bool:
    """Execute all steps of a job.

    Args:
        job: The job to execute.
        repo: Job repository for database operations.
        executor_id: This executor's unique ID.
        config: Application configuration.
        dry_run: If True, don't actually execute commands.

    Returns:
        True if job completed successfully, False otherwise.
    """
    logger.info(f"Starting job: {job.job_name} (ID: {job.job_id})")

    # Get job steps
    steps = repo.get_job_steps(job.job_id)
    if not steps:
        logger.warning(f"Job {job.job_id} has no steps defined")
        return True

    # Update schedule immediately to prevent re-queueing
    repo.update_schedule_after_run(job.job_id)

    # Start history record
    history_id = repo.start_history(job.job_id, executor_id, len(steps))

    all_stdout = []
    all_stderr = []
    steps_completed = 0
    final_exit_code = 0
    final_status = "Success"

    try:
        for step in steps:
            step_name = step.step_name or f"Step {step.step_order}"
            logger.info(f"  Executing {step_name}: {step.command}")

            if dry_run:
                logger.info(f"    [DRY RUN] Would execute: {step.command} {step.arguments or ''}")
                all_stdout.append(f"[DRY RUN] {step_name}: skipped")
                steps_completed += 1
                continue

            exit_code, stdout, stderr = execute_step(
                step, config.executor.timeout_seconds
            )

            # Collect output
            if stdout:
                all_stdout.append(f"=== {step_name} ===\n{stdout}")
            if stderr:
                all_stderr.append(f"=== {step_name} ===\n{stderr}")

            if exit_code != 0:
                logger.error(
                    f"  Step {step.step_order} failed with exit code {exit_code}"
                )
                final_exit_code = exit_code
                final_status = "Failed"
                break

            steps_completed += 1
            logger.info(f"  Step {step.step_order} completed successfully")

    except Exception as e:
        logger.exception(f"Unexpected error executing job {job.job_id}")
        all_stderr.append(f"Executor error: {str(e)}")
        final_exit_code = -1
        final_status = "Failed"

    finally:
        # Complete history record
        repo.complete_history(
            history_id=history_id,
            exit_code=final_exit_code,
            status=final_status,
            output_log="\n\n".join(all_stdout)[:65535],  # Truncate if needed
            error_log="\n\n".join(all_stderr)[:65535],
            steps_completed=steps_completed,
        )

        # Always unlock the job
        repo.unlock_job(job.job_id)

    logger.info(
        f"Job {job.job_name} completed: {final_status} "
        f"({steps_completed}/{len(steps)} steps)"
    )
    return final_status == "Success"


def run_executor(config: Config, dry_run: bool = False, once: bool = False) -> int:
    """Main executor loop.

    Args:
        config: Application configuration.
        dry_run: If True, don't actually execute commands.
        once: If True, run once and exit (don't loop).

    Returns:
        Exit code (0 for success, 1 for failure).
    """
    executor_id = get_executor_id()
    logger.info(f"SyncCron executor starting (ID: {executor_id})")

    if dry_run:
        logger.info("DRY RUN MODE - commands will not be executed")

    try:
        db = DatabaseConnection(config)
        db.connect()
        repo = JobRepository(db)

        # Get and lock due jobs
        jobs = repo.get_and_lock_due_jobs(executor_id)

        if not jobs:
            logger.info("No jobs due for execution")
            return 0

        logger.info(f"Found {len(jobs)} job(s) due for execution")

        # Execute each job
        success_count = 0
        for job in jobs:
            try:
                if execute_job(job, repo, executor_id, config, dry_run):
                    success_count += 1
            except Exception as e:
                logger.exception(f"Failed to execute job {job.job_id}: {e}")
                # Ensure job is unlocked even on unexpected errors
                try:
                    repo.unlock_job(job.job_id)
                except Exception:
                    pass

        logger.info(
            f"Execution complete: {success_count}/{len(jobs)} jobs succeeded"
        )
        return 0 if success_count == len(jobs) else 1

    except Exception as e:
        logger.exception(f"Executor failed: {e}")
        return 1

    finally:
        if 'db' in locals():
            db.close()
        logger.info("SyncCron executor finished")


def main():
    """Entry point for the executor."""
    parser = argparse.ArgumentParser(
        description="SyncCron - Database-Driven Cron Job Executor"
    )
    parser.add_argument(
        "--config",
        "-c",
        help="Path to config file (default: config.ini)",
    )
    parser.add_argument(
        "--dry-run",
        "-n",
        action="store_true",
        help="Show what would be executed without running commands",
    )
    parser.add_argument(
        "--once",
        action="store_true",
        help="Run once and exit (default behavior, kept for compatibility)",
    )
    parser.add_argument(
        "--verbose",
        "-v",
        action="store_true",
        help="Enable verbose output to console",
    )

    args = parser.parse_args()

    try:
        config = load_config(args.config)
    except FileNotFoundError as e:
        print(f"Error: {e}", file=sys.stderr)
        print("Copy config.example.ini to config.ini and configure it.", file=sys.stderr)
        sys.exit(1)
    except Exception as e:
        print(f"Configuration error: {e}", file=sys.stderr)
        sys.exit(1)

    setup_logging(config.executor.log_file, args.verbose)

    exit_code = run_executor(config, dry_run=args.dry_run, once=args.once)
    sys.exit(exit_code)


if __name__ == "__main__":
    main()
