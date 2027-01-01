# FPolicy Setup Guide

🌐 **Language / 言語**: [日本語](fpolicy-setup-guide.md) | English | [한국어](fpolicy-setup-guide-ko.md) | [简体中文](fpolicy-setup-guide-zh-CN.md) | [繁體中文](fpolicy-setup-guide-zh-TW.md) | [Français](fpolicy-setup-guide-fr.md) | [Deutsch](fpolicy-setup-guide-de.md) | [Español](fpolicy-setup-guide-es.md)

**Phase 10 — ONTAP FPolicy event-driven integration**

## Overview

This guide explains how to use the FPolicy feature of FSx for ONTAP
to forward file operation events to AWS services (SQS → EventBridge → Step Functions),
step by step.

## Prerequisites

### AWS side
- The `shared/cfn/fpolicy-ingestion.yaml` stack is deployed
- The `shared/cfn/fpolicy-routing.yaml` stack is deployed
- The SQS Ingestion Queue URL is available
- The FPolicy Engine Lambda ARN is available

### ONTAP side
- An FSx for ONTAP file system is created
- An SVM (Storage Virtual Machine) is configured
- You can access it with administrator privileges

## Architecture

```
ONTAP SVM (file operations)
  → FPolicy Engine (external server / Lambda)
    → SQS Ingestion Queue
      → SQS → EventBridge Bridge Lambda
        → EventBridge Custom Bus
          → EventBridge Rule per UC
            → Step Functions
```

## ONTAP FPolicy setup steps

### Step 1: Register the FPolicy external engine

```bash
# Register the external engine with the ONTAP CLI (recommended format for ONTAP 9.11+)
# Note: the `vserver` prefix is deprecated but remains backward compatible
# Specify the Function URL of the FPolicy Engine Lambda or an ALB endpoint

fpolicy policy external-engine create \
  -vserver <svm_name> \
  -engine-name fpolicy-aws-engine \
  -primary-servers <fpolicy_engine_endpoint_ip> \
  -port 9898 \
  -extern-engine-type asynchronous \
  -ssl-option no-auth
```

**Parameters:**
- `-vserver`: SVM name
- `-engine-name`: engine identifier (any name)
- `-primary-servers`: endpoint IP of the FPolicy Engine
- `-port`: listening port of the FPolicy Engine
- `-extern-engine-type`: `asynchronous` (asynchronous mode = notification only, no blocking)
- `-ssl-option`: SSL setting (`server-auth` is recommended in production)

### Step 2: Define the FPolicy event

```bash
# Define the file operations to monitor
fpolicy policy event create \
  -vserver <svm_name> \
  -event-name fpolicy-file-events \
  -protocol cifs \
  -file-operations create,write,delete,rename \
  -filters first-write
```

**Parameters:**
- `-event-name`: event definition name
- `-protocol`: monitored protocol (`cifs` = SMB, `nfsv3`, `nfsv4`)
- `-file-operations`: monitored operations
- `-filters`: `first-write` = notify only on the first write (reduces duplicates)

### Step 3: Create the FPolicy policy

```bash
# Create the FPolicy policy
fpolicy policy create \
  -vserver <svm_name> \
  -policy-name fpolicy-aws-notify \
  -events fpolicy-file-events \
  -engine fpolicy-aws-engine \
  -is-mandatory false
```

**Parameters:**
- `-policy-name`: policy name
- `-events`: the event definition created in Step 2
- `-engine`: the external engine created in Step 1
- `-is-mandatory`: `false` = allow file operations even if the connection to the engine fails

### Step 4: Enable the FPolicy policy

```bash
# Enable the policy (priority 1 = highest priority)
fpolicy enable \
  -vserver <svm_name> \
  -policy-name fpolicy-aws-notify \
  -sequence-number 1
```

### Step 5: Set the scope (optional)

```bash
# To monitor only specific volumes or directories
fpolicy policy scope create \
  -vserver <svm_name> \
  -policy-name fpolicy-aws-notify \
  -volumes-to-include vol1,vol2 \
  -export-policies-to-include default
```

## Verification

### Check the FPolicy connection status

```bash
# Check the connection status of the FPolicy engine
fpolicy show-engine \
  -vserver <svm_name> \
  -engine-name fpolicy-aws-engine

# Check the status of the FPolicy policy
fpolicy show \
  -vserver <svm_name>
```

### Create a test file

```bash
# Create a test file over SMB/NFS
echo "test" > /mnt/fsxn/vol1/products/test-fpolicy.txt

# Check whether a message arrived in the SQS queue
aws sqs get-queue-attributes \
  --queue-url <ingestion_queue_url> \
  --attribute-names ApproximateNumberOfMessages
```

