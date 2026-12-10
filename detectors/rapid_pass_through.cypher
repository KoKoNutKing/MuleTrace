// detector: rapid_pass_through  (red flag RF-PASS)
// Money leaves an account within minutes of arriving (short dwell time, similar amount).
// params: $ids (list<string> | null), $t0 (datetime | null), $window_h (int),
//         $max_dwell_min (int), $max_degree (int)
// returns: src, mule, dst, in_amount, out_amount, dwell_min -> [P#]
MATCH (m:Account)
WHERE ($ids IS NULL OR m.id IN $ids)
  AND COUNT { (m)-[:SENT]-() } <= $max_degree
WITH m
MATCH (a:Account)-[r1:SENT]->(m)-[r2:SENT]->(c:Account)
WHERE a <> m AND m <> c AND a <> c
  AND r1.amount > 0
  AND r2.amount >= r1.amount * 0.85 AND r2.amount <= r1.amount * 1.05
  AND r2.ts >= r1.ts
  AND r2.ts <= r1.ts + duration({minutes: $max_dwell_min})
  AND r2.ts <= r1.ts + duration({hours: $window_h})
  AND ($t0 IS NULL OR (r1.ts >= $t0 AND r1.ts < $t0 + duration({hours: $window_h})))
WITH a, m, c, r1, r2
WHERE COUNT { (a)-[:SENT]-() } <= $max_degree
  AND COUNT { (c)-[:SENT]-() } <= $max_degree
RETURN a.id AS src,
       m.id AS mule,
       c.id AS dst,
       r1.amount AS in_amount,
       r2.amount AS out_amount,
       round(toFloat(duration.inSeconds(r1.ts, r2.ts).seconds) / 60.0, 1) AS dwell_min
ORDER BY dwell_min ASC, in_amount DESC
LIMIT 500
