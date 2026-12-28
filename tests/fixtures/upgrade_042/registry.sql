-- The two tables the 0.4.2 hook reads, dumped from an index built by FSR 0.4.2 (a7e1d30).
-- Manifests are emptied: the hook does not read them.
CREATE TABLE capabilities(
 id TEXT PRIMARY KEY,name TEXT NOT NULL,kind TEXT NOT NULL,scope TEXT NOT NULL,
 source_revision TEXT,state TEXT NOT NULL,status TEXT NOT NULL DEFAULT 'enabled',
 reason TEXT NOT NULL DEFAULT '',manifest TEXT NOT NULL,entry_file TEXT NOT NULL) STRICT;
CREATE VIRTUAL TABLE capability_fts USING fts5(
 capability_id UNINDEXED,description,capabilities,use_when,aliases,technologies,
 tokenize='porter unicode61');
INSERT INTO capabilities VALUES('74d14be54bab3ce4bc8c7bb0','alpha-deploy','skill','3e92f9336b5cb4ec57845114','1c027c141c5da5e0f05199b93430839dbc3967cbf50e604a0d2ca26265247251','validated','enabled','','{}','SKILL.md');
INSERT INTO capability_fts VALUES('74d14be54bab3ce4bc8c7bb0','alpha deploy the kubernetes ingress manifest to staging cluster safely','read alpha deploy the kubernetes ingress manifest to staging cluster safely','alpha deploy the kubernetes ingress manifest to staging cluster safely','alpha deploy','');
