#!/usr/bin/env python3
"""Initialize the SyncCron database schema."""

import argparse
import sys
from pathlib import Path

from config import load_config
from db import DatabaseConnection


def main():
    parser = argparse.ArgumentParser(
        description="Initialize SyncCron database schema"
    )
    parser.add_argument(
        "--config",
        "-c",
        help="Path to config file (default: config.ini)",
    )
    parser.add_argument(
        "--schema",
        "-s",
        help="Path to schema SQL file (default: sql/schema.sql)",
    )
    parser.add_argument(
        "--force",
        "-f",
        action="store_true",
        help="Drop existing tables before creating",
    )

    args = parser.parse_args()

    # Find schema file
    script_dir = Path(__file__).parent
    schema_path = args.schema or script_dir / "sql" / "schema.sql"

    if not Path(schema_path).exists():
        print(f"Error: Schema file not found: {schema_path}", file=sys.stderr)
        sys.exit(1)

    try:
        config = load_config(args.config)
        db = DatabaseConnection(config)
        db.connect()

        with db.get_cursor() as cursor:
            if args.force:
                print("Dropping existing tables...")
                drop_sql = """
                    IF OBJECT_ID('CronJobHistory', 'U') IS NOT NULL DROP TABLE CronJobHistory;
                    IF OBJECT_ID('CronJobSchedules', 'U') IS NOT NULL DROP TABLE CronJobSchedules;
                    IF OBJECT_ID('CronJobSteps', 'U') IS NOT NULL DROP TABLE CronJobSteps;
                    IF OBJECT_ID('CronJob', 'U') IS NOT NULL DROP TABLE CronJob;
                """
                for statement in drop_sql.split(';'):
                    if statement.strip():
                        cursor.execute(statement)
                db.connection.commit()
                print("Existing tables dropped.")

            print(f"Executing schema from: {schema_path}")

            # Read and execute schema
            with open(schema_path, 'r') as f:
                schema_sql = f.read()

            # Split by GO statements and execute each batch
            batches = schema_sql.split('\nGO\n')
            for i, batch in enumerate(batches):
                batch = batch.strip()
                if batch and not batch.startswith('--'):
                    try:
                        cursor.execute(batch)
                    except Exception as e:
                        # Some statements may fail if objects already exist
                        print(f"  Batch {i+1}: {str(e)[:60]}...")

            db.connection.commit()
            print("Schema initialized successfully.")

            # Verify tables exist
            cursor.execute("""
                SELECT TABLE_NAME
                FROM INFORMATION_SCHEMA.TABLES
                WHERE TABLE_NAME IN ('CronJob', 'CronJobSteps', 'CronJobSchedules', 'CronJobHistory')
                ORDER BY TABLE_NAME
            """)
            tables = [row[0] for row in cursor.fetchall()]
            print(f"Created tables: {', '.join(tables)}")

    except Exception as e:
        print(f"Error: {e}", file=sys.stderr)
        sys.exit(1)
    finally:
        if 'db' in locals():
            db.close()


if __name__ == "__main__":
    main()
