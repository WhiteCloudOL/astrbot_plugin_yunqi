-- One primary home per host persona, with per-login, per-audience delivery endpoints.
-- Old independent and group-specific bindings retain their original ownership.
CREATE TABLE persona_home (
    world_id TEXT PRIMARY KEY NOT NULL REFERENCES world(id),
    host_key TEXT NOT NULL, persona_key TEXT NOT NULL, UNIQUE(host_key,persona_key)
);
INSERT INTO persona_home
    SELECT min(world_id),host_key,persona_key FROM live_target
    WHERE group_key='' GROUP BY host_key,persona_key HAVING count(*)=1;
CREATE TABLE audience_endpoint (
    world_id TEXT NOT NULL, audience_id TEXT NOT NULL, platform TEXT NOT NULL,
    adapter TEXT NOT NULL, bot_account TEXT NOT NULL, umo TEXT NOT NULL,
    PRIMARY KEY(world_id,audience_id),
    UNIQUE(world_id,platform,adapter,bot_account,umo),
    FOREIGN KEY(world_id,audience_id) REFERENCES audience(world_id,id) ON DELETE CASCADE
);
INSERT INTO audience_endpoint
    SELECT a.world_id,a.id,b.platform,b.adapter,b.bot_account,a.umo
    FROM audience a JOIN current_binding b USING(world_id);
CREATE TABLE person_source (
    world_id TEXT NOT NULL, id TEXT NOT NULL, platform TEXT NOT NULL,
    adapter TEXT NOT NULL, bot_account TEXT NOT NULL, account_id TEXT NOT NULL,
    PRIMARY KEY(world_id,id), UNIQUE(world_id,platform,adapter,bot_account,account_id),
    FOREIGN KEY(world_id,id) REFERENCES person(world_id,id) ON DELETE CASCADE
);
INSERT INTO person_source
    SELECT p.world_id,p.id,b.platform,b.adapter,b.bot_account,p.account_id
    FROM person p JOIN current_binding b USING(world_id);
CREATE VIEW routed_audience AS
    SELECT b.world_id,b.epoch,b.host_key,e.platform,e.adapter,e.bot_account,
           b.persona_key,b.persona_name,b.reason,b.previous_world,b.previous_epoch,
           b.changed_at,b.state,b.group_key,e.audience_id
    FROM live_target b JOIN audience_endpoint e USING(world_id);
CREATE INDEX group_lookup ON audience(world_id,group_id) WHERE group_id IS NOT NULL;
CREATE INDEX route_by_epoch ON route(world_id,epoch,seen_at DESC);
DROP TABLE simulation_receipt;
