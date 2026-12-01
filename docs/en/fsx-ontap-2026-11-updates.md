# FSx for ONTAP 2026-11 updates and what they change for the serverless patterns
🌐 **Language / 言語**: [日本語](../ja/fsx-ontap-2026-11-updates.md) | English

> **Scope**: What a feature does is taken from AWS What's New posts and documentation (read 2026-11-29). A value marked "measured" was taken once or twice on a first-generation `SINGLE_AZ_1` test file system (ONTAP 9.19.1P4) in `ap-northeast-1`; run-to-run variance was not measured. These are sample runs, not production estimates. Specifications, limits and constraints are owned by the [Adoption Playbook](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook) notes; this page only cites them.

## Summary
Two announcements, on 2026-11-22 and 2026-11-23, change three design assumptions in this repository.

1. **Snapshots, clones and SnapMirror can be managed with IAM alone, without ONTAP credentials.** The Amazon FSx console, API and CloudFormation all support them. Before, you needed a Lambda function inside the VPC that could reach the ONTAP management endpoint, plus an `fsxadmin`-level secret.
2. **A clone appears in the AWS API from the moment it is created.** A clone created through ONTAP took hundreds to well over a thousand seconds to show up on the AWS side, and S3 Access Points could not be attached until then ([Playbook measurement](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/blob/main/docs/ja/domains/data-utilization/notes/a-console-clone-attaches-s3-access-points-in-minutes.md), Japanese).
3. **Data can be copied server-side between S3 general purpose buckets and S3 Access Points** (`CopyObject` and `UploadPartCopy`, same Region). No relay Lambda or Fargate task that downloads and re-uploads is needed.

This repository turns 1 and 2 into two CloudFormation templates in `infrastructure/fsx-native-data-management/`. For 3 it relies on measurements in the Playbook and a sibling repository and lists what it means for the file portal (implementation is a separate PR).

## Sources reviewed
The scope is AWS announcements and blog posts from 2026-06 to 2026-11 that touch FSx for ONTAP, S3 Access Points, serverless and AI, selected for relevance to this repository's patterns.

