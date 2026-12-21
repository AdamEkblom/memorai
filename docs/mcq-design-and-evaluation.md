# MCQ Design & Evaluation

> Status: design note. Not yet implemented — `memorai/qgen.py`, `memorai/validator.py` and
> `memorai/prompts/` do not exist yet (M2). This document fixes the design decisions before
> code is written, so that the prompt template, the output schema and the validation battery
> are consistent with each other.
>
> Item-design guidance adapted from the University of Waterloo, Centre for Teaching
> Excellence, *Designing Multiple-Choice Questions*.

---

## 0. Purpose

Memorai delivers a small number of questions per day over a 7-day window, then deletes the
article. That makes the **question itself the entire artefact** — it is the only channel
through which the article reaches the learner after ingestion. A well-formed question about
the wrong thing teaches nothing; a badly-formed question about the right thing teaches the
learner to distrust their own memory.

Two failure classes therefore have to be designed for separately:

| Failure class | Symptom | Cost to the learner |
|---|---|---|
| **Answer wrong, item sound** | Learner misremembers | Desired — this is retrieval practice working |
| **Item faulty** | Learner answers correctly, is marked wrong | Trust destroyed; memorises a false "correction" |

The second is far more damaging and is the reason evaluation in this document is asymmetric:
we spend far more effort proving an item is *sound* than proving the learner is *right*.

---

## 1. Initial design

### 1.1 Three judgements, never fused

| # | Judgement | Evidence | When it runs |
|---|---|---|---|
| J1 | Is the learner's answer correct? | cited chunks + rubric | every answer |
| J2 | Is the item itself sound? | whole article, independent retrieval | at generation, re-opened on disagreement |
| J3 | Is the item appropriate (difficulty, day N)? | delivery history + item stats | scheduling |

Fusing J1 and J2 is the primary design error to avoid. If a single pass decides "wrong", a
faulty item silently teaches the learner to distrust a memory they actually have. J1 and J2
must be computed from different evidence and must be able to disagree.

### 1.2 The asymmetry principle

If verification reuses the generator's retrieved chunks *and* the generator's own judgement,
the generator's misconception is invisible to the checker — they share a blind spot. Every
check in §3.2 therefore violates one of the generator's choices:

- **Wider evidence.** Generation uses top-k chunks. Verification uses the whole article, or an
  independently re-retrieved set. (A 10k-word article is ~30 chunks ≈ 20k tokens, too large
  for a 4K window, so verification runs section-wise.)
- **Different query.** Generation retrieves with a topic/plan query. Verification retrieves
  with `stem + key` and, separately, `stem + distractor`. Different query → different
  evidence → catches generator myopia.
- **Inverted direction.** The generator *wrote* an item for a known answer. The verifier asks
  "is this statement entailed by the evidence?" without seeing the generated framing.

### 1.3 Pipeline

```mermaid
flowchart TD
    A[Enrol article] --> B[Chunk + embed<br/>embedding: evaluation only]
    B --> C[Model query for day N<br/>FTS top-k chunks]
    C --> D[Generate MCQ<br/>constrained decoding]
    D --> E[Item validation battery §3.2]
    E -->|sound| F[Store: status=valid,<br/>checks_passed]
    E -->|faulty| C
    F --> G[Deliver on day N]
    G --> H{Learner answers}
    H -->|correct| I[Schedule ahead<br/>no verification cost]
    H -->|incorrect| J[Adjudicate the disagreement §3.7]
    J -->|key not supported| K[ITEM FAULT<br/>do not penalise, regenerate]
    J -->|chosen distractor supported| K
    J -->|key supported, distractor not| L[LEARNER ERROR<br/>schedule per SR]
    J -->|unclear| M[AMBIGUOUS<br/>item retired]
```

### 1.4 Output contract

Shape is enforced at decode time (§1.5); semantics are enforced by §3.2. The schema is the
single source of truth and is versioned.

