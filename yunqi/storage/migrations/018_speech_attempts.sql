-- Attempts belong to an existing position. They never create a new submission right.
CREATE TABLE delivery_synthesis (
    plan_id TEXT NOT NULL,
    idx INTEGER NOT NULL,
    provider TEXT NOT NULL,
    calls INTEGER NOT NULL CHECK(calls > 0),
    chars INTEGER NOT NULL CHECK(chars >= 0),
    PRIMARY KEY(plan_id, idx, provider),
    FOREIGN KEY(plan_id, idx) REFERENCES delivery_part(plan_id, idx) ON DELETE CASCADE
) WITHOUT ROWID;

-- Before retries, each non-empty speech reservation represented exactly one request.
INSERT INTO delivery_synthesis(plan_id, idx, provider, calls, chars)
SELECT plan_id, idx, provider, 1, chars FROM delivery_part WHERE chars > 0;
