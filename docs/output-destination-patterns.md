# Output Destination Patterns Across UCs

This document catalogs the three distinct output-writing patterns used across
the 17 UCs in this project. Understanding which pattern each UC uses is
essential for:

- Deploying demos with the right parameters
- Predicting where AI/ML outputs appear in storage
- Reasoning about IAM permissions
- Answering the recurring "why is my output in a separate S3 bucket?" question

## Quick Reference

| Pattern | UCs | Output destination |
|---------|-----|-------------------|
| **A. Native S3AP output** (original design, now with unified API) | UC1, UC2, UC3, UC4, UC5 | FSx for ONTAP S3 Access Point (same volume as input) |
| **B. Selectable via `OutputDestination`** | UC9, UC10, UC11, UC12, UC14, **UC15, UC16, UC17** | Standard S3 (default) OR FSx for ONTAP S3 AP |
| **C. Standard S3 only** (partial) — see the status note below for UC6, UC7, UC8 and UC13 | UC6, UC7, UC8, UC13 | Standard S3 (Athena results require this per AWS spec) |

Pattern A and B both deliver the "no data movement" promise for the AI/ML
outputs; they differ only in whether the choice is a fixed parameter
(`S3AccessPointOutputAlias`) or a runtime switch (`OutputDestination`).

**Note on UC15-UC17 (as of 2026-05-11)**: Originally designed with a
hybrid approach (discovery manifests to S3AP, processing results to
standard S3 only), they are now Pattern B — processing Lambdas read
`OutputWriter.from_env()` and can write all outputs either to a
standard S3 bucket (default) or FSx for ONTAP S3 AP (opt-in). Discovery Lambdas
continue to write manifests directly to S3AP via the existing
`S3_ACCESS_POINT_OUTPUT` env var (unchanged).

**Status note on UC6, UC7, UC8 and UC13 (read from `main` on 2026-12-23)**: the
Quick Reference above and the Pattern C section still describe these four UCs
as they were before `OutputDestination` reached them. They are no longer
Standard-S3-only. What `main` contains:

- `solutions/industry/{semiconductor-eda,genomics-pipeline,energy-seismic}/template.yaml`
  (UC6, UC7, UC8) define `OutputDestination` (default `STANDARD_S3`, allowed
  `STANDARD_S3` / `FSXN_S3AP`), the `OutputS3AP*` parameters and the
  `UseStandardS3` / `UseFsxnS3AP` conditions. Their `template-deploy.yaml` files
  mark the same parameters "(Phase 9)". The merge into `template.yaml` is
  commit `8405cff9` (#53, 2026-07-03). UC13 (`education-research`)
  `template.yaml` carries the same parameter and conditions; its
  `template-deploy.yaml` has no Phase label, so this document does not date
  UC13 to a phase.
- These handlers call `OutputWriter.from_env()`:
  UC6 `metadata_extraction`, `report_generation`;
  UC7 `qc`, `variant_aggregation`, `summary`;
  UC8 `anomaly_detection`, `seismic_metadata`, `compliance_report`;
  UC13 `ocr`, `classification`, `citation_analysis`, `metadata`.
- UC6, UC7 and UC8 are therefore a partial Pattern B. The Athena stage is
  unchanged: the workgroup's `OutputLocation` is still
  `s3://${OutputBucket}/athena-results/`, the Athena handlers
  (UC6 `drc_aggregation`, UC7 and UC8 `athena_analysis`) do not use
  `OutputWriter`, and `OutputBucket` has no `Condition`, so the bucket exists in
  `FSXN_S3AP` mode too. The "zero standard S3 footprint" statement under
  Pattern B does not hold for them.
- Evidence level: unit tests patch `OutputWriter` for UC6 (`test_metadata_extraction`),
  UC7 (`test_qc`, `test_variant_aggregation`) and UC8 (`test_anomaly_detection`,
  `test_seismic_metadata`). [`verification-evidence/`](verification-evidence/README.md)
  holds deployed-run listings for UC11 and UC14 to UC17 only, so no deployed
  `FSXN_S3AP` run is recorded for UC6, UC7, UC8 or UC13. This note is based on
  reading the templates and handlers, not on a new deployment.

The rest of this document keeps its original wording as the record of the
design at the time; the Rollout History table has the matching rows.

## Pattern A: Native S3AP Output (UC1-UC5, UC15-UC17)

### As of 2026-05-11: UC1-UC5 also accept Pattern B parameters

Starting 2026-05-11, UC1-UC5 templates were extended to **also** accept the
Pattern B parameter set (`OutputDestination`, `OutputS3APAlias`,
`OutputS3APPrefix`, `S3AccessPointName`, `OutputS3APName`), providing a
unified deployment API across all UCs that support FSx for ONTAP S3 AP output.

**Backward compatibility**:
- `S3AccessPointOutputAlias` (legacy) remains usable and takes effect when
  `OutputS3APAlias` is empty
- Default `OutputDestination=FSXN_S3AP` preserves the existing behavior for
  users who don't specify the new parameter
- No handler code changes — the `S3_ACCESS_POINT_OUTPUT` env var continues
  to be read and is now resolved via a fallback chain:
  `OutputS3APAlias` → `S3AccessPointOutputAlias` → `S3AccessPointAlias`

**Recommended deployment** (new):
```bash
aws cloudformation deploy \
  --template-file solutions/industry/legal-compliance/template-deploy.yaml \
  --stack-name fsxn-legal-compliance-demo \
  --parameter-overrides \
    S3AccessPointAlias=eda-demo-s3ap-XYZ-ext-s3alias \
    OutputS3APAlias=eda-demo-s3ap-XYZ-ext-s3alias \
    OutputDestination=FSXN_S3AP \
    ... (other params)
```

**Legacy deployment** (still works):
```bash
aws cloudformation deploy \
  --template-file solutions/industry/legal-compliance/template-deploy.yaml \
  --stack-name fsxn-legal-compliance-demo \
  --parameter-overrides \
    S3AccessPointAlias=eda-demo-s3ap-XYZ-ext-s3alias \
    S3AccessPointOutputAlias=eda-demo-s3ap-XYZ-ext-s3alias \
    ... (other params)
```

### Original design (Pattern A)

**CloudFormation parameter** (legacy, still supported):
```yaml
S3AccessPointOutputAlias:
  Type: String
  Description: FSx for ONTAP S3 Access Point Alias (出力書き込み用、入力と同じ AP でも可)
```

**Lambda handler pattern**:
```python
from shared.s3ap_helper import S3ApHelper

s3ap_output = S3ApHelper(os.environ["S3_ACCESS_POINT_OUTPUT"])
s3ap_output.put_object(
    key="summaries/2026/05/contract_001.json",
    body=json.dumps(output),
    content_type="application/json",
)
```

**Deployment example**:
```bash
aws cloudformation deploy \
  --template-file solutions/industry/legal-compliance/template-deploy.yaml \
  --stack-name fsxn-legal-compliance-demo \
  --parameter-overrides \
    S3AccessPointAlias=eda-demo-s3ap-XYZ-ext-s3alias \
    S3AccessPointOutputAlias=eda-demo-s3ap-XYZ-ext-s3alias \
    ... (other params)
```

**Characteristics**:
- No `AWS::S3::Bucket` resource in the template — zero standard S3 footprint
- Input and output can be the same S3AP (colocation) or different APs on the
  same FSx volume (e.g., different AP policies for producer vs. consumer)
- Original design pattern — simpler templates, no `Condition`-based branching
- Downside: users cannot easily switch to standard S3 for debugging or
  integration with S3-lifecycle-aware consumers

## Pattern B: Selectable via `OutputDestination` (UC9-12, UC14)

**CloudFormation parameters** (new as of 2026-05-10):
```yaml
OutputDestination:
  Type: String
  Default: "STANDARD_S3"
  AllowedValues: ["STANDARD_S3", "FSXN_S3AP"]
OutputS3APAlias:
  Type: String
  Default: ""  # falls back to S3AccessPointAlias
OutputS3APPrefix:
  Type: String
  Default: "ai-outputs/"
S3AccessPointName:
  Type: String
  Default: ""  # bare name, not alias, for IAM ARN form
OutputS3APName:
  Type: String
  Default: ""
```

**Lambda handler pattern**:
```python
from shared.output_writer import OutputWriter

output_writer = OutputWriter.from_env()
# Resolves to Standard S3 or FSx for ONTAP S3 AP based on OUTPUT_DESTINATION env var
output_writer.put_json(
    key="tags/2026/05/sku001.json",
    data={"status": "SUCCESS", "labels": [...]},
)
```

**Deployment examples**:
```bash
# STANDARD_S3 mode (default — keeps existing behavior)
aws cloudformation deploy \
  --parameter-overrides OutputDestination=STANDARD_S3 \
  ...

# FSXN_S3AP mode (writes AI outputs back to FSx for ONTAP volume)
aws cloudformation deploy \
  --parameter-overrides \
    OutputDestination=FSXN_S3AP \
    OutputS3APPrefix=ai-outputs/uc11/ \
    S3AccessPointName=eda-demo-s3ap \
  ...
```

**Characteristics**:
- The `AWS::S3::Bucket` resource is created conditionally
  (`Condition: UseStandardS3`) — in FSXN_S3AP mode, the stack has zero
  standard S3 footprint
- IAM policies are dual-form: they grant `s3:PutObject` on either the
  standard bucket ARN OR the S3AP alias + ARN, driven by `!If` conditions
- Gracefully handles FSx for ONTAP S3 AP permission quirks by supporting both alias
  form (`arn:aws:s3:::<alias>/*`) and ARN form
  (`arn:aws:s3:<region>:<account>:accesspoint/<name>/object/*`) — the Phase 7
  learning is baked in
- AWS verified: UC11 + UC14 deployed 2026-05-10 in FSXN_S3AP mode, both
  SUCCEEDED. See [`verification-evidence/`](verification-evidence/README.md) (UC11, UC14).

## Pattern C: Standard S3 Only (UC6, UC7, UC8, UC13)

These UCs use Amazon Athena to query metadata written by the pipeline. AWS
explicitly states that Athena query results cannot be written to an FSx for ONTAP
S3 Access Point:

> "Athena writes query results to an Amazon S3 bucket, not to the FSx for ONTAP volume."
>
> — [Query files with SQL using Amazon Athena (FSx for ONTAP User Guide)](https://docs.aws.amazon.com/fsx/latest/ONTAPGuide/tutorial-query-data-with-athena.html)

Because the whole output pipeline in these UCs is structured around a
single `OutputBucket` (metadata + athena-results + reports prefixes), the
standard S3 bucket is kept as the only output destination. See
[FR-1 in fsxn-s3ap-improvements.md](aws-feature-requests/fsxn-s3ap-improvements.md#fr-1)
for the requested AWS enhancement.

**Future enhancement**: Split the outputs of Pattern C UCs into two:
- `athena-results/` → standard S3 (required)
- `metadata/` + `reports/` → FSx for ONTAP S3 AP (optional via `OutputDestination=FSXN_S3AP`)

This would require refactoring to use `OutputWriter` for non-Athena outputs
while keeping the Athena Workgroup's `ResultConfiguration.OutputLocation`
pointing to standard S3.

## How to Tell Which Pattern a UC Uses

1. Look for `OutputDestination` parameter → Pattern B
2. Look for `S3AccessPointOutputAlias` parameter → Pattern A
3. Look for `AthenaWorkgroup` resource AND only `OutputBucketName` →
   Pattern C

Or simply check the template's `Resources:` section: if
`OutputBucket: Type: AWS::S3::Bucket` has no `Condition:` and the template
has no `S3AccessPointOutputAlias` parameter, it's Pattern C.

## Rollout History

| Date | Milestone |
|------|-----------|
| Phase 1 | UC1-UC5 designed with Pattern A from day 1 |
| Phase 2 | UC6, UC7, UC8, UC9, UC10, UC11, UC12, UC13, UC14 designed with Pattern C |
| Phase 7 | UC15-UC17 designed with Pattern A+C hybrid (discovery manifests to S3AP, processing results to standard S3) |
| 2026-05-10 morning | UC11 + UC14 refactored from Pattern C to Pattern B. AWS verified FSXN_S3AP mode end-to-end |
| 2026-05-10 afternoon | UC9 + UC10 + UC12 refactored from Pattern C to Pattern B. Unit tests pass, AWS deploy pending |
| 2026-05-11 morning | UC1-UC5 extended to accept Pattern B parameters (`OutputDestination`, `OutputS3APAlias`, `OutputS3APPrefix`, `S3AccessPointName`, `OutputS3APName`) while keeping `S3AccessPointOutputAlias` as optional legacy. Default `OutputDestination=FSXN_S3AP` preserves existing behavior. Handler code unchanged (still reads `S3_ACCESS_POINT_OUTPUT` env var, which now resolves via the new fallback chain). This unifies the CFN-level API across UC1-5 (Pattern A) and UC9/10/11/12/14 (Pattern B). |
| **2026-05-11 afternoon** | **UC15 + UC16 + UC17 refactored from Pattern A+C hybrid to full Pattern B.** Processing Lambda handlers migrated from direct `s3.put_object(Bucket=OUTPUT_BUCKET, ...)` to `OutputWriter.from_env()`. Added symmetric `get_bytes/get_text/get_json` to `shared/output_writer.py` so UC16's chain (OCR→Classification→EntityExtraction→Redaction→IndexGeneration) reads previous-stage artifacts from the same destination as the producer. Templates gained `OutputDestination`/`OutputS3APAlias`/`OutputS3APPrefix`/`OutputS3APName` params, `UseStandardS3`/`UseFsxnS3AP` conditions, conditional `OutputBucket` resource, and conditional IAM policies. Default remains `STANDARD_S3` (backward compatible). Tests: 148 PASS (34+52+34+28 shared). Discovery Lambdas unchanged (still use S3_ACCESS_POINT_OUTPUT). |
| TBD | Handler code migration: Pattern A (UC1-5) UC handlers could optionally migrate from `S3ApHelper(os.environ["S3_ACCESS_POINT_OUTPUT"]).put_object()` to `OutputWriter.from_env().put_json()` for full consistency with Pattern B handlers |
| 2026-07-03 (commit `8405cff9`, #53) | `OutputDestination` merged into the `template.yaml` of UC6, UC7, UC8 and UC13; their handlers (listed in the status note above) read `OutputWriter.from_env()`. Athena results stay in the standard S3 bucket. No deployed `FSXN_S3AP` run is recorded for these UCs |
| Done in part (see the 2026-07-03 row) | Consider Pattern C → Pattern B (partial) refactor for UC6, UC7, UC8, UC13 (non-Athena artifacts could be FSXN_S3AP selectable) |

## Cross-Reference

- [aws-feature-requests/fsxn-s3ap-improvements.md](aws-feature-requests/fsxn-s3ap-improvements.md) — requested AWS enhancements including Athena result FSx for ONTAP support
- [verification-evidence/README.md](verification-evidence/README.md) — AWS verification listings for UC11 and UC14 to UC17 in FSXN_S3AP mode
- [../README.md#aws-仕様上の制約と回避策](../README.md#aws-仕様上の制約と回避策) — top-level project docs on AWS limitations