### Check EventBridge events

```bash
# Check the Bridge Lambda logs in CloudWatch Logs
aws logs filter-log-events \
  --log-group-name /aws/lambda/fsxn-fpolicy-bridge-<stack_name> \
  --start-time $(date -d '5 minutes ago' +%s000)
```

## Troubleshooting

### Problem 1: The FPolicy engine does not connect

**Symptom**: `fpolicy show-engine` shows the `disconnected` state

**Causes and fixes:**
1. Check that the Security Group allows inbound traffic on port 9898
2. Check that the endpoint IP of the FPolicy Engine is correct
3. Check that the FPolicy Engine Lambda/ECS task is running

### Problem 2: Events do not arrive in SQS

**Symptom**: The SQS queue stays empty after file operations

**Causes and fixes:**
1. Check that the FPolicy policy is enabled (`fpolicy show`)
2. Check that the target volume is included in the scope
3. Check the CloudWatch Logs of the FPolicy Engine Lambda for errors
4. Check that `-is-mandatory false` is set (with true, a failed connection blocks file operations)

### Problem 3: Schema validation fails

**Symptom**: Messages accumulate in the DLQ

**Causes and fixes:**
1. Check the `validation_errors` field of the DLQ messages
2. Check the event conversion logic of the FPolicy Engine
3. Check consistency with the JSON Schema (`shared/schemas/fpolicy-event-schema.json`)

### Problem 4: The EventBridge rule does not match

**Symptom**: SQS → EventBridge succeeds, but Step Functions does not start

**Causes and fixes:**
1. Check the EventBridge rule pattern (file path prefix, extension)
2. Check the delivery status of the EventBridge event in CloudTrail
3. Check that the Step Functions execution role has the `states:StartExecution` permission

## Security considerations

### Recommended production settings

1. **SSL/TLS**: enable encrypted communication with `-ssl-option server-auth`
2. **Network isolation**: place the FPolicy Engine in a Private Subnet
3. **Least-privilege IAM**: allow the FPolicy Engine Lambda to send to SQS only
4. **DLQ monitoring**: set an alarm on the number of DLQ messages
5. **Log retention**: set the CloudWatch Logs retention period (30 days recommended)

### Lambda packaging notes (lessons from the Phase 10 deployment)

1. **jsonschema version**: use `4.17.x`. `4.18+` depends on `rpds-py`, which causes native-binary compatibility problems in ARM64 Lambda environments
2. **Schema file location**: place `fpolicy-event-schema.json` in the same directory as `handler.py`
3. **SCHEMA_PATH environment variable**: set `fpolicy-event-schema.json` (a relative path) in the Lambda environment variables
4. **Packaging script**: use `scripts/package_fpolicy_lambdas.sh` for a reproducible build
5. **Guard Hook**: `Resource: "*"` violates the Guard rules. Use the form `arn:aws:cloudwatch:${Region}:${AccountId}:*`

### EventBridge Archive limitations

An EventBridge Archive resource can fail CloudFormation PropertyValidation.
If you need an Archive, create it manually outside the main stack or add it with a stack update.

### Lessons from deploying the FPolicy Server (ECS Fargate)

#### FPolicy connection problem through an NLB (important)

**Result: the ONTAP FPolicy handshake did not complete through NLB TCP passthrough.**

- The NLB establishes the TCP connection, but the FPolicy NEGO_REQ/RESP handshake does not complete
- The cause is presumed to be an interaction between ONTAP FPolicy external-engine session management and the NLB/Fargate target path (source IP preservation, health-check interference, connection-reuse semantics, and so on)
- This is an observation in this verification environment, not a claim about a general NLB limitation
- Specify the **direct Private IP of the Fargate task** for the ONTAP external-engine
- Use the NLB only for health checks and service discovery

#### Operating assumptions for Fargate Direct IP

- The design assumes `DesiredCount=1` (the IP Updater Lambda registers the IP of a single task in ONTAP)
- ONTAP initiates the TCP connection, so the Security Group must allow **inbound TCP 9898**
- With `is-mandatory: false`, events are dropped while the server is disconnected (file operations continue)
- If zero event loss is required, consider ONTAP Persistent Store (9.14.1+)
- The IP Updater Lambda detects ECS Task State Change and updates ONTAP automatically through the ONTAP REST API

#### Timeout settings

- Set the server's `conn.settimeout` to **300 seconds or more**
- The default `keep_alive_interval` in ONTAP is 2 minutes (120 seconds)
- If the timeout is less than or equal to keep_alive_interval, the connection is dropped before KEEP_ALIVE is received