```python
# memorai/prompts/schema.py  (planned location)
from typing import Literal

from pydantic import BaseModel, Field, model_validator


class Option(BaseModel):
    text: str = Field(min_length=1, max_length=200)


class MCQ(BaseModel):
    schema_version: Literal[1] = 1

    # Free-text field deliberately FIRST: see §2.4 field ordering.
    reasoning: str = Field(
        description="The single fact under test, then the misconception each distractor encodes."
    )

    stem: str = Field(min_length=10, max_length=400)
    options: list[Option] = Field(min_length=3, max_length=5)
    correct_index: int = Field(ge=0)
    explanation: str = Field(description="One or two sentences quoting the evidence that settles it.")
    source_chunk_ids: list[str] = Field(min_length=1)
    difficulty: Literal["easy", "medium", "hard"]

    @model_validator(mode="after")
    def _check(self) -> "MCQ":
        if self.correct_index >= len(self.options):
            raise ValueError("correct_index out of range")
        texts = [o.text.strip().lower() for o in self.options]
        if len(set(texts)) != len(texts):
            raise ValueError("duplicate options")
        return self
```

Two constraint tiers, and the distinction matters:

| Tier | Enforced by | Failure mode |
|---|---|---|
| Structural (`min_length`, `max_length`, `ge`, `Literal`, `type`) | grammar during decoding | unreachable |
| Cross-field (`correct_index < len(options)`, distinct options) | pydantic `model_validator`, after generation | needs one retry |

Cross-field constraints are **not** expressible in JSON Schema, so they cannot be enforced by
constrained decoding. They are post-hoc checks. Budget one retry for them.

Options count: schema allows 3–5, config default `mcq_option_count = 4`. Note that Waterloo
observes three-choice items perform about as well as four- or five-choice ones, and that each
extra distractor is another chance to accidentally write a *second correct answer* (§3.3).
If the distractor-fault rate proves high on a local 4B model, dropping to 3 options is a
legitimate quality improvement, not a regression.

### 1.5 Constrained decoding

Ollama passes `format` directly to llama.cpp's grammar machinery, accepting either the string
`"json"` or a full JSON Schema object. Pydantic derives the schema; the sampler is masked so
that structurally invalid tokens are unreachable.

```python
payload = {
    "model": settings.ollama_model,
    "messages": [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": rag_context},
    ],
    "format": MCQ.model_json_schema(),   # the whole mechanism
    "options": {"temperature": 0.4, "num_ctx": 4096},
}
item = MCQ.model_validate_json(response.message.content)
```

What this removes: the `try: json.loads() except: re-prompt` repair loop, truncation fixes and
brace-counting hacks. That loop is the origin of most "local models are unreliable" pain, and
it typically costs 3–5× the tokens of one clean call.

What it does **not** provide — see §3 for the mechanisms that must:

- A valid-but-*incorrect* item (two correct options, unsupported answer).
- Semantic validity: duplicate distractors, negation traps, hallucinated chunk ids.
- Consistency with the article as a whole.

---

## 2. How the system prompt is written

### 2.1 Division of labour

| Concern | Owner |
|---|---|
| **Shape** — field names, option count, enum values, JSON validity | JSON Schema + constrained decoding |
| **Content** — what to ask, which misconceptions to encode, what to avoid | the prompt template |
| **Grounding** — that the answer is actually in the evidence | the validation battery (§3) |

Consequence: the prompt contains **no formatting instructions**. "Respond with valid JSON
containing four options" is redundant, wastes context, and invites the model to spend capacity
on syntax instead of content. Anything the schema can express belongs in the schema.

### 2.2 Template

Convention (see `AGENTS.md`): prompts live in `memorai/prompts/` as `.jinja2`, never inline.

`memorai/prompts/mcq_generate.jinja2`:

