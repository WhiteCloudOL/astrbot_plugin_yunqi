-- Global settings exist before the first conversation. Never put host model credentials here.
CREATE TABLE install_preferences (
 revision INTEGER PRIMARY KEY CHECK(revision>0), schema_version INTEGER NOT NULL,
 settings TEXT NOT NULL CHECK(json_valid(settings)), checksum TEXT NOT NULL, applied_at INTEGER NOT NULL
);
CREATE TABLE config_import (
 mapping_version INTEGER PRIMARY KEY, source_digest TEXT NOT NULL, applied_at INTEGER NOT NULL,
 revision INTEGER NOT NULL REFERENCES install_preferences(revision)
);
CREATE INDEX active_sessions ON route(world_id,epoch,seen_at DESC,umo);
CREATE INDEX audience_person ON audience(world_id,private_person) WHERE kind='private';
CREATE INDEX binding_identity ON binding_revision(host_key,platform,adapter,bot_account,persona_key);
-- A confirmed new record may reuse an old display name while the old record remains isolated.
-- Active and staged identities, and identical stable keys in any live state, still exclude duplicates.
DROP TRIGGER binding_unique_insert;
DROP TRIGGER binding_unique_update;
CREATE TRIGGER binding_unique_insert BEFORE INSERT ON binding_head
WHEN NEW.state<>'retired' AND (NOT EXISTS (SELECT 1 FROM binding_scope WHERE world_id=NEW.world_id)
 OR EXISTS (SELECT 1 FROM live_target b JOIN binding_target n ON n.world_id=NEW.world_id AND n.epoch=NEW.epoch
 WHERE b.world_id<>n.world_id AND (b.host_key,b.platform,b.adapter,b.bot_account,b.group_key)=(n.host_key,n.platform,n.adapter,n.bot_account,n.group_key)
 AND (b.persona_key=n.persona_key OR (b.persona_name=n.persona_name AND b.state<>'review' AND NEW.state<>'review'))))
BEGIN SELECT RAISE(ABORT,'binding conflict'); END;
CREATE TRIGGER binding_unique_update BEFORE UPDATE ON binding_head
WHEN NEW.state<>'retired' AND (NOT EXISTS (SELECT 1 FROM binding_scope WHERE world_id=NEW.world_id)
 OR EXISTS (SELECT 1 FROM live_target b JOIN binding_target n ON n.world_id=NEW.world_id AND n.epoch=NEW.epoch
 WHERE b.world_id<>n.world_id AND (b.host_key,b.platform,b.adapter,b.bot_account,b.group_key)=(n.host_key,n.platform,n.adapter,n.bot_account,n.group_key)
 AND (b.persona_key=n.persona_key OR (b.persona_name=n.persona_name AND b.state<>'review' AND NEW.state<>'review'))))
BEGIN SELECT RAISE(ABORT,'binding conflict'); END;
