-- A local dry-run receipt contains no content, platform identifiers or single-use grants.
CREATE TABLE simulation_receipt (
 world_id TEXT NOT NULL, job_id TEXT NOT NULL, policy_version INTEGER NOT NULL,
 at INTEGER NOT NULL, planned TEXT NOT NULL CHECK(planned IN ('reviewed','generate','permit')),
 attachment INTEGER NOT NULL CHECK(attachment IN (0,1)), mention INTEGER NOT NULL CHECK(mention IN (0,1)),
 PRIMARY KEY(world_id,job_id), FOREIGN KEY(world_id,job_id) REFERENCES job(world_id,id)
);
