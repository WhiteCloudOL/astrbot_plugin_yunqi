-- Keep learning provenance separate from user-editable entries.
CREATE TABLE phrase_meta (
 world_id TEXT NOT NULL, phrase_id TEXT NOT NULL, triggers TEXT NOT NULL DEFAULT '[]',
 review TEXT NOT NULL DEFAULT 'pending', review_note TEXT NOT NULL DEFAULT '',
 reviewed_at INTEGER NOT NULL DEFAULT 0, hits INTEGER NOT NULL DEFAULT 0,
 last_hit INTEGER NOT NULL DEFAULT 0, canonical TEXT NOT NULL DEFAULT '',
 PRIMARY KEY(world_id,phrase_id),
 FOREIGN KEY(world_id,phrase_id) REFERENCES phrase(world_id,id) ON DELETE CASCADE
);
CREATE INDEX phrase_canonical ON phrase_meta(world_id,canonical) WHERE canonical<>'';
INSERT INTO phrase_meta(world_id,phrase_id,review,reviewed_at)
SELECT world_id,id,CASE WHEN state='pending' THEN 'pending' ELSE 'human' END,
 CASE WHEN state='pending' THEN 0 ELSE at END FROM phrase;
CREATE INDEX evidence_age ON evidence_link(world_id,at DESC);
CREATE INDEX phrase_recent ON phrase(world_id,at DESC,id DESC);

-- A generation counter invalidates the per-audience matcher, including after bulk purges.
CREATE TABLE phrase_generation (
 world_id TEXT NOT NULL, audience_id TEXT NOT NULL, generation INTEGER NOT NULL DEFAULT 1, last_style INTEGER NOT NULL DEFAULT 0,
 PRIMARY KEY(world_id,audience_id),
 FOREIGN KEY(world_id,audience_id) REFERENCES audience(world_id,id) ON DELETE CASCADE
);
INSERT INTO phrase_generation(world_id,audience_id) SELECT DISTINCT world_id,audience_id FROM phrase;
CREATE TRIGGER phrase_insert AFTER INSERT ON phrase BEGIN
 INSERT INTO phrase_generation(world_id,audience_id) VALUES(NEW.world_id,NEW.audience_id)
 ON CONFLICT(world_id,audience_id) DO UPDATE SET generation=generation+1;
END;
CREATE TRIGGER phrase_update AFTER UPDATE ON phrase BEGIN
 INSERT INTO phrase_generation(world_id,audience_id) VALUES(NEW.world_id,NEW.audience_id)
 ON CONFLICT(world_id,audience_id) DO UPDATE SET generation=generation+1;
END;
CREATE TRIGGER phrase_delete AFTER DELETE ON phrase BEGIN
 UPDATE phrase_generation SET generation=generation+1
 WHERE world_id=OLD.world_id AND audience_id=OLD.audience_id;
END;

-- Adopt the new learning default only for unedited roles with no previous override.
UPDATE world_settings SET settings=json_set(settings,'$.features',json('["learning"]')),
security_version=security_version+1
WHERE world_id IN (SELECT id FROM world WHERE revision=1)
 AND json_array_length(settings,'$.features')=0
 AND NOT EXISTS (SELECT 1 FROM control WHERE json_type(permits,'$.role_defaults') IS NOT NULL)
 AND NOT EXISTS (SELECT 1 FROM audit a WHERE a.world_id=world_settings.world_id AND a.action IN
 ('settings.change','portable.import','mapping.apply','transfer.staged'))
 AND NOT EXISTS (SELECT 1 FROM json_each(settings,'$.denied') WHERE value IN ('learn','record','reference'));
