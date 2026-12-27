-- Each setting belongs to the installation, an adapter instance, or a conversation.
-- Store only differences. The endpoint columns allow indexed scheduler and roster joins.
CREATE TABLE policy_layer (
    scope TEXT PRIMARY KEY NOT NULL,
    adapter TEXT NOT NULL,
    platform TEXT NOT NULL,
    bot_account TEXT NOT NULL,
    umo TEXT NOT NULL,
    patch TEXT NOT NULL CHECK (json_valid(patch)),
    revision INTEGER NOT NULL DEFAULT 1,
    UNIQUE(adapter,platform,bot_account,umo)
);
CREATE TABLE policy_pending (
    world_id TEXT PRIMARY KEY REFERENCES world(id) ON DELETE CASCADE,
    patch TEXT NOT NULL
);
CREATE INDEX endpoint_by_session ON audience_endpoint(adapter,platform,bot_account,umo,world_id,audience_id);
CREATE INDEX source_by_account ON person_source(platform,adapter,bot_account,account_id,world_id,id);

-- Project one answer per real conversation. Member permissions remain conversation-local.
CREATE VIEW conversation_layers AS
    SELECT d.world_id,d.audience_id,d.adapter,
           g.patch AS defaults,p.patch AS instance,s.patch AS local,
           coalesce(json_extract(s.patch,'$.proactive_delivery'),
                    json_extract(p.patch,'$.proactive_delivery'),ws.delivery) AS delivery
    FROM audience_endpoint d JOIN world_settings ws USING(world_id)
    LEFT JOIN policy_layer g ON g.scope='global'
    LEFT JOIN policy_layer p ON p.adapter=d.adapter AND p.platform='' AND p.bot_account='' AND p.umo=''
    LEFT JOIN policy_layer s ON s.adapter=d.adapter AND s.platform=d.platform
        AND s.bot_account=d.bot_account AND s.umo=d.umo;

CREATE VIEW dispatch_enabled AS
    SELECT DISTINCT e.world_id FROM platform_enabled e JOIN world_settings ws USING(world_id)
    LEFT JOIN policy_layer p ON p.adapter=e.adapter AND p.platform='' AND p.bot_account='' AND p.umo=''
    WHERE coalesce(json_extract(p.patch,'$.proactive_delivery'),ws.delivery)=1
        OR EXISTS (SELECT 1 FROM policy_layer s JOIN audience_endpoint d
                ON d.adapter=s.adapter AND d.platform=s.platform AND d.bot_account=s.bot_account AND d.umo=s.umo
            WHERE s.adapter=e.adapter AND s.umo<>'' AND d.world_id=e.world_id
              AND json_extract(s.patch,'$.proactive_delivery')=1);

DROP VIEW primary_access;
CREATE VIEW primary_access AS
    SELECT x.world_id,x.contact_id,x.person_id,x.is_primary,x.admin,x.mode,x.inherited,
           CASE WHEN x.is_primary THEN x.priority ELSE 100 END AS weight,
           x.is_primary*x.can_relay AS relay,x.is_primary*x.can_receive AS receive,
           x.is_primary*x.can_voice AS voice,x.is_primary*x.can_vision AS vision,
           x.can_contact AS proactive,x.starting_intimacy
    FROM (
        SELECT t.world_id,t.id AS contact_id,t.person_id,
               CASE WHEN m.mode='exclude' THEN 0 WHEN m.mode='add' THEN 1
                    ELSE coalesce(h.admin,0)*coalesce(json_extract(l.local,'$.primary.inherit_admin'),json_extract(l.instance,'$.primary.inherit_admin'),json_extract(l.defaults,'$.primary.inherit_admin'),1) END AS is_primary,
               coalesce(h.admin,0)*coalesce(json_extract(l.local,'$.primary.inherit_admin'),json_extract(l.instance,'$.primary.inherit_admin'),json_extract(l.defaults,'$.primary.inherit_admin'),1) AS inherited,
               coalesce(h.admin,0) AS admin,coalesce(m.mode,'') AS mode,
               coalesce(json_extract(l.local,'$.primary.weight'),json_extract(l.instance,'$.primary.weight'),json_extract(l.defaults,'$.primary.weight'),135) AS priority,
               coalesce(json_extract(l.local,'$.primary.relay'),json_extract(l.instance,'$.primary.relay'),json_extract(l.defaults,'$.primary.relay'),1) AS can_relay,
               coalesce(json_extract(l.local,'$.primary.receive'),json_extract(l.instance,'$.primary.receive'),json_extract(l.defaults,'$.primary.receive'),1) AS can_receive,
               coalesce(json_extract(l.local,'$.primary.voice'),json_extract(l.instance,'$.primary.voice'),json_extract(l.defaults,'$.primary.voice'),1) AS can_voice,
               coalesce(json_extract(l.local,'$.primary.vision'),json_extract(l.instance,'$.primary.vision'),json_extract(l.defaults,'$.primary.vision'),1) AS can_vision,
               coalesce(json_extract(l.local,'$.primary.proactive'),json_extract(l.instance,'$.primary.proactive'),json_extract(l.defaults,'$.primary.proactive'),1) AS can_contact,
               coalesce(json_extract(l.local,'$.primary.starting_intimacy'),json_extract(l.instance,'$.primary.starting_intimacy'),json_extract(l.defaults,'$.primary.starting_intimacy'),50) AS starting_intimacy
        FROM contact t
        JOIN conversation_layers l USING(world_id,audience_id)
        LEFT JOIN primary_identity m ON m.world_id=t.world_id AND m.person_id=t.person_id
        LEFT JOIN primary_host h ON h.world_id=t.world_id AND h.contact_id=t.id
             AND h.valid_until>unixepoch() AND h.admin=1 AND EXISTS (
                 SELECT 1 FROM route r JOIN binding_head b ON b.world_id=r.world_id AND b.epoch=r.epoch
                 WHERE r.world_id=h.world_id AND r.umo=h.umo AND r.audience_id=t.audience_id AND r.epoch=h.epoch
             )
        WHERE t.person_id IS NOT NULL AND t.hidden=0
    ) x;
