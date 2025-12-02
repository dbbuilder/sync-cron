#!/usr/bin/env python3
"""Manually trigger a job to run on the next executor cycle."""

import argparse
import sys

from config import load_config
from db import DatabaseConnection, JobRepository


def main():
    parser = argparse.ArgumentParser(
        description="Manually trigger a SyncCron job"
    )
    parser.add_argument(
        "--job-id",
        "-j",
        type=int,
        required=True,
        help="ID of the job to trigger",
    )
    parser.add_argument(
        "--config",
        "-c",
        help="Path to config file (default: config.ini)",
    )

    args = parser.parse_args()

    try:
        config = load_config(args.config)
        db = DatabaseConnection(config)
        db.connect()
        repo = JobRepository(db)

        repo.trigger_job(args.job_id)
        print(f"Job {args.job_id} triggered successfully.")
        print("It will execute on the next executor run.")

    except Exception as e:
        print(f"Error: {e}", file=sys.stderr)
        sys.exit(1)
    finally:
        if 'db' in locals():
            db.close()


if __name__ == "__main__":
    main()
