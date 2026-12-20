-- Adopt the new ceiling for roles still using their previous factory or preset value.
-- Explicit contact overrides and custom ceilings that differ from the old default stay intact.
UPDATE world_settings
SET settings=json_set(settings,'$.rules.air_daily',-1),
    security_version=security_version+1
WHERE json_extract(settings,'$.rules.air_daily') =
    CASE coalesce(nullif(json_extract(settings,'$.base_preset'),''),json_extract(settings,'$.preset'))
        WHEN 'quiet' THEN 0
        WHEN 'lively' THEN 8
        ELSE 4
    END;

UPDATE control
SET permits=json_set(permits,'$.role_defaults.rules.air_daily',-1),
    revision=revision+1
WHERE json_extract(permits,'$.role_defaults.rules.air_daily') =
    CASE coalesce(nullif(json_extract(permits,'$.role_defaults.base_preset'),''),json_extract(permits,'$.role_defaults.preset'))
        WHEN 'quiet' THEN 0
        WHEN 'lively' THEN 8
        ELSE 4
    END;
