-- A primary user's normal life-sharing preference is independent of one-off subscriptions.
ALTER TABLE primary_policy ADD COLUMN proactive INTEGER NOT NULL DEFAULT 1
 CHECK(proactive IN (0,1));

-- Refresh active roles so future shareable activities can be nominated immediately.
INSERT INTO cycle SELECT world_id,'refresh',0,0 FROM binding_head WHERE state='active'
 ON CONFLICT(world_id,kind) DO UPDATE SET next_at=0;
