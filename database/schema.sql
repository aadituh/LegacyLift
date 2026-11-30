-- Project data from legacylift.models: one project, its source files, and its runs.
-- NeonProjectStore applies this file on startup when DATABASE_URL is set.

CREATE TABLE IF NOT EXISTS projects (
    id text PRIMARY KEY,
    name text NOT NULL,
    created_at timestamptz NOT NULL,
    files_added integer NOT NULL
);

CREATE TABLE IF NOT EXISTS source_files (
    project_id text NOT NULL REFERENCES projects (id) ON DELETE CASCADE,
    id text NOT NULL,
    name text NOT NULL,
    kind text NOT NULL,
    content text NOT NULL,
    position integer NOT NULL,
    PRIMARY KEY (project_id, id)
);

CREATE TABLE IF NOT EXISTS runs (
    project_id text NOT NULL REFERENCES projects (id) ON DELETE CASCADE,
    id text NOT NULL,
    kind text NOT NULL,
    status text NOT NULL,
    created_at timestamptz NOT NULL,
    position integer NOT NULL,
    PRIMARY KEY (project_id, id)
);

CREATE TABLE IF NOT EXISTS converted_files (
    project_id text NOT NULL,
    run_id text NOT NULL,
    position integer NOT NULL,
    source_file_id text NOT NULL,
    source_name text NOT NULL,
    python_name text NOT NULL,
    program_name text NOT NULL,
    python text NOT NULL,
    notes jsonb NOT NULL,
    status text NOT NULL,
    PRIMARY KEY (project_id, run_id, position),
    FOREIGN KEY (project_id, run_id) REFERENCES runs (project_id, id) ON DELETE CASCADE
);

-- Human review: one approve or decline per AI concern. The reviewed Python
-- itself is stored in converted_files on the same human_review run.
CREATE TABLE IF NOT EXISTS review_decisions (
    project_id text NOT NULL,
    run_id text NOT NULL,
    position integer NOT NULL,
    python_name text NOT NULL,
    python_lines jsonb NOT NULL,
    decision text NOT NULL,
    suggestion text,
    PRIMARY KEY (project_id, run_id, position),
    FOREIGN KEY (project_id, run_id) REFERENCES runs (project_id, id) ON DELETE CASCADE
);

-- AI review findings: one row per reviewed program in an ai_review run.
-- matches and concerns are JSON arrays of LineFinding.
CREATE TABLE IF NOT EXISTS file_reviews (
    project_id text NOT NULL,
    run_id text NOT NULL,
    position integer NOT NULL,
    source_name text NOT NULL,
    python_name text NOT NULL,
    matches jsonb NOT NULL,
    concerns jsonb NOT NULL,
    PRIMARY KEY (project_id, run_id, position),
    FOREIGN KEY (project_id, run_id) REFERENCES runs (project_id, id) ON DELETE CASCADE
);

-- Verify results: one COBOL-versus-Python comparison per main program in a verify run.
CREATE TABLE IF NOT EXISTS equivalence_checks (
    project_id text NOT NULL,
    run_id text NOT NULL,
    position integer NOT NULL,
    source_name text NOT NULL,
    python_name text NOT NULL,
    equivalent boolean NOT NULL,
    cobol_stdout text NOT NULL,
    python_stdout text NOT NULL,
    error text,
    diff text NOT NULL,
    PRIMARY KEY (project_id, run_id, position),
    FOREIGN KEY (project_id, run_id) REFERENCES runs (project_id, id) ON DELETE CASCADE
);

-- Analyze results: resolved COPY, CALL, and PERFORM links.
CREATE TABLE IF NOT EXISTS dependency_links (
    project_id text NOT NULL,
    run_id text NOT NULL,
    position integer NOT NULL,
    source text NOT NULL,
    target text NOT NULL,
    kind text NOT NULL,
    line integer NOT NULL,
    PRIMARY KEY (project_id, run_id, position),
    FOREIGN KEY (project_id, run_id) REFERENCES runs (project_id, id) ON DELETE CASCADE
);

-- Analyze results: COPY, CALL, and PERFORM names with no matching file or paragraph.
CREATE TABLE IF NOT EXISTS unresolved_dependencies (
    project_id text NOT NULL,
    run_id text NOT NULL,
    position integer NOT NULL,
    source text NOT NULL,
    name text NOT NULL,
    kind text NOT NULL,
    line integer NOT NULL,
    PRIMARY KEY (project_id, run_id, position),
    FOREIGN KEY (project_id, run_id) REFERENCES runs (project_id, id) ON DELETE CASCADE
);

-- Analyze results: each program's data items and paragraphs, as JSON arrays.
CREATE TABLE IF NOT EXISTS program_summaries (
    project_id text NOT NULL,
    run_id text NOT NULL,
    position integer NOT NULL,
    source_name text NOT NULL,
    program_id text NOT NULL,
    fields jsonb NOT NULL,
    paragraphs jsonb NOT NULL,
    PRIMARY KEY (project_id, run_id, position),
    FOREIGN KEY (project_id, run_id) REFERENCES runs (project_id, id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS project_id_counter (
    singleton boolean PRIMARY KEY DEFAULT TRUE CHECK (singleton),
    last_number integer NOT NULL
);

-- Accounts for POST /api/auth/register. Only the Argon2 hash is stored.
CREATE TABLE IF NOT EXISTS users (
    id uuid PRIMARY KEY,
    email text NOT NULL UNIQUE,
    password_hash text NOT NULL,
    display_name text NOT NULL,
    created_at timestamptz NOT NULL
);

-- Sign-up stores the address lowercase. Reject anything else.
ALTER TABLE users DROP CONSTRAINT IF EXISTS users_email_lowercase;
ALTER TABLE users
  ADD CONSTRAINT users_email_lowercase CHECK (email = lower(email));

ALTER TABLE projects ADD COLUMN IF NOT EXISTS owner_id uuid;
-- Idempotent: NeonProjectStore re-runs this file on every API startup.
-- owner_id is the signed-in account: neon_auth."user".id for a Neon Auth token,
-- or users.id for an API login token. One foreign key cannot reference both
-- tables, so an API account can own a project on the Neon database.
CREATE SCHEMA IF NOT EXISTS neon_auth;

CREATE TABLE IF NOT EXISTS neon_auth."user" (
    id uuid PRIMARY KEY
);

UPDATE projects
SET owner_id = NULL
WHERE owner_id IS NOT NULL
  AND NOT EXISTS (
      SELECT 1 FROM neon_auth."user" AS account WHERE account.id = projects.owner_id
  )
  AND NOT EXISTS (
      SELECT 1 FROM users AS account WHERE account.id = projects.owner_id
  );

ALTER TABLE projects DROP CONSTRAINT IF EXISTS projects_owner_fk;
