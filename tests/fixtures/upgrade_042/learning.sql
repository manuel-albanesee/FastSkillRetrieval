-- reviews.sqlite3 as fsr-learning.cjs created it in 0.4.2.
CREATE TABLE IF NOT EXISTS cases(id TEXT PRIMARY KEY, session TEXT, mode TEXT, state TEXT,
        dossier TEXT, reviewer TEXT, card TEXT, verdict TEXT, source TEXT);
CREATE TABLE IF NOT EXISTS automatic_reviews(case_id TEXT PRIMARY KEY, verdict TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS review_models(case_id TEXT PRIMARY KEY, resolved TEXT, models_used TEXT);
CREATE TABLE IF NOT EXISTS drafts(case_id TEXT PRIMARY KEY, token TEXT, verdict TEXT);
