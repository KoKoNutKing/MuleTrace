// reverse_lookup: detectors that fired -> red flag -> legal chunk to cite.
// params: $fired (list<string> of detector names)
MATCH (d:Detector)<-[:DETECTED_BY]-(rf:RedFlag)<-[:DEFINES]-(c:Chunk)<-[:HAS_CHUNK]-(doc:Document)
WHERE d.name IN $fired
OPTIONAL MATCH (t:Typology)-[:HAS_FLAG]->(rf)
RETURN d.name AS detector, rf.code AS flag, c.id AS chunk_id, c.article AS article,
       c.text AS text, c.lang AS lang, doc.title AS title, doc.url AS url,
       doc.source AS doc_source, collect(DISTINCT t.name) AS typologies
LIMIT 500
