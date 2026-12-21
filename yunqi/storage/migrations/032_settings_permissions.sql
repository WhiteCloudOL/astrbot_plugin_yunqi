-- Keep explicit preferences as editable contact overrides instead of a second authorization layer.
WITH actions(action) AS (VALUES ('reply'),('relay_send'),('relay_receive'),('record'),('reference'),('learn'),('jargon'),('imitate'),('vision'),('publish'),('memory'),('mention'),('observe'),('air_model'),('private'),('promise'),('care'),('interest'),('daily'),('ritual'),('reconnect'),('group_reply'),('group_open'),('relation'),('analysis'),('voice'),('semantic'),('merge'),('fingerprints'))
INSERT OR IGNORE INTO policy(world_id,id,audience_id,person_id,action,effect,expires_at,revision)
SELECT t.world_id,CASE WHEN s.purpose='all' THEN 'privacy-stop-' ELSE '' END || lower(hex(randomblob(16))),t.audience_id,t.person_id,a.action,'deny',s.expires_at,1
FROM consent s JOIN contact t ON t.world_id=s.world_id AND t.id=s.contact_id
JOIN actions a ON a.action=s.purpose OR s.purpose='all'
WHERE s.effect='deny' AND (s.expires_at IS NULL OR s.expires_at>unixepoch())
ORDER BY (s.purpose='all'),s.changed_at DESC;
DELETE FROM consent;
UPDATE commitment SET state='active', revision=revision+1 WHERE state='proposed';
UPDATE job SET next_at=max(unixepoch(),(SELECT starts_at FROM candidate k WHERE k.world_id=job.world_id AND k.job_id=job.id)),revision=revision+1 WHERE state IN ('ready','waiting') AND EXISTS (SELECT 1 FROM candidate k WHERE k.world_id=job.world_id AND k.job_id=job.id AND k.commitment_id IS NOT NULL AND k.reason='awaiting_consent');
UPDATE candidate SET reason='promised' WHERE reason='awaiting_consent';
UPDATE world_settings SET security_version=security_version+1;
UPDATE control SET revision=revision+1 WHERE id=1;
