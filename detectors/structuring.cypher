// detector: structuring  (red flag RF-STRUCT)
// Several transfers just under the reporting/biometric threshold inside a short window.
// params: $ids (list<string> | null), $threshold (float), $near_ratio (float),
//         $min_hits (int), $t0 (datetime | null), $window_h (int), $max_degree (int)
// returns: account, n, total, senders -> [S#]
MATCH (b:Account)
WHERE ($ids IS NULL OR b.id IN $ids)
  AND COUNT { (b)-[:SENT]-() } <= $max_degree
WITH b
MATCH (a:Account)-[r:SENT]->(b)
WHERE a <> b
  AND r.amount >= $threshold * $near_ratio AND r.amount < $threshold
  AND ($t0 IS NULL OR (r.ts >= $t0 AND r.ts < $t0 + duration({hours: $window_h})))
WITH b, collect({ts: r.ts, amount: r.amount, sender: a.id}) AS txs
WHERE size(txs) >= $min_hits
UNWIND txs AS anchor
WITH b, anchor,
     [t IN txs WHERE t.ts >= anchor.ts AND t.ts <= anchor.ts + duration({hours: $window_h})] AS win
WHERE size(win) >= $min_hits
WITH b, win
ORDER BY size(win) DESC
WITH b, head(collect(win)) AS best_win
RETURN b.id AS account,
       size(best_win) AS n,
       reduce(s = 0.0, t IN best_win | s + t.amount) AS total,
       reduce(acc = [], t IN best_win | CASE WHEN t.sender IN acc THEN acc ELSE acc + t.sender END) AS senders
ORDER BY n DESC, total DESC
LIMIT 500

UNION

MATCH (a:Account)
WHERE ($ids IS NULL OR a.id IN $ids)
  AND COUNT { (a)-[:SENT]-() } <= $max_degree
WITH a
MATCH (a)-[r:SENT]->(b:Account)
WHERE a <> b
  AND r.amount >= $threshold * $near_ratio AND r.amount < $threshold
  AND ($t0 IS NULL OR (r.ts >= $t0 AND r.ts < $t0 + duration({hours: $window_h})))
WITH a, collect({ts: r.ts, amount: r.amount, receiver: b.id}) AS txs
WHERE size(txs) >= $min_hits
UNWIND txs AS anchor
WITH a, anchor,
     [t IN txs WHERE t.ts >= anchor.ts AND t.ts <= anchor.ts + duration({hours: $window_h})] AS win
WITH a, win,
     reduce(acc = [], t IN win | CASE WHEN t.receiver IN acc THEN acc ELSE acc + t.receiver END) AS receivers
WHERE size(win) >= $min_hits AND size(receivers) >= 2
WITH a, win
ORDER BY size(win) DESC
WITH a, head(collect(win)) AS best_win
RETURN a.id AS account,
       size(best_win) AS n,
       reduce(s = 0.0, t IN best_win | s + t.amount) AS total,
       [a.id] AS senders
ORDER BY n DESC, total DESC
LIMIT 500
