-- Default account-wide outreach to unlimited while preserving custom ceilings.
UPDATE world_settings
SET settings=json_set(settings,'$.account_cap',-1),security_version=security_version+1
WHERE json_extract(settings,'$.account_cap') =
    CASE coalesce(nullif(json_extract(settings,'$.base_preset'),''),json_extract(settings,'$.preset'))
        WHEN 'quiet' THEN 4 WHEN 'lively' THEN 18 ELSE 10 END;

UPDATE world_settings
SET settings=json_set(settings,'$.custom.account_cap',-1)
WHERE json_extract(settings,'$.custom.account_cap') =
    CASE coalesce(nullif(json_extract(settings,'$.base_preset'),''),json_extract(settings,'$.preset'))
        WHEN 'quiet' THEN 4 WHEN 'lively' THEN 18 ELSE 10 END;

UPDATE control
SET permits=json_set(permits,'$.role_defaults.account_cap',-1),revision=revision+1
WHERE json_extract(permits,'$.role_defaults.account_cap') =
    CASE coalesce(nullif(json_extract(permits,'$.role_defaults.base_preset'),''),json_extract(permits,'$.role_defaults.preset'))
        WHEN 'quiet' THEN 4 WHEN 'lively' THEN 18 ELSE 10 END;

UPDATE control
SET permits=json_set(permits,'$.role_defaults.custom.account_cap',-1)
WHERE json_extract(permits,'$.role_defaults.custom.account_cap') =
    CASE coalesce(nullif(json_extract(permits,'$.role_defaults.base_preset'),''),json_extract(permits,'$.role_defaults.preset'))
        WHEN 'quiet' THEN 4 WHEN 'lively' THEN 18 ELSE 10 END;
