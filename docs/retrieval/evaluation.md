# Retrieval pilot, December 13, 2026

[Documentation](../README.md#retrieval)

The [five design questions](agentic-retrieval.md#evaluation) ran against
19 published collections, excluding private imports. The inventory remained
at 95,783 Qdrant points, 462,151 Neo4j nodes and 1,807,549 relationships.
Extraction stayed idle. A fallback host served BGE-M3 and SPLADE++ because the two
primary embedding hosts were unreachable. Times are server-side wall seconds
from the start of hybrid lookup, excluding catalog checks and browser rendering.
The first result is ready after Qdrant. Final time includes commentary.

## Effort comparison

Gemma 4 E4B on the coordinator, one run per question and effort. Times are medians.
Counts are totals over five questions. Added passages come from the graph.
Cited additions count distinct graph passage IDs per answer.

| Effort | First results | Exploration | Final answer | Added | Cited additions |
| --- | ---: | ---: | ---: | ---: | ---: |
| Low | 0.47 | 1.85 | 6.40 | 17 | 1 |
| Medium | 0.44 | 9.91 | 14.07 | 61 | 25 |
| High | 0.44 | 19.25 | 23.01 | 98 | 17 |

All 46 paragraphs resolved to displayed passage IDs. High reached five hops
on three questions and stopped at three and four hops on the others. Hybrid
ranking varied slightly across runs, including the order of tied passages.
These are pilot measurements. More passages did not reliably improve coverage
in the answer.

### Evidence and support review

I checked the added excerpts against two specific questions per topic. The
table counts how many of those two points had direct support in the additions,
even if commentary did not cite them. Repeated versions of a claim count once.
This gives a narrow measure of new relevant evidence.

| Topic | Two points checked | Low | Medium | High |
| --- | --- | ---: | ---: | ---: |
| Sovereignty | Coeternal intelligence, God operating according to eternal laws | 0 | 2 | 2 |
| Foreknowledge | Knowledge of individuals’ futures, freedom to choose good or evil | 0 | 2 | 2 |
| Atonement | Mercy through atonement, necessity of the final sacrifice | 1 | 2 | 1 |
| Exaltation | The Father’s enduring role, unity of purpose in the Godhead | 0 | 1 | 2 |
| Revelation | Named books of the canon, policy as an application of eternal truth | 0 | 2 | 1 |

- **Sovereignty.** Medium passages 9 and 10 supplied the coeternity and
  eternal-law language. The first paragraph inferred that God established
  those laws. The John Taylor excerpt describes operation under law and leaves
  the origin of law open.
- **Foreknowledge.** Medium passages 10 and 12 support foreknowledge and
  agency separately. The answer identified the unresolved philosophical
  question. Its stated inference about choices and responsibility also
  appears directly in Neal A. Maxwell’s passage 4.
- **Atonement.** Medium passages 9–11 directly tied mercy to satisfying
  justice. High passage 14 supported Amulek’s teaching on the final sacrifice.
  The answers generally acknowledged the gap concerning the nature of justice.
- **Exaltation.** Medium passage 14 and High passage 13 supported the Father’s
  continuing role. High retrieved Jeffrey R. Holland on unity of purpose
  (25), but the answer missed that connection.
- **Revelation.** Medium passage 21 identified the canon. High cited a
  foundation in revelation (28) but left conflicts and fallibility largely
  unanswered. Citation resolution alone cannot check completeness or entailment.

## Worker and model pilots

For the first question, Gemma 4 26B Low produced two added passages
in 2.15 seconds of graph work and finished in 153.47 seconds. The first
Medium trial hit its first-hop deadline with zero completed batches. A
shorter ranking prompt and a larger first-hop share of the same 45-second
budget allowed two of four batches to finish. The retest added the coeternity
and eternal-law excerpts, cited both, and took 42.88 seconds to explore and
174.80 seconds overall. Commentary dominated latency. An earlier cold
commentary attempt exceeded the old 90-second read timeout.

A preliminary 12B Medium pilot on a different host added eight passages and cited one
on question 1. First results took 0.46 seconds and the final answer took
24.33 seconds. These pilots informed prompt and deadline tuning. They used
different hardware and model load states, so they do not isolate model speed.

### Fixed scoring workload

Gemma 4 E4B scored the same four first-hop batches from question 1 under a
45-second ceiling. Each host warmed up before measurement. Three trials
rotated the order of the configurations. Every trial completed all four
batches. Results include scheduling and scoring, excluding database lookups
and commentary.

| Hosts | Seconds per trial | Median | Speedup over baseline |
| --- | --- | ---: | ---: |
| One worker | 5.944, 3.206, 3.222 | 3.222 | 1.00× |
| Two workers | 1.692, 1.418, 1.683 | 1.683 | 1.91× |
| Four workers | 1.825, 1.410, 1.409 | 1.410 | 2.29× |

Two workers delivered most of the gain for this workload. Replaying a
prompt may benefit from model caching. Worker hardware also differs.

## Reproduce

Keep background extraction idle. Use the same published sources and the
same embedding endpoints across trials. The four-worker results above predate
the current pool. Set `BASELINE`, `COORDINATOR`, and `OTHER` to distinct names
from `LLM_HOSTS` in `scripts/cluster_hosts.py`. The baseline ran 26B and the
other host ran 12B. For a worker comparison, supply two or three LLM hosts.

```bash
export LDS_STUDY_OLLAMA_URL=http://192.168.68.68:11434
export LDS_STUDY_FASTEMBED_URL=http://192.168.68.68:8001
.venv/bin/python -m scripts.evaluate_retrieval --model gemma4:26b --hosts "$BASELINE" --questions 1 --efforts low medium
.venv/bin/python -m scripts.evaluate_retrieval --model gemma4:12b --hosts "$OTHER" --questions 1 --efforts medium
.venv/bin/python -m scripts.evaluate_retrieval --model gemma4:e4b --hosts "$COORDINATOR"
.venv/bin/python -m scripts.evaluate_retrieval --model gemma4:e4b --hosts "$BASELINE" "$COORDINATOR" "$OTHER" --questions 1 --compare-workers
```

The script saves evidence, paragraph citations, progress and timings under
`data/agentic-pilot/`. Use a different `--output` for each repeat to preserve
previous trials. It checks collection availability, index metadata and counts
before and after each run. Those checks cannot detect in-place edits that
preserve all counts. For review, compare the cited IDs with the actual
passages and check each paragraph’s attributions, distinctions between direct
claims and inferences, and treatment of unanswered questions.
