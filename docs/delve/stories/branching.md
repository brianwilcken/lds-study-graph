# Starting a Delve

[Story checklist](README.md) · [Design](../design.md#starting-a-delve) · [Decisions](../research-ledger.md#delve-design-record)

## D015 Start a child investigation from a passage

**Needs** [D005](history.md#d005-trace-how-a-result-was-produced), [D014](sources.md#d014-read-an-excerpt-in-context) · **Decisions** Q6–14, Q17.1, Q38

As a researcher, I want a new line of inquiry from a passage so I can ask a narrower question
without changing my previous results.

**Acceptance criteria**

- From a direct or graph-derived passage, create and reopen a child with the exact span,
  parent revision, questions, included and excluded evidence, graph, overrides, commentary
  reference, model and source settings. Show the original question at every depth. A blank
  follow-up continues the immediate parent’s question. An explicit follow-up sets the
  question for the new branch and the default for its children.
- Create two siblings and a grandchild. Navigate among them and the root in an ordered tree.
  Later edits leave the snapshots intact. This increment saves the starting point and context.
  Mark retrieval as pending until explicitly run.

## D016 Choose how far to explore

**Needs** [D015](branching.md#d015-start-a-child-investigation-from-a-passage) · **Decisions** Q36–39

As a researcher, I want to adjust search effort for one branch so I can control the work spent
on it.

**Acceptance criteria**

- Offer configurable Low, Medium, and High presets plus optional overrides for semantic depth,
  graph hops, candidate limit, context on each side, inclusion threshold, and time limit.
  Validate values. Record preset, overrides, effective values, model, and scope.
- Create children from a customized parent. Override two settings in one. Change the defaults
  and parent model. Reopen both children and verify their original settings. A grandchild
  copies its immediate parent’s effective choices.

## D017 Find passages inside and beyond the source section

**Needs** [D016](branching.md#d016-choose-how-far-to-explore) · **Decisions** Q10–14, Q23–23.3, Q37

As a researcher, I want the selected text to find both nearby arguments and related material
elsewhere.

**Acceptance criteria**

- Run independent semantic searches concurrently using the passage. Filter both vector queries
  before ranking for the originating section and for the selected corpus respectively. When
  the section is unknown, restrict the local search to the bounded window from
  [D014](sources.md#d014-read-an-excerpt-in-context).
- Find page 28 from page 3 of a speech even when it misses the broader top results. The next
  speech is excluded locally. Deduplicate by source revision and passage while retaining both
  routes. Report partial failure if one search times out.

## D018 Explore and score the associated graph

**Needs** [D017](branching.md#d017-find-passages-inside-and-beyond-the-source-section) · **Decisions** Q10–14, Q36–39

As a researcher, I want graph evidence considered alongside semantic matches so I can see
connections to other sources.

**Acceptance criteria**

- Launch graph traversal from the passage’s entities alongside both searches. Merge all paths.
  Use the selected model to assess passages and relationships at every Delve effort level,
  rank by relevance, and record each decision. Respect all six controls and recheck scope on
  every lookup.
- Exercise a dense graph at each preset with a duplicated result, timeout, and user stop. Show
  progress, keep completed batches, and release workers. Ordinary Low Ask retains its unscored
  traversal. Verify provisional presets on the development cluster.

## D019 Choose whether to seek counterarguments

**Needs** [D018](branching.md#d018-explore-and-score-the-associated-graph) · **Decisions** Q21

As a researcher, I want my question to determine the scope of inquiry so I can explore my
faith tradition on my own terms.

**Acceptance criteria**

- Seek context, complementary teachings, qualifications, and alternative interpretations by
  default. Preserve relevant tensions found through ordinary retrieval. Record whether a
  deliberate counterargument search was explicitly requested.
- Ask about Joseph Smith’s prophetic calling, then explicitly request counterarguments. Only
  the second launches that additional search. Neither requires a classifier of foundational
  beliefs or expands permitted sources.

## D020 Receive a cited answer about the starting excerpt

**Needs** [D019](branching.md#d019-choose-whether-to-seek-counterarguments) · **Decisions** Q17.4, Q21, Q24–24.1

As a researcher, I want commentary that explains how my chosen excerpt bears on the question,
even when it scores poorly.

**Acceptance criteria**

- Complete **Delve** from a passage in one flow. Supply the starting span exactly once,
  context, selected evidence and only the active branch question. Keep the original Ask
  visible in History. Keep prior interpretations out by default.
  Persist the answer, supporting graph, and citations against the launching revision.
- Test a below-threshold seed and an inconclusive seed. Require a discussion of relevance or
  limitations. Flag missing discussion even when there is a citation. A failed answer leaves
  the discoveries readable.

## D021 Delve from an entity

**Needs** [D020](branching.md#d020-receive-a-cited-answer-about-the-starting-excerpt) · **Decisions** Q10–14, Q36

As a researcher, I want to investigate a particular person or concept so I can discover
material beyond its immediate neighbors.

**Acceptance criteria**

- Start at the selected node, preserving its identity and research path. Fetch relationships
  and evidence. Have the chosen model select relevant excerpts, use them for semantic
  searches, map new matches to entities, then evaluate further connections.
- With two similar names, start only from the chosen node. Trace a new match back to a
  selected excerpt. Test all efforts, exhausted budgets, and an empty selection without
  silently launching an unrelated search.

## D022 Delve from a relationship

**Needs** [D020](branching.md#d020-receive-a-cited-answer-about-the-starting-excerpt) · **Decisions** Q10–14, Q21

As a researcher, I want to check a specific claim in the graph against the original wording.

**Acceptance criteria**

- Preserve subject, direction, predicate, object, and supporting excerpts. Compare direct
  support, qualifications, alternative readings, and conflicting evidence within the requested
  scope. Show the wording behind each conclusion.
- Compare reversed edges and two similar claims by different speakers. Explain differences in
  context before alleging contradiction. An unsupported edge remains an investigative lead.
  Respect the explicit counterargument choice from
  [D019](branching.md#d019-choose-whether-to-seek-counterarguments).

## D023 Navigate the combined research graph

**Needs** [D021](branching.md#d021-delve-from-an-entity), [D022](branching.md#d022-delve-from-a-relationship) · **Decisions** Q6–9

As a researcher, I want to see how different branches reached the same evidence so I can
compare their reasoning.

**Acceptance criteria**

- Switch between the selected branch graph and the union of active branches. Merge shared
  entities and directed relationships without collapsing distinct source versions. List every
  contributing branch for a selected node, edge, or passage.
- Reach one source by two routes. Jump to each contributing branch and back to its parent. The
  selected evidence, questions, and correct graph appear without new inference.

## D024 Prune and restore a subtree

**Needs** [D023](branching.md#d023-navigate-the-combined-research-graph) · **Decisions** Q6–9

As a researcher, I want to put an unproductive line of inquiry aside without losing it.

**Acceptance criteria**

- Move a non-root branch and all descendants to the Recycle Bin. Remove them from active
  selection and graph paths. Keep shared discoveries in surviving branches and historical
  citations readable. No timed purge.
- Restore after restart with workers offline. Verify parentage, order, evidence, and paths
  exactly once. The corpus stays unchanged. Permanent deletion follows
  [D043](synthesis.md#d043-permanently-delete-a-pruned-subtree) after retained records are
  supported.
