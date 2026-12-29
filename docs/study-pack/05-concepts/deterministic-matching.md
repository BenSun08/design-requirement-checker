# Deterministic matching: preserve the path back to raw evidence

## 1. Normalize narrowly

`normalize` collapses allowed whitespace and maps selected punctuation. It does
not apply Unicode NFKC, case folding, unit conversion or semantic equivalence.
For raw `A\t\tB`, normalized `A B` maps its middle space to raw span `[1,3)`.
This is why `NormalizedText.char_sources` exists: a displayed highlight must
cover the original tabs rather than an invented one-character position.

## 2. Detect configured identity

Identity hits can come from `detection_phrase`, explicit aliases and the
function name. A nonblank expected description is searched separately.
Description hits alone require review. Overlapping identity hits from
different items can make identity ambiguous.

## 3. Associate source text

A plain-text requirement span extends forward from the phrase to the earliest
delimiter, next qualifying match or block end. Decimal punctuation inside
numbers is preserved. The span stays within its paragraph.

A separate rule links a matched `GN<number>:` heading to a unique eligible
table and its `功能描述` column. Paragraphs within one description cell can
be compared together while retaining their original locations. A shared
heading, uncertain column or omission that could hide an intervening heading
requires review. See [[docs/spec.md]] for the association and strike rules.

## 4. Classify while retaining evidence

| Evidence condition | Result |
|---|---|
| None in checked scope | RESOLVED / MISSING, no source evidence |
| Consistent active qualifying evidence | RESOLVED / CONFIGURED |
| All clean qualifying evidence fully struck | RESOLVED / STRUCK_OUT |
| Unknown strike or unexplained partial or mixed strike | UNRESOLVED / status unset |
| Only ambiguous identities or only expected-description hits | UNRESOLVED / status unset |
| Qualifying surviving description after a supported strike edit | CONFIGURED with a review reminder |
| Conflicting aligned parameters in otherwise resolved active evidence | CONFIGURED with a review reminder |

All qualifying evidence is retained. `_classify` uses non-ambiguous occurrences
for classification when they exist; ambiguous evidence elsewhere does not
necessarily prevent resolution. This nuance has a dedicated test.

Description comparison is independent: an active `延时3s` against expected
`延时2s` can be CONFIGURED + DIFFERENT. A missing item cannot prove the function
is absent outside the supported checked scope.

References: [[src/design_requirement_checker/matching.py::normalize]],
[[src/design_requirement_checker/matching.py::map_span]],
[[src/design_requirement_checker/matching.py::_search_terms]],
[[src/design_requirement_checker/matching.py::_associate_candidates]],
[[src/design_requirement_checker/matching.py::_associate_table_descriptions]],
[[src/design_requirement_checker/matching.py::_classify]],
[[tests/test_matching.py]]. Next: [practice questions](../06-learning-path/exercises.html).
