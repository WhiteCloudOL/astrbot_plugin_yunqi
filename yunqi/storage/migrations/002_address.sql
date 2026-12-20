-- 可独立添加的称呼与别名模块，不重建已有关系表。
CREATE TABLE address_preference (
 world_id TEXT NOT NULL, audience_id TEXT NOT NULL, person_id TEXT NOT NULL,
 mode TEXT NOT NULL CHECK(mode IN('inherit','custom','omit')),
 preferred TEXT, source TEXT NOT NULL, revision INTEGER NOT NULL DEFAULT 1,
 PRIMARY KEY(world_id,audience_id,person_id),
 FOREIGN KEY(world_id,audience_id,person_id) REFERENCES membership(world_id,audience_id,person_id),
 CHECK((mode='custom' AND preferred IS NOT NULL AND length(trim(preferred))>0)
 OR (mode<>'custom' AND preferred IS NULL))
);
CREATE TABLE person_alias (
 world_id TEXT NOT NULL, audience_id TEXT NOT NULL, person_id TEXT NOT NULL,
 normalized TEXT NOT NULL, original TEXT NOT NULL, role TEXT NOT NULL CHECK(role IN('recognize','forbid_address')),
 PRIMARY KEY(world_id,audience_id,person_id,normalized,role),
 FOREIGN KEY(world_id,audience_id,person_id) REFERENCES membership(world_id,audience_id,person_id)
);
CREATE INDEX alias_candidates ON person_alias(world_id,audience_id,normalized,role,person_id);
