-- SQLite 试验基线。迁移器负责事务及版本表。时间字段统一为 UTC Unix 秒。
CREATE TABLE world (
 id TEXT PRIMARY KEY NOT NULL, platform TEXT NOT NULL, adapter TEXT NOT NULL,
 bot_profile TEXT NOT NULL, persona_slot TEXT NOT NULL, world_key TEXT NOT NULL,
 timezone TEXT NOT NULL, revision INTEGER NOT NULL DEFAULT 1 CHECK(revision>0),
 UNIQUE(platform,adapter,bot_profile,persona_slot,world_key)
);
CREATE TABLE person (
 world_id TEXT NOT NULL REFERENCES world(id), id TEXT NOT NULL, account_id TEXT NOT NULL,
 display_name TEXT NOT NULL, PRIMARY KEY(world_id,id), UNIQUE(world_id,account_id)
);
CREATE TABLE audience (
 world_id TEXT NOT NULL REFERENCES world(id), id TEXT NOT NULL, umo TEXT NOT NULL,
 kind TEXT NOT NULL CHECK(kind IN ('private','group')), group_id TEXT, private_person TEXT,
 PRIMARY KEY(world_id,id), UNIQUE(world_id,umo),
 FOREIGN KEY(world_id,private_person) REFERENCES person(world_id,id),
 CHECK((kind='private' AND private_person IS NOT NULL AND group_id IS NULL)
    OR (kind='group' AND group_id IS NOT NULL AND private_person IS NULL))
);
CREATE INDEX audience_group ON audience(world_id,group_id);
CREATE TABLE membership (
 world_id TEXT NOT NULL, audience_id TEXT NOT NULL, person_id TEXT NOT NULL, local_name TEXT,
 active INTEGER NOT NULL DEFAULT 1 CHECK(active IN(0,1)),
 PRIMARY KEY(world_id,audience_id,person_id),
 FOREIGN KEY(world_id,audience_id) REFERENCES audience(world_id,id),
 FOREIGN KEY(world_id,person_id) REFERENCES person(world_id,id)
);
CREATE INDEX memberships_person ON membership(world_id,person_id,audience_id);
CREATE TRIGGER private_member BEFORE INSERT ON membership
WHEN EXISTS (SELECT 1 FROM audience a WHERE a.world_id=NEW.world_id AND a.id=NEW.audience_id
 AND a.kind='private' AND a.private_person<>NEW.person_id)
