BEGIN IMMEDIATE;
CREATE TABLE IF NOT EXISTS model_comparisons (
    comparison_id TEXT PRIMARY KEY,
    source_id TEXT NOT NULL,
    content TEXT NOT NULL
);
CREATE TRIGGER IF NOT EXISTS model_comparisons_no_delete BEFORE DELETE ON model_comparisons
BEGIN SELECT RAISE(ABORT, 'model comparison reports are immutable'); END;
CREATE TRIGGER IF NOT EXISTS model_comparisons_no_update BEFORE UPDATE ON model_comparisons
BEGIN SELECT RAISE(ABORT, 'model comparison reports are immutable'); END;
PRAGMA user_version = 15;
COMMIT;
