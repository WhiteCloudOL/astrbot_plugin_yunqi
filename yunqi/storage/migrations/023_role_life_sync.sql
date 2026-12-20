CREATE TABLE role_life_sync (
 world_id TEXT NOT NULL, kind TEXT NOT NULL CHECK(kind IN('event','work','diary')),
 local_id TEXT NOT NULL, source_id TEXT UNIQUE,
 revision INTEGER NOT NULL DEFAULT 0, role TEXT NOT NULL DEFAULT '{}',
 fingerprint TEXT NOT NULL DEFAULT '', action TEXT NOT NULL DEFAULT '',
 state TEXT NOT NULL DEFAULT 'new' CHECK(state IN('new','pending','synced','revoked','local','blocked')),
 receipt TEXT NOT NULL DEFAULT '', attempts INTEGER NOT NULL DEFAULT 0,
 next_at INTEGER NOT NULL DEFAULT 0, generation INTEGER NOT NULL DEFAULT 0,
 suppressed INTEGER NOT NULL DEFAULT 0 CHECK(suppressed IN(0,1)),
 PRIMARY KEY(world_id,kind,local_id)
);
CREATE INDEX role_life_sync_due ON role_life_sync(next_at,world_id,kind,local_id);

CREATE TRIGGER role_life_event_added AFTER INSERT ON life_event
WHEN NEW.status='finished' AND NEW.visibility IN ('character','public')
BEGIN
 INSERT OR IGNORE INTO role_life_sync(world_id,kind,local_id) VALUES(NEW.world_id,'event',NEW.id);
END;

-- The worker rereads current source facts. A change during a request must
-- invalidate its local acknowledgement and schedule another check.
CREATE TRIGGER role_life_event_changed AFTER UPDATE ON life_event
BEGIN
 INSERT OR IGNORE INTO role_life_sync(world_id,kind,local_id)
 SELECT NEW.world_id,'event',NEW.id WHERE NEW.status='finished' AND NEW.visibility IN ('character','public');
 UPDATE role_life_sync SET generation=generation+1,next_at=0,suppressed=0
 WHERE world_id=NEW.world_id AND (
 (kind='event' AND local_id=NEW.id) OR
 (kind='work' AND local_id IN (SELECT id FROM asset WHERE world_id=NEW.world_id AND event_id=NEW.id)) OR
 (kind='diary' AND local_id IN (SELECT note_id FROM diary_fact WHERE world_id=NEW.world_id AND event_id=NEW.id)));
END;
CREATE TRIGGER role_life_event_deleted AFTER DELETE ON life_event
BEGIN
 UPDATE role_life_sync SET generation=generation+1,next_at=0,suppressed=0
 WHERE world_id=OLD.world_id AND kind='event' AND local_id=OLD.id;
END;
CREATE TRIGGER role_life_asset_added AFTER INSERT ON asset
WHEN NEW.visibility='public' AND NEW.source IN ('generate','edit')
BEGIN
 INSERT OR IGNORE INTO role_life_sync(world_id,kind,local_id) VALUES(NEW.world_id,'work',NEW.id);
END;
CREATE TRIGGER role_life_asset_changed AFTER UPDATE ON asset
BEGIN
 INSERT OR IGNORE INTO role_life_sync(world_id,kind,local_id)
 SELECT NEW.world_id,'work',NEW.id WHERE NEW.visibility='public' AND NEW.source IN ('generate','edit');
 UPDATE role_life_sync SET generation=generation+1,next_at=0,suppressed=0
 WHERE world_id=NEW.world_id AND kind='work' AND local_id=NEW.id;
END;
CREATE TRIGGER role_life_asset_deleted AFTER DELETE ON asset
BEGIN
 UPDATE role_life_sync SET generation=generation+1,next_at=0,suppressed=0
 WHERE world_id=OLD.world_id AND kind='work' AND local_id=OLD.id;
END;
CREATE TRIGGER role_life_note_changed AFTER UPDATE ON life_note
BEGIN
 UPDATE role_life_sync SET generation=generation+1,next_at=0,suppressed=0
 WHERE world_id=NEW.world_id AND kind='diary' AND local_id=NEW.id;
END;
CREATE TRIGGER role_life_note_deleted AFTER DELETE ON life_note
BEGIN
 UPDATE role_life_sync SET generation=generation+1,next_at=0,suppressed=0
 WHERE world_id=OLD.world_id AND kind='diary' AND local_id=OLD.id;
END;
CREATE TRIGGER role_life_diary_fact_deleted AFTER DELETE ON diary_fact
BEGIN
 UPDATE role_life_sync SET generation=generation+1,next_at=0,suppressed=0
 WHERE world_id=OLD.world_id AND kind='diary' AND local_id=OLD.note_id;
END;
CREATE TRIGGER role_life_diary_fact_added AFTER INSERT ON diary_fact
BEGIN
 INSERT OR IGNORE INTO role_life_sync(world_id,kind,local_id)
 VALUES(NEW.world_id,'diary',NEW.note_id);
 UPDATE role_life_sync SET generation=generation+1,next_at=0,suppressed=0
 WHERE world_id=NEW.world_id AND kind='diary' AND local_id=NEW.note_id;
END;
CREATE TRIGGER role_life_binding_changed AFTER UPDATE ON binding_head
BEGIN
 UPDATE role_life_sync SET generation=generation+1,next_at=0 WHERE world_id=NEW.world_id;
END;
CREATE TRIGGER role_life_settings_changed AFTER UPDATE OF settings ON world_settings
WHEN json_extract(NEW.settings,'$.features') IS NOT json_extract(OLD.settings,'$.features')
 OR json_extract(NEW.settings,'$.denied') IS NOT json_extract(OLD.settings,'$.denied')
BEGIN
 UPDATE role_life_sync SET generation=generation+1,next_at=0 WHERE world_id=NEW.world_id;
END;
CREATE TRIGGER role_life_timezone_changed AFTER UPDATE OF timezone ON world
WHEN NEW.timezone<>OLD.timezone
BEGIN
 UPDATE role_life_sync SET generation=generation+1,next_at=0 WHERE world_id=NEW.id;
END;
CREATE TRIGGER role_life_global_denials_changed AFTER UPDATE OF permits ON control
WHEN json_extract(NEW.permits,'$.deny') IS NOT json_extract(OLD.permits,'$.deny')
BEGIN
 UPDATE role_life_sync SET generation=generation+1,next_at=0;
END;
