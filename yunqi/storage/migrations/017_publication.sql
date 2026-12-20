-- An external draft is addressed to one verified persona, adapter and login.
ALTER TABLE draft ADD COLUMN publisher_key TEXT NOT NULL DEFAULT '';
CREATE TABLE draft_image (
    world_id TEXT NOT NULL,
    draft_id TEXT NOT NULL,
    position INTEGER NOT NULL CHECK(position BETWEEN 2 AND 9),
    asset_id TEXT NOT NULL,
    asset_version INTEGER NOT NULL CHECK(asset_version > 0),
    PRIMARY KEY(world_id,draft_id,position),
    UNIQUE(world_id,draft_id,asset_id),
    FOREIGN KEY(world_id,draft_id) REFERENCES draft(world_id,id) ON DELETE CASCADE,
    FOREIGN KEY(world_id,asset_id) REFERENCES asset(world_id,id)
);
CREATE INDEX draft_image_asset ON draft_image(world_id,asset_id);
-- Legacy approvals carry no account choice. Keep the contents for explicit review.
DELETE FROM approval WHERE (world_id,draft_id) IN (
    SELECT world_id,id FROM draft WHERE target!='wall' AND state IN ('approved','scheduled')
);
UPDATE draft SET state='draft',revision=revision+1
WHERE target!='wall' AND state IN ('approved','scheduled');
