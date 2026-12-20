-- Preserve the local calendar day used for each request, including after a time zone change.
ALTER TABLE usage_request ADD COLUMN local_day TEXT;
CREATE INDEX usage_day_by_world ON usage_request(world_id,local_day,category,module);
CREATE INDEX usage_history ON usage_request(world_id,category,started_at DESC,id DESC);
CREATE INDEX note_contact ON life_note(world_id,ref,at DESC) WHERE kind IN ('topic','ritual');
CREATE INDEX inbound_permissions ON policy(world_id,action,person_id,audience_id);
CREATE INDEX candidate_commitment ON candidate(world_id,commitment_id);
CREATE INDEX promise_inbox ON commitment(world_id,contact_id,state);
CREATE INDEX busy_jobs ON job(world_id,audience_id,state);
