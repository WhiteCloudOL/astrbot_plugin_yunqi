-- 每个请求只记一次实耗。各级配额只记归属和预留。
CREATE TABLE usage_request (
 id TEXT PRIMARY KEY NOT NULL, world_id TEXT NOT NULL REFERENCES world(id), audience_id TEXT, module TEXT NOT NULL,
 provider_id TEXT NOT NULL, model TEXT NOT NULL, started_at INTEGER NOT NULL,
 state TEXT NOT NULL CHECK(state IN('reserved','settled','unknown','released')),
 input_tokens INTEGER CHECK(input_tokens>=0), cached INTEGER CHECK(cached>=0 AND cached<=input_tokens),
 output_tokens INTEGER CHECK(output_tokens>=0),
 FOREIGN KEY(world_id,audience_id) REFERENCES audience(world_id,id)
);
CREATE INDEX usage_period ON usage_request(world_id,started_at,module);
CREATE TABLE quota_bucket (
 id TEXT PRIMARY KEY NOT NULL, scope_key TEXT NOT NULL, period_start INTEGER NOT NULL,
 max_tokens INTEGER CHECK(max_tokens>=0), used INTEGER NOT NULL DEFAULT 0 CHECK(used>=0),
 reserved INTEGER NOT NULL DEFAULT 0 CHECK(reserved>=0), UNIQUE(scope_key,period_start)
);
CREATE TABLE quota_hold (
 request_id TEXT NOT NULL REFERENCES usage_request(id), bucket_id TEXT NOT NULL REFERENCES quota_bucket(id),
 reserved INTEGER NOT NULL CHECK(reserved>=0), PRIMARY KEY(request_id,bucket_id)
);
CREATE INDEX hold_bucket ON quota_hold(bucket_id,request_id);
CREATE TABLE config_version (
 world_id TEXT NOT NULL REFERENCES world(id), namespace TEXT NOT NULL, revision INTEGER NOT NULL,
 schema_version INTEGER NOT NULL, config_json TEXT NOT NULL, applied_at INTEGER NOT NULL,
 PRIMARY KEY(world_id,namespace,revision)
);
