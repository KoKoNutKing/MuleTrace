// expand_network: accounts that share a Device, Phone or IP with the given accounts.
// params: $account_ids (list<string>)
// Bounds (design §14): 1-2 hops through identity nodes, skip supernodes (>200), total LIMIT <= 500.
MATCH (a:Account)-[:USES_DEVICE]->(d:Device)<-[:USES_DEVICE]-(b:Account)
WHERE a.id IN $account_ids AND b.id <> a.id
  AND COUNT { (d)<-[:USES_DEVICE]-() } <= 200
OPTIONAL MATCH (pa:Person)-[:OWNS]->(a)
OPTIONAL MATCH (pb:Person)-[:OWNS]->(b)
RETURN 'Device' AS identifier_type, d.id AS identifier,
       a.id AS source_account, b.id AS linked_account,
       pa.id AS source_person, pb.id AS linked_person
LIMIT 166
UNION
MATCH (a:Account)-[:USES_PHONE]->(ph:Phone)<-[:USES_PHONE]-(b:Account)
WHERE a.id IN $account_ids AND b.id <> a.id
  AND COUNT { (ph)<-[:USES_PHONE]-() } <= 200
OPTIONAL MATCH (pa:Person)-[:OWNS]->(a)
OPTIONAL MATCH (pb:Person)-[:OWNS]->(b)
RETURN 'Phone' AS identifier_type, ph.number AS identifier,
       a.id AS source_account, b.id AS linked_account,
       pa.id AS source_person, pb.id AS linked_person
LIMIT 166
UNION
MATCH (a:Account)-[:USES_IP]->(ip:IP)<-[:USES_IP]-(b:Account)
WHERE a.id IN $account_ids AND b.id <> a.id
  AND COUNT { (ip)<-[:USES_IP]-() } <= 200
OPTIONAL MATCH (pa:Person)-[:OWNS]->(a)
OPTIONAL MATCH (pb:Person)-[:OWNS]->(b)
RETURN 'IP' AS identifier_type, ip.address AS identifier,
       a.id AS source_account, b.id AS linked_account,
       pa.id AS source_person, pb.id AS linked_person
LIMIT 166
