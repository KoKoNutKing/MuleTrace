// detector: scatter_gather  (red flag RF-SCATTER)
// Funds split from src across >= 2 intermediaries, then re-collected by one collector.
// params: $ids (list<string> | null), $t0 (datetime | null), $window_h (int), $max_degree (int)
// returns: src, collector, intermediaries, n_intermediaries, total_in, total_out -> [P#]
MATCH (m:Account)
WHERE ($ids IS NULL OR m.id IN $ids)
  AND COUNT { (m)-[:SENT]-() } <= $max_degree
WITH m
MATCH (src:Account)-[r1:SENT]->(m)-[r2:SENT]->(collector:Account)
WHERE src <> m AND m <> collector AND collector <> src
  AND r2.ts >= r1.ts
  AND r2.ts <= r1.ts + duration({hours: $window_h})
  AND ($t0 IS NULL OR (
      r1.ts >= $t0 AND r1.ts < $t0 + duration({hours: $window_h})
      AND r2.ts < $t0 + duration({hours: $window_h})
  ))
WITH src, m, collector, r1, r2
WHERE COUNT { (src)-[:SENT]-() } <= $max_degree
  AND COUNT { (collector)-[:SENT]-() } <= $max_degree
WITH src, collector,
     collect({mid: m.id, t1: r1.ts, t2: r2.ts, a1: r1.amount, a2: r2.amount}) AS hops
WHERE size(hops) >= 2
UNWIND hops AS anchor
WITH src, collector, anchor,
     [h IN hops WHERE h.t1 >= anchor.t1 AND h.t2 <= anchor.t1 + duration({hours: $window_h})] AS win
WITH src, collector, win,
     reduce(acc = [], h IN win | CASE WHEN h.mid IN acc THEN acc ELSE acc + h.mid END) AS mids
WHERE size(mids) >= 2
WITH src, collector, win, mids
ORDER BY size(mids) DESC
WITH src, collector, head(collect({win: win, mids: mids})) AS best
RETURN src.id AS src,
       collector.id AS collector,
       best.mids AS intermediaries,
       size(best.mids) AS n_intermediaries,
       reduce(s = 0.0, h IN best.win | s + h.a1) AS total_in,
       reduce(s = 0.0, h IN best.win | s + h.a2) AS total_out
ORDER BY n_intermediaries DESC, total_out DESC
LIMIT 500
