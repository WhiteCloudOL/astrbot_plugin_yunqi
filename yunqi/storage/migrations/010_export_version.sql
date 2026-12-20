-- Snapshot version used to validate a long-running archive build in a short write transaction.
ALTER TABLE world_settings ADD COLUMN export_version INTEGER NOT NULL DEFAULT 1;
CREATE TRIGGER export_project_insert AFTER INSERT ON project
BEGIN
  UPDATE world_settings SET export_version=export_version+1 WHERE world_id=NEW.world_id;
END;
CREATE TRIGGER export_project_update AFTER UPDATE ON project
BEGIN
  UPDATE world_settings SET export_version=export_version+1 WHERE world_id=NEW.world_id;
END;
CREATE TRIGGER export_project_delete AFTER DELETE ON project
BEGIN
  UPDATE world_settings SET export_version=export_version+1 WHERE world_id=OLD.world_id;
END;
CREATE TRIGGER export_life_event_insert AFTER INSERT ON life_event
BEGIN
  UPDATE world_settings SET export_version=export_version+1 WHERE world_id=NEW.world_id;
END;
CREATE TRIGGER export_life_event_update AFTER UPDATE ON life_event
BEGIN
  UPDATE world_settings SET export_version=export_version+1 WHERE world_id=NEW.world_id;
END;
CREATE TRIGGER export_life_event_delete AFTER DELETE ON life_event
BEGIN
  UPDATE world_settings SET export_version=export_version+1 WHERE world_id=OLD.world_id;
END;
CREATE TRIGGER export_life_note_insert AFTER INSERT ON life_note
BEGIN
  UPDATE world_settings SET export_version=export_version+1 WHERE world_id=NEW.world_id;
END;
CREATE TRIGGER export_life_note_update AFTER UPDATE ON life_note
BEGIN
  UPDATE world_settings SET export_version=export_version+1 WHERE world_id=NEW.world_id;
END;
CREATE TRIGGER export_life_note_delete AFTER DELETE ON life_note
BEGIN
  UPDATE world_settings SET export_version=export_version+1 WHERE world_id=OLD.world_id;
END;
CREATE TRIGGER export_asset_insert AFTER INSERT ON asset
BEGIN
  UPDATE world_settings SET export_version=export_version+1 WHERE world_id=NEW.world_id;
END;
CREATE TRIGGER export_asset_update AFTER UPDATE ON asset
BEGIN
  UPDATE world_settings SET export_version=export_version+1 WHERE world_id=NEW.world_id;
END;
CREATE TRIGGER export_asset_delete AFTER DELETE ON asset
BEGIN
  UPDATE world_settings SET export_version=export_version+1 WHERE world_id=OLD.world_id;
END;
CREATE TRIGGER export_book_insert AFTER INSERT ON book
BEGIN
  UPDATE world_settings SET export_version=export_version+1 WHERE world_id=NEW.world_id;
END;
CREATE TRIGGER export_book_update AFTER UPDATE ON book
BEGIN
  UPDATE world_settings SET export_version=export_version+1 WHERE world_id=NEW.world_id;
END;
CREATE TRIGGER export_book_delete AFTER DELETE ON book
BEGIN
  UPDATE world_settings SET export_version=export_version+1 WHERE world_id=OLD.world_id;
END;
CREATE TRIGGER export_template_revision_insert AFTER INSERT ON template_revision
BEGIN
  UPDATE world_settings SET export_version=export_version+1 WHERE world_id=NEW.world_id;
END;
CREATE TRIGGER export_template_revision_update AFTER UPDATE ON template_revision
BEGIN
  UPDATE world_settings SET export_version=export_version+1 WHERE world_id=NEW.world_id;
END;
CREATE TRIGGER export_template_revision_delete AFTER DELETE ON template_revision
BEGIN
  UPDATE world_settings SET export_version=export_version+1 WHERE world_id=OLD.world_id;
END;
CREATE TRIGGER export_draft_insert AFTER INSERT ON draft
BEGIN
  UPDATE world_settings SET export_version=export_version+1 WHERE world_id=NEW.world_id;
END;
CREATE TRIGGER export_draft_update AFTER UPDATE ON draft
BEGIN
  UPDATE world_settings SET export_version=export_version+1 WHERE world_id=NEW.world_id;
END;
CREATE TRIGGER export_draft_delete AFTER DELETE ON draft
BEGIN
  UPDATE world_settings SET export_version=export_version+1 WHERE world_id=OLD.world_id;
END;
