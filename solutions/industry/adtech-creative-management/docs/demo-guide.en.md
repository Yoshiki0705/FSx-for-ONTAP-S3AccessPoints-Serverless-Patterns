# Creative Asset Management — Asset Cataloging and Brand Compliance Check Demo Guide

🌐 **Language / 言語**: [日本語](demo-guide.md) | English | [한국어](demo-guide.ko.md) | [简体中文](demo-guide.zh-CN.md) | [繁體中文](demo-guide.zh-TW.md) | [Français](demo-guide.fr.md) | [Deutsch](demo-guide.de.md) | [Español](demo-guide.es.md)

## Executive Summary

This demo shows a pipeline that automatically catalogs advertising creative assets and checks brand compliance. Visual analysis with Rekognition and brand guideline compliance checks with Bedrock automate quality control in ad production.

**Core message of the demo**: AI analyzes creative assets automatically, verifies compliance with brand guidelines, and generates the asset catalog.

**Estimated time**: 3–5 minutes

---

## Target Audience & Persona

| Item | Details |
|------|------|
| **Role** | Creative operations manager / brand manager |
| **Daily work** | Asset management, checking brand guideline compliance, compliance review |
| **Challenge** | Wants to check brand compliance of a large number of creative assets efficiently, and find problem content early |
| **Expected outcome** | Less effort to build the asset catalog, and early detection of compliance violations |

### Persona: Sato-san (Creative Operations Manager)

- Manages hundreds of creative assets (banners, videos, images for social media) every day
- "I want to detect assets that violate the brand guidelines automatically in advance and reduce the review load"
- Wants to automate adding metadata to assets and cataloging them, to make them easier to search

---

## Demo Scenario: Cataloging Creative Assets and Compliance Checks

### Overall Workflow

```
Creative assets  →  automatic detection  →  visual analysis / brand check  →  asset catalog
 (FSx for ONTAP)              S3 AP        Rekognition / Textract / Bedrock     S3 + SNS alert
```

---

## Step-by-Step Deployment and Validation

### Step 1: Check the prerequisites

```bash
# Check the AWS CLI version
aws --version   # v2.x required

# Check the SAM CLI version
sam --version   # 1.x or later

# Check the Python version
python3 --version  # 3.9 or later

# Check the AWS credentials
aws sts get-caller-identity
```

### Step 2: Clone the repository and change directory

```bash
git clone https://github.com/Yoshiki0705/FSx-for-ONTAP-S3AccessPoints-Serverless-Patterns.git fsxn-s3ap-serverless-patterns
cd fsxn-s3ap-serverless-patterns/solutions/industry/adtech-creative-management
```

### Step 3: Place the sample data for testing

Place the sample data on the FSx for ONTAP volume with the following structure:

```
/creative-assets/
  campaigns/
    summer-2026/
      banner-001.jpeg       # Web banner ad
      banner-002.png        # Image for social media
      video-001.mp4         # Video ad (15 seconds)
  brand/
    logo-usage-001.png      # Logo usage example
    product-shot-001.tiff   # Product photo
```

**Brand guidelines JSON (place it in the output bucket)**:
```json
{
  "brand_name": "SampleBrand",
  "required_terms": ["SampleBrand", "official"],
  "prohibited_terms": ["lowest price", "No.1", "industry first"],
  "required_disclaimers": ["*Individual opinion", "*Results vary from person to person"],
  "prohibited_moderation_categories": ["Explicit Nudity", "Violence", "Drugs"],
  "dimension_constraints": {
    "min_width": 300,
    "min_height": 250,
    "max_file_size_mb": 5000
  }
}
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
# SAM build
# Prerequisite: AWS SAM CLI is required. sam build packages the code and the shared layer automatically.
sam build

# Deploy (copy samconfig.toml.example and edit it)
cp samconfig.toml.example samconfig.toml
# Edit parameter_overrides in samconfig.toml

# Or deploy directly
sam deploy \
  --stack-name fsxn-adtech-demo \
  --parameter-overrides \
    S3AccessPointAlias=<your-s3ap-alias> \
    S3AccessPointName=<your-s3ap-name> \
    VpcId=<your-vpc-id> \
    PrivateSubnetIds=<subnet-1>,<subnet-2> \
    NotificationEmail=<your-email@example.com> \
    BrandGuidelinesS3Key=brand-guidelines.json \
    ModerationConfidenceThreshold=80 \
    MaxTagsPerAsset=50 \
  --capabilities CAPABILITY_IAM CAPABILITY_AUTO_EXPAND \
  --region ap-northeast-1
```

