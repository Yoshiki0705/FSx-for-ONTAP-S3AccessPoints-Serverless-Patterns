# Power & Utilities — Drone Image Inspection / SCADA Anomaly Detection Demo Guide

🌐 **Language / 言語**: [日本語](demo-guide.md) | English | [한국어](demo-guide.ko.md) | [简体中文](demo-guide.zh-CN.md) | [繁體中文](demo-guide.zh-TW.md) | [Français](demo-guide.fr.md) | [Deutsch](demo-guide.de.md) | [Español](demo-guide.es.md)

## Executive Summary

This demo shows a pipeline in which AI/ML services automatically analyze files on FSx for ONTAP through S3 Access Points.

**Estimated time**: 3–5 minutes

---

## Target Audience & Persona

| Item | Details |
|------|------|
| **Role** | Power utility facilities director / distribution network maintenance lead |
| **Daily work** | Drone inspection of transmission and distribution equipment, monitoring SCADA data, planning maintenance |
| **Challenge** | Huge time spent visually checking drone images, and judging the priority of SCADA alarms |
| **Expected outcome** | Automatic anomaly detection in drone images and integrated analysis of SCADA logs |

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
cd fsxn-s3ap-serverless-patterns/solutions/industry/utilities-asset-inspection
```

### Step 3: Place the sample data for testing

Place the sample data on the FSx for ONTAP volume.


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
  --stack-name fsxn-utilities-inspection-demo \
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
  --stack-name fsxn-utilities-inspection-demo \
  --query "Stacks[0].Outputs[?OutputKey=='WorkflowStateMachineArn'].OutputValue" \
  --output text --region ap-northeast-1)

aws stepfunctions start-execution \
  --state-machine-arn $STATE_MACHINE_ARN \
  --region ap-northeast-1
```

### Step 6: Check the output

```bash
OUTPUT_BUCKET=$(aws cloudformation describe-stacks \
  --stack-name fsxn-utilities-inspection-demo \
  --query "Stacks[0].Outputs[?OutputKey=='OutputBucketName'].OutputValue" \
  --output text --region ap-northeast-1)

TODAY=$(date +%Y-%m-%d)
aws s3 ls s3://${OUTPUT_BUCKET}/reports/${TODAY}/ --region ap-northeast-1
```

---

## Troubleshooting

| Symptom | Cause | Resolution |
|------|------|--------|
| Discovery Lambda times out | S3 AP access failure | Check the NetworkOrigin setting |
| `AccessDenied` | Wrong IAM policy ARN format | Check that the ARN follows `arn:aws:s3:{region}:{account}:accesspoint/{name}` |
| AI/ML service error | Region setting | Check the Cross-Region settings |

> If a deployment or a run misbehaves, see the shared [deployment guide](../../../../docs/en/deployment-guide.md#troubleshooting).
> It lists the common deployment errors plus the symptom of "runs that succeed but produce empty results", organized by symptom.

---

## Cleanup

```bash
aws s3 rm s3://${OUTPUT_BUCKET} --recursive --region ap-northeast-1
aws cloudformation delete-stack --stack-name fsxn-utilities-inspection-demo --region ap-northeast-1
aws cloudformation wait stack-delete-complete --stack-name fsxn-utilities-inspection-demo --region ap-northeast-1
```

---

*This document is a production guide for technical presentation demo videos.*
---

## About the Output Destination: selectable with OutputDestination

This pattern lets you choose where AI outputs are written with the `OutputDestination` parameter.

| Mode | Description |
|--------|------|
| `STANDARD_S3` (default) | Write to a new S3 bucket |
| `FSXN_S3AP` | Write back to the same volume through the FSx for ONTAP S3 AP (NFS/SMB users can read it directly) |

```bash
# STANDARD_S3 mode (default)
sam deploy --parameter-overrides OutputDestination=STANDARD_S3 ...

# FSXN_S3AP mode (no data movement)
sam deploy --parameter-overrides OutputDestination=FSXN_S3AP OutputS3APPrefix=ai-outputs/ ...
```

See [output-destination-patterns.md](../../../../docs/output-destination-patterns.md) for details.

---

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


![Step Functions Graph View (SUCCEEDED)](../../../../docs/screenshots/masked/uc25-demo/step-functions-graph-view.png)

## Capture Guide

### Preparation

```bash
# Create the Lambda package
cd solutions/industry/utilities-asset-inspection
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

