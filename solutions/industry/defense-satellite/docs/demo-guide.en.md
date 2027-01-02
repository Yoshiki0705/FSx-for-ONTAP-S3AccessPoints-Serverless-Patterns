# Defense and Space — Satellite Image Analysis Pipeline Demo Guide

🌐 **Language / 言語**: [日本語](demo-guide.md) | English | [한국어](demo-guide.ko.md) | [简体中文](demo-guide.zh-CN.md) | [繁體中文](demo-guide.zh-TW.md) | [Français](demo-guide.fr.md) | [Deutsch](demo-guide.de.md) | [Español](demo-guide.es.md)

## Executive Summary

Satellite imagery data (Sentinel, Landsat, commercial SAR) keeps growing, and the copy-based workflows of conventional NAS make time and cost a problem. This demo shows a zero-copy architecture built on an FSx for ONTAP S3 Access Point, and a Step Functions pipeline that automates satellite image tiling, object detection, change detection and geo enrichment. Serverless processing keeps security intact through NTFS ACL integration.

## Target Audience & Persona

| Item | Details |
|------|------|
| **Use case ID** | UC15 |
| **Industry** | Defense and space |
| **Main persona** | Ministry of Defense imagery analyst / space situational awareness officer |
| **Role** | Acquire and analyze satellite imagery and write change detection reports |
| **Challenge** | Large volumes of satellite images are processed by hand, which limits timeliness and coverage |
| **Expected outcome** | Automatic object detection and change detection with AI/ML shorten the analysis cycle from hours to minutes |
| **Technical level** | Proficient with GIS tools, basic level with cloud infrastructure |

## Demo Scenario

```mermaid
graph LR
    A[Acquire satellite images] --> B[FSx for ONTAP S3 AP]
    B --> C[Step Functions workflow]
    C --> D[Discovery]
    D --> E[Tiling]
    E --> F[Object Detection<br/>Rekognition/SageMaker]
    F --> G[Change Detection]
    G --> H[Geo Enrichment]
    H --> I[Alert Generation]
    I --> J[SNS notification]
    F --> K[S3 output bucket]
    G --> L[DynamoDB change history]
```

**Workflow overview**:

1. Place satellite images (GeoTIFF) on the FSx for ONTAP volume (accessible through the S3 AP)
2. Step Functions discovers and tiles the images automatically
3. Detect objects with Rekognition (< 5MB) or SageMaker (≥ 5MB), depending on image size
4. Compare with past images using geohash-based change detection
5. Generate enriched detection results with coordinate information
6. Send an alert through SNS when an anomaly is detected

## Step-by-Step Deployment and Validation

### Step 1: Check the prerequisites

Confirm that the following environment is in place:

- AWS account, ap-northeast-1 Region
- FSx for ONTAP + S3 Access Point already configured
- `defense-satellite/template-deploy.yaml` already deployed (`EnableSageMaker=false`)
- AWS CLI v2 installed
- Appropriate IAM permissions (CloudFormation, Step Functions, S3, Lambda, Rekognition)

```bash
# Check the AWS CLI
aws --version
aws sts get-caller-identity

# Check connectivity to the S3 Access Point
aws s3 ls s3://<your-ap-ext-s3alias>/ --max-items 5
```

### Step 2: Clone the repository and change directory

```bash
git clone https://github.com/Yoshiki0705/FSx-for-ONTAP-S3AccessPoints-Serverless-Patterns.git fsxn-s3ap-serverless-patterns
cd fsxn-s3ap-serverless-patterns/solutions/industry/defense-satellite
```

### Step 3: Place the sample data for testing

```bash
# Upload a sample GeoTIFF through the S3 Access Point
aws s3 cp sample-satellite.tif \
  s3://<s3-ap-arn>/satellite/2026/05/tokyo_bay.tif
```

### Step 4: SAM build and deploy

```bash
# Prerequisite: AWS SAM CLI is required. sam build packages the code and the shared layer automatically.
sam build

sam deploy \
  --stack-name fsxn-uc15-demo \
  --parameter-overrides \
    S3AccessPointAlias=<your-ap-ext-s3alias> \
    VpcId=<vpc-id> \
    PrivateSubnetIds=<subnet-ids> \
    NotificationEmail=ops@example.com \
  --capabilities CAPABILITY_NAMED_IAM \
  --resolve-s3 \
  --region ap-northeast-1
```

Deployment takes about 5 minutes. Confirm in the CloudFormation console that the stack status becomes `CREATE_COMPLETE`.

### Step 5: Run the workflow manually

```bash
# Run Step Functions
aws stepfunctions start-execution \
  --state-machine-arn <uc15-StateMachineArn> \
  --input '{}'
```

