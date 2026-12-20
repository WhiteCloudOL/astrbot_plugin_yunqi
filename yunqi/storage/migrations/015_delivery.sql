-- An empty override means inheritance. A zero or a false value is a deliberate choice.
CREATE TABLE delivery_settings (
 scope_key TEXT NOT NULL, channel TEXT NOT NULL, world_id TEXT REFERENCES world(id) ON DELETE CASCADE,
 contact_id TEXT, revision INTEGER NOT NULL, profile TEXT NOT NULL CHECK(json_valid(profile)),
 PRIMARY KEY(scope_key,channel), FOREIGN KEY(world_id,contact_id) REFERENCES contact(world_id,id) ON DELETE CASCADE
);
CREATE INDEX delivery_owner ON delivery_settings(world_id,contact_id);

-- Never persist speech input, chat text, file paths, prompts or user-supplied routes here.
CREATE TABLE delivery_plan (
 id TEXT PRIMARY KEY, world_id TEXT NOT NULL, contact_id TEXT NOT NULL, audience_id TEXT NOT NULL,
 channel TEXT NOT NULL, job_id TEXT, epoch INTEGER NOT NULL, policy_version INTEGER NOT NULL,
 profile_version TEXT NOT NULL, created_at INTEGER NOT NULL, updated_at INTEGER NOT NULL,
 chance INTEGER NOT NULL, selected INTEGER NOT NULL CHECK(selected IN (0,1)),
 reason TEXT NOT NULL, state TEXT NOT NULL CHECK(state IN
 ('chosen','ready','sending','submitted','cancelled','failed','partial','unknown','delegated')),
 FOREIGN KEY(world_id,contact_id) REFERENCES contact(world_id,id) ON DELETE CASCADE
);
CREATE INDEX delivery_dates ON delivery_plan(world_id,updated_at);
CREATE INDEX delivery_audience ON delivery_plan(world_id,audience_id,updated_at);
CREATE INDEX delivery_jobs ON delivery_plan(world_id,job_id) WHERE job_id IS NOT NULL;
CREATE INDEX delivery_expiry ON delivery_plan(updated_at);

CREATE TABLE delivery_part (
 plan_id TEXT NOT NULL REFERENCES delivery_plan(id) ON DELETE CASCADE, idx INTEGER NOT NULL,
 kind TEXT NOT NULL, provider TEXT NOT NULL DEFAULT '', state TEXT NOT NULL CHECK(state IN
 ('pending','preparing','submitting','submitted','failed','cancelled','unknown')),
 narration TEXT NOT NULL DEFAULT '', chars INTEGER NOT NULL DEFAULT 0,
 synth_ms INTEGER NOT NULL DEFAULT 0, audio_ms INTEGER NOT NULL DEFAULT 0,
 fallback INTEGER NOT NULL DEFAULT 0, submitted_at INTEGER,
 PRIMARY KEY(plan_id,idx)
);
CREATE INDEX delivery_voice ON delivery_part(plan_id,submitted_at) WHERE kind='voice';