```jinja2
You write one multiple-choice question for a memory aid. The learner read the
Wikipedia article "{{ article.title }}" ({{ article.url }}) {{ age_days }} days
ago and no longer has access to it. Your question is the only thing that will
remain in front of them, so it must be answerable from the evidence below and
from nothing else.

EVIDENCE
{% for chunk in chunks %}
[{{ chunk.id }}] ({{ chunk.section_heading }})
{{ chunk.text }}
{% endfor %}

REQUIREMENTS

The stem
- Must state the whole problem, so the learner could attempt an answer before
  seeing the options.
- Must be at most 40 words and contain no background the question does not
  need.
- Must not be of the form "Which of the following statements is correct?" —
  ask a specific question.
- Must avoid negation ("NOT", "EXCEPT") unless unavoidable.

The options
- Exactly one option is the best answer. Every other option must be incorrect
  according to the evidence — not merely less complete, not less specific.
- Distractors must be plausible mistakes a reader could actually make: what the
  article nearly says, what it is easily confused with, what a hurried reader
  would assume.
- Reuse the article's own terminology. Do not introduce vocabulary the article
  does not use.
- Options must be grammatically parallel with the stem, and mutually exclusive:
  it must never be the case that if one distractor were true, another must be
  true as well.
- Do not use "all of the above", "none of the above", or the absolutes
  "always", "never", "all", "none".
- Do not repeat the stem's wording in the best answer.

The answer
- Must not be obtainable without reading the evidence. Avoid facts any informed
  adult already knows.
- `explanation`: one or two sentences quoting the evidence that settles it.
- `source_chunk_ids`: the ids of the evidence lines that prove the answer.

Think before you write. Use `reasoning` to state the single fact the question
will test, then the misconception each distractor encodes. If you cannot name a
misconception for a distractor, that distractor is filler — replace it.
```

### 2.3 Why these rules are in the prompt rather than the checker

Each directive above is a *preference over content* that no cheap detector can verify:

| Directive | Cheap detector? | Why not |
|---|---|---|
| "Distractors must encode real misconceptions" | No | Requires knowing what a plausible confusion is |
| "Reuse the article's terminology" | Partially | Lexical coverage check catches invented jargon, not drift |
| "Single fact under test" | No | Needs the `reasoning` field, which is model self-report |

Everything a detector *can* check (§4) is deliberately kept out of the prompt where possible —
a prompt rule that is also machine-checked is duplicated effort, and prompt rules get ignored
non-deterministically while checks do not.

### 2.4 Field ordering

JSON Schema property order drives generation order under grammar-constrained decoding. Free-text
reasoning fields must come **before** the fields they justify, otherwise the sampler commits to
`correct_index` before any reasoning has been emitted, and the reasoning becomes post-hoc
rationalisation. This is why `reasoning` is declared first in `MCQ` (§1.4) and why the options
array follows the stem rather than preceding it.

### 2.5 Versioning

Store `prompt_version` and `schema_version` with every generated item. Without them, a change
to the template makes item quality unattributable and invalidates the calibration set (§3.10).

### 2.6 Anti-leak rules

Two independent leaks, both worth guarding:

- **Stem → key lexical overlap.** If the key reuses the stem's distinctive words, it is
  guessable without knowledge. Directive in prompt, checked in §4.
- **World knowledge → answer.** If the answer is common knowledge, the item measures priors,
  not reading. Detected by the blind probe (§3.6).

---

## 3. Evaluation of the model's answer

### 3.1 J1 — grading is deterministic

For MCQ there is no model judgement in the happy path:

```python
def grade(item: MCQ, chosen_index: int) -> Outcome:
    return Outcome.CORRECT if chosen_index == item.correct_index else Outcome.INCORRECT
```

This is the entire reason to prefer MCQ over free-text for M2/M3. Free-text grading (M5)
introduces a model judge, which introduces a second opportunity for a false negative.

The only interpretive step is **not** "is the answer right" but "**was the item fair**", and it
runs only on `INCORRECT` (§3.7).

### 3.2 J2 — the item validation battery

Each row is a distinct hypothesis about how an item can be broken, with an independent
detector. `free` = no model call; `NLI` = cross-encoder entailment; `LLM` = one generation.

