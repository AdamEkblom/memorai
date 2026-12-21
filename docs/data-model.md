# Memorai Data Model

## Conceptual Model

High-level: what the system knows about.

```mermaid
erDiagram
    ARTICLE ||--o{ CHUNK : "has"
    ARTICLE ||--o{ ENTITY : "mentions"
    ARTICLE ||--o{ IMAGE : "has"
    CHUNK ||--o{ CLAIM : "states"
    CLAIM }o--|| ENTITY : "about"
    ENTITY }o--o{ ENTITY : "related_to"
```

## Logical Model

### Article
| Property | Type | Notes |
|---|---|---|
| `id` | UUID | Primary key |
| `url` | string | Source Wikipedia URL |
| `title` | string | Article title |
| `summary` | string | Lead section text |
| `enrolled_at` | datetime | When the article was ingested |
| `expires_at` | datetime | `enrolled_at + 7 days` — retention sweep target |

### Chunk
| Property | Type | Notes |
|---|---|---|
| `id` | UUID | Primary key |
| `article_id` | UUID | For `DETACH DELETE` without traversal |
| `text` | string | Chunk text (may include overlap prefix) |
| `section_heading` | string | Parent section title |
| `position` | int | Ordering within article |
| `word_count` | int | `len(text.split())` |
| `embedding` | float[384] | `bge-small-en-v1.5` text embedding, L2-normalised — evaluation and validator only |
| `retrieved` | bool | True when the chunk was returned as evidence for an item (M2) |
| `day_idx` | int | Day the chunk was used as evidence. `-1` when unused (M2) |

### Image
| Property | Type | Notes |
|---|---|---|
| `id` | UUID | Primary key |
| `article_id` | UUID | For `DETACH DELETE` |
| `url` | string | Source URL |
| `local_path` | string | Path under `~/.memorai/images/` |

### Entity *(M2)*
| Property | Type | Notes |
|---|---|---|
| `id` | UUID | Primary key |
| `article_id` | UUID | For `DETACH DELETE` |
| `name` | string | Entity name |
| `type` | string | PERSON / PLACE / CONCEPT / etc. |

### Claim *(M2)*
| Property | Type | Notes |
|---|---|---|
| `id` | UUID | Primary key |
| `article_id` | UUID | For `DETACH DELETE` |
| `text` | string | Extracted claim statement |

## Physical Model

Schema DDL and all query strings are defined in `src/memorai/graph/queries.py` and applied at startup via `driver.ensure_schema()`.

**Node tables** (LadybugDB requires explicit typed schemas):
```cypher
CREATE NODE TABLE IF NOT EXISTS Article(id STRING PRIMARY KEY, url STRING, title STRING, summary STRING, enrolled_at STRING, expires_at STRING)
CREATE NODE TABLE IF NOT EXISTS Chunk(id STRING PRIMARY KEY, article_id STRING, text STRING, section_heading STRING, position INT64, word_count INT64, embedding FLOAT[384], retrieved BOOLEAN, day_idx INT64)
CREATE NODE TABLE IF NOT EXISTS Image(id STRING PRIMARY KEY, article_id STRING, url STRING, local_path STRING)
```

**Relationship tables:**
```cypher
CREATE REL TABLE IF NOT EXISTS HAS_CHUNK(FROM Article TO Chunk)
CREATE REL TABLE IF NOT EXISTS HAS_IMAGE(FROM Article TO Image)
```

**Fulltext index** (BM25, created via the FTS extension). `ensure_schema()` runs `INSTALL FTS`
and `LOAD EXTENSION FTS` before the index DDL. `LOAD EXTENSION FTS` runs again for each new
connection.
```cypher
CALL CREATE_FTS_INDEX('Chunk', 'chunk_text_index', ['section_heading', 'text'])
```

**Retrieval** (M2): the model writes a search query for the day. `QUERY_FTS_INDEX` ranks the
chunks. The item cites the top-k chunks.
```cypher
CALL QUERY_FTS_INDEX('Chunk', 'chunk_text_index', $query)
WITH node, score
WHERE node.article_id = $article_id
RETURN node.id AS id, node.text AS text, score
ORDER BY score DESC
LIMIT $k
```

`QUERY_FTS_INDEX` returns every matching chunk by default. It also takes a named argument
`top := $k`. The `top` truncation runs before the article filter, so matches from other articles
can consume the limit. Keep the `LIMIT $k` after the `WHERE` clause.

**Vector search** (M2+): brute-force cosine similarity via `array_cosine_similarity()` — LadybugDB
does not yet ship an ANN index, which is acceptable for a single-user local corpus. Vector search
is not the retriever. The stored vectors serve evaluation jobs (coverage, redundancy) and the
validator checks. Remove the column when a cheaper signal replaces them.

> Only `Chunk` carries an embedding. `bge-small-en-v1.5` is 384-dim and replaces the retired
> CLIP 512-dim space (see `docs/mcq-design-and-evaluation.md` §5.1). LadybugDB has no `ALTER` for a
> column type, so a dev database created before this change must be deleted
> (`rm ~/.memorai/memorai.lbug`) and its articles re-enrolled.
