-- A single message policy per scope; keep independent speech settings by channel.
UPDATE delivery_settings SET profile=json_remove(profile,'$.prompts'),revision=revision+1
WHERE channel='all' AND json_type(profile,'$.prompts') IS NOT NULL;
UPDATE delivery_settings SET profile=json_remove(profile,'$.prompts','$.mode','$.owner','$.stream','$.interruption','$.minimum','$.maximum','$.limit','$.long_text','$.literals','$.omit_period','$.image','$.face','$.format_enabled','$.format_rule','$.pace','$.gap','$.low','$.high','$.max_delay','$.cps','$.state_pace','$.media_pace','$.ttl'),revision=revision+1
WHERE channel<>'all' AND EXISTS (SELECT 1 FROM json_each(profile) WHERE key IN ('prompts','mode','owner','stream','interruption','minimum','maximum','limit','long_text','literals','omit_period','image','face','format_enabled','format_rule','pace','gap','low','high','max_delay','cps','state_pace','media_pace','ttl'));