- Check the Step Functions graph in the AWS console (Discovery → Map → Tiling → ObjectDetection → ChangeDetection → GeoEnrichment → AlertGeneration)
- Check the time to SUCCEEDED (usually 2-3 minutes)

### Step 6: Check the output

Check the hierarchy of the S3 output bucket:

```bash
# Tiling results
aws s3 ls s3://<output-bucket>/tiles/

# Object detection results
aws s3 ls s3://<output-bucket>/detections/

# Geo enriched results
aws s3 ls s3://<output-bucket>/enriched/
```

Output structure:
- `tiles/YYYY/MM/DD/<basename>/metadata.json`
- `detections/<tile_key>_detections.json`
- `enriched/YYYY/MM/DD/<tile_id>.json`

Additional checks:
- Check the EMF metrics in CloudWatch Logs
- Check the change detection history in the DynamoDB `change-history` table
- Confirm that the SNS notification email arrived

## Validation Checklist

| # | Item | Expected result | How to check |
|---|----------|----------|----------|
| 1 | CloudFormation stack creation | `CREATE_COMPLETE` | AWS console |
| 2 | Step Functions execution | `SUCCEEDED` | Execution history |
| 3 | Tiling output | metadata.json under `tiles/` | S3 bucket |
| 4 | Object detection output | JSON under `detections/` | S3 bucket |
| 5 | Geo enrichment output | JSON under `enriched/` | S3 bucket |
| 6 | Change detection history | A record is added to DynamoDB | DynamoDB console |
| 7 | Alert notification | SNS email received | Check the email |
| 8 | EMF metrics | Custom metrics in CloudWatch | CloudWatch console |

## Frequently Asked Questions

**Q. How is SAR data (Sentinel-1 HDF5) handled?**
A. The Discovery Lambda classifies it as `image_type=sar`, and Tiling can be implemented with an HDF5 parser (rasterio or h5py). Object Detection requires a dedicated SAR analysis model (SageMaker).

**Q. What is the basis for the image size threshold (5MB)?**
A. It is the upper limit of the Bytes parameter of the Rekognition DetectLabels API. Through S3 it can go up to 15MB. The prototype uses the Bytes route.

**Q. How accurate is change detection?**
A. The current implementation is a simple comparison based on bbox area. For full operation, semantic segmentation on SageMaker is recommended.

**Q. Can it be moved to GovCloud?**
A. The same template works by changing `ap-northeast-1` to `us-gov-west-1`. It covers DoD CC SRG, CSfC and FedRAMP.

**Q. What are the points for cost optimization?**
A. Enable the SageMaker Endpoint only in real operation (`EnableSageMaker=true`). Rekognition alone is enough for development and demos.

## Troubleshooting

| Symptom | Cause | Resolution |
|------|------|--------|
| Step Functions is `FAILED` | Lambda timeout | Increase the Lambda memory and timeout. For a VPC Lambda, it may be waiting for the ENI to be created |
| `AccessDenied` from the S3 AP | Wrong Resource ARN format in the IAM policy | Use the format `arn:aws:s3:{region}:{account}:accesspoint/{name}/object/*` |
| Rekognition returns `ImageTooLargeException` | The image is over 5MB | Redeploy with `EnableSageMaker=true`, or use DetectLabels through S3 |
| No change detection record in DynamoDB | There is nothing to compare with on the first run | Change detection works on the second run (the first run creates the baseline) |
| No SNS notification arrives | The email subscription is not confirmed | Approve the confirmation email of the SNS subscription |
| `ROLLBACK_COMPLETE` at deployment | Missing parameters or permissions | Check the error details in the CloudFormation events |

