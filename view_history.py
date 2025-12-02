#!/usr/bin/env python3
"""View recent job execution history."""

import argparse
import sys
from datetime import datetime

from config import load_config
from db import DatabaseConnection, JobRepository


def format_duration(seconds: int) -> str:
    """Format duration in human-readable form."""
    if seconds is None:
        return "running"
    if seconds < 60:
        return f"{seconds}s"
    if seconds < 3600:
        return f"{seconds // 60}m {seconds % 60}s"
    hours = seconds // 3600
    minutes = (seconds % 3600) // 60
    return f"{hours}h {minutes}m"


def main():
    parser = argparse.ArgumentParser(
        description="View SyncCron job execution history"
    )
    parser.add_argument(
        "--job-id",
        "-j",
        type=int,
        help="Filter by job ID",
    )
    parser.add_argument(
        "--limit",
        "-l",
        type=int,
        default=20,
        help="Maximum records to show (default: 20)",
    )
    parser.add_argument(
        "--config",
        "-c",
        help="Path to config file (default: config.ini)",
    )
    parser.add_argument(
        "--output",
        "-o",
        type=int,
        help="Show full output for a specific HistoryID",
    )

    args = parser.parse_args()

    try:
        config = load_config(args.config)
        db = DatabaseConnection(config)
        db.connect()
        repo = JobRepository(db)

        if args.output:
            # Show detailed output for a specific history record
            with db.get_cursor() as cursor:
                cursor.execute(
                    """
                    SELECT h.*, j.JobName
                    FROM CronJobHistory h
                    JOIN CronJob j ON h.JobID = j.JobID
                    WHERE h.HistoryID = ?
                    """,
                    args.output,
                )
                row = cursor.fetchone()

            if not row:
                print(f"History record {args.output} not found")
                sys.exit(1)

            print(f"Job: {row.JobName} (ID: {row.JobID})")
            print(f"History ID: {row.HistoryID}")
            print(f"Status: {row.Status}")
            print(f"Exit Code: {row.ExitCode}")
            print(f"Started: {row.StartTime}")
            print(f"Ended: {row.EndTime}")
            print(f"Steps: {row.StepsCompleted}/{row.TotalSteps}")
            print(f"Executed By: {row.ExecutedBy}")
            print()
            print("=" * 60)
            print("OUTPUT LOG:")
            print("=" * 60)
            print(row.OutputLog or "(empty)")
            print()
            print("=" * 60)
            print("ERROR LOG:")
            print("=" * 60)
            print(row.ErrorLog or "(empty)")

        else:
            # Show history table
            history = repo.get_history(job_id=args.job_id, limit=args.limit)

            if not history:
                print("No execution history found")
                return

            # Print header
            print(f"{'ID':>6} {'Job Name':<25} {'Status':<10} {'Steps':>7} {'Duration':>10} {'Started':<20}")
            print("-" * 90)

            for row in history:
                job_name = row.JobName[:24] if len(row.JobName) > 24 else row.JobName
                steps = f"{row.StepsCompleted}/{row.TotalSteps}"
                duration = format_duration(row.DurationSeconds)
                started = row.StartTime.strftime("%Y-%m-%d %H:%M:%S")

                print(
                    f"{row.HistoryID:>6} {job_name:<25} {row.Status:<10} "
                    f"{steps:>7} {duration:>10} {started:<20}"
                )

            print()
            print(f"Use --output <HistoryID> to see full output")

    except Exception as e:
        print(f"Error: {e}", file=sys.stderr)
        sys.exit(1)
    finally:
        if 'db' in locals():
            db.close()


if __name__ == "__main__":
    main()
