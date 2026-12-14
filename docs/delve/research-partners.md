# Potential research partners for Delve

[Documentation](../README.md#delve)

**December 13, 2026 · BYU–Provo · No outreach sent**

## First contact

Start with **[Nancy Fulda](https://cs.byu.edu/directory/nancy-fulda)** at
[nfulda@cs.byu.edu](mailto:nfulda@cs.byu.edu). She directs the DRAGN Lab.
Its [invitation to collaborators](https://dragn.ai/get-involved/) explicitly
directs project inquiries to her. She coauthored a [review of religious bias
research](https://scholarsarchive.byu.edu/facpub/9613/) and a [benchmark
on religious omissions](https://arxiv.org/abs/2605.24319). Ask whether
the study below could fit her lab or a graduate student's research.
The invitation is public. Her availability for Delve is unknown.

## Draft email

**Subject** — Could a BYU student help study evidence selection in AI-assisted scripture research?

Dear Professor Fulda,

Your work on religious omissions in AI answers made me wonder what gets
left out *after* a model has already found relevant religious sources.

I’ve built a search tool for Latter-day Saint scripture and historical
texts. In one test, it cited a John Taylor passage about God operating
under eternal law, then inferred that God established those laws. The
passage left that question open.

I’m designing Delve so readers can inspect excluded passages, restore
evidence, and revisit conclusions that depended on it. I’d like to test
whether that helps readers catch unsupported inferences. Independent
readers would assess the evidence.

Would you have 20 minutes to discuss whether this could fit your lab or
a graduate student’s research? I can demonstrate the search tool and
walk through the proposed study.

Best,  
[Your name]

## Proposed pilot for the conversation

Use a few cases from the [Ask evaluation](../retrieval/evaluation.md),
including the eternal-law example. The [Delve workflow](design.md) is
designed. A first study could use prepared examples before building the
full interface.

1. Have two independent readers examine each claim in its source context.
   Distinguish direct support, plausible inference, insufficient support,
   and conflicting evidence. Record disagreements and their reasons.
2. Give participants the same initial commentary and vary the review tools.
   One group sees ordinary citations. The other can also inspect which
   passages the system excluded and restore them. Keep the available
   collection and review time equal. Randomly assign the conditions.
3. Measure how often readers correct or qualify unsupported claims and how
   often they weaken claims that still have adequate support. Have reviewers
   score the revisions without knowing which tools the participant used.

This tests whether evidence review helps readers. A separate test could
reverse the premise of paired questions and measure whether the system
consistently omits relevant counterevidence. A single overstatement in
the pilot cannot establish systematic bias.

## Other introductions worth requesting

| Researcher | Why approach them | Specific request |
| --- | --- | --- |
| [David Wingate](https://cs.byu.edu/directory/david-wingate) · [wingated@cs.byu.edu](mailto:wingated@cs.byu.edu) | He worked with faculty and students on [BYU’s faith benchmarks](https://magazine.byu.edu/article/gerrit-w-gong-ai-consortium/) and coauthored the omission study with Fulda. | Help design paired questions and independent scoring for omitted evidence. |
| [Stephen W. Liddle](https://marriott.byu.edu/directory/details?id=5352) · Information Systems | He developed the web and mobile [Scripture Citation Index](https://scriptures.byu.edu/content/talks_ajax/). The project credits BYU student researchers. | Advise on checking whether Delve recovers known links between scripture and historical discourse. |
| [Steven C. Harper](https://byustudies.byu.edu/author/steven-c-harper) · Church History and Doctrine | He edited historical documents for the Joseph Smith Papers and [joined the index team in 2026](https://scriptures.byu.edu/content/talks_ajax/). | Help readers distinguish a historical speaker’s words from a subsequent interpretation. |

Sheryl Carty coauthored both studies with Fulda. Her BYU affiliation is
listed in the [repository record](https://scholarsarchive.byu.edu/facpub/9613/).
Her current student status is unverified. Ask Fulda who is working on
these questions now.

See [research ledger entry 004](research-ledger.md#entry-004) for
the scope of the published evidence.
