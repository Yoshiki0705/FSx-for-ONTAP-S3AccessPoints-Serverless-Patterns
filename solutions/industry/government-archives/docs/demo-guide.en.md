# Government and Public Records — FOIA Response and PII Redaction Workflow Demo Guide

🌐 **Language / 言語**: [日本語](demo-guide.md) | English | [한국어](demo-guide.ko.md) | [简体中文](demo-guide.zh-CN.md) | [繁體中文](demo-guide.zh-TW.md) | [Français](demo-guide.fr.md) | [Deutsch](demo-guide.de.md) | [Español](demo-guide.es.md)

## Executive Summary

As municipal and government records management goes digital, completing PII detection and redaction within the statutory FOIA (freedom of information) deadline of 20 business days has become a heavy burden. This demo uses a serverless pipeline that combines OCR with Textract, PII detection with Comprehend and document classification with Bedrock to automate, in minutes, the redaction that used to take hours by hand. An FSx for ONTAP S3 AP gives zero-copy access to the existing file storage, and NARA GRS retention periods are managed automatically.

## Target Audience & Persona

| Item | Details |
|------|------|
| **Use case ID** | UC16 |
| **Industry** | Government and public records management |
| **Main persona** | Government agency FOIA officer / records management lead |
| **Role** | Respond to FOIA requests, and manage the classification, retention and redaction of public records |
| **Challenge** | PII detection and redaction are manual, so processing within the statutory deadline is difficult |
| **Expected outcome** | Automatic PII detection and redaction with AI cut processing time from hours to minutes and keep the statutory deadline |
| **Technical level** | Proficient with document management systems, beginner to intermediate in cloud technology |

## Demo Scenario

```mermaid
graph LR
    A[Public records PDF/images] --> B[FSx for ONTAP S3 AP]
    B --> C[Step Functions workflow]
    C --> D[OCR<br/>Textract]
    D --> E[Classification<br/>Comprehend/Bedrock]
    E --> F[PII Detection<br/>Comprehend]
    F --> G[Redaction<br/>redact]
    G --> H[Index Generation<br/>OpenSearch]
    C --> I[FOIA Deadline<br/>DynamoDB + SNS]
    G --> J[S3 output bucket]
    I --> K[Reminder notification]
```

**Workflow overview**:

1. Place public records (PDF/images) on the FSx for ONTAP volume (accessed through the S3 AP)
2. Extract OCR text with Textract
3. Classify documents with Comprehend / Bedrock (determine the confidentiality level)
4. Detect PII (personal information) entities with Comprehend
5. Redact the detected PII automatically (store only the hash and the offset)
6. Generate the index in OpenSearch (optional)
7. FOIA deadline management + SNS reminder notification

## Step-by-Step Deployment and Validation

### Step 1: Check the prerequisites

Confirm that the following environment is in place:

- AWS account, ap-northeast-1 Region
- FSx for ONTAP + S3 Access Point already configured
- Deploy `government-archives/template-deploy.yaml` (keep the cost down with `OpenSearchMode=none`)
- AWS CLI v2 installed
- Appropriate IAM permissions (CloudFormation, Step Functions, S3, Lambda, Textract, Comprehend, Bedrock)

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
cd fsxn-s3ap-serverless-patterns/solutions/industry/government-archives
```

### Step 3: Place the sample data for testing

```bash
# Upload a sample PDF (containing confidential information)
aws s3 cp sample-foia-request.pdf \
  s3://<s3-ap-arn>/archives/2026/05/req-001.pdf
```

### Step 4: SAM build and deploy

```bash
# Prerequisite: AWS SAM CLI is required. sam build packages the code and the shared layer automatically.
sam build

sam deploy \
  --stack-name fsxn-uc16-demo \
  --parameter-overrides \
    S3AccessPointAlias=<your-ap-ext-s3alias> \
    VpcId=<vpc-id> \
    PrivateSubnetIds=<subnet-ids> \
    NotificationEmail=ops@example.com \
    OpenSearchMode=none \
  --capabilities CAPABILITY_NAMED_IAM \
  --resolve-s3 \
  --region ap-northeast-1
```

Deployment takes about 5 minutes. Confirm in the CloudFormation console that the stack status becomes `CREATE_COMPLETE`.

### Step 5: Run the workflow manually

```bash
# Run Step Functions
aws stepfunctions start-execution \
  --state-machine-arn <uc16-StateMachineArn> \
  --input '{"opensearch_enabled": "none"}'
```

Test the FOIA deadline tracking:

```bash
# Register a FOIA request
aws dynamodb put-item \
  --table-name <fsxn-uc16-demo>-foia-requests \
  --item '{
    "request_id": {"S": "REQ-001"},
    "status": {"S": "PENDING"},
    "deadline": {"S": "2026-05-25"},
    "requester": {"S": "jane@example.com"}
  }'

