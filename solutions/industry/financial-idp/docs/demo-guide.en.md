# Contract and Invoice Automatic Processing — Demo Guide

🌐 **Language / 言語**: [日本語](demo-guide.md) | English | [한국어](demo-guide.ko.md) | [简体中文](demo-guide.zh-CN.md) | [繁體中文](demo-guide.zh-TW.md) | [Français](demo-guide.fr.md) | [Deutsch](demo-guide.de.md) | [Español](demo-guide.es.md)

> Note: This translation is produced by Amazon Bedrock Claude. Contributions to improve translation quality are welcome.

## Executive Summary

This demo demonstrates an automated processing pipeline for contracts and invoices. By combining OCR-based text extraction with entity extraction, it automatically generates structured data from unstructured documents.

**Core Demo Message**: Automatically digitize paper-based contracts and invoices, and instantly extract and structure critical information such as amounts, dates, and business partners.

**Estimated Duration**: 3–5 minutes

---

## Target Audience & Persona

| Item | Details |
|------|------|
| **Role** | Accounting Department Manager / Contract Management Lead |
| **Daily Tasks** | Invoice processing, contract management, payment approval |
| **Challenges** | Manual entry of large volumes of paper documents is time-consuming |
| **Expected Outcomes** | Automation of document processing and reduction of input errors |

### Persona: Yamada-san (Accounting Department Leader)

- Processes 200+ invoices monthly
- Faces challenges with errors and delays from manual entry
- "I want to automatically extract amounts and payment due dates when invoices arrive"

---

## Demo Scenario: Invoice Batch Processing

### Overall Workflow

```
Document Scan       OCR Processing     Entity            Structured Data
(PDF/Image)    →   Text Extraction →  Extraction &  →   Output (JSON)
                                       Classification
                                       (AI Analysis)
```

---

## Storyboard (5 Sections / 3–5 minutes)

### Section 1: Problem Statement (0:00–0:45)

**Narration Summary**:
> Over 200 invoices arrive monthly. Manually entering amounts, dates, and business partners is time-consuming and error-prone.

**Key Visual**: List of numerous PDF invoice files

### Section 2: Document Upload (0:45–1:30)

**Narration Summary**:
> Simply place scanned documents on the file server, and the automated processing pipeline starts automatically.

**Key Visual**: File upload → Automatic workflow initiation

### Section 3: OCR & Extraction (1:30–2:30)

**Narration Summary**:
> Extract text with OCR, and AI determines document type. Automatically classify invoices, contracts, and receipts, and extract key fields from each document.

**Key Visual**: OCR processing progress, document classification results

### Section 4: Structured Output (2:30–3:45)

**Narration Summary**:
> Output extraction results as structured data. Amounts, payment due dates, business partner names, invoice numbers, etc. are available in JSON format.

**Key Visual**: Extraction results table (invoice number, amount, due date, business partner)

### Section 5: Validation & Report (3:45–5:00)

**Narration Summary**:
> AI evaluates the confidence of extraction results and flags low-confidence items. Understand overall processing status with a processing summary report.

**Key Visual**: Results with confidence scores, processing summary report

---

## Screen Capture Plan

| # | Screen | Section |
|---|------|-----------|
| 1 | Invoice PDF file list | Section 1 |
| 2 | Automatic workflow initiation | Section 2 |
| 3 | OCR processing & document classification results | Section 3 |
| 4 | Structured data output (JSON/table) | Section 4 |
| 5 | Processing summary report | Section 5 |

---

## Narration Outline

| Section | Time | Key Message |
|-----------|------|--------------|
| Problem | 0:00–0:45 | "Manually processing 200 invoices per month is unsustainable" |
| Upload | 0:45–1:30 | "Automated processing starts just by placing files" |
| OCR | 1:30–2:30 | "Document classification and field extraction with OCR + AI" |
| Output | 2:30–3:45 | "Immediately available as structured data" |
| Report | 3:45–5:00 | "Confidence evaluation highlights areas requiring human review" |