### Step 5: Verify the deployment

```bash
# Check the stack status
aws cloudformation describe-stacks \
  --stack-name fsxn-adtech-demo \
  --query "Stacks[0].StackStatus" \
  --region ap-northeast-1

# List the Lambda functions
aws lambda list-functions \
  --query "Functions[?contains(FunctionName, 'adtech')].FunctionName" \
  --region ap-northeast-1
```

### Step 6: Run the workflow manually

```bash
# Get the Step Functions ARN
STATE_MACHINE_ARN=$(aws cloudformation describe-stacks \
  --stack-name fsxn-adtech-demo \
  --query "Stacks[0].Outputs[?OutputKey=='WorkflowStateMachineArn'].OutputValue" \
  --output text \
  --region ap-northeast-1)

# Run the workflow manually
EXECUTION_ARN=$(aws stepfunctions start-execution \
  --state-machine-arn $STATE_MACHINE_ARN \
  --region ap-northeast-1 \
  --query "executionArn" \
  --output text)

echo "Execution ARN: $EXECUTION_ARN"
```

### Step 7: Monitor the execution state

```bash
# Check the execution state
aws stepfunctions describe-execution \
  --execution-arn $EXECUTION_ARN \
  --query "status" \
  --region ap-northeast-1

# Check the execution history by step
aws stepfunctions get-execution-history \
  --execution-arn $EXECUTION_ARN \
  --region ap-northeast-1 \
  --output table
```

### Step 8: Check the output

```bash
# Get the output bucket name
OUTPUT_BUCKET=$(aws cloudformation describe-stacks \
  --stack-name fsxn-adtech-demo \
  --query "Stacks[0].Outputs[?OutputKey=='OutputBucketName'].OutputValue" \
  --output text \
  --region ap-northeast-1)

# Check the report by execution ID
EXECUTION_ID=$(echo $EXECUTION_ARN | rev | cut -d':' -f1 | rev)
aws s3 ls s3://${OUTPUT_BUCKET}/reports/${EXECUTION_ID}/ --region ap-northeast-1

# Check the asset catalog (JSON)
aws s3 cp \
  s3://${OUTPUT_BUCKET}/reports/${EXECUTION_ID}/asset-catalog.json \
  - --region ap-northeast-1 | python3 -m json.tool

# Check the flagged assets (moderation violations)
aws s3 cp \
  s3://${OUTPUT_BUCKET}/reports/${EXECUTION_ID}/flagged-assets.json \
  - --region ap-northeast-1 | python3 -m json.tool
```

### Step 9: Check the CloudWatch metrics

```bash
# Check the processing statistics metrics
aws cloudwatch get-metric-statistics \
  --namespace FSxN-S3AP-Patterns \ # allow:naming
  --metric-name SuccessCount \
  --dimensions Name=UseCase,Value=adtech-creative-management \
  --start-time $(date -v-1H +%Y-%m-%dT%H:%M:%S) \
  --end-time $(date +%Y-%m-%dT%H:%M:%S) \
  --period 3600 \
  --statistics Sum \
  --region ap-northeast-1
```

---

## Validation Checklist

| Check item | How to check | Expected result |
|------------|---------|--------------|
| Media file detection | Step Functions execution log | The Discovery step returns the number of asset files |
| Label extraction | Check `asset-catalog.json` | Each asset has up to 50 tags |
| Moderation check | Check `flagged-assets.json` | Problem content is listed with flags |
| Text extraction | Check the asset catalog | Text overlays are extracted |
| Brand compliance check | Check compliance_status in the catalog | compliant / non-compliant are judged correctly |
| SNS alert | Check for the email | A notification email arrives only when there is a moderation violation |

---

## Troubleshooting

