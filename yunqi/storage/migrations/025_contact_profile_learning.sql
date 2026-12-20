-- Rate-limit profile recognition without storing the actual source chat.
CREATE TABLE contact_profile_learning (
 world_id TEXT NOT NULL, contact_id TEXT NOT NULL, last_attempt INTEGER NOT NULL,
 PRIMARY KEY(world_id,contact_id), FOREIGN KEY(world_id,contact_id) REFERENCES contact(world_id,id) ON DELETE CASCADE
);