> If a deployment or a run misbehaves, see the shared [deployment guide](../../../../docs/en/deployment-guide.md#troubleshooting).
> It lists the common deployment errors plus the symptom of "runs that succeed but produce empty results", organized by symptom.

---

## About the Output Destination: selectable with OutputDestination (Pattern B)

UC15 defense-satellite supports the `OutputDestination` parameter as of the 2026-05-11 update
(see `docs/output-destination-patterns.md`).

**Target workloads**: satellite image tiling / object detection / geo enrichment

**Two modes**:

### STANDARD_S3 (default, as before)
Creates a new S3 bucket (`${AWS::StackName}-output-${AWS::AccountId}`)
and writes the AI outputs there. Only the manifest of the Discovery Lambda is written to the S3 Access Point
(as before).

```bash
# Prerequisite: AWS SAM CLI is required. sam build packages the code and the shared layer automatically.
sam build

sam deploy \
  --stack-name fsxn-defense-satellite-demo \
  --parameter-overrides \
    OutputDestination=STANDARD_S3 \
    ... (other required parameters)
```

### FSXN_S3AP ("no data movement" pattern)
Writes the tiling metadata, the object detection JSON and the geo-enriched detection results back through the FSx for ONTAP S3 Access Point
to the **same FSx for ONTAP volume** as the original satellite images.
Analysts can refer to the AI outputs directly in their existing SMB/NFS directory structure.
No standard S3 bucket is created.

```bash
sam deploy \
  --stack-name fsxn-defense-satellite-demo \
  --parameter-overrides \
    OutputDestination=FSXN_S3AP \
    OutputS3APPrefix=ai-outputs/ \
    S3AccessPointName=eda-demo-s3ap \
    ... (other required parameters)
```

**Notes**:

- Specifying `S3AccessPointName` is strongly recommended (IAM allows both the Alias form and the ARN form)
- The object size limit is 50 GB (AWS specification). A single PutObject goes up to 5 GB, so anything over 5 GB needs a multipart upload
- The ChangeDetection Lambda uses only DynamoDB, so `OutputDestination` does not affect it
- The AlertGeneration Lambda uses only SNS, so `OutputDestination` does not affect it
- For the constraints that come from the AWS specification, see
  [the project README](../README.en.md)
  and [`docs/output-destination-patterns.md`](../../../../docs/output-destination-patterns.md)

---

## Cleanup

After the demo, delete the resources with the following steps:

```bash
# Delete the CloudFormation stack
aws cloudformation delete-stack \
  --stack-name fsxn-uc15-demo \
  --region ap-northeast-1

# Wait for the deletion to finish
aws cloudformation wait stack-delete-complete \
  --stack-name fsxn-uc15-demo \
  --region ap-northeast-1

# Delete the S3 output bucket manually (if the bucket is not empty)
aws s3 rb s3://fsxn-uc15-demo-output-<account-id> --force
```

> **Note**: Releasing the ENIs of a VPC Lambda can take 15-30 minutes (an AWS specification). If the stack ends up in `DELETE_FAILED`, retry after a few minutes.

---

## Verified UI/UX Screenshots

Following the same policy as the Phase 7 UC15/16/17 and UC6/11/14 demos, the target is **the UI/UX screens that end users
actually see in daily work**. Technical views (the Step Functions graph, CloudFormation
stack events and so on) are collected in `docs/verification-results-*.md`.

### Verification Status of This Use Case

- ✅ **E2E verification**: SUCCEEDED (Phase 7 Extended Round, commit b77fc3b)
- 📸 **UI/UX capture**: ✅ done (Phase 8 Theme D, commit d7ebabd)

### Existing Screenshots (from the Phase 7 verification)

![Step Functions Graph view（SUCCEEDED）](../../../../docs/screenshots/masked/uc15-demo/step-functions-graph-succeeded.png)

![S3 output bucket](../../../../docs/screenshots/masked/uc15-demo/s3-output-bucket.png)

![S3 enriched output](../../../../docs/screenshots/masked/uc15-demo/s3-enriched-output.png)

![DynamoDB change history table](../../../../docs/screenshots/masked/uc15-demo/dynamodb-change-history-table.png)

![SNS notification topics](../../../../docs/screenshots/masked/uc15-demo/sns-notification-topics.png)

### UI/UX Target Screens for Re-verification (Recommended Capture List)

- S3 output bucket (detections/, geo-enriched/, alerts/)
- JSON preview of the Rekognition satellite image object detection result
- Detection results with coordinates from GeoEnrichment
- SNS alert notification email
- AI outputs on the FSx for ONTAP volume (in FSXN_S3AP mode)

### Capture Guide

1. **Preparation**:
   - Check the prerequisites with `bash scripts/verify_phase7_prerequisites.sh` (whether the shared VPC/S3 AP exist)
   - Package the Lambda with `UC=defense-satellite bash scripts/package_generic_uc.sh`
   - Deploy with `bash scripts/deploy_generic_ucs.sh UC15`

2. **Place the sample data**:
   - Upload a sample GeoTIFF under the `satellite-imagery/` prefix through the S3 AP Alias
   - Start the Step Functions `fsxn-defense-satellite-demo-workflow` (input `{}`)

3. **Capture** (close CloudShell and the terminal, and black out the user name at the top right of the browser):
   - Overview of the S3 output bucket `fsxn-defense-satellite-demo-output-<account>`
   - Preview of the AI/ML output JSON (detections, geo-enriched)
   - SNS email notification (the notification from AlertGeneration)

4. **Masking**:
   - Mask automatically with `python3 scripts/mask_uc_demos.py defense-satellite-demo`
   - Add masks as needed by following `docs/screenshots/MASK_GUIDE.md`

5. **Cleanup**:
   - Delete with `bash scripts/cleanup_generic_ucs.sh UC15`
   - Releasing the VPC Lambda ENIs takes 15-30 minutes (an AWS specification)
