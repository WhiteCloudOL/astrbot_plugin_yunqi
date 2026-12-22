-- The latest empty instruction is an explicit return to inheritance.
DELETE FROM template_revision AS t
WHERE revision < (
    SELECT max(revision) FROM template_revision
    WHERE world_id=t.world_id AND scope=t.scope AND slot=t.slot
);
CREATE UNIQUE INDEX current_prompt ON template_revision(world_id,scope,slot);
