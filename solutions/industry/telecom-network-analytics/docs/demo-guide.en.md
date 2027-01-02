# Telecom Network Analytics — CDR / Network Log Anomaly Detection Demo Guide

🌐 **Language / 言語**: [日本語](demo-guide.md) | English | [한국어](demo-guide.ko.md) | [简体中文](demo-guide.zh-CN.md) | [繁體中文](demo-guide.zh-TW.md) | [Français](demo-guide.fr.md) | [Deutsch](demo-guide.de.md) | [Español](demo-guide.es.md)

## Executive Summary

This demo shows an automated analysis pipeline for CDRs (call detail records) and network device logs. Traffic statistics with Athena and anomaly detection with Bedrock automate early detection of network failures and compliance reporting.

**Core message of the demo**: AI analyzes CDRs and network logs automatically, detects anomalies in real time and generates the daily report.

**Estimated time**: 3–5 minutes

---

## Target Audience & Persona

| Item | Details |
|------|------|
| **Role** | Network operations engineer / NOC operator |
| **Daily work** | Network monitoring, incident response, traffic analysis, preparing compliance reports |
| **Challenge** | Wants to find anomalies early in a large volume of CDRs and logs, and automate the reports to regulators |
| **Expected outcome** | Shorter MTTR (mean time to recovery) and less effort to prepare reports |

### Persona: Tanaka-san (Network Operations Engineer)

- Processes millions of CDRs and a large amount of syslog every day
- "I want the system to detect anomalies automatically so I only check the important alerts"
- Wants to automate the monthly network quality report for the regulator

---

## Demo Scenario: Anomaly Detection and Report Automation for a Telecom Network

### Overall Workflow

```
CDR / network logs  →  automatic detection  →  statistical analysis / anomaly detection  →  daily report
 (FSx for ONTAP)              S3 AP        Athena / Bedrock        S3 + SNS alert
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
cd fsxn-s3ap-serverless-patterns/solutions/industry/telecom-network-analytics
```

### Step 3: Place the sample data for testing

Place the sample data on the FSx for ONTAP volume with the following structure:

```
/cdr/
  2026/06/02/morning.csv       # CDR file (CSV format)
  2026/06/02/afternoon.csv
  2026/06/02/evening.parquet   # CDR file (Parquet format)
/syslog/
  2026/06/02/router01.log      # Syslog RFC 5424 format
  2026/06/02/switch01.log
```

**CDR sample data (CSV format)**:
```csv
caller_id,callee_id,duration_sec,timestamp,cell_tower_id
09012345678,09098765432,120,2026-06-02T09:15:30Z,TOWER-001
09087654321,09011112222,45,2026-06-02T09:16:00Z,TOWER-002
```

**Syslog sample data (RFC 5424 format)**:
```
<34>1 2026-06-02T09:20:00Z router01 kernel - - link-down interface GigabitEthernet0/1
<165>1 2026-06-02T09:21:00Z switch01 system - - CPU utilization 85% exceeds threshold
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
  --stack-name fsxn-telecom-demo \
  --parameter-overrides \
    S3AccessPointAlias=<your-s3ap-alias> \
    S3AccessPointName=<your-s3ap-name> \
    VpcId=<your-vpc-id> \
    PrivateSubnetIds=<subnet-1>,<subnet-2> \
    NotificationEmail=<your-email@example.com> \
    CdrSuffixFilter=".csv,.asn1,.parquet" \
    AnomalyThresholdStdDev=3 \
    CapacityThresholdPercent=80 \
  --capabilities CAPABILITY_IAM CAPABILITY_AUTO_EXPAND \
  --region ap-northeast-1
```

### Step 5: Verify the deployment

```bash
# Check the stack status
aws cloudformation describe-stacks \
  --stack-name fsxn-telecom-demo \
  --query "Stacks[0].StackStatus" \
  --region ap-northeast-1

# List the Lambda functions
aws lambda list-functions \
  --query "Functions[?contains(FunctionName, 'telecom')].FunctionName" \
  --region ap-northeast-1
```

### Step 6: Run the workflow manually

```bash
# Get the Step Functions ARN
STATE_MACHINE_ARN=$(aws cloudformation describe-stacks \
  --stack-name fsxn-telecom-demo \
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
  --stack-name fsxn-telecom-demo \
  --query "Stacks[0].Outputs[?OutputKey=='OutputBucketName'].OutputValue" \
  --output text \
  --region ap-northeast-1)

# Check the report with today's date
TODAY=$(date +%Y-%m-%d)
aws s3 ls s3://${OUTPUT_BUCKET}/reports/daily/${TODAY}/ --region ap-northeast-1

# Check the CDR traffic statistics
aws s3 cp \
  s3://${OUTPUT_BUCKET}/reports/daily/${TODAY}/cdr-stats.json \
  - --region ap-northeast-1 | python3 -m json.tool

# Check the anomaly detection results
aws s3 cp \
  s3://${OUTPUT_BUCKET}/reports/daily/${TODAY}/anomalies.json \
  - --region ap-northeast-1 | python3 -m json.tool
```

