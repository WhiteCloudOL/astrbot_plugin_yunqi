-- The explicit instance list is independent of role and installation settings.
-- An empty list also has a revision after its first edit. Never infer it again.
CREATE TABLE platform_scope (
    world_id TEXT PRIMARY KEY NOT NULL REFERENCES world(id) ON DELETE CASCADE,
    revision INTEGER NOT NULL CHECK(revision > 0)
);
CREATE TABLE platform_enabled (
    world_id TEXT NOT NULL REFERENCES world(id) ON DELETE CASCADE,
    adapter TEXT NOT NULL CHECK(length(adapter)>0),
    PRIMARY KEY(world_id,adapter)
);
CREATE INDEX enabled_by_instance ON platform_enabled(adapter,world_id);
-- Only a persona home can receive traffic from multiple adapter instances.
-- A split group or account has a single route, regardless of the host catalog.
CREATE VIEW instance_binding AS
    SELECT b.*, s.group_key,
           CASE WHEN h.world_id IS NOT NULL AND s.group_key='' THEN ''
                ELSE b.adapter END AS bound_adapter
      FROM current_binding b JOIN binding_scope s USING(world_id)
      LEFT JOIN persona_home h USING(world_id,host_key,persona_key);
CREATE VIEW enabled_binding AS
    SELECT b.* FROM binding_head b
    WHERE EXISTS(SELECT 1 FROM platform_enabled p WHERE p.world_id=b.world_id);
CREATE VIEW enabled_audience AS
    SELECT d.* FROM routed_audience d JOIN platform_enabled p USING(world_id,adapter)
    WHERE d.state='active' AND d.platform NOT IN ('webchat','astrbot.persona')
      AND EXISTS (SELECT 1 FROM route r WHERE r.world_id=d.world_id
                  AND r.audience_id=d.audience_id AND r.epoch=d.epoch);

-- Directory inventory sets seen_at and creates a route but never touches last_in,
-- last_out or generation. Only actual interactions on a current route carry over.
INSERT INTO platform_enabled(world_id,adapter)
 SELECT DISTINCT d.world_id,d.adapter
 FROM routed_audience d JOIN route r USING(world_id,epoch,audience_id)
 JOIN instance_binding b USING(world_id,epoch)
 JOIN contact t USING(world_id,audience_id)
 WHERE d.state='active' AND d.platform NOT IN ('webchat','astrbot.persona')
   AND b.bound_adapter IN ('',d.adapter)
   AND d.persona_name<>'_chatui_default_' AND d.adapter<>'' AND d.bot_account<>''
   AND t.hidden=0 AND ((t.last_in>0 AND t.generation>0) OR t.last_out>0);
INSERT INTO platform_scope(world_id,revision) SELECT DISTINCT world_id,1 FROM platform_enabled;