#### VPC Endpoints requirements

ECS Fargate (Private Subnet) requires the following VPC Endpoints:

| Endpoint | Type | Purpose |
|----------|------|------|
| `com.amazonaws.<region>.ecr.dkr` | Interface | Pulling container images |
| `com.amazonaws.<region>.ecr.api` | Interface | Getting the ECR authentication token |
| `com.amazonaws.<region>.s3` | Gateway | ECR image layers (via S3) |
| `com.amazonaws.<region>.logs` | Interface | Writing to CloudWatch Logs |
| `com.amazonaws.<region>.sts` | Interface | IAM role authentication |
| `com.amazonaws.<region>.sqs` | Interface | Sending SQS messages (realtime mode) |

#### Security Group settings

```
FPolicy Server SG:
  Inbound: TCP 9898 from 10.0.0.0/8 (VPC CIDR — NLB health check + ONTAP data LIF)
  Outbound: TCP 443 to 0.0.0.0/0 (via VPC Endpoints)

VPC Endpoint SG (default SG):
  Inbound: TCP 443 from 10.0.0.0/16 (the whole VPC CIDR)
```

#### NFSv3 event settings

FPolicy events must be created per protocol:

```bash
# For CIFS (SMB)
fpolicy policy event create \
  -vserver SVM_NAME -event-name fpolicy_cifs_events \
  -protocol cifs -file-operations create,write,delete,rename

# For NFSv3 (created as a separate event)
fpolicy policy event create \
  -vserver SVM_NAME -event-name fpolicy_nfs_events \
  -protocol nfsv3 -file-operations create,write,delete,rename

# Attach both events to the policy
# REST API: {"events": [{"name": "fpolicy_cifs_events"}, {"name": "fpolicy_nfs_events"}]}
```

## SMB (CIFS) test procedure (Active Directory required)

### Prerequisites (additional for SMB)

- AWS Managed Microsoft AD (or Self-Managed AD)
- The FSx for ONTAP SVM has joined the AD domain (**the AD configuration must be included when the SVM is created**)
- A CIFS share is created

### SMB environment setup steps

```bash
# 1. Create AWS Managed Microsoft AD (20-30 minutes)
aws ds create-microsoft-ad \
  --name fpolicy.local --short-name FPOLICY \
  --password '<AD_PASSWORD>' \
  --vpc-settings VpcId=<VPC>,SubnetIds=<SUBNET1>,<SUBNET2> \
  --edition Standard --region ap-northeast-1

# 2. Create the FSx for ONTAP SVM (with AD join)
# Important: CIFS cannot be added later to an existing NFS-only SVM (an FSx for ONTAP constraint)
aws fsx create-storage-virtual-machine \
  --file-system-id <FS_ID> --name FPolicySMB \
  --active-directory-configuration \
    'NetBiosName=FPOLSMB,SelfManagedActiveDirectoryConfiguration={DomainName=fpolicy.local,UserName=Admin,Password=<AD_PASSWORD>,DnsIps=[<AD_DNS1>,<AD_DNS2>],OrganizationalUnitDistinguishedName="OU=Computers,OU=fpolicy,DC=fpolicy,DC=local"}' \
  --root-volume-security-style NTFS

# 3. Create the volume (NTFS security style)
aws fsx create-volume --volume-type ONTAP --name smb_test_vol \
  --ontap-configuration '{
    "JunctionPath": "/smb_test",
    "StorageVirtualMachineId": "<SVM_ID>",
    "SizeInMegabytes": 1024,
    "SecurityStyle": "NTFS"
  }'

# 4. Create the CIFS share (ONTAP REST API)
curl -sk -u fsxadmin:<PASS> -X POST \
  'https://<MGMT_IP>/api/protocols/cifs/shares' \
  -H 'Content-Type: application/json' \
  -d '{"svm":{"uuid":"<SVM_UUID>"},"name":"smb_test","path":"/smb_test"}'

# 5. FPolicy configuration (CIFS events)
# Engine: use the same fpolicy_aws_engine
# Event: protocol=cifs, file_operations=create,write,delete,rename
# Policy: same configuration

# 6. SMB test
smbclient //<SVM_IP>/smb_test -U 'FPOLICY\Admin%<AD_PASSWORD>' \
  --option='client min protocol=SMB2' \
  -c 'put /tmp/test.txt SMB-FPOLICY-TEST.txt'

# 7. Check SQS
aws sqs receive-message --queue-url <QUEUE_URL> --max-number-of-messages 5
```