| Fault | Detector | Cost |
|---|---|---|
| Two correct options | any distractor entailed by evidence (§3.3) | NLI ×(k-1) |
| No correct option | key not entailed by evidence | NLI ×1 |
| Citation is decorative | counterfactual: remove cited chunk, re-answer (§3.4) | LLM ×1 |
| Answerable without reading | blind probe: answer with no context (§3.6) | LLM ×1 |
| Stem ambiguous | N-sample agreement at temperature ≈ 0.8 (§3.5) | LLM ×N |
| Position artifact | permute options, re-grade; verdict must be invariant | free |
| Give-away stem | lexical/embedding overlap stem↔key vs stem↔distractors | free |
| Dead distractors | embedding distance band: too far = implausible | free |
| Near-duplicate options | pairwise embedding similarity above threshold | free |
| Overlapping options | pairwise entailment between distractors | NLI ×k² |
| Negation trap | stem-lint for "NOT"/"EXCEPT" without single clear scope | free |
| Forbidden patterns | "all of the above", "none of the above", always/never/all/none | free |
| Grammar mismatch | substitute option into stem; must parse (§4) | free/LLM ×k |
| Trivia / world knowledge | blind probe answers correctly | LLM ×1 |
| Citation ids invented | `source_chunk_ids ⊆ retrieved ids` | free |
| Stale (article edited) | re-fetch and re-entail on re-enrolment | LLM ×1 |

Run the `free` column on every item; it costs nothing. Run the `NLI` column on every item.
Run the `LLM` column only at generation, cached (§3.7).

### 3.3 The predicate worth building first

**"Is any distractor also true?"** — "two correct answers" destroys trust fastest, and it is
exactly the fault a generator is blind to: it wrote three wrong answers and never checked
whether they are wrong.

Model it as entailment calls over `(evidence_chunk, statement)` pairs:

```
entail(chunk, key)            → must be HIGH      (supported)
entail(chunk, distractor_i)   → must be LOW
    ENTAILED      → FAULT: multiple correct answers
    CONTRADICTED  → fine (explicitly false)
    NEUTRAL       → fine (evidence does not say it)
```

The middle outcome carries free nuance: **neutral is legitimate** — the article simply does
not say it, which is a perfectly good wrong answer. Only *entailed* distractors are faults. A
naive "is this distractor false?" check would flag the entire neutral majority and reject good
items.

Use a small cross-encoder NLI model (milliseconds, calibratable threshold). An LLM judge also
works but costs ~10× and is much less calibrated, which matters when the output is a threshold.

#### Distractor failure taxonomy

| Category | Article says | World says | Verdict |
|---|---|---|---|
| **Also true** | true | — | **FAULT** — two correct answers |
| **World-true, article-false** | false | true | **FAULT** — learner penalised for being right |
| **Referentially ambiguous** | unclear | unclear | Fault — two defensible readings |
| **Plausible, plainly false** | false | false | Good distractor |
| **Unaddressed** | neutral | false | Acceptable |
| **Implausible** | — | — | Weak item, not a fault |

The second row deserves emphasis: if a distractor is common knowledge true but the article
frames it differently, the learner answers from prior knowledge, is marked wrong, and feels
cheated. Generate with a preference for items where **article-truth and world-truth agree**, or
where the distractor is false in both.

### 3.4 The counterfactual grounding check

The only check that validates the **citation** rather than the claim:

> Remove the cited chunk from the context, re-answer. If accuracy does not collapse, the item
> was not grounded in that chunk — the citation is decorative.

This converts "the model said so" into "the evidence is load-bearing". It also fails loudly in
the case that matters most: a hallucinated fact dressed up with a real-looking chunk id, which
passes every structural and overlap check.

### 3.5 The ambiguity probe

Sample the item N times (N ≈ 5) at `temperature ≈ 0.8` with the same evidence, and measure
agreement on the key:

- **High agreement** → unambiguous, item is sound.
- **Low agreement** → the stem admits multiple readings. Fault, not a difficulty signal.

Must run at non-zero temperature: constrained decoding at `temperature = 0` is deterministic,
so a temperature-0 probe measures nothing. Keep the grading path (J1) deterministic and the
probe path stochastic — never share a seed.

### 3.6 The blind probe

Answer the item with **no evidence at all**. If the model produces the key, the answer is
common knowledge and the item measures priors, not the article. This is the detector for
"trivia" and for the world-knowledge leak in §2.6.

