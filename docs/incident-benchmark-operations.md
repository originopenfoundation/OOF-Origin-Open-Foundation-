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
python -m tools.incident_benchmark score --manifest /private/path/benchmark.json --reviews /private/path/reviews.json
```

Use the incident IDs from the manifest. `show-case` checks that the original
source and both assessments still match their frozen hashes, then prints their
stored data for review. Both version labels are visible; this is not a blinded
review. The operator must protect local files and backups; being outside the
repository alone does not make a file private.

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
