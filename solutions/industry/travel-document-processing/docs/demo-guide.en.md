# Travel and Hospitality — Reservation Document Processing / Facility Inspection Image Analysis Demo Guide

🌐 **Language / 言語**: [日本語](demo-guide.md) | English | [한국어](demo-guide.ko.md) | [简体中文](demo-guide.zh-CN.md) | [繁體中文](demo-guide.zh-TW.md) | [Français](demo-guide.fr.md) | [Deutsch](demo-guide.de.md) | [Español](demo-guide.es.md)

## Executive Summary

This demo shows an automated analysis pipeline for hotel and ryokan reservation documents and facility inspection images. Reservation data extraction with Textract/Comprehend and facility condition analysis with Rekognition/Bedrock automate operational efficiency and facility quality maintenance.

**Core message of the demo**: AI analyzes reservation documents automatically to extract structured data, and generates condition scores and maintenance recommendations from facility inspection images.

**Estimated time**: 3–5 minutes

---

## Target Audience & Persona

| Item | Details |
|------|------|
| **Role** | Hotel chain operations manager / facility management lead |
| **Daily work** | Reservation management, facility inspection, maintenance planning, quality control |
| **Challenge** | Manual processing of a large number of reservation documents, and a quantitative view of facility condition |
| **Expected outcome** | Shorter document processing time and visible facility quality |

---

## Demo Scenario: Automating Reservation Document Processing and Facility Condition Analysis

### Overall Workflow

```
Reservation documents / facility images  →  automatic detection  →  data extraction / condition analysis  →  report generation
 (FSx for ONTAP)           S3 AP      Textract / Rekognition    S3 + SNS
```

---

## Step-by-Step Deployment and Validation

### Step 1: Check the prerequisites

```bash
aws --version          # AWS CLI v2
sam --version          # SAM CLI
python3 --version      # Python 3.9+
aws sts get-caller-identity
```

### Step 2: Clone the repository and change directory

```bash
git clone https://github.com/Yoshiki0705/FSx-for-ONTAP-S3AccessPoints-Serverless-Patterns.git fsxn-s3ap-serverless-patterns
cd fsxn-s3ap-serverless-patterns/solutions/industry/travel-document-processing
```

### Step 3: Place the sample data for testing

Place the sample data on the FSx for ONTAP volume with the following structure:

```
/reservations/
  2026/06/booking-confirmation-001.pdf    # Booking confirmation
  2026/06/cancellation-notice-002.pdf     # Cancellation notice
  2026/06/guest-correspondence-003.pdf    # Guest correspondence
/inspections/
  2026/06/room-101-bathroom.jpg           # Guest room inspection image
  2026/06/lobby-entrance.png              # Common area inspection image
  2026/06/exterior-wall-north.tiff        # Exterior inspection image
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

cp samconfig.toml.example samconfig.toml
# Edit samconfig.toml

sam deploy \
  --stack-name fsxn-travel-demo \
  --parameter-overrides \
    S3AccessPointAlias=<your-s3ap-alias> \
    S3AccessPointName=<your-s3ap-name> \
    VpcId=<your-vpc-id> \
    PrivateSubnetIds=<subnet-1>,<subnet-2> \
    NotificationEmail=<your-email@example.com> \
  --capabilities CAPABILITY_IAM CAPABILITY_AUTO_EXPAND \
  --region ap-northeast-1
```

### Step 5: Run the workflow manually

```bash
STATE_MACHINE_ARN=$(aws cloudformation describe-stacks \
  --stack-name fsxn-travel-demo \
  --query "Stacks[0].Outputs[?OutputKey=='WorkflowStateMachineArn'].OutputValue" \
  --output text --region ap-northeast-1)

EXECUTION_ARN=$(aws stepfunctions start-execution \
  --state-machine-arn $STATE_MACHINE_ARN \
  --region ap-northeast-1 --query "executionArn" --output text)
```

### Step 6: Check the output

```bash
OUTPUT_BUCKET=$(aws cloudformation describe-stacks \
  --stack-name fsxn-travel-demo \
  --query "Stacks[0].Outputs[?OutputKey=='OutputBucketName'].OutputValue" \
  --output text --region ap-northeast-1)

TODAY=$(date +%Y-%m-%d)
aws s3 ls s3://${OUTPUT_BUCKET}/reports/${TODAY}/ --region ap-northeast-1

# Check the reservation processing summary
aws s3 cp s3://${OUTPUT_BUCKET}/reports/${TODAY}/reservation-summary.json \
  - --region ap-northeast-1 | python3 -m json.tool

# Check the facility condition report
aws s3 cp s3://${OUTPUT_BUCKET}/reports/${TODAY}/facility-condition.json \
  - --region ap-northeast-1 | python3 -m json.tool
```

---

## Validation Checklist

| Check item | How to check | Expected result |
|------------|---------|--------------|
| Reservation document detection | Step Functions log | Discovery returns the number of document files |
| Data extraction | reservation-summary.json | Guest name, dates, room type and amount are included |
| Multilingual support | Test with an English document | Language detection + selection of an appropriate model |
| Facility condition analysis | facility-condition.json | A cleanliness score (0–100) is included |
| Maintenance recommendations | facility-condition.json | Recommendations generated by Bedrock are included |
| Error handling | errors/ directory | Error records for documents that failed extraction |

---

## Troubleshooting

| Symptom | Cause | Resolution |
|------|------|--------|
| Discovery Lambda timeout | S3 AP access failure | Check the NetworkOrigin setting |
| Textract error | Cross-Region settings are incomplete | Check the connection settings to us-east-1 |
| Language detection failure | Poor scan quality | A high-resolution scan is recommended |
| `AccessDenied` | Wrong IAM policy ARN format | Check the `arn:aws:s3:{region}:{account}:accesspoint/{name}` format |

> If a deployment or a run misbehaves, see the shared [deployment guide](../../../../docs/en/deployment-guide.md#troubleshooting).
> It lists the common deployment errors plus the symptom of "runs that succeed but produce empty results", organized by symptom.

---

## Cleanup

```bash
aws s3 rm s3://${OUTPUT_BUCKET} --recursive --region ap-northeast-1
aws cloudformation delete-stack --stack-name fsxn-travel-demo --region ap-northeast-1
aws cloudformation wait stack-delete-complete --stack-name fsxn-travel-demo --region ap-northeast-1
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


![Step Functions Graph View (SUCCEEDED)](../../../../docs/screenshots/masked/uc20-demo/step-functions-graph-view.png)

## Capture Guide

### Preparation

```bash
# Create the Lambda package
cd solutions/industry/travel-document-processing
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

