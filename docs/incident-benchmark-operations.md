# Incident assessment benchmark

The benchmark freezes 30 existing public incidents with at least two stored
assessment versions that reference the same current source fingerprint. It
reserves six cases for a held-out evaluation subset. Selection is deterministic
and coverage hints use only keyword matches in source records. Those hints are
not verified categories, and the split does not establish that the models or
developers have never encountered the cases.

Create a new manifest outside the website repository:

```sh
python -m tools.incident_benchmark prepare --manifest /private/path/benchmark.json
python -m tools.incident_benchmark show-case --manifest /private/path/benchmark.json --incident OOF-AII-123456
python -m tools.incident_benchmark review-pack --manifest /private/path/benchmark.json --output /private/path/review-pack.json
python -m tools.incident_benchmark score --manifest /private/path/benchmark.json --reviews /private/path/reviews.json
python -m tools.incident_benchmark score-build014 --manifest /private/path/benchmark.json --reviews /private/path/build014-reviews.json
```

Use the incident IDs from the manifest. `show-case` checks that the original
source and both assessments still match their frozen hashes, then prints their
stored data for review. Both version labels are visible; this is not a blinded
review. The operator must protect local files and backups; being outside the
repository alone does not make a file private.

`review-pack` exports all frozen source records and both assessment versions in
one new file outside the repository. It validates every case against its stored
hash before writing and refuses to replace an existing file. It includes the
held-out labels and is not blinded. Restrict its storage and distribution; the
pack itself does not contain completed reviews or establish independence.

The reviews file is a JSON array with one entry per case, containing
`incidentId`, `manifestHash`, `reviewer`, and a `criteria` object. Each criterion
uses integer `baseline` and `candidate` scores from 0 to 2, and an `evidence`
explanation. The manifest lists all criteria and the scale. Missing reviews do
not become zeroes: the output remains `INCOMPLETE` until every case and every
criterion has a submitted rating. The tool does not verify reviewer identity,
expertise, independence, evidence, regulatory correctness, or the ratings.

The manifest hash detects accidental changes but is not a digital signature or
proof of authorship. The generated manifest and review outputs are evaluation material, not proof
of correctness, approval or certification. Actual review, verified case
coverage, controlled synthetic cases, independent validation and any GIE
comparison remain separate work. Never publish private reviews or manifests
without the appropriate authorization.

## Build 014 scoring

`score-build014` uses a separate review array tied to the same frozen manifest.
Each case requires `incidentId`, `manifestHash`, `reviewer`, `build014Ratings`,
and `criticalErrors`. The six rating keys and weights are `problem_identification`
(25), `evidence_reliability` (20), `practical_prevention` (20),
`protection_verification` (15), `methodological_correctness` (10), and
`scenario_reasoning` (10). Each rating is an object containing integer
`baseline` and `candidate` scores from 0 to 2 and a nonempty `evidence` note.
`criticalErrors` contains `baseline` and `candidate` lists; use an empty list
only after checking the relevant version. Each finding needs a `type` of
`factual`, `causal`, or `methodological` and a nonempty `evidence` note.

The tool reports development and held-out splits separately. It withholds a
split's scores until all its cases have complete ratings and reports candidate
critical findings as a separate failure gate. No findings reported is not an
acceptance or independent verification. Evidence quality, reviewer independence,
controlled synthetic tests, and whether the held-out cases were previously seen
must be established separately.
