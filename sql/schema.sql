-- SyncCron Database Schema
-- SQL Server 2016+

-- ============================================
-- CronJob: Main job definitions
-- ============================================
CREATE TABLE CronJob (
    JobID INT IDENTITY(1,1) PRIMARY KEY,
    JobName NVARCHAR(255) NOT NULL,
    Description NVARCHAR(1000) NULL,
    Enabled BIT NOT NULL DEFAULT 1,
    IsLocked BIT NOT NULL DEFAULT 0,
    LockedAt DATETIME2 NULL,
    LockedBy NVARCHAR(255) NULL,
    CreatedAt DATETIME2 NOT NULL DEFAULT GETUTCDATE(),
    UpdatedAt DATETIME2 NOT NULL DEFAULT GETUTCDATE(),
    CONSTRAINT UQ_CronJob_JobName UNIQUE (JobName)
);

-- ============================================
-- CronJobSteps: Sequential steps for each job
-- ============================================
CREATE TABLE CronJobSteps (
    StepID INT IDENTITY(1,1) PRIMARY KEY,
    JobID INT NOT NULL,
    StepOrder INT NOT NULL,
    StepName NVARCHAR(255) NULL,
    Command NVARCHAR(1000) NOT NULL,
    Arguments NVARCHAR(4000) NULL,
    TimeoutSeconds INT NULL DEFAULT 300,
    CreatedAt DATETIME2 NOT NULL DEFAULT GETUTCDATE(),
    CONSTRAINT FK_CronJobSteps_CronJob FOREIGN KEY (JobID)
        REFERENCES CronJob(JobID) ON DELETE CASCADE,
    CONSTRAINT UQ_CronJobSteps_JobStep UNIQUE (JobID, StepOrder)
);

-- ============================================
-- CronJobSchedules: Scheduling configuration
-- ============================================
CREATE TABLE CronJobSchedules (
    ScheduleID INT IDENTITY(1,1) PRIMARY KEY,
    JobID INT NOT NULL,
    ScheduleType NVARCHAR(50) NOT NULL,  -- Minutes, Hours, Days, Weeks, Months
    Interval INT NOT NULL DEFAULT 1,
    LastRunTime DATETIME2 NULL,
    NextRunTime DATETIME2 NOT NULL,
    CreatedAt DATETIME2 NOT NULL DEFAULT GETUTCDATE(),
    UpdatedAt DATETIME2 NOT NULL DEFAULT GETUTCDATE(),
    CONSTRAINT FK_CronJobSchedules_CronJob FOREIGN KEY (JobID)
        REFERENCES CronJob(JobID) ON DELETE CASCADE,
    CONSTRAINT CK_CronJobSchedules_ScheduleType
        CHECK (ScheduleType IN ('Minutes', 'Hours', 'Days', 'Weeks', 'Months')),
    CONSTRAINT CK_CronJobSchedules_Interval CHECK (Interval > 0)
);

-- ============================================
-- CronJobHistory: Execution audit log
-- ============================================
CREATE TABLE CronJobHistory (
    HistoryID BIGINT IDENTITY(1,1) PRIMARY KEY,
    JobID INT NOT NULL,
    StartTime DATETIME2 NOT NULL,
    EndTime DATETIME2 NULL,
    ExitCode INT NULL,
    Status NVARCHAR(50) NOT NULL DEFAULT 'Running',  -- Running, Success, Failed, Timeout
    OutputLog NVARCHAR(MAX) NULL,
    ErrorLog NVARCHAR(MAX) NULL,
    ExecutedBy NVARCHAR(255) NULL,
    StepsCompleted INT NOT NULL DEFAULT 0,
    TotalSteps INT NOT NULL DEFAULT 0,
    CONSTRAINT FK_CronJobHistory_CronJob FOREIGN KEY (JobID)
        REFERENCES CronJob(JobID) ON DELETE CASCADE,
    CONSTRAINT CK_CronJobHistory_Status
        CHECK (Status IN ('Running', 'Success', 'Failed', 'Timeout', 'Cancelled'))
);

-- ============================================
-- Indexes for performance
-- ============================================

-- Find enabled jobs with due schedules
CREATE INDEX IX_CronJob_Enabled ON CronJob(Enabled) WHERE Enabled = 1;
CREATE INDEX IX_CronJobSchedules_NextRunTime ON CronJobSchedules(NextRunTime);

-- Query execution history
CREATE INDEX IX_CronJobHistory_JobID_StartTime ON CronJobHistory(JobID, StartTime DESC);
CREATE INDEX IX_CronJobHistory_Status ON CronJobHistory(Status) WHERE Status = 'Running';

-- Find locked jobs
CREATE INDEX IX_CronJob_IsLocked ON CronJob(IsLocked) WHERE IsLocked = 1;

-- ============================================
-- Stored Procedures
-- ============================================

GO

-- Get all due jobs and lock them atomically
CREATE OR ALTER PROCEDURE usp_GetAndLockDueJobs
    @ExecutorID NVARCHAR(255),
    @LockTimeoutSeconds INT = 600