### Step 9: Check the CloudWatch metrics

```bash
# Check the processing statistics metrics
aws cloudwatch get-metric-statistics \
  --namespace FSxN-S3AP-Patterns \ # allow:naming
  --metric-name SuccessCount \
  --dimensions Name=UseCase,Value=telecom-network-analytics \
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
| CDR file detection | Step Functions execution log | The Discovery step returns the number of CDR files |
| Athena traffic statistics | Check the S3 output bucket | `cdr-stats.json` is generated |
| Syslog parsing | Step Functions execution log | The Log Analyzer step completes |
| Anomaly detection | Check `anomalies.json` | Records with anomaly flags are included (depends on the test data) |
| Daily report | Check the S3 bucket | `network-health.json` exists under `reports/daily/{today}/` |
| SNS alert | Check for the email | A notification email arrives only when there is a critical anomaly |

---

## Troubleshooting

| Symptom | Cause | Resolution |
|------|------|--------|
| Discovery Lambda timeout | Access from inside the VPC to the S3 AP fails | Check the NetworkOrigin setting. For an Internet Origin AP, run outside the VPC or go through a NAT Gateway |
| CDR parse error | The file format is unexpected | Check the `CdrSuffixFilter` parameter. Details of the error are recorded in `errors/cdr/` |
| Athena query fails | Workgroup settings are incomplete | Check the settings of the Athena workgroup and the query result bucket |
| Bedrock call fails | Model access is not permitted | Enable model access in the Bedrock console |
| `AccessDenied` on S3 AP | Wrong ARN format in the IAM policy | Check that you use the `arn:aws:s3:{region}:{account}:accesspoint/{name}` format |

> If a deployment or a run misbehaves, see the shared [deployment guide](../../../../docs/en/deployment-guide.md#troubleshooting).
> It lists the common deployment errors plus the symptom of "runs that succeed but produce empty results", organized by symptom.

---

## Storyboard (5 sections / 3–5 minutes)

### Section 1: Problem Statement（0:00–0:45）

**Narration summary**:
> Millions of CDRs and network logs accumulate every day. Manual analysis takes time to detect anomalies, and preparing reports for the regulator also takes effort.

**Key Visual**: CDR file list, accumulation status of syslog files

### Section 2: Data Discovery（0:45–1:30）

**Narration summary**:
> EventBridge Scheduler starts the workflow every day at 00:00 UTC. The Discovery Lambda detects CDR and syslog files automatically through the S3 AP.

**Key Visual**: Step Functions graph, execution log of the Discovery step

### Section 3: Traffic Analysis（1:30–2:30）

**Narration summary**:
> The CDR Analyzer aggregates call statistics with Athena. It calculates call volume by time of day, average call duration and peak concurrent connections.

**Key Visual**: Athena query results, traffic statistics chart

### Section 4: Anomaly Detection（2:30–3:45）

**Narration summary**:
> Bedrock compares against the 7-day baseline and detects anomalies beyond 3σ. Link-down and equipment failure events are also detected automatically from syslog.

**Key Visual**: anomaly detection result JSON, list of equipment failure events

### Section 5: Daily Report（3:45–5:00）

**Narration summary**:
> The Report Lambda generates the daily network health report automatically. It is stored in S3, and an SNS alert is raised if there is a critical anomaly. Operators only need to check and respond.

**Key Visual**: network health report JSON, SNS notification email

---

## Cleanup

```bash
# Delete the data in the output bucket
aws s3 rm s3://${OUTPUT_BUCKET} --recursive --region ap-northeast-1

# Delete the stack
aws cloudformation delete-stack \
  --stack-name fsxn-telecom-demo \
  --region ap-northeast-1

# Wait until the deletion completes
aws cloudformation wait stack-delete-complete \
  --stack-name fsxn-telecom-demo \
  --region ap-northeast-1

echo "Cleanup complete"
```

---

## Technical Notes

| Component | Role |
|--------------|------|
| Step Functions | Workflow orchestration (parallel Map State) |
| Lambda (Discovery) | Detects CDR/syslog files from the S3 AP |
| Lambda (CDR Analyzer) | CDR parsing + Athena traffic statistics |
| Lambda (Log Analyzer) | Syslog RFC 5424 parsing + equipment failure detection |
| Lambda (Anomaly Detector) | 3σ anomaly detection with Bedrock |
| Lambda (Report) | Daily report generation + SNS alert |

### Fallback

| Scenario | Response |
|---------|------|
| Athena query fails | Record the error after 3 retries with exponential backoff |
| Bedrock inference fails | Notify through SNS after 3 retries with exponential backoff |
| CDR parse fails | Record the error in `errors/cdr/` and continue processing the remaining files |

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


![Step Functions Graph View (SUCCEEDED)](../../../../docs/screenshots/masked/uc18-demo/step-functions-execution-succeeded.png)

## Capture Guide

### Preparation

```bash
# Create the Lambda package
cd solutions/industry/telecom-network-analytics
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

