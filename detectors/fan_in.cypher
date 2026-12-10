// detector: fan_in  (red flag RF-FANIN)
// >= 5 distinct senders send to one account within a short window.
// params: $ids (list<string> | null), $t0 (datetime | null), $window_h (int),
//         $min_counterparties (int), $max_degree (int)
// returns: account, n_senders, total, senders -> [S#]
MATCH (b:Account)
WHERE ($ids IS NULL OR b.id IN $ids)
  AND COUNT { (b)-[:SENT]-() } <= $max_degree
WITH b
MATCH (a:Account)-[r:SENT]->(b)
WHERE a <> b
  AND ($t0 IS NULL OR (r.ts >= $t0 AND r.ts < $t0 + duration({hours: $window_h})))
WITH b, collect({ts: r.ts, amount: r.amount, sender: a.id}) AS txs
WHERE size(txs) >= $min_counterparties
UNWIND txs AS anchor
WITH b, anchor,
     [t IN txs WHERE t.ts >= anchor.ts AND t.ts <= anchor.ts + duration({hours: $window_h})] AS win
WITH b, win,
     reduce(acc = [], t IN win | CASE WHEN t.sender IN acc THEN acc ELSE acc + t.sender END) AS senders
WHERE size(senders) >= $min_counterparties
WITH b, win, senders
ORDER BY size(senders) DESC
WITH b, head(collect({win: win, senders: senders})) AS best
RETURN b.id AS account,
       size(best.senders) AS n_senders,
       reduce(s = 0.0, t IN best.win | s + t.amount) AS total,
       best.senders AS senders
ORDER BY n_senders DESC, total DESC
LIMIT 500