# Run the FOIA Deadline Lambda manually
aws lambda invoke \
  --function-name <fsxn-uc16-demo>-foia-deadline \
  --payload '{}' \
  response.json && cat response.json
```

Check the SNS notification email.

### Step 6: Check the output

```bash
# OCR text result
aws s3 ls s3://<output-bucket>/ocr-results/

# Document classification result
aws s3 ls s3://<output-bucket>/classifications/

# PII detection result
aws s3 ls s3://<output-bucket>/pii-entities/

# Redacted text
aws s3 ls s3://<output-bucket>/redacted/

# Redaction metadata (sidecar)
aws s3 ls s3://<output-bucket>/redaction-metadata/
```

Output structure:
- `ocr-results/archives/2026/05/req-001.pdf.txt` (raw text)
- `classifications/archives/2026/05/req-001.pdf.json` (classification result)
- `pii-entities/archives/2026/05/req-001.pdf.json` (PII detection)
- `redacted/archives/2026/05/req-001.pdf.txt` (redacted version)
- `redaction-metadata/archives/2026/05/req-001.pdf.json`（sidecar）

## Validation Checklist

| # | Item | Expected result | How to check |
|---|----------|----------|----------|
| 1 | CloudFormation stack creation | `CREATE_COMPLETE` | AWS console |
| 2 | Step Functions execution | `SUCCEEDED` | Execution history |
| 3 | OCR text extraction | .txt under `ocr-results/` | S3 bucket |
| 4 | Document classification | JSON under `classifications/` | S3 bucket |
| 5 | PII detection | JSON under `pii-entities/` | S3 bucket |
| 6 | Redaction | Redacted text under `redacted/` | S3 bucket |
| 7 | FOIA deadline management | A record is registered in DynamoDB | DynamoDB console |
| 8 | Reminder notification | SNS email received | Check the email |

## Frequently Asked Questions

**Q. Can it support the Japanese Information Disclosure Act (30 days)?**
A. Yes, by changing `REMINDER_DAYS_BEFORE` and the hard-coded 20 business days (from US federal holidays to Japanese holidays).

**Q. Where is the original PII stored?**
A. Nowhere. `pii-entities/*.json` holds only SHA-256 hashes, and `redaction-metadata/*.json` also holds only hashes and offsets. Restoring requires rerunning from the original text.

**Q. How can the cost of OpenSearch Serverless be reduced?**
A. The minimum of 2 OCUs costs about $350 per month. Stopping it outside production is recommended.
A. Skip it with `OpenSearchMode=none`, or keep it to about $25 per month with `OpenSearchMode=managed` + `t3.small.search × 1`.

**Q. What is the path to enabling OpenSearch?**
A. `OpenSearchMode=serverless` enables full search. For FedRAMP High requirements, moving to GovCloud is recommended.

**Q. How does it work with Bedrock agents?**
A. As a next step, interactive FOIA answer generation with a Bedrock agent is planned.

## Troubleshooting

| Symptom | Cause | Resolution |
|------|------|--------|
| Textract returns `UnsupportedDocumentException` | Unsupported file format | Only PDF, PNG, JPEG and TIFF are supported. Check the file format |
| Comprehend returns `TextSizeLimitExceededException` | The text is over 100KB | Split the text before processing, or use the Comprehend batch API |
| `AccessDenied` from the S3 AP | Wrong ARN format in the IAM policy | Use the format `arn:aws:s3:{region}:{account}:accesspoint/{name}/object/*` |
| The FOIA Deadline Lambda fails | The DynamoDB table name does not match | Use the exact table name from the stack outputs |
| OpenSearch connection error | Running with `OpenSearchMode=none` | The OpenSearch-related steps are skipped by design. Redeploy with `serverless` |
| No SNS notification arrives | The email subscription is not confirmed | Approve the confirmation email of the SNS subscription |
| Textract Cross-Region error | An API that Textract lacks in ap-northeast-1 | Some Textract APIs are routed to us-east-1 (as designed) |

> If a deployment or a run misbehaves, see the shared [deployment guide](../../../../docs/en/deployment-guide.md#troubleshooting).
> It lists the common deployment errors plus the symptom of "runs that succeed but produce empty results", organized by symptom.

---

## About the Output Destination: selectable with OutputDestination (Pattern B)

UC16 government-archives supports the `OutputDestination` parameter as of the 2026-05-11 update
(see `docs/output-destination-patterns.md`).

**Target workloads**: OCR text / document classification / PII detection / redaction / documents ahead of OpenSearch

**Two modes**:

### STANDARD_S3 (default, as before)
Creates a new S3 bucket (`${AWS::StackName}-output-${AWS::AccountId}`)
and writes the AI outputs there. Only the manifest of the Discovery Lambda is written to the S3 Access Point
(as before).

```bash
# Prerequisite: AWS SAM CLI is required. sam build packages the code and the shared layer automatically.
sam build

sam deploy \
  --stack-name fsxn-government-archives-demo \
  --parameter-overrides \
    OutputDestination=STANDARD_S3 \
    ... (other required parameters)
```

### FSXN_S3AP ("no data movement" pattern)
Writes the OCR text, classification results, PII detection results, redacted documents and redaction metadata back through the FSx for ONTAP S3 Access Point
to the **same FSx for ONTAP volume** as the original documents.
Records officers can refer to the AI outputs directly in their existing SMB/NFS directory structure.
No standard S3 bucket is created.

```bash
sam deploy \
  --stack-name fsxn-government-archives-demo \
  --parameter-overrides \
    OutputDestination=FSXN_S3AP \
    OutputS3APPrefix=ai-outputs/ \
    S3AccessPointName=eda-demo-s3ap \
    ... (other required parameters)
```

**Reading back in the chain**:

UC16 is a chain in which each later Lambda reads back the output of the earlier stage (OCR → Classification →
EntityExtraction → Redaction → IndexGeneration), so it reads back from the same destination as it wrote to
with `get_bytes/get_text/get_json` of `shared/output_writer.py`.
As a result, reading back from the FSx for ONTAP S3 Access Point also works
when `OutputDestination=FSXN_S3AP`, and the whole chain runs against one consistent destination.

**Notes**:

- Specifying `S3AccessPointName` is strongly recommended (IAM allows both the Alias form and the ARN form)
- The object size limit is 50 GB (AWS specification). A single PutObject goes up to 5 GB, so anything over 5 GB needs a multipart upload
- The ComplianceCheck Lambda uses only DynamoDB, so `OutputDestination` does not affect it
- The FoiaDeadlineReminder Lambda uses only DynamoDB + SNS, so it is not affected
- The OpenSearch index is managed separately by the `OpenSearchMode` parameter (independent of `OutputDestination`)
- For the constraints that come from the AWS specification, see
  [the project README](../README.en.md)
  and [`docs/output-destination-patterns.md`](../../../../docs/output-destination-patterns.md)

---

## Cleanup

After the demo, delete the resources with the following steps:

```bash
# Delete the CloudFormation stack
aws cloudformation delete-stack \
  --stack-name fsxn-uc16-demo \
  --region ap-northeast-1

# Wait for the deletion to finish
aws cloudformation wait stack-delete-complete \
  --stack-name fsxn-uc16-demo \
  --region ap-northeast-1

# Delete the S3 output bucket manually (if the bucket is not empty)
aws s3 rb s3://fsxn-uc16-demo-output-<account-id> --force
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

![Step Functions Graph view（SUCCEEDED）](../../../../docs/screenshots/masked/uc16-demo/step-functions-graph-succeeded.png)

![S3 output bucket](../../../../docs/screenshots/masked/uc16-demo/s3-output-bucket.png)

![DynamoDB retention table](../../../../docs/screenshots/masked/uc16-demo/dynamodb-retention-table.png)

### UI/UX Target Screens for Re-verification (Recommended Capture List)

- S3 output bucket (ocr-results/, classified/, redacted/, compliance/)
- JSON preview of the Textract OCR result (Cross-Region us-east-1)
- Preview of a redacted document
- DynamoDB retention table (FOIA deadline management)
- FOIA reminder SNS email notification
- OpenSearch index (IndexGeneration result, when OpenSearchMode is enabled)
- AI outputs on the FSx for ONTAP volume (in FSXN_S3AP mode)

### Capture Guide

1. **Preparation**:
   - Check the prerequisites with `bash scripts/verify_phase7_prerequisites.sh` (whether the shared VPC/S3 AP exist)
   - Package the Lambda with `UC=government-archives bash scripts/package_generic_uc.sh`
   - Deploy with `bash scripts/deploy_generic_ucs.sh UC16`

2. **Place the sample data**:
   - Upload sample PDFs/images under the `archives/` prefix through the S3 AP Alias
   - Start the Step Functions `fsxn-government-archives-demo-workflow` (input `{}`)

3. **Capture** (close CloudShell and the terminal, and black out the user name at the top right of the browser):
   - Overview of the S3 output bucket `fsxn-government-archives-demo-output-<account>`
   - Preview of the output JSON of each OCR / Classification / Redaction stage
   - Item list of the DynamoDB retention table
   - SNS FOIA reminder email

4. **Masking**:
   - Mask automatically with `python3 scripts/mask_uc_demos.py government-archives-demo`
   - Add masks as needed by following `docs/screenshots/MASK_GUIDE.md`

5. **Cleanup**:
   - Delete with `bash scripts/cleanup_generic_ucs.sh UC16`
   - Releasing the VPC Lambda ENIs takes 15-30 minutes (an AWS specification)
