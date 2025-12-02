# SyncCron

A database-driven cron job executor that centralizes job scheduling and execution history in SQL Server. Instead of managing dozens of crontab entries across servers, define all jobs in a single database and let SyncCron handle execution.

## Features

- **Centralized Job Management**: Store all job definitions, schedules, and history in SQL Server
- **Multi-Step Jobs**: Define jobs with multiple sequential steps, each with its own command and arguments
- **Flexible Scheduling**: Support for minutes, hours, days, weeks, and monthly intervals
- **Execution History**: Full audit trail with start/end times, exit codes, and captured output
- **Concurrency Control**: Row-level locking prevents duplicate job execution
- **Failure Handling**: Stops job on first failed step, logs all output for debugging
- **Connection Resilience**: Automatic retry on transient database failures

## How It Works

```
┌─────────────────┐     ┌──────────────────┐     ┌─────────────────┐
│  System Cron    │────▶│ sync_and_execute │────▶│   SQL Server    │
│  (every minute) │     │    _jobs.py      │     │   (Job Store)   │
└─────────────────┘     └──────────────────┘     └─────────────────┘
                               │
                               ▼
                        ┌──────────────────┐
                        │ Execute Steps    │
                        │ (subprocess)     │
                        └──────────────────┘
```

1. System cron runs the executor every minute
2. Executor queries for enabled jobs where `NextRunTime <= NOW`
3. Immediately updates `NextRunTime` to prevent race conditions
4. Fetches and runs job steps sequentially
5. Logs execution results to history table

## Quick Start

```bash
# Clone the repository
git clone https://github.com/dbbuilder/sync-cron.git
cd sync-cron

# Install dependencies
pip install -r requirements.txt

# Configure database connection
cp config.example.ini config.ini
# Edit config.ini with your SQL Server credentials

# Initialize database schema
sqlcmd -S your-server -d your-database -i sql/schema.sql

# Test the executor
python sync_and_execute_jobs.py --dry-run

# Add to crontab (runs every minute)
crontab -e
# Add: * * * * * /usr/bin/python3 /path/to/sync_and_execute_jobs.py
```

## Database Schema

| Table | Purpose |
|-------|---------|
| `CronJob` | Job definitions with name, description, enabled flag |
| `CronJobSteps` | Commands and arguments for each job step |
| `CronJobSchedules` | Interval type, last run, next run times |
| `CronJobHistory` | Execution audit log with output capture |

## Configuration

Edit `config.ini`:

```ini
[database]
server = your-sql-server.com
port = 1433
database = SyncCronDB
username = sync_cron_user
password = your-password
trust_cert = true

[executor]
timeout_seconds = 300
max_retries = 3
retry_delay_seconds = 5
log_file = /var/log/sync_cron_executor.log
```

## Utility Scripts

```bash
# Manually trigger a job by ID
python trigger_job.py --job-id 1

# Calculate next run time for a schedule
python schedule_calc.py --interval 5 --type minutes

# View recent job history
python view_history.py --limit 20
```

## Adding a Job

```sql
-- Create a new job
INSERT INTO CronJob (JobName, Description, Enabled)
VALUES ('Daily Backup', 'Backup database to S3', 1);

-- Add steps (executed in order)
INSERT INTO CronJobSteps (JobID, StepOrder, Command, Arguments)
VALUES
    (1, 1, '/usr/bin/pg_dump', '-h localhost -U postgres mydb > /tmp/backup.sql'),
    (1, 2, '/usr/bin/aws', 's3 cp /tmp/backup.sql s3://my-bucket/backups/');

-- Set schedule (every 24 hours)
INSERT INTO CronJobSchedules (JobID, ScheduleType, Interval, NextRunTime)
VALUES (1, 'Hours', 24, GETDATE());
```

## License

MIT License - see LICENSE file for details.
