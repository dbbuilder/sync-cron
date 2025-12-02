# SyncCron Setup Guide

Complete installation and configuration instructions for SyncCron.

## Prerequisites

- Python 3.8 or higher
- SQL Server 2016 or higher (or Azure SQL Database)
- ODBC Driver 17+ for SQL Server
- Linux server with cron (or Windows Task Scheduler)

## Step 1: Install System Dependencies

### Ubuntu/Debian

```bash
# Install Python and pip
sudo apt update
sudo apt install python3 python3-pip python3-venv

# Install ODBC Driver for SQL Server
curl https://packages.microsoft.com/keys/microsoft.asc | sudo apt-key add -
curl https://packages.microsoft.com/config/ubuntu/$(lsb_release -rs)/prod.list | sudo tee /etc/apt/sources.list.d/mssql-release.list
sudo apt update
sudo ACCEPT_EULA=Y apt install msodbcsql17 unixodbc-dev
```

### RHEL/CentOS

```bash
# Install Python
sudo yum install python3 python3-pip

# Install ODBC Driver for SQL Server
sudo curl https://packages.microsoft.com/config/rhel/8/prod.repo > /etc/yum.repos.d/mssql-release.repo
sudo ACCEPT_EULA=Y yum install msodbcsql17 unixODBC-devel
```

### Windows

1. Install Python from https://python.org
2. Install ODBC Driver 17 from Microsoft Download Center

## Step 2: Clone and Configure

```bash
# Clone repository
git clone https://github.com/dbbuilder/sync-cron.git
cd sync-cron

# Create virtual environment (recommended)
python3 -m venv venv
source venv/bin/activate  # Linux/Mac
# venv\Scripts\activate   # Windows

# Install Python dependencies
pip install -r requirements.txt
```

## Step 3: Database Setup

### Create Database and User

Connect to SQL Server as an admin and run:

```sql
-- Create database
CREATE DATABASE SyncCronDB;
GO

-- Create service account
CREATE LOGIN sync_cron_user WITH PASSWORD = 'YourStrongPassword123!';
GO

USE SyncCronDB;
GO

CREATE USER sync_cron_user FOR LOGIN sync_cron_user;
GO

-- Grant permissions
ALTER ROLE db_datareader ADD MEMBER sync_cron_user;
ALTER ROLE db_datawriter ADD MEMBER sync_cron_user;
GRANT EXECUTE TO sync_cron_user;
GO
```

### Initialize Schema

```bash
# Using sqlcmd
sqlcmd -S your-server,1433 -U sync_cron_user -P YourStrongPassword123! -d SyncCronDB -i sql/schema.sql

# Or using the Python utility
python init_db.py
```

## Step 4: Configure SyncCron

```bash
# Copy example config
cp config.example.ini config.ini

# Edit with your settings
nano config.ini
```

### Configuration Options

```ini
[database]
# SQL Server connection settings
server = your-sql-server.com
port = 1433
database = SyncCronDB
username = sync_cron_user
password = YourStrongPassword123!
# Set to true for self-signed certs or Azure SQL
trust_cert = true
# Connection timeout in seconds
connection_timeout = 30

[executor]
# Maximum time a single job can run (seconds)
timeout_seconds = 300
# Retry attempts for database connection failures
max_retries = 3
# Delay between retries (seconds)
retry_delay_seconds = 5
# Local log file path
log_file = /var/log/sync_cron_executor.log
# Lock timeout to prevent stale locks (seconds)
lock_timeout_seconds = 600
```

## Step 5: Test Installation

```bash
# Verify database connection
python -c "from db import get_connection; print('Connection OK' if get_connection() else 'Failed')"

# Run executor in dry-run mode (shows what would execute)
python sync_and_execute_jobs.py --dry-run

# Run executor once manually
python sync_and_execute_jobs.py --once
```

## Step 6: Configure Cron

### Linux

```bash
# Open crontab editor
crontab -e

# Add this line (runs every minute)
* * * * * /path/to/sync-cron/venv/bin/python /path/to/sync-cron/sync_and_execute_jobs.py >> /var/log/sync_cron.log 2>&1
```

### Windows Task Scheduler

1. Open Task Scheduler
2. Create Basic Task: "SyncCron Executor"
3. Trigger: Daily, repeat every 1 minute
4. Action: Start a program
   - Program: `C:\path\to\sync-cron\venv\Scripts\python.exe`
   - Arguments: `C:\path\to\sync-cron\sync_and_execute_jobs.py`
   - Start in: `C:\path\to\sync-cron`

## Step 7: Create Your First Job

```sql
USE SyncCronDB;

-- Create a simple test job
INSERT INTO CronJob (JobName, Description, Enabled)
VALUES ('Test Job', 'Echo hello world', 1);

DECLARE @JobID INT = SCOPE_IDENTITY();

-- Add a step
INSERT INTO CronJobSteps (JobID, StepOrder, Command, Arguments)
VALUES (@JobID, 1, '/bin/echo', 'Hello from SyncCron!');

-- Schedule to run every 5 minutes
INSERT INTO CronJobSchedules (JobID, ScheduleType, Interval, NextRunTime)
VALUES (@JobID, 'Minutes', 5, GETDATE());
```

## Verification

After setup, verify everything works:

```bash
# Check logs
tail -f /var/log/sync_cron_executor.log

# View execution history
python view_history.py --limit 5
```

## Troubleshooting

### Connection Refused

- Verify SQL Server is accepting TCP connections
- Check firewall allows port 1433
- Ensure SQL Server Browser service is running (for named instances)

### ODBC Driver Not Found

```bash
# List installed ODBC drivers
odbcinst -q -d

# Should show: [ODBC Driver 17 for SQL Server]
```

### Permission Denied on Log File

```bash
# Create log file with proper permissions
sudo touch /var/log/sync_cron_executor.log
sudo chown $(whoami):$(whoami) /var/log/sync_cron_executor.log
```

### Jobs Not Running

1. Check job is enabled: `SELECT * FROM CronJob WHERE Enabled = 1`
2. Check NextRunTime is in the past: `SELECT * FROM CronJobSchedules WHERE NextRunTime <= GETDATE()`
3. Check for stale locks: `SELECT * FROM CronJob WHERE IsLocked = 1`

## Security Recommendations

1. Use a dedicated service account with minimal permissions
2. Store credentials in environment variables or a secrets manager
3. Ensure config.ini has restricted permissions: `chmod 600 config.ini`
4. Use encrypted connections (TLS) to SQL Server
5. Run the executor under a non-privileged user account
