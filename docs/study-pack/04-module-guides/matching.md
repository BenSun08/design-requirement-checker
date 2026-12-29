# matching.py — deterministic evidence, not acceptance

## Purpose and dependencies

A pure engine using `re`, frozen dataclasses, collections/typing abstractions
and domain values. It imports no Qt, filesystem or Word libraries. This makes
rules reproducible with synthetic values and independently labelled tests.

## Important types and functions

`NormalizedText` pairs normalized characters with raw source spans. `normalize`
applies N1–N3; `map_span` maps a normalized match back to raw offsets.
`_Candidate` represents a phrase hit; `_Occurrence` adds association, strike and
comparison inputs. `verify` coordinates `_collect_candidates`,
`_associate_candidates` and `_classify`.

## Inputs, outputs and data flow

Input: immutable `Document`, item sequence and optional cancellation callback.
Output: a tuple of `CheckResult` in input-item order, or
`VerificationCancelled`. The application excludes disabled items before this
call; the engine itself iterates the supplied sequence.

Each block is normalized once. Identity searches use the detection phrase,
aliases and function name. A nonblank expected description also produces its
own hits. A phrase and alias at the same span share one field, which keeps
the best method (exact → normalized → alias). Other fields retain their hits.
The matcher checks cross-item overlap, forward requirement spans and eligible
GN function tables before classifying the retained evidence.

[[src/design_requirement_checker/matching.py::_collect_candidates]]
skips terms absent from a normalized block. For every possible hit,
`_find_all` still checks visible segments so an omitted region cannot
join two fragments into a match. During association of one block, repeated
raw text shares normalization rule labels. Each occurrence keeps its own
span and formatting.

## Important invariants and design reasons

Spaces/tabs/ideographic spaces and in-block breaks collapse; only selected
full-width punctuation maps. Case, units, digits, negation and operators remain
meaningful. A requirement span stops at a boundary, next match or block end.
Strike is evaluated over that span, not the paragraph. Comparison against the
expected description is independent of presence status.

## Failure modes and limits

A value after a comma may fall outside the span and make comparison unsafe.
An unknown strike or an unexplained partial or mixed strike requires review.
A complete active description can resolve certain edits under the rules in
[[docs/spec.md]]. Conflicting aligned parameters add a review reminder and
can coexist with CONFIGURED. Clean identity evidence can resolve an item
even when another occurrence is ambiguous.
Cancellation is checked immediately before each item/block search, and never
returns a partial completed result set. There is no fuzzy or semantic fallback.

References: [[src/design_requirement_checker/matching.py::verify]],
[[src/design_requirement_checker/matching.py::_classify]], [[tests/test_matching.py]].
Next: [DOCX adapter](docx-adapter.html) and [matching tutorial](../05-concepts/deterministic-matching.html).
