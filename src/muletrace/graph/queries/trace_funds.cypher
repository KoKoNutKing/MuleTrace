// trace_funds: follow a victim's money forward in time (up to 3-hop chain; bounded <= 5 hops).
// params: $victim_id (string), $scam_ts (datetime or null), $max_dwell_h (int), $min_amount (float)
// Bounds (design §14): <= 5 hops, time-ordered hops, LIMIT 500, stop at supernodes (degree > 200).
MATCH (p:Person {id: $victim_id})-[:OWNS]->(a0:Account)-[r1:SENT]->(a1:Account)
WHERE ($scam_ts IS NULL OR r1.ts >= $scam_ts)
  AND r1.amount >= $min_amount
  AND COUNT { (a1)-[:SENT]-() } <= 200
OPTIONAL MATCH (a1)-[r2:SENT]->(a2:Account)
WHERE a2 <> a0
  AND r2.ts >= r1.ts
  AND r2.ts <= r1.ts + duration({hours: $max_dwell_h})
  AND r2.amount >= $min_amount
  AND COUNT { (a2)-[:SENT]-() } <= 200
OPTIONAL MATCH (a2)-[r3:SENT]->(a3:Account)
WHERE a3 <> a0 AND a3 <> a1
  AND r3.ts >= r2.ts
  AND r3.ts <= r2.ts + duration({hours: $max_dwell_h})
  AND r3.amount >= $min_amount
  AND COUNT { (a3)-[:SENT]-() } <= 200
RETURN a0.id AS hop0,
       a1.id AS hop1,
       r1.amount AS amt1,
       r1.ts AS ts1,
       a2.id AS hop2,
       r2.amount AS amt2,
       r2.ts AS ts2,
       a3.id AS hop3,
       r3.amount AS amt3,
       r3.ts AS ts3
ORDER BY r1.ts ASC
LIMIT 500