### SMB-specific notes

- **AD configuration is required when creating the SVM**: in FSx for ONTAP, CIFS is enabled on an SVM only when the SVM is created, so an existing NFS-only SVM stays NFS-only
- **OU**: with AWS Managed AD, use `OU=Computers,OU=<domain>,DC=<domain>,DC=local`
- **SMB port 445**: opened only when the SVM includes the CIFS protocol
- **Authentication**: authenticate as an AD user (`DOMAIN\username`). SMB authentication is not possible with `fsxadmin`

---

## Related documents

- [Event-driven README (quick start)](../event-driven/README.md)
- [Event-driven architecture design](../event-driven/architecture-design.md)
- [FPolicy configuration reference](../event-driven/fpolicy-configuration-reference.md)
- [FPolicy Server deployment architecture](../event-driven/fpolicy-server-deployment-architecture.md)
- [Migration guide](../event-driven/migration-guide.md)
- [ONTAP FPolicy documentation](https://docs.netapp.com/us-en/ontap/nas-audit/fpolicy-config-types-concept.html)
- [FSx for ONTAP FPolicy](https://docs.aws.amazon.com/fsx/latest/ONTAPGuide/file-access-auditing.html)

---

## E2E verification procedure (access from inside the VPC required)

Run the following steps from an EC2 instance inside the VPC.

### Prerequisites

- SSH access to an EC2 instance in the VPC
- SSH access to the FSx for ONTAP SVM management endpoint (<SVM_MGMT_IP>)
- The fsxadmin password is known

### Step 1: Check the NLB Private IP

```bash
aws ec2 describe-network-interfaces \
  --filters "Name=description,Values=ELB net/fp-nlb-fsxn-fp-srv/*" \
  --query 'NetworkInterfaces[*].PrivateIpAddress' --output text
```

### Step 2: ONTAP FPolicy configuration (SVM management CLI)

```bash
# SSH from EC2 to the FSx for ONTAP SVM
ssh fsxadmin@<SVM_MGMT_IP>

# Create the external engine
fpolicy policy external-engine create \
  -vserver FSxN_OnPre \
  -engine-name fpolicy_aws_engine \
  -primary-servers <NLB_PRIVATE_IP> \
  -port 9898 \
  -extern-engine-type asynchronous

# Define the event
fpolicy policy event create \
  -vserver FSxN_OnPre \
  -event-name fpolicy_file_events \
  -protocol cifs \
  -file-operations create,write,delete,rename

# Create the policy
fpolicy policy create \
  -vserver FSxN_OnPre \
  -policy-name fpolicy_aws \
  -events fpolicy_file_events \
  -engine fpolicy_aws_engine \
  -is-mandatory false

# Set the scope
fpolicy policy scope create \
  -vserver FSxN_OnPre \
  -policy-name fpolicy_aws \
  -volumes-to-include "*"

# Enable
fpolicy enable \
  -vserver FSxN_OnPre \
  -policy-name fpolicy_aws \
  -sequence-number 1

# Check the connection
fpolicy show-engine -vserver FSxN_OnPre
```

### Step 3: Create a test file

```bash
# Mount with NFSv4.1 (recommended)
# Important: vers=4 negotiates to NFSv4.2, which FPolicy does not support
sudo mount -t nfs -o vers=4.1 <SVM_IP>:/vol1 /mnt/fsxn

# Create the test file
echo "fpolicy e2e test $(date)" > /mnt/fsxn/test-fpolicy-event.txt
```

### Step 4: Check the FPolicy Server logs

```bash
aws logs filter-log-events \
  --log-group-name "/ecs/fsxn-fpolicy-server-fsxn-fp-srv" \
  --start-time $(python3 -c "import time; print(int((time.time()-60)*1000))") \
  --region ap-northeast-1 \
  --query 'events[*].message' --output text
```

Expected logs:
```
[Handshake] Policy=fpolicy_aws | Session=...
[Event] /vol1/test-fpolicy-event.txt
[SQS] Sent: /vol1/test-fpolicy-event.txt (create)
```

### Step 5: Check the SQS messages

```bash
aws sqs receive-message \
  --queue-url "https://sqs.${AWS_REGION}.amazonaws.com/${AWS_ACCOUNT_ID}/fsxn-fpolicy-ingestion-<STACK_NAME>" \
  --max-number-of-messages 5 \
  --region ${AWS_REGION}
```

### Step 6: Check the EventBridge events

Confirm that events arrive on the EventBridge custom bus `fsxn-fpolicy-events`.
Create a CloudWatch Logs rule for testing to confirm this.
