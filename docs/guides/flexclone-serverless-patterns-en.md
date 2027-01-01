# FlexClone Serverless Patterns — Industry Use Cases

🌐 **Language / 言語**: [日本語](flexclone-serverless-patterns.md) | English

## Overview

FSx for ONTAP FlexClone creates instant, writable volume copies without data duplication.
Combined with AWS managed services, it enables fully serverless automation patterns
from clone creation through multi-protocol mount to file processing.

This document covers integrated patterns organized by industry — from FlexClone creation
to multi-protocol mounting and serverless file processing pipelines.

## Architecture: Serverless FlexClone Automation

> **Two routes to create a clone**
>
> The code examples in this guide create the clone through the ONTAP REST API. A Lambda function inside the VPC calls the ONTAP management endpoint with the `fsxadmin` credentials stored in Secrets Manager.
>
> Since 2026-11-23, you can also create a clone through the Amazon FSx API, using `CloneConfiguration` in the `OntapConfiguration` of `CreateVolume`. `ParentVolumeId` is required and `SnapshotId` is optional. If you omit `SnapshotId`, ONTAP creates a new Snapshot of the parent volume and creates the clone from it. The CloudFormation resource `AWS::FSx::Volume` also has `CloneConfiguration`. With this route you need no ONTAP credentials, and the Lambda function can run outside the VPC. The parent is a volume on the same file system, and the clone is created in the same SVM as the parent. The user guide ("Volume clones") states that the parent volume and the source Snapshot of the clone must stay in place while the clone exists.
>
> The routes differ in how soon the clone appears in the Amazon FSx API. In a measurement (first-generation `SINGLE_AZ_1`, `ap-northeast-1`, 2026-12-20, in the separate FSx-for-ONTAP-Adoption-Playbook repository), a clone created through the Amazon FSx API appeared as `CREATING` in that API within 1.4 seconds of the request (6 runs). A clone created through the ONTAP REST API had not appeared after 1,177 seconds in one observation in that repository, and after 1,258 seconds in another. The comparison is in the [measurement note](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/blob/main/docs/ja/domains/data-utilization/notes/a-console-clone-attaches-s3-access-points-in-minutes.md) (Japanese).
>
> On 2026-11-29, the Step Functions integration for Amazon FSx did not accept `CloneConfiguration` (`SCHEMA_VALIDATION_FAILED`), so only the call that creates the clone was moved into a Lambda function. The details are in [FSx for ONTAP 2026-11 updates](../en/fsx-ontap-2026-11-updates.md).
>
> In this repository's environment, I have not tried the Amazon FSx API route with the examples in this guide. The reason is scope: running this guide's examples on a live file system is not planned.

```mermaid
graph TD
    subgraph "Trigger Layer"
        EB[EventBridge Schedule / Rule]
        API[API Gateway]
        FP[FPolicy Event via SQS]
    end

    subgraph "Orchestration Layer"
        SF[Step Functions State Machine]
    end

    subgraph "Execution Layer"
        L1[Lambda: Create Snapshot]
        L2[Lambda: Create FlexClone]
        L3[Lambda: Create CIFS Share]
        L4[Lambda: Process Files via S3AP]
        L5[Lambda: Notify Completion]
    end

    subgraph "Storage Layer"
        ONTAP[FSx for ONTAP]
        S3AP[S3 Access Point]
        CLONE[FlexClone Volume]
    end

    subgraph "Consumer Layer"
        NFS3[NFSv3 Client]
        NFS4[NFSv4.1 Client]
        SMB[SMB/CIFS Client]
        LAMBDA[Lambda via S3AP]
    end

    EB --> SF
    API --> SF
    FP --> SF
    SF --> L1 --> ONTAP
    SF --> L2 --> CLONE
    SF --> L3 --> CLONE
    SF --> L4 --> S3AP
    SF --> L5

    CLONE --> NFS3
    CLONE --> NFS4
    CLONE --> SMB
    S3AP --> LAMBDA
```

## Pattern 1: Media/VFX — Sequential Frame Processing Pipeline

### Use Case

In film, animation, and VFX production, rendering outputs large volumes of sequential image files
(EXR, PNG, TIFF) to NFS shares. A single shot can produce thousands to tens of thousands of frames
(e.g., `shot_001.0001.exr` through `shot_001.2400.exr`).

