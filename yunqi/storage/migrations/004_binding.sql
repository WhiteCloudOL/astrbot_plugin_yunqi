-- world 的旧定位列仅作创建快照。新建世界时 world_key 使用唯一代号。
-- 既有世界需先核对身份，缺少绑定即拒绝路由，绝不猜测。
CREATE TABLE binding_revision (
 world_id TEXT NOT NULL REFERENCES world(id), epoch INTEGER NOT NULL CHECK(epoch>0),
 host_key TEXT NOT NULL, platform TEXT NOT NULL, adapter TEXT NOT NULL, bot_account TEXT NOT NULL,
 persona_key TEXT NOT NULL, persona_name TEXT NOT NULL,
 reason TEXT NOT NULL CHECK(reason IN ('initial','rename','manual','restore')),
 previous_world TEXT, previous_epoch INTEGER, changed_at INTEGER NOT NULL,
 PRIMARY KEY(world_id,epoch), FOREIGN KEY(previous_world,previous_epoch) REFERENCES binding_revision(world_id,epoch),
 CHECK((previous_world IS NULL)=(previous_epoch IS NULL)),
 CHECK(length(host_key)>0 AND length(platform)>0 AND length(adapter)>0 AND length(bot_account)>0 AND length(persona_key)>0 AND length(persona_name)>0)
);
CREATE TABLE binding_head (
 world_id TEXT PRIMARY KEY NOT NULL, epoch INTEGER NOT NULL,
 state TEXT NOT NULL CHECK(state IN ('active','review','paused','retired')),
 FOREIGN KEY(world_id,epoch) REFERENCES binding_revision(world_id,epoch)
);
CREATE VIEW current_binding AS
 SELECT r.*, h.state FROM binding_head h JOIN binding_revision r USING(world_id,epoch);
CREATE TRIGGER binding_unique_insert BEFORE INSERT ON binding_head
WHEN NEW.state<>'retired' AND EXISTS(
 SELECT 1 FROM current_binding b JOIN binding_revision n ON n.world_id=NEW.world_id AND n.epoch=NEW.epoch
 WHERE b.state<>'retired' AND b.world_id<>NEW.world_id AND (b.host_key,b.platform,b.adapter,b.bot_account)=(n.host_key,n.platform,n.adapter,n.bot_account)
 AND (b.persona_key=n.persona_key OR b.persona_name=n.persona_name))
BEGIN SELECT RAISE(ABORT,'binding conflict'); END;
CREATE TRIGGER binding_unique_update BEFORE UPDATE ON binding_head
WHEN NEW.state<>'retired' AND EXISTS(
 SELECT 1 FROM current_binding b JOIN binding_revision n ON n.world_id=NEW.world_id AND n.epoch=NEW.epoch
 WHERE b.state<>'retired' AND b.world_id<>NEW.world_id AND (b.host_key,b.platform,b.adapter,b.bot_account)=(n.host_key,n.platform,n.adapter,n.bot_account)
 AND (b.persona_key=n.persona_key OR b.persona_name=n.persona_name))
BEGIN SELECT RAISE(ABORT,'binding conflict'); END;
CREATE TRIGGER binding_immutable BEFORE UPDATE ON binding_revision
BEGIN SELECT RAISE(ABORT,'append a binding revision'); END;
CREATE TABLE job_binding (
 world_id TEXT NOT NULL, job_id TEXT NOT NULL, epoch INTEGER NOT NULL,
 PRIMARY KEY(world_id,job_id), FOREIGN KEY(world_id,job_id) REFERENCES job(world_id,id),
 FOREIGN KEY(world_id,epoch) REFERENCES binding_revision(world_id,epoch)
);
CREATE VIEW dispatchable_job AS
 SELECT j.*, b.epoch AS binding_epoch FROM job j JOIN job_binding jb ON jb.world_id=j.world_id AND jb.job_id=j.id
 JOIN binding_head b ON b.world_id=jb.world_id AND b.epoch=jb.epoch
 WHERE b.state='active' AND j.state='ready' AND NOT EXISTS(
 SELECT 1 FROM outbox o WHERE o.world_id=j.world_id AND o.job_id=j.id);
