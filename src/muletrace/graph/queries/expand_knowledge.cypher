// expand_knowledge: from retrieved chunks to red flags, typologies, detectors, neighbours.
// params: $chunk_ids (list<string>)
// Chained OPTIONAL MATCH preserves knowledge-only RedFlags and Typologies without Detectors.
MATCH (c:Chunk) WHERE c.id IN $chunk_ids
OPTIONAL MATCH (c)-[:DEFINES]->(rf:RedFlag)
OPTIONAL MATCH (rf)-[:DETECTED_BY]->(d:Detector)
OPTIONAL MATCH (c)-[:DESCRIBES]->(t:Typology)
OPTIONAL MATCH (t)-[:HAS_FLAG]->(rf2:RedFlag)
OPTIONAL MATCH (rf2)-[:DETECTED_BY]->(d2:Detector)
OPTIONAL MATCH (c)-[:REFERS_TO|NEXT]-(nb:Chunk)
RETURN c.id AS chunk_id,
       collect(DISTINCT rf.code) + collect(DISTINCT rf2.code) AS flags,
       collect(DISTINCT d.name) + collect(DISTINCT d2.name) AS detectors,
       collect(DISTINCT t.name) AS typologies,
       collect(DISTINCT nb.id) AS neighbours
LIMIT 500
