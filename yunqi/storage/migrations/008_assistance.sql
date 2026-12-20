CREATE TABLE proposal (
    world_id TEXT NOT NULL, id TEXT NOT NULL, contact_id TEXT NOT NULL,
    kind TEXT NOT NULL CHECK(kind IN ('commitment','relation')), body TEXT NOT NULL,
    created_at INTEGER NOT NULL, revision INTEGER NOT NULL DEFAULT 1, PRIMARY KEY(world_id,id),
    FOREIGN KEY(world_id,contact_id) REFERENCES contact(world_id,id)
);
CREATE INDEX pending_proposal ON proposal(world_id,contact_id,created_at DESC);
CREATE TABLE cycle (
    world_id TEXT NOT NULL REFERENCES world(id), kind TEXT NOT NULL, next_at INTEGER NOT NULL,
    attempts INTEGER NOT NULL DEFAULT 0, PRIMARY KEY(world_id,kind)
);
CREATE INDEX next_cycle ON cycle(next_at);
CREATE TABLE service_setting (
    world_id TEXT NOT NULL REFERENCES world(id), kind TEXT NOT NULL, fields TEXT NOT NULL,
    revision INTEGER NOT NULL, PRIMARY KEY(world_id,kind)
);
ALTER TABLE mapping ADD COLUMN code TEXT;
ALTER TABLE mapping ADD COLUMN created_at INTEGER;
ALTER TABLE mapping ADD COLUMN revision INTEGER NOT NULL DEFAULT 1;
CREATE UNIQUE INDEX mapping_code ON mapping(code);
