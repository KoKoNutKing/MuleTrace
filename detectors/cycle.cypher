// detector: cycle  (red flag RF-CYCLE)
// 3-hop or 4-hop circular flow returning to the originating account within a short window.
// params: $ids (list<string> | null), $t0 (datetime | null), $window_h (int), $max_degree (int)
// returns: origin, path_accounts, hops, total_amount -> [P#]
MATCH (a:Account)
WHERE ($ids IS NULL OR a.id IN $ids)
  AND COUNT { (a)-[:SENT]-() } <= $max_degree
WITH a
MATCH (a)-[r1:SENT]->(b:Account)
WHERE a <> b
  AND ($t0 IS NULL OR (r1.ts >= $t0 AND r1.ts < $t0 + duration({hours: $window_h})))
WITH a, b, r1
MATCH (b)-[r2:SENT]->(c:Account)
WHERE c <> a AND c <> b
  AND r2.ts >= r1.ts AND r2.ts <= r1.ts + duration({hours: $window_h})
WITH a, b, c, r1, r2
MATCH (c)-[r3:SENT]->(a)
WHERE r3.ts >= r2.ts AND r3.ts <= r1.ts + duration({hours: $window_h})
  AND (r1.ts < r3.ts OR (a.id < b.id AND a.id < c.id))
  AND ($t0 IS NULL OR r3.ts < $t0 + duration({hours: $window_h}))
WITH a, b, c, r1, r2, r3
WHERE COUNT { (b)-[:SENT]-() } <= $max_degree
  AND COUNT { (c)-[:SENT]-() } <= $max_degree
RETURN a.id AS origin,
       [a.id, b.id, c.id, a.id] AS path_accounts,
       3 AS hops,
       r1.amount + r2.amount + r3.amount AS total_amount
ORDER BY total_amount DESC
LIMIT 500

UNION

MATCH (a:Account)
WHERE ($ids IS NULL OR a.id IN $ids)
  AND COUNT { (a)-[:SENT]-() } <= $max_degree
WITH a
MATCH (a)-[r1:SENT]->(b:Account)
WHERE a <> b
  AND ($t0 IS NULL OR (r1.ts >= $t0 AND r1.ts < $t0 + duration({hours: $window_h})))
WITH a, b, r1
MATCH (b)-[r2:SENT]->(c:Account)
WHERE c <> a AND c <> b
  AND r2.ts >= r1.ts AND r2.ts <= r1.ts + duration({hours: $window_h})
WITH a, b, c, r1, r2
MATCH (c)-[r3:SENT]->(d:Account)
WHERE d <> a AND d <> b AND d <> c
  AND r3.ts >= r2.ts AND r3.ts <= r1.ts + duration({hours: $window_h})
WITH a, b, c, d, r1, r2, r3
MATCH (d)-[r4:SENT]->(a)
WHERE r4.ts >= r3.ts AND r4.ts <= r1.ts + duration({hours: $window_h})
  AND (r1.ts < r4.ts OR (a.id < b.id AND a.id < c.id AND a.id < d.id))
  AND ($t0 IS NULL OR r4.ts < $t0 + duration({hours: $window_h}))
WITH a, b, c, d, r1, r2, r3, r4
WHERE COUNT { (b)-[:SENT]-() } <= $max_degree
  AND COUNT { (c)-[:SENT]-() } <= $max_degree
  AND COUNT { (d)-[:SENT]-() } <= $max_degree
RETURN a.id AS origin,
       [a.id, b.id, c.id, d.id, a.id] AS path_accounts,
       4 AS hops,
       r1.amount + r2.amount + r3.amount + r4.amount AS total_amount
ORDER BY total_amount DESC
LIMIT 500
