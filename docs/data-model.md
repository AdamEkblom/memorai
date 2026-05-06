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
| `embedding` | float[512] | CLIP text embedding (M2) |

### Chunk
| Property | Type | Notes |
|---|---|---|
| `id` | UUID | Primary key |
| `article_id` | UUID | For `DETACH DELETE` without traversal |
| `text` | string | Chunk text (may include overlap prefix) |
| `section_heading` | string | Parent section title |
| `position` | int | Ordering within article |
| `word_count` | int | `len(text.split())` |
| `embedding` | float[512] | CLIP text embedding (M2) |

### Image
| Property | Type | Notes |
|---|---|---|
| `id` | UUID | Primary key |
| `article_id` | UUID | For `DETACH DELETE` |
| `url` | string | Source URL |
| `local_path` | string | Path under `~/.memorai/images/` |
| `embedding` | float[512] | CLIP image embedding (M2) |

### Entity *(M2)*
| Property | Type | Notes |
|---|---|---|
| `id` | UUID | Primary key |
| `article_id` | UUID | For `DETACH DELETE` |
| `name` | string | Entity name |
| `type` | string | PERSON / PLACE / CONCEPT / etc. |
| `embedding` | float[512] | CLIP text embedding (M2) |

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
CREATE NODE TABLE IF NOT EXISTS Article(id STRING PRIMARY KEY, url STRING, title STRING, summary STRING, enrolled_at STRING, expires_at STRING, embedding FLOAT[512])
CREATE NODE TABLE IF NOT EXISTS Chunk(id STRING PRIMARY KEY, article_id STRING, text STRING, section_heading STRING, position INT64, word_count INT64, embedding FLOAT[512])
CREATE NODE TABLE IF NOT EXISTS Image(id STRING PRIMARY KEY, article_id STRING, url STRING, local_path STRING, embedding FLOAT[512])
```

**Relationship tables:**
```cypher
CREATE REL TABLE IF NOT EXISTS HAS_CHUNK(FROM Article TO Chunk)
CREATE REL TABLE IF NOT EXISTS HAS_IMAGE(FROM Article TO Image)
```

**Fulltext index** (BM25, created via extension):
```cypher
CALL CREATE_FTS_INDEX('Chunk', 'chunk_text_fts', ['text'])
```

**Vector search** (M2+): brute-force cosine similarity via `array_cosine_similarity()` — LadybugDB does not yet ship an ANN index, which is acceptable for a single-user local corpus.
