-- Retire unreferenced content only after the transaction that removed the last link.
CREATE TABLE pending_file (
 hash TEXT PRIMARY KEY NOT NULL CHECK(length(hash)=64)
);
CREATE INDEX asset_content ON asset(hash) WHERE visibility!='removed';
CREATE TRIGGER retire_asset_update AFTER UPDATE OF hash,visibility ON asset
WHEN length(OLD.hash)=64 AND (NEW.hash!=OLD.hash OR NEW.visibility='removed')
BEGIN
 INSERT OR IGNORE INTO pending_file(hash) VALUES(OLD.hash);
END;
CREATE TRIGGER retire_asset_delete AFTER DELETE ON asset
WHEN length(OLD.hash)=64
BEGIN
 INSERT OR IGNORE INTO pending_file(hash) VALUES(OLD.hash);
END;
CREATE INDEX commitment_candidates ON candidate(world_id,commitment_id) WHERE commitment_id IS NOT NULL;
CREATE INDEX candidate_events ON candidate(world_id,contact_id,event_id) WHERE event_id IS NOT NULL;
CREATE INDEX claim_scope ON job(world_id,audience_id,state) WHERE state IN ('running','prepared');
CREATE INDEX interest_permission ON consent(world_id,purpose,contact_id) WHERE effect='allow';