**Challenges**:
- Running post-processing (QC, thumbnail generation, metadata extraction) against a volume
  during active rendering causes I/O contention
- Multiple artists/departments need to reference the same shot data while working independently
- Conform and color grading workflows require point-in-time snapshots of specific frame ranges

**FlexClone + Serverless Solution**:

```mermaid
sequenceDiagram
    participant RF as Render Farm (NFS)
    participant ONTAP as FSx for ONTAP
    participant SF as Step Functions
    participant L1 as Lambda: Snapshot
    participant L2 as Lambda: FlexClone
    participant L3 as Lambda: Process Frames
    participant S3AP as S3 Access Point
    participant SNS as SNS Notification

    RF->>ONTAP: Write frames (shot_001.0001.exr ... shot_001.2400.exr)
    Note over ONTAP: FPolicy detects render completion marker file
    ONTAP->>SF: FPolicy → SQS → EventBridge → Step Functions
    SF->>L1: Create Snapshot (render_complete_20260518)
    L1->>ONTAP: POST /api/storage/volumes/{uuid}/snapshots
    SF->>L2: Create FlexClone from Snapshot
    L2->>ONTAP: POST /api/storage/volumes (clone.parent_volume)
    Note over ONTAP: FlexClone created in < 1 second (zero data copy)
    SF->>L3: Process frames via S3 Access Point
    L3->>S3AP: ListObjectsV2 (prefix=shot_001/, suffix=.exr)
    L3->>S3AP: GetObject (each frame for thumbnail/QC)
    L3->>S3AP: PutObject (thumbnails, QC reports)
    SF->>SNS: Notify: "Shot 001 QC complete, clone ready for review"
```

### CloudFormation Template Structure

```yaml
# shared/cfn/flexclone-media-pipeline.yaml
AWSTemplateFormatVersion: "2010-09-09"
Transform: AWS::Serverless-2016-10-31

Parameters:
  ProjectPrefix:
    Type: String
    Default: "fsxn-s3ap"
  EnableFlexCloneMediaPipeline:
    Type: String
    Default: "false"
    AllowedValues: ["true", "false"]
  OntapMgmtIp:
    Type: String
    Description: ONTAP SVM management IP
  OntapCredentialsSecret:
    Type: String
    Description: Secrets Manager secret name
  SvmUuid:
    Type: String
    Description: SVM UUID
  ParentVolumeUuid:
    Type: String
    Description: Parent volume UUID for cloning
  S3AccessPointAlias:
    Type: String
    Description: S3 Access Point alias
  NotificationTopicArn:
    Type: String
    Description: Completion notification SNS Topic ARN
  VpcId:
    Type: String
    Description: VPC ID for ONTAP REST API access
  SubnetIds:
    Type: CommaDelimitedList
    Description: Private Subnet IDs
  SecurityGroupId:
    Type: String
    Description: Security Group ID
```

### Step Functions State Machine Definition

```json
{
  "Comment": "FlexClone Media Pipeline — Snapshot → Clone → Process → Notify",
  "StartAt": "CreateSnapshot",
  "States": {
    "CreateSnapshot": {
      "Type": "Task",
      "Resource": "${CreateSnapshotFunctionArn}",
      "Parameters": {
        "volume_uuid.$": "$.volume_uuid",
        "snapshot_name.$": "$.snapshot_name"
      },
      "Next": "CreateFlexClone"
    },
    "CreateFlexClone": {
      "Type": "Task",
      "Resource": "${CreateFlexCloneFunctionArn}",
      "Parameters": {
        "parent_volume_uuid.$": "$.volume_uuid",
        "snapshot_name.$": "$.snapshot_name",
        "clone_name.$": "$.clone_name",
        "junction_path.$": "$.junction_path"
      },
      "Next": "WaitForCloneOnline"
    },
    "WaitForCloneOnline": {
      "Type": "Wait",
      "Seconds": 5,
      "Next": "ProcessFrames"
    },
    "ProcessFrames": {
      "Type": "Task",
      "Resource": "${ProcessFramesFunctionArn}",
      "Parameters": {
        "s3ap_alias.$": "$.s3ap_alias",
        "prefix.$": "$.frame_prefix",
        "output_prefix.$": "$.output_prefix"
      },
      "Next": "NotifyCompletion"
    },
    "NotifyCompletion": {
      "Type": "Task",
      "Resource": "arn:aws:states:::sns:publish",
      "Parameters": {
        "TopicArn.$": "$.notification_topic",
        "Message.$": "States.Format('FlexClone {} ready. {} frames processed.', $.clone_name, $.frame_count)"
      },
      "End": true
    }
  }
}
```