| Date | What | Meaning here | Source |
|---|---|---|---|
| 2026-11-23 | Manage snapshots, clones and SnapMirror from the FSx console, API and CloudFormation | The management plane can be serverless and outside the VPC. The file portal's capability table is out of date | [What's New](https://aws.amazon.com/about-aws/whats-new/2026/11/amazon-fsx-for-netapp-ontap-additional-resources/) |
| 2026-11-22 | Server-side copy between buckets and FSx with S3 Access Points | No download and re-upload relay | [What's New](https://aws.amazon.com/about-aws/whats-new/2026/11/s3-access-points-server-side-copy-fsx/) |
| 2026-11 | S3 Access Points for FSx in more Regions | Patterns can reach more Regions. Confirm a Region with a create request | [What's New](https://aws.amazon.com/about-aws/whats-new/2026/11/s3-access-points-fsx-regions/) |
| 2026-11-20 | Third-generation file systems | Creatable Regions differ from the announcement (see the Playbook measurement) | [What's New](https://aws.amazon.com/about-aws/whats-new/2026/11/amazon-fsx-for-netapp-ontap-third-generation/) |
| 2026-10 | Step Functions workflows as AI agent tools through AgentCore Gateway | The clone workflow below can become a tool an agent calls | [What's New](https://aws.amazon.com/about-aws/whats-new/2026/10/step-functions-workflows-ai-agent-tools/) |
| 2026-09 | AWS Backup logically air-gapped vault supports FSx for ONTAP | Recovery layer design ([portal design guide](../../solutions/amplify-portal/docs/data-protection-recovery-design.en.md)) | [What's New](https://aws.amazon.com/about-aws/whats-new/2026/09/aws-backup-air-gapped-vault-fsx-ontap/) |
| 2026-08 | Copy backups across Regions and accounts | More places for a secondary copy | [What's New](https://aws.amazon.com/about-aws/whats-new/2026/08/fsx-ontap-cross-region-backup-copy/) |
| 2026-06 | Step Functions adds new AWS service integrations automatically within weeks | The Step Functions FSx model gap below will probably close | [What's New](https://aws.amazon.com/about-aws/whats-new/2026/06/aws-step-functions-integrations/) |

Two AWS blog case studies were also read: [S&P Global's DR design](https://aws.amazon.com/blogs/architecture/sp-globals-innovative-disaster-recovery-strategy-using-amazon-fsx-for-netapp-ontap-snapshots/) (a FlexClone of the SnapMirror snapshot gives a read-only environment) and [Mycom's SaaS data fabric](https://aws.amazon.com/blogs/storage/how-mycom-optimized-its-saas-data-fabric-with-amazon-s3-access-points-and-amazon-fsx-for-netapp-ontap/) (S3 Access Points on the volume as the data lake entry point, file permissions kept as the source of truth). Both match the shape of this repository's patterns.

## Three changes and the patterns they touch
| Change | Earlier design | Design from 2026-11 | Patterns |
|---|---|---|---|
| ① Copy | EC2 or Lambda reads each object and writes it | The client only issues `CopyObject` / `UploadPartCopy` | Any bucket import or export. A list of places that can be replaced has not been made |
| ② Management | A Lambda in the VPC calls the ONTAP REST API; an `fsxadmin` secret is required | Step Functions and Lambda outside the VPC call the FSx API; IAM and CloudTrail govern it | [FC7 devops-cicd](../../solutions/flexcache/devops-cicd/), the file portal's snapshot, clone and SnapMirror screens |
| ③ Use | Create the clone in ONTAP, wait for AWS to see it, then attach S3 Access Points | Create the clone and attach S3 Access Points with the FSx API only | Dev/test data, read-only environments for analytics and AI |

**Operations that still need a Lambda in the VPC**: ONTAP-specific operations other than file listing and reads/writes (quotas, ARP, FPolicy, Vscan, creating FlexCache and so on) have no FSx API operation and stay on the ONTAP REST API. The management plane does not become serverless as a whole. The scope is snapshots, clones, SnapMirror, their policies and peers.

## What was built
Two templates live in `infrastructure/fsx-native-data-management/` ([README](../../infrastructure/fsx-native-data-management/README.en.md)).

| Template | Creates | ONTAP credentials | VPC |
|---|---|---|---|
| `clone-with-s3ap.yaml` | A clone of a parent volume or snapshot, an S3 Access Point, and automatic deletion after a TTL (two Step Functions state machines and one small Lambda) | Not needed | Not needed |
| `protection-baseline.yaml` | A snapshot policy, a SnapMirror policy and optionally a SnapMirror relationship (`AWS::FSx::*` resources) | Not needed | Not needed |

### Measured results
| # | What was checked | Result |
|---|---|---|
| 1 | `CreateVolume` with `CloneConfiguration` (JunctionPath given) | The volume showed up in the API about 2 s after the request and reached `CREATED` in about 57 s |
| 2 | Two runs of Provision in `clone-with-s3ap.yaml` (clone of a 1 GiB UNIX volume, file system user UNIX root) | Both succeeded and returned the alias in 110 s and 79 s. `PutObject` and `ListObjectsV2` worked on the first alias; the storage class was `FSX_ONTAP` |
| 3 | Created `protection-baseline.yaml` with policies only, then deleted it | Both succeeded. No ONTAP credentials were used |
| 4 | Cleanup runs (one with TTL 600 s, one with TTL 60 s) | The TTL 60 s run succeeded 82 s after Provision finished and the volume moved to `DELETING`. The TTL 600 s run failed (the "After an access point is gone" row of "Constraints found") |
| 5 | Passed `SourceVolumePath` and `DestinationVolumeId` to `protection-baseline.yaml`, created the SnapMirror relationship and deleted it | The relationship was `CREATED` and `UNINITIALIZED`. After the `State=SNAPMIRRORED` update it was `SNAPMIRRORED` with `Healthy` `true`. Deleting the stack removed the relationship |
| 6 | Created the same relationship on a 4 GiB volume that holds a 512 MiB random file (written with `PutObject` through an S3 Access Point) and initialized it | At the first check, about 21 s after the update, it was `SNAPMIRRORED` with transfer `success`. **`BytesTransferred` stayed 0 and `Duration` stayed `PT0S`** (unchanged for about 10 minutes). The destination's CloudWatch `StorageUsed` was about 517 MiB, so the data had arrived. `LagTimeInMinutes` was 0. One observation |

A SnapMirror relationship was created with `SourceVolumePath` from a 1 GiB RW volume to a DP volume in the same file system and deleted with the stack (#5, once). **A relationship created by CloudFormation is `UNINITIALIZED` and no transfer starts.** Sending `State=SNAPMIRRORED` to `UpdateSnapmirrorRelationship` initializes it, and `TransferState` reached `success` in about 10 s (0 bytes, the volume was empty). Initialization is an operation outside the template.

### Constraints found
| Item | What | Handling |
|---|---|---|
| Step Functions FSx model | It rejects `CloneConfiguration` (2026-11-29, `SCHEMA_VALIDATION_FAILED`). `createAndAttachS3AccessPoint`, `deleteVolume` and the others are accepted | Only the call that creates the clone is a Lambda. Remove it when Step Functions catches up |
| Lambda AWS SDK | Cloning needs botocore 1.44.10 or later. The SDK in this repository's development `.venv` is older and rejected `CloneConfiguration` | The Lambda bundles a pinned boto3 (`requirements.txt`) |
| `JunctionPath` | Required when creating a clone (`Missing required parameter` otherwise) | Defaults to `/<clone name>` |
| AWS CLI | Needs v2 2.42.2 or later; older versions have no `describe-snapmirror-relationships` and similar | The steps check the version |
| cfn-lint | 1.56 has no schema for the new resource types and returns E3006 | `ignore_checks: [E3006]` on the three resources; the real deployment is the check |
| Delete scope | A Cleanup that can delete any volume is dangerous | The `ManagedByStack` tag set at creation is an IAM condition |
| After an access point is gone | `DescribeS3AccessPointAttachments` returns `FSx.S3AccessPointAttachmentNotFoundException` for a name that no longer exists (mind the capitalization of FSx). The first version wrote `Fsx.`, did not catch it, and the TTL 600 s Cleanup failed | Both states now catch that name; the TTL 60 s rerun succeeded |
| `DetachAndDelete` on a gone access point | A name that no longer exists returns `not authorized`, because the tag condition cannot be evaluated (not NotFound) | Re-running Cleanup works only while the access point exists. Delete a leftover volume by hand with `delete-volume` |

## Benefits by use case
Numbers are single measurements or what the announcement states.

| Use case | Before | From 2026-11 | Confidence |
|---|---|---|---|
| Dev/test data refresh (FC7) | Create the clone in ONTAP and wait about 30 minutes for AWS to see it | Clone and S3 Access Point with the FSx API only, about 2 minutes | One measurement (#2). Large volumes, second/third generation and Multi-AZ not measured |
| Read-only environment for analytics and AI | Read production through its S3 Access Points, or copy to a bucket | Attach a separate S3 Access Point to a clone and read it from Athena, Glue or Bedrock without touching production | Playbook console measurement. Here, `PutObject` and listing were checked |
| Data protection automation | A tool that holds ONTAP credentials sets up SnapMirror and policies | Declare in CloudFormation, record in CloudTrail, read status with `DescribeSnapmirrorRelationships` | Policy and same-file-system relationship create, initialize and delete checked (#3, #5). Cross-file-system and cluster-peer relationships not run |
| Handing data to and from buckets | A download-and-upload relay | Server-side copy | See the Playbook and sibling repository measurements (owner, permissions and modified time are not carried over) |
| Operation by an agent | Hand ONTAP credentials to the agent | Expose Step Functions as an AgentCore Gateway tool and limit scope with IAM | Announcement text. Not run here |

## Proposed changes for the file portal
The file portal currently drives snapshots, clones, SnapMirror and peers through the ONTAP REST API ([capability map](../../solutions/amplify-portal/docs/admin-capability-map.en.md)). Before 2026-11-23 AWS had no operation for them, so that was the only route. Now the FSx API covers part of it, so each screen needs its route chosen again.

| Screen | Now | With the FSx API | Gain | Note |
|---|---|---|---|---|
| Snapshot list, create, delete | ONTAP REST (Lambda in the VPC) | `DescribeSnapshots` / `CreateSnapshot` / `DeleteSnapshot` | The list matches the AWS side at once; runs outside the VPC | Locking (Tamperproof) stays on ONTAP REST |
| Clone (with S3 Access Points) | Created over ONTAP REST; attached after AWS sees it | `CreateVolume` + `CreateAndAttachS3AccessPoint` | Wait drops from about 30 minutes to tens of seconds; one screen end to end | Created in the parent's SVM. Delete the clones before the parent |
| SnapMirror status and creation | ONTAP REST | `DescribeSnapmirrorRelationships` (`Healthy`, `LagTimeInMinutes`, `TransferState`) | No credentials; relationships created in ONTAP also appear | `Healthy` alone does not show lag. Decide the lag threshold separately |
| Cluster peer and SVM peer | ONTAP REST | `CreateClusterPeer` / `CreateStorageVirtualMachinePeer` and others | The capability map's "no console operation" no longer holds | `CreateClusterPeer` is an entry to an ONTAP outside AWS. Limit who may call it |
| Copy to and from buckets | No screen | The portal's IAM role runs `CopyObject` / `UploadPartCopy` | A copy that does not pass through the browser | Over 5 GiB needs `UploadPartCopy`; over 50 GiB cannot be written through an access point. Owner and permissions are not carried over |

**Where authorization sits changes.** With ONTAP REST, storage-side permissions were the last line; with the FSx API the calling IAM role's permissions are everything. The design needs Cognito groups mapped to allowed actions and separate roles per action. This table is a proposal and is not implemented. Implementation will be separate PRs, one per screen.

## Server-side copy measurements (sources)
This repository did not re-measure them. The values below are measurements in Playbook notes (Japanese); the conditions are stated there.

| What was checked | Value | Source |
|---|---|---|
| A 6 GiB file copied with `aws s3 cp` (768-part `UploadPartCopy`) | 24 s from an access point to a bucket, 129 s from a bucket to another access point. A single `CopyObject` over 5 GiB returned `InvalidRequest` | [Use-case note](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/blob/main/docs/ja/domains/data-utilization/notes/s3-access-points-server-side-copy-use-cases.md) |
| Owner, mode, modified time | Not carried over. A 640 file became 644 and the modified time became the copy time | Same |
| Round trip with an S3 Files bucket | A file copied from the volume to the bucket was readable through the S3 Files mount at p50 about 1.5 s. A file written through S3 Files reached the bucket at p50 about 64 s | [S3 Files bridge note](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/blob/main/docs/ja/domains/data-utilization/notes/s3-files-and-access-points-bridged-by-copy.md) |
| Constraints (encryption SSE-FSX, storage class `FSX_ONTAP`, restore Glacier classes first) | See the constraints table | [Constraints note](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/blob/main/docs/ja/domains/data-utilization/notes/s3-access-point-constraints.md) |

## Not yet checked
- Creating a SnapMirror relationship between file systems or across a cluster peer (creating a cluster peer connects to an ONTAP outside AWS and needs approval and a counterpart). When `BytesTransferred` stays 0, and its value on an incremental transfer
- Update behavior when a snapshot policy is assigned through `AWS::FSx::Volume`
- Clone time for large volumes, second and third generation, Multi-AZ
- Re-measuring server-side copy (this repository will cite the Playbook and sibling records and only re-check owner, permissions, modified time and storage class)
- A list of existing patterns where a download-and-upload relay can be replaced

## Steps to check in your own environment
| # | Step | What it shows |
|---|---|---|
| 1 | Run `aws --version` and confirm AWS CLI v2 is 2.42.2 or later | Whether the new FSx commands exist |
| 2 | Run `aws fsx describe-snapmirror-relationships` | Whether relationships created in ONTAP appear in the AWS API (read-only) |
| 3 | Deploy `clone-with-s3ap.yaml` with `sam build` and `sam deploy`, then run Provision with a parent volume | Whether the clone and S3 Access Point are created in about 2 minutes |
| 4 | After the TTL, run `describe-volumes` and `describe-s3-access-point-attachments` | Whether Cleanup removed the clone and the access point |

The template creates only the clone and the access point and never touches the parent volume. To clean up, wait for the TTL or start the Cleanup execution by hand.