BEGIN SELECT RAISE(ABORT,'private recipient mismatch'); END;
CREATE TRIGGER membership_keys BEFORE UPDATE OF world_id,audience_id,person_id ON membership
BEGIN SELECT RAISE(ABORT,'immutable membership key'); END;
CREATE TRIGGER audience_keys BEFORE UPDATE OF world_id,id,umo,kind,group_id,private_person ON audience
BEGIN SELECT RAISE(ABORT,'immutable audience binding'); END;
CREATE TABLE relationship (
 world_id TEXT NOT NULL, audience_id TEXT NOT NULL, person_id TEXT NOT NULL,
 template TEXT NOT NULL, familiarity INTEGER NOT NULL CHECK(familiarity BETWEEN 0 AND 100),
 trust INTEGER NOT NULL CHECK(trust BETWEEN 0 AND 100), shared INTEGER NOT NULL CHECK(shared BETWEEN 0 AND 100),
 stage TEXT NOT NULL, locked INTEGER NOT NULL DEFAULT 0 CHECK(locked IN(0,1)), revision INTEGER NOT NULL DEFAULT 1,
 PRIMARY KEY(world_id,audience_id,person_id),
 FOREIGN KEY(world_id,audience_id,person_id) REFERENCES membership(world_id,audience_id,person_id)
);
CREATE TABLE policy (
 world_id TEXT NOT NULL REFERENCES world(id), id TEXT NOT NULL, audience_id TEXT, person_id TEXT,
 action TEXT NOT NULL, effect TEXT NOT NULL CHECK(effect IN('allow','deny')),
 expires_at INTEGER, revision INTEGER NOT NULL DEFAULT 1, PRIMARY KEY(world_id,id),
 FOREIGN KEY(world_id,audience_id) REFERENCES audience(world_id,id),
 FOREIGN KEY(world_id,person_id) REFERENCES person(world_id,id),
 FOREIGN KEY(world_id,audience_id,person_id) REFERENCES membership(world_id,audience_id,person_id)
);
-- NULL 代表未限定该轴。继承用无记录表示。避免各引擎对 NULL 唯一性的不同解释。
CREATE UNIQUE INDEX policy_world ON policy(world_id,action) WHERE audience_id IS NULL AND person_id IS NULL;
CREATE UNIQUE INDEX policy_aud ON policy(world_id,audience_id,action) WHERE audience_id IS NOT NULL AND person_id IS NULL;
CREATE UNIQUE INDEX policy_person ON policy(world_id,person_id,action) WHERE audience_id IS NULL AND person_id IS NOT NULL;
CREATE UNIQUE INDEX policy_member ON policy(world_id,audience_id,person_id,action) WHERE audience_id IS NOT NULL AND person_id IS NOT NULL;
CREATE TABLE life_event (
 world_id TEXT NOT NULL REFERENCES world(id), id TEXT NOT NULL, project_id TEXT, milestone TEXT NOT NULL,
 starts_at INTEGER NOT NULL, ends_at INTEGER, status TEXT NOT NULL, visibility TEXT NOT NULL,
 revision INTEGER NOT NULL DEFAULT 1, PRIMARY KEY(world_id,id), CHECK(ends_at IS NULL OR ends_at>starts_at)
);
CREATE INDEX life_timeline ON life_event(world_id,starts_at DESC,id DESC);
CREATE TABLE audience_progress (
 world_id TEXT NOT NULL, audience_id TEXT NOT NULL, event_id TEXT NOT NULL, stage TEXT NOT NULL,
 updated_at INTEGER NOT NULL, PRIMARY KEY(world_id,audience_id,event_id),
 FOREIGN KEY(world_id,audience_id) REFERENCES audience(world_id,id),
 FOREIGN KEY(world_id,event_id) REFERENCES life_event(world_id,id)
);
-- 云笺任务不存摘要、确认语、ref、binding、handle、游标、消息正文或运行期事件。
CREATE TABLE job (
 world_id TEXT NOT NULL, id TEXT NOT NULL, audience_id TEXT NOT NULL,
 origin TEXT NOT NULL CHECK(origin IN('life','subscription','yunjian')),
 dedup_key TEXT NOT NULL, state TEXT NOT NULL CHECK(state IN('waiting','ready','running','prepared','submitted','unknown','cancelled','expired','reconfirm','done')),
 next_at INTEGER NOT NULL, expires_at INTEGER NOT NULL, lease_until INTEGER, worker_id TEXT,
 revision INTEGER NOT NULL DEFAULT 1, PRIMARY KEY(world_id,id),
 FOREIGN KEY(world_id,audience_id) REFERENCES audience(world_id,id),
 UNIQUE(world_id,audience_id,dedup_key), CHECK(next_at<expires_at)
);
CREATE TRIGGER followup_private BEFORE INSERT ON job
WHEN NEW.origin='yunjian' AND NOT EXISTS(SELECT 1 FROM audience a WHERE a.world_id=NEW.world_id AND a.id=NEW.audience_id AND a.kind='private')
BEGIN SELECT RAISE(ABORT,'private follow-up only'); END;
CREATE TRIGGER job_keys BEFORE UPDATE OF world_id,id,audience_id,origin,dedup_key ON job
BEGIN SELECT RAISE(ABORT,'immutable job binding'); END;
CREATE INDEX due_jobs ON job(next_at,world_id,id) WHERE state='ready';
CREATE INDEX job_aud ON job(world_id,audience_id,next_at,id);
CREATE INDEX expired_leases ON job(lease_until) WHERE state='running';
CREATE TABLE outbox (
 world_id TEXT NOT NULL, job_id TEXT NOT NULL, phase TEXT NOT NULL CHECK(phase IN('intent','submitted','confirmed','failed','unknown','blocked')),
 changed_at INTEGER NOT NULL, receipt_id TEXT, PRIMARY KEY(world_id,job_id),
 FOREIGN KEY(world_id,job_id) REFERENCES job(world_id,id)
);
CREATE TABLE decision_log (
 world_id TEXT NOT NULL, id TEXT NOT NULL, job_id TEXT NOT NULL, at INTEGER NOT NULL, reason_code TEXT NOT NULL,
 policy_revision INTEGER NOT NULL, PRIMARY KEY(world_id,id),
 FOREIGN KEY(world_id,job_id) REFERENCES job(world_id,id)
);
CREATE INDEX decision_job ON decision_log(world_id,job_id,at,id);