| Symptom | Cause | Resolution |
|------|------|--------|
| Discovery Lambda timeout | Access from inside the VPC to the S3 AP fails | Check the NetworkOrigin setting. For an Internet Origin AP, run outside the VPC or go through a NAT Gateway |
| Rekognition call error | The Region lacks the service, or model access is not granted | Check that Rekognition is available in the Region |
| Textract call error | Cross-region settings are incomplete | Check the us-east-1 setting in shared/cross_region_client.py |
| Bedrock call fails | Model access is not permitted | Enable model access in the Bedrock console |
| `AccessDenied` on S3 AP | Wrong ARN format in the IAM policy | Check that you use the `arn:aws:s3:{region}:{account}:accesspoint/{name}` format |
| Brand guidelines not found | Wrong S3 key | Check the `BrandGuidelinesS3Key` parameter and the file path in the output bucket |

> If a deployment or a run misbehaves, see the shared [deployment guide](../../../../docs/en/deployment-guide.md#troubleshooting).
> It lists the common deployment errors plus the symptom of "runs that succeed but produce empty results", organized by symptom.

---

## Storyboard (5 sections / 3–5 minutes)

### Section 1: Problem Statement（0:00–0:45）

**Narration summary**:
> Hundreds of creative assets are produced every day. Checking brand guideline compliance by hand takes effort, and problem content can be missed.

**Key Visual**: creative asset list, brand guidelines PDF

### Section 2: Data Discovery（0:45–1:30）

**Narration summary**:
> EventBridge Scheduler starts the workflow every day at 00:00 UTC. The Discovery Lambda detects creative assets automatically through the S3 AP and filters media files of 5 GB or less.

**Key Visual**: Step Functions graph, execution log of the Discovery step

### Section 3: Visual Analysis（1:30–2:30）

**Narration summary**:
> The Visual Analyzer analyzes each asset with Rekognition: label extraction (up to 50 tags), text detection and moderation checks. Problem content is flagged automatically.

**Key Visual**: Rekognition label results, moderation detection results

### Section 4: Brand Compliance（2:30–3:45）

**Narration summary**:
> Textract extracts the text overlays. Bedrock checks them against the brand terminology guidelines and judges compliant or non-compliant, including whether prohibited terms or required disclaimers are present.

**Key Visual**: text extraction results, brand compliance check results (compliant / non-compliant)

### Section 5: Asset Catalog（3:45–5:00）

**Narration summary**:
> The Report Lambda generates the asset catalog automatically as JSON + CSV. Assets with moderation violations are flagged "requires-review" and raise an SNS alert. Reviewers only need to check the problem assets.

**Key Visual**: asset catalog JSON, CSV file, SNS notification email

---

## Cleanup

```bash
# Delete the data in the output bucket
aws s3 rm s3://${OUTPUT_BUCKET} --recursive --region ap-northeast-1

# Delete the stack
aws cloudformation delete-stack \
  --stack-name fsxn-adtech-demo \
  --region ap-northeast-1

# Wait until the deletion completes
aws cloudformation wait stack-delete-complete \
  --stack-name fsxn-adtech-demo \
  --region ap-northeast-1

echo "Cleanup complete"
```

---

## Technical Notes

| Component | Role |
|--------------|------|
| Step Functions | Workflow orchestration (parallel Map State) |
| Lambda (Discovery) | Detects media files from the S3 AP |
| Lambda (Visual Analyzer) | Rekognition labels + moderation + text detection |
| Lambda (Text Compliance) | Textract text extraction + Bedrock brand check |
| Lambda (Report) | Generates the asset catalog + SNS alert |

### Fallback

| Scenario | Response |
|---------|------|
| Rekognition call fails | Record the error after 3 retries with exponential backoff |
| Textract extraction fails | Record the error after 3 retries with exponential backoff |
| Bedrock inference fails | Notify through SNS after 3 retries with exponential backoff |
| Corrupted file or unsupported format | Record the error and continue processing the remaining files |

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


![Step Functions Graph View (SUCCEEDED)](../../../../docs/screenshots/masked/uc19-demo/step-functions-graph-view.png)

## Capture Guide

### Preparation

```bash
# Create the Lambda package
cd solutions/industry/adtech-creative-management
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

