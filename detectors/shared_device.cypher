// detector: shared_device  (red flag RF-SHARED)
// Different account holders share the same Device, Phone or IP.
// params: $ids (list<string> | null), $max_degree (int)
// returns: identifier_type, identifier, accounts, persons -> [S#]
MATCH (seed:Account)-[:USES_DEVICE]->(d:Device)
WHERE ($ids IS NULL OR seed.id IN $ids)
  AND COUNT { (d)<-[:USES_DEVICE]-() } <= $max_degree
WITH DISTINCT d
MATCH (p:Person)-[:OWNS]->(a:Account)-[:USES_DEVICE]->(d)
WITH d, collect(DISTINCT a.id) AS accounts, collect(DISTINCT p.id) AS persons
WHERE size(persons) >= 2
RETURN 'Device' AS identifier_type,
       d.id AS identifier,
       accounts,
       persons
LIMIT 500

UNION

MATCH (seed:Account)-[:USES_PHONE]->(ph:Phone)
WHERE ($ids IS NULL OR seed.id IN $ids)
  AND COUNT { (ph)<-[:USES_PHONE]-() } <= $max_degree
WITH DISTINCT ph
MATCH (p:Person)-[:OWNS]->(a:Account)-[:USES_PHONE]->(ph)
WITH ph, collect(DISTINCT a.id) AS accounts, collect(DISTINCT p.id) AS persons
WHERE size(persons) >= 2
RETURN 'Phone' AS identifier_type,
       ph.number AS identifier,
       accounts,
       persons
LIMIT 500

UNION

MATCH (seed:Account)-[:USES_IP]->(ip:IP)
WHERE ($ids IS NULL OR seed.id IN $ids)
  AND COUNT { (ip)<-[:USES_IP]-() } <= $max_degree
WITH DISTINCT ip
MATCH (p:Person)-[:OWNS]->(a:Account)-[:USES_IP]->(ip)
WITH ip, collect(DISTINCT a.id) AS accounts, collect(DISTINCT p.id) AS persons
WHERE size(persons) >= 2
RETURN 'IP' AS identifier_type,
       ip.address AS identifier,
       accounts,
       persons
LIMIT 500