### Lambda: FlexClone Creation (VPC-internal)

This example uses the ONTAP REST API. The Amazon FSx API route is described in the [quote block under Architecture](#architecture-serverless-flexclone-automation).

```python
"""Lambda: Create FlexClone volume via ONTAP REST API.

Runs inside VPC (required for ONTAP management LIF access).
"""

import json
import os
import urllib3
import boto3

http = urllib3.PoolManager(cert_reqs="CERT_NONE")


def get_ontap_credentials():
    """Retrieve ONTAP credentials from Secrets Manager."""
    client = boto3.client("secretsmanager")
    secret = client.get_secret_value(SecretId=os.environ["ONTAP_CREDENTIALS_SECRET"])
    return json.loads(secret["SecretString"])


def handler(event, context):
    creds = get_ontap_credentials()
    mgmt_ip = os.environ["ONTAP_MGMT_IP"]
    headers = urllib3.make_headers(basic_auth=f"{creds['username']}:{creds['password']}")
    headers["Content-Type"] = "application/json"

    # Create FlexClone
    body = {
        "name": event["clone_name"],
        "svm": {"uuid": os.environ["SVM_UUID"]},
        "clone": {
            "parent_volume": {"uuid": event["parent_volume_uuid"]},
            "parent_snapshot": {"name": event["snapshot_name"]},
            "is_flexclone": True,
        },
        "nas": {
            "path": event["junction_path"],
            "security_style": event.get("security_style", "unix"),
        },
    }

    resp = http.request(
        "POST",
        f"https://{mgmt_ip}/api/storage/volumes",
        body=json.dumps(body).encode(),
        headers=headers,
    )

    result = json.loads(resp.data.decode())
    if resp.status >= 400:
        raise Exception(f"FlexClone creation failed: {result}")

    return {
        "clone_name": event["clone_name"],
        "clone_uuid": result.get("uuid", ""),
        "junction_path": event["junction_path"],
        "status": "created",
    }
```

### Lambda: Sequential Frame Processing (VPC-external — via S3AP)

```python
"""Lambda: Process sequential frames via S3 Access Point.

Runs outside VPC (required for Internet-origin S3AP access).
Reads EXR/PNG frames via S3 API, generates thumbnails and QC reports.
"""

import os
import boto3
from PIL import Image
from io import BytesIO

s3 = boto3.client("s3")


def handler(event, context):
    s3ap_alias = event["s3ap_alias"]
    prefix = event["prefix"]  # e.g., "shots/shot_001/"
    output_prefix = event["output_prefix"]  # e.g., "shots/shot_001/thumbnails/"

    # List all frames in the shot directory
    paginator = s3.get_paginator("list_objects_v2")
    frames = []
    for page in paginator.paginate(Bucket=s3ap_alias, Prefix=prefix):
        for obj in page.get("Contents", []):
            if obj["Key"].endswith((".exr", ".png", ".tiff", ".jpg")):
                frames.append(obj["Key"])

    # Process each frame (generate thumbnail)
    processed = 0
    for frame_key in frames:
        try:
            response = s3.get_object(Bucket=s3ap_alias, Key=frame_key)
            img = Image.open(BytesIO(response["Body"].read()))
            img.thumbnail((256, 256))

            thumb_buffer = BytesIO()
            img.save(thumb_buffer, format="JPEG", quality=80)
            thumb_buffer.seek(0)

            thumb_key = f"{output_prefix}{os.path.basename(frame_key)}.thumb.jpg"
            s3.put_object(Bucket=s3ap_alias, Key=thumb_key, Body=thumb_buffer.read())
            processed += 1
        except Exception as e:
            print(f"Error processing {frame_key}: {e}")

    return {
        "frame_count": len(frames),
        "processed": processed,
        "prefix": prefix,
        "output_prefix": output_prefix,
    }
```

## Pattern 2: DevOps/Database — Serverless Environment Refresh

### Use Case

Periodically refresh development and test database environments from production data.
What traditionally takes hours of data copying is reduced to seconds with FlexClone.

**Target workloads**: Oracle, SAP HANA, PostgreSQL, MySQL

```mermaid
graph LR
    EB[EventBridge<br/>Daily Schedule] --> SF[Step Functions]
    SF --> L1[Lambda: Snapshot<br/>Production Volume]
    SF --> L2[Lambda: FlexClone<br/>for Dev/Test]
    SF --> L3[Lambda: Create<br/>CIFS/NFS Export]
    SF --> L4[Lambda: Notify<br/>Dev Team]
    L2 --> CLONE[FlexClone Volume<br/>Instant Copy]
    CLONE --> DEV[Dev DB Server<br/>NFSv4.1 Mount]
    CLONE --> TEST[Test DB Server<br/>SMB Mount]
```

### EventBridge Schedule (Daily Refresh)

```yaml
  DailyRefreshSchedule:
    Type: AWS::Scheduler::Schedule
    Properties:
      Name: !Sub "${ProjectPrefix}-daily-db-refresh"
      ScheduleExpression: "cron(0 2 * * ? *)"  # Daily at 2:00 AM
      FlexibleTimeWindow:
        Mode: "OFF"
      Target:
        Arn: !GetAtt FlexCloneStateMachine.Arn
        RoleArn: !GetAtt SchedulerRole.Arn
        Input: !Sub |
          {
            "volume_uuid": "${ParentVolumeUuid}",
            "snapshot_name": "daily_refresh",
            "clone_name": "dev_db_${!timestamp}",
            "junction_path": "/dev_db_latest",
            "security_style": "ntfs",
            "create_cifs_share": true,
            "notification_topic": "${NotificationTopicArn}"
          }
```

## Pattern 3: EDA/Semiconductor — Parallel Simulation Branching

### Use Case

In semiconductor design, multiple simulation conditions run in parallel against the same design library.
FlexClone instantly provides each simulation job with its own multi-TB library copy.

```mermaid
graph TD
    DESIGN[Design Library<br/>Parent Volume<br/>2 TB] --> SNAP[Snapshot: pre_sim_run]
    SNAP --> C1[FlexClone: sim_corner_fast<br/>NFSv3 Mount → Compute Farm]
    SNAP --> C2[FlexClone: sim_corner_slow<br/>NFSv3 Mount → Compute Farm]
    SNAP --> C3[FlexClone: sim_corner_typical<br/>NFSv3 Mount → Compute Farm]
    C1 --> R1[Results via S3AP → Lambda → Report]
    C2 --> R2[Results via S3AP → Lambda → Report]
    C3 --> R3[Results via S3AP → Lambda → Report]
```

**AWS Guidance reference**: [Scaling Electronic Design Automation on AWS](https://aws.amazon.com/solutions/guidance/scaling-electronic-design-automation-on-aws/) — Lambda-based FlexCache/FlexClone automation pattern.

## Pattern 4: Healthcare/Genomics — Research Dataset Branching

### Use Case

In genomics research, large reference datasets (hundreds of GB) need to be provided to each researcher.
FlexClone gives each researcher an independent writable copy while physically storing only one copy of the shared data.

```yaml
# Step Functions input for research dataset branching
{
  "volume_uuid": "parent-genomics-reference-uuid",
  "snapshot_name": "reference_v3.2",
  "researchers": [
    {"name": "researcher_a", "clone_name": "genomics_study_a", "protocol": "nfsv4"},
    {"name": "researcher_b", "clone_name": "genomics_study_b", "protocol": "nfsv4"},
    {"name": "researcher_c", "clone_name": "genomics_study_c", "protocol": "smb"}
  ]
}
```

Step Functions Map state for parallel FlexClone creation:

```json
{
  "Type": "Map",
  "ItemsPath": "$.researchers",
  "Iterator": {
    "StartAt": "CreateResearcherClone",
    "States": {
      "CreateResearcherClone": {
        "Type": "Task",
        "Resource": "${CreateFlexCloneFunctionArn}",
        "End": true
      }
    }
  }
}
```

### Recording Reproducibility

An experiment that gives research data to an agent has to be reconstructible later: you need to know which version of the data it ran on. The input above already carries `volume_uuid` and `snapshot_name`. When you use this pattern on an Amazon FSx for NetApp ONTAP volume, add the following identifiers to each experiment's record.

| Identifier | How to get it | What it is for |
|---|---|---|
| UUID of the source volume (the volume the clone comes from) | Record `volume_uuid` from the input as is | Identifying which volume the experiment branched from |
| Snapshot UUID | ONTAP REST `GET /api/storage/volumes/{volume.uuid}/snapshots?name=<snapshot-name>&fields=uuid`, called before the clone is created | Matching the same version even if the Snapshot name is reassigned |
| Clone name | `clone_name` from the input | Linking the experiment to its clone |
| Access point ARN | Output of `aws fsx describe-s3-access-point-attachments` | Identifying the entry point the agent read through |
| IAM principal | ARN of the role assigned to the agent | Identifying who read the data |
| CloudTrail event ID | `eventID` of the data event | Matching the read against its log record |

To reproduce an experiment, create a new clone from the Snapshot that the recorded Snapshot UUID points to, which gives you the same input. A Snapshot name can be reassigned, so match on the UUID and not on the name.

Reading older versions needs care. On S3 Access Points attached to an FSx for ONTAP volume, the contents of a Snapshot were readable with `GetObject` on a key of the form `.snapshot/<snapshot-name>/<path>`. `ListObjectsV2` did not list that key. This was measured on 2026-11-24 in ap-northeast-1, on a first-generation SINGLE_AZ_1 file system running ONTAP 9.19.1P4, on a UNIX-style volume, with the file system user set to root. It was not measured on a clone's access point. The record is in FSx for ONTAP Cyber Resilience Patterns, [deletion requests and retained copies](https://github.com/Yoshiki0705/FSx-for-ONTAP-Cyber-Resilience-Patterns/blob/main/docs/data-protection/deletion-requests-and-retained-copies.md). If the agent's role must not read other versions, deny `s3:GetObject` on `<access-point-arn>/object/.snapshot/*` in the access point policy.

```json
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Effect": "Deny",
      "Principal": {"AWS": "<agent-role-arn>"},
      "Action": "s3:GetObject",
      "Resource": "<access-point-arn>/object/.snapshot/*"
    }
  ]
}
```

As of the [What's New](https://aws.amazon.com/about-aws/whats-new/2026/11/amazon-fsx-for-netapp-ontap-additional-resources/) of 2026-11-23, clones can also be created from the Amazon FSx API and AWS CloudFormation, through `CloneConfiguration` in the `OntapConfiguration` of `CreateVolume`.

The full set of decisions, including how to build versions, how many experiments to run in parallel, and where HealthOmics fits, is in the Hub note [reproducible research datasets for agents](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/blob/main/docs/en/domains/data-utilization/notes/reproducible-research-datasets-for-agents.md).

## Pattern 5: Financial Services — Audit Point-in-Time Copies

### Use Case

Regulatory requirements mandate preserving data state at specific points in time in a tamper-proof manner.
FlexClone + SnapLock creates instant WORM copies for audit purposes.

```mermaid
graph LR
    TRIGGER[Compliance Event<br/>or Quarterly Schedule] --> SF[Step Functions]
    SF --> SNAP[Lambda: Create Snapshot<br/>audit_Q2_2026]
    SF --> CLONE[Lambda: Create FlexClone<br/>Read-Only Junction]
    SF --> LINEAGE[Lambda: Record Lineage<br/>input_checksum + timestamp]
    SF --> NOTIFY[SNS: Audit Copy Ready<br/>for Compliance Team]
```

## Multi-Protocol Mount Patterns

### NFSv3 Mount (Linux — Render Farms, HPC)

```bash
# High-throughput configuration (media/EDA workloads)
sudo mount -t nfs -o vers=3,hard,timeo=600,retrans=2,rsize=1048576,wsize=1048576,nconnect=16 \
    ${NFS_SERVER}:${JUNCTION_PATH} /mnt/flexclone/nfsv3

# /etc/fstab entry (persistent mount)
# ${NFS_SERVER}:${JUNCTION_PATH} /mnt/flexclone/nfsv3 nfs vers=3,hard,nconnect=16,rsize=1048576,wsize=1048576 0 0
```

### NFSv4.1 Mount (Linux — Security-focused)

```bash
# Kerberos authentication (financial/healthcare)
sudo mount -t nfs -o vers=4.1,hard,timeo=600,retrans=2,sec=krb5p \
    ${NFS_SERVER}:${JUNCTION_PATH} /mnt/flexclone/nfsv4

# Standard configuration
sudo mount -t nfs -o vers=4.1,hard,timeo=600,retrans=2 \
    ${NFS_SERVER}:${JUNCTION_PATH} /mnt/flexclone/nfsv4
```

### SMB/CIFS Mount (Linux — Multi-protocol environments)

```bash
# AD-joined environment
sudo mount -t cifs //${SMB_SERVER}/${SHARE_NAME} /mnt/flexclone/smb \
    -o sec=ntlmsspi,credentials=/etc/smb_credentials,vers=3.0,rsize=130048,wsize=130048

# Credentials file (/etc/smb_credentials)
# username=svc_render
# password=<password>
# domain=STUDIO.LOCAL
```

### SMB Mount (Windows — net use / PowerShell)

```powershell
# Command Prompt
net use Z: \\svm1.studio.local\render_output /user:STUDIO\svc_render /persistent:yes

# PowerShell
$cred = New-Object System.Management.Automation.PSCredential("STUDIO\svc_render", (ConvertTo-SecureString "password" -AsPlainText -Force))
New-PSDrive -Name Z -PSProvider FileSystem -Root "\\svm1.studio.local\render_output" -Credential $cred -Persist
```

### S3 API Access (Lambda — Serverless Processing)

```python
# Access from Lambda via S3 Access Point (VPC-external execution)
import boto3

s3 = boto3.client("s3")

# Read files from FlexClone volume via S3 API
response = s3.list_objects_v2(
    Bucket="fsxn-clone-s3ap-xxx-ext-s3alias",
    Prefix="shots/shot_001/",
    MaxKeys=1000,
)
for obj in response.get("Contents", []):
    print(f"Frame: {obj['Key']} Size: {obj['Size']}")
```

## Industry Use Case Summary

| Industry | Workload | FlexClone Value | Protocol | Serverless Integration |
|----------|----------|-----------------|----------|----------------------|
| Media/VFX | Render sequential files (EXR, PNG) | Avoid I/O contention during rendering, instant QC copies | NFSv3 (high throughput) | Lambda + S3AP for thumbnail/QC auto-generation |
| Animation | Shot data branching | Independent artist environments in seconds | NFSv3/NFSv4.1 | Step Functions parallel clone creation |
| DevOps/DB | Production DB refresh | Clone multi-TB databases in seconds | NFSv4.1 / SMB | EventBridge daily schedule + Step Functions |
| EDA/Semiconductor | Design library parallel simulation | Instant independent copies per simulation condition | NFSv3 (nconnect=16) | Lambda FlexCache/FlexClone automation |
| Healthcare/Genomics | Reference dataset branching | Writable copy per researcher | NFSv4.1 (sec=krb5p) | Step Functions Map state parallel creation |
| Financial/Compliance | Audit point-in-time copies | Instant WORM copies for regulatory requirements | SMB (NTFS ACL) | Lambda + Lineage recording |
| Manufacturing/CAE | CAD/simulation data | Independent environments per engineering team | NFSv3 / SMB | EventBridge + Step Functions |
| VDI | Golden image provisioning | Instant desktop provisioning | SMB (NTFS) | API Gateway → Step Functions |

## References

- [AWS Blog: Accelerate development refresh cycles with FSx for ONTAP cloning](https://aws.amazon.com/blogs/storage/accelerate-development-refresh-cycles-and-optimize-cost-with-amazon-fsx-for-netapp-ontap-cloning/)
- [AWS Docs: Process files serverlessly using Lambda](https://docs.aws.amazon.com/fsx/latest/ONTAPGuide/tutorial-process-files-with-lambda.html)
- [AWS Guidance: Scaling EDA on AWS](https://aws.amazon.com/solutions/guidance/scaling-electronic-design-automation-on-aws/)
- [AWS Blog: Run containerized applications with FSx for ONTAP and EKS](https://aws.amazon.com/blogs/storage/run-containerized-applications-efficiently-using-amazon-fsx-for-netapp-ontap-and-amazon-eks/)
- [NetApp: FlexClone for infrastructure operations](https://www.netapp.com/customers/it-use-cases/flexcone/)
- [NetApp Docs: Create a FlexClone volume](https://docs.netapp.com/us-en/ontap/volumes/create-flexclone-task.html)
- [AWS Docs: Mounting volumes on Windows clients](https://docs.aws.amazon.com/fsx/latest/ONTAPGuide/attach-windows-client.html)
- [AWS rePost: Mount FSx for ONTAP CIFS share on Linux EC2](https://repost.aws/knowledge-center/ec2-mount-fsx-ontap-cifs)
