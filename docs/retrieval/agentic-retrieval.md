# Agentic retrieval design

[Documentation](../README.md#retrieval)

Start the Gemma 4 26B pilot on Pluto at `http://192.168.68.58:11434`.
Run the E4B and 12B pilots on workers with those models installed. Keep
background node and edge extraction idle during the initial measurements.

## Search controls

| Effort | Maximum graph depth | Exploration time | Routing |
| --- | --- | --- | --- |
| Low (default) | 1 hop | Existing fast path | Existing one-hop traversal |
| Medium | 3 hops | 45 seconds | Selected model |
| High | 5 hops | 120 seconds | Selected model |

The **Model** selector is independent of effort. Ask sends the selection in
the `model` request field as `gemma4:e4b`, `gemma4:12b`, or `gemma4:26b`.
Pass that same choice to the traversal scorer and cited commentary. A
worker must have the selected model installed to receive the request.

One hop follows one entity-to-entity relationship and fetches its supporting
excerpts. The time budgets cover graph exploration after the initial Qdrant
lookup. Exploration can stop early when the remaining branches offer little
new evidence.

Qdrant searches the selected sources. Graph traversal also stays within those
sources by default. **Follow connections into other sources** allows graph
expansion to bring in evidence from other collections while keeping the initial
search within the selected sources.

## Traversal and workers

1. Run the existing hybrid Qdrant search and map the results to starting
   entities in Neo4j using the passage IDs.
2. Fetch candidate relationships and supporting excerpts for the current set
   of entities in a batched Neo4j read. Give Medium and High a broader candidate
   set than the current three-relationship limit per seed.
3. Have a LangGraph scoring step send batches to a shared pool of up to four
   available hosts with the selected model. Each batch supplies the question, paths so far,
   and candidate evidence. The model returns candidate IDs to explore and
   evidence IDs to retain based on relevance, how directly the excerpts support
   the claims, and whether they add something new.
4. Merge the scores, deduplicate visited paths and evidence, and preserve
   relevant evidence across sources. Validate the returned IDs, then expand the
   strongest branches that fit the remaining hop and time budgets.

Start with one async scoring node per hop. Dispatch batches to hosts as they
become free, with one in-flight ranking request per host across all searches.
When a host drops out, requeue its batch if time remains. At a hop or search
deadline, use the valid scores already returned. LangGraph runs the per-search
workflow inside FastAPI. The shared pool manages host availability and capacity
across searches.
[LangGraph workflow patterns](https://docs.langchain.com/oss/python/langgraph/workflows-agents)

## Live results and commentary

Show the initial Qdrant passages immediately. Stream the current hop and its
ceiling, completed batches, active workers, and evidence found as exploration
progresses. Add verified passages and graph connections as each hop finishes.
[LangGraph streaming](https://docs.langchain.com/oss/python/langgraph/streaming)

**Stop exploration** cancels queued work for that search and retains the
evidence already collected. When exploration completes, reaches its deadline,
or is stopped, freeze the evidence set and show **Writing the cited answer**.
Use the selected model for commentary. Stream complete paragraphs
after verifying that their citation IDs resolve to the displayed evidence.

## Evaluation

Compare Low, Medium, and High on the same corpus snapshot. Measure time to
the first results and final answer, additional relevant evidence found, and
whether the cited excerpts support the answer. Check that answers distinguish
direct source claims from interpretations and inferences. Establish the
single-worker baseline on Pluto. Once the other hosts are available, compare
one, two, and four workers under the same exploration budget to measure the
latency benefit of parallel scoring.

### 1. Divine sovereignty and eternal intelligence

If intelligence is uncreated and coeternal with God (Doctrine and Covenants
93:29), how should divine omnipotence be understood within LDS metaphysics?
Does God establish eternal laws, or does He operate in accordance with laws
that exist independently of Him? What implications does this have for His
sovereignty?

### 2. Divine foreknowledge and moral agency

How can God's perfect foreknowledge of future events be reconciled with
genuinely libertarian moral agency? If God infallibly knows an individual's
future choices, in what meaningful sense could that individual choose
otherwise? Does LDS theology necessitate a particular philosophical
understanding of time and eternity?

### 3. The metaphysical necessity of the Atonement

According to Alma 34 and Alma 42, why was an infinite and eternal Atonement
necessary to reconcile justice and mercy? Is divine justice an immutable
metaphysical reality that even God cannot violate, or is it an expression of
God's perfect nature? Could redemption have been accomplished through any
other means?

### 4. Exaltation and the ontology of Godhood

If human beings can ultimately become like God (Doctrine and Covenants 76:58
and 132:20), what ontological distinctions, if any, eternally remain between
Heavenly Father and exalted individuals? How can the plurality of divine
beings be reconciled with the scriptural affirmation of one God without
adopting polytheism in its conventional sense?

### 5. Revelation and theological epistemology

Given continuing revelation, prophetic fallibility, and historical
developments in Church teachings, what constitutes a reliable epistemological
framework for determining eternal doctrinal truth? How should Latter-day
Saints reconcile apparent conflicts between canonized scripture, prophetic
teachings, personal revelation, and subsequent authoritative pronouncements?
