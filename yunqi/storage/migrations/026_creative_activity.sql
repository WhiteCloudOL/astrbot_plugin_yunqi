CREATE TABLE creative_activity (
    world_id TEXT NOT NULL,
    event_id TEXT NOT NULL,
    kind TEXT NOT NULL CHECK(kind IN ('images','moment')),
    created_at INTEGER NOT NULL,
    PRIMARY KEY(world_id,event_id,kind),
    FOREIGN KEY(world_id,event_id) REFERENCES life_event(world_id,id) ON DELETE CASCADE
);
CREATE INDEX creative_activity_day ON creative_activity(world_id,kind,created_at);
CREATE TABLE creative_post (
    world_id TEXT NOT NULL,
    draft_id TEXT NOT NULL,
    contact_id TEXT,
    automatic INTEGER NOT NULL CHECK(automatic IN (0,1)),
    PRIMARY KEY(world_id,draft_id),
    FOREIGN KEY(world_id,draft_id) REFERENCES draft(world_id,id) ON DELETE CASCADE
);
CREATE TRIGGER role_life_character_work_added AFTER INSERT ON asset
WHEN NEW.visibility='character' AND NEW.source IN ('generate','edit') AND NEW.contact_id IS NULL
BEGIN
 INSERT OR IGNORE INTO role_life_sync(world_id,kind,local_id) VALUES(NEW.world_id,'work',NEW.id);
END;
CREATE TRIGGER role_life_character_work_changed AFTER UPDATE ON asset
WHEN NEW.visibility='character' AND NEW.source IN ('generate','edit') AND NEW.contact_id IS NULL
BEGIN
 INSERT OR IGNORE INTO role_life_sync(world_id,kind,local_id) VALUES(NEW.world_id,'work',NEW.id);
END;
