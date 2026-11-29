# FC7: DevOps FlexClone + S3AP — Dev/Test Data Refresh & CI/CD Pipeline Integration

🌐 **Language / 言語**: [日本語](README.md) | English | [한국어](README.ko.md) | [简体中文](README.zh-CN.md) | [繁體中文](README.zh-TW.md) | [Français](README.fr.md) | [Deutsch](README.de.md) | [Español](README.es.md)

📚 **Docs**: [Architecture](docs/architecture.en.md) | [Demo Guide](docs/demo-guide.en.md)

## Overview

An automation pattern combining ONTAP FlexClone with S3 Access Points to **make instant copies of production data accessible via serverless S3 API**.

This extends the workflow pioneered by EBS Volume Clones ([AWS Blog](https://aws.amazon.com/blogs/storage/accelerate-development-workflows-with-amazon-ebs-volume-clones/)) — "instant copy → use for dev/test → auto-delete" — using FSx for ONTAP FlexClone + S3 Access Points for added efficiency.

### Comparison with EBS Volume Clones

| Feature | EBS Volume Clones | FlexClone + S3AP (This UC) |
|---------|-------------------|--------------------------|
| Copy speed | Instant (seconds) | Instant (metadata-only) |
| Storage efficiency | Full copy (consumes capacity) | **Space-efficient (changed blocks only)** |
| Access method | EC2 attach required | **S3 API (serverless)** |
| AZ constraint | Same-AZ only | **Accessible from VPC-external Lambda** |
| Auto-cleanup | Manual/custom | **TTL-based auto-deletion** |
| CI/CD integration | Custom implementation | **Step Functions native** |

## Architecture

```mermaid
graph TD
    A[CI/CD Pipeline<br/>GitHub Actions / CodePipeline] -->|Start Execution| B[Step Functions]
    B --> C[Clone Manager Lambda]
    C -->|ONTAP REST API| D[Create FlexClone]
    D --> E[S3AP Provisioner Lambda]
    E -->|Configure S3AP| F[S3 Access Point]
    F --> G[Test Orchestrator Lambda]
    G -->|S3 API via S3AP| H[Run Tests]
    H --> I[Cleanup Lambda]
    I -->|ONTAP REST API| J[Delete FlexClone]
    
    K[EventBridge Scheduler] -->|TTL Sweep| I
    L[SNS] <-->|Notification| G
    M[S3 Bucket] <-->|Save Results| G
```

## Use Cases

### 1. Dev/Test Data Refresh (Daily)

Create a daily FlexClone of the production volume and provide the S3AP alias to the development team. Previous day's clone is auto-deleted before the next one is created.

```bash
# Manual trigger example
aws stepfunctions start-execution \
  --state-machine-arn arn:aws:states:ap-northeast-1:ACCOUNT:stateMachine:DevTestRefresh \
  --input '{"source_volume": "production_data", "ttl_hours": 24, "requester": "dev-team"}'
```

### 2. CI/CD Pipeline Test Data (On-demand)

Auto-triggered on PR merge or nightly builds. Cleans up immediately after tests complete.

```yaml
# GitHub Actions integration example
- name: Provision test data
  run: |
    EXECUTION_ARN=$(aws stepfunctions start-execution \
      --state-machine-arn ${{ secrets.STATE_MACHINE_ARN }} \
      --input '{"source_volume": "testdata_master", "test_suite": "integration"}' \
      --query 'executionArn' --output text)
    # Wait for completion
    aws stepfunctions describe-execution --execution-arn $EXECUTION_ARN --query 'status'
```

### 3. DR Testing (Weekly/Monthly)

Validate DR procedures against a clone of production data. Zero impact on production.

## Deployment

```bash
# Prerequisite: AWS SAM CLI required. 'sam build' packages the code and shared layer automatically.
sam build

sam deploy \
  --stack-name devops-flexclone-cicd \
  --parameter-overrides \
    OntapManagementIp=10.0.1.100 \
    OntapSecretName=fsxn/ontap-credentials \
    SvmName=svm1 \
    SourceVolumeName=production_data \
    SimulationMode=true \
  --capabilities CAPABILITY_NAMED_IAM
```

> **Note**: `template.yaml` is designed for use with SAM CLI (`sam build` + `sam deploy`).
> To deploy with raw `aws cloudformation deploy`, use `template-deploy.yaml` instead (requires pre-packaging Lambda zip files and uploading them to an S3 bucket).

## Success Metrics

| Outcome | Metric | Measurement | Human Review |
|---------|--------|-------------|--------------|
| Faster data provisioning | Clone creation time | < 60 seconds (metadata-only) | ✅ |
| Storage efficiency | Clone capacity consumption | < 5% of source volume | ✅ |
| CI/CD pipeline acceleration | Test data prep time | 90%+ reduction vs snapshots | ✅ |
| Auto-cleanup rate | TTL-expired clone deletion rate | 100% | — |
| Test reliability | Test success rate with production-equivalent data | > 95% | ✅ |

## Constraints

- FlexClone is created within the same aggregate (IOPS shared with parent)
- Writes via S3AP are limited to 5 GB max (use NFS for larger test data writes)
- Lambda VPC placement requirements depend on NetworkOrigin setting (see steering docs)
- FlexClone split converts to an independent volume (loses space efficiency)
- **FSx API propagation delay (SM-VAL-009)**: FlexClones are created via ONTAP REST API and take ~30 minutes to propagate to FSx API (`describe-volumes`). S3 AP attachment (`create-and-attach-s3-access-point`) is only possible after the volume appears in FSx API. For automation, implement polling logic that waits for `fsvol-*` ID to appear in `describe-volumes`
- **A template for the same flow without ONTAP credentials**: [`infrastructure/fsx-native-data-management/clone-with-s3ap.yaml`](../../../infrastructure/fsx-native-data-management/README.en.md) creates the clone, attaches an S3 Access Point and deletes both after a TTL with the FSx API only (79 to 110 s for a 1 GiB clone in Tokyo, two observations; [background and measurements](../../../docs/en/fsx-ontap-2026-11-updates.md)). This pattern's in-VPC Lambda and ONTAP REST API route stay as they are.
- **Creating the clone on the AWS side**: When a clone is created from the volume creation screen of the Amazon FSx console, the volume appeared in `describe-volumes` about 7 seconds after the click, and the S3 Access Points reached `AVAILABLE` after about 93 seconds (Tokyo, first generation, one observation; [Hub note](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/blob/main/docs/ja/domains/data-utilization/notes/a-console-clone-attaches-s3-access-points-in-minutes.md), in Japanese). The clone specification of the `CreateVolume` call that this path makes (`CloneConfiguration`) was published on 2026-11-23 ([What's New](https://aws.amazon.com/about-aws/whats-new/2026/11/amazon-fsx-for-netapp-ontap-additional-resources/)) and can be set from botocore 1.44.10 and AWS CLI v2 2.42.2 or later, and from `AWS::FSx::Volume` in CloudFormation. Attaching S3 Access Points to a clone is not described in the user guide or the API reference as of 2026-11-24. Automation that creates clones through the ONTAP REST API still needs the polling above

---

<!-- playbook-reading:start -->
## Read before going to production

How the constraints that surface after deploying translate into design decisions is covered in the [FSx for ONTAP Adoption Playbook](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook). The same content in two places means the copy that stops being updated outlives the one that was corrected.

- [Data Utilization](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/tree/main/docs/en/domains/data-utilization) — constraints of reaching data through an access point (every pattern)
- [Block Storage](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/tree/main/docs/en/domains/block-storage) — where the decisions concentrate for this pattern
- [Build](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/tree/main/docs/en/playbooks/04-build) — run through before production (every pattern)
<!-- playbook-reading:end -->
