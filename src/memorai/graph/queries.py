"""All query strings for Memorai's LadybugDB graph store. Nothing else lives here."""

SCHEMA_DDL: list[str] = [
    """CREATE NODE TABLE IF NOT EXISTS Article(
        id STRING PRIMARY KEY,
        url STRING,
        title STRING,
        summary STRING,
        enrolled_at STRING,
        expires_at STRING
    )""",
    """CREATE NODE TABLE IF NOT EXISTS Chunk(
        id STRING PRIMARY KEY,
        article_id STRING,
        text STRING,
        section_heading STRING,
        position INT64,
        word_count INT64,
        embedding FLOAT[384],
        retrieved BOOLEAN,
        day_idx INT64
    )""",
    """CREATE NODE TABLE IF NOT EXISTS Image(
        id STRING PRIMARY KEY,
        article_id STRING,
        url STRING,
        local_path STRING
    )""",
    "CREATE REL TABLE IF NOT EXISTS HAS_CHUNK(FROM Article TO Chunk)",
    "CREATE REL TABLE IF NOT EXISTS HAS_IMAGE(FROM Article TO Image)",
]

# No IF NOT EXISTS variant for CALL — driver.ensure_schema() wraps this in try/except
CHUNK_FTS_INDEX = """
CALL CREATE_FTS_INDEX('Chunk', 'chunk_text_index', ['section_heading', 'text'])"""

QUERY_FTS_INDEX = """
CALL QUERY_FTS_INDEX('Chunk', 'chunk_text_index', $query)
WITH node, score
WHERE node.article_id = $article_id
RETURN
node.id AS source_chunk_id,
node.section_heading AS section_heading,
node.text AS text,
score

ORDER BY score DESC
LIMIT $k
"""

UPSERT_ARTICLE = """
MERGE (a:Article {id: $id})
SET a.url = $url,
    a.title = $title,
    a.summary = $summary,
    a.enrolled_at = $enrolled_at,
    a.expires_at = $expires_at
RETURN a.id AS id
"""

CREATE_CHUNK = """
MATCH (a:Article {id: $article_id})
CREATE (c:Chunk {
    id: $id,
    article_id: $article_id,
    text: $text,
    section_heading: $section_heading,
    position: $position,
    word_count: $word_count,
    embedding: null,
    retrieved: FALSE,
    day_idx: -1
})
CREATE (a)-[:HAS_CHUNK]->(c)
"""

CREATE_IMAGE = """
MATCH (a:Article {id: $article_id})
CREATE (i:Image {
    id: $id,
    article_id: $article_id,
    url: $url,
    local_path: null
})
CREATE (a)-[:HAS_IMAGE]->(i)
"""

# LadybugDB requires explicit node table labels — split into three ordered statements.
# Chunks and Images must be deleted before the Article node to avoid dangling relationships.
DELETE_ARTICLE_CHUNKS = "MATCH (c:Chunk {article_id: $article_id}) DETACH DELETE c"
DELETE_ARTICLE_IMAGES = "MATCH (i:Image {article_id: $article_id}) DETACH DELETE i"
DELETE_ARTICLE_NODE = "MATCH (a:Article {id: $article_id}) DETACH DELETE a"

GET_ARTICLE_BY_URL = """
MATCH (a:Article {url: $url})
WHERE a.expires_at > $now
RETURN a.id AS id
"""

# RAG vector search (M2+) — brute-force cosine similarity; no ANN index in LadybugDB yet
VECTOR_SEARCH_CHUNKS = """
MATCH (c:Chunk {article_id: $article_id})
WITH c, array_cosine_similarity(c.embedding, $query_embedding) AS similarity
ORDER BY similarity DESC
LIMIT $k
RETURN c.id, c.text, c.section_heading, similarity
"""