Note the base-rate caveat: a blind probe that occasionally gets it right is normal for a
frequency prior. Calibrate against items you know to be article-specific before treating a
single blind success as a fault.

### 3.7 When checks run — the cost model

Do **not** run the full battery on every answer. That is ~10× the inference budget for a
daemon on a laptop.

**Validate once at generation, cache the verdict, re-adjudicate only on disagreement.**

```
answer correct      → nothing to check, schedule ahead
answer incorrect    → single adjudication pass:
                        key not supported by evidence      → ITEM FAULT
                        chosen distractor supported       → ITEM FAULT
                        key supported, distractor not     → LEARNER ERROR
                        anything else                     → AMBIGUOUS
```

Cost is bounded by **error rate**, not item count. And the `ITEM FAULT` stream is a free,
fully-labelled dataset of bad items — the pipeline a later fine-tuning effort would need, and a
verifiable reward that requires no human annotation.

### 3.8 Three-way outcome and scoring policy

```python
class Outcome(StrEnum):
    CORRECT = "correct"          # J1 pass
    LEARNER_ERROR = "learner_error"   # J1 fail, J2 sound → schedule per SR
    ITEM_FAULT = "item_fault"    # J2 fails → regenerate, do not penalise
    AMBIGUOUS = "ambiguous"      # undecidable → retire the item
```

Policy:

| Outcome | Learner's SR state | Item's fate |
|---|---|---|
| `CORRECT` | advance interval | keep; log difficulty |
| `LEARNER_ERROR` | reset/reduce interval | keep, resample later |
| `ITEM_FAULT` | **unchanged** | retire; regenerate from same chunks |
| `AMBIGUOUS` | **unchanged** | retire; do not regenerate |

`ITEM_FAULT` never counts as evidence about the learner. This is the whole point of the
asymmetry: the penalty for a false "you were wrong" is that the learner updates a correct
memory in the wrong direction.

Persist per item: `status`, `checks_passed`, `checks_failed`, `validated_at`,
`item_error_count`, `prompt_version`, `schema_version`. An item that accrues two independent
`ITEM_FAULT` reports is retired without further adjudication.

### 3.9 Detector implementation notes

- NLI over `(chunk, statement)` pairs is the workhorse. Input: one chunk (~400 words) and one
  short claim. Prefer a small MNLI cross-encoder over an LLM for anything threshold-bearing.
- Prefer *many cheap independent checks* over one expensive judge. Independent checks fail
  independently; a single judge fails in whichever direction its bias points.
- Every threshold (`nli_entail_threshold`, `overlap_max`, `distance_band`, `agreement_min`) is
  a config value, not a literal. They are guesses until §3.10 runs.

### 3.10 Calibration — the step that is always skipped

Before any of this affects scoring:

1. Hand-label ~50–100 generated items as `sound` / `faulty:<category>`.
2. Measure each detector's precision and recall against those labels.
3. Set thresholds from the measured trade-off, weighting toward **high precision on
   `ITEM_FAULT`** — a detector that cries fault on good items is worse than no detector,
   because it will be switched off after the first bad experience.

Until this exists, the battery is an opinionated oracle with no error bars.

---

## 4. Waterloo guideline → machine check

The full mapping. `prompt` = enforced as a template directive (§2.2); everything else is a
detector. Where both are listed, the prompt shapes the generation and the check catches
violations.

