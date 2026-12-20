-- Retain the calendar date of each request after its input is cleared.
ALTER TABLE background_task ADD COLUMN plan_day TEXT NOT NULL DEFAULT '';
ALTER TABLE background_task ADD COLUMN plan_zone TEXT NOT NULL DEFAULT '';
ALTER TABLE background_task ADD COLUMN plan_auto INTEGER NOT NULL DEFAULT 0;
UPDATE background_task SET plan_day=coalesce(json_extract(result,'$.date'),''),
 plan_zone=coalesce((SELECT timezone FROM world WHERE id=world_id),''),
 plan_auto=coalesce(json_extract(payload,'$.auto'),0) WHERE kind='plan';
UPDATE background_task SET state='cancelled',reason='policy_changed',payload='{}',revision=revision+1
 WHERE kind='plan' AND plan_auto=1 AND plan_day='' AND state='ready';
CREATE INDEX daily_plan_tasks ON background_task(world_id,kind,plan_day,plan_zone,state,created_at);

-- Manual edits and unverified legacy entries are protected from replacement.
ALTER TABLE life_event ADD COLUMN generated INTEGER NOT NULL DEFAULT 0 CHECK(generated IN (0,1));
UPDATE life_event SET generated=1 WHERE EXISTS (
 SELECT 1 FROM audit a WHERE a.world_id=life_event.world_id AND a.subject=life_event.id
 AND a.action='event.planned' AND a.actor='system'
 AND NOT EXISTS (SELECT 1 FROM audit b WHERE b.world_id=a.world_id AND b.subject=a.subject
 AND b.id>a.id AND b.actor='admin' AND b.action LIKE 'event.%')
);
INSERT INTO cycle SELECT world_id,'refresh',0,0 FROM binding_head WHERE state='active'
 ON CONFLICT(world_id,kind) DO UPDATE SET next_at=0;
