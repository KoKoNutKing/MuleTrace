// detector: fan_out  (red flag RF-FANOUT)
// One account sends to >= 5 distinct counterparties within a short window.
// params: $ids (list<string> | null), $t0 (datetime | null), $window_h (int),
//         $min_counterparties (int), $max_degree (int)
// returns: account, n_receivers, total, receivers -> [S#]
MATCH (a:Account)
WHERE ($ids IS NULL OR a.id IN $ids)
  AND COUNT { (a)-[:SENT]-() } <= $max_degree
WITH a
MATCH (a)-[r:SENT]->(b:Account)
WHERE a <> b
  AND ($t0 IS NULL OR (r.ts >= $t0 AND r.ts < $t0 + duration({hours: $window_h})))
WITH a, collect({ts: r.ts, amount: r.amount, receiver: b.id}) AS txs
WHERE size(txs) >= $min_counterparties
UNWIND txs AS anchor
WITH a, anchor,
     [t IN txs WHERE t.ts >= anchor.ts AND t.ts <= anchor.ts + duration({hours: $window_h})] AS win
WITH a, win,
     reduce(acc = [], t IN win | CASE WHEN t.receiver IN acc THEN acc ELSE acc + t.receiver END) AS receivers
WHERE size(receivers) >= $min_counterparties
WITH a, win, receivers
ORDER BY size(receivers) DESC
WITH a, head(collect({win: win, receivers: receivers})) AS best
RETURN a.id AS account,
       size(best.receivers) AS n_receivers,
       reduce(s = 0.0, t IN best.win | s + t.amount) AS total,
       best.receivers AS receivers
ORDER BY n_receivers DESC, total DESC
LIMIT 500
