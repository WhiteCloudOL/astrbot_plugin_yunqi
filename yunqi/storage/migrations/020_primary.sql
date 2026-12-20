-- Role-local exceptions are keyed by a platform/login-scoped person, never by display name.
CREATE TABLE primary_policy (
    world_id TEXT PRIMARY KEY REFERENCES world(id) ON DELETE CASCADE,
    revision INTEGER NOT NULL DEFAULT 1,
    inherit_admin INTEGER NOT NULL DEFAULT 1,
    weight INTEGER NOT NULL DEFAULT 135 CHECK(weight BETWEEN 0 AND 200),
    relay INTEGER NOT NULL DEFAULT 1,
    receive INTEGER NOT NULL DEFAULT 1,
    voice INTEGER NOT NULL DEFAULT 1,
    vision INTEGER NOT NULL DEFAULT 1
);
CREATE TABLE primary_identity (
    world_id TEXT NOT NULL, person_id TEXT NOT NULL,
    mode TEXT NOT NULL CHECK(mode IN ('add','exclude')),
    PRIMARY KEY(world_id,person_id),
    FOREIGN KEY(world_id,person_id) REFERENCES person_source(world_id,id) ON DELETE CASCADE
);
-- Only the latest authenticated origin for each subject can confer a host role.
CREATE TABLE primary_host (
    world_id TEXT NOT NULL, contact_id TEXT NOT NULL, umo TEXT NOT NULL,
    epoch INTEGER NOT NULL, admin INTEGER NOT NULL, valid_until INTEGER NOT NULL,
    PRIMARY KEY(world_id,contact_id),
    FOREIGN KEY(world_id,contact_id) REFERENCES contact(world_id,id) ON DELETE CASCADE
);
CREATE VIEW primary_access AS
    SELECT x.*,
           CASE WHEN x.is_primary THEN coalesce(s.weight,135) ELSE 100 END AS weight,
           CASE WHEN x.is_primary THEN coalesce(s.relay,1) ELSE 0 END AS relay,
           CASE WHEN x.is_primary THEN coalesce(s.receive,1) ELSE 0 END AS receive,
           CASE WHEN x.is_primary THEN coalesce(s.voice,1) ELSE 0 END AS voice,
           CASE WHEN x.is_primary THEN coalesce(s.vision,1) ELSE 0 END AS vision
    FROM (
        SELECT t.world_id,t.id AS contact_id,t.person_id,
               CASE WHEN m.mode='exclude' THEN 0 WHEN m.mode='add' THEN 1
                    ELSE coalesce(h.admin,0)*coalesce(p.inherit_admin,1) END AS is_primary,
               coalesce(h.admin,0) AS admin,coalesce(m.mode,'') AS mode
        FROM contact t
        LEFT JOIN primary_identity m ON m.world_id=t.world_id AND m.person_id=t.person_id
        LEFT JOIN primary_policy p ON p.world_id=t.world_id
        LEFT JOIN primary_host h ON h.world_id=t.world_id AND h.contact_id=t.id
             AND h.valid_until>unixepoch() AND h.admin=1 AND EXISTS (
                 SELECT 1 FROM route r JOIN binding_head b ON b.world_id=r.world_id AND b.epoch=r.epoch
                 WHERE r.world_id=h.world_id AND r.umo=h.umo AND r.audience_id=t.audience_id AND r.epoch=h.epoch
             )
        WHERE t.person_id IS NOT NULL AND t.hidden=0
    ) x LEFT JOIN primary_policy s ON s.world_id=x.world_id;
