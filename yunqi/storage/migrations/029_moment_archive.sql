-- Removing a local publication record must preserve confirmed or ambiguous external receipts.
ALTER TABLE draft ADD COLUMN removed_at INTEGER;
