-- A primary user's initial relationship belongs to each actual audience.
ALTER TABLE primary_policy ADD COLUMN starting_intimacy INTEGER NOT NULL DEFAULT 50
    CHECK(starting_intimacy BETWEEN 0 AND 100);