---

## Sample Data Requirements

| # | Data | Purpose |
|---|--------|------|
| 1 | Invoice PDFs (10 files) | Main processing target |
| 2 | Contract PDFs (3 files) | Document classification demo |
| 3 | Receipt images (3 files) | Image OCR demo |
| 4 | Low-quality scans (2 files) | Confidence evaluation demo |

---

## Timeline

### Achievable within 1 week

| Task | Time Required |
|--------|---------|
| Sample document preparation | 3 hours |
| Pipeline execution verification | 2 hours |
| Screen capture acquisition | 2 hours |
| Narration script creation | 2 hours |
| Video editing | 4 hours |

### Future Enhancements

- Automatic integration with accounting systems
- Approval workflow integration
- Multi-language document support (English, Chinese)

---

## Technical Notes

| Component | Role |
|--------------|------|
| Step Functions | Workflow orchestration |
| Lambda (OCR Processor) | Document text extraction with Textract |
| Lambda (Entity Extractor) | Entity extraction with Bedrock |
| Lambda (Classifier) | Document type classification |
| Amazon Athena | Aggregation and analysis of extracted data |

### Fallback

| Scenario | Response |
|---------|------|
| OCR accuracy degradation | Use pre-processed text |
| Bedrock latency | Display pre-generated results |

---

*This document is a production guide for technical presentation demo videos.*

---

## About Output Destination: FSx for ONTAP S3 Access Point (Pattern A)

UC2 financial-idp is classified as **Pattern A: Native S3AP Output**
(see `docs/output-destination-patterns.md`).

**Design**: Invoice OCR results, structured metadata, and BedRock summaries are all written back via FSx for ONTAP S3 Access Point to the **same FSx for ONTAP volume** as the original invoice PDFs. No standard S3 bucket is created ("no data movement" pattern).

**CloudFormation Parameters**:
- `S3AccessPointAlias`: S3 AP Alias for reading input data
- `S3AccessPointOutputAlias`: S3 AP Alias for writing output (can be the same as input)

**Deployment Example**:
```bash
# Prerequisite: AWS SAM CLI. `sam build` packages the code and the shared layer automatically.
sam build

sam deploy \
  --stack-name fsxn-financial-idp-demo \
  --parameter-overrides \
    S3AccessPointAlias=eda-demo-s3ap-XYZ-ext-s3alias \
    S3AccessPointOutputAlias=eda-demo-s3ap-XYZ-ext-s3alias \
    ... (other required parameters)
```

**View from SMB/NFS Users**:
```
/vol/invoices/
  ├── 2026/05/invoice_001.pdf          # Original invoice
  └── summaries/2026/05/                # AI-generated summary (within same volume)
      └── invoice_001.json
```