AS
BEGIN
    SET NOCOUNT ON;

    DECLARE @Now DATETIME2 = GETUTCDATE();
    DECLARE @StaleLockedTime DATETIME2 = DATEADD(SECOND, -@LockTimeoutSeconds, @Now);

    -- Clear stale locks first
    UPDATE CronJob
    SET IsLocked = 0, LockedAt = NULL, LockedBy = NULL
    WHERE IsLocked = 1 AND LockedAt < @StaleLockedTime;

    -- Get and lock due jobs in one atomic operation
    UPDATE j
    SET IsLocked = 1, LockedAt = @Now, LockedBy = @ExecutorID
    OUTPUT
        inserted.JobID,
        inserted.JobName,
        inserted.Description
    FROM CronJob j
    INNER JOIN CronJobSchedules s ON j.JobID = s.JobID
    WHERE j.Enabled = 1
      AND j.IsLocked = 0
      AND s.NextRunTime <= @Now;
END;
GO

-- Get steps for a job
CREATE OR ALTER PROCEDURE usp_GetJobSteps
    @JobID INT
AS
BEGIN
    SET NOCOUNT ON;

    SELECT
        StepID,
        StepOrder,
        StepName,
        Command,
        Arguments,
        TimeoutSeconds
    FROM CronJobSteps
    WHERE JobID = @JobID
    ORDER BY StepOrder;
END;
GO

-- Update schedule after execution
CREATE OR ALTER PROCEDURE usp_UpdateScheduleAfterRun
    @JobID INT
AS
BEGIN
    SET NOCOUNT ON;

    DECLARE @Now DATETIME2 = GETUTCDATE();

    UPDATE s
    SET
        LastRunTime = @Now,
        NextRunTime = CASE ScheduleType
            WHEN 'Minutes' THEN DATEADD(MINUTE, Interval, @Now)
            WHEN 'Hours' THEN DATEADD(HOUR, Interval, @Now)
            WHEN 'Days' THEN DATEADD(DAY, Interval, @Now)
            WHEN 'Weeks' THEN DATEADD(WEEK, Interval, @Now)
            WHEN 'Months' THEN DATEADD(MONTH, Interval, @Now)
            ELSE DATEADD(MINUTE, Interval, @Now)
        END,
        UpdatedAt = @Now
    FROM CronJobSchedules s
    WHERE s.JobID = @JobID;
END;
GO

-- Start a history record
CREATE OR ALTER PROCEDURE usp_StartJobHistory
    @JobID INT,
    @ExecutorID NVARCHAR(255),
    @TotalSteps INT,
    @HistoryID BIGINT OUTPUT
AS
BEGIN
    SET NOCOUNT ON;

    INSERT INTO CronJobHistory (JobID, StartTime, Status, ExecutedBy, TotalSteps)
    VALUES (@JobID, GETUTCDATE(), 'Running', @ExecutorID, @TotalSteps);

    SET @HistoryID = SCOPE_IDENTITY();
END;
GO

-- Complete a history record
CREATE OR ALTER PROCEDURE usp_CompleteJobHistory
    @HistoryID BIGINT,
    @ExitCode INT,
    @Status NVARCHAR(50),
    @OutputLog NVARCHAR(MAX),
    @ErrorLog NVARCHAR(MAX),
    @StepsCompleted INT
AS
BEGIN
    SET NOCOUNT ON;

    UPDATE CronJobHistory
    SET
        EndTime = GETUTCDATE(),
        ExitCode = @ExitCode,
        Status = @Status,
        OutputLog = @OutputLog,
        ErrorLog = @ErrorLog,
        StepsCompleted = @StepsCompleted
    WHERE HistoryID = @HistoryID;
END;
GO

-- Unlock a job
CREATE OR ALTER PROCEDURE usp_UnlockJob
    @JobID INT
AS
BEGIN
    SET NOCOUNT ON;

    UPDATE CronJob
    SET IsLocked = 0, LockedAt = NULL, LockedBy = NULL, UpdatedAt = GETUTCDATE()
    WHERE JobID = @JobID;
END;
GO

-- Get recent history for a job
CREATE OR ALTER PROCEDURE usp_GetJobHistory
    @JobID INT = NULL,
    @Limit INT = 20
AS
BEGIN
    SET NOCOUNT ON;

    SELECT TOP (@Limit)
        h.HistoryID,
        h.JobID,
        j.JobName,
        h.StartTime,
        h.EndTime,
        h.ExitCode,
        h.Status,
        h.StepsCompleted,
        h.TotalSteps,
        h.ExecutedBy,
        DATEDIFF(SECOND, h.StartTime, ISNULL(h.EndTime, GETUTCDATE())) AS DurationSeconds
    FROM CronJobHistory h
    INNER JOIN CronJob j ON h.JobID = j.JobID
    WHERE @JobID IS NULL OR h.JobID = @JobID
    ORDER BY h.StartTime DESC;
END;
GO

-- Manually trigger a job (sets NextRunTime to now)
CREATE OR ALTER PROCEDURE usp_TriggerJob
    @JobID INT
AS
BEGIN
    SET NOCOUNT ON;

    IF NOT EXISTS (SELECT 1 FROM CronJob WHERE JobID = @JobID AND Enabled = 1)
    BEGIN
        RAISERROR('Job does not exist or is not enabled', 16, 1);
        RETURN;
    END

    UPDATE CronJobSchedules
    SET NextRunTime = GETUTCDATE()
    WHERE JobID = @JobID;

    SELECT 'Job triggered successfully' AS Message;
END;
GO

PRINT 'SyncCron schema created successfully';
