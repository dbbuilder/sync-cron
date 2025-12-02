# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project Overview

SyncCron is a database-driven cron job executor that replaces traditional crontab entries with centralized job management stored in SQL Server. A single system cron entry runs the executor script every minute, which then checks the database for due jobs.

## Architecture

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

### Database Schema (SQL Server)

- **CronJob**: Job definitions with `Enabled` flag
- **CronJobSteps**: Sequential commands per job (Command, Arguments, StepOrder)
- **CronJobSchedules**: Timing config with `LastRunTime`, `NextRunTime`, `Interval`, `ScheduleType`
- **CronJobHistory**: Execution audit log (StartTime, EndTime, ExitCode, OutputLog)

### Executor Script (sync_and_execute_jobs.py)

The core Python script that:
1. Connects to SQL Server and queries for enabled jobs where `NextRunTime <= NOW`
2. Immediately updates `NextRunTime` before execution (prevents race conditions)
3. Fetches and executes steps sequentially via subprocess
4. Stops on first step failure (non-zero exit code)
5. Logs all executions to CronJobHistory table

## Critical Implementation Requirements

### Concurrency Control
Must implement locking (row-level lock or status flag) to prevent duplicate execution when multiple script instances run simultaneously.

### Timeouts
Step-level or job-level timeout required to prevent indefinite blocking.

### Connection Resilience
Retry database connections on transient failures before failing the run.

### Path Requirements
All commands in CronJobSteps must use absolute paths - no reliance on shell environment variables.

## Logging

- **Local log**: `/var/log/sync_cron_executor.log` for executor start/stop events
- **Database log**: CronJobHistory table for all job execution details

## Cron Setup

Single crontab entry running every minute:
```
* * * * * /path/to/python /path/to/sync_and_execute_jobs.py
```

## Future Features

- Admin UI for job management
- Manual job trigger capability
- Schedule calculation utility
