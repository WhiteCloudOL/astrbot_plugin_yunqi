-- Proposals for future outcomes stay separate from immutable character facts.
CREATE TABLE life_step (
 world_id TEXT NOT NULL, event_id TEXT NOT NULL, proposal TEXT NOT NULL CHECK(json_valid(proposal)),
 phase TEXT NOT NULL CHECK(phase IN ('future','applied','blocked','superseded')),
 PRIMARY KEY(world_id,event_id),
 FOREIGN KEY(world_id,event_id) REFERENCES life_event(world_id,id) ON DELETE CASCADE
);
-- An event may be worth sharing even when no recipient is appropriate.
CREATE TABLE share_intent (
 world_id TEXT NOT NULL,event_id TEXT NOT NULL,event_version INTEGER NOT NULL,
 created_at INTEGER NOT NULL, expires_at INTEGER NOT NULL, next_at INTEGER,
 decision TEXT NOT NULL CHECK(decision IN ('consider','wait','offer','next_chat','drop')),
 reason TEXT NOT NULL,job_id TEXT, evidence TEXT NOT NULL DEFAULT '[]' CHECK(json_valid(evidence)),
 PRIMARY KEY(world_id,event_id,event_version),
 FOREIGN KEY(world_id,event_id) REFERENCES life_event(world_id,id) ON DELETE CASCADE,
 FOREIGN KEY(world_id,job_id) REFERENCES job(world_id,id)
);
CREATE INDEX intent_due ON share_intent(next_at,world_id) WHERE next_at IS NOT NULL;
CREATE INDEX intent_history ON share_intent(world_id,created_at DESC,event_id);
CREATE UNIQUE INDEX intent_candidate ON share_intent(world_id,job_id) WHERE job_id IS NOT NULL;
CREATE TABLE audience_experience (
 world_id TEXT NOT NULL,contact_id TEXT NOT NULL,project_id TEXT NOT NULL,
 role TEXT NOT NULL CHECK(role IN ('interested','participant','responded','declined')),
 updated_at INTEGER NOT NULL, PRIMARY KEY(world_id,contact_id,project_id),
 FOREIGN KEY(world_id,contact_id) REFERENCES contact(world_id,id),
 FOREIGN KEY(world_id,project_id) REFERENCES project(world_id,id)
);
CREATE INDEX experience_subject ON audience_experience(world_id,project_id,updated_at DESC);
CREATE TABLE diary_fact (
 world_id TEXT NOT NULL,note_id TEXT NOT NULL,event_id TEXT NOT NULL,event_version INTEGER NOT NULL,
 PRIMARY KEY(world_id,note_id,event_id),
 FOREIGN KEY(world_id,note_id) REFERENCES life_note(world_id,id) ON DELETE CASCADE,
 FOREIGN KEY(world_id,event_id) REFERENCES life_event(world_id,id)
);
CREATE INDEX air_feedback ON observation(world_id,contact_id,at DESC) WHERE feedback IS NOT NULL;
CREATE INDEX group_invites ON policy(world_id,action,audience_id) WHERE effect='allow' AND person_id IS NULL;
CREATE INDEX candidate_subject_fact ON candidate(world_id,event_id,contact_id);
CREATE INDEX fact_by_audience ON audience_progress(world_id,audience_id,updated_at DESC);
CREATE INDEX prior_topic ON submission(world_id,contact_id,topic_key,at DESC);
CREATE INDEX planner_jobs ON background_task(world_id,kind,created_at DESC);
CREATE INDEX planner_notes ON life_note(world_id,ref,kind,at DESC);
CREATE INDEX event_parent ON event_dependency(world_id,depends_on);
CREATE INDEX dormant_projects ON project(world_id,state,updated_at);
-- Recompute planning alarms only on configuration, scope or authorization changes.
CREATE TRIGGER life_scope AFTER INSERT ON world_settings
BEGIN
 INSERT INTO cycle VALUES(NEW.world_id,'refresh',0,0) ON CONFLICT(world_id,kind) DO NOTHING;
END;
-- Permission, contact, binding and world edits all advance security_version.
-- Do not let an outer UPSERT override the trigger's conflict policy.
CREATE TRIGGER life_changed AFTER UPDATE OF security_version,settings ON world_settings
WHEN NEW.security_version!=OLD.security_version OR NEW.settings!=OLD.settings
BEGIN
 INSERT INTO cycle VALUES(NEW.world_id,'refresh',0,0) ON CONFLICT(world_id,kind) DO NOTHING;
END;
CREATE TRIGGER life_prefs AFTER INSERT ON install_preferences
BEGIN
 INSERT INTO cycle SELECT world_id,'refresh',0,0 FROM binding_head WHERE state='active'
 ON CONFLICT(world_id,kind) DO NOTHING;
END;
CREATE TRIGGER life_permits AFTER UPDATE OF permits ON control
WHEN NEW.permits!=OLD.permits
BEGIN
 INSERT INTO cycle SELECT world_id,'refresh',0,0 FROM binding_head WHERE state='active'
 ON CONFLICT(world_id,kind) DO NOTHING;
END;
-- Expired task inputs from older builds must not keep private rendering instructions.
UPDATE background_task SET payload='{}' WHERE state IN ('unknown','cancelled','failed','done') AND payload<>'{}';
