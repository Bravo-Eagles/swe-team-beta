-- Table definitions for the attendance tracker
-- Every table should use CREATE TABLE IF NOT EXISTS so this
-- file is safe to run every time the app starts

-- Account Table
CREATE TABLE IF NOT EXISTS accounts(
    id INTEGER PRIMARY KEY,
    user_name VARCHAR(255) UNIQUE,
    email VARCHAR(255) NOT NULL UNIQUE,
    password_hash VARCHAR(255) NOT NULL,
    role VARCHAR(255) NOT NULL DEFAULT('STUDENT'),
    email_verified BOOLEAN NOT NULL DEFAULT 0
        CHECK (email_verified IN (0, 1))
);

-- Email verification codes
CREATE TABLE IF NOT EXISTS email_verification (
    account_id INTEGER PRIMARY KEY
        REFERENCES accounts(id) ON DELETE CASCADE,
    code_hash TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    sent_at TEXT NOT NULL,
    attempts INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS password_reset (
    account_id INTEGER PRIMARY KEY,
    code_hash TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    sent_at TEXT NOT NULL,
    attempts INTEGER NOT NULL DEFAULT 0,
    FOREIGN KEY (account_id)
        REFERENCES accounts(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS student_activation (
    student_id INTEGER PRIMARY KEY,
    email TEXT NOT NULL COLLATE NOCASE,
    token_hash TEXT NOT NULL UNIQUE,
    expires_at TEXT NOT NULL,
    FOREIGN KEY (student_id)
        REFERENCES student(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS admin(
    id INTEGER PRIMARY KEY,
    FOREIGN KEY (id) REFERENCES accounts(id)
);

--Login Sessions
CREATE TABLE IF NOT EXISTS sessions(
    token_hash TEXT PRIMARY KEY,
    user_id INTEGER NOT NULL UNIQUE REFERENCES accounts(id) ON DELETE CASCADE,
    expires TEXT NOT NULL
);

-- Teacher Account
CREATE TABLE IF NOT EXISTS teacher(
    id INTEGER PRIMARY KEY,
    first_name VARCHAR(70) NOT NULL,
    middle_name VARCHAR(70),
    last_name VARCHAR(70) NOT NULL,
    account_id INTEGER NOT NULL REFERENCES accounts(id)
);

-- Student Account
CREATE TABLE IF NOT EXISTS student(
    id INTEGER PRIMARY KEY,
    first_name VARCHAR(70) NOT NULL,
    middle_name VARCHAR(70),
    last_name VARCHAR(70) NOT NULL,
    email VARCHAR(255) COLLATE NOCASE UNIQUE,
    account_id INTEGER REFERENCES accounts(id),
    active TINYINT NOT NULL DEFAULT 0
    CHECK (active = 0 OR account_id IS NOT NULL)
);

-- Prevent multiple profiles from sharing one account.
CREATE UNIQUE INDEX IF NOT EXISTS unique_teacher_account
ON teacher (account_id);

CREATE UNIQUE INDEX IF NOT EXISTS unique_student_account
ON student (account_id)
WHERE account_id IS NOT NULL;


--enforce role consistency at database level
-- Prevent non-student accounts from being linked to student profiles.
CREATE TRIGGER IF NOT EXISTS validate_student_account_insert
BEFORE INSERT ON student
WHEN NEW.account_id IS NOT NULL
BEGIN
    SELECT RAISE(ABORT, 'Account must have the STUDENT role')
    WHERE NOT EXISTS (
        SELECT 1 FROM accounts
        WHERE id = NEW.account_id
        AND role = 'STUDENT'
    );
END;

-- Prevent non-teacher accounts from being linked to teacher profiles.
CREATE TRIGGER IF NOT EXISTS validate_teacher_account_insert
BEFORE INSERT ON teacher
BEGIN
    SELECT RAISE(ABORT, 'Account must have the TEACHER role')
    WHERE NOT EXISTS (
        SELECT 1 FROM accounts
        WHERE id = NEW.account_id
        AND role = 'TEACHER'
    );
END;

-- Validate changes to student account links.
CREATE TRIGGER IF NOT EXISTS validate_student_account_update
BEFORE UPDATE OF account_id ON student
WHEN NEW.account_id IS NOT NULL
BEGIN
    SELECT RAISE(ABORT, 'Account must have the STUDENT role')
    WHERE NOT EXISTS (
        SELECT 1 FROM accounts
        WHERE id = NEW.account_id
        AND role = 'STUDENT'
    );
END;

-- Validate changes to teacher account links.
CREATE TRIGGER IF NOT EXISTS validate_teacher_account_update
BEFORE UPDATE OF account_id ON teacher
BEGIN
    SELECT RAISE(ABORT, 'Account must have the TEACHER role')
    WHERE NOT EXISTS (
        SELECT 1 FROM accounts
        WHERE id = NEW.account_id
        AND role = 'TEACHER'
    );
END;

-- Prevent role changes that conflict with linked profiles.
CREATE TRIGGER IF NOT EXISTS validate_account_role_update
BEFORE UPDATE OF role ON accounts
BEGIN
    SELECT RAISE(ABORT, 'Account is linked to a teacher profile')
    WHERE NEW.role != 'TEACHER'
    AND EXISTS (
        SELECT 1 FROM teacher
        WHERE account_id = OLD.id
    );

    SELECT RAISE(ABORT, 'Account is linked to a student profile')
    WHERE NEW.role != 'STUDENT'
    AND EXISTS (
        SELECT 1 FROM student
        WHERE account_id = OLD.id
    );
END;

-- A class that could exist
CREATE TABLE IF NOT EXISTS class(
    id INTEGER PRIMARY KEY,
    name VARCHAR(70) NOT NULL,
    course_id VARCHAR(10) NOT NULL UNIQUE
);

-- A class that is taught
CREATE TABLE IF NOT EXISTS teaching(
    id INTEGER PRIMARY KEY,
    teacher_id BIGINT NOT NULL REFERENCES teacher(id),
    class_id BIGINT NOT NULL REFERENCES class(id),
    semester VARCHAR(8) NOT NULL,
    year INT NOT NULL,
    join_code TEXT -- Secret code in the class invite link. Null = link turned off
);

-- Each invite code opens exactly one class
CREATE UNIQUE INDEX IF NOT EXISTS unique_teaching_join_code
ON teaching (join_code)
WHERE join_code IS NOT NULL;

-- When a class is scheduled to be taught
CREATE TABLE IF NOT EXISTS scheduled(
    id INTEGER PRIMARY KEY,
    teaching_id INTEGER NOT NULL REFERENCES teaching(id),
    date DATE NOT NULL,
    start_time TIME NOT NULL,
    end_time TIME,
    is_cancelled BOOLEAN NOT NULL DEFAULT 0,
    question TEXT -- Exit slip question for this meeting (NULL = the default question)
);

CREATE UNIQUE INDEX IF NOT EXISTS unique_class_meeting
ON scheduled (teaching_id, date, start_time)
WHERE is_cancelled = 0;
-- When a student is enrolled in a course
CREATE TABLE IF NOT EXISTS enrolled(
    teaching_id INTEGER NOT NULL REFERENCES teaching(id),
    student_id INTEGER NOT NULL REFERENCES student(id),
    enrolled_at TEXT DEFAULT NULL,    
    removed_at TEXT DEFAULT NULL,
    PRIMARY KEY (teaching_id, student_id)
);

-- When a class is attended by a student
CREATE TABLE IF NOT EXISTS attendance(
    scheduled_id INTEGER NOT NULL REFERENCES scheduled(id),
    student_id INTEGER NOT NULL REFERENCES student(id),
    check_in_time DATE NOT NULL,
    is_deleted BOOLEAN NOT NULL DEFAULT 0,
    attendance_status TEXT NOT NULL DEFAULT 'Present'
        CHECK (attendance_status IN ('Present', 'Absent', 'Not recorded')),
    PRIMARY KEY (scheduled_id, student_id)
);

-- An NFC tag a teacher uses for check-in
CREATE TABLE IF NOT EXISTS nfc_tag(
    uid VARCHAR(14) PRIMARY KEY,
    teacher_id BIGINT NOT NULL REFERENCES teacher(id),
    last_counter INTEGER NOT NULL DEFAULT 0
);

-- Every NFC tap the app has accepted, so each tap link can only be used once
CREATE TABLE IF NOT EXISTS nfc_tap(
    uid VARCHAR(14) NOT NULL REFERENCES nfc_tag(uid) ON DELETE CASCADE,
    counter INTEGER NOT NULL,
    PRIMARY KEY (uid, counter)
);
  
-- Store student exit slip responses for scheduled classes
CREATE TABLE IF NOT EXISTS exit_slip (
    id INTEGER PRIMARY KEY,
    scheduled_id INTEGER NOT NULL REFERENCES scheduled(id),
    student_id INTEGER NOT NULL REFERENCES student(id),
    question TEXT NOT NULL,
    answer TEXT NOT NULL,
    submitted_at TEXT NOT NULL,
    UNIQUE (scheduled_id, student_id)
);

-- Store account settings
CREATE TABLE IF NOT EXISTS account_settings (
    id INTEGER PRIMARY KEY REFERENCES accounts(id),
    text_size TINYINT DEFAULT 18 
);

-- Store teacher settings
CREATE TABLE IF NOT EXISTS teacher_settings (
    id INTEGER PRIMARY KEY REFERENCES teacher(id),
    ai_api VARCHAR(40),
    ai_provide VARCHAR(20)
);

-- Store student settings
CREATE TABLE IF NOT EXISTS student_settings (
    id INTEGER PRIMARY KEY REFERENCES student(id)
);

-- Stores program settings using key-value
CREATE TABLE IF NOT EXISTS global_settings (
    key VARCHAR(25) PRIMARY KEY,
    value VARCHAR(100) DEFAULT NULL
);