| Guideline (Waterloo CTE) | Mechanism |
|---|---|
| Instruct learners to choose the *best* answer, not the *correct* answer | UI copy; `explanation` states why the key is best |
| Use familiar language — the article's own terminology | prompt + lexical coverage check (option tokens appear in article) |
| Avoid verbal association clues from the stem in the key | prompt + overlap check: `overlap(stem,key) ≤ overlap(stem,distractor)` |
| Avoid trick questions | prompt + blind probe (§3.6) + ambiguity probe (§3.5) |
| Avoid negative wording; if unavoidable, emphasise it | lint: at most one negation, and it must be upper-case |
| Express the full problem in the stem | prompt + **stem-sufficiency probe**: answer from stem + evidence alone, then check whether any option matches |
| Put all relevant material in the stem; don't repeat it in each option | lint: long common prefix across ≥3 options → hoist into stem |
| Eliminate excessive wording and irrelevant stem detail | lint: stem ≤ 40 words / ~400 chars (enforced in schema) |
| Limit to 3–5 alternatives | schema (`min_length=3, max_length=5`); config default 4 |
| Only one best answer | **core predicate**, §3.3 |
| Distractors appealing, plausible, represent common mistakes | prompt (`reasoning` names each misconception) + dead-distractor distance band |
| Choices grammatically consistent with the stem | substitution check: option spliced into stem must parse; LLM ×k at generation |
| Place choices in meaningful order | numeric/chronological detection → sort; otherwise shuffle deterministically |
| Randomly distribute the correct response | per-article position histogram; rebalance when skew exceeds threshold |
| Avoid "all of the above" | lint: forbidden string list |
| Avoid "none of the above" | lint: forbidden string list |
| Refrain from always / never / all / none | lint: banned absolutes in options |
| Avoid overlapping choices (mutually exclusive) | pairwise entailment among options (§3.2) |
| Avoid "Which of the following statements is correct?" | lint: forbidden stem patterns |
| Write questions throughout the term, not in one batch | analogue: generate at delivery time from fresh retrieval, not pre-generated in bulk at enrolment |

Two guidelines are deliberately **inverted** for mechanisation. "Write throughout the term"
becomes "generate lazily at delivery"; and "instruct students to choose the best answer" is
UI copy rather than a question property, because the grader takes `correct_index` literally and
never adjudicates "more correct".

---

## 5. Decisions and open questions

### 5.1 Resolved

| Question | Decision |
|---|---|
| **NLI model choice** | **MNLI cross-encoder**, not CLIP. The entailment checks in §3.3 and §3.9 need a three-way judgement: entailed, contradicted, or neutral. A cross-encoder gives that judgement directly. A CLIP text tower gives only topical similarity, and topical similarity cannot tell support from contradiction (§3.3). `openai/clip-vit-base-patch32` is replaced, and the 512-dim CLIP space is removed. The MNLI cross-encoder and the `bge-small-en-v1.5` text encoder both run in-process through `transformers` + `torch`. |
| **Retrieval** | The model writes a search query for the day. FTS (`QUERY_FTS_INDEX`, BM25) ranks the chunks of the article. The item cites the top-k chunks. Dense vector search is not the retriever. |
| **Embeddings** | `bge-small-en-v1.5` (384-dim, L2-normalised), stored on `Chunk`. Vector similarity measures topical relatedness, not truth (§3.3). The stored vectors serve the validator checks (near-duplicate options, give-away stem) and offline evaluation (coverage, redundancy). Delete the column when a cheaper signal replaces the checks. |
| **Image-bearing questions** | **Dropped.** With CLIP gone there is no image embedding space, and images were never downloaded anyway. Items are text-only. The `Image` node stays in the graph schema as an unused future option. |
| **Cross-article questions** | **Never.** Every item must be answerable from its own article's evidence alone (§1.2). Referrer / `ACCESSED_FROM` data is retained as graph metadata — it is still worth knowing which article a visit came from — but it does not enter question generation. |

### 5.2 Open

Not yet decided — do not treat the above as settled where it touches these.

1. **Stem-sufficiency probe semantics.** "Answer from stem + evidence alone, then match against
   options" is well-defined but expensive; it may be generation-time-only.
2. **Difficulty calibration (J3).** `difficulty` is currently model self-report and is
   unvalidated. Real difficulty should be estimated from observed correctness on
   `LEARNER_ERROR` vs `CORRECT`, which requires delivery history that does not exist yet.
3. **Retry budget.** One retry on cross-field failure (§1.4) and one regeneration on
   `ITEM_FAULT` are assumed. Both need tuning against the observed fault rate, which does not
   exist until the pipeline runs.

---

## See also

- `docs/data-model.md` — node/relationship schema, incl. the proposed `Page` topology split
- `AGENTS.md` — subsystem layout, conventions, milestone plan (M2 = question generation)
