# Transportation and Rail — Equipment Inspection Image Analysis / Maintenance Report Management Demo Guide

🌐 **Language / 言語**: [日本語](demo-guide.md) | English | [한국어](demo-guide.ko.md) | [简体中文](demo-guide.zh-CN.md) | [繁體中文](demo-guide.zh-TW.md) | [Français](demo-guide.fr.md) | [Deutsch](demo-guide.de.md) | [Español](demo-guide.es.md)

## Executive Summary

This demo shows how degradation indicators are detected automatically from railway equipment inspection images, with a low-threshold detection and human-review flag mechanism for safety-critical infrastructure. It also introduces automatic ranking of maintenance priority based on the 12-month degradation trend.

**Core message of the demo**: AI detects degradation in inspection images and classifies its severity. For safety-critical infrastructure, a low threshold plus mandatory human review minimizes the risk of missed findings.

**Estimated time**: 3–5 minutes

---

## Target Audience & Persona

| Item | Details |
|------|------|
| **Role** | Railway company track maintenance director / transport operator facilities manager |
| **Daily work** | Periodic inspection of vehicles and track, managing maintenance reports, incident response |
| **Challenge** | Visual checking of inspection images takes time, and maintenance reports are aggregated by hand |
| **Expected outcome** | Automatic anomaly detection in inspection images and structuring of maintenance reports |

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
cd fsxn-s3ap-serverless-patterns/solutions/industry/transportation-maintenance
```

### Step 3: Place the sample data for testing

```
/inspections/
  route-A/2026-06-01/
    track-section-01.jpg         # General track (standard threshold 80%)
    bridge-span-01.jpg           # Bridge (safety-critical threshold 60%)
    signal-unit-01.png           # Signaling equipment (safety-critical threshold 60%)
    rail-joint-01.tiff           # Rail joint (safety-critical threshold 60%)
/maintenance-reports/
  2026/06/report-route-A.pdf     # Maintenance report (PDF)
  2026/06/lifecycle-data.xlsx    # Lifecycle data (Excel)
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
  --stack-name fsxn-transport-demo \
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
  --stack-name fsxn-transport-demo \
  --query "Stacks[0].Outputs[?OutputKey=='WorkflowStateMachineArn'].OutputValue" \
  --output text --region ap-northeast-1)

aws stepfunctions start-execution --state-machine-arn $STATE_MACHINE_ARN --region ap-northeast-1
```

---

## Validation Checklist

| Check item | Expected result |
|------------|--------------|
| Image detection | Images are detected by route and date |
| Standard threshold detection | General track images are detected at the 80% threshold |
| Safety-critical threshold detection | Bridges, signals and rail joints are detected at the 60% threshold |
| Human review flag | Detections below 90% get `human_review_required: true` |
| Severity classification | Four levels: critical/major/minor/observation |
| Low-resolution marking | Images below 1024×768 get `requires-reinspection` |
| Maintenance report extraction | Repair history and lifecycle data are structured |
| Priority ranking | Ranking sorted by severity × component age |

---

## Troubleshooting

| Symptom | Cause | Resolution |
|------|------|--------|
| Discovery timeout | S3 AP access failure | Check the NetworkOrigin setting |
| No Rekognition result | Poor image quality | Check resolution and contrast |
| Textract fails | Cross-Region settings are incomplete | Check the us-east-1 connection settings |
| `AccessDenied` | Wrong IAM ARN format | Check the accesspoint ARN format |

> If a deployment or a run misbehaves, see the shared [deployment guide](../../../../docs/en/deployment-guide.md#troubleshooting).
> It lists the common deployment errors plus the symptom of "runs that succeed but produce empty results", organized by symptom.

---

## Cleanup

```bash
aws cloudformation delete-stack --stack-name fsxn-transport-demo --region ap-northeast-1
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


![Step Functions Graph View (SUCCEEDED)](../../../../docs/screenshots/masked/uc22-demo/step-functions-graph-view.png)

## Capture Guide

### Preparation

```bash
# Create the Lambda package
cd solutions/industry/transportation-maintenance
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