For AWS specification constraints, refer to
[the "AWS Specification Constraints and Workarounds" section in the project README](../README.en.md#key-s3-access-point-constraints)
and [`docs/output-destination-patterns.md`](../../../../docs/output-destination-patterns.md).

---

## Verified UI/UX Screenshots

Following the same approach as Phase 7 UC15/16/17 and UC6/11/14 demos, we target **UI/UX screens that end users actually see in their daily work**. Technical views (Step Functions graphs, CloudFormation stack events, etc.) are consolidated in `docs/verification-results-*.md`.

### Verification Status for This Use Case

- ⚠️ **E2E Verification**: Partial functionality only (additional verification recommended in production)
- 📸 **UI/UX Capture**: ✅ SFN Graph completed (Phase 8 Theme D, commit 081cc66)

### Captured in 2026-05-10 Redeployment Verification (UI/UX Focus)

#### UC2 Step Functions Graph view (SUCCEEDED)

![UC2 Step Functions Graph view (SUCCEEDED)](../../../../docs/screenshots/masked/uc2-demo/uc2-stepfunctions-graph.png)

Step Functions Graph view is the most critical end-user screen that visualizes the execution status of each Lambda / Parallel / Map state with colors.

### Existing Screenshots (Applicable from Phase 1-6)

![UC2 Step Functions Graph view (SUCCEEDED)](../../../../docs/screenshots/masked/uc2-demo/step-functions-graph-succeeded.png)

### UI/UX Target Screens for Re-verification (Recommended Capture List)

- S3 output bucket (textract-results/, comprehend-entities/, reports/)
- Textract OCR result JSON (fields extracted from contracts and invoices)
- Comprehend entity detection results (organization names, dates, amounts)
- Bedrock-generated summary reports

### Capture Guide

1. **Preparation**:
   - Verify prerequisites with `bash scripts/verify_phase7_prerequisites.sh` (check for shared VPC/S3 AP)
   - Package Lambda with `UC=financial-idp bash scripts/package_generic_uc.sh`
   - Deploy with `bash scripts/deploy_generic_ucs.sh UC2`

2. **Sample Data Placement**:
   - Upload sample files to `invoices/` prefix via S3 AP Alias
   - Start Step Functions `fsxn-financial-idp-demo-workflow` (input `{}`)

3. **Capture** (close CloudShell/terminal, mask username in browser top-right):
   - Overview of S3 output bucket `fsxn-financial-idp-demo-output-<account>`
   - Preview of AI/ML output JSON (refer to `build/preview_*.html` format)
   - SNS email notification (if applicable)

4. **Masking**:
   - Auto-mask with `python3 scripts/mask_uc_demos.py financial-idp-demo`
   - Apply additional masking as needed following `docs/screenshots/MASK_GUIDE.md`

5. **Cleanup**:
   - Delete with `bash scripts/cleanup_generic_ucs.sh UC2`
   - VPC Lambda ENI release takes 15-30 minutes (AWS specification)

---

## FlexClone Scenario: Point-in-Time FlexClone for Quarterly Audits

### Overview

Triggered by a quarterly compliance event, a point-in-time copy of the financial document volume
is created with FlexClone. The audit team gets a read-only
SMB/NTFS share, and data lineage records provide a tamper-evidence trail.

**Value of FlexClone**:
- Create a point-in-time copy required by regulation instantly
- Read-only access control for the audit team through NTFS ACLs
- Tamper detection of the data through input_checksum (tamper evidence)
- No impact on the production volume (no I/O contention)

### Architecture

```
Compliance Event (Quarterly)
    │
    └── Step Functions Pipeline
            ├── Lambda: Create Snapshot (audit_Q2_2026)
            ├── Lambda: Create FlexClone (Read-Only Junction)
            ├── Lambda: Create CIFS Share (NTFS ACL)
            ├── Lambda: Record Lineage (input_checksum + timestamp)
            └── SNS: Notify Audit Team
```

### Prerequisites

```bash
# Set environment variables
export STACK_NAME="fsxn-flexclone-pipeline"
export ONTAP_MGMT_IP="10.0.1.100"
export ONTAP_SECRET="fsxn/ontap-credentials"
export SVM_UUID="xxxxxxxx-xxxx-xxxx-xxxx-xxxxxxxxxxxx"
export SVM_NAME="svm-finance"
export FINANCIAL_VOLUME_UUID="xxxxxxxx-xxxx-xxxx-xxxx-xxxxxxxxxxxx"
export S3AP_ALIAS="fsxn-finance-s3ap-xxx-ext-s3alias"
export S3AP_NAME="fsxn-finance-s3ap"
export SNS_TOPIC_ARN="arn:aws:sns:ap-northeast-1:123456789012:audit-notifications"
export VPC_ID="vpc-xxx"
export SUBNET_IDS="subnet-aaa,subnet-bbb"
export SG_ID="sg-xxx"
export QUARTER="Q2_2026"
```

### Step 1: Deploy the pipeline

```bash
sam deploy \
  --stack-name "${STACK_NAME}" \
  --parameter-overrides \
    S3AccessPointAlias="${S3AP_ALIAS}" \
    S3AccessPointName="${S3AP_NAME}" \
    VpcId="${VPC_ID}" \
  --capabilities CAPABILITY_NAMED_IAM \
  --resolve-s3
```

### Step 2: Create the FlexClone for the quarterly audit

```bash
# Run the audit pipeline
aws stepfunctions start-execution \
  --state-machine-arn "arn:aws:states:ap-northeast-1:123456789012:stateMachine:fsxn-s3ap-flexclone-pipeline" \
  --input '{
    "volume_uuid": "'"${FINANCIAL_VOLUME_UUID}"'",
    "snapshot_name": "audit_'"${QUARTER}"'_'"$(date +%Y%m%d_%H%M%S)"'",
    "clone_name": "audit_'"${QUARTER}"'",
    "junction_path": "/audit/'"${QUARTER}"'",
    "security_style": "ntfs",
    "s3ap_alias": "'"${S3AP_ALIAS}"'",
    "file_prefix": "audit/'"${QUARTER}"'/",
    "output_prefix": "audit/'"${QUARTER}"'/_lineage/",
    "operation": "list_and_metadata",
    "process_files": true,
    "create_cifs_share": true,
    "svm_name": "'"${SVM_NAME}"'",
    "share_name": "audit_'"${QUARTER}"'",
    "share_comment": "'"${QUARTER}"' Quarterly Audit - Read Only"
  }'
```

### Step 3: SMB access from the audit team

```powershell
# Mount over SMB from a Windows client (audit team)
net use A: \\svm-finance.corp.local\audit_Q2_2026 /user:CORP\audit_team /persistent:yes

# Confirm read-only access
dir A:\
# → contracts\  invoices\  statements\  ...

# Tamper detection: writes to files are rejected
echo test > A:\test.txt
# → Access is denied.
```

### Step 4: Check the lineage records

```bash
# Check the lineage metadata through the S3 AP
aws s3 cp "s3://${S3AP_ALIAS}/audit/${QUARTER}/_lineage/manifest.json" - | python3 -m json.tool

# Expected output: file list + checksums + timestamps
```

### Expected output

```json
{
  "snapshot_result": {
    "snapshot_name": "audit_Q2_2026_20260630_235959",
    "snapshot_uuid": "abc12345-...",
    "status": "created"
  },
  "clone_result": {
    "clone_name": "audit_Q2_2026",
    "clone_uuid": "def67890-...",
    "junction_path": "/audit/Q2_2026",
    "status": "created"
  },
  "process_result": {
    "file_count": 3847,
    "processed": 3847,
    "output_key": "audit/Q2_2026/_lineage/manifest.json"
  },
  "cifs_result": {
    "share_name": "audit_Q2_2026",
    "status": "created"
  }
}
```

### Cleanup

```bash
# Cleanup after the audit period ends
# Note: check the retention period required by regulation before deleting

# Delete the CIFS share
# curl -X DELETE "https://${ONTAP_MGMT_IP}/api/protocols/cifs/shares/${SVM_UUID}/audit_${QUARTER}"

# Delete the FlexClone
# curl -X DELETE "https://${ONTAP_MGMT_IP}/api/storage/volumes/<clone_uuid>"

# Delete the stack
aws cloudformation delete-stack --stack-name "${STACK_NAME}"
aws cloudformation wait stack-delete-complete --stack-name "${STACK_NAME}"
```

### References

- [FlexClone Serverless Patterns Guide](../../../../docs/guides/flexclone-serverless-patterns-en.md)
- [AWS Blog: Accelerate development refresh cycles with FSx for ONTAP cloning](https://aws.amazon.com/blogs/storage/accelerate-development-refresh-cycles-and-optimize-cost-with-amazon-fsx-for-netapp-ontap-cloning/)

---

## Related Documentation

> If a deployment or a run misbehaves, see the shared [deployment guide](../../../../docs/en/deployment-guide.md#troubleshooting).
> It lists the common deployment errors plus the "runs that succeed while producing nothing" symptoms by signature.
