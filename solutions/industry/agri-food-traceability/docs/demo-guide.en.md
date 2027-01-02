# Agriculture and Food — Farmland Aerial Image Analysis / Traceability Document Management Demo Guide

🌐 **Language / 言語**: [日本語](demo-guide.md) | English | [한국어](demo-guide.ko.md) | [简体中文](demo-guide.zh-CN.md) | [繁體中文](demo-guide.zh-TW.md) | [Français](demo-guide.fr.md) | [Deutsch](demo-guide.de.md) | [Español](demo-guide.es.md)

## Executive Summary

This demo shows a pipeline that detects crop anomalies in farmland drone images and automatically classifies traceability documents. Vegetation analysis with Rekognition/Bedrock and lot information extraction with Textract/Comprehend automate food safety management.

**Core message of the demo**: AI automatically detects crop anomalies in drone images, and classifies and structures traceability documents by lot.

**Estimated time**: 3–5 minutes

---

## Target Audience & Persona

| Item | Details |
|------|------|
| **Role** | Agricultural corporation quality control director / food manufacturer traceability officer |
| **Daily work** | Farmland monitoring, managing certificates of origin, managing traceability documents |
| **Challenge** | Manual management of a large number of field images and shipping documents, and early detection of origin-fraud risk |
| **Expected outcome** | Automatic analysis of aerial images and digitization of traceability documents |

---

## Step-by-Step Deployment and Validation

### Step 1: Check the prerequisites

```bash
aws --version && sam --version && python3 --version
aws sts get-caller-identity
```

### Step 2: Clone the repository and change directory

```bash
git clone https://github.com/Yoshiki0705/FSx-for-ONTAP-S3AccessPoints-Serverless-Patterns.git fsxn-s3ap-serverless-patterns
cd fsxn-s3ap-serverless-patterns/solutions/industry/agri-food-traceability
```

### Step 3: Place the sample data for testing

```
/aerial/
  field-A/2026-06-01/drone-001.tiff   # GeoTIFF (with GPS metadata)
  field-B/2026-06-01/drone-002.jpg    # JPEG with EXIF GPS
/traceability/
  harvest/lot-2026-001.pdf            # Harvest record
  shipping/manifest-2026-001.pdf      # Shipping manifest
  inspection/cert-2026-001.pdf        # Inspection certificate
```


**Example of NFS mount and file placement:**

```bash
# NFS mount of FSx for ONTAP
sudo mount -t nfs <FSx-ONTAP-DATA-LIF-IP>:/vol1 /mnt/fsxn

# Place the sample data
cp -r sample-data/* /mnt/fsxn/<prefix>/
```

### Step 4: SAM build and deploy

```bash
# Prerequisite: AWS SAM CLI is required. sam build packages the code and the shared layer automatically.
sam build
sam deploy \
  --stack-name fsxn-agri-demo \
  --parameter-overrides \
    S3AccessPointAlias=<your-s3ap-alias> \
    S3AccessPointName=<your-s3ap-name> \
    VpcId=<your-vpc-id> \
    PrivateSubnetIds=<subnet-1>,<subnet-2> \
    NotificationEmail=<your-email@example.com> \
  --capabilities CAPABILITY_IAM CAPABILITY_AUTO_EXPAND \
  --region ap-northeast-1
```

### Step 5: Run the workflow and check the results

```bash
STATE_MACHINE_ARN=$(aws cloudformation describe-stacks \
  --stack-name fsxn-agri-demo \
  --query "Stacks[0].Outputs[?OutputKey=='WorkflowStateMachineArn'].OutputValue" \
  --output text --region ap-northeast-1)

aws stepfunctions start-execution --state-machine-arn $STATE_MACHINE_ARN --region ap-northeast-1
```

---

## Validation Checklist

| Check item | Expected result |
|------------|--------------|
| Image detection | GeoTIFF/JPEG files are detected |
| Crop anomaly analysis | Anomalies with confidence ≥ 0.70 are classified |
| Unverified location | Images without GPS become "location-unverified" |
| Traceability extraction | Lot ID, date and place of origin are extracted |
| Low-confidence documents | Documents below 0.80 become "review-required" |
| Report generation | Completes within 120 seconds |

---

## Cleanup

```bash
aws cloudformation delete-stack --stack-name fsxn-agri-demo --region ap-northeast-1
```

---

*This document is a production guide for technical presentation demo videos.*
## Verified UI/UX Screenshots

### Verification Status

- ⏳ **E2E verification**: not yet performed (deployment and run planned)
- 📸 **UI/UX capture**: not yet performed (to be captured after verification)

### Recommended Capture List

The following screens are planned to be captured during verification:

- Step Functions workflow execution success screen
- Directory structure of the S3 output bucket
- JSON preview of the AI/ML processing result
- SNS notification email
- CloudWatch metrics dashboard

---


![Step Functions Graph View (SUCCEEDED)](../../../../docs/screenshots/masked/uc21-demo/step-functions-graph-view.png)

## Capture Guide

### Preparation

```bash
# Create the Lambda package
cd solutions/industry/agri-food-traceability
# Prerequisite: AWS SAM CLI is required. sam build packages the code and the shared layer automatically.
sam build

# Deploy
sam deploy --guided
```

### Capture Procedure

1. **Place the sample data**: upload test files through the S3 AP
2. **Run the workflow**: run Step Functions manually
3. **Capture the screens**:
   - Step Functions execution graph (SUCCEEDED state)
   - Overview of the S3 output bucket
   - Preview of the AI processing result JSON
   - SNS notification email (confirm receipt)
4. **Masking**: mask automatically with `python3 scripts/mask_uc_demos.py <stack-name>`

### Items to Mask

- AWS account ID (12 digits)
- Resource IDs (vpc-xxx, subnet-xxx, and so on)
- IP addresses
- Email addresses
- User name shown in the browser

> See [`docs/screenshots/MASK_GUIDE.md`](../../../../docs/screenshots/MASK_GUIDE.md) for details.

---

## Related Documentation

> If a deployment or a run misbehaves, see the shared [deployment guide](../../../../docs/en/deployment-guide.md#troubleshooting).
> It lists the common deployment errors plus the symptom of "runs that succeed but produce empty results", organized by symptom.
