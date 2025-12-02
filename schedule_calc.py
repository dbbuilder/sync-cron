#!/usr/bin/env python3
"""Calculate next run times for schedule intervals."""

import argparse
from datetime import datetime, timedelta


SCHEDULE_TYPES = ["Minutes", "Hours", "Days", "Weeks", "Months"]


def calculate_next_run(
    schedule_type: str,
    interval: int,
    from_time: datetime = None
) -> datetime:
    """Calculate the next run time based on schedule parameters.

    Args:
        schedule_type: One of Minutes, Hours, Days, Weeks, Months.
        interval: Number of units between runs.
        from_time: Starting time (defaults to now).

    Returns:
        The calculated next run time.
    """
    if from_time is None:
        from_time = datetime.utcnow()

    if schedule_type == "Minutes":
        return from_time + timedelta(minutes=interval)
    elif schedule_type == "Hours":
        return from_time + timedelta(hours=interval)
    elif schedule_type == "Days":
        return from_time + timedelta(days=interval)
    elif schedule_type == "Weeks":
        return from_time + timedelta(weeks=interval)
    elif schedule_type == "Months":
        # Approximate months as 30 days
        return from_time + timedelta(days=interval * 30)
    else:
        raise ValueError(f"Unknown schedule type: {schedule_type}")


def main():
    parser = argparse.ArgumentParser(
        description="Calculate next run time for a schedule"
    )
    parser.add_argument(
        "--interval",
        "-i",
        type=int,
        required=True,
        help="Interval value (e.g., 5 for every 5 units)",
    )
    parser.add_argument(
        "--type",
        "-t",
        choices=SCHEDULE_TYPES,
        required=True,
        help="Schedule type (Minutes, Hours, Days, Weeks, Months)",
    )
    parser.add_argument(
        "--from",
        dest="from_time",
        help="Starting time in ISO format (default: now)",
    )
    parser.add_argument(
        "--count",
        "-n",
        type=int,
        default=5,
        help="Number of future run times to show (default: 5)",
    )

    args = parser.parse_args()

    if args.from_time:
        from_time = datetime.fromisoformat(args.from_time)
    else:
        from_time = datetime.utcnow()

    print(f"Schedule: Every {args.interval} {args.type}")
    print(f"Starting from: {from_time.isoformat()}")
    print()
    print("Next run times (UTC):")
    print("-" * 30)

    current = from_time
    for i in range(args.count):
        next_run = calculate_next_run(args.type, args.interval, current)
        print(f"  {i+1}. {next_run.isoformat()}")
        current = next_run

    print()
    print("SQL INSERT example:")
    first_run = calculate_next_run(args.type, args.interval, from_time)
    print(f"""
INSERT INTO CronJobSchedules (JobID, ScheduleType, Interval, NextRunTime)
VALUES (@JobID, '{args.type}', {args.interval}, '{first_run.strftime('%Y-%m-%d %H:%M:%S')}');
""")


if __name__ == "__main__":
    main()
