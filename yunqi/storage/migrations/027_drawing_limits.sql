CREATE TABLE drawing_charge (
    task_id TEXT PRIMARY KEY,
    world_id TEXT NOT NULL,
    audience_id TEXT,
    mode TEXT NOT NULL CHECK(mode IN ('auto','requested')),
    created_at INTEGER NOT NULL
);
CREATE INDEX drawing_charge_day ON drawing_charge(created_at,mode);
CREATE INDEX drawing_charge_audience ON drawing_charge(world_id,audience_id,created_at,mode);
INSERT INTO drawing_charge(task_id,world_id,audience_id,mode,created_at)
SELECT t.id,t.world_id,c.audience_id,
       CASE WHEN json_extract(t.payload,'$.auto')=1 OR json_extract(a.detail,'$.scene.role_work')=1
            THEN 'auto' ELSE 'requested' END,t.created_at
FROM background_task t
LEFT JOIN asset a ON a.world_id=t.world_id AND a.id=json_extract(t.result,'$.ids[0]')
LEFT JOIN contact c ON c.world_id=t.world_id AND c.id=coalesce(json_extract(t.payload,'$.draw.contact'),a.contact_id)
WHERE t.kind='images' AND t.state!='cancelled';
