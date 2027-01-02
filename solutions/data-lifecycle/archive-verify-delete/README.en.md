# archive-verify-delete: archiveless archive and ingest workflows with verification and approval

🌐 **Language / 言語**: [日本語](README.md) | English | [한국어](README.ko.md) | [简体中文](README.zh-CN.md) | [繁體中文](README.zh-TW.md) | [Français](README.fr.md) | [Deutsch](README.de.md) | [Español](README.es.md)

📚 **Documentation**: [アーキテクチャ (日本語)](docs/architecture.md) | [Architecture](docs/architecture.en.md)

## Overview

![Two-row diagram. Archive: files on the Amazon FSx for NetApp ONTAP volume are copied through S3 Access Points to an S3 bucket. After a consistency check and an approval, the originals are removed. Ingest: objects in an S3 bucket are copied through S3 Access Points to the volume, and nothing is removed.](https://raw.githubusercontent.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/12ba10ff95a062bda3ec88981a0a73da7b2b1488/docs/_assets/images/png/archive-ingest-overview-en@2x.png)

[Dark-background version](https://raw.githubusercontent.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/12ba10ff95a062bda3ec88981a0a73da7b2b1488/docs/_assets/images/png/archive-ingest-overview-en-dark@2x.png)

A volume on Amazon FSx for NetApp ONTAP (FSx for ONTAP, a managed file storage service on AWS) keeps files, for example from projects that ended, for years while almost nobody opens them, and they keep filling its capacity. Conversely, you may want to use data that sits in S3 under file access permissions and ONTAP audit logs. The archive process suits volumes that hold data kept for years and almost never opened: deliverables of completed projects, areas of people who left or projects that went dormant, and research or design data within a retention period. It does not suit volumes where most data is regenerated and deleted within weeks (scratch space that is deleted automatically, regression-test or CI output), because little data stays for years and archiving frees little capacity.

Archiveless is the idea that users (the people who use the files) need not think about where archived data is kept or which resources hold it, in the same way that serverless lets users stop thinking about where servers are and which resources run them. The "less" means the same as in serverless. The servers do not disappear; users just no longer have to think about where they are. The archive works the same way: it still exists, and users no longer have to manage where it is kept.

archive-verify-delete (this code) implements that idea between FSx for ONTAP and Amazon S3. It has two processes: the archive process (volume to S3 Glacier) and the ingest process (S3 to the volume). The name archiveless covers both.

- **Archive**: Files on the volume (the place where the files are kept) that are rarely accessed are copied to a bucket in an S3 Glacier storage class (a low-cost class for long-term storage). An integrity check confirms that each copy matches its original, and after a person approves, the original files are removed from the volume, which frees capacity.
- **Ingest**: Data in S3 is copied to an FSx for ONTAP volume as files. The files then sit under file access permissions (Windows ACL, UNIX owner) and ONTAP audit logs. Nothing is removed.

The `delete` in the name archive-verify-delete refers to the step that removes the original files in the archive process. The ingest process removes nothing.

Both processes are serverless workflows with checks and approval, built on AWS Step Functions (a workflow service) and AWS Lambda (a function execution service). This code reads and writes the volume's files through S3 Access Points (an entry point that exposes a volume through the S3 API).

**What archiveless covers.** It does not mean transparent access. Once this code removes an archived file, that file is no longer at its original path, so you do not open it there.

**The wait to get a file back.** To get it back, an operator starts a restore run, which requests the retrieval of the S3 Glacier object, and then you wait for it. The wait is minutes to 48 hours, depending on the storage class and the `tier`, which is the S3 Glacier setting for how fast the retrieval runs. Users have to accept this wait.

**What removes the need to track where files went.** A ledger (a DynamoDB table) records where every file went. State machines (Step Functions workflows) copy, check, remove, restore, and ingest. During operation, people start runs and approve them. People also do the setup (the Access Point policy, and the ACL on the parent folder before an ingest) and, after a restore, re-apply the owner, mode, and modification time on a host that mounts the volume over NFS. In this document, the people who start runs and approve them are "operators" ([Terms used in this document](#terms-used-in-this-document)).

**What you get.** Reusable code. An AWS SAM template creates 2 state machines (`archive` and `restore`), plus `ingest` only when you set `IngestSourceBucketName`. It creates up to 10 Lambda functions; the ingest function and the ONTAP REST function exist only when you set their parameters. The code is in the repository FSx-for-ONTAP-S3AccessPoints-Serverless-Patterns (the pattern repository), under `solutions/data-lifecycle/archive-verify-delete/`.

**Who it is for.**

- Readers who decide whether this concerns their organization (IT administrators, planners, managers): this overview tells you whether you have the problem, either "free capacity on a volume" or "handle S3 data under file permissions and audit logs". A person's approval always comes before a file is removed.
- Engineers who deploy it: you can use the AWS CLI and the AWS SAM CLI, and you can attach S3 Access Points to an FSx for ONTAP volume.

**How to start.** Start with one of these two. The prerequisites (tools, permissions, Access Point conditions) are in [What you need](#what-you-need).

- Archive: start with a dry run of 5 files or fewer. It removes no original file, and you set only 4 values. [First dry run](#first-dry-run)
- Ingest: ingest a few objects, and wait for an operator's approval first. Nothing is copied before the approval. [First ingest run](#first-ingest-run)

### What was verified, and limits that affect the decision

**What was verified.** Unit tests, and runs on real AWS resources in the Tokyo Region (ap-northeast-1). What was and was not verified is in [Measurement records](#measurement-records) and [Constraints and unverified items](#constraints-and-unverified-items).

**Limits that affect the decision.**

- After this code removes an archived file, the file is no longer at its original path. Getting a file back means waiting for the retrieval, which takes minutes to 48 hours. The 48 hours is the usual time for S3 Glacier Deep Archive `Bulk` in the AWS documentation (checked 2026-12-12), not an upper limit (see `ApprovalValidityHours` and `RestorePollMinutes` in [Choosing parameter values](#choosing-parameter-values)). The wait is per file. The default `tier` of `restore` is `Bulk` and the default `MapConcurrency` is 1, so the waits for several files add up to about the number of files times the wait for one. The formula to estimate it is in the row "Retrieval wait and approval validity in ingest" of the [Pre-production checklist](#pre-production-checklist).
- It is not a backup. There is one copy (two when you set a second bucket), and no point-in-time recovery point ([Division of roles with backup](#division-of-roles-with-backup)).
- This code sets no immutability feature on the archive bucket ([Retention and immutability](#retention-and-immutability)).
- The conditions that suit this code and those that do not are in the table in [When to use this code and when to choose another](#when-to-use-this-code-and-when-to-choose-another).

### Reading order

To deploy this code, read in this order.

| Stage | Where | What you get |
|---|---|---|
| 1. Check prerequisites | [What you need](#what-you-need) | Tools, permissions, and Access Point conditions |
| 2a. First run (archive) | [First dry run](#first-dry-run) | Copy and check up to 5 files without removing the originals. You set only 4 values |
| 2b. First removal (archive) | [First test removal](#first-test-removal) | After approval, remove 1 to 3 test files for real and check the result |
| 2c. First restore (archive) | [First restore](#first-restore) | Restore one file that 2b removed and check the wait and the result |
| 2d. First run (ingest) | [First ingest run](#first-ingest-run) | Add `IngestSourceBucketName`, deploy, and ingest a few objects after approval. Nothing is removed |
| 3. Values for your environment | [Choosing parameter values](#choosing-parameter-values) | The order and the rationale for the 37 parameters |
| 4. How it works | [Processing flow](#processing-flow), [Approving and rejecting](#approving-and-rejecting) | State transitions, and how to approve or reject |
| 5. Before production | [Pre-production checklist](#pre-production-checklist), [Production run](#production-run) | Checks before you allow removal on a production volume. Each row says whether it applies to archive, ingest, or both. After the checks, do the archive production run |
| 6. Reference | [Measurement records](#measurement-records), [Constraints and unverified items](#constraints-and-unverified-items) | What was verified and what was not |
| When something fails | [Trouble in the first run](#trouble-in-the-first-run) | Environment-specific failures: Python, SSO, an existing `samconfig.toml` |

### How it works in brief

**How files are read and written.** Copying, integrity checks, removing, and restoring use the S3 API of S3 Access Points. These tasks need no NFS mount and no SMB share. There are two exceptions. Selecting files by last access time (`selection=ATIME`) and reading file attributes use the ONTAP REST API, which needs a Lambda function in your VPC, ONTAP credentials, and the management endpoint. Re-applying the owner, mode, and modification time after a restore runs on a host that mounts the volume over NFS.

In the archive process, each file goes through the following steps. Only files that pass the integrity check of the copy (step 3) appear in the approval list. After approval, the `delete` function checks the following six conditions, in this order, for each file of a `dryRun=false` run. It removes the original file only when all six hold. A file that fails a condition is dropped from the removal set and stays.

| No. | Condition | What is checked | Result of the item when it fails |
|---|---|---|---|
| 1 | The approving execution is running | The ledger item is `APPROVED`, the execution that recorded the approval is the execution that called this `delete`, and that execution is still running | `NOT_APPROVED` |
| 2 | The approval is within its validity period | The approval is at most `ApprovalValidityHours` old. An approval time that cannot be read counts as expired | `NOT_APPROVED` |
| 3 | The second copy passed the integrity check | Only when you set `SecondCopyBucketName`. The second copy is `VERIFIED` | `NOT_VERIFIED` |
| 4 | The approval signature is valid | Only when `ApprovalSigning` is `true` (the default). The signed approval record verifies with KMS and matches the ledger item (approver, time, execution, size, ETag, checksum) | `NOT_APPROVED` |
| 5 | The last-minute recheck | The copy in the archive bucket (and the second copy, if any) still exists, and the checksum and size that `HeadObject` returns match the ledger. This is a second check, separate from the integrity check right after the copy | `NOT_VERIFIED` |
| 6 | The ETag and size of the original file | The ETag (the value that S3 returns for each object; it is not a hash of the content, see [Terms used in this document](#terms-used-in-this-document)) and size of the original file on the Access Point equal the ledger | `CHANGED` |

This table was written from `delete_one` in `functions/delete/handler.py`.

1. Record the original file's size, ETag, SHA-256, and CRC64NVME in the ledger (an Amazon DynamoDB table).
2. Copy the file to the archive bucket with `CopyObject`, with a storage class that you choose. The key is `<ArchivePrefix><runId>/<original key>`.
3. Integrity check: compare the checksum and size that the bucket returns with the values in the ledger.
4. A person approves the list of files that matched. The ledger records the approval as `APPROVED`. By default, the approval is rejected when the same principal started the run and approved it. This check compares the values that the caller reports. It does not prove who the caller is. A principal is the caller of an API, such as an IAM user or role.
5. For files that are `APPROVED` in the ledger only, check the six conditions in the table above. Remove the original file only if all of them hold.

To restore, this code looks up the files in the ledger, requests a retrieval of the objects in the bucket (S3 `RestoreObject`), waits until the retrieval completes, and copies each file back to the Access Point with `CopyObject`. It then reads each restored file back and compares it with the SHA-256 and CRC64NVME in the ledger.

### Retention and immutability

This code does not use S3 Object Lock, S3 Glacier Vault Lock, AWS Backup Vault Lock, SnapLock, or snapshot locking, and the template does not contain them. It sets no retention period, so a principal with permission can delete the objects in the archive bucket. For the assumptions of this code and a comparison with other approaches, see [Comparison of nine approaches to moving files to archive classes](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/blob/main/docs/ja/reference/comparison/archive-tiering-library-options.md) (in Japanese) in the Hub (the FSx for ONTAP Adoption Playbook, a knowledge-base repository of adoption findings for FSx for ONTAP).

### When to use this code and when to choose another

| Suited to | Not suited to (choose another approach) |
|---|---|
| Rarely accessed files occupy SSD capacity, and the file system lets you shrink SSD capacity. | On a first-generation file system, you can only increase the provisioned SSD capacity (the AWS documentation says so). So I expect that moving files does not lower the SSD charge (my judgment from that statement; I did not measure the charge). On second- and third-generation file systems you can shrink it, but it takes hours to weeks, and it pauses when SSD utilization is above 80 % ([File system storage capacity and IOPS](https://docs.aws.amazon.com/fsx/latest/ONTAPGuide/storage-capacity-and-IOPS.html), checked 2026-12-08). Check first whether capacity pool tiering is enough. |
| Files of 128 KiB or more (the default lower limit) that can each be read on its own. | A volume that mostly holds small files. S3 Glacier Flexible Retrieval and S3 Glacier Deep Archive add 40 KB of metadata to each object, and S3 Glacier Instant Retrieval bills each object as at least 128 KB ([Comparing the Amazon S3 storage classes](https://docs.aws.amazon.com/AmazonS3/latest/userguide/storage-class-intro.html#sc-compare), checked 2026-11-26). For small files, the added amount is larger than the file. |
| A person can review the list before the move, and waiting for approval is acceptable. | A process that must delete automatically without approval. This code never removes files without approval. |
| A restore may wait from a few minutes to 48 hours per file for the retrieval, depending on the storage class and `tier`. | Files that stay open for writing (databases, VM disk images), and cases that move only part of a tabular dataset. |
| You have no retention or immutability requirement, or another mechanism meets it. | A case where this code alone must meet a retention or immutability (WORM) requirement. This code does not use Object Lock or similar features. |
| You do not need an analytics service to read the objects in the archive bucket directly. | A case where you want to query the archived files directly with Amazon Athena. For each table, Athena skips S3 Glacier Flexible Retrieval and S3 Glacier Deep Archive objects unless you set `read_restored_glacier_objects` to `true`. Even with `true`, Athena reads only objects that are already restored, and it does not restore them. The setting applies only to Apache Hive tables ([Query restored Amazon Glacier objects](https://docs.aws.amazon.com/athena/latest/ug/querying-glacier.html), checked 2026-12-08). This row covers Athena only, not other analytics services. |

### Division of roles with backup

The archive that this code makes is not a backup. It holds one copy in the archive bucket (two, if you configure a second bucket). It has no recovery points for specific times, and it cannot restore a whole volume. Choose the mechanism by what you want to protect.

| What you want to protect | Suitable mechanism | Conditions on the mechanism (as documented, checked 2026-12-08) |
|---|---|---|
| Return the volume to a point in time after an accidental deletion or corruption. | FSx for ONTAP volume backups (automatic daily backups, AWS Backup). | A restore creates a new volume on an FSx for ONTAP file system in the same Region. When a backup takes its snapshot, the backup fails if the volume's SSD utilization is above 98 % ([Protecting your data with volume backups](https://docs.aws.amazon.com/fsx/latest/ONTAPGuide/using-backups.html)). |
| Restore a single file after a recent accidental deletion. | Volume snapshots. | A snapshot uses capacity on the same volume. While a snapshot holds a deleted file, the capacity of the whole file is not freed. In one measurement, deleting a 1 GiB file that had a snapshot taken after it was written reduced the volume's used capacity by about 800 MiB (a volume with storage efficiency, one run; the snapshot used more than the capacity reserved for snapshots, and the excess cut into the volume's used capacity; see [Behavior confirmed in end-to-end runs](#behavior-confirmed-in-end-to-end-runs)). Without the snapshot, the capacity came back within 10 seconds. |
| Replicate to another file system. | SnapMirror. | The destination also needs capacity. |
| Keep rarely accessed files for the long term and retrieve them one file at a time. | This code. | It meets no retention or immutability requirement. A restore waits from a few minutes to 48 hours for the retrieval. |

Automatic daily backups of an FSx for ONTAP volume are on by default when you create the file system. The default retention is 30 days, and the maximum is 90 days (same page). A file that you archive and delete stays in the backups for that period. To read the retention, run `aws fsx describe-file-systems --query "FileSystems[].[FileSystemId,OntapConfiguration.AutomaticBackupRetentionDays]"`. Before you approve a deletion, check that the backups and their retention meet your organization's policy.

A list of where the files that you archived and removed remain (snapshots, SnapMirror destinations, backups) and for how long, and how to close the path that reads snapshots through S3 Access Points, are in [Deletion requests and the copies that remain after deletion](https://github.com/Yoshiki0705/FSx-for-ONTAP-Cyber-Resilience-Patterns/blob/main/docs/data-protection/deletion-requests-and-retained-copies.md) in the FSx-for-ONTAP-Cyber-Resilience-Patterns repository. The procedure and constraints for keeping a recovery point that cannot be deleted until its expiry are in [Tamperproof Snapshot](https://github.com/Yoshiki0705/FSx-for-ONTAP-Cyber-Resilience-Patterns/blob/main/docs/ontap-native/tamperproof-snapshot.md) in the same repository. This code itself sets neither lock. <!-- allow:not-a-claim: describes what this code configures, not a vendor limitation -->

### Terms used in this document

| Term | Meaning |
|---|---|
| User | A person who uses the files. When a user wants a file back, the user has to accept the wait for the retrieval. |
| Operator | A person who starts a run and approves it. These are the people's daily tasks during operation. People also do the setup and the re-applying of attributes after a restore. |
| Principal | The caller of an API, such as an IAM user or role. "The same person started and approved" means the same principal. |
| Access Point | One entry point of S3 Access Points that you attach to a volume. Like an S3 bucket, you call it by its alias (a name that you use in place of a bucket name). The name of the feature is "S3 Access Points". |
| Ledger | A DynamoDB table that holds the state of each file (`SELECTED`, `VERIFIED`, `APPROVED`, `DELETED`, and others), its checksums and attributes, and the approval records. The key is `(runId, key)`. |
| `runId` | The identifier of one run. It is part of the key in the archive bucket and the key in the ledger. If you do not set it in the input, this code uses the name of the Step Functions execution. |
| Copy | An object that this code creates in the archive bucket. The second copy is another object in a different bucket in the same Region. |
| dry run | A run with `dryRun=true`. It creates the copies and checks their integrity but does not remove the originals. It also waits for approval. |
| Restore (the `restore` state machine) | The process that copies files from the copies back to the volume's Access Point. Making an S3 Glacier object readable is a separate operation, called "retrieval" in this document. It is one part of a restore, and the wait of a restore is the wait for the retrieval. |
| ETag | The value that S3 returns for each object. On FSx for ONTAP S3 Access Points it is not a hash of the content. In this environment (one measurement each), it changed when `touch` changed only the modification time, it was the same for 3 files with the same size and modification time but different content, and it did not change with `chown` or `chmod` ([Behavior confirmed in end-to-end runs](#behavior-confirmed-in-end-to-end-runs)). This code compares the ETag with the ledger as a signal that the size or modification time changed, and it confirms the content with SHA-256 and CRC64NVME. |
| SHA-256, CRC64NVME | Checksums of the whole file content. |
| Task token | The string that Step Functions `waitForTaskToken` issues so that the approver can return an approval or a rejection. |
| `claim` | The ARN of the calling execution, which you pass when you call the `delete` function. The function deletes only the items whose `approvalExecutionArn` in the ledger matches it. |
| `reconcile` | An action of the `delete` function, not a separate Lambda function. It tidies up the `DELETING` and `APPROVED` items that an interrupted deletion left behind, so that they match the state of the Access Point. It runs when you start the same `runId` with `"resume": true`. |
| EMF | The CloudWatch Embedded Metric Format. It creates metrics from function logs. |

## First dry run

A dry run (`dryRun=true`) copies the selected files to the archive bucket, checks the integrity of the copies, and waits for approval. It does not remove the original files. The copies sit in an archive storage class, so the storage charge and the minimum storage duration of that class apply (90 days for `GLACIER`, 180 days for `DEEP_ARCHIVE`). Use 5 files or fewer when you try it. A dry run of 7 files that included a 5.5 GiB file took 244 seconds, including about 70 seconds of waiting for approval (2026-11-26, one run).

### What you need

- Tools: the AWS CLI, the AWS SAM CLI, Python 3 (for `tools/render_access_point_policy.py`, and for `tools/verify_approval_chain.py`, which checks approval signatures and needs `boto3`), and Docker (for files larger than 5 GiB on Fargate, and when you have no local Python 3.13). The Lambda runtime is `python3.13` (`Globals` in `template.yaml`). If Python or `boto3` fails, see [Trouble in the first run](#trouble-in-the-first-run).
- Permissions in the account that you deploy to: create a CloudFormation stack, and the IAM roles, KMS key, Lambda functions, Step Functions state machines, DynamoDB table, SNS topic, S3 buckets, CloudWatch alarms, and EventBridge rule that the stack creates. The first SAM deployment also creates an S3 bucket for its artifacts (`resolve_s3 = true` in `samconfig.toml`). `capabilities = "CAPABILITY_IAM"` is required because the stack creates IAM roles.
- An Access Point that is attached to an FSx for ONTAP volume and meets these 3 conditions:
  - Its state is `AVAILABLE`.
  - Its network origin is `Internet`. Most of the Lambda functions and Step Functions call the Access Point from outside a VPC. An Access Point with a VPC origin does not work as it is. The network origin is fixed when you create the Access Point, so if yours does not work, create a new Access Point with an Internet origin. The pre-production checklist shows how to check this and what a failure looks like with a VPC origin. I did not measure a run of this code with a VPC origin.
  - The file system user of the Access Point can read the target files. For a run that removes originals, that user must also be able to write to the parent directories.
- If you do not have an Access Point yet: attach one to an existing volume with `aws fsx create-and-attach-s3-access-point` or the FSx console. The volume must be mounted (it must have a junction path; [Creating access points](https://docs.aws.amazon.com/fsx/latest/ONTAPGuide/create-access-points.html), checked 2026-12-08). To get a disposable file system as well, use the [S3 Access Points copy-test environment](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/tree/main/examples/s3-access-points-copy) in the Hub, which also holds the test environment for this code. It creates and deletes the environment with one template and scripts. The page is in English, and a procedure in Japanese is in [the rebuild notes](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/blob/main/docs/ja/domains/data-utilization/notes/s3ap-copy-test-environment.md) (in Japanese). In its README, the table "Using this environment with archive-verify-delete" shows which value of that environment gives each of these parameters: `AccessPointAlias`, `AccessPointArn`, `VolumeUuid`, `OntapManagementIp`, `OntapSecretArn`, `VpcId`, and `SubnetIds`. Read "Cost" and "Teardown" in the same README first. It is not a production design.
- Files to try: up to 5 files of 128 KiB or more. By default, this code does not select smaller files (`MinFileSizeBytes`).
- A name for the archive bucket (the stack creates a new bucket) and an email address that receives approval requests.

The following commands return the alias, ARN, state, attached volume, file system user, and network origin of your Access Point. The `Type` of `Identity` is `UNIX` or `WINDOWS`, and the user name is the `Name` of `UnixUser` or `WindowsUser` (from the `FileSystemIdentity` shape in the AWS CLI model; I did not check the real output for this README).

```bash
aws fsx describe-s3-access-point-attachments \
  --query "S3AccessPointAttachments[].{Name:Name,State:Lifecycle,Alias:S3AccessPoint.Alias,Arn:S3AccessPoint.ResourceARN,Volume:OntapConfiguration.VolumeId,Identity:OntapConfiguration.FileSystemIdentity}"
aws s3control get-access-point --account-id <12-digit account ID> --name <Access Point name> --query NetworkOrigin
```

### Steps

1. In the repository root, change to the code directory and create `samconfig.toml`.

   ```bash
   cd solutions/data-lifecycle/archive-verify-delete
   cp samconfig.toml.example samconfig.toml
   ```

2. In `samconfig.toml`, replace the 4 values in the following table with your own. Leave the rest at their defaults, which work. In `AccessPointArn`, also replace the sample account ID and Region.

   | Parameter | Value |
   |---|---|
   | `AccessPointAlias` | The `Alias` that the Access Point command returned, including the final `-ext-s3alias`. |
   | `AccessPointArn` | The `Arn` that the Access Point command returned. |
   | `ArchiveBucketName` | The name of the new bucket that the stack creates. It must be unique across all S3 accounts. |
   | `NotificationEmail` | The address that receives approval requests. For a trial, an address that cannot receive mail also works (see the note under step 4). |

   `<stack>` is the `stack_name` in `samconfig.toml` (`fsxn-s3ap-archive-verify-delete` in the sample). In later commands, `<stack>` means this value. To try this code outside Tokyo (`ap-northeast-1`), set `region` in `samconfig.toml` and the Region in `AccessPointArn` to the same value.

3. Build and deploy. Answer `y` to the change set confirmation (`confirm_changeset = true`).
   ```bash
   sam build && sam deploy
   ```
   The deployment succeeded when the stack status is `CREATE_COMPLETE`. A dry run does not need an Access Point policy (in the same account, a run passed without one; see "Behavior confirmed in end-to-end runs"). Attach the policy before production ([Access Point policy to attach after deployment](#access-point-policy-to-attach-after-deployment)). If the stack ends in `ROLLBACK_COMPLETE`, if `sam deploy` stops on an expired SSO token, or if you want to keep an earlier test's `samconfig.toml`, see [Trouble in the first run](#trouble-in-the-first-run).
4. Confirm the SNS subscription. Choose the confirmation link in the email that arrives at `NotificationEmail`. If you do not, you receive no approval request email, and the run waits at the approval step.

   ```bash
   aws cloudformation describe-stacks --stack-name <stack> --query 'Stacks[0].Outputs' > outputs.json
   aws sns list-subscriptions-by-topic --topic-arn <NotificationTopicArn> \
     --query 'Subscriptions[].SubscriptionArn'   # no PendingConfirmation should remain
   ```

   If you cannot receive mail at `NotificationEmail`, the trial run still goes through to the end. The approval task token is in Parameter Store at `/<stack>/approvals/<runId>`, and you choose the `runId` in step 5, so step 6 does not need the email. In this case, the approval request and the result emails are not delivered, and the subscription stays `PendingConfirmation`. On 2026-12-08, I deployed with an `example.com` address that cannot receive mail, and the run went from approval to deletion (once). Give `NotificationEmail` a value that matches the `AllowedPattern` of the parameter.


5. Start the dry run. `<ArchiveStateMachineArn>` is in `outputs.json`. You choose the `runId`. If you omit it, this code uses the name of the Step Functions execution. Write it down, because you use the same `runId` to restore and to clean up an interrupted run.

   `prefix` is the key prefix as the Access Point sees it. It is a path relative to the root of the volume, and it ends in `/`. The following commands list the top-level folders, and then the files of 128 KiB or more under one folder. Choose a folder in which 5 files or fewer match. I did not run these two commands for this README.

   ```bash
   aws s3api list-objects-v2 --bucket <AccessPointAlias> --delimiter / --max-items 20 \
     --query 'CommonPrefixes[].Prefix'
   aws s3api list-objects-v2 --bucket <AccessPointAlias> --prefix <folder>/ --max-items 50 \
     --query 'Contents[?Size>=`131072`].[Key,Size]'
   ```

   ```bash
   aws stepfunctions start-execution --state-machine-arn <ArchiveStateMachineArn> \
     --input '{"runId": "trial-001", "olderThanDays": 0, "prefix": "<folder that holds the trial files>/", "maxFiles": 5, "storageClass": "GLACIER"}'
   ```

   If you omit `storageClass`, the copies go to `DEEP_ARCHIVE` (minimum storage duration 180 days). The example sets `GLACIER` (90 days) explicitly to keep the cost of the trial down. Because `olderThanDays` is 0, every file of 128 KiB or more under `prefix` is a target. In production, enter the number of days that you want to select.

6. Wait for the approval request email (subject `Approval needed: archive run trial-001`), and approve. If you cannot receive the email, approve with the following command without waiting for the request (see the note under step 4). A dry run also waits for approval. If you do not approve, the run ends after `ApprovalTimeoutHours` (default 72 hours) with the result `REJECTED_OR_TIMED_OUT`. In a dry run, the check that separates the starter from the approver does not run, because row 7 of the archive flow table ("Record the approval") applies only when `dryRun=false`. In a trial, you can approve with your own principal. You need `ssm:GetParameter` and KMS decryption to read the token, and `states:SendTaskSuccess`.

   ```bash
   TOKEN=$(aws ssm get-parameter --name /<stack>/approvals/trial-001 --with-decryption --query Parameter.Value --output text)
   aws stepfunctions send-task-success --task-token "$TOKEN" \
     --task-output "{\"approved\": true, \"approver\": \"$(aws sts get-caller-identity --query Arn --output text)\"}"
   ```

   For the production way to decide, the approver roles, and how to reject, see [Approving and rejecting](#approving-and-rejecting).

7. Check the result. The run succeeded when the execution is `SUCCEEDED` and `outcome` in the result file is `DRY_RUN_COMPLETED`. The original files remain on the volume.

   ```bash
   aws s3 cp s3://<ArchiveBucketName>/manifests/trial-001-result.json -
   ```

   | `outcome` | Meaning |
   |---|---|
   | `DRY_RUN_COMPLETED` | The run copied the files, checked their integrity, received approval, and ended. It removed nothing. |
   | `NO_FILES` | No file matched the conditions. Review `prefix`, `olderThanDays`, `MinFileSizeBytes`, and the exclusions. |
   | `NO_VERIFIED_FILES` | The run selected files, but no copy passed the integrity check. Look at the `MISMATCH` and `FAILED` items in the ledger. |
   | `REJECTED_OR_TIMED_OUT` | An approver rejected the run, or `ApprovalTimeoutHours` passed. Nothing was deleted. |
   | `COMPLETED_WITH_ERRORS` | Pending deletions, failures, or mismatches remain (in a dry run: `FAILED` and `MISMATCH`). Go to [Responding to failures](#responding-to-failures). |

   If the execution fails, open the execution history in the Step Functions console and read the `error` and `cause` of the failed state. The logs are in `/aws/vendedlogs/states/<stack>-archive`. File keys do not appear in the logs.

### Cleaning up after a dry run

The copies from a dry run remain in the archive bucket under `<ArchivePrefix>trial-001/`. Each dry run with a new `runId` adds copies, and each copy incurs the charge for the minimum storage duration. The functions in this stack have no permission to delete objects, so a principal that has the permission must delete the copies that you no longer need. If you delete a copy before its minimum storage duration ends, S3 bills the remaining days.

```bash
aws s3 rm s3://<ArchiveBucketName>/<ArchivePrefix>trial-001/ --recursive
```

When `EnableArchiveVersioning=true`, delete markers and old versions remain. To remove the trial stack, see [Update, remove, and redeploy](#update-remove-and-redeploy).

Next is the [First test removal](#first-test-removal).

### First test removal
After the dry run, remove a few test files for real, and check the approval, the removal conditions, and the ledger record. The files that this run removes are the input of the [First restore](#first-restore). A removed file no longer opens at its original path, so use only 1 to 3 test files that you can afford to remove.

The steps in this section come from the [start input](#archive-archive-state-machine) table in this README, the code (`functions/delete/handler.py`, `functions/approval/handler.py`, `shared/archive_verify/plan.py`), and `template.yaml`. I did not run this combination of inputs for this README. I confirmed a run from approval to deletion once with other inputs (2026-12-08; the note in step 4 of the [First dry run](#first-dry-run)).

Before you start:

- Put 1 to 3 test files (128 KiB or larger) that you may remove in a folder that is not production. Files smaller than 128 KiB are not selected by default (`MinFileSizeBytes`).
- Make sure that the Access Point user can write to the parent directory of those files. If it cannot, the copy succeeds but `DeleteObject` fails with `AccessDenied`, the item stays `DELETING`, and the file stays ([Access Point file system user](#access-point-file-system-user)).
- After removal, the copy in the archive bucket is the only copy of the file (when you did not set a second copy). Do not delete that copy until the first restore is done. As with the dry run, the storage charge and the minimum storage duration (90 days for `GLACIER`, 180 days for `DEEP_ARCHIVE`) apply.

Steps:

1. Decide who approves.
   - To test with two people: use separate IAM roles for the person who starts the run and the person who approves. Keep `RequireSeparateApprover` at `true` (the default) ([Example roles for the approver and the starter](#example-roles-for-the-approver-and-the-starter)).
   - To test alone: on the test stack only, change `"RequireSeparateApprover=true"` to `"RequireSeparateApprover=false"` in `samconfig.toml` and update with `sam build && sam deploy`. Do this while no execution is waiting for approval ([Update, remove, and redeploy](#update-remove-and-redeploy)). The trade-off is that the person who starts a run can approve it, so the check that separates starting from approving does not work. This setting is for testing; keep `true` in production ([Your own approval ends with `APPROVAL_REFUSED`](#your-own-approval-ends-with-approval_refused)).
2. Start the removal run. Use a `runId` that differs from the dry run's (a used `runId` is an input error). `prefix` is the folder that holds the test files you prepared before you started, and it ends with `/`. `dryRun` is the JSON boolean `false`; the string `"false"` is an input error.
   ```bash
   aws stepfunctions start-execution --state-machine-arn <ArchiveStateMachineArn> \
     --input '{"runId": "trial-002", "olderThanDays": 0, "prefix": "<folder that holds the test files>/", "maxFiles": 3, "storageClass": "GLACIER", "dryRun": false}'
   ```
   When `RequireSeparateApprover=true`, add `requestedBy` to the input, with the ARN of the principal that starts the run (the output of `aws sts get-caller-identity --query Arn --output text`). You can omit it when the value is `false`.
3. Approve. When the approval email (subject `Approval needed: archive run trial-002`) arrives, read the removal list before you approve and check that it holds only files that you may remove ([How to decide on an approval](#how-to-decide-on-an-approval)).
   ```bash
   aws s3 cp s3://<ArchiveBucketName>/manifests/trial-002.json -
   ```
   The approve and reject commands are in [Approval commands](#approval-commands). The token is at `/<stack>/approvals/trial-002`. If nobody approves, the run ends after `ApprovalTimeoutHours` (default 72 hours) and nothing is removed.
4. Check the result. The file is removed when all three of the following hold.
   - The run is `SUCCEEDED` and the `outcome` in the result file is `COMPLETED`.
     ```bash
     aws s3 cp s3://<ArchiveBucketName>/manifests/trial-002-result.json -
     ```
   - The `status` of the ledger item is `DELETED`.
     ```bash
     aws dynamodb get-item --table-name <stack>-ledger \
       --key '{"runId":{"S":"trial-002"},"key":{"S":"<key>"}}' \
       --projection-expression '#s' --expression-attribute-names '{"#s":"status"}'
     ```
   - The Access Point no longer has the key.
     ```bash
     aws s3api list-objects-v2 --bucket <AccessPointAlias> --prefix <key>
     ```
   For `COMPLETED_WITH_ERRORS`, go to [Responding to failures](#responding-to-failures). The meaning of the other `outcome` values is in the table in step 7 of the [First dry run](#first-dry-run).
5. Next is the [First restore](#first-restore). Use `trial-002` as `runId` and the key of the removed file as `keys`.
6. If you set `RequireSeparateApprover=false` to test alone, set it back to `true` and update the stack, or recreate the stack.

### First restore
Restore one test file that an archive run removed, and check the wait and the result. Do this after the test removal (`dryRun=false`; [First test removal](#first-test-removal)). A dry run removes nothing, so it leaves nothing to restore. A removed file cannot be opened at its original path; getting it back needs a restore request and a wait. The wait is minutes to 48 hours, depending on the storage class and the `tier`.
1. Choose the file. `runId` is the archive run that removed it (`trial-002` in the example). `keys` holds the key that the file had when the archive input selected it. Files that are `DELETED` in the ledger qualify.
2. Start the `restore` state machine (stack output `RestoreStateMachineArn`). You choose `restoreRunId`; it becomes part of the result file's name. `tier` is `Expedited`, `Standard`, or `Bulk`, and `Bulk` applies if you omit it.
   ```bash
   aws stepfunctions start-execution --state-machine-arn <RestoreStateMachineArn> \
     --input '{"runId": "trial-002", "keys": ["<key>"], "tier": "Standard", "restoreRunId": "restore-001"}'
   ```
3. Wait. The run checks whether the retrieval has finished every `RestorePollMinutes` (default 30 minutes). With S3 Glacier Flexible Retrieval and `Standard`, the first 256 KiB file came back 3 hours 10 minutes after the request (one observation; [Restore](#restore)). When you restore several files and `MapConcurrency` is 1, the waits add up by the number of files.
4. Check the result. If the run is `SUCCEEDED` and `reapply.outcome` in the run output is `COMPLETED`, the file is back on the Access Point and matches the ledger's SHA-256, CRC64NVME, and size (the ledger item is `RESTORE_VERIFIED`). For `COMPLETED_WITH_ERRORS`, read the four conditions in [Restore](#restore). You can read the result file with the commands below. In the two real restores of 2026-12-08, the result file was not written and the result appeared only in the run output; if it is missing, read the run output. These two commands were not run for this README.
   ```bash
   aws s3 cp s3://<ArchiveBucketName>/manifests/trial-002-restore-restore-001-result.json -
   aws s3api list-objects-v2 --bucket <AccessPointAlias> --prefix <key>
   ```
5. The owner, mode, and modification time of the restored file differ from the original. The steps to re-apply them are in [Re-applying attributes](#re-applying-attributes).

All input fields are in [Restore (`restore` state machine)](#restore-restore-state-machine).

Next, go through the rows of the [Pre-production checklist](#pre-production-checklist) whose target is "Archive" or "Both", and then do the [Production run](#production-run).

### Production run

Do the [First test removal](#first-test-removal) and the [First restore](#first-restore) first. Before you allow removal on a production volume, go through the rows of the [Pre-production checklist](#pre-production-checklist) whose target is "Archive" or "Both". For a run that removes originals, pass `"dryRun": false` as a JSON boolean, and put the ARN of the principal that starts the run in `requestedBy`. The string `"false"` is an input error, and nothing is removed.

```bash
aws stepfunctions start-execution --state-machine-arn <ArchiveStateMachineArn> \
  --input "{\"runId\": \"prod-001\", \"olderThanDays\": 365, \"prefix\": \"projects/\", \"maxFiles\": 20, \"storageClass\": \"GLACIER\", \"dryRun\": false, \"requestedBy\": \"$(aws sts get-caller-identity --query Arn --output text)\"}"
```

A principal other than the one that started the run approves ([Approving and rejecting](#approving-and-rejecting)). If the run is `SUCCEEDED` and the `outcome` in the result file is `COMPLETED`, the ledger item is `DELETED` and the original file is gone from the Access Point. The commands to check are the same as in step 4 of the [First test removal](#first-test-removal) (change the `runId`). For `COMPLETED_WITH_ERRORS`, go to [Responding to failures](#responding-to-failures).

## First ingest run

Ingest copies objects from an S3 bucket to an FSx for ONTAP volume as files through the Access Point. It removes nothing. Unlike the archive process, the ingest input has no `dryRun` (the input check is `validate_ingest_input` in `shared/archive_verify/ingest.py`). Instead, the default `requireApproval=true` is the safety measure for the first run. The run writes the list of objects to ingest to `manifests/<runId>.json`, waits for approval, and copies nothing before the approval. If you reject the approval, the run ends with nothing copied. The whole process is described in [Ingest](#ingest) under "Processing flow".

### Prerequisites for ingest

- The tools, the permissions to deploy, and the Access Point conditions are the same as for archive ([What you need](#what-you-need)).
- One source bucket. It is a general purpose bucket in the same Region as the Access Point, and it is not the archive bucket. The stack does not create it. If the bucket is encrypted with SSE-KMS, add `kms:Decrypt` on that key to both `IngestFunctionRole` and `IngestStateMachineRole` after deployment. Without it, every file fails ([Results of the additional checks](#results-of-the-additional-checks)).
- The destination. The file system user of the Access Point can write to the destination directory. On an NTFS-style volume, first add this user (or its group) to the ACL of the destination's parent directory ([Applying permissions and auditing to ingested files](#applying-permissions-and-auditing-to-ingested-files)).
- Objects to try. Choose a few objects in a class that needs no restore, such as S3 Standard. A retrieval request is made only for objects in S3 Glacier Flexible Retrieval and S3 Glacier Deep Archive, and it adds a wait and a retrieval charge ([Ingest](#ingest)).
- Who starts and who approves. `RequireSeparateApprover` defaults to `true`, and an approval by the same principal that started the run becomes `APPROVAL_REFUSED`. If one person tries it alone, set `RequireSeparateApprover=false` on the trial stack only (it is for testing; keep `true` in production).

### Steps for the first ingest run

1. Put in the source bucket name, and deploy. The values you must set are the same 4 as for archive (`AccessPointAlias`, `AccessPointArn`, `ArchiveBucketName`, and `NotificationEmail`) and, for ingest, `IngestSourceBucketName`. Ingest also uses the `ArchiveBucketName` bucket: it writes the list of objects and the result file under `manifests/`. In `samconfig.toml`, change the line `"IngestSourceBucketName=\"\""` to `"IngestSourceBucketName=<source bucket name>"`.
   - If you have not created the stack yet: do steps 1 to 4 of the [steps of the first dry run](#steps).
   - If you already deployed the stack for archive: confirm that no ingest run is in progress, and run `sam build && sam deploy`. In the change set, check that no bucket, ledger table, or KMS key is replaced ([Parameters that you do not change after deployment](#parameters-that-you-do-not-change-after-deployment)).

   After deployment, note `IngestStateMachineArn` in the stack outputs.

   ```bash
   aws cloudformation describe-stacks --stack-name <stack> --query 'Stacks[0].Outputs' > outputs.json
   ```

2. If you attached a policy to the Access Point, create it again so that it includes the ingest roles, and attach it ([Access Point policy to attach after deployment](#access-point-policy-to-attach-after-deployment)). Whether ingest works without a policy cannot be read from the records in this README.

3. Start the ingest. You choose the `runId`, and a `runId` that was already used is an input error. Set `maxFiles` to 5 (the default is 100). `prefix` is a key prefix in the source bucket, and `targetPrefix` is the destination on the Access Point. The key at the destination is `<targetPrefix><original key>`. `requestedBy` is required when `RequireSeparateApprover=true` (you can omit it when it is `false`).

   ```bash
   aws stepfunctions start-execution --state-machine-arn <IngestStateMachineArn> \
     --input '{"runId": "ingest-trial-001", "sourceBucket": "<IngestSourceBucketName>", "prefix": "<folder that holds the objects to try>/", "targetPrefix": "ingest-trial/", "maxFiles": 5, "requestedBy": "<ARN of the principal that starts the run>"}'
   ```

4. Approve. The subject of the approval request email is `Approval needed: ingest run ingest-trial-001`. Before you approve, you can read the list of objects to ingest (`manifests/ingest-trial-001.json`) in the archive bucket. Approving and rejecting work the same way as for archive ([Approval commands](#approval-commands); the token is at `/<stack>/approvals/ingest-trial-001`). If you only want to see the list and copy nothing, reject.

5. Check the result. The run succeeded if the execution is `SUCCEEDED` and `outcome` in the result file is `COMPLETED`. Every file is then `INGEST_VERIFIED` (the copy was read back and passed the integrity check) or `EXISTS` (the same key was already on the Access Point, and it was not overwritten).

   ```bash
   aws s3 cp s3://<ArchiveBucketName>/manifests/ingest-trial-001-result.json -
   aws s3api list-objects-v2 --bucket <AccessPointAlias> --prefix ingest-trial/
   ```

   | `outcome` | Meaning |
   |---|---|
   | `COMPLETED` | Every file is `INGEST_VERIFIED` or `EXISTS`. |
   | `COMPLETED_WITH_ERRORS` | Some items were not copied or did not match: `INGEST_MISMATCH`, `FAILED`, an expired approval, and so on. A file with `INGEST_MISMATCH` stays on the Access Point. Read the status and the reason of the ledger items. |
   | `REJECTED_OR_TIMED_OUT` | The approval was rejected or timed out. Nothing was copied. |

   I did not run the second command (`list-objects-v2`) for this README.

### Cleaning up after the first ingest run

The ingested files stay on the volume. This code removes nothing in ingest. If you do not need them, remove them with your usual file operations. The list, the result, and the ledger items (`direction: INGEST`) stay in the archive bucket and the ledger. Decide how long to keep them in the "Retention decision" row of the [Pre-production checklist](#pre-production-checklist).

### Production ingest run

After the first ingest run passes, go through the rows of the [pre-production checklist](#pre-production-checklist) whose target is "Ingest" or "Both" before you ingest into a production volume. The input has the same form as in the first run (step 3), with a new `runId`. These points change from the first run:

- Separate the person who starts the run from the person who approves it. Keep `RequireSeparateApprover` at `true` (the default).
- Set the permissions (the ACL on an NTFS-style volume, the owner on a UNIX-style volume) and the audit settings on the destination's parent directory first ([Applying permissions and auditing to ingested files](#applying-permissions-and-auditing-to-ingested-files)). If the ACL of the parent directory does not include the Access Point user, the ingest ends with `AccessDenied` and creates nothing.
- When you ingest S3 Glacier Flexible Retrieval or S3 Glacier Deep Archive objects, set `ApprovalValidityHours` (default 24) longer than the retrieval wait. If the wait is long, the approval expires and this code does not copy the file (`NOT_APPROVED`, reason `APPROVAL_EXPIRED`). How to choose the value is in [Evidence and warnings for the choices](#evidence-and-warnings-for-the-choices).
- Change `maxFiles` from 5 in the first run to the number of files that you want to ingest (the default is 100).

## Trouble in the first run

These are the problems that came up in the first dry run and the first ingest run (for the removal test, see [First test removal](#first-test-removal)). Some depend on the environment (the first 5 items below), some are specific to ingest (2 items), and one applies to both archive removal and ingest (the last item). Failures that are not here are in [Responding to failures](#responding-to-failures).

### Installing Python and `boto3`

`tools/verify_approval_chain.py` imports `boto3`, so install it in the Python that runs the tool with `python3 -m pip install boto3`. On macOS with Homebrew's Python, `pip install` is refused under PEP 668 (the rule that marks the system Python as externally managed). In that case, create a virtual environment (`python3 -m venv .venv && .venv/bin/python -m pip install boto3`) and run `.venv/bin/python tools/verify_approval_chain.py ...` (checked on 2026-12-08 with Homebrew Python 3.15: without `boto3`, the tool fails with `ModuleNotFoundError: No module named 'boto3'`). `tools/render_access_point_policy.py` imports only the standard library modules `argparse`, `json`, and `sys`.

### Python version and `sam build`

The Lambda runtime is `python3.13` (`Globals` in `template.yaml`). I did not check which local Python versions work with `sam build`. If you have no Python 3.13, run `sam build --use-container` to build in a container (this needs Docker; [Building applications with sam build](https://docs.aws.amazon.com/serverless-application-model/latest/developerguide/using-sam-cli-build.html), checked 2026-12-08).

### A stack that ended in `ROLLBACK_COMPLETE`

Read the reason for the failure with `aws cloudformation describe-stack-events --stack-name <stack>`, delete the stack, fix the cause, and run the steps again.

### An expired SSO token during `sam deploy`

When you run `sam deploy` with an IAM Identity Center (SSO) profile, it can end with `Error when retrieving token from sso: Token has expired and refresh failed` (SAM CLI 1.169.0, once; `aws sts get-caller-identity` succeeded at the same time). It passed after I exported short-term credentials to environment variables and ran it again.

```bash
eval "$(aws configure export-credentials --format env)"
sam deploy
```

### Running again without reusing an earlier test's settings

The `cp` in step 1 of the first dry run overwrites an existing `samconfig.toml`. If the code directory already holds a `samconfig.toml` and a `.aws-sam/` from an earlier test and you do not want to reuse them, point to other locations with `sam build --build-dir <directory> --cache-dir <directory>` and `sam deploy --config-file <file>`. This passed once on 2026-12-09 without editing any file in the repository. I did not check which template path `sam deploy` needs after you change the `sam build` output directory.

### Ingest ends with `AccessDenied` and creates nothing

On an NTFS-style volume, if the ACL of the destination's parent directory lacks the Access Point user (and its group), `CopyObject` is denied with `AccessDenied`, and no file or directory is created (denied 6/6 on a workgroup SVM and 7/7 on an AD-joined SVM). Read the parent ACL with `icacls` or the ONTAP REST API, add an ACE with the Modify permission, and ingest again ([Applying permissions and auditing to ingested files](#applying-permissions-and-auditing-to-ingested-files), [Responding to failures](#responding-to-failures)).

### Ingesting from an SSE-KMS bucket fails for every file

Add `kms:Decrypt` on that key to both `IngestFunctionRole` and `IngestStateMachineRole` ([Prerequisites for ingest](#prerequisites-for-ingest)).

### Your own approval ends with `APPROVAL_REFUSED`

`RequireSeparateApprover` defaults to `true`, and an approval by the same principal that started the run is refused. This also applies to an archive removal run (`dryRun=false`); a dry run does not perform this check. If one person tries it alone, set `RequireSeparateApprover=false` on the trial stack only (it is for testing; keep `true` in production).
## Choosing parameter values

`template.yaml` has 37 parameters. Decide them in this order:

1. Decide the 4 parameters that you must set (category "Required"; group 1). The template gives them no default.
2. Choose the features that you will use (see "Parameters by feature" below). For features that you will not use, leave their parameters at the default (empty).
3. Check whether the defaults are acceptable (the 17 parameters in category "Default OK"; see "When not to keep the default").

| Category | Count | Meaning |
|---|---|---|
| Required | 4 | No default value. You must enter a value from your own environment. |
| Default OK | 17 | You can deploy with the default and it works. The "How to choose" column lists the conditions for changing it. |
| Conditional | 16 | Decide only when you use that feature. If you do not use it, leave it empty (or at its default). |

Write the values in `parameter_overrides` in `samconfig.toml` (see [Writing `samconfig.toml`](#writing-samconfigtoml)). The type, default, and constraints of each parameter are defined in `Parameters` in `template.yaml`. The tables in this README list the same parameters in the order in which you decide them.

How to look up and how to choose each parameter are in the tables of groups 1 to 10 under "Tables by group". When you deploy in the CloudFormation console, the console shows the same groups with the same numbers and order (the group names are in English). The AWS CLI and `sam deploy` do not show groups, so these tables serve that purpose (`AWS::CloudFormation::Interface` is a key that only the console uses; [AWS documentation](https://docs.aws.amazon.com/AWSCloudFormation/latest/UserGuide/aws-cloudformation-interface.html), checked 2026-12-08).

### Parameters by feature

| What you want to do | Parameters to decide | If you do not use it |
|---|---|---|
| Select by last access time (`selection=ATIME`), and record the owner, group, mode, and modification time in the ledger. | `VpcId` and `SubnetIds` in group 8, and `OntapSecretArn`, `OntapManagementIp`, and `VolumeUuid` in group 9 (decide these 3 together). If needed, also `OntapVerifySsl` and `OntapPathPrefix`. | Leave all of them empty. This code selects by modification time (`MTIME`) and records no attributes. |
| Process files larger than `LargeFileThresholdBytes` (default 5 GiB). | `FargateImageUri` in group 10, and `VpcId` and `SubnetIds` in group 8. If needed, also `FargateAssignPublicIp`, `FargateCpu`, `FargateMemory`, and `FargateTimeoutSeconds`. | Leave `FargateImageUri` empty. This code leaves out files above the threshold and counts them in `skipped` in the result. |
| Ingest from an S3 bucket to the volume. | `IngestSourceBucketName` in group 7. | Leave it empty. The stack does not create the ingest state machine. |
| Keep two copies. | `SecondCopyBucketName` in group 2. | Leave it empty. After the deletion, the objects in the archive bucket are the only copy. |
| Encrypt the archive bucket with KMS. | `ArchiveBucketKmsKeyArn` in group 2. | Leave it empty. The bucket uses SSE-S3. |
| Let a principal other than the `delete` function verify the signed approval records. | `AuditPrincipalArn` in group 4 (when `ApprovalSigning=true`). | Leave it empty. |

### Tables by group

In the "How to look it up" column, you find a console path or an `aws` or ONTAP command. "Who decides" gives roles. In your organization, one person may hold several of them.

#### Group 1: the 4 required parameters (Access Point and notification target)

| Name | Category | Type and default | Constraint | How to look it up | How to choose | Who decides, and what to decide together |
|---|---|---|---|---|---|---|
| `AccessPointAlias` | Required | String, none | AllowedPattern: `^[a-z0-9-]+-ext-s3alias$` | Console: in the FSx for ONTAP console, open **Volumes**, open the ONTAP volume, choose **S3**, and open the Access Point ([Viewing access point details](https://docs.aws.amazon.com/fsx/latest/ONTAPGuide/access-points-details.html), viewed 2026-12-08). CLI: `aws fsx describe-s3-access-point-attachments --query "S3AccessPointAttachments[].{Name:Name,State:Lifecycle,Alias:S3AccessPoint.Alias,Arn:S3AccessPoint.ResourceARN,Volume:OntapConfiguration.VolumeId}"` | You do not choose this value. Paste the alias of the Access Point that is attached to the source volume (`<name>-<random>-ext-s3alias`), all the way to the end. The Access Point must meet 3 conditions. Its `State` is `AVAILABLE`. Its network origin is `Internet`. Its file system user can read and delete the target files, and that user is fixed when you create the Access Point. When you ingest into an Access Point that has a WINDOWS user, add this user (or its group) to the ACL of the destination parent directory ([Applying permissions and auditing to ingested files](#applying-permissions-and-auditing-to-ingested-files)). The command and the evidence are under `AccessPointAlias` in "Evidence and warnings for the choices". | Storage administrator. Decide with `AccessPointArn` (the same Access Point, written another way) and `ArchiveBucketName` (in the same Region). |
| `AccessPointArn` | Required | String, none | AllowedPattern: `^arn:aws[a-z-]*:s3:[a-z0-9-]+:[0-9]{12}:accesspoint/[a-z0-9-]+$` | The `Arn` (`S3AccessPoint.ResourceARN`) from the command in the `AccessPointAlias` row. | The ARN of the same Access Point (`arn:aws:s3:<Region>:<12 digits>:accesspoint/<name>`). IAM needs both forms. If you pass only the alias, the deployment succeeds and the run is denied later. | Storage administrator. Decide with `AccessPointAlias`. |
| `ArchiveBucketName` | Required | String, none | AllowedPattern: `^[a-z0-9][a-z0-9.-]{1,61}[a-z0-9]$` | You do not look this up. It is a new name that you choose. Check that it is unused with `aws s3api head-bucket --bucket <name>`. A 404 means that nobody uses the name. A 403 means that a bucket with that name exists and you have no permission on it. Naming rules: [General purpose bucket naming rules](https://docs.aws.amazon.com/AmazonS3/latest/userguide/bucketnamingrules.html) (viewed 2026-12-08). | The name of the new bucket that the stack creates. The deployment fails if you use the name of an existing bucket. The name must be unique across all accounts and Regions in the same partition. Use 3 to 63 lowercase letters, digits, periods, and hyphens. Names that end in `-s3alias` are reserved for Access Point aliases. The bucket is created in the same Region as the Access Point. Deleting the stack does not delete the bucket (`DeletionPolicy: Retain`), so decide on a name that follows your naming rules and on how long you will keep the bucket. | Infrastructure administrator. Decide with `AccessPointArn`, `ArchivePrefix`, `SecondCopyBucketName`, and `IngestSourceBucketName`. |
| `NotificationEmail` | Required | String, none | AllowedPattern: `^[^@\s]+@[^@\s]+\.[^@\s]+$`; MaxLength 254 | You do not look this up. Use an address (a distribution list) that every approver can receive. | The address that receives approval requests and run results. An SNS email subscription is not active until the recipient chooses the confirmation link, and SNS deletes a subscription that nobody confirms within 48 hours ([Amazon SNS email subscription setup](https://docs.aws.amazon.com/sns/latest/dg/sns-email-notifications.html), viewed 2026-12-08). The stack creates one subscription. To notify several people, add subscriptions after you deploy. If you use one person's address, nobody notices the approval request when that person is away. | The approvers' organization. Decide with `ApprovalTimeoutHours` and `ApprovalAlarmHours`. |

#### Group 2: the archive bucket and the second copy

| Name | Category | Type and default | Constraint | How to look it up | How to choose | Who decides, and what to decide together |
|---|---|---|---|---|---|---|
| `ArchivePrefix` | Default OK | String, `data/` | AllowedPattern: `^([A-Za-z0-9_-][A-Za-z0-9._-]*/)+$` | You do not look this up. | The location inside the bucket. Use one or more path segments that end in `/` (for example `data/` or `archive/2026/`). Do not leave it empty. IAM allows reads on `<ArchivePrefix>*`, so an empty value extends the permission to the whole bucket, including the manifests. Without the final `/`, `data` also matches `database/`. The stored key is `<ArchivePrefix><runId>/<original key>`. | Infrastructure administrator. Decide with `ArchiveBucketName`. |
| `EnableArchiveVersioning` | Default OK | String, `false` | AllowedValues: true, false | You do not look this up. | With `false`, writing to a key that already exists replaces the earlier object, and in a storage class with a minimum storage duration this can incur an early-deletion charge. The key contains `runId`, so a normal run does not overwrite a key. Set `true` if you want to keep versions so that you can recover from an accidental overwrite. Storage grows, and a principal with permission can also delete versions, so this is not a substitute for Object Lock. With `false`, the template sets versioning to `Suspended`, not to "never enabled" (`aws s3api get-bucket-versioning` returns `Suspended`). In that state, `DeleteObject` adds a delete marker with version ID `null`, and the key can no longer be read. Unlike the delete marker with `true`, no earlier version remains (2026-12-08, once: I confirmed the `Suspended` response, and that only a `null` delete marker was visible in the listing after the deletion. I did not try an overwrite). To keep versions, use `true`. | Security owner and infrastructure administrator. Decide with `ArchiveBucketKmsKeyArn`. |
| `ArchiveBucketKmsKeyArn` | Conditional | String, empty (SSE-S3) | AllowedPattern: `^$\|^arn:aws[a-z-]*:kms:[a-z0-9-]+:[0-9]{12}:key/(mrk-[0-9a-f]{32}\|[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})$` | `aws kms describe-key --key-id alias/<alias> --query KeyMetadata.Arn --output text` ([KeyMetadata](https://docs.aws.amazon.com/kms/latest/APIReference/API_KeyMetadata.html), viewed 2026-12-08). Use a key in the same Region as the bucket. | Empty means SSE-S3. A value means SSE-KMS. Set it if you want to audit key use, if you want to make the data unreadable by disabling the key, or if your organization's policy requires KMS. Pass the key ARN (`key/<ID>`), not an alias, because the IAM statements refer to the key by its ARN. A key costs a monthly fee, and KMS requests are charged. Check the unit prices for your Region and date on [AWS KMS pricing](https://aws.amazon.com/kms/pricing/). | Security owner. Decide with `EnableArchiveVersioning` and `IngestSourceBucketName` (the KMS key of the ingest source bucket is a different key). |
| `SecondCopyBucketName` | Conditional | String, empty (no second copy) | AllowedPattern: `^$\|^[a-z0-9][a-z0-9.-]{1,61}[a-z0-9]$` | `aws s3api list-buckets --query "Buckets[].Name"`. For the Region, `aws s3api get-bucket-location --bucket <name>`. | Empty means that after a deletion the only copy is in the archive bucket (the approval notification says so). With a value, this code also copies to that existing bucket in the same Region and runs the same verification. A bucket in another Region does not work (a direct copy from an Access Point to a bucket in another Region returned `AccessDenied`; see "Constraints and unverified items"). Set it only when you must keep two copies against failure or accidental deletion. Create the bucket beforehand. The stack does not create it. | Data owner and security owner. Decide with `ArchiveBucketName` (the two must differ). |

#### Group 3: conditions for selecting files

| Name | Category | Type and default | Constraint | How to look it up | How to choose | Who decides, and what to decide together |
|---|---|---|---|---|---|---|
| `MinFileSizeBytes` | Default OK | Number, `131072` (128 KiB) | 0 or more | You do not look this up. To see whether the volume has small files, run a command such as `find <mount point> -type f -size -128k -print -quit` on a host that mounts the volume. | This code does not select files smaller than this. S3 Standard-IA, S3 One Zone-IA, and S3 Glacier Instant Retrieval bill each object as at least 128 KB. S3 Glacier Flexible Retrieval and S3 Glacier Deep Archive add 40 KB of metadata to each object ([Comparing the Amazon S3 storage classes](https://docs.aws.amazon.com/AmazonS3/latest/userguide/storage-class-intro.html#sc-compare)). On a volume with many small files, the file count × 40 KB can exceed the data itself. In a single run, you can lower it with the start input `minSizeBytes`. | Data owner. Decide with `storageClass` (start input). |
| `ExcludePatterns` | Default OK | CommaDelimitedList, 16 patterns for VM disk images, database data and logs, and tabular-data metadata (the full list is in `template.yaml`) | None | On a host that mounts the volume, find which file types the volume holds, by extension (for example `find <mount point> -type f -name '*.parquet' -print -quit`). Ask the application owners which applications keep which directories open. | The default is a starting point, not a complete list. Add the types of files that stay open for writing and the types that are meaningful only together with other files (for example `*.parquet`), to match your environment. **A value that you write in the stack parameter replaces the default list. It does not add to it.** Set it empty only when the volume holds none of these file types. How to add patterns is under `ExcludePatterns` in "Evidence and warnings for the choices". | Data owner and application owners. Decide with `ExcludePrefixes`. |
| `ExcludePrefixes` | Default OK | CommaDelimitedList, empty | None | List the folders that you must not touch, such as folders under a legal hold, an audit, or a dispute. Ask the data owner and your legal team. | List the prefixes of the folders that you must not touch (for example `legal-hold/`), separated by commas. The stack value always applies. The start input can only add to it and cannot remove entries. Whether data is under a legal hold is your legal team's decision. This code does not replace that decision. If any data is under a hold, do not leave this empty. | Data owner. Decide with `ExcludePatterns`. |
| `LargeFileThresholdBytes` | Default OK | Number, `5368709120` (5 GiB) | 1048576 to 5368709120 | You do not look this up. To estimate the Lambda read speed, run one `dryRun=true` run with a small `maxFiles`, and read the duration of the `record` function. | Fargate processes files larger than this. If `FargateImageUri` is empty, this code leaves these files out and counts them in `skipped`. The default is the limit of a single `CopyObject`. Lambda stops after 15 minutes, so lower the value if the read speed of one stream × 900 seconds is smaller than it (one measurement read 5.3 GB in 69.8 seconds, about 76 MB/s). The range is 1 MiB to 5 GiB. | Infrastructure administrator. Decide with `FargateImageUri`, `FargateCpu`, and `FargateMemory`. |

#### Group 4: approval and separation of duties

| Name | Category | Type and default | Constraint | How to look it up | How to choose | Who decides, and what to decide together |
|---|---|---|---|---|---|---|
| `RequireSeparateApprover` | Default OK | String, `true` | AllowedValues: true, false | You do not look this up. | With `true`, a run that deletes needs the ARN of the starting principal (`requestedBy`), and this code rejects an approval from the same principal. Keep `true` in production. `false` is for testing and lets the starter approve their own run. The caller reports the value, so confirm the real principal in CloudTrail. Separation of duties exists only when the starting role and the approving role are different IAM roles. | Security owner. Decide with `ApprovalSigning` and `requestedBy` (start input). |
| `ApprovalSigning` | Default OK | String, `true` | AllowedValues: true, false | You do not look this up. | With `true`, this code signs each approval with a KMS asymmetric key and verifies the signature before a deletion. This detects a rewrite of the ledger or the manifest before the deletion. The cost is one key plus `Sign` and `Verify` requests (check the unit prices on [AWS KMS pricing](https://aws.amazon.com/kms/pricing/)). With `false`, the stack creates no key and this code detects no tampering with approval records. Your organization decides whether to use `false` in production. The signing key remains after you delete the stack, and its monthly charge continues ([Signing key storage](#signing-key-storage)). If you switch `true` to `false` and back to `true`, the stack creates a new signing key, and this code refused every ingest that you approved before the switch with `APPROVAL_SIGNATURE_INVALID` (2026-12-08, all 10 files of 2 runs). Switch only when no run waits for approval. Approve again any approved ingest or deletion that has not run yet ([Signing key storage](#signing-key-storage)). | Security owner. Decide with `AuditPrincipalArn` and `RequireSeparateApprover`. |
| `AuditPrincipalArn` | Conditional | String, empty (only the role of the `delete` function can verify) | AllowedPattern: `^$\|^arn:aws[a-z-]*:iam::[0-9]{12}:(role\|user)/[A-Za-z0-9+=,.@_/-]+$` | `aws iam get-role --role-name <name> --query Role.Arn --output text` | The ARN of the IAM role (or user) that runs `tools/verify_approval_chain.py` for audits. The role is allowed `kms:Verify` and `kms:GetPublicKey` only, and has no `kms:Sign`. Do not pass the ARN of an assumed-role session. The key policy names this ARN, so create the role before the deployment ([Example roles for the approver and the starter](#example-roles-for-the-approver-and-the-starter)). When `ApprovalSigning=false`, this code ignores this value. | Audit owner. Decide with `ApprovalSigning`. |
| `ApprovalTimeoutHours` | Default OK | Number, `72` | 1 to 720 | Ask the approvers by when they can respond. | The range is 1 to 720. When the wait for approval exceeds this time, the execution ends with `States.Timeout` and nothing is deleted (confirmed with a 1-hour setting). Use a longer time if your operation spans long holidays, and a shorter time if you decide on the same day. | The approvers' organization. Decide with `ApprovalAlarmHours` (set it smaller than this) and `NotificationEmail`. |
| `ApprovalValidityHours` | Default OK | Number, `24` | 1 to 720 | Estimate the time that the deletion needs after approval from the file count and `MapConcurrency`. For 1,000 files of 256 KiB, the whole run took 69 minutes 10 seconds with `MapConcurrency=1` and 7 minutes 7 seconds with 10. The times include the wait for approval, and each is one run. | The range is 1 to 720. This is how long after an approval this code may still delete. If it is short, the approval expires before the deletion finishes, the remaining items return to `VERIFIED`, and they need a new approval. If it is long, approved items stay valid for longer when you stop a run after approval. For ingest, the wait for the S3 Glacier retrieval also counts against this time. The default of 24 is too short for `Bulk` retrievals from S3 Glacier Deep Archive. When I ingested 5 files from S3 Glacier Flexible Retrieval with `Standard` and `MapConcurrency=5`, the retrievals finished in 3 hours 1 minute to 3 hours 11 minutes, and the whole execution took 3 hours 30 minutes 26 seconds. With `ApprovalValidityHours=1`, 5 of 5 files ended as `APPROVAL_EXPIRED`. With 24, 5 of 5 ended as `INGEST_VERIFIED` (2026-12-09, once each). With S3 Glacier Deep Archive `Bulk`, `ApprovalValidityHours=72` and `MapConcurrency=5`, the run took 36 hours 31 minutes 36 seconds and ended with 5/5 `INGEST_VERIFIED`. A serial run of 5 files with S3 Glacier Flexible Retrieval `Standard` took 17 hours 31 minutes 14 seconds with `MapConcurrency=1` and 24 (2026-12-10, one run each; [Results of the additional checks](#results-of-the-additional-checks)). If you ingest with `Standard` or slower tiers, set this value longer than the retrieval time plus the `RestorePollMinutes` delay. AWS documents typical retrieval times, so add headroom beyond them. The basis is one observation per setting in one environment, not a general rule ([Ingest](#ingest)). The evidence is under `ApprovalValidityHours` in "Evidence and warnings for the choices". | Security owner and operations owner. Decide with `MapConcurrency` and `ApprovalTimeoutHours`. |
| `ApprovalAlarmHours` | Default OK | Number, `24` | 1 to 720 | You do not look this up. | The range is 1 to 720. When an approval request waits longer than this, `ApprovalPendingAlarm` goes off. Set it smaller than `ApprovalTimeoutHours` (if it is larger, the run times out before the alarm). The metric is measured every 15 minutes, so a value under 1 hour still reacts only in steps of 15 minutes. | Operations owner. Decide with `ApprovalTimeoutHours` and `NotificationEmail`. |

#### Group 5: concurrency and restore wait

| Name | Category | Type and default | Constraint | How to look it up | How to choose | Who decides, and what to decide together |
|---|---|---|---|---|---|---|
| `MapConcurrency` | Default OK | Number, `1` | 1 to 1000 | During a run, watch the CloudWatch file system metrics `DataReadBytes` and `NetworkThroughputUtilization`, and the latency that your business clients see. | The number of files that this code processes at the same time. It applies to both archive and restore. This code reads each file twice, and the same volume also serves your production reads and writes, so the default is 1. Measure the effect on your workload before you raise it. The measurements and the behavior at the Lambda concurrency limit are under `MapConcurrency` in "Evidence and warnings for the choices" and in [Choosing the concurrency](#choosing-the-concurrency). When an ingest uses S3 Glacier `Standard` or slower retrievals, the value 1 waits for one file's retrieval at a time (a serial run of 5 files took 17 hours 31 minutes 14 seconds; see [Ingest](#ingest)). A higher value sends the retrieval requests together: with `MapConcurrency=5`, five requests went out within 2 seconds and finished in 3 hours 1 minute to 3 hours 11 minutes (2026-12-09, once on each of two stacks). The `ApprovalValidityHours` row explains the link to the approval validity. | Operations owner and storage administrator. Decide with `ApprovalValidityHours` and `RestorePollMinutes`. |
| `RestorePollMinutes` | Default OK | Number, `30` | 1 to 720 | AWS documents these as typical times, not as guarantees or maximums. S3 Glacier Flexible Retrieval: `Expedited` 1 to 5 minutes, `Standard` 3 to 5 hours, `Bulk` 5 to 12 hours. S3 Glacier Deep Archive: `Standard` within 12 hours, `Bulk` within 48 hours ([Understanding archive retrieval options](https://docs.aws.amazon.com/AmazonS3/latest/userguide/restoring-objects-retrieval-options.html), viewed 2026-12-12). | The range is 1 to 720. This is the interval at which this code checks whether a retrieval has finished. A short interval adds state transitions. A long interval delays your notice that the retrieval finished. Use a short interval for `Expedited`, which finishes in minutes. Use the default or longer for `Standard`, `Bulk`, and S3 Glacier Deep Archive, which take hours. A value that is too short for `RestoreMaxWaitHours` is rejected when the stack is created or updated (the `Rules` `RestorePollMinutes1FitsRestoreMaxWaitHours` to `RestorePollMinutes7FitsRestoreMaxWaitHours` in the template. I have not yet checked the evaluation in CloudFormation itself). The rejected pairs are as follows. With `1` minute, a `RestoreMaxWaitHours` of 24 or more. With `2` minutes, 48 or more. With `3`, 72 or more. With `4`, 96 or more. With `5`, 120 or more. With `6`, 143 or more. With `7`, 167 or more. From `8` minutes, the template accepts values up to 168 hours. When you use a short interval for `Expedited`, also lower `RestoreMaxWaitHours` (for example, `RestorePollMinutes=1` and `RestoreMaxWaitHours=6`). On a stack of a version without the `Rules`, the update succeeds, and the first restore (the `select` step of `restore`) fails with `InvalidConfiguration`. On 2026-12-08, I checked this once with `RestorePollMinutes=1` and `RestoreMaxWaitHours=72`, and the execution failed 1 second after it started (`RestorePollMinutes=1 is too short for RestoreMaxWaitHours=72: the wait would add up to 60480 events`). The rejection at run time (the `select` step of `restore` and `ingest`) remains in addition to the `Rules` ([Smallest value that fits the history limit](#restore-polling-interval)). The measured waits are under `RestorePollMinutes` in "Evidence and warnings for the choices". | Operations owner. Decide with `RestoreMaxWaitHours` and `tier` (restore input). |
| `RestoreMaxWaitHours` | Default OK | Number, `72` | 1 to 168 | Check the retrieval time for your storage class and `tier` in [Understanding archive retrieval options](https://docs.aws.amazon.com/AmazonS3/latest/userguide/restoring-objects-retrieval-options.html) (viewed 2026-12-12). | The range is 1 to 168. This is the maximum wait. This code reports an item that exceeds it as `RESTORE_TIMEOUT`. AWS documents S3 Glacier Deep Archive `Standard` as typically within 12 hours and `Bulk` as typically within 48 hours. The default of 72 hours is that 48 hours plus a margin. If you do not use Deep Archive `Bulk`, you can lower it. | Operations owner. Decide with `RestorePollMinutes` and `storageClass` (start input). |

#### Group 6: logs and data classification

| Name | Category | Type and default | Constraint | How to look it up | How to choose | Who decides, and what to decide together |
|---|---|---|---|---|---|---|
| `DataClassification` | Default OK | String, `RESTRICTED` | AllowedValues: INTERNAL, RESTRICTED, HIGHLY_RESTRICTED, CUI, CONFIDENTIAL | Check the classification of the source data in your organization's data classification table. | The classification label that this code writes into manifests, results, and approval records. The ledger and manifests contain file paths, and paths can contain personal names or case identifiers, so the default is `RESTRICTED`. If the source data has a different classification, match it. The values are `INTERNAL`, `RESTRICTED`, and `HIGHLY_RESTRICTED` (for enterprises), and `CUI` and `CONFIDENTIAL` (for the public sector). The definitions are in `shared/data_classification.py`. You decide the classification. | Data owner. Decide with `ArchiveBucketKmsKeyArn`. |
| `LogRetentionInDays` | Default OK | Number, `90` | AllowedValues: 1, 3, 5, 7, 14, 30, 60, 90, 120, 150, 180, 365, 400, 545, 731, 1096, 1827, 2192, 2557, 2922, 3288, 3653 | Check your organization's log retention policy. | The retention in days for every log group that the stack creates. You can specify only the values that CloudWatch Logs accepts (1, 3, 5, 7, 14, 30, 60, 90, 120, 150, 180, 365, 400, 545, 731, 1096, 1827, 2192, 2557, 2922, 3288, 3653; [PutRetentionPolicy](https://docs.aws.amazon.com/AmazonCloudWatchLogs/latest/APIReference/API_PutRetentionPolicy.html), viewed 2026-12-08). | Operations owner. Decide with `StateMachineLogLevel`. |
| `StateMachineLogLevel` | Default OK | String, `ERROR` | AllowedValues: ALL, ERROR, FATAL, OFF | You do not look this up. | Choose from `ERROR` (failures only), `ALL` (everything), `FATAL`, and `OFF`. At no level do the logs contain the execution data (file keys). Use `ALL` only while you investigate, and weigh the log volume against `LogRetentionInDays`. | Operations owner. Decide with `LogRetentionInDays`. |

#### Group 7: the ingest process (optional)

| Name | Category | Type and default | Constraint | How to look it up | How to choose | Who decides, and what to decide together |
|---|---|---|---|---|---|---|
| `IngestSourceBucketName` | Conditional | String, empty (no ingest) | AllowedPattern: `^$\|^[a-z0-9][a-z0-9.-]{1,61}[a-z0-9]$` | `aws s3api list-buckets --query "Buckets[].Name"`. For the Region, `aws s3api get-bucket-location --bucket <name>`. For encryption, `aws s3api get-bucket-encryption --bucket <name>`. | Empty means that the stack does not create the ingest state machine. With a value, this code allows only reads and restore requests on that one bucket. `CopyObject` to an Access Point works only within the same Region, so the source bucket must be in that Region ([Access point compatibility](https://docs.aws.amazon.com/fsx/latest/ONTAPGuide/access-points-for-fsxn-object-api-support.html), viewed 2026-12-08). Do not specify the archive bucket (the state machine rejects it). For an SSE-KMS bucket, add `kms:Decrypt` on that key to both `IngestFunctionRole` and `IngestStateMachineRole` after deployment. Fixing only one role just moves the failure to the next stage (2026-12-10, [Results of the additional checks](#results-of-the-additional-checks)). After you deploy, regenerate the Access Point policy so that it includes the ingest role. When you ingest into an NTFS-style volume, the owner of each file is the WINDOWS user of the Access Point, and the ACL is inherited from the destination parent. Metadata of the source object, such as `file-owner`, does not change the owner or the ACL. `reapply.sh` is for NFS (I did not measure what it does when you run it on an NTFS volume). The procedure and the measured results are in [Applying permissions and auditing to ingested files](#applying-permissions-and-auditing-to-ingested-files). | Data owner and storage administrator. Decide with `ArchiveBucketName` (they must differ) and the Access Point policy (regenerate it). |

#### Group 8: the network shared by ONTAP REST and Fargate (optional)

| Name | Category | Type and default | Constraint | How to look it up | How to choose | Who decides, and what to decide together |
|---|---|---|---|---|---|---|
| `VpcId` | Conditional | String, empty (no ONTAP REST and no Fargate) | AllowedPattern: `^$\|^vpc-[0-9a-f]{8,}$` | `aws fsx describe-file-systems --file-system-ids <fs-ID> --query "FileSystems[0].VpcId"` | Set it when you use ONTAP REST or Fargate. There is one value, and both features use it. The file system's VPC reaches the ONTAP management endpoint, so specify that VPC. | Infrastructure administrator. Decide with `SubnetIds`, `OntapSecretArn`, and `FargateImageUri`. |
| `SubnetIds` | Conditional | CommaDelimitedList, empty | AllowedPattern: `^$\|^subnet-[0-9a-f]{8,}$` | Read the file system's subnets with `aws fsx describe-file-systems --file-system-ids <fs-ID> --query "FileSystems[0].SubnetIds"`. Read where a subnet routes with `aws ec2 describe-route-tables --filters Name=association.subnet-id,Values=<subnet-ID> --query "RouteTables[].Routes[].[DestinationCidrBlock,GatewayId,NatGatewayId]"`. | Write one or more subnets in `VpcId`, separated by commas. The ONTAP REST function and the Fargate task use the same subnets. The ONTAP REST function needs a route to the management endpoint and a route to Secrets Manager and S3 (a NAT gateway or VPC endpoints). For the Fargate route, see the `FargateAssignPublicIp` row. If you use both, choose a private subnet that has a NAT. The reasons are under `SubnetIds` in "Evidence and warnings for the choices" and in [Network prerequisites](#network-prerequisites). | Infrastructure administrator. Decide with `VpcId` and `FargateAssignPublicIp`. |

#### Group 9: ONTAP REST API (optional; decide 3 parameters together)

| Name | Category | Type and default | Constraint | How to look it up | How to choose | Who decides, and what to decide together |
|---|---|---|---|---|---|---|
| `OntapSecretArn` | Conditional | String, empty | AllowedPattern: `^$\|^arn:aws[a-z-]*:secretsmanager:[a-z0-9-]+:[0-9]{12}:secret:[A-Za-z0-9/_+=.@-]+$` | `aws secretsmanager describe-secret --secret-id <name> --query ARN --output text`. Use the full ARN, including the final `-XXXXXX` ([describe-secret](https://docs.aws.amazon.com/cli/latest/reference/secretsmanager/describe-secret.html), viewed 2026-12-08). | The value is JSON: `{"username": "...", "password": "..."}`. I confirmed this code with `fsxadmin`, the administrator of the whole ONTAP file system. I did not measure whether a read-only REST role is enough. If you store an administrator user, show the approver the reason and the scope. Create one secret per file system, and write the file system in the `FileSystemId` tag. Do not send a value that fails authentication again and again. The reason and the way to pass the password are under `OntapSecretArn` in "Evidence and warnings for the choices". | Storage administrator. Decide with `OntapManagementIp`, `VolumeUuid`, and `VpcId`. |
| `OntapManagementIp` | Conditional | String, empty | AllowedPattern: `^$\|^[A-Za-z0-9]([A-Za-z0-9.-]*[A-Za-z0-9])?$` | Console: the **Administration** tab on the file system's detail page shows the DNS name and IP address of the management endpoint ([Using the NetApp ONTAP CLI](https://docs.aws.amazon.com/fsx/latest/ONTAPGuide/managing-resources-ontap-apps.html), viewed 2026-12-08). CLI: `aws fsx describe-file-systems --file-system-ids <fs-ID> --query "FileSystems[0].OntapConfiguration.Endpoints.Management.[IpAddresses[0],DNSName]"` | The IPv4 address or DNS name of the file system's management endpoint (not the endpoint of the storage virtual machine, SVM). In the security group on the file system's network interfaces, allow TCP 443 from the security group of the ONTAP REST function. The ONTAP REST API uses TCP 443 ([Amazon VPC security groups](https://docs.aws.amazon.com/fsx/latest/ONTAPGuide/limit-access-security-groups.html), viewed 2026-12-08). The ID of the security group that the stack creates is in the output `OntapRestSecurityGroupId`. Work on ONTAP auditing or on reading back ACLs for an Access Point with a WINDOWS user also uses the same management endpoint, but it is separate from the stack's functions ([Applying permissions and auditing to ingested files](#applying-permissions-and-auditing-to-ingested-files)). | Storage administrator. Decide with `OntapSecretArn`, `VolumeUuid`, and `OntapVerifySsl`. |
| `VolumeUuid` | Conditional | String, empty | AllowedPattern: `^$\|^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$` | `aws fsx describe-volumes --volume-ids <fsvol-ID> --query "Volumes[0].OntapConfiguration.UUID" --output text`. The `fsvol-ID` is the `Volume` from the command in the `AccessPointAlias` row. From a host in the VPC, you can also read it with ONTAP REST: `GET /api/storage/volumes?name=<volume name>&fields=uuid` (reference: [NetApp ONTAP REST API Online Reference](https://library.netapp.com/ecmdocs/ECMLP2882307/html/index.html)). | The UUID of the volume that the Access Point is attached to. It is the hexadecimal value in 8-4-4-4-12 form, not the ID that starts with `fsvol-`. If you enter the UUID of another volume, the selection returns nothing, and the cause is hard to find. | Storage administrator. Decide with `AccessPointAlias` and `OntapManagementIp`. |
| `OntapPathPrefix` | Conditional | String, empty | None | You do not look this up. | The path inside the volume that the Access Point root maps to. Empty means the volume root. Every configuration that I confirmed was empty. I did not measure a non-empty value. | Storage administrator. Decide with `VolumeUuid`. |
| `OntapVerifySsl` | Conditional | String, `false` | AllowedValues: true, false | AWS documents that the ONTAP REST API either skips TLS verification or trusts the AWS CA certificate bundle (`https://fsx-aws-certificates.s3.amazonaws.com/bundle-<Region>.pem`) ([Using the ONTAP REST API](https://docs.aws.amazon.com/fsx/latest/ONTAPGuide/managing-resources-ontap-apps.html#netapp-ontap-api), viewed 2026-12-08). | With `false`, the function sends the ONTAP credentials over a connection that does not authenticate the other side (the path is inside your VPC). With `true`, the current deployment stops at the selection step, because the template passes no certificate to the function. Keep `false`, and narrow the outbound rules of `OntapRestSecurityGroup` and the permissions on the secret. Your organization's security decision determines which one you use in production. The evidence is under `OntapVerifySsl` in "Evidence and warnings for the choices". | Security owner. Decide with `OntapManagementIp`. |

#### Group 10: Fargate (optional)

| Name | Category | Type and default | Constraint | How to look it up | How to choose | Who decides, and what to decide together |
|---|---|---|---|---|---|---|
| `FargateImageUri` | Conditional | String, empty (no Fargate) | AllowedPattern: `^$\|^[A-Za-z0-9.-]+(:[0-9]+)?/[A-Za-z0-9._/-]+(:[A-Za-z0-9._-]+(@sha256:[0-9a-f]{64})?\|@sha256:[0-9a-f]{64})$` | For a pushed image: `aws ecr describe-images --repository-name <repository name> --query "imageDetails[].[imageTags,imageDigest]"`. The URI is `<account>.dkr.ecr.<Region>.amazonaws.com/<repository>:<tag>` or `...@sha256:<digest>`. | Empty means that the stack creates no Fargate resources, and this code leaves out files above `LargeFileThresholdBytes`. With a value, Fargate processes those files. Use the form `<repository URI>@sha256:<digest>`, not a tag. Build the image for arm64 ([Fargate image](#fargate-image)). The reason and the way to get the digest are under `FargateImageUri` in "Evidence and warnings for the choices". | Infrastructure administrator. Decide with `VpcId`, `SubnetIds`, `LargeFileThresholdBytes`, `FargateCpu`, and `FargateMemory`. |
| `FargateAssignPublicIp` | Conditional | String, `DISABLED` | AllowedValues: ENABLED, DISABLED | The subnet's routes: `aws ec2 describe-route-tables --filters Name=association.subnet-id,Values=<subnet-ID> --query "RouteTables[].Routes[].[DestinationCidrBlock,GatewayId,NatGatewayId]"`. If the target of `0.0.0.0/0` starts with `igw-`, the subnet is public. If it starts with `nat-`, the subnet routes through NAT. | The task needs a route that lets it pull the image and call S3 and DynamoDB. AWS documents that pulling the image needs a route to the internet or an ECR VPC endpoint ([task networking options for Fargate](https://docs.aws.amazon.com/AmazonECS/latest/developerguide/fargate-task-networking.html), viewed 2026-12-08). `ENABLED` assigns a public IP in a public subnet. `DISABLED` goes through a NAT gateway in a private subnet. I did not confirm a configuration that uses VPC endpoints only. | Infrastructure administrator and security owner. Decide with `SubnetIds` and `FargateImageUri`. |
| `FargateCpu` | Conditional | String, `2048` | AllowedValues: 1024, 2048, 4096, 8192, 16384 | You do not look this up. | Choose from `1024`, `2048`, `4096`, `8192`, and `16384`. The configuration that I measured was 2048 (2 vCPU) with `FargateMemory=8192` (arm64), on files of 5.5 GiB and 51 GiB. I have no measurement that supports a different value. | Infrastructure administrator. Decide with `FargateMemory`. |
| `FargateMemory` | Conditional | String, `8192` | AllowedPattern: `^[0-9]{4,6}$` | You do not look this up. | An integer in MiB. ECS defines the valid pairs with `FargateCpu`. For 1024, use 2048 to 8192 (in steps of 1024). For 2048, use 4096 to 16384 (steps of 1024). For 4096, use 8192 to 30720 (steps of 1024). For 8192, use 16384 to 61440 (steps of 4096). For 16384, use 32768 to 122880 (steps of 8192). If the pair is invalid, ECS rejects the task definition ([Task definition parameters](https://docs.aws.amazon.com/AmazonECS/latest/developerguide/task_definition_parameters.html), viewed 2026-12-08). | Infrastructure administrator. Decide with `FargateCpu`. |
| `FargateTimeoutSeconds` | Conditional | Number, `7200` | 300 to 86400 | Measure the time for your largest file. Hashing and copying a 51 GiB file took 13 minutes, from the start to the approval request, on Fargate with 2 vCPU and 8 GiB. | The range is 300 to 86400. This is the limit for one Fargate task (hashing and copying one file, or restoring and verifying one file). Set it to several times the time for your largest file. A timeout is retried. | Operations owner. Decide with `LargeFileThresholdBytes` and `FargateCpu`. |

### Evidence and warnings for the choices

This section holds the evidence and warnings that do not fit in the "How to choose" column of the group tables. Each item has the name of the row that points to it.

- `AccessPointAlias`: Read the network origin with `aws s3control get-access-point --account-id <12 digits> --name <name> --query NetworkOrigin`. An Access Point with a VPC origin rejects requests that do not pass through a VPC endpoint of that VPC, so a function that runs outside a VPC is rejected ([Configuring network access](https://docs.aws.amazon.com/fsx/latest/ONTAPGuide/configuring-network-access-for-s3-access-points.html), viewed 2026-12-08). The file system user is fixed when you create the Access Point. To choose it, see [Access Point file system user](#access-point-file-system-user).
- `ExcludePatterns`: If you write only one pattern, the protection for VM disk images and database files is gone. To add patterns, write them after the whole default list from `template.yaml`, or use the start input `excludePatterns`, which can only add. Separate patterns with commas. A pattern may not contain a comma, because the comma separates patterns.
- `ApprovalValidityHours`: Ingest checks the approval again when a retrieval finishes. If the retrieval takes long, the approval expires, and this code does not copy that file (`NOT_APPROVED`, reason `APPROVAL_EXPIRED`). AWS documents that a `Bulk` retrieval from S3 Glacier Deep Archive finishes within 48 hours, and a `Standard` retrieval within 12 hours ([Understanding archive retrieval options](https://docs.aws.amazon.com/AmazonS3/latest/userguide/restoring-objects-retrieval-options.html), viewed 2026-12-12). The default `tier` of ingest is `Bulk`, so set `ApprovalValidityHours` to more than 48 (for example 72), or set the ingest `tier` to `Standard`. AWS documents these times as typical (`Bulk`: typically within 48 hours; `Standard`: typically within 12 hours), not as an upper bound. The same parameter sets the validity of an approval for archive deletes, so a larger value also keeps an approved item valid for longer if you stop an execution after the approval. This code records a refused item in `approvalExpired` in the result JSON, and in `notCopiedReason=APPROVAL_EXPIRED` in the ledger. You have already paid for the retrieval, so raise `ApprovalValidityHours` and run the ingest again. A `Standard` retrieval from S3 Glacier Flexible Retrieval finished 3 hours 1 minute to 3 hours 11 minutes after the request, when I ingested five 256 KiB objects with `MapConcurrency=5` and `RestorePollMinutes=30` (2026-12-09, ap-northeast-1, once on each of two stacks). AWS documents 3 to 5 hours ([Understanding archive retrieval options](https://docs.aws.amazon.com/AmazonS3/latest/userguide/restoring-objects-retrieval-options.html), read 2026-12-12). The execution notices a finished retrieval at its 30-minute check, which came up to 28 minutes 34 seconds after the retrieval finished. From the approval to the end of the execution took 3 hours 30 minutes 26 seconds. With `ApprovalValidityHours=1`, 5 of 5 files ended as `APPROVAL_EXPIRED`. With 24, 5 of 5 ended as `INGEST_VERIFIED`. You have already paid for the retrieval when the approval expires. If you ingest with `Standard` or slower tiers, set `ApprovalValidityHours` longer than the retrieval time plus the `RestorePollMinutes` delay. A serial run of 5 files with `MapConcurrency=1` took 17 hours 31 minutes 14 seconds in total, fit inside `ApprovalValidityHours=24`, and ended with 5/5 `INGEST_VERIFIED`. With S3 Glacier Deep Archive, `MapConcurrency=5` and `ApprovalValidityHours=72`, `Standard` took 8 hours 30 minutes 35 seconds and `Bulk` took 36 hours 31 minutes 36 seconds, both with 5/5 `INGEST_VERIFIED` (2026-12-10, one run each; [Results of the additional checks](#results-of-the-additional-checks)). The basis is one observation in one environment, not a general rule.
- `MapConcurrency`: On a 128 MBps file system, while this code processed four 2 GiB files, a separate NFS client read 4 KiB from the same volume. That read had a p99 latency of 554 ms with `MapConcurrency=4` and 2.7 ms with 1 (one run each). With many 256 KiB files, 10 shortened the whole run from 69 minutes to 7 minutes. If the run reaches the account's Lambda concurrency limit, this code retries `Lambda.TooManyRequestsException` up to 3 times, and items that still fail become `FAILED`. When an ingest waits for S3 Glacier retrievals, `MapConcurrency=1` waits for one file at a time, so the whole run takes about the number of files times one retrieval. With `MapConcurrency=4`, four retrieval requests went out within 0.2 seconds, and the fifth file waited for a free slot (2026-12-08, S3 Glacier Flexible Retrieval `Standard`, one run).
- `RestorePollMinutes`: The measured waits (one run each) were as follows. On S3 Glacier Flexible Retrieval, `Standard` took 3 hours 10 minutes for the first object, and `Bulk` took 5 hours 28 minutes. On S3 Glacier Deep Archive, `Standard` took about 8 hours 21 minutes. AWS documents the following times. S3 Glacier Flexible Retrieval: `Expedited` 1 to 5 minutes, `Standard` 3 to 5 hours, `Bulk` 5 to 12 hours. S3 Glacier Deep Archive: `Standard` within 12 hours, `Bulk` within 48 hours ([Understanding archive retrieval options](https://docs.aws.amazon.com/AmazonS3/latest/userguide/restoring-objects-retrieval-options.html), viewed 2026-12-12).
- `SubnetIds`: A Lambda function that you connect to a public subnet still has no route to the internet ([Enable internet access for VPC-connected Lambda functions](https://docs.aws.amazon.com/lambda/latest/dg/configuration-vpc-internet.html), viewed 2026-12-08). If you choose a public subnet for Fargate (`FargateAssignPublicIp=ENABLED`), the ONTAP REST function in the same subnet fails to reach Secrets Manager and S3, because the network interface of a Lambda function in a public subnet gets no public IP.
- `OntapSecretArn`: The only ONTAP REST call that this code makes is a read of the volume's file listing and attributes (`/api/storage/volumes/{uuid}/files`). ONTAP can lock a management user after repeated authentication failures. Check the number of failures in the ONTAP documentation. Pass the password from a file (permission 600), so that it stays out of the command history (item 5 in [Commands that collect the values before you deploy](#commands-that-collect-the-values-before-you-deploy)).
- `OntapVerifySsl`: With `true`, verification fails and the run stops at the selection step, because a public CA did not sign the management endpoint's certificate (confirmed on a real environment). The function reads a certificate from the environment variable `ONTAP_CA_CERT_PATH`, but the template has no setting that passes a certificate to the function.
- `FargateImageUri`: The task from this image writes the checksums of files above 5 GiB to the ledger, and those values are the basis for the deletion. A tag can be moved to point to another image. Get the digest with `aws ecr describe-images --repository-name <repository> --image-ids imageTag=<tag> --query 'imageDetails[0].imageDigest' --output text`. If you specify a tag, make the tags in the ECR repository immutable. The template accepts only a reference that has a tag or a digest.

### Parameters to decide together

The template's `Rules` section makes CloudFormation reject the following combinations before the deployment. I checked the evaluation of `Rules` with cfn-lint and the SAM transform. I did not confirm the evaluation in CloudFormation itself.

| Combination | Check | CloudFormation message when it fails (in English) |
|---|---|---|
| Use ONTAP REST or Fargate | If you set any of `OntapSecretArn`, `OntapManagementIp`, `VolumeUuid`, or `FargateImageUri`, `VpcId` must not be empty. | `VpcId is required when any ONTAP REST parameter or FargateImageUri is set. Without it both features are silently left out. Set SubnetIds together with VpcId.` |
| The 3 ONTAP REST parameters | If you set any of `OntapSecretArn`, `OntapManagementIp`, or `VolumeUuid`, set all three. | `OntapSecretArn, OntapManagementIp and VolumeUuid must be set together. With only some of them the ONTAP REST function is not created and selection=ATIME fails at run time.` |
| Second copy | `SecondCopyBucketName` differs from `ArchiveBucketName`. | `SecondCopyBucketName must be a different bucket from ArchiveBucketName.` |
| Ingest source | `IngestSourceBucketName` differs from `ArchiveBucketName`. | `IngestSourceBucketName must not be the archive bucket.` |
| Prefix | `ArchivePrefix` is not `manifests/`. | `ArchivePrefix must not be manifests/, which holds the run manifests.` |
| Fargate CPU and memory | `FargateMemory` (MiB) for each `FargateCpu`. For 1024, use 2048 to 8192. For 2048, use 4096 to 16384 (both in steps of 1024). For 4096, use 8192 to 30720 (steps of 1024). For 8192, use 16384 to 61440 (steps of 4096). For 16384, use 32768 to 122880 (steps of 8192) ([Task CPU and memory in Amazon ECS](https://docs.aws.amazon.com/AmazonECS/latest/developerguide/fargate-tasks-services.html), checked 2026-12-08). | `For FargateCpu <n>, FargateMemory must be one of: … (MiB).` |
| Restore polling interval | When `RestorePollMinutes` is 1 to 7, `RestoreMaxWaitHours` is within the range that the interval fits in the history limit (1 minute: 23 or less, 2 minutes: 47 or less, 3 minutes: 71 or less, 4 minutes: 95 or less, 5 minutes: 119 or less, 6 minutes: 142 or less, 7 minutes: 166 or less. From 8 minutes, up to 168). | `RestorePollMinutes=<n> is too short for this RestoreMaxWaitHours (the wait would overrun the 25,000-event execution history). Lower RestoreMaxWaitHours to <m> or less, or raise RestorePollMinutes.` |

`Rules` cannot check the following pairs. Check them with the "How to choose" column.

| Combination | What to check |
|---|---|
| `ApprovalAlarmHours` and `ApprovalTimeoutHours` | Set `ApprovalAlarmHours` smaller than `ApprovalTimeoutHours`. If it is equal or larger, the run times out before the alarm. |
| `SubnetIds` and `VpcId` | Use subnets that are in `VpcId`. If you set `VpcId`, also set at least one subnet in `SubnetIds`. With it empty, there is no subnet for the ONTAP REST function and the Fargate task (`cfn-lint` warns about an empty value; I did not check the result of a deployment). |
| `ApprovalValidityHours` and the deletion time | Make it longer than the time that the deletion needs after approval. |
| `FargateAssignPublicIp` and the subnet | Match the subnet type (public, or routed through NAT). |
| `AccessPointAlias` and `AccessPointArn` | Use two forms of the same Access Point. IAM needs both. If you give only one, the deployment succeeds and the run is denied later. |

### When not to keep the default

- `ExcludePatterns`: when the volume holds files that stay open for writing, or files that are meaningful only together with other files, and the 16 default patterns do not cover them (for example `*.parquet`).
- `ExcludePrefixes`: when any folder is under a legal hold.
- `DataClassification`: when the classification of the source data is not `RESTRICTED`.
- `MapConcurrency`: keep 1 while the volume also serves your production reads and writes.
- `RequireSeparateApprover` and `ApprovalSigning`: keep `true` in production.
- `ApprovalTimeoutHours`: ask the approvers whether it matches the time in which they can respond.
- `EnableArchiveVersioning`: set `true` if you want to recover approval records and copies from an overwrite or an accidental deletion.

### Commands that collect the values before you deploy

```bash
# 1. Access Point: alias, ARN, state, the attached volume, and the file system user
aws fsx describe-s3-access-point-attachments \
  --query "S3AccessPointAttachments[].{Name:Name,State:Lifecycle,Alias:S3AccessPoint.Alias,Arn:S3AccessPoint.ResourceARN,Volume:OntapConfiguration.VolumeId,Identity:OntapConfiguration.FileSystemIdentity}"
# 2. Network origin (it must be Internet)
aws s3control get-access-point --account-id <12-digit account ID> --name <Access Point name> --query NetworkOrigin
# 3. Volume: UUID, security style, snapshot and tiering settings, junction path, file system
aws fsx describe-volumes --volume-ids <fsvol-ID> \
  --query "Volumes[0].{Uuid:OntapConfiguration.UUID,Style:OntapConfiguration.SecurityStyle,Snapshot:OntapConfiguration.SnapshotPolicy,Tiering:OntapConfiguration.TieringPolicy.Name,Junction:OntapConfiguration.JunctionPath,FileSystem:FileSystemId}"
# 4. File system: VPC, subnets, management endpoint
aws fsx describe-file-systems --file-system-ids <fs-ID> \
  --query "FileSystems[0].{Vpc:VpcId,Subnets:SubnetIds,MgmtIp:OntapConfiguration.Endpoints.Management.IpAddresses,MgmtDns:OntapConfiguration.Endpoints.Management.DNSName}"
# 5. ONTAP REST credentials (pass the password from a file. creds.json is {"username":"<user name>","password":"<password>"}, permission 600)
aws secretsmanager create-secret --name <name> --secret-string file://creds.json --tags Key=FileSystemId,Value=<fs-ID>
aws secretsmanager describe-secret --secret-id <name> --query ARN --output text
```

### Writing `samconfig.toml`

- Write an empty value as `"Name=\"\""`. A line that contains only `"Name="` is rejected by the SAM CLI (confirmed with 1.169.0) with `is not a valid format`, and the deployment does not start. For a parameter whose default is empty, you can delete the line.
- Write a list as one comma-separated element, with no spaces (`"SubnetIds=subnet-0123456789abcdef0,subnet-0123456789abcdef1"`).
- The sample has no `ExcludePatterns` line. If you write a value, it replaces the default list. If you set it empty, every default protection is gone.
- The order of the parameters in the sample is the same as the groups in the CloudFormation console.

### Access Point file system user

You cannot change the file system user of an Access Point after you create it. To choose another user, create the Access Point again, and replace `AccessPointAlias` and `AccessPointArn`.

| User | Behavior with this code (for the environment, see "Measurement records") | Constraint |
|---|---|---|
| UNIX root | This code read, copied, and deleted a file with owner 1234:5678 and mode 640. | Owner and mode never cause a denial. The only permission boundary is on the AWS side (IAM and the Access Point policy). |
| A UNIX user other than root (`pcuser`, uid 65534, one measurement) | Files in a directory that the user owns were deleted. In a root-owned directory with mode 755, the copy worked, but `DeleteObject` returned `AccessDenied`, the item stayed `DELETING`, the result was `COMPLETED_WITH_ERRORS`, and the file remained. | Choose a user that can write to the target directory. A file that the user cannot delete remains. |
| A UNIX user from LDAP (UNIX style; ONTAP resolves the name through LDAP and ns-switch) | With `ldapuser1` and `ldapuser2`, creation reached `AVAILABLE` in 3 of 3 and 1 of 1 attempts. The owner of an ingested file is the LDAP `uidNumber` and the `gidNumber` of the primary group (20001:20100 and 20002:20200 over NFSv3). | The SVM needs an LDAP configuration, and both `passwd` and `group` of ns-switch need `ldap`. If ONTAP fails to resolve the name, the Access Point becomes `FAILED` after about 40 seconds. After I stopped LDAP, data operations of a user that ONTAP had already resolved continued for 32 minutes 25 seconds. For the steps, see [Steps for making an LDAP UNIX user the file system user of an Access Point](#steps-for-making-an-ldap-unix-user-the-file-system-user-of-an-access-point). |
| Use the name of an AD domain user as `UnixUser` (UNIX style) | Unless the SVM has a UNIX user of the same name, creation ends in `FAILED` (`Failed to lookup the provided user in ONTAP.`), in the `AVDGOVK\authorized` form and with the bare user name alike. Adding a UNIX user to the SVM files makes it `AVAILABLE`. The `win_unix` name mapping was not consulted (2026-12-10, 7 `FAILED`, 2 `AVAILABLE`) | Create the UNIX user in the SVM files or in LDAP first, and decide the uid and gid. If you need the correspondence with the AD SID, use an NTFS-style volume and a WINDOWS Access Point. For the decision, see [Decisions for ingest on an AD-joined SVM](#decisions-for-ingest-on-an-ad-joined-svm) |
| A Windows user (NTFS style; a local user of a CIFS server that has not joined AD, and a domain user of an SVM that has joined AD) | Archiving, deleting, and an `Expedited` restore passed for 3 files. | An SVM that has joined AD needs a route to the domain controller (item 8 in [Deployment and operating prerequisites](#deployment-and-operating-prerequisites)). This code does not restore NTFS owners and ACLs ([Re-applying attributes](#re-applying-attributes)). For an ingest, first set an ACL on the destination parent that includes the Access Point user ([Applying permissions and auditing to ingested files](#applying-permissions-and-auditing-to-ingested-files)). |

### Network prerequisites

Use an Access Point whose network origin is `Internet`. Nine Lambda functions, all except `ontap_rest`, run outside a VPC, and the Step Functions SDK integrations also call the Access Point from outside a VPC. The network origin is fixed when you create the Access Point.

| Component | Where it runs | What it reaches | Route options |
|---|---|---|---|
| The functions `select`, `record`, `ledger`, `approval`, `delete`, `summarize`, `restore`, `ingest`, and `watchdog` | Outside a VPC | The Access Point, the archive bucket, DynamoDB, and others | The AWS public endpoints (no configuration needed) |
| The `ontap_rest` function | Inside the VPC of `SubnetIds` | TCP 443 of the ONTAP management endpoint, Secrets Manager, and S3 | A NAT gateway, or an interface endpoint for Secrets Manager plus a gateway endpoint for S3. Even in a public subnet, the Lambda network interface has no public IP, so it has no route to the internet ([AWS documentation](https://docs.aws.amazon.com/lambda/latest/dg/configuration-vpc-internet.html), checked 2026-12-08). |
| The Fargate task (files larger than 5 GiB) | Inside the VPC of `SubnetIds` | The Access Point, the archive bucket, DynamoDB, ECR, and CloudWatch Logs | A NAT gateway, or a public subnet with `FargateAssignPublicIp=ENABLED`. I did not measure a configuration that uses VPC endpoints only. |

For the ONTAP REST function to reach the management endpoint, allow TCP 443 from `OntapRestSecurityGroup` in the security group on the file system's network interfaces. The ID of that security group is in the stack output `OntapRestSecurityGroupId`.

```bash
aws cloudformation describe-stacks --stack-name <stack> \
  --query "Stacks[0].Outputs[?OutputKey=='OntapRestSecurityGroupId'].OutputValue" --output text
```

### Choosing the concurrency

`MapConcurrency` is the number of files that this code processes at the same time. On a first-generation `SINGLE_AZ_1` file system with 128 MBps, with `MapConcurrency=1`, `NetworkThroughputUtilization` of the file system peaked at 58 %, and an NFS probe read from the same volume had a p99 latency of 2.7 ms. With `MapConcurrency=4`, utilization peaked at 113 % and the p99 latency was 554 ms (four 2 GiB files, one run each; see "Performance considerations"). For a configuration that I did not measure, start from the values in the following table, raise the value by 1, and watch these two metrics at each step.

| Throughput capacity | Starting `MapConcurrency` | Basis |
|---|---|---|
| 128 MBps (first generation, `SINGLE_AZ_1`) | 1 | Measured |
| 384 MBps | 3 | The calculation `0.58 × 384 ÷ 72` (I assumed that one read stream runs at about 72 MB/s). I did not measure it. |

Lower `MapConcurrency` by 1 when the peak `NetworkThroughputUtilization` during a run exceeds 58 %, or when the p99 latency of your business clients exceeds twice the value before the run. The change applies from a new run. Also confirm that the account's Lambda concurrency (`UnreservedConcurrentExecutions` in `aws lambda get-account-settings --query 'AccountLimit'`) is several times `MapConcurrency`.

### Restore polling interval

The restore wait of `restore` and `ingest` repeats every `RestorePollMinutes`, inside the execution of each file. The history of one execution holds up to 25,000 events. I counted 14 events for each repetition (Wait 2, Task 5, Task 5, Choice 2). I counted them from the event types and did not measure them in an execution history. When a `RestorePollMinutes` does not fit within 80 % of that limit, the `Rules` of the template reject it when the stack is created or updated (I have not yet checked the evaluation in CloudFormation itself). The `select` step of `restore` and `ingest` also rejects a value that passed the `Rules`, with `InvalidConfiguration`. On the real environment on 2026-12-08, a stack of a version without the `Rules` accepted an update to `RestorePollMinutes=1` and `RestoreMaxWaitHours=72`, and the first restore failed in 1 second with `InvalidConfiguration`. With `RestorePollMinutes=1`, this code accepts a `RestoreMaxWaitHours` of 23 or less (because `floor(24 × 60 ÷ 1) × 14` is 20,160, which exceeds 20,000, the 80 % of the limit).

| `RestoreMaxWaitHours` | Maximum repetitions (when `RestorePollMinutes=1`) | Smallest `RestorePollMinutes` that this code accepts |
|---|---|---|
| 6 | 360 | 1 |
| 24 | 1,440 | 2 |
| 48 | 2,880 | 3 |
| 72 (default) | 4,320 | 4 |
| 168 (maximum) | 10,080 | 8 |

### Start inputs

These are the JSON inputs that you give when you start an execution. They are not template parameters. The implementation is in `shared/archive_verify/plan.py`. Pass a boolean as JSON `true` or `false`. The string `"false"` is an input error. (CloudFormation parameters, in contrast, take the strings `"true"` and `"false"`.)

#### Archive (`archive` state machine)

| Name | Type | Required | Default | Range and meaning |
|---|---|---|---|---|
| `olderThanDays` | Integer | Required | None | 0 or more. `selection=MTIME` selects files whose last modification is at least this many days ago. `ATIME` uses the last access. |
| `runId` | String | Optional | The name of the Step Functions execution | 1 to 64 characters from `[A-Za-z0-9._-]`. A value that ends in `-items`, `-selection`, `-candidates`, `-approval`, `-approval-signed`, `-result`, `-reapply`, `-map-results`, `-delete-results`, or `-ingest-results`, or that contains `-restore-`, is an input error. Such a value would make a key under `manifests/` identical to a key of another run. |
| `dryRun` | Boolean | Optional | `true` | `false` deletes. With `true`, this code still creates copies. |
| `storageClass` | String | Optional | `DEEP_ARCHIVE` | `GLACIER_IR`, `GLACIER`, or `DEEP_ARCHIVE`. The minimum storage duration is 90 days for `GLACIER_IR` and `GLACIER`, and 180 days for `DEEP_ARCHIVE`. Even with `dryRun=true`, this code writes to this class, so set the class explicitly in a trial run. |
| `selection` | String | Optional | `MTIME` | `MTIME` or `ATIME`. `ATIME` needs the ONTAP REST parameters. |
| `maxFiles` | Integer | Optional | `1000` | 1 to 100,000. The upper limit for one run. Use 5 to 20 in a trial run. |
| `prefix` | String | Optional | Empty | The prefix of the keys to select. A value that starts with `/`, or that has a segment `..`, is an input error. |
| `requestedBy` | String | Required when `dryRun=false` and `RequireSeparateApprover=true` | None | The ARN of the principal that starts the run (`aws sts get-caller-identity --query Arn --output text`). 2,048 characters or fewer. |
| `captureAttributes` | String | Optional | `ONTAP_REST` when `selection=ATIME`, otherwise `NONE` | `NONE` or `ONTAP_REST`. `ONTAP_REST` needs the ONTAP REST parameters. |
| `minSizeBytes` | Integer | Optional | `MinFileSizeBytes` (131,072) | 0 or more. This code does not select files smaller than this. |
| `excludePatterns`, `excludePrefixes` | Array of strings | Optional | Empty | 50 entries or fewer, each 512 characters or fewer. This code adds them to the stack values. You cannot remove a stack value. |
| `allowOversize` | Boolean | Optional | `false` | `true` also selects files larger than 50 GiB. A restore does not copy them to the Access Point (`RESTORED_IN_BUCKET`). |
| `resume` | Boolean | Optional | `false` | `true` runs the cleanup of an interrupted deletion (`reconcile`) and a new approval for the `runId` of the interrupted run. |

#### Restore (`restore` state machine)

| Name | Type | Required | Default | Range and meaning |
|---|---|---|---|---|
| `runId` | String | Required | None | The `runId` of the ledger entries to restore (the `runId` of the archive run). |
| `keys` or `prefix` | Array of strings, or a string | Exactly one | None | The keys to restore, or a prefix. An input that has both, or neither, is an input error. |
| `tier` | String | Optional | `Bulk` | `Expedited`, `Standard`, or `Bulk`. The S3 Glacier retrieval tier. |
| `days` | Integer | Optional | `7` | 1 to 365. The number of days that S3 keeps the temporary restored copy. |
| `retryMismatched` | Boolean | Optional | `false` | `true` restores again, and only for items in `RESTORE_MISMATCH`, by overwriting the file with the copy in the bucket. |
| `restoreRunId` | String | Optional | The name of the Step Functions execution | The identifier of the restore run. The same rules as `runId` apply. |

#### Ingest (`ingest` state machine)

The inputs are in the table in "Ingest" under "Processing flow". You can use them only when you set `IngestSourceBucketName`.

## Processing flow

### Archive

![Architecture diagram. AWS Step Functions calls AWS Lambda, AWS Fargate, and Amazon DynamoDB, and asks for approval. Files are copied from the volume through S3 Access Points to an S3 Glacier bucket. A second bucket is optional.](https://raw.githubusercontent.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/12ba10ff95a062bda3ec88981a0a73da7b2b1488/docs/_assets/images/png/archive-direction-flow-en@2x.png)

[Dark-background version](https://raw.githubusercontent.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/12ba10ff95a062bda3ec88981a0a73da7b2b1488/docs/_assets/images/png/archive-direction-flow-en-dark@2x.png)

The start inputs are in [Archive (`archive` state machine)](#archive-archive-state-machine) under "Choosing parameter values". `olderThanDays` is required, and `dryRun` defaults to `true`. A run with `dryRun=false` must carry the ARN of the starting principal in `requestedBy` when `RequireSeparateApprover=true` (the default).

| Stage | What happens | Implementation |
|---|---|---|
| 1. Select | `MTIME`: the `LastModified` of `ListObjectsV2` on the Access Point. `ATIME`: `accessed_time` from the ONTAP REST API (a Lambda function in the VPC). This code applies the exclusions (see the table "What the selection leaves out"). | `select`, `ontap_rest` |
| 2. Record | Write the size, ETag, SHA-256, and CRC64NVME to the ledger, plus uid, gid, mode, mtime, and atime when available. Lambda handles files of 5 GiB or less. Fargate handles larger files. | `record`, the Fargate task |
| 3. Copy | For files of 5 GiB or less, the Step Functions SDK integration calls `copyObject` (with `SHA256`, and the ETag from the ledger as `CopySourceIfMatch`). For larger files, a Fargate task runs a multipart copy (`CRC64NVME`). | Step Functions, Fargate |
| 4. Check integrity | Compare the size and checksum from `HeadObject` on the bucket (`ChecksumMode=ENABLED`) with the ledger. If they differ, this code keeps the item as `MISMATCH` and drops it from the removal set. | `ledger` |
| 5. Second copy (optional) | Copy from the Access Point to another bucket in the same Region, and run the same integrity check. If it does not match, this code drops the file from the removal set. | Step Functions, `ledger` |
| 6. Approve | Write the list of matched files to `manifests/<runId>.json`, notify through SNS, and wait with `waitForTaskToken`. The contents of the manifest and the notification are listed after this table. | `approval` |
| 7. Record the approval | Only when `dryRun=false`. If the approver is the same principal as the starter, this code rejects the approval. Otherwise, it changes each listed file from `VERIFIED` to `APPROVED` in the ledger and writes `manifests/<runId>-approval.json`. | `approval` |
| 8. Remove | Only files that are `APPROVED` in the ledger. For each file, this code checks the Access Point and the copies, and calls `DeleteObject` only when every check passes. The checks and the outcomes are listed after this table. | `delete` |
| 9. Record the result | Write `manifests/<runId>-result.json` and the EMF metrics (counts, bytes, and the number of exclusions). If any `DELETING` or `APPROVED` item remains, the outcome is `COMPLETED_WITH_ERRORS`. | `summarize` |

The manifest and the notification of stage 6 hold the following.

- The manifest holds the selection rule (`selectionRule`) and each file's modification time (the last access time when ONTAP returned it).
- The notification holds the selection rule, the storage class and its minimum storage duration, the sizes, and the SHA-256 of the manifest.
- The notification holds a warning if any file has only one copy.
- The notification holds a warning if any file is larger than 50 GiB and therefore stays in the archive bucket (this code does not copy it back to the Access Point).
- For a deletion approval, the notification holds one sentence that tells the approver to check the backup retention.

For each file, stage 8 checks the six conditions in the table of [How it works in brief](#how-it-works-in-brief), in numeric order. It calls `DeleteObject` only when all of them hold. The result of an item that fails a condition is in the same table. When a copy is missing, a checksum differs or is missing, or this code cannot read it, the status is `archive copy missing or changed: …`. This code retries temporary failures (throttling, 5xx).

`selection=ATIME` depends on the volume's setting for updating atime (the last access time). Before you use it, read two settings in ONTAP. You can read them with the private CLI passthrough of the ONTAP REST API, `GET /api/private/cli/volume?volume=<volume name>&fields=atime_update,atime_update_period` (no ssh needed). To read them with an ONTAP command, connect with `ssh fsxadmin@<DNS name of the file system's management endpoint>`, run `set -privilege advanced`, and then run `volume show -vserver <SVM name> -volume <volume name> -fields atime-update,atime-update-period` (I did not run this ssh path for this README). The ONTAP command reference describes `-atime-update` as the setting that controls whether reading a file updates the inode's last access time, and gives the default as `true`. `-atime-update-period` is the minimum number of seconds between updates, and it applies only when `-atime-update` is enabled. That page does not give a default for it ([volume modify](https://docs.netapp.com/us-en/ontap-cli/volume-modify.html), checked 2026-12-08). On 2026-12-08, I read the settings through REST on one volume of a first-generation `SINGLE_AZ_1` file system (128 MBps). `atime_update` was `true` and `atime_update_period` was `0` (once; I did not measure other settings).

The reads of this code update the atime of the files that they read. A dry run (the hash calculation and the read for the copy), any other read through an Access Point, an NFS read, and `touch -a` all set the atime to the current time. So if you run a `selection=ATIME` dry run, and right after it run `selection=ATIME` with the same input and an `olderThanDays` of 1 or more, the second run selects 0 files. The measurement (2026-12-08, 3 files each) was as follows. I set the atime of 3 files back by 10 days and selected them with a dry run of `olderThanDays=5`. In 3 of 3 runs, the atime became the current time right after the read, and a run with the same input right after it selected 0 files. An NFS read and `touch -a` also set the atime to the current time (3 files each, 3 of 3 runs). The update appears in the ONTAP file listing after a delay. After a read through an Access Point, it was not visible at 7 seconds and was visible within 28 seconds (3 runs: not visible 7, 20, and 21 seconds after the read, and visible 14, 27, and 28 seconds after it). A restore read also reads the same volume, but I did not measure what a restore read does to the atime. Do not read the files that you want to select with `selection=ATIME` before another run. If you want to select the same candidates in a real run after a dry run, use `selection=MTIME`.

I have not explained some of the 0-file results. In 2 of 6 checks, the selection right after I set the atime back selected 0 files, and the same files were selected 8 seconds and 80 seconds later. I did not capture the ONTAP response at that time, so I did not check whether the delay above explains it. I did not measure what happens when `atime_update` and `atime_update_period` are changed.

A run with `dryRun=true` still goes through stage 6. It makes the copies, so the storage charge of the archive class (which has a minimum storage duration) applies. Use a small `maxFiles` when you try it. It removes nothing. For the meaning of `outcome` in the result, see the table in "First dry run". The check just before a deletion covers the period from the verification right after the copy (`VERIFIED`) to the deletion, including the wait for approval. It prevents the case where a copy disappears or is replaced during that period, and only the file on the volume is deleted.

The ledger status moves through `SELECTED`, `RECORDED`, `COPIED`, `VERIFIED`, `APPROVED`, `DELETING`, `DELETED`, `RESTORED`, and `RESTORE_VERIFIED`, in this order. The exits along the way are `CHANGED`, `MISMATCH`, `FAILED`, `SKIPPED_TOO_LARGE`, `RESTORE_MISMATCH`, and `RESTORED_IN_BUCKET`. This code deletes only items that are `APPROVED` (and, if you set `SecondCopyBucketName`, that also passed the second copy's verification).

This code rejects a `runId` that was already used as an input error. It does the same while another execution has just started with the same `runId` and the ledger has no item yet (`already used by another execution`). You also cannot reuse the `runId` of an execution that failed before the listing finished, so use a new `runId`. Add `"resume": true` to the same `runId` only to continue an interrupted run ([Recovering an interrupted deletion](#recovering-an-interrupted-deletion)). The `runId` becomes part of the keys under `manifests/` that this code writes, so a value with a reserved ending is also an input error. The list of endings is in the `runId` row of the [start inputs](#archive-archive-state-machine).

The key in the archive bucket contains `runId`, so a dry run, a production run, and a later re-archive after you changed a file do not overwrite each other's objects. Without versioning, an overwrite deletes the earlier object, and in a class with a minimum storage duration this can incur an early-deletion charge. You cannot continue, with `resume`, a run that stopped during the copy (items left in `SELECTED`, `RECORDED`, or `COPIED`). If you select again with a new `runId`, the copies of the old `runId` stay in the archive bucket while the ledger does not mark them `VERIFIED`. In a class with a minimum storage duration, they are subject to the early-deletion charge. Compare the old copies with the ledger items, and then have a principal with permission delete them.

What the selection leaves out:

| Condition | Default | Reason |
|---|---|---|
| Larger than 50 GiB | This code leaves the file out and records `SKIPPED_TOO_LARGE` in the ledger. `allowOversize: true` includes it. | The official page ([Access point compatibility](https://docs.aws.amazon.com/fsx/latest/ONTAPGuide/access-points-for-fsxn-object-api-support.html), viewed 2026-11-26) says "Maximum object size is 50 GiB for uploads, but you can download objects larger than that". A restore writes to the Access Point, so this code does not copy a larger file to the Access Point. It does request the S3 Glacier retrieval and records `RESTORED_IN_BUCKET` in the ledger. The user then downloads the file directly from the key in the bucket. |
| Smaller than `MinFileSizeBytes` | 131,072 bytes (128 KiB). The input `minSizeBytes` can change it. | According to [Comparing the Amazon S3 storage classes](https://docs.aws.amazon.com/AmazonS3/latest/userguide/storage-class-intro.html#sc-compare) (viewed 2026-11-26), Standard-IA and Glacier Instant Retrieval bill at least 128 KB per object. Glacier Flexible Retrieval and Deep Archive add 40 KB of metadata per object (32 KB at the price of that class and 8 KB at the Standard price). For a small file, this added amount is larger than the file. |
| `ExcludePatterns` (glob), `ExcludePrefixes` | `ExcludePatterns` has the default from the table in "Choosing parameter values". `ExcludePrefixes` is empty. | This code always applies the stack values. The inputs `excludePatterns` and `excludePrefixes` can only add. Put the prefixes of folders under a legal hold here. |

Always exclude the data files of Iceberg, Delta, and Hive tables, database files in use, and VM disk images (`*.vmdk`, `*.vhd`, `*.qcow2`, and similar). This code moves files one at a time. It knows nothing about table metadata or the processes that hold a file open. Tidy a table with the table's own features (detaching partitions, expiring snapshots), and then target only the paths that you have detached. Whether data is under a legal hold is your legal team's decision. This code does not replace it.

The default of `ExcludePatterns` lists file types in which accidents are likely. It is a starting point, not a complete list. A VM keeps its disk image open and writes to it continuously, so a file-by-file move makes a corrupted copy (`*.vmdk`, `*.vhd`, `*.vhdx`, `*.vdi`, `*.qcow2`). A database opens and writes its data and log files (SQL Server `*.mdf`, `*.ndf`, `*.ldf`, MySQL InnoDB `*.ibd`, Oracle `*.dbf`). The directories of tabular metadata (Delta `_delta_log/`, Hudi `.hoodie/`, Iceberg `metadata/`) hold the list of data files, so moving only the data files breaks the table. The match is case-sensitive (`*.VMDK` does not match). A directory named `metadata/` that does not belong to Iceberg is also excluded. The default does not include table data files such as `*.parquet`. Add exclusion patterns for your environment. You can set the list empty only when the volume has none of these file types.

### Restore

The input is a `runId` and exactly one of `keys` or `prefix`. You can also set `tier` (default `Bulk`) and `days` (default 7).

1. Select the files that are `DELETED` in the ledger. Also select the files that are `DELETING` or `CHANGED` if a copy exists in the archive bucket, so that you can restore the items that an interrupted deletion left.
2. If the Access Point already has the same key, this code keeps the item as `EXISTS` and does not overwrite it. The ledger item stays `DELETED` and gets `restoreRunId`, `restoreOutcome=EXISTS`, and `restoreNote` (which says that the Access Point already had the file and this code wrote nothing). I checked this ledger write with unit tests only, not on a real environment (in the real check of 2026-12-08, the `EXISTS` result was only in the execution output, and the ledger stayed `DELETED`). The `status` in the ledger does not tell you that the existing file on the volume is the same as the original. If you need to know, compare the SHA-256 of that file with the copy in the archive bucket. It checks twice: before the retrieval request, and just before the copy, right after the S3 Glacier retrieval wait ends. For a file larger than 5 GiB, it checks once more just before the Fargate task starts to write. If the key exists, it does not write and records a failure (it appears in `failed` in the result). "Constraints and unverified items" describes the gap between the check and the write.
3. For S3 Glacier Flexible Retrieval and S3 Glacier Deep Archive objects, this code requests `RestoreObject`. S3 Glacier Instant Retrieval needs no request.
4. This code waits by polling. Every `RestorePollMinutes`, it reads the `Restore` header of `HeadObject`, and it stops waiting at `RestoreMaxWaitHours`. It does not use the EventBridge `Object Restore Completed` event. The bucket has EventBridge notifications turned on, so you can switch to events later.
5. It runs `CopyObject` from the bucket to the Access Point (Fargate for files over 5 GiB). The ledger status becomes `RESTORED`.
6. It reads the restored file back from the Access Point, computes the hashes, and compares them with the SHA-256, CRC64NVME, and size in the ledger (Fargate for files over 5 GiB). If they match, the status is `RESTORE_VERIFIED`. If not, it is `RESTORE_MISMATCH`.
7. It writes the script that re-applies attributes, `manifests/<runId>-reapply.sh`, and the result of this restore, `manifests/<runId>-restore-<restoreRunId>-result.json`. The script covers only the `RESTORE_VERIFIED` files. The result file has the same content as `reapply` in the execution output (`outcome`, `files`, `restoreMismatch`, `restoredNotVerified`, `restoredInBucketOnly`, and `failed`), plus `runId`, `restoreRunId`, `resultKey`, and others. I checked the change that writes the result file with unit tests only, not on a real environment. In the two real restores of 2026-12-08, this code did not write it, and the result was only in the execution output (`reapply.outcome` and `reapply.failed`).

For a file larger than 50 GiB (the upload limit of an Access Point), this code requests the S3 Glacier retrieval but does not copy the file to the Access Point after the retrieval finishes. The ledger status becomes `RESTORED_IN_BUCKET`, and the reason is in `restoreNote` in the ledger. The restored file is at `archiveKey` in the archive bucket. Download it with `aws s3 cp s3://<archive bucket>/<archiveKey> <destination>`. The temporary copy expires after the number of days that you set in `days`.

A restore run writes a result file, for example `manifests/<runId>-restore-<restoreRunId>-result.json`. Its `outcome` is `COMPLETED_WITH_ERRORS` if any of the following four kinds of item exists, and `COMPLETED` otherwise.

- An item in `RESTORE_MISMATCH`.
- An item that is `RESTORED` and that this code has not verified.
- An item that failed, or whose retrieval wait exceeded `RestoreMaxWaitHours` (`failed` in the result).
- An item that this code restored only to the archive bucket (`restoredInBucketOnly` in the result, which includes the bucket, `archiveKey`, and `s3Uri`).

If the copy in the archive bucket is gone, the item result is `FAILED`, and the ledger gets `restoreOutcome=FAILED` and `restoreError` (the `status` stays `DELETED`, and this code writes nothing to the volume). `restoreError` is the AWS SDK error (`S3.NoSuchKeyException`) as a JSON string, not a readable explanation. The item appears in `failed` in the result, and `outcome` is `COMPLETED_WITH_ERRORS` (2026-12-08, once: in a bucket with `EnableArchiveVersioning=false`, I ran `DeleteObject` on the copy and then restored with `Expedited`).

I checked a restore of a file larger than 50 GiB once on AWS (2026-12-06, ap-northeast-1, a 51 GiB file, `Standard`). For an object that was already restored, the restore ended in `RESTORED_IN_BUCKET` within 1 minute, and the result was `COMPLETED_WITH_ERRORS` with the S3 URI in `restoredInBucketOnly`. Copying from that URI to the NFS volume with `aws s3 cp` took 420 seconds, and the SHA-256 matched the original file.

The restored file had owner 0:1, mode 644, and a modification time equal to the time of the restore (see the environment check in "Measurement records"). `CopyObject` does not restore the original values.

`RESTORE_MISMATCH` is an item whose restored file on the Access Point did not match the ledger. By default, this code does not select these items for a restore, because the Access Point already has a file with the same key, so the item would stay as `EXISTS`. To retry, add `"retryMismatched": true` (a JSON boolean) to the restore input. With that setting, this code selects only the items that are `RESTORE_MISMATCH` in that `runId`'s ledger now, and it overwrites the mismatched file on the Access Point with the copy in the archive bucket. Items in any other status are not overwritten, even with this setting. After the overwrite, the same read-back sets the status to `RESTORE_VERIFIED` or `RESTORE_MISMATCH`.

Restore waits by tier (S3 Glacier Flexible Retrieval, two 256 KiB files per run, `MapConcurrency=1`): with `Standard`, the first file came back 3 hours 10 minutes after the request, and the second 6 hours 17 minutes after. With `Bulk`, the first file came back 5 hours 28 minutes after the request, and the second 10 hours 54 minutes after. The restore state machine requests the retrieval and waits for each file inside a Map, with `MaxConcurrency` equal to `MapConcurrency`. With the default of 1, this code sends the retrieval request for the second file after the first file has come back, so a run of N files takes about N times the retrieval time. When you restore with a tier that has a long wait, raise `MapConcurrency`. The same value also sets the copy concurrency when you archive ([Choosing the concurrency](#choosing-the-concurrency)). The constraints on the polling interval are in [Restore polling interval](#restore-polling-interval). One `Standard` restore of a single 51 GiB file (54,760,833,024 bytes, `GLACIER`) finished about 3 hours 5 minutes after the request (one run). In S3 Glacier Deep Archive `Standard`, I restored two 256 KiB files with `MapConcurrency=4` (one run). The first file came back about 8 hours 21 minutes after the request, and the second 5 minutes later (the polling interval of `RestorePollMinutes=5`). Both were `RESTORE_VERIFIED`. With `MapConcurrency` at 4, this code sent both retrieval requests together at the start, and the files did not wait for each other.

### Ingest

![Architecture diagram. AWS Step Functions asks for approval. It restores objects in the ingest source S3 bucket first if they are in S3 Glacier, copies them through S3 Access Points to the volume, and reads them back. It does not overwrite a key that already exists.](https://raw.githubusercontent.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/12ba10ff95a062bda3ec88981a0a73da7b2b1488/docs/_assets/images/png/ingest-from-bucket-en@2x.png)

[Dark-background version](https://raw.githubusercontent.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/12ba10ff95a062bda3ec88981a0a73da7b2b1488/docs/_assets/images/png/ingest-from-bucket-en-dark@2x.png)

Ingest copies objects in a bucket to an FSx for ONTAP volume through an Access Point. It is the reverse of the archive process, and it deletes neither the objects in the source bucket nor the files on the Access Point. Unlike the archive, ingest has no exclusion patterns. If you give `prefix` the directory of a table format (Iceberg, Delta, or Hudi), this code copies the data files and the metadata files one file at a time. One run covers up to 1,000 files, so the copy can cover only part of the table. Do not ingest a table directory. This code chooses the files to copy from the listing of the source bucket (`prefix`) or from the keys that you give (`keys`), not from the ledger. Ingest is a separate state machine from archive and restore (the stack output `IngestStateMachineArn`). The stack creates it only when you set the source bucket name in the `IngestSourceBucketName` parameter at deployment. The input `sourceBucket` must equal that one bucket, and IAM also limits reads to that bucket. If you give the archive bucket as the source, the state machine rejects it.

| Input | Required | Default | Meaning |
|---|---|---|---|
| `runId` | Required | None | The partition key in the ledger. A `runId` that was already used is an input error. |
| `sourceBucket` | Required | None | The same bucket as `IngestSourceBucketName`. |
| `prefix` or `keys` | Exactly one | None | The prefix for listing the source bucket, or an array of keys. This code drops keys that end in `/` (folder markers). |
| `targetPrefix` | Optional | Empty | The destination on the Access Point. The key is `<targetPrefix><original key>` (this code does not strip `prefix`). On an NTFS-style volume, first set an ACL on this destination directory that includes the Access Point user ([Applying permissions and auditing to ingested files](#applying-permissions-and-auditing-to-ingested-files)). |
| `tier`, `days` | Optional | `Bulk`, 7 | The S3 Glacier Flexible Retrieval and S3 Glacier Deep Archive retrieval. The same as restore. |
| `requireApproval` | Optional | `true` | A JSON boolean. The string `"false"` is an input error. |
| `requestedBy` | Required when approval is on and `RequireSeparateApprover=true` | None | The ARN of the starting principal (as the caller reports it). |
| `maxFiles` | Optional | 100 | The upper limit for one run. 1,000 at most. This is a different value from `maxFiles` of archive (default 1,000, maximum 100,000). |

The default of `requireApproval` is `true`. If you omit it, this code writes the listing to `manifests/<runId>.json`, waits for a person to approve, and copies nothing before the approval. To skip approval, pass `"requireApproval": false` as a JSON boolean.

1. List the source bucket (`HeadObject` for `keys`). For each file, record the size, ETag, storage class, whole-object checksum, and the `file-owner`, `file-group`, `file-permissions`, and `file-mtime` metadata in the ledger as `INGEST_LISTED`. The item carries `direction: INGEST`.
2. With `requireApproval: true`, ask for approval with the same `approval` function, task token, and SNS notification as archive. The approval validity is `ApprovalValidityHours` and the signing is `ApprovalSigning`. Both use the same stack parameters as archive, and ingest has no values of its own. When `ApprovalSigning=true`, each ingest file passes, before the copy, the same verification as the `delete` function (the signed record must cover the ledger item). This code does not copy a file that fails it, and the item result is `outcome: NOT_APPROVED` with `reason: APPROVAL_SIGNATURE_INVALID` (the `status` is `approval signature invalid`). The reason stays in the Step Functions item output and in `notCopied` of the result file. The ledger item stays `INGEST_APPROVED` and gets no reason attribute (only an expired approval writes `notCopiedReason` to the ledger). On 2026-12-08, I checked this once by rewriting `size` in the ledger after the approval. An approval from the same principal as the starter becomes `APPROVAL_REFUSED`. An approved item becomes `INGEST_APPROVED`. If a person rejects the approval, or the wait times out, the run ends with `REJECTED_OR_TIMED_OUT` and copies nothing. With `false`, the run goes straight to step 3 without waiting.
3. For each file, if approval is on, this code checks that this run set the item to `INGEST_APPROVED` and that the approval is still within its validity. If the Access Point already has the same key, this code records `EXISTS` and does not overwrite it. For a file that waits for an S3 Glacier retrieval, it runs both checks again after the wait and before the copy. If the retrieval wait exceeds `ApprovalValidityHours`, the approval expires and this code does not copy the file (`NOT_APPROVED`). For a file larger than 5 GiB, it checks once more, just before the Fargate task starts to write, whether the same key exists. If it does, this code does not write and sets the item to `FAILED`.
4. For S3 Glacier Flexible Retrieval and S3 Glacier Deep Archive objects, request `RestoreObject` and check every `RestorePollMinutes` whether it has finished (the same as restore).
5. For an object larger than 50 GiB, this code does not copy it to the Access Point. It records `RESTORED_IN_BUCKET` (`restoreNote` and `s3Uri` remain). The user copies the file from the bucket with `aws s3 cp s3://<source bucket>/<key> <NFS mount point>`.
6. If the source object has a whole-object checksum (CRC64NVME, or SHA-256 of a single part), this code uses that value as the expected value. If it has none, the `ingest` function reads the source before the copy and computes SHA-256 and CRC64NVME. (A multipart SHA-256 is a composite of the part values and you cannot compare it with a whole-object value.)
7. Copy to the Access Point with `CopyObject`. This code sets the ETag from the listing as `CopySourceIfMatch`, so the copy fails if the source changed after the listing. For files over 5 GiB, a Fargate task runs a multipart copy. The ledger status is `INGESTED`.
8. Read the file back from the Access Point, compute SHA-256 and CRC64NVME, and compare them and the size with the expected values. If they match, the status is `INGEST_VERIFIED`. If not, it is `INGEST_MISMATCH`. For files over 5 GiB, Fargate reads them back.

At the end of the run, this code writes `manifests/<runId>-result.json`, emits the EMF metrics (`IngestVerified`, `IngestMismatch`, `IngestExists`, `IngestFailed`, `IngestNotCopied`, and `IngestBytesCopied`), sends a notification, and deletes the remaining task tokens. The `outcome` is `COMPLETED` when every item is `INGEST_VERIFIED` or `EXISTS`, and `COMPLETED_WITH_ERRORS` if anything else remains. A file in `INGEST_MISMATCH` stays on the Access Point. This direction deletes nothing, so look at the result and decide whether to remove the file.

Ingest items never mix with archive items. An ingest item carries `direction: INGEST`, its status names (`INGEST_LISTED`, `INGEST_APPROVED`, `INGESTED`, `INGEST_VERIFIED`, `INGEST_MISMATCH`, and `EXISTS`) do not overlap with archive statuses, and it never becomes `APPROVED`, so the `delete` function never selects it. As a safeguard, the `delete` function rejects an item whose `direction` is `INGEST` with `NOT_APPROVED`, and the restore selection also skips it.

If you ingest with S3 Glacier `Standard` or slower tiers, decide how the retrieval wait relates to the approval validity. I ingested five 256 KiB objects from S3 Glacier Flexible Retrieval with `Standard`, `MapConcurrency=5`, and `RestorePollMinutes=30`. The 5 retrieval requests went out within 2 seconds, and the retrievals finished 3 hours 1 minute to 3 hours 11 minutes after the requests (2026-12-09, ap-northeast-1, once on each of two stacks). AWS documents 3 to 5 hours. The execution notices a finished retrieval at its 30-minute check, so it noticed up to 28 minutes 34 seconds after the retrieval finished. The execution took 3 hours 30 minutes 26 seconds from the approval to its end. When I ingested the same 5 files with `ApprovalValidityHours=1`, 5 of 5 ended as `APPROVAL_EXPIRED` and this code copied none (`COMPLETED_WITH_ERRORS`). With 24, 5 of 5 ended as `INGEST_VERIFIED` (`COMPLETED`). With 1, the retrievals had finished, but the recheck came 3 hours 30 minutes after the approval, which is beyond the validity. You have already paid for the retrieval when the approval expires. Make `ApprovalValidityHours` longer than the retrieval time plus the `RestorePollMinutes` delay (the longest wait before the execution notices completion). With `MapConcurrency=1`, the request for the next file goes out after the previous file's execution ends, so the waits add up per file. A serial run of 5 files took 17 hours 31 minutes 14 seconds in total with S3 Glacier Flexible Retrieval `Standard`, `MapConcurrency=1` and `ApprovalValidityHours=24` (2026-12-10, one run). The child executions ran one at a time, about 3 hours 30 minutes each, which matches 5 × 3.5 hours = 17 hours 30 minutes. With S3 Glacier Deep Archive, `MapConcurrency=5` and `ApprovalValidityHours=72`, `Standard` took 8 hours 30 minutes 35 seconds and `Bulk` took 36 hours 31 minutes 36 seconds, with 5/5 `INGEST_VERIFIED` (one run each; the retrievals finished 8 hours 10 minutes to 8 hours 25 minutes after the request for `Standard` and 36 hours 1 minute to 36 hours 31 minutes for `Bulk`, inside the AWS figures of 12 hours and 48 hours). The estimation formula is (number of files ÷ `MapConcurrency`, rounded up) × (retrieval time + `RestorePollMinutes` ÷ 60), in hours. These values are one observation per setting in one environment, not a general rule. The copy after an `Expedited` retrieval succeeded (2026-12-08, one run).

If the source object has POSIX metadata (`file-owner`, `file-group`, `file-permissions`, and `file-mtime`, the format in the [Amazon S3 Files](https://docs.aws.amazon.com/AmazonS3/latest/userguide/s3-files-posix-permissions.html) and [FSx for Lustre](https://docs.aws.amazon.com/fsx/latest/LustreGuide/posix-metadata-support.html) guides), this code writes `manifests/<runId>-reapply.sh`, in the same form as for restore, for the `INGEST_VERIFIED` files. You use it as described in "Re-applying attributes". This code uses only the lower 9 bits of the mode and does not carry over setuid or similar bits. If the object has no metadata, the owner is the Access Point's file system user (in this environment 0:1, mode 644, and a modification time equal to the time of the copy).

```bash
aws stepfunctions start-execution --state-machine-arn <IngestStateMachineArn> \
  --input '{"runId": "ingest-001", "sourceBucket": "<IngestSourceBucketName>", "prefix": "incoming/", "targetPrefix": "imported/", "requestedBy": "<your IAM principal ARN>"}'
```

### Choosing how to ingest

| Situation | Suitable approach | Conditions on the approach |
|---|---|---|
| A one-time copy of 1,000 files or fewer, where you want to keep the approval and the verification. | The ingest of this code. | One source bucket per stack. If the key already exists, this code keeps it as `EXISTS` and does not overwrite it. If a source object changes later, a second run does not pick up the change (do not use it for continuous synchronization). A run of 1,000 objects of 1 KiB (S3 Standard, `ApprovalSigning=true`, including an approval wait of 13 seconds) took 37 minutes 46 seconds with `MapConcurrency=1` and 10 minutes 7 seconds with 4 (2026-12-08, once each. On an NTFS-style volume (a workgroup CIFS server, a WINDOWS Access Point, and an explicit ACL on the parent), the same 1,000 objects of 1 KiB took 10 minutes 2 seconds with `MapConcurrency=4` (2026-12-09, once). The file system differs from the UNIX measurement, so I do not read the difference as a difference in speed. I did not measure other object sizes or runs that include a restore). (For archive, 1,000 files of 256 KiB with `MapConcurrency=1` took 69 minutes 10 seconds.) |
| You want to apply NTFS ACLs and ONTAP auditing to the ingested files (NTFS-style volume). | The ingest of this code. First set an ACL on the destination parent directory. | The permissions and metadata of the source objects are not carried over. The procedure and the measured results are in [Applying permissions and auditing to ingested files](#applying-permissions-and-auditing-to-ingested-files). |
| You want the owner of ingested files to be an LDAP UNIX user and want to audit with NFSv4 audit ACEs (UNIX-style volume). You want the caller to be an OIDC identity. | The ingest of this code. Name an LDAP user as the file system user of the Access Point, and restrict the caller with an IAM role. | LDAP and ns-switch settings are required. The caller's identity appears neither as the file owner nor in the ONTAP audit. The steps and measured results are in the LDAP, OIDC, and NFSv4 subsections of [Applying permissions and auditing to ingested files](#applying-permissions-and-auditing-to-ingested-files). |
| I want to ingest from S3 Glacier and wait for the retrieval (S3 Glacier Deep Archive, S3 Glacier Flexible Retrieval) | The ingest of this code. Set the approval validity longer than your estimate of the retrieval wait | The retrieval wait counts against the approval validity. With `MapConcurrency=1`, the waits add up per file. Measured values and the estimation formula are in [Ingest](#ingest) and [Results of the additional checks](#results-of-the-additional-checks) |
| The source bucket is encrypted with SSE-KMS | The ingest of this code. After deployment, add `kms:Decrypt` on that key to both `IngestFunctionRole` and `IngestStateMachineRole` | The template does not add `kms:Decrypt`. Without it, every file fails at the `HashSource` stage, and adding it to `IngestFunctionRole` only moves the failure to the `IngestCopy` stage (2026-12-10, 3 files each; [Results of the additional checks](#results-of-the-additional-checks)) |
| You need continuous synchronization, a migration of more than 1,000 files, or a full carry-over of metadata (including ACLs). | An AWS migration or replication service, or an ONTAP feature. | Check in each service's documentation whether it supports S3 Access Points for FSx for ONTAP and which metadata it carries over. |
| A few files, and manual work is acceptable. | Copy directly with a command such as `aws s3 cp`. | You keep the verification and approval records yourself. |

### Applying permissions and auditing to ingested files

When you ingest objects from a bucket, they become files on the volume and fall under NTFS ACLs (on a UNIX-style volume, the mode and NFSv4 ACLs) and ONTAP auditing. This section describes how to set permissions and auditing for an ingest, the expected results, how to read failures, and design guidance. It covers two cases. The subsections from "Steps for setting ACLs and auditing" onward cover volumes with the NTFS security style and Access Points whose file system user is WINDOWS. The LDAP, OIDC, and NFSv4 audit ACE subsections cover volumes with the UNIX security style and Access Points whose file system user is UNIX. This section is technical design guidance. It is not a judgment of conformance to laws or regulations.

#### Requirements that the ingest can meet, and suitable approaches

The check date is 2026-12-09. The right column lists conditions under which another option fits the same requirement. It does not rank the options.

| Requirement | What the ingest of this code covers | Conditions under which another approach fits |
|---|---|---|
| Limit who can see the ingested files, by department | The ingested files inherit the NTFS ACL that you set on the destination parent directory beforehand. | You want to set a different permission per object with the S3 API alone. The compatibility table for FSx for ONTAP S3 Access Points lists `PutObjectAcl` as "Not supported" ([Access point compatibility](https://docs.aws.amazon.com/fsx/latest/ONTAPGuide/access-points-for-fsxn-object-api-support.html)). However, the access point policy is the resource-based policy that corresponds to a bucket policy. With it you can write allows and explicit denies in the same way as a bucket policy (narrowing by key prefix is not measured in this repository; measuring it needs a test that attaches a prefix-conditioned policy to an FSx for ONTAP access point). Tags can be used within the APIs that the compatibility table lists as supported (such as `GetObjectTagging`). |
| Give SMB (Windows) users the bucket data, by AD group | On an SVM that has joined AD, you put the AD group in the parent ACL. | You need a migration of more than 1,000 files or continuous synchronization. When AWS DataSync copies from S3 to an SMB location, it sets the owner to the user that you specify and inherits the permissions from the destination parent ([Understanding how DataSync handles file and object metadata](https://docs.aws.amazon.com/datasync/latest/userguide/metadata-copied.html)). |
| Record in the file-side audit log who opened which file, and when | Under a parent that has a SACL, the creation and the reading of ingested files appear in the ONTAP audit. | You want to filter by the calling IAM principal or by IP address. The ONTAP audit does not show these, so CloudTrail data events suit this need. |
| Protect the ingested data with snapshots, SnapMirror, backups, or Autonomous Ransomware Protection (ARP) | These are volume features, and the ingest does not change their settings. The measurements in this section did not configure them. | Protection on the bucket side (versioning, replication, lifecycle) is enough. These are bucket features. |
| Ingest the past data of a bucket into the volume once | You ingest from one bucket, with a listing, an approval, and a verification record. | You need continuous synchronization, a migration of more than 1,000 files, or a full carry-over of metadata. See the continuous synchronization row of the table in "Choosing how to ingest". |
| Read the bucket as the source of truth, as NFS or SMB files | This does not apply. The ingest makes a copy, so the data stays in two places, the bucket and the volume. | Amazon S3 Files stores POSIX owners and permissions in the user-defined metadata of the objects ([POSIX permissions in S3 Files](https://docs.aws.amazon.com/AmazonS3/latest/userguide/s3-files-posix-permissions.html)). The S3 File Gateway of AWS Storage Gateway stores SMB ACLs of up to 10 entries and does not handle SACLs ([Using Windows ACLs to limit SMB file share access](https://docs.aws.amazon.com/filegateway/latest/files3/smb-acl.html)). |

#### Prerequisites

- The NTFS steps assume that the volume has the NTFS security style and that the file system user of the Access Point is WINDOWS. On a UNIX-style volume, mode bits or an NFSv4 ACL decide the permissions of a UNIX user ([Managing access point access](https://docs.aws.amazon.com/fsx/latest/ONTAPGuide/s3-ap-manage-access-fsxn.html)). The UNIX-style steps and measurements are in the LDAP, OIDC, and NFSv4 audit ACE subsections.
- The CIFS server of the SVM is either a workgroup server or joined to AD. The following table lists the differences.
- You have one Windows client for setting ACLs over SMB and for checking allow and deny results. In the measurements, I operated a Windows Server 2022 instance (t3.large) through an SSM session.
- You have a place that reaches the ONTAP management endpoint over HTTPS (inside the file system's VPC) and the credentials of the file system administrator. You use them to configure auditing and to read back ACLs. This work is separate from the `OntapSecretArn` of the stack, and it is not a reason to put administrator credentials in the stack's secret.

| Item | Workgroup CIFS server (local users) | SVM joined to AD (domain users) |
|---|---|---|
| How to write the WINDOWS user of the Access Point | `<CIFS server name>\<user name>` | `<domain>\<user name>` |
| Owner shown for an ingested file | `<CIFS server name>\<user name>`; the group is `<CIFS server name>\None`. | `<domain>\<user name>`; the group is `Domain Users`. |
| Adding a user or group to an ACL | `icacls /grant` and `Set-Acl` on the Windows client failed with a translation error in all 5 variants. Passing a SID directly to .NET `SetAccessControl` succeeded. | `icacls` succeeded with the name of a domain group. |
| Permissions per department | I measured only the case where each local user is listed in the ACL one by one. I did not measure local groups. | I put AD groups (GrpA and GrpB in the measurements) in the ACL. |
| `SubjectUserName` in the ONTAP audit (S3 path) | `Not Present` (SID only) | `Not Present` (SID only) |
| `SubjectUserName` in the ONTAP audit (SMB path) | Resolved | Resolved |
| Reachability of the domain controller | Not required | Required. If the domain controller is unreachable, operations fail with `InvalidBucketState` (item 8 in [Deployment and operating prerequisites](#deployment-and-operating-prerequisites)). |

#### Steps for setting ACLs and auditing

These are the commands that I used in the measurements. Replace each `<...>` with a value from your environment, and replace the sample domain `EXAMPLE` and the SVM name with your own.

1. Create an Access Point whose user is a WINDOWS user (skip this if you already have one for the ingest). You cannot change the file system user after creation. I could create a second Access Point on the same volume.

   ```bash
   echo '{"VolumeId": "<fsvol-ID>", "FileSystemIdentity": {"Type": "WINDOWS", "WindowsUser": {"Name": "EXAMPLE\\<user name>"}}}' > ap-config.json
   aws fsx create-and-attach-s3-access-point --name <Access Point name> --type ONTAP --ontap-configuration file://ap-config.json
   aws fsx describe-s3-access-point-attachments --names <Access Point name> --query 'S3AccessPointAttachments[0].[Lifecycle,S3AccessPoint.Alias]'
   ```

   When `Lifecycle` is `AVAILABLE`, use the alias as `AccessPointAlias`.

2. Create the destination parent directory over SMB, and set its ACL first. **Put the Access Point user (or a group that contains that user) in this ACL.** If you do not, the ingest fails with `AccessDenied` and creates nothing.

   On an SVM that has joined AD, pass the group name to `icacls`. Also put the user that you use for administration in the ACL. If you do not, that user can no longer list the contents of the parent.

   ```powershell
   net use \\<SVM DNS name>\<share name> * /user:EXAMPLE\<administration user>
   mkdir \\<SVM DNS name>\<share name>\<parent>
   icacls \\<SVM DNS name>\<share name>\<parent> /inheritance:r /grant:r "EXAMPLE\GrpA:(OI)(CI)M" "NT AUTHORITY\SYSTEM:(OI)(CI)F" "BUILTIN\Administrators:(OI)(CI)F"
   ```

   On a workgroup server, `icacls` and `Set-Acl` failed with a translation error for the local user. So I wrote only the DACL from SIDs in Windows PowerShell 5.1. Read the SID of the local user with the ONTAP REST endpoint `/api/protocols/cifs/local-users`. Stop inheritance with `SetAccessRuleProtection`, and add the ACEs immediately afterward.

   ```powershell
   $di  = New-Object System.IO.DirectoryInfo '\\<SVM DNS name>\<share name>\<parent>'
   $sec = $di.GetAccessControl([System.Security.AccessControl.AccessControlSections]::Access)
   $sec.SetAccessRuleProtection($true, $false)
   foreach ($r in @($sec.Access)) { [void]$sec.RemoveAccessRuleSpecific($r) }
   foreach ($g in @(@('<SID of the Access Point user>', 'Modify'), @('S-1-5-32-544', 'FullControl'))) {
     $sid = New-Object System.Security.Principal.SecurityIdentifier($g[0])
     $sec.AddAccessRule((New-Object System.Security.AccessControl.FileSystemAccessRule($sid, $g[1], 'ContainerInherit,ObjectInherit', 'None', 'Allow')))
   }
   $di.SetAccessControl($sec)
   ```

3. Ingest the objects. Whether you call `CopyObject` directly or pass `targetPrefix` to the `ingest` state machine, make the destination key start with `<parent>/`.

   ```bash
   aws s3api copy-object --bucket <AccessPointAlias> --key <parent>/<key> --copy-source <source bucket>/<key>
   ```

   For the state machine, put `"targetPrefix": "<parent>/"` in the input. The destination is `<targetPrefix><original key>`.

4. Check over SMB whether an allowed user and a user who is not allowed can open the same file. **Create the two connections with different server names.** If you change only the credentials for the same server name, the new connection reuses the earlier one. After each connection, check the exit code.

   ```powershell
   net use * /delete /y
   net use \\<SVM DNS name>\<share name> * /user:EXAMPLE\<allowed user>
   net use \\<SVM IP address>\<share name> * /user:EXAMPLE\<user who is not allowed>
   Get-Content \\<SVM DNS name>\<share name>\<parent>\<key>
   Get-Content \\<SVM IP address>\<share name>\<parent>\<key>
   ```

5. Enable ONTAP auditing, and set a SACL on the parent. Keep the audit logs on a separate volume that you create with the FSx API (5 GiB in the measurements, junction path `/audit_logs`). I built the following request body from the settings that I read back, and I did not keep the full body that I sent in the measurement.

   ```bash
   curl -sk --user fsxadmin -X POST "https://<management endpoint>/api/protocols/audit" \
     -H 'Content-Type: application/json' \
     -d '{"svm": {"name": "<SVM name>"}, "enabled": true, "log_path": "/audit_logs", "log": {"format": "xml"}, "events": {"file_operations": true, "cifs_logon_logoff": true}}'
   curl -sk --user fsxadmin "https://<management endpoint>/api/protocols/audit?svm.name=<SVM name>&fields=*"
   ```

   In the read-back, check `enabled`, `events.file_operations`, and `log_path`. ONTAP rejected a request that put `authorization_policy_change` in `events`, with `Unexpected argument`.

   Set the SACL on the parent as a success audit for Everyone (read and write), with `ContainerInherit` and `ObjectInherit`. In the measurements, I wrote the SACL over SMB on the workgroup server and with ONTAP REST on the AD-joined SVM. Before you write a SACL over SMB, grant `SeSecurityPrivilege` to the user who writes it.

   ```bash
   curl -sk --user fsxadmin -X POST "https://<management endpoint>/api/protocols/cifs/users-and-groups/privileges" \
     -H 'Content-Type: application/json' \
     -d '{"svm": {"name": "<SVM name>"}, "name": "<CIFS server name>\\<user name>", "privileges": ["sesecurityprivilege"]}'
   ```

   To read back the SACL, use `/api/protocols/file-security/permissions/<SVM UUID>/<URL-encoded path that starts at the junction path>`. I did not measure how to set a SACL with the ONTAP CLI (`vserver security file-directory ntfs sacl`).

6. Enable data events for the Access Point in CloudTrail. I built the following command from the `resources.type` value (`AWS::S3::AccessPoint`) in the CloudTrail documentation, and I did not run it in these measurements. In the measurements, I used an existing trail that covers all Access Points, and a trail that covers the Access Points whose names start with a fixed prefix.

   ```bash
   aws cloudtrail put-event-selectors --trail-name <trail name> \
     --advanced-event-selectors '[{"Name": "Access Point data events", "FieldSelectors": [{"Field": "eventCategory", "Equals": ["Data"]}, {"Field": "resources.type", "Equals": ["AWS::S3::AccessPoint"]}]}]'
   ```

7. Read the ONTAP audit files and the CloudTrail logs, and match them by key and time. You can read the ONTAP log after an operation that closes the file (the operation that corresponds to `rotate-log` in ONTAP). You read CloudTrail data events from the log files in the delivery S3 bucket.

#### Expected results

Conditions: ONTAP 9.19.1P4D3, 2026-12-09 UTC, ap-northeast-1, first-generation `SINGLE_AZ_1` (1,024 GiB, 128 MBps), volumes with the NTFS style. The workgroup SVM and the AD-joined SVM are on separate file systems. I ran each item 3 or more times (the end-to-end state machine run and the unreachable domain controller once each). The counts and the result in each environment are in [Results of the permission and audit checks](#results-of-the-permission-and-audit-checks).

| Item to check | Expected result |
|---|---|
| Owner and ACL of an ingested file | The owner is the WINDOWS user of the Access Point. The ACL is inherited from the parent. This is the same as for `PutObject`, and the same for an implicitly created directory. |
| The parent ACL does not contain the Access Point user | `CopyObject` fails with `AccessDenied`, and no file or directory is created. |
| Allow and deny over SMB | The allowed user can read and append. The user who is not allowed is denied reading, appending, and listing. |
| ONTAP audit (S3 path) | Under a parent that has a SACL, `CopyObject` is recorded as 4656 (Create Object) with `Source=HTTP`, and the user appears as a SID only (the name is `Not Present`). `GetObject` is recorded as 4663 (Read Object). No field distinguishes `CopyObject` from `PutObject`. Under a parent without a SACL, there are 0 records. |
| ONTAP audit (SMB path) | `Source=CIFS`, and the user name is resolved. |
| CloudTrail data events | You can read the caller of `CopyObject` (`userIdentity`), the destination key, and the source bucket and key (`x-amz-copy-source`). The file system user does not appear. |
| An object with POSIX metadata (such as `file-owner`) | No error. The metadata is not reflected in the owner, the ACL, or the modification time. `HeadObject` returns the values that you passed. |

#### Reading failures

| Symptom | What I checked | How to read it and what to do |
|---|---|---|
| `CopyObject` fails with `AccessDenied`, and nothing is created at the destination | With a parent ACL that does not contain the Access Point user, 6 of 6 runs on the workgroup server and 7 of 7 on the AD-joined SVM were denied. | Read the parent DACL with `icacls` or ONTAP REST, and check for an ACE for the Access Point user or its group. Add the ACE, and ingest again. |
| An operation on the Access Point fails with `InvalidBucketState` (AD-joined) | In one measurement where I deleted all inbound rules of the domain controller's security group, `CopyObject` and `PutObject` started failing 65 seconds later. | Restore the route to the domain controller (the security group). A successful `HeadBucket` is not evidence of reachability. After I restored the rules, failures continued intermittently for up to about 18 minutes (one observation). |
| `icacls /grant` or `Set-Acl` fails with "No mapping between account names and security IDs" or "Some or all identity references could not be translated" (workgroup) | I think the client could not translate the SID of the local user (not confirmed). Writing the SID directly gave the same result. | Write only the DACL with .NET `SetAccessControl`, as in step 2. |
| After `icacls /inheritance:r`, even the owner cannot create children | I reproduced this on 3 parents. | In the same operation that stops inheritance, add your own ACE. |
| The read by a user who is not allowed appears to succeed | An earlier connection to the same server name remained, or I did not check the failure of a connection (once). | Run `net use * /delete /y`, use the DNS name and the IP address of the server separately, check the exit code of each connection, and measure again. |
| The user that you use for administration fails to list the parent and to run `icacls` (AD-joined) | An administrator user that was not in the ACL of the directory was not a member of Domain Admins, and ONTAP did not treat it as an SVM storage administrator. | Also put the user that you use for administration in the parent ACL. |
| An SMB listing returns "An unexpected network error" instead of a denial (AD-joined) | This happened in 1 of 3 listings by a user who is not allowed. | I did not confirm the cause. As with a denial, read the parent ACL to check. |
| The ONTAP audit has no record | Under a parent without a SACL, there were 0 records. You can read a log only after you close it. | Read back whether the parent has a SACL and whether the audit is `enabled`, close the log, and then read it. |

#### Steps for making an LDAP UNIX user the file system user of an Access Point

An Access Point on a UNIX-security-style volume takes the file system user (UNIX) by name, and ONTAP resolves that name to a UID and a GID. The name service switch (ns-switch) settings of the SVM control the resolution. Both `passwd` and `group` need an enabled source, such as `files` (the local UNIX users and UNIX groups of ONTAP) or `ldap` ([Troubleshooting S3 access point issues](https://docs.aws.amazon.com/fsx/latest/ONTAPGuide/troubleshooting-access-points-for-fsxn.html), checked 2026-12-09). The `UnixUser` item holds only a name, and the API has no item for a UID or a GID ([OntapUnixFileSystemUser](https://docs.aws.amazon.com/fsx/latest/APIReference/API_OntapUnixFileSystemUser.html), checked 2026-12-09). When you use an LDAP UNIX user, the owner of an ingested file becomes the LDAP `uidNumber` and `gidNumber`.

These are the commands that I used in the measurements. Replace each `<...>` with a value from your environment. I called ONTAP REST on the management endpoint of the file system as `fsxadmin`. I built the request bodies from the settings that I read back, and I did not keep the full bodies that I sent in the measurements. The LDAP server was OpenLDAP 2.6.10 (Ubuntu 24.04) in the same VPC, on port 389, in plain text, with anonymous reads. Allow port 389 from the security group of FSx for ONTAP. I did not measure LDAPS, STARTTLS, or a bind with credentials (reason: time).

1. Create the LDAP client configuration of the SVM with the RFC 2307 schema. Pass `schema` as the ONTAP default schema name `RFC-2307` (uppercase, with a hyphen). ONTAP rejected `rfc_2307` as a schema name with code 4915203 (once).

   ```bash
   curl -sk --user fsxadmin -X POST "https://<management endpoint>/api/name-services/ldap" \
     -H 'Content-Type: application/json' \
     -d '{"svm": {"name": "<SVM name>"}, "servers": ["<LDAP server IP address>"], "schema": "RFC-2307", "base_dn": "<base DN>", "port": 389, "min_bind_level": "anonymous"}'
   curl -sk --user fsxadmin "https://<management endpoint>/api/name-services/ldap?svm.name=<SVM name>&fields=*"
   ```

2. Set `passwd` and `group` of ns-switch to `files,ldap`. The PATCH returns an asynchronous job, so check the result by reading the setting back.

   ```bash
   curl -sk --user fsxadmin -X PATCH "https://<management endpoint>/api/svm/svms/<SVM UUID>" \
     -H 'Content-Type: application/json' \
     -d '{"nsswitch": {"passwd": ["files", "ldap"], "group": ["files", "ldap"]}}'
   curl -sk --user fsxadmin "https://<management endpoint>/api/svm/svms/<SVM UUID>?fields=nsswitch"
   ```

3. Create the Access Point with a name that exists in LDAP as `UnixUser`. The create API returns `CREATING` whether or not ONTAP can resolve the user. Wait with `describe-s3-access-point-attachments` until the state is `AVAILABLE` or `FAILED`. It took 12 to 45 seconds in the measurements.

   ```bash
   echo '{"VolumeId": "<fsvol ID>", "FileSystemIdentity": {"Type": "UNIX", "UnixUser": {"Name": "<user name in LDAP>"}}}' > ap-config.json
   aws fsx create-and-attach-s3-access-point --name <Access Point name> --type ONTAP --ontap-configuration file://ap-config.json
   aws fsx describe-s3-access-point-attachments --names <Access Point name> --query 'S3AccessPointAttachments[0].[Lifecycle,LifecycleTransitionReason.Message]'
   ```

4. Ingest (`CopyObject`, or `targetPrefix` of the state machine). Mount the volume over NFS and read the owner as numbers with `ls -ln`. In an environment where I had not set the ID domain mapping, NFSv4.1 showed 65534 as the owner for every user, so check the owner over NFSv3 (see the table below).

   ```bash
   aws s3api copy-object --bucket <AccessPointAlias> --key <key> --copy-source <source bucket>/<key>
   sudo mount -t nfs -o vers=3 <SVM NFS endpoint>:/<junction> /mnt/v3
   ls -ln /mnt/v3/<key>
   ```

   Read the unix-user cache settings of the SVM with the following command. In the measurements, I used two values of `ttl`: the default `P1D` and `PT1M`. With `PT1M`, the read-back showed both `ttl` and `negative_ttl` as `PT1M`.

   ```bash
   curl -sk --user fsxadmin "https://<management endpoint>/api/name-services/cache/unix-user/settings/<SVM UUID>"
   ```

#### Expected results with an LDAP user

Conditions: ONTAP 9.19.1P4D3, 2026-12-09 UTC, ap-northeast-1, first-generation `SINGLE_AZ_1` (1,024 GiB, 128 MBps), and a volume with the UNIX security style. The LDAP users are `ldapuser1` (uid 20001, primary group gid 20100) and `ldapuser2` (uid 20002, primary group gid 20200). The group `ldapgrp` (gid 20100) has only `ldapuser1` as a member. The counts and conditions are in [Results of the LDAP, OIDC, UNIX audit, and retrieval wait checks](#results-of-the-ldap-oidc-unix-audit-and-retrieval-wait-checks).

| What to check | Expected result |
|---|---|
| Create an Access Point with a user that exists only in LDAP | `AVAILABLE` (3 of 3). The state becomes `FAILED` before the LDAP setup (1 of 1), with `ldap` removed from ns-switch (3 of 3), with a name that is in neither LDAP nor the local users (3 of 3), and with a numeric UID as the name (3 of 3). The API call succeeds, and the state becomes `FAILED` 39 to 45 seconds later. |
| Owner of an ingested file (NFSv3) | The uid is the LDAP `uidNumber`, the gid is the LDAP `gidNumber` (the primary group of the user), and the mode is 644. `ldapuser1` gives 20001:20100, and `ldapuser2` gives 20002:20200. `CopyObject` and `PutObject` give the same result (3 times each on each Access Point). ONTAP does not use `memberUid` of the group. |
| Owner of the same file (NFSv4.1) | Both the LDAP user and the local UNIX user (the control) show uid 65534 and gid 65534 (`nobody`). NFSv3 shows the numbers. I did not measure a setup with the ID domain mapping. |
| Read a file with mode 640 (owner 20001, group 20100) | Over NFSv3, uid 20001 with gid 20100 (the side that matches the owner and the group) read the file 3 of 3 times, and uid 20002 with gid 20200 got `Permission denied` 3 of 3 times. NFSv4.1 gave the same result (once each). Over S3, `GetObject` through the Access Point of `ldapuser1` succeeded 3 of 3 times, and through the Access Point of `ldapuser2` it got `AccessDenied` 3 of 3 times. |
| Stop the LDAP server (I stopped `slapd` and closed port 389) | The Access Point of an already resolved user stays `AVAILABLE`, and `CopyObject` and `PutObject` keep succeeding: 28 of 28 in 5 minutes 8 seconds with `ttl=P1D`, and 96 of 96 in 32 minutes 25 seconds with `ttl=PT1M`. During the stop, creating an Access Point with an already resolved name gave `AVAILABLE` (3 of 3), and a name that ONTAP had never resolved gave `FAILED` (1 of 1).. In a stop of 6 hours 0 minutes 7 seconds (`ttl=PT1M`, one run), `CopyObject` through the 6 existing Access Points succeeded 150 of 150 and `MISCONFIGURED` did not occur. Creating during the stop gave `AVAILABLE` 3 of 3 for the resolved `ldapuser1` and `FAILED` 3 of 3 for the never-resolved `ldapuser9` |
| Changing the LDAP `uidNumber` | Not reflected. A `PutObject` through an existing Access Point, through a new Access Point, and through an Access Point created after clearing the ONTAP `unix-user` cache all created files with the old uid, with the default `ttl` (`P1D`) and with `PT1M`, 3/3 each. Deleting all Access Points of that user name and recreating one gave the new uid (1/1). Deleting only the first one and keeping the others gave the old uid (1/1) |

Plan with the following points, which follow from these results.

- Pass the user by name. In the documents that I checked (the API reference and the user guide), I found no description of how ONTAP treats a numeric UID in the name field. On a real environment, 3 of 3 attempts became `FAILED`.
- The resolved UID and GID are not looked up in LDAP on each request. Observation: after changing the LDAP `uidNumber`, both the existing Access Point and a new Access Point created after clearing the cache kept the old uid (3/3 each). ONTAP's own LDAP lookup (the equivalent of `getpwbyname`) returned the new uid. What the specification says: the `unix-user` cache has a default `ttl` of 24 hours and is cleared by deleting `user-by-name` ([settings modify](https://docs.netapp.com/us-en/ontap-cli/vserver-services-name-service-cache-unix-user-settings-modify.html), checked 2026-12-09). The AWS pages do not say when the uid is decided, at creation or on each request (no statement found; checked 2026-12-10, pages searched: Troubleshooting S3 access point issues and OntapFileSystemIdentity). Judgment: the layer that holds the old uid is outside the `unix-user` cache, and I do not know its name. My hypothesis is that "as long as even one Access Point of the same user name remains, the uid resolved first is used". It comes from one observation each, and I did not confirm the mechanism. Next step: if you change a `uidNumber`, delete all Access Points of that user and recreate them, then check both `ls -ln` (the actual file) and `vserver services access-check authentication show-creds -node <node> -vserver <SVM> -unix-user-name <name> -show-partial-unix-creds true` (ONTAP's resolution). Do not document that clearing the cache or shortening `ttl` makes it take effect. Details are in the [Hub note](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/blob/main/docs/en/domains/security-governance/notes/access-point-authorization-layers.md)
- I did not measure a stop longer than 6 hours. In a stop of 6 hours 0 minutes 7 seconds (`ttl=PT1M`, one run), the existing Access Points did not become `MISCONFIGURED` either. Read `Lifecycle` and `LifecycleTransitionReason` from `aws fsx describe-s3-access-point-attachments` regularly.

#### How to read an LDAP Access Point that becomes FAILED

| Symptom | What I checked | How to read it and what to do |
|---|---|---|
| About 40 seconds after creation, `Lifecycle=FAILED` and `LifecycleTransitionReason.Message` is `Failed to lookup the provided user in ONTAP.` | Ten attempts in total had this form: before the LDAP setup, a name that is in neither LDAP nor the local users, a numeric UID, and `ldap` removed from ns-switch. | Check in this order. (1) Does the name exist in LDAP (`ldapsearch`)? (2) Read the LDAP configuration of the SVM (the read-back in step 1). (3) Do both `passwd` and `group` of ns-switch contain `ldap`? (4) Do you pass the name as a string? After you fix the cause, delete the `FAILED` Access Point with `aws fsx detach-and-delete-s3-access-point --name <name>` and create it again. A `FAILED` Access Point stays in the list. |
| `OntapError` of `LifecycleTransitionReason` is empty | It was empty in every `FAILED` case, and only `Message` held a value. | The `OntapError` field that the API reference lists was empty for this failure. Read `Message`. |
| You want to check name resolution in ONTAP, but `show-creds` returns `405 invalid operation` | `private/cli/vserver/services/access-check/authentication/show-creds` returned `405`, and `cluster/nodes` returned 0 records (`fsxadmin` REST, once). | The first call returned `405`, so I could not check this through REST. In the 2026-12-10 measurement, `show-creds` with `-node`, `-vserver` and `-unix-user-name` returned `200` through the REST private CLI (one call each; I did not confirm whether the difference in the call form was the cause). The success or failure of Access Point creation also tells you |
| Right after you set ns-switch back to `files,ldap` | A creation 70 seconds later gave `AVAILABLE` 3 of 3 times. | The creation worked without a wait after the change. |
| Creation while LDAP is stopped | An already resolved name gave `AVAILABLE` (3 of 3). A name that ONTAP had never resolved gave `FAILED` (1 of 1). | Restore LDAP, and then create the Access Point. |

#### Setting up and checking TLS for LDAP

This is the decision for using TLS between ONTAP and the LDAP server. It summarizes the 2026-12-10 measurement (ONTAP 9.19.1P4D3, ap-northeast-1, first-generation `SINGLE_AZ_1`, one OpenLDAP 2.6.10 server, a self-signed CA, 3 runs per case, anonymous read access to LDAP). The server logs and settings for each case are in the [Hub note](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/blob/main/docs/en/domains/security-governance/notes/access-point-authorization-layers.md).

| Case | ONTAP LDAP setting and the server certificate | Access Point creation (3 runs) |
|---|---|---|
| Plain text (control) | Port 389, no TLS | 3/3 `AVAILABLE` |
| STARTTLS | Port 389. The server CA is installed on the SVM and the certificate SAN has the server IP | 3/3 `AVAILABLE` (`STARTTLS` and `TLS established` in the server log) |
| LDAPS | Port 636 (`ldaps_enabled`), same certificate | 3/3 `AVAILABLE` |
| Certificate signed by a CA not installed on the SVM (3 runs each for STARTTLS and LDAPS) | Same as above | 6/6 `FAILED` |
| Certificate CN and SAN do not match the server IP (3 runs each for STARTTLS and LDAPS) | Same as above | 6/6 `FAILED` |
| The server has no TLS (STARTTLS) | `slapd` answers STARTTLS with `Protocol error (2)` | 3/3 `FAILED` |

- Observation: the `FAILED` message was always `Failed to lookup the provided user in ONTAP`, whatever the cause (15/15). The cause is in the ONTAP LDAP status (`GET /api/name-services/ldap/{svm.uuid}?fields=status`): a CA mismatch shows `certificate verify failed (unable to get local issuer certificate)` and an address mismatch shows `hostname (<IP>) does not match CN`. ONTAP verifies the connection when you `PATCH` the LDAP configuration and refused an invalid certificate with `400` (`Certificate verification failed`). With `skip_config_validation=true` the configuration was accepted and the status became `down`. ONTAP did not fall back to plain text on an invalid certificate. A `PATCH` that sets port 636 for STARTTLS was refused with `400` (`Cannot use port "636" when "ldaps_enabled" is "false"`)
- What the specification says: STARTTLS needs the self-signed root CA certificate of the LDAP server installed, and the port stays at the default 389 ([Create an LDAP client configuration](https://docs.netapp.com/us-en/ontap/nfs-config/create-ldap-client-config-task.html), checked 2026-12-10). The REST fields are in [name-services/ldap](https://docs.netapp.com/us-en/ontap-restapi/name-services_ldap_endpoint_overview.html) (checked 2026-12-10). I did not read the page for the LDAPS procedure
- Judgment: what I can say: STARTTLS and LDAPS work when you install the self-signed CA on the SVM, the server certificate is signed by that CA, and the server address matches the CN or SAN. A CA mismatch, an address mismatch, or a server without TLS prevents the Access Point from being created. What I cannot say: certificate expiry (reason: technically difficult; OpenSSL 3.0 `x509 -req` cannot create a certificate with a past expiry date), several LDAP servers, and the specification of the LDAPS procedure (reason: time)
- Next step: if `servers` holds an IP address, put the same IP in the certificate SAN. After you change the LDAP configuration, read `GET /api/name-services/ldap/{svm.uuid}?fields=status` before you create an Access Point and check that the status is not left at `down`. Do not change the port for STARTTLS

#### Decisions for ingest on an AD-joined SVM

This is the 2026-12-09 to 2026-12-10 (UTC) measurement: ONTAP 9.19.1P4D3, ap-northeast-1, first-generation `SINGLE_AZ_1` (1,024 GiB, 128 MBps), an SVM joined to AWS Managed Microsoft AD (NFS v4.1 and auditing enabled), ingest with `MapConcurrency=4` and `ApprovalSigning`. Details are in the [Hub note](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/blob/main/docs/en/domains/security-governance/notes/access-point-authorization-layers.md).

- Owner, ACL and audit (NTFS-style volume, WINDOWS Access Point): I ran an ingest of 5 files 3 times, and 3/3 ended with `INGEST_VERIFIED`. For all 15 ingested files, the owner was the domain user of the Access Point and the ACL was inherited from the parent. SMB allow and deny matched the expectation in 9 of 9 checks (`authorized`, the same user as the ingest user, was allowed; `denied` and `Admin`, which is not in Administrators, were denied). The ONTAP audit recorded 4656 and 4663 with `Source=HTTP` and a SID only as the subject (`SubjectUserName` was `Not Present`)
- Using the name of an AD domain user as the user of a UNIX Access Point
  - Observation: creation ended in `FAILED` with `AVDGOVK\authorized` and with `authorized`, even with a `win_unix` mapping. After I added a UNIX user of the same name to the SVM files, it became `AVAILABLE`, and ONTAP REST showed owner uid 21001, gid 1000 and mode 644 (the same values for 2 of 4 files each)
  - What the specification says: `UnixUser` must resolve to a uid and gid through the ONTAP ns-switch passwd and group (files, ldap). Name mapping is not mentioned ([Troubleshooting S3 access point issues](https://docs.aws.amazon.com/fsx/latest/ONTAPGuide/troubleshooting-access-points-for-fsxn.html), checked 2026-12-10; pages searched: the same page, `create-access-points.html`, `s3-ap-manage-access-fsxn.html`)
  - Judgment: `UnixUser` is resolved through passwd and group only, and `win_unix` is not used. To use an AD user with a UNIX Access Point, the SVM files or LDAP needs a UNIX user. The counts are 1 run each for `AVDGOVK\authorized` and `authorized`, 3 runs for `denied`, and 1 Access Point created after adding the UNIX user
  - Next step: for an Access Point on a UNIX-style volume, decide the uid and gid first with `vserver services name-service unix-user create` (or LDAP), then create it. If you need the correspondence with the AD SID, use an NTFS-style volume and a WINDOWS Access Point
- The NFS client shows the owner as `65534`
  - Observation: ONTAP REST returned uid 20001 (the control) and 21001, but the NFSv4 client showed `65534 65534` for the control and `21001 65534` for `authorized`. The client has no user or group of the same name
  - What the specification says: ONTAP passes the NFSv4 owner by name, and the ID domain is the NIS domain, or the DNS domain if there is none ([Specify the user ID domain for NFSv4](https://docs.netapp.com/us-en/ontap/nfs-admin/specify-user-id-domain-nfsv4-task.html), checked 2026-12-10)
  - Judgment: the difference in display is probably because NFSv4 name resolution failed on the client (an inference). The value in ONTAP is the correct owner. However, `Domain` in `idmapd.conf` was not set, and whether the domains match was not checked
  - Next step: compare uids through ONTAP REST or NFSv3 with `sec=sys`. To make the names match on NFSv4, create users and groups of the same name on the client
- With Kerberos NFS (`krb5`, `krb5i`, `krb5p`), the mount keeps working after the ticket is destroyed
  - Observation: for the ingested files, `authorized` could read, list and create with all three modes, and `denied` got `Permission denied` on create with `krb5` (3/3). A new mount without a ticket got `Permission denied` even for `authorized` (3/3). When I ran `kdestroy` and kept the mount, reads and creates still succeeded (3 runs). Ingest (`Source=HTTP`) does not come with a Kerberos logon (4624). The NFSv4 Kerberos logon did not appear in the audit
  - What the specification says: the RPCSEC_GSS security context is state shared by both ends and established with the credentials ([rpc.gssd(8)](https://man7.org/linux/man-pages/man8/rpc.gssd.8.html), checked 2026-12-10). The man page does not describe the relation between the context lifetime and deleting the ticket
  - Judgment: I think the established context kept being used (not confirmed; I did not wait until the context expired). An expired or deleted ticket does not necessarily stop access through a mount already in use
  - Next step: to cut off access, unmount. I did not measure waiting until the ticket lifetime (10 hours by default) passes (reason: time)
- Mounting an NTFS-style volume by NFS with `sec=sys` can fail with `access denied by server`
  - Observation: the `sec=sys` mount failed twice and succeeded the third time. In between I changed the export policy rule, the NFS credential cache and the `unix_win` mapping of root (`root` to the machine account), one after another
  - What the specification says: the NFS Kerberos requirements page (checked 2026-12-10) does not say that an NTFS-style volume needs a mapping from UNIX users to Windows users
  - Judgment: the cause is one of the root `unix_win`, the export policy rule or the cache, and I could not separate them because I changed three conditions. I think the root `unix_win` is the cause (not confirmed)
  - Next step: when you use an NTFS-style volume over NFS, create the `unix_win` mappings for root and for each UNIX user first. To separate the cause, remove only the root `unix_win` and measure 3 times whether the mount fails again (I did not do this in this measurement)
- 1,000 files under a parent with inheritance turned off
  - Observation: I ingested 1,000 objects of 1 KiB under a parent with inheritance turned off by `icacls /inheritance:r` (only `authorized`, `GrpA`, Administrators and SYSTEM). All 4 runs ended with 1,000/1,000 `INGEST_VERIFIED`, and the ACL of every file had only the 4 principals and no Everyone (with the control parent that inherits the volume default, all 1,000 files had Everyone full control). The duration was 705.5 seconds and 669.0 seconds for the 2 single runs, and 642.5 seconds, 1,027.1 seconds and 637.4 seconds (control parent) for the 3 runs started alongside other runs. Lambda failures and throttles were 0
  - What the specification says: the ingest concurrency is `MapConcurrency` (4 here). The public AWS documentation gives no guarantee of the time per file (pages searched: the README of this code only; I did not search the AWS documentation)
  - Judgment: of the 3 concurrent runs, only the one at 1,027.1 seconds was slow, and I could not identify the cause. Do not generalize one duration
  - Next step: base a time estimate on the single runs (669 to 705 seconds for 1,000 files at `MapConcurrency=4`), and measure runs in parallel separately

#### Configuration with an OIDC identity as the caller

This configuration makes the caller (the principal that calls `CopyObject` and similar operations) an identity of an external OIDC IdP, not an IAM user or role. In the measurements, I used an Amazon Cognito user pool as the IdP. You register an OIDC provider in IAM and allow `sts:AssumeRoleWithWebIdentity` in the trust policy of a role. The Access Point policy and the IAM policy authorize the assumed role. On the file system side, the file system user of the Access Point authorizes the access, not the OIDC identity.

1. Register an OIDC provider in IAM. The issuer is `https://cognito-idp.<Region>.amazonaws.com/<user pool ID>`, and the client ID is the ID of the Cognito app client. The following command follows the form in the IAM documentation. I did not keep the full arguments that I ran in the measurements.

   ```bash
   aws iam create-open-id-connect-provider \
     --url https://cognito-idp.<Region>.amazonaws.com/<user pool ID> \
     --client-id-list <app client ID>
   ```

2. In the trust policy of the role, write conditions on `aud` and `sub`. `<ISS>` is the issuer without `https://`, which is `cognito-idp.<Region>.amazonaws.com/<user pool ID>`.

   ```json
   {
     "Version": "2012-10-17",
     "Statement": [{
       "Effect": "Allow",
       "Principal": {"Federated": "arn:aws:iam::<account ID>:oidc-provider/<ISS>"},
       "Action": "sts:AssumeRoleWithWebIdentity",
       "Condition": {"StringEquals": {"<ISS>:aud": "<app client ID>", "<ISS>:sub": "<sub of the allowed user>"}}
     }]
   }
   ```

   The default IAM OIDC condition keys are `amr`, `aud`, `email`, `oaud`, and `sub` ([OIDC federation](https://docs.aws.amazon.com/IAM/latest/UserGuide/id_roles_providers_oidc.html), checked 2026-12-09). I wrote `<ISS>:cognito:groups` and `<ISS>:groups` as conditions to restrict by group, and `create-role` rejected the policy with `MalformedPolicyDocument: Conditions must be prefaced by a vendor.` (twice). In the measurements, I restricted by `sub`. The configuration that filters by group (a Cognito Pre token generation Lambda puts the group name into `principal_tags`) is in "[OIDC group filtering, token expiry, and SAML](#oidc-group-filtering-token-expiry-and-saml)". I did not measure a design that separates app clients (`aud`) per group on the user pool side (reason: out of scope).

3. In the Access Point policy, allow the role by name and deny everyone else. Put the roles that you use for administration in the exception. Attach the policy with `aws s3control put-access-point-policy --account-id <12 digits> --name <Access Point name> --policy file://ap-policy.json`.

   ```json
   {
     "Version": "2012-10-17",
     "Statement": [
       {"Sid": "AllowOidcRole", "Effect": "Allow",
        "Principal": {"AWS": "arn:aws:iam::<account ID>:role/<OIDC role>"},
        "Action": ["s3:PutObject", "s3:GetObject", "s3:ListBucket"],
        "Resource": ["arn:aws:s3:<Region>:<account ID>:accesspoint/<Access Point name>", "arn:aws:s3:<Region>:<account ID>:accesspoint/<Access Point name>/object/*"]},
       {"Sid": "DenyEveryoneElse", "Effect": "Deny", "Principal": {"AWS": "*"}, "Action": "s3:*",
        "Resource": ["arn:aws:s3:<Region>:<account ID>:accesspoint/<Access Point name>", "arn:aws:s3:<Region>:<account ID>:accesspoint/<Access Point name>/object/*"],
        "Condition": {"ArnNotLike": {"aws:PrincipalArn": ["arn:aws:iam::<account ID>:role/<OIDC role>", "arn:aws:iam::<account ID>:role/<admin role>"]}}}
     ]
   }
   ```

4. Assume the role with an ID token that the IdP issued, and make the call. Do not keep the token in a file, or delete the file after you use it.

   ```bash
   aws sts assume-role-with-web-identity --role-arn <OIDC role ARN> --role-session-name <name per user> --web-identity-token file://<token file>
   ```

   Call `aws s3api copy-object` with the temporary credentials that the command returns. To tell users apart, use the session name (`roleSessionName`) and `sub`, not the role.

These are the measured results. Conditions: ONTAP 9.19.1P4D3, 2026-12-09 UTC, ap-northeast-1, a UNIX-style volume, and the Access Point user is a local UNIX user of ONTAP (uid 30001, gid 30100).

| What to check | Expected result |
|---|---|
| Assume the role with the token of the allowed user, then `CopyObject` | The assume succeeded 3 of 3 times, and `CopyObject` succeeded 3 of 3 times. |
| Assume the role with the token of a user who is not allowed | `AccessDenied` 3 of 3 times (`Not authorized to perform sts:AssumeRoleWithWebIdentity`). In the control, where the allowed user assumes a role whose trust `sub` is different, the result was also `AccessDenied` (1 of 1). |
| Deny another role with the Access Point policy | The allowed role succeeded 3 of 3 times. A role that assumed successfully but that the policy does not allow got `AccessDenied` 3 of 3 times (the CloudTrail `errorMessage` was `with an explicit deny in a resource-based policy`), and no file was created. The admin SSO role that I put in the exception succeeded 3 of 3 times. |
| CloudTrail management events (`AssumeRoleWithWebIdentity`) | `userIdentity.type` is `WebIdentityUser`. The OIDC identity remains in `identityProvider` (the issuer), `userName` (`sub`), `principalId`, `subjectFromWebIdentityToken`, `provider`, and `audience` in `responseElements`, and in `requestParameters.roleArn` and `roleSessionName` (11 successful events). |
| CloudTrail data events (`CopyObject`, `GetObject`) | `userIdentity.type` is `AssumedRole` (not `WebIdentityUser`). The role ARN carries the session name, and the OIDC identity remains in `federatedProvider` and `attributes` (`<ISS>:amr`, `:aud`, `:sub`) of `sessionContext.webIdFederationData`. Each `CopyObject` adds one `GetObject` event from `AWS Internal`. |
| A failed `AssumeRoleWithWebIdentity` | 0 events in the trail that I used (also 0 in `lookup-events`). Four attempts failed. I did not check why the trail has no record of them. |
| File side (owner and ONTAP audit) | All 6 creations through OIDC and 6 through SSO have uid 30001 and gid 30100, and the ONTAP audit has 12 records with `Source=HTTP` and `uid=30001 gid=30100`. The OIDC `sub`, the role, and the session name appear neither in the files nor in the audit. |

CloudTrail records who called, and the ONTAP audit records which file identity created the file, so match the two by key and time. The trail that I used for the CloudTrail records was an existing trail that this session did not create.

I also tried a configuration that gives permissions to the OIDC identity with S3 Access Grants. The S3 Access Grants documentation lists these locations: the default `s3://`, a bucket, and a prefix in a bucket ([concepts](https://docs.aws.amazon.com/AmazonS3/latest/userguide/access-grants-concepts.html), [locations](https://docs.aws.amazon.com/AmazonS3/latest/userguide/access-grants-location.html), checked 2026-12-09). The FSx for ONTAP documentation lists these as authorization for an Access Point: the caller's IAM policy, the Access Point policy, the VPC endpoint policy, SCPs, and the file system user ([Managing access point access](https://docs.aws.amazon.com/fsx/latest/ONTAPGuide/s3-ap-manage-access-fsxn.html), checked 2026-12-09). In my measurements, a grant to a prefix of a general purpose bucket worked, and `GetDataAccess` returned `s3://<bucket>/t5/*` (the control). I could not create a grant that targets an FSx for ONTAP Access Point. With the alias as the bucket, the call returned `InvalidAccessGrant` (the message said that the requested S3 bucket was not found). With the Access Point ARN form, it returned `InvalidAccessGrant: The specified Access Grant is invalid` (once each). So restrict the caller with the Access Point policy and the IAM role. The trust policy of the role that registers the location needed `aws:SourceArn` and `aws:SourceAccount` conditions (`InvalidIamRole` before I added them, once).

#### OIDC group filtering, token expiry, and SAML

This is the 2026-12-10 measurement. The IdP was an Amazon Cognito user pool (Essentials, Pre token generation Lambda `V2_0`) for OIDC and Keycloak 26.8.2 (`start-dev`) on EC2 for SAML. The Access Point user was a local ONTAP UNIX user (uid 30001, gid 30100). Details are in the Hub notes on [OIDC](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/blob/main/docs/en/domains/security-governance/notes/access-point-authorization-layers.md) and [SAML](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/blob/main/docs/en/domains/security-governance/notes/access-point-authorization-layers.md).

- Filtering by group (OIDC)
  - Observation: the Lambda put the group name into `principal_tags.group` under `https://aws.amazon.com/tags` in the ID token. I tried `oidc-allowed` (in the group `ingest-writers`) and `oidc-denied` (in no group) with 3 ways of filtering, 6 runs each. With `aws:RequestTag/group` in the trust policy, the assumption of `oidc-denied` was `AccessDenied` 6/6. With `aws:PrincipalTag/group` in the role identity policy, or a `Deny` on `aws:PrincipalTag/group` in the Access Point policy, the assumption succeeded 6/6 and `CopyObject` was `AccessDenied` 6/6. `oidc-allowed` succeeded 6/6 with every way. Without `sts:TagSession` in the trust policy, even the allowed user got `AccessDenied` 6/6 (control). All 42 files created had uid 30001 and gid 30100, and the OIDC `sub` and group did not appear as the file owner
  - What the specification says: the IAM OIDC condition keys are `amr`, `aud`, `email`, `oaud` and `sub`, and a group cannot be used ([OIDC federation](https://docs.aws.amazon.com/IAM/latest/UserGuide/id_roles_providers_oidc.html), checked 2026-12-10)
  - Judgment: to filter by group, the IdP must pass the group as a session tag (`principal_tags`) and the trust policy must allow `sts:TagSession`. All 3 places to filter worked
  - Next step: choose one place to filter, and when you check a denial, tell apart a failed assumption (trust policy) from a failed `CopyObject` (identity policy, Access Point policy)
- Token expiry
  - Observation: after `exp`, `AssumeRoleWithWebIdentity` still succeeded up to 288 seconds and returned `ExpiredTokenException` at 308 seconds (the same boundary for 3 of 3 tokens, checked at 20-second intervals). An already assumed session (`DurationSeconds=900`) kept succeeding with `CopyObject` 3/3 after the token expired, and returned `ExpiredToken` 3/3 once 900 seconds had passed since the assumption
  - What the specification says: IAM allows a 5-minute grace period after `exp` for clock skew ([OIDC federation](https://docs.aws.amazon.com/IAM/latest/UserGuide/id_roles_providers_oidc.html), checked 2026-12-10)
  - Judgment: the observed boundary (288 to 308 seconds) matches the specified 5 minutes. After a token expires you can still assume the role for 5 minutes, and an assumed session works until the session expires. I do not know whether an assumed session stops when you invalidate the token (for example Cognito `GlobalSignOut`; reason: out of scope)
  - Next step: to cut off a caller, do not rely on the token expiry. Shorten the role session (`DurationSeconds`) or deny in the Access Point policy (a `Deny` worked 6/6; changing the policy during a session was not measured)
- A failed assumption does not appear in CloudTrail
  - Observation: all 101 successful `AssumeRoleWithWebIdentity` events had `userIdentity.type=WebIdentityUser`, and `requestParameters.principalTags` held `{"group":"ingest-writers"}` (87 events) or `{"group":"none"}` (14 events). The failures (at least 18 `AccessDenied` and at least 20 `ExpiredTokenException`) gave 0 events in `lookup-events` for ap-northeast-1 and us-east-1. The `userIdentity.type` of the data events was `AssumedRole`, the OIDC `sub` and so on stayed in `sessionContext.webIdFederationData`, and `principal_tags` did not appear
  - What the specification says: CloudTrail records unauthenticated `AssumeRoleWithWebIdentity` requests, but requests that do not meet the conditions for being considered legitimate may not be recorded ([Logging IAM and AWS STS API calls](https://docs.aws.amazon.com/IAM/latest/UserGuide/cloudtrail-integration.html), checked 2026-12-10)
  - Judgment: the observation does not contradict the description, which is conditional. I do not know under which condition a failure is not recorded
  - Next step: do not monitor failures with CloudTrail management events alone. Use the Cognito logs and the IdP logs together
- Callers using SAML 2.0
  - Observation (3 runs each): `assume-role-with-saml` with a SAMLResponse that has the Role attribute succeeded 3/3 and `CopyObject` succeeded 3/3. Using the same SAMLResponse once more within its validity also succeeded 3/3. A SAMLResponse without the Role attribute returned `InvalidIdentityToken` (`Invalid base64 SAMLResponse`) 3/3. 330 seconds after issuance it returned `ExpiredTokenException` (`Token must be redeemed within 5 minutes of issuance`) 3/3, while the already assumed session still succeeded with `CopyObject` 3/3 after 330 seconds. All 9 files created had uid 30001 and gid 30100, and the SAML NameID did not appear in the files
  - What the specification says: the Role attribute must contain one or more pairs of a role and a provider ([Configure SAML assertions](https://docs.aws.amazon.com/IAM/latest/UserGuide/id_roles_providers_create_saml_assertions.html), checked 2026-12-10). The error message and the reuse of a SAMLResponse are not described (no statement found; pages searched: the same page and `troubleshoot_saml.html`)
  - Judgment: the refusal follows the specification, but `Invalid base64 SAMLResponse` does not point to the cause (the missing Role attribute). Reading it as "the base64 is broken" and suspecting the IdP encoding is a detour. A SAMLResponse can be reused within 5 minutes. After the response without the Role attribute, I did not separate whether the cause was the missing signature, a Role value that is not an ARN, or the settings taking effect, because I fixed all 3 at once
  - Next step: when you get this error, decode the SAMLResponse and look for the Role attribute first. Because a SAMLResponse can be reused, do not keep it in records. I did not measure which of `NotOnOrAfter` of `SubjectConfirmationData` (1 minute) and `Conditions` (5 minutes) is effective (reason: time)
  - Record of the caller: the CloudTrail management event `AssumeRoleWithSAML` appeared 6 times (matching the 6 successes), with `userIdentity.type=SAMLUser`, the NameID in `userName`, and `sAMLAssertionID` and `roleSessionName` in `requestParameters`. The 6 failures gave 0 events. The data events are `AssumedRole`, and the role session name is the only place that shows the user

#### Steps for auditing a UNIX volume with an NFSv4 audit ACE

On a UNIX-security-style volume, an audit ACE of an NFSv4 ACL decides what the ONTAP audit covers, in place of the SMB SACL. Conditions of the measurements: ONTAP 9.19.1P4D3, 2026-12-09 UTC, ap-northeast-1, and a UNIX-style volume (the Access Point user is root).

1. Enable NFSv4 ACLs on the SVM. By default, `v40_features.acl_enabled` and `v41_features.acl_enabled` are both `false`. `nfs4_setfacl` does not work before you enable them (install `nfs4-acl-tools` on the client).

   ```bash
   curl -sk --user fsxadmin -X PATCH "https://<management endpoint>/api/protocols/nfs/services/<SVM UUID>" \
     -H 'Content-Type: application/json' \
     -d '{"protocol": {"v40_features": {"acl_enabled": true}, "v41_features": {"acl_enabled": true}}}'
   curl -sk --user fsxadmin "https://<management endpoint>/api/protocols/nfs/services/<SVM UUID>?fields=protocol"
   ```

2. Enable ONTAP auditing. As in step 5 of the NTFS steps, create the log volume separately with the FSx API (the junction path in these measurements was `/audit_log`). I built the body from the settings that I read back.

   ```bash
   curl -sk --user fsxadmin -X POST "https://<management endpoint>/api/protocols/audit" \
     -H 'Content-Type: application/json' \
     -d '{"svm": {"name": "<SVM name>"}, "enabled": true, "log_path": "/audit_log", "log": {"format": "xml"}, "events": {"file_operations": true}}'
   ```

3. Mount with NFSv4.1 and add the audit ACE to the destination parent. `U` is an audit ACE, `f` and `d` are inheritance to files and directories, and `S` and `F` record successes and failures. I read back the ACE on the parent and the inherited ACE (`U:SF:EVERYONE@:rwadxtTnNcCoy`) on a new file that I created under it.

   ```bash
   sudo mount -t nfs -o vers=4.1 <SVM NFS endpoint>:/<junction> /mnt/v4
   sudo nfs4_setfacl -a U:fdSF:EVERYONE@:rwaDdxtTnNcCoy /mnt/v4/<parent>
   sudo nfs4_getfacl /mnt/v4/<parent>
   ```

4. Run `CopyObject`, `PutObject`, and `GetObject`, then close the log and read it. After I closed the log, the log file (`audit_<SVM name>_D….xml`) became visible 20 to 60 seconds later. NFS reads left 0 records in the audit until I dropped the client page cache (`echo 3 > /proc/sys/vm/drop_caches`), because a read right after a write returns from the cache.

   ```bash
   curl -sk --user fsxadmin -X POST "https://<management endpoint>/api/private/cli/vserver/audit/rotate-log" \
     -H 'Content-Type: application/json' -d '{"vserver": "<SVM name>"}'
   ```

These are the recorded results (under a parent that has the NFSv4 audit ACE; 3 times each, and the NFSv4.1 write as `uid 20001` once).

| Operation | Audit record | `Source` | Principal |
|---|---|---|---|
| S3 `CopyObject`, `PutObject` | `4656 Create Object` (the same form for `CopyObject` and `PutObject`, with no field that tells them apart; no `4663 Write Object` follows) | HTTP | `SubjectUnix Uid=0 Gid=1` (root of the Access Point, numeric) |
| S3 `GetObject` | `4663 Read Object` | HTTP | Same |
| NFSv3 write | `4656 Create Object` and `4663 Write Object` | NFSv3 | `Uid=0 Gid=0` |
| NFSv4.1 write | `4656 Open Object`, `4663 Write Object`, `4658 Close Object` | NFSv4 | `Uid=0`. A write as `uid 20001` shows `Uid=20001 Gid=20100` (numbers, not names) |
| NFS read (after dropping the cache; 6 times over NFSv3 and 3 times over NFSv4.1) | `4663 Read Object` (NFSv4 also adds `4656` and `4658`) | NFSv3, NFSv4 | `Uid=0 Gid=0` |
| All operations under a parent without the audit ACE (S3 and NFS, 3 times each) | 0 records | | |

With the NFSv4 audit ACE, the Access Point `CopyObject`, `PutObject`, and `GetObject` calls (9 of 9) did not get `AccessDenied`. On a UNIX-style volume, unlike the NTFS SMB records, `SubjectUnix` holds the numeric uid and gid and holds no user name. The audit does not show the IAM principal. To remove the log volume, delete the audit configuration first, as with NTFS ([Responding to failures](#responding-to-failures)).

#### Design guidance

| What you want to know | Where to look | What that record does not show |
|---|---|---|
| Which IAM principal copied from which key of which bucket to which key | CloudTrail data events (`userIdentity`, `x-amz-copy-source`, `key`) | The file system user (not even its SID) |
| Which file identity (SID) created and read which path | The ONTAP audit (`Source=HTTP`), only under a parent that has a SACL | The IAM principal, the caller's IP address (`SubjectIP` is an AWS-side address), that the operation was a copy, and the read of the copy source |
| Who opened a file over SMB | The ONTAP audit (`Source=CIFS`) | Operations on the S3 path |

The next two tables summarize, for each kind of identity, what appears in the file and in the records. The first is by kind of Access Point file system user, and the second is by kind of caller identity.

| Access Point file system user | Owner of an ingested file | Principal in the ONTAP audit (S3 path) |
|---|---|---|
| A local user of a workgroup CIFS server (WINDOWS) | `<CIFS server name>\<user name>`, and the group is `<CIFS server name>\None` | SID only. `SubjectUserName` is `Not Present`. |
| An AD domain user (WINDOWS) | `<domain>\<user name>`, and the group is `Domain Users` | SID only. `SubjectUserName` is `Not Present`. |
| An LDAP UNIX user (UNIX) | The uid is the LDAP `uidNumber`, and the gid is the LDAP `gidNumber` (numbers that I read over NFSv3). | I did not measure the audit with an LDAP user (reason: time). With a local UNIX user, the audit shows the numeric uid and gid. |
| A local UNIX user of ONTAP (UNIX) | The uid and gid of the ONTAP unix-user (`localuser1` in the measurements is 30001:30100). | The numeric uid and gid in `SubjectUnix` (`uid=30001 gid=30100`). For root, `Uid=0 Gid=1`. The name does not appear. |

| Caller identity | CloudTrail principal | Does it appear in the file owner and the ONTAP audit? |
|---|---|---|
| An IAM role (including an Identity Center role) | In data events, `userIdentity.type` is `AssumedRole`, and the role ARN and the session name appear. An Identity Center user appears in `onBehalfOf`. | No. The owner and the audit principal are the file system user of the Access Point. |
| An OIDC identity (`AssumeRoleWithWebIdentity`) | The management event is `WebIdentityUser` (`identityProvider`, and `userName` is the `sub`). The data event is `AssumedRole`, and the OIDC identity remains in `sessionContext.webIdFederationData`. | No. The owner and the audit principal are the file system user of the Access Point. |

- The two audit records play different roles, so match them by key and time. CloudTrail placed the log files in S3 9 to 457 seconds after the events (9 to 301 seconds for 36 events on the workgroup server, 10 to 457 seconds for 122 events on the AD-joined SVM). You can read the ONTAP log only after you close it. Each `CopyObject` adds one `GetObject` record (`AWS Internal`) for reading the source, so exclude those records when you count.
- The compatibility table for FSx for ONTAP S3 Access Points lists `PutObjectAcl` as "Not supported" ([Access point compatibility](https://docs.aws.amazon.com/fsx/latest/ONTAPGuide/access-points-for-fsxn-object-api-support.html)). So the ACL of an ingested file comes only from inheritance from the destination parent. Set the ACL on the parent before you ingest. I did not measure whether a later change to the parent ACL reaches files that you already ingested (reason: out of scope).
- The owner of an ingested file and of an implicitly created directory is always the Access Point user. The person who ran the ingest does not appear as the owner, so trace that person in CloudTrail. For per-department viewing, put the viewing group in the parent ACL, and give the Access Point user only the range that the ingest needs. I measured the Modify permission. I did not measure whether a smaller permission is enough for an ingest (reason: time).
- POSIX metadata (`file-owner`, `file-group`, `file-permissions`, `file-mtime`) is not reflected in the owner, the ACL, or the modification time on an NTFS volume. The `HeadObject` response returns the metadata that you passed, not the actual owner of the file, so do not use it to check permissions. `reapply.sh` restores POSIX attributes over NFS, and it does not restore NTFS ACLs and owners ([Re-applying attributes](#re-applying-attributes)).
- Before you remove a volume that has ONTAP auditing enabled and its log volume, delete the audit configuration. When the configuration remained, the deletion of the log volume did not finish, and the deletion of the SVM stopped with `BadRequest` ([Responding to failures](#responding-to-failures)).
- Snapshots, SnapMirror, and ARP are settings of the destination volume. The measurements in this section did not configure them. For the behavior of snapshots and SnapMirror with this code, see "Behavior confirmed in end-to-end runs".

## Approving and rejecting

### How to decide on an approval

An approval is a person's decision that this code may delete. A matching verification of the copies is a supporting signal, not a substitute for that decision. Your organization decides retention and disposal rules, legal requirements, and whether the data is under a legal hold. These are outside the scope of this code.

| Role | What the role decides | Operation in this code |
|---|---|---|
| Data owner | The target folders and days, confirmation that the folders under a legal hold are excluded, and the restore requirements after the move. | Decides the start input (`prefix`, `olderThanDays`, `excludePrefixes`). Makes the approval decision. |
| The person who starts the run | Enters the input correctly. | Runs `start-execution`. Puts their own ARN in `requestedBy`. |
| Approver | Whether the listed content is acceptable to approve. | Runs `send-task-success` or `send-task-failure`. Uses an IAM role different from the starter's. |
| Operations owner | The notification target, the response to alarms, and the entry point for restore requests. | Subscribes to the notification topic and responds to alarms. |
| Audit owner | Checks the approval and deletion records. | Runs `tools/verify_approval_chain.py` with the role that you set in `AuditPrincipalArn`. |

The approver checks the following items in the notification and the manifest (`manifests/<runId>.json`). The manifest holds the selection rule (`selectionRule`) and each file's modification time (the last access time when ONTAP returned it).

| What to look at | What to decide |
|---|---|
| The count and the total size | Is it in the range that you expected? Reject it if the order of magnitude is wrong. |
| The key prefixes | Are they only the target folders? Do they include data under a legal hold? |
| The last modification or last access dates | Do they match the selection rule (`olderThanDays`)? |
| The storage class and the minimum storage duration | Can you accept the class that was chosen and its minimum storage duration (90 or 180 days)? |
| Whether a second copy exists | If not, after the deletion the object in the archive bucket is the only copy. Can you accept that? |
| Whether any file is larger than 50 GiB | If so, this code cannot restore it to the Access Point. Is retrieval from the bucket enough? |
| The backup retention | For a deletion approval, the notification contains one sentence that tells you to check the backup retention. Check, before the deletion, whether a backup exists. |

Approval is a CLI operation. If the data owner does not use the CLI, the owner reviews the list and approves in a ticket or similar, and an operations owner who has the approving IAM role runs `send-task-success`. In this case, `approver` is the ARN of the operations owner who ran it, so keep the record of the data owner's decision somewhere else, such as the ticket. You can put the ticket number in `reference` (in the `send-task-success` command under "Approval commands").

### Approval commands

The approval notification does not contain the token. The token is in a Systems Manager Parameter Store SecureString (`/<stack>/approvals/<runId>`). The `<runId>` is in the notification subject (`Approval needed: archive run <runId>`). An approver must have permission to read that parameter and the `states:SendTaskSuccess` permission.

The notification contains the selection rule, the storage class and its minimum storage duration, the sizes in human-readable form, and the SHA-256 of the manifest. The execution state keeps the digest of the manifest at the time the run wrote it. If the stored manifest differs from that digest when this code records the approval, it approves nothing and returns `MANIFEST_CHANGED`. The SHA-256 in the notification lets the approver compare it with the digest of a manifest that the approver downloaded, for example with `aws s3api get-object`.

```bash
TOKEN=$(aws ssm get-parameter --name /<stack>/approvals/<runId> --with-decryption --query Parameter.Value --output text)
aws stepfunctions send-task-success --task-token "$TOKEN" \
  --task-output "{\"approved\": true, \"approver\": \"$(aws sts get-caller-identity --query Arn --output text)\", \"reference\": \"<ticket number or other record of the data owner's consent>\"}"
# Reject:
aws stepfunctions send-task-failure --task-token "$TOKEN" --error Rejected --cause "<reason>"
```

`reference` is optional and is a string of 256 characters or fewer. It goes into the ledger (`approvalReference`) and `manifests/<runId>-approval.json`. When `ApprovalSigning=true`, it also goes into the signed record. If you rewrite the ledger value of a `reference` that is in the signed record, verification fails. A value that is not a string, or that exceeds 256 characters, returns `INVALID_REFERENCE`, and this code approves nothing.

After an approval, the `approval` function compares `approver` with `requestedBy` from the start (`RequireSeparateApprover=true`, the default). If they are the same principal, the function approves nothing and ends with `APPROVAL_REFUSED`. It treats the ARN of a role and the ARN of a session of that role as the same principal. If they differ, the function marks each listed file `APPROVED` in the ledger and records `approvedBy`, `approvedAt`, and the execution ARN. The `delete` function deletes only files that carry this record. Even if you call the function directly, it does not delete a file that has no approval record.

Both `approver` and `requestedBy` are values that the caller reports. The comparison of the starter and the approver compares two reported values. It is not a mechanism that forces a different principal to approve, and this document does not claim that it is. The ledger's `deletedBy` comes from the ledger's `approvedBy`. The `userIdentity` of the CloudTrail events `StartExecution` and `SendTaskSuccess` shows who actually started and approved. To guarantee separation of duties per principal, use different IAM roles to start and to approve. Do the after-the-fact control by matching against CloudTrail (see "Matching against CloudTrail").

### Scope of an approval and handling of the task token

The `delete` function deletes only an item that meets all 3 conditions. The ledger status is `APPROVED`. The `approvalExecutionArn` equals the ARN of the calling execution (`claim`). The `approvedAt` is within `ApprovalValidityHours` (default 24 hours). If you stop an execution after approval, `APPROVED` items remain. The `approvalExecutionArn` of such an item does not match the `claim` of another execution, so a direct call of the `delete` function returns `NOT_APPROVED`. An approval past its period is treated the same way. `reconcile` returns the remaining items to `VERIFIED`. If you pass the ARN of the stopped execution itself (it is in the ledger) as `claim`, the function rejects the call unless that execution is `RUNNING`. It also rejects the call when it cannot read the execution's state.

This code deletes the task token in these situations. When an approval is accepted, and when an approval from the same principal as the starter is rejected (both in the `approval` function). After an approval is rejected, times out, or the execution fails (the `summarize` function for archive, the `ingest` function for ingest). If an execution does not get that far and a token remains, the `watchdog` function deletes it after the approval timeout plus 1 hour. The Parameter Store parameter that holds the token is encrypted with the stack's customer managed KMS key (the output `ApprovalTokenKeyArn`).

The token is also in the input of the Step Functions execution (the payload that `RequestApproval` passes to the Lambda function), not only in Parameter Store. I did not check whether the token remains in the execution history (`GetExecutionHistory`). If it does, a principal that has `states:GetExecutionHistory` can read the token without any Parameter Store or KMS permission. IAM allows only `*` as the resource for `states:SendTaskSuccess` and `states:SendTaskFailure` ([Step Functions authorization reference](https://docs.aws.amazon.com/service-authorization/latest/reference/list_awsstepfunctions.html), checked 2026-11-26), so the permissions are not limited to the executions of this state machine. Whoever holds the token can approve that execution. For this reason, a role that is not an approver must not have `states:GetExecutionHistory`, in addition to `states:SendTaskSuccess` and `states:SendTaskFailure`.

### Example roles for the approver and the starter

The order of creation matters. Create the audit role before the deployment, because you pass its ARN as `AuditPrincipalArn` and the key policy names it. Create the `kms:Decrypt` statement of the approver's role after the deployment, because the `ApprovalTokenKeyArn` in `Resource` is in the stack outputs after the deployment. In the first version of the statement, you can set `Resource` to `key/*` (all KMS keys in the account) and narrow it with a `kms:ViaService` condition. When the outputs are available, replace it with `ApprovalTokenKeyArn`. In the check of 2026-12-08, I created the approver's role and the starter's role separately, assumed them in separate sessions of the same account, and ran the flow.

This is an example IAM policy for the approver's role. Do not attach `StartExecution` to this role.

```json
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Sid": "ReadApprovalToken",
      "Effect": "Allow",
      "Action": "ssm:GetParameter",
      "Resource": "arn:aws:ssm:<region>:<account>:parameter/<stack>/approvals/*"
    },
    {
      "Sid": "DecryptApprovalToken",
      "Effect": "Allow",
      "Action": "kms:Decrypt",
      "Resource": "<ApprovalTokenKeyArn>",
      "Condition": {"StringEquals": {"kms:ViaService": "ssm.<region>.amazonaws.com"}}
    },
    {
      "Sid": "ReportApproval",
      "Effect": "Allow",
      "Action": ["states:SendTaskSuccess", "states:SendTaskFailure"],
      "Resource": "*"
    }
  ]
}
```

This is an example for the starter's role. It explicitly denies approving and reading the token.

```json
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Sid": "StartArchiveRuns",
      "Effect": "Allow",
      "Action": "states:StartExecution",
      "Resource": ["<ArchiveStateMachineArn>", "<RestoreStateMachineArn>"]
    },
    {
      "Sid": "NeverApproveOrReadTheToken",
      "Effect": "Deny",
      "Action": ["states:SendTaskSuccess", "states:SendTaskFailure", "states:GetExecutionHistory"],
      "Resource": "*"
    },
    {
      "Sid": "NeverReadApprovalTokens",
      "Effect": "Deny",
      "Action": "ssm:GetParameter",
      "Resource": "arn:aws:ssm:<region>:<account>:parameter/<stack>/approvals/*"
    }
  ]
}
```

Do not assign the approver role and the starter role to the same person at the same time. In an organization where one person can use both roles, only the organization's own procedure (separating the request from the approval) keeps the two duties apart.

## Tamper detection for approval records

The ledger and the manifests are data that any principal with write access to the table or the bucket can change. If someone changes who approved, or what a file's checksum is, the `delete` function follows the change. With `ApprovalSigning=true` (the default), this code signs each accepted approval with an AWS KMS asymmetric key, chains it to the previous signature, and has the `delete` function verify the signature before it deletes. The design extends two published mechanisms. [CloudTrail log file integrity validation](https://docs.aws.amazon.com/awscloudtrail/latest/userguide/cloudtrail-log-file-validation-intro.html) signs an hourly digest file, and each signature includes the signature of the previous digest ([custom validation](https://docs.aws.amazon.com/awscloudtrail/latest/userguide/cloudtrail-log-file-custom-validation.html)). With [AWS KMS asymmetric signing](https://aws.amazon.com/blogs/security/digital-signing-asymmetric-keys-aws-kms/), the key policy decides who can sign, and CloudTrail records each call to [Verify](https://docs.aws.amazon.com/kms/latest/APIReference/API_Verify.html). The mechanism detects changes. It does not prevent them. This code does not use retention settings such as S3 Object Lock.

### What is signed, who signs, and who verifies

When the `approval` function accepts an approval (after it checks the approver, and before it marks any item `APPROVED`), it builds a canonical JSON payload (keys in ascending order, no whitespace, UTF-8, no floating-point numbers). It then signs the SHA-256 of that payload with the stack's key (`ECC_NIST_P256`, `ECDSA_SHA_256`). The payload holds `version`, `runId`, `executionArn`, `approver`, `requestedBy`, `manifestKey`, and `prevSignature`. It also holds `approvedAt` (the same value that goes into the ledger), `manifestSha256` (the SHA-256 of the bytes of the stored manifest), and `items` (the key, size, ETag, sha256, and crc64nvme exactly as in the ledger, in key order). The record `manifests/<runId>-approval-signed.json` holds the payload, `payloadSha256`, the base64 `signature`, `keyId`, and `signingAlgorithm`. Each approved ledger item gets `approvalSigKey` and `approvalPayloadSha256`.

`prevSignature` is the signature at the head of the chain, which is the ledger item `#CHAIN`/`head`. This code moves the head with a conditional update that requires the previous signature, so two concurrent approvals never point at the same previous signature. The side that loses reads the new head and signs again, at most 10 times. When the attempts run out, the approval fails and nothing becomes `APPROVED`. A retry of the same approval (Step Functions retries the task) reuses a record only when it comes from the same execution and the same approver, and treats it as the record that the first attempt wrote. The approval of a run that you resume with the same `runId` does not rewrite the earlier record. This code appends it to the same chain as the record of the next round, `manifests/<runId>/resume-<n>-approval-signed.json` (`n` starts at 2; the limit is in [Recovering an interrupted deletion](#recovering-an-interrupted-deletion)). The manifest of that round also does not overwrite the manifest of the first round, `manifests/<runId>.json`. This code writes it to `manifests/<runId>/resume-<n>.json` (the item list is in `resume-<n>-items.json` at the same place), and `manifestKey` in the record points to it. A `runId` never contains `/`, so no other run writes to this key.

| Operation | Principal | How it is enforced |
|---|---|---|
| `kms:Sign` | Only the role of the `approval` function. | The key policy. The account root statement does not include `kms:Sign` and `kms:CreateGrant`. However, a principal that is allowed `kms:PutKeyPolicy` can rewrite the key policy and allow signing (see the "Key management" row of this table). |
| `kms:Verify` and `kms:GetPublicKey` | The role of the `delete` function, the role of the `ingest` function when you deploy ingest (it has no `kms:Sign`), and `AuditPrincipalArn` if you set it. | The key policy, and the same permissions in the role's IAM policy. |
| Key management | The account root (including changing the key policy with `kms:PutKeyPolicy` and scheduling deletion with `kms:ScheduleKeyDeletion`). | CloudTrail records `PutKeyPolicy` and `ScheduleKeyDeletion`. |

Before `DeleteObject` (after the claim and validity checks), the `delete` function reads the record that the item points to. It recomputes the digest from `payload`, calls `kms:Verify` with the stack's key ID (it does not use the `keyId` in the file, because someone can rewrite it), and compares the ledger item with the signed item. The fields it compares are `approvedBy`, `approvedAt`, the execution ARN, `requestedBy`, size, ETag, and the checksums. If the record is missing, `kms:Verify` fails (or cannot be reached), or any value differs, the function returns `NOT_APPROVED` (status `approval signature invalid`) and deletes nothing. With `ApprovalSigning=false`, the stack creates no key, and the `delete` and `ingest` functions do not verify signatures.

Cost: one asymmetric KMS key, one `Sign` for each approval, and one `Verify` for each file that the `delete` function is asked to delete (the function caches a verified record within one invocation, and one invocation handles one file). This document does not state unit prices. Check the Region and the date, and take the prices from [AWS KMS pricing](https://aws.amazon.com/kms/pricing/). What I confirmed on AWS is in "Approval signature results" under "Measurement records".

### Signing key storage

The signing key remains after you delete the stack (`DeletionPolicy: Retain` and `UpdateReplacePolicy: Retain`). If the key were deleted, you could no longer verify the signature records that remain in the archive bucket with `kms:Verify`. Five points apply to the signing key.

- The monthly charge for the key continues. AWS KMS charges 1 US dollar per month for one key, prorated by the hour, and an asymmetric key costs the same. Signing and verification requests are charged separately ([AWS KMS pricing](https://aws.amazon.com/kms/pricing/), checked 2026-12-08; prices change, so check the Region and the date). A key that is scheduled for deletion is not charged (same page).
- The alias (`alias/<stack>-approval-signing`) is deleted together with the stack. Before you delete the stack, write down the key ID from the output `ApprovalSigningKeyArn`. After the deletion, look in the output of `aws kms list-keys` for the key whose description is `Signs the <stack> approval records`.
- An update that sets `ApprovalSigning` to `false` also leaves the key. AWS documents that `Retain` also applies when a stack update removes a resource from the stack ([DeletionPolicy attribute](https://docs.aws.amazon.com/AWSCloudFormation/latest/UserGuide/aws-attribute-deletionpolicy.html), checked 2026-12-08). On AWS, the update from `true` to `false` deleted the alias and kept the key, and the update from `false` to `true` created a new key (2026-12-08, one run, confirmed in the stack events).
- If you switch `ApprovalSigning` from `true` to `false` and back to `true`, this code refuses every ingest that you approved before the switch. The `delete` and `ingest` functions call `kms:Verify` with the key in the function's environment variable, which is the stack's current key. They do not use the `keyId` in the signature record (I read the implementation to confirm this). On AWS, all 10 files of 2 ingest runs that I approved before the switch ended `NOT_APPROVED` with reason `APPROVAL_SIGNATURE_INVALID` (`kms:Verify failed: KMSInvalidSignatureException`, 2026-12-08). I derived the refusal of an archive `delete` by reading the same verification code, and I did not observe it on AWS. Switch only when no run waits for approval. After the switch, approve again any approved ingest or deletion that has not run yet (use `reconcile` and `resume` for an archive, and a new `runId` for an ingest). I did not check whether the old key verifies the records from before the switch.
- When you no longer need the key, schedule its deletion with `aws kms schedule-key-deletion --key-id <key ID>`, after the retention period of the approval records ends.

Right after the deployment, get the public key and store it in a place separate from the archive bucket (for example an audit account). With the public key, you can still verify the records with `tools/verify_approval_chain.py --offline-public-key` after the key is gone.

```bash
aws kms get-public-key --key-id alias/<stack>-approval-signing --query PublicKey --output text > approval-key.b64
```

### Running the audit tool

`tools/verify_approval_chain.py` lists every `*-approval-signed.json` and every `resume` round key (`<runId>/resume-<n>-approval-signed.json`), and walks them in the order of the chain (each record holds the signature of the record before it in `prevSignature`; the first record has an empty `prevSignature`). It does not sort them by `approvedAt`. A concurrent approval takes its `approvedAt` first and then updates the head of the chain with a condition, so two approvals a few milliseconds apart can be chained in the opposite order to their times. The tool appends a record that the walk does not reach (a fork, a gap, or an edited `prevSignature`) last, in time order, and reports a `BREAK` for its `prevSignature`. For each record, it checks the following.

- The signature verifies.
- `prevSignature` equals the signature of the previous record.
- The last signature equals the head of the chain in the ledger.
- The `manifestSha256` that the tool recomputes from the manifest that `manifestKey` of the record points to equals the value in the record. For the first round, the manifest is `manifests/<runId>.json`. For a `resume` round, it is `manifests/<runId>/resume-<n>.json`. Each round is checked against its own manifest, so a `resume` does not cause a `BREAK` on an earlier round.
- For the files that the record lists, the size, ETag, and checksums of the ledger item equal the values at signing. A `BREAK` happens if the ledger item is gone, if it has no size or ETag, or if a value differs. For an item that you approved again in a later round, the tool compares it with the record of the later round. An item that belongs to no record is also a `BREAK`. The tool does not compare `approvedBy`, `approvedAt`, the execution ARN, `requestedBy`, and `reference` (the `delete` function does).

For each record, the tool prints one line, `OK` or `BREAK`, and it exits with code 1 if any record is broken. It needs `s3:GetObject` and `s3:ListBucket` on the archive bucket, `dynamodb:GetItem` on the ledger (one call for each file that the records list: 1,000 calls for 1,000 files), and `kms:Verify` (not needed with `--offline-public-key`).

How to read the output (the wording of the output is that of `tools/verify_approval_chain.py`):

| Output | Meaning | What to look at |
|---|---|---|
| `OK    <runId> <approval time> approver=... files=<count>` (one for each record), and a final `OK    chain head matches the last record (<N> records)` | The signatures, the chain, the manifests, and the ledger values of all records match, and the last signature equals the head of the chain. | Nothing. |
| `BREAK <runId> ...: manifest differs from manifestSha256` | The manifest that the record points to differs from the one at the approval. | A rewrite or replacement of that manifest. However, for a run that you resumed before the change that separates the manifests by round, the record of the first round points to the overwritten manifest and produces this `BREAK`. That record cannot be repaired, because this code cannot restore the manifest that the resume overwrote. |
| `BREAK <runId> ...: prevSignature is not the signature of the record before it` | In the order of the chain, the record does not point to the signature of the record before it. | A missing record, a replaced record, or a fork. With the version that walks the chain, approvals a few milliseconds apart do not cause this by themselves. |
| A `BREAK` for a ledger value (the item is gone, the size or ETag is missing, a value differs, or the item belongs to no record) | Someone rewrote the ledger item after the approval. | The ledger item and the signed record. |

```bash
python3 tools/verify_approval_chain.py \
  --bucket <ArchiveBucketName> --table <LedgerTableName> --key-id alias/<stack>-approval-signing
# without a kms:Verify call, from the public key:
aws kms get-public-key --key-id alias/<stack>-approval-signing --query PublicKey --output text > approval-key.b64
python3 tools/verify_approval_chain.py \
  --bucket <ArchiveBucketName> --table <LedgerTableName> --offline-public-key approval-key.b64
```

### Matching against CloudTrail

The signature protects the ledger and the manifests, not people. The following checks connect the records to what CloudTrail saw.

1. Use a trail that records the `SendTaskSuccess` management events and the S3 data events of the Access Point, and turn on log file integrity validation.
2. Run `aws cloudtrail validate-logs --trail-arn <trail> --start-time <t>` on a schedule.
3. Compare the `approvedBy` in the ledger with the `userIdentity` of the `SendTaskSuccess` event of the same execution.
4. Make the following two comparisons, each on its own.
   - Compare the number of `DELETED` items in the ledger with the number of `DeleteObject` events by the role of the `delete` function.
   - Compare the number of signed records with the number of `kms:Sign` events by the role of the `approval` function.

### When the signature check fails

When `kms:Verify`, reading the signature record, or `states:DescribeExecution` fails temporarily (throttling, 5xx), this code does not attempt the deletion and retries (starting at 10 seconds and doubling, at most 5 times). A file whose retries run out stays `APPROVED`, and `FilesStuckDeletingAlarm` goes off. This case differs from `NOT_APPROVED` (status `approval signature invalid`), which happens when the signature does not match (the record is missing or was rewritten). In the second case, this code marks the item `approvalCheck=INVALID`, counts it in `approvalSignatureInvalid` in the result file and in the metric `ApprovalSignatureInvalid`, and `ApprovalSignatureInvalidAlarm` goes off. When this alarm goes off, run `tools/verify_approval_chain.py` before you use `resume`. Ingest items do not get the `approvalCheck=INVALID` mark (only `delete` sets it). An ingest item whose signature did not match does not make `ApprovalSignatureInvalidAlarm` go off (this comes from reading the implementation, and I did not observe on a real environment that the alarm stays silent). You find failures of ingest in `notCopied` of the result and in `IngestNotCopiedAlarm`. After you switch `ApprovalSigning`, this code refuses every item that you approved before the switch in this way ([Signing key storage](#signing-key-storage)). The ledger item stays `INGEST_APPROVED` with no reason, so read the cause in the execution output and in the `ingest` function log (`kms:Verify failed`).

### What the signature cannot detect

- A principal that can act as the role of the `approval` function can call `kms:Sign` and sign a new valid record.
- If someone deletes the whole account, the records, the ledger, and the key disappear together.
- You find a change at the next `delete` call for that file or at the next audit, not at the time of the change.
- `approver` and `requestedBy` are values that the caller reports. The signature fixes those values but does not prove that they are true.
- If someone deletes the item at the head of the ledger chain, this code accepts the next approval and deletes that file, because the `delete` function does not check that the chain is continuous. The `prevSignature` of that record is empty, and only the audit tool reports `BREAK`.
- The approval signature does not fix the existence of a copy. The check just before a deletion (stage 8 in "Processing flow") examines whether the copy exists and matches.
- With `EnableArchiveVersioning=false` (the default), you cannot restore a signature record that someone overwrote or deleted from the archive bucket. If you need to recover a record after the signature check detects a change, turn on versioning.

## Operation and production rollout

### Access Point policy to attach after deployment

This stack does not create an Access Point (it takes an existing one as a parameter), and it does not manage the Access Point's policy. You attach the policy after the deployment. The script builds, from the role ARNs in the stack outputs, a policy that allows `s3:DeleteObject` to the role of the `delete` function only and `s3:PutObject` to the restore role only. If you deployed ingest, the two ingest roles in the outputs are also included (the function reads and lists, and the state machine writes).

In the same account, I confirmed that a run passes with the stack's IAM roles alone, without a policy (see "Behavior confirmed in end-to-end runs"). So this policy is not required to make this code run. It is an additional restriction that narrows permissions. However, a policy that has only Allow statements does not deny operations that IAM allows to other principals that the policy does not name. I did not measure whether another role in the same account (one that has `s3:*`, for example) can call `DeleteObject` through the Access Point. In production, limit the principals that can use the Access Point with IAM policies, service control policies, and the Access Point policy.

```bash
aws cloudformation describe-stacks --stack-name <stack> --query 'Stacks[0].Outputs' > outputs.json
python3 tools/render_access_point_policy.py --outputs outputs.json \
  --access-point-arn arn:aws:s3:<region>:<account>:accesspoint/<name> > ap-policy.json
aws s3control put-access-point-policy --account-id <account> --name <name> --policy file://ap-policy.json
```

If the Access Point already has a policy, this command overwrites it. Merge the existing statements before you attach the new policy. When you start to use ingest (when you set `IngestSourceBucketName`), regenerate the policy so that it includes the ingest roles, and attach it again.

### Fargate image

Build a Fargate image only when you process files larger than 5 GiB. Build it from the repository root, push it to your own ECR repository, and specify it in `FargateImageUri`. If you are in the code directory (where step 1's `cd` took you), go back to the root first.

```bash
cd <repository root>
docker build --platform linux/arm64 \
  -f solutions/data-lifecycle/archive-verify-delete/fargate/Dockerfile -t <ecr-repo>:<tag> .
aws ecr describe-images --repository-name <repository> --image-ids imageTag=<tag> \
  --query 'imageDetails[0].imageDigest' --output text   # after the push, get the digest
```

The task from this image writes the checksums of files over 5 GiB to the ledger, and the values it writes are the basis for the deletion. Follow these points.

- Use `FargateImageUri` in the form `<repository URI>@sha256:<digest>`. A tag can be moved to another image. If you specify a tag, make the tags in the ECR repository immutable. The template accepts only a reference that has a tag or a digest.
- The Dockerfile pins the base image by digest, and pins the Python dependencies, including transitive ones, by version and hash (`pip install --require-hashes --no-deps`). The update procedure is in the comments at the top of `fargate/Dockerfile` and `fargate/requirements.txt`.
- When you update the base image or a dependency, or change `shared/archive_verify/`, rebuild and push the image, and update `FargateImageUri`.

### Deployment and operating prerequisites

The following table lists the AWS-side conditions that must hold for this code to run. Use it as a checklist when you change the template or move this code to another mechanism. The column "How this code handles it" shows how this code meets each condition.

| # | Condition | Symptom when it is not met | How this code handles it |
|---|---|---|---|
| 1 | With `selection=ATIME`, the role of the archive state machine can invoke the ONTAP REST function. | The selection step fails. | This code attaches `lambda:InvokeFunction` to the role. |
| 2 | The ONTAP REST function can handle the certificate of the FSx for ONTAP management endpoint. A public CA did not sign this certificate. | Always verifying TLS fails with `CERTIFICATE_VERIFY_FAILED`. | The parameter `OntapVerifySsl` (default `false`). While it is `false`, this code sends the ONTAP credentials over a connection that does not authenticate the other side (the path is inside the VPC). |
| 3 | A duplicate restore request counts as a restore in progress. A duplicate request returns HTTP 409 `RestoreAlreadyInProgress`, and the Step Functions SDK integration returns it as `S3.S3Exception`. | A `Catch` that names `S3.RestoreAlreadyInProgressException` does not match, and the file fails. | This code catches `S3.S3Exception` and goes to the wait for completion. |
| 4 | The state machine role can configure the log destination. | The deployment fails with `The state machine IAM Role is not authorized to access the Log Destination`. | This code attaches `logs:CreateLogDelivery` and related actions to the role. |
| 5 | The `delete` and `restore` functions have `s3:ListBucket`. Without it, `HeadObject` on a key that does not exist returns 403 instead of 404. | A retry after a deletion, and `reconcile`, fail with 403. | This code allows `s3:ListBucket` in both IAM and the Access Point policy. |
| 6 | A CloudWatch alarm can publish to a topic that is encrypted with KMS. Both the key policy and the topic policy must allow `cloudwatch.amazonaws.com`. | The alarm notification fails with `CloudWatch Alarms is not authorized to perform: SNS:Publish`. | This code puts a statement in both the key policy and the topic policy. |
| 7 | The state machine role has `events:PutRule` and the other permissions that an `ecs:runTask.sync` state needs. Even when you do not use Fargate (`FargateImageUri` is empty), the definition contains this state, so CloudFormation checks it at creation. | The deployment fails with `is not authorized to create managed-rule`. | This code places the permission outside the `UseFargate` condition. |
| 8 | For an Access Point on an SVM that has joined Active Directory, the data operations reach the AD domain controller. | If the domain controller is unreachable, after about 3 to 5 minutes `ListObjectsV2`, `GetObject`, and `PutObject` on the Access Point fail with `InvalidBucketState` ("The request is not valid for the current state of the bucket"), not `AccessDenied`. `HeadBucket` alternates between success and `409 Conflict` (ONTAP 9.19.1P4D1, observed twice). After I restored the rule, the Access Point recovered within 5 minutes. On another file system (ONTAP 9.19.1P4D3, 2026-12-09, once), the failures started 65 seconds after I deleted the rule, and after I restored it, `CopyObject` and `PutObject` kept failing intermittently for up to about 18 minutes. | This code has no special handling. Keep the route (the security group) to the domain controller. A successful `HeadBucket` is not evidence that the domain controller is reachable. |

### Pre-production checklist

Work through the following table, in order, before you use `dryRun=false` on a production volume. Replace the parameter names and the `<stack>` and `<runId>` placeholders in the commands with the values of your environment. An expected value that is marked "not measured" is a value that I did not measure with this code. Check it before you go on. The "Applies to" column says whether a row is needed for archive, for ingest, or for both. If you use only ingest, you can skip the "Archive" rows. If you use only archive, you can skip the "Ingest" rows.

#### Connections and permissions

| Item | Applies to | How to check | Expected result | What to do if it fails |
|---|---|---|---|---|
| The `NetworkOrigin` and state of the Access Point | Both | `aws fsx describe-s3-access-point-attachments --query 'S3AccessPointAttachments[].{Name:Name,Lifecycle:Lifecycle,Vpc:S3AccessPoint.VpcConfiguration.VpcId}'` | The `Lifecycle` of your Access Point is `AVAILABLE`, and `Vpc` is `null` (internet origin). With a VPC origin, the Lambda functions and Step Functions that call from outside a VPC are rejected (this is from AWS documentation. I did not measure a run of this code with a VPC origin. Reason: out of scope). | `NetworkOrigin` is fixed when you create the Access Point. Create an Access Point with an internet origin, and replace `AccessPointAlias` and `AccessPointArn`. |
| The file system user of the Access Point | Both | `aws fsx describe-s3-access-point-attachments --query 'S3AccessPointAttachments[].{Name:Name,Identity:OntapConfiguration.FileSystemIdentity}'`. Read the `Type` of `Identity` (`UNIX` or `WINDOWS`) and the `Name` of `UnixUser` or `WindowsUser`. | You have already chosen UNIX root, a non-root user, or a Windows user in [Access Point file system user](#access-point-file-system-user). With a non-root user, a file that the user has no permission to delete stays in `DELETING` (measured with `pcuser` in "Measurement records"). | The user is fixed when you create the Access Point. Create the Access Point again. |
| Whether the Access Point policy blocks other principals | Both | After you attach the policy, run `aws s3api delete-object --bucket <AccessPointAlias> --key <test key>` on one test file, with a role in the same account that is not part of this stack and has `s3:*`. Do not do this on a production file. | `AccessDenied` (not measured. Reason: time. "Measurement records" goes only as far as "a run passes without a policy"). | If it succeeds, an Allow-only policy does not stop other principals. Add a `Deny` statement (`aws:PrincipalArn` with `ArnNotEquals`), and confirm again that the stack's role succeeds and another role gets `AccessDenied`. |
| The approver's role and the starter's role are separate in IAM | Both | `aws iam simulate-principal-policy --policy-source-arn <starter's role> --action-names states:SendTaskSuccess ssm:GetParameter --resource-arns '*'`. Run the same command for the approver's role with `states:StartExecution`. | The starter's role is not allowed `states:SendTaskSuccess`. The approver's role is not allowed `states:StartExecution`. | Separate the permissions. If you cannot, tell the approver that `approver` and `requestedBy` are reported values, and match them afterward with the `userIdentity` in CloudTrail. |
| The permissions of the ONTAP credentials | Archive | The user in the secret is not an administrator. It is a user of a REST role that allows only read access to the files of the target volume (`security login rest-role create -role <role> -api "/api/storage/volumes/<volume-uuid>/files" -access readonly -vserver <svm>`). | A dry run with `selection=ATIME` and `maxFiles` set to 1 passes (I did not measure the behavior with this role. Reason: time). | If it does not pass, read the denied API in the `ontap_rest` log and decide the smallest set of permissions to add to the role. If you decide to use an administrator user, show the approver the reason and the scope. |
| Verifying the certificate of the ONTAP management endpoint | Archive | Read the value of `OntapVerifySsl`. When it is `false`, check the outbound rules of `OntapRestSecurityGroup`. | While it is `false`, outbound traffic goes only to port 443 of the ONTAP management endpoint and to the routes for AWS services. The configuration that verifies the certificate (`true`) is unusable with the current deployment (the function reads a certificate from the environment variable `ONTAP_CA_CERT_PATH`, but the template has no setting that passes a certificate. Not measured. Reason: out of scope, because the template has no setting that passes a certificate, so there is nothing to measure). | Narrow the outbound rules. If you need verification, add a change that passes the certificate to the function, and first check that it works with the FSx for ONTAP certificate. |
| Allowing inbound traffic to the ONTAP management endpoint | Archive | Get the ID with `aws cloudformation describe-stack-resources --stack-name <stack> --logical-resource-id OntapRestSecurityGroup --query 'StackResources[0].PhysicalResourceId'`, and check that an inbound rule of the security group on the FSx for ONTAP network interfaces allows port 443 from that ID. | The rule exists. A dry run with `selection=ATIME` and `maxFiles` set to 1 passes. | Add the rule. While runs fail with a timeout, do not keep rerunning them (do not add to the count of failed authentications on the ONTAP side). |
| Network routes | Archive (Fargate: both) | Check where `ontap_rest` and Fargate can connect, as described in [Network prerequisites](#network-prerequisites). Confirm that `ontap_rest` is not in a public subnet. | A dry run with `selection=ATIME` and `maxFiles` set to 1 passes, and so does a dry run that includes one file larger than 5 GiB. | Add a route (NAT or VPC endpoints). A Lambda function in a public subnet has no route to the internet. |
| Versioning of the archive bucket | Both | `aws s3api get-bucket-versioning --bucket <ArchiveBucketName>` | `Enabled` if `EnableArchiveVersioning=true`, and `Suspended` if `false` (the default) (2026-12-08, once, with `false`). In a `Suspended` bucket, `DeleteObject` adds a `null` delete marker and keeps no earlier version. | If you want to be able to recover the signature records and the copies from an overwrite or a deletion, set `EnableArchiveVersioning=true` and update the stack. |
| ACL of the parent directory for the ingest (NTFS style) | Ingest | Read `icacls \\<SVM DNS name>\<share name>\<parent>` from Windows, or the ONTAP REST endpoint `/api/protocols/file-security/permissions/<SVM UUID>/<URL-encoded path>`. | The Access Point user (or its group) has an ACE with the Modify permission and inheritance (`(OI)(CI)`). The owner of an ingested file is the Access Point user, and the ACL is inherited from the parent (ONTAP 9.19.1P4D3, 2026-12-09, workgroup and AD-joined, 3 or more times each). | If an ingest fails with `AccessDenied` and creates nothing, add the Access Point user to the parent ACL. On a workgroup server where `icacls /grant` fails with a translation error, write the DACL by passing the SID directly ([Applying permissions and auditing to ingested files](#applying-permissions-and-auditing-to-ingested-files)). |
| ONTAP auditing (NTFS style) | Ingest | Read `curl -sk --user fsxadmin "https://<management endpoint>/api/protocols/audit?svm.name=<SVM name>&fields=*"` and the SACL of the parent with ONTAP REST. | `enabled` is `true`, `events.file_operations` is `true`, and `log_path` is a log volume at a junction path. Under a parent that has a SACL, `CopyObject` is recorded as 4656 (Create Object) with `Source=HTTP` and a SID only. Under a parent without a SACL, there are 0 records (ONTAP 9.19.1P4D3, 2026-12-09, 3 or more times each). | If there is no record, check the SACL of the parent, whether the audit is `enabled`, and whether you closed the log. Create the log volume separately ([Applying permissions and auditing to ingested files](#applying-permissions-and-auditing-to-ingested-files)). |
| An LDAP UNIX user (UNIX style; ns-switch and cache) | Ingest | `curl -sk --user fsxadmin "https://<management endpoint>/api/name-services/ldap?svm.name=<SVM name>&fields=*"`, `curl -sk --user fsxadmin "https://<management endpoint>/api/svm/svms/<SVM UUID>?fields=nsswitch"`, and `aws fsx describe-s3-access-point-attachments --query 'S3AccessPointAttachments[].[Name,Lifecycle,LifecycleTransitionReason.Message]'` | The `schema` of the LDAP configuration is `RFC-2307`, `servers` and `base_dn` are your LDAP, and both `passwd` and `group` of ns-switch contain `ldap`. The Access Point that you created with the name is `AVAILABLE`. The owner of an ingested file is the LDAP `uidNumber` and `gidNumber` (ONTAP 9.19.1P4D3, 2026-12-09, 3 or more times). After I stopped LDAP, data operations of an already resolved user continued for 32 minutes 25 seconds (96 of 96), but a change of `uidNumber` did not take effect. | Read a `FAILED` state in the order of the name, the LDAP configuration, and ns-switch ([How to read an LDAP Access Point that becomes FAILED](#how-to-read-an-ldap-access-point-that-becomes-failed)). If you change `uidNumber` in operation, check the change by the file owner. I did not measure a way to make it take effect. |
| The trust policy when the caller is an OIDC identity | Ingest | `aws iam get-role --role-name <role name> --query Role.AssumeRolePolicyDocument`, and `aws s3control get-access-point-policy --account-id <12 digits> --name <Access Point name>` | The conditions of the trust policy use only the default IAM OIDC condition keys, such as `aud` and `sub`. Assuming the role with the token of a user who is not allowed gets `AccessDenied` (3 of 3). The Access Point policy allows the role by name and denies everyone else (2026-12-09, 3 times each). | If you write a group (such as `cognito:groups`) in the conditions, `create-role` rejects it with `MalformedPolicyDocument` (twice). Restrict by `sub`, or design separate app clients (I did not measure the latter; reason: time). A failed assume did not appear in the trail that I used, so isolate it with the client-side error. |
| NFSv4 audit ACE (UNIX style) | Ingest | `curl -sk --user fsxadmin "https://<management endpoint>/api/protocols/nfs/services/<SVM UUID>?fields=protocol"`, `nfs4_getfacl <parent path>`, and `curl -sk --user fsxadmin "https://<management endpoint>/api/protocols/audit?svm.name=<SVM name>&fields=*"` | `v40_features.acl_enabled` and `v41_features.acl_enabled` are `true`, the parent has the `U:fdSF:EVERYONE@` audit ACE, and the audit is `enabled`. The S3 path is recorded as `4656` (Create Object) and `4663` (Read Object), with `Source=HTTP` and the numeric uid and gid. Under a parent without the audit ACE, there are 0 records (ONTAP 9.19.1P4D3, 2026-12-09, 3 times each). | Enable NFSv4 ACLs before you use `nfs4_setfacl` (the default is `false`). If NFS reads show 0 records, drop the client page cache and read again. Close the log before you read it ([Steps for auditing a UNIX volume with an NFSv4 audit ACE](#steps-for-auditing-a-unix-volume-with-an-nfsv4-audit-ace)). |
| CloudTrail data events (a record of the caller of the ingest) | Ingest | Run `aws cloudtrail get-event-selectors --trail-name <trail name>`, and check that `AWS::S3::AccessPoint` is covered. | The logs in the delivery S3 bucket keep the `userIdentity` of `CopyObject`, the destination key, and `x-amz-copy-source`. The delay from the event to the log file was at most 457 seconds (122 events, AD-joined) and at most 301 seconds (36 events, workgroup). The file system user does not appear. | CloudTrail records these events only after you enable them, so enable them before the ingest. During the delay, a record that has not arrived yet does not mean that the ingest failed. |

#### Approval, deletion, and restore

| Item | Applies to | How to check | Expected result | What to do if it fails |
|---|---|---|---|---|
| The input of the first run | Archive | Write `storageClass` in the input. Set `maxFiles` to 20. Do not write `dryRun`. | For the object at `archiveKey` in the ledger, `aws s3api head-object --bucket <ArchiveBucketName> --key <archiveKey> --query StorageClass` returns the class that you chose. | If a copy went to a different class, the charge for its minimum storage duration remains. Delete it, and run again with a new `runId`. |
| The notification email subscription | Both | `aws sns list-subscriptions-by-topic --topic-arn <NotificationTopicArn> --query 'Subscriptions[].SubscriptionArn'` | No `PendingConfirmation` remains. The approval request email for the dry run arrives. In a trial stack whose address cannot receive mail, `PendingConfirmation` remains, and the approval goes through with the token in Parameter Store (2026-12-08, once). | Choose the confirmation link of the subscription. If the email does not arrive, check your spam rules and check that the address is a shared one. In production, use a shared address that can receive mail. |
| The settings of the approval-wait alarm | Both | `aws cloudformation describe-stacks --stack-name <stack> --query "Stacks[0].Parameters[?starts_with(ParameterKey, 'Approval')].[ParameterKey,ParameterValue]"` | `ApprovalAlarmHours` is smaller than `ApprovalTimeoutHours` (the defaults are 24 and 72). | If `ApprovalAlarmHours` is equal to or larger than `ApprovalTimeoutHours`, the approval-wait alarm goes off only after the wait has already ended by timeout. Make `ApprovalAlarmHours` smaller and update the stack. |
| Rejection of a self-approval | Both | Approve (`send-task-success`) with the same principal that started the run. | The result is `APPROVAL_REFUSED`, and no item becomes `DELETED`. | Check that `RequireSeparateApprover` is `true`. |
| A rewrite while the run waits for approval | Archive | Not in a dry run. On a test volume, rewrite one file over NFS before you approve. | After the approval, that file stays as `CHANGED`. | Check `etag` and `size` in the ledger, and read the log of the `delete` function. |
| `selection=ATIME` after a dry run | Archive | Run a dry run of `selection=ATIME` (`olderThanDays` of 1 or more), and then run `selection=ATIME` again with the same input. Read the volume setting with `GET /api/private/cli/volume?volume=<volume name>&fields=atime_update,atime_update_period` (ONTAP REST). | The second run selects 0 files (on a volume with `atime_update=true` and `atime_update_period=0`, in 3 of 3 runs. The atime of the files that were read becomes the current time). The new atime appears in the ONTAP file listing after a delay of more than 7 seconds and within 28 seconds after the read. | If you want to select the same candidates in a real run, use `selection=MTIME`. The selection right after I set the atime back selected 0 files in 2 observations that I have not explained (the files were selected 8 and 80 seconds later). |
| An end-to-end restore | Archive | Delete a small file, and run `restore`. Then run two controls with test files: write the same key to the Access Point with different content and restore, and delete the copy in the archive bucket and restore. | The status is `RESTORE_VERIFIED`, and `reapply.sh` and `manifests/<runId>-restore-<restoreRunId>-result.json` are written. The duration is close to the measurement for your storage class and `tier` (see the restore section). When the key exists, the item is `EXISTS`, and the file on the volume keeps the content that you wrote. When the copy is gone, the item is `FAILED` (`S3.NoSuchKeyException`), `outcome` is `COMPLETED_WITH_ERRORS`, and the ledger stays `DELETED` and has `restoreOutcome=FAILED` and `restoreError` (2026-12-08, once each. The reason of `EXISTS` was only in the execution output). | Check the restore wait settings in [Restore polling interval](#restore-polling-interval). If the result file is missing, check that the stack is a version that writes the result file. |
| Signature verification and storing the public key | Both | `python3 tools/verify_approval_chain.py --bucket <ArchiveBucketName> --table <LedgerTableName> --key-id alias/<stack>-approval-signing` (run it with a Python that has `boto3`), and `aws kms get-public-key --key-id alias/<stack>-approval-signing --query PublicKey --output text > approval-key.b64` | Every record is `OK`, and the last line is `OK    chain head matches the last record (<N> records)`. A `resume` round is also checked against the manifest of that round and is `OK` (in the real environment on 2026-12-08, with the version before the fix, the first round was a `BREAK` after a `resume`, and approvals a few milliseconds apart produced 3 `BREAK` lines. I fixed both, and I checked the fixed version with unit tests only). You have stored the public key file outside the stack. | `BREAK` means that someone rewrote the ledger or a record. Go to "Suspected leak of an approver's or starter's credentials" in [Responding to failures](#responding-to-failures). |

#### Monitoring and stopping

| Item | Applies to | How to check | Expected result | What to do if it fails |
|---|---|---|---|---|
| Alarms reach you | Both | `aws cloudwatch describe-alarms --alarm-name-prefix <stack>- --query 'MetricAlarms[].[AlarmName,StateValue]' --output table`. For one alarm, `aws cloudwatch set-alarm-state --alarm-name <alarm name> --state-value ALARM --state-reason drill`. | Every alarm is `OK` or `INSUFFICIENT_DATA`. After `set-alarm-state`, a notification email arrives (this state change lasts until the next evaluation). While no run has happened yet, there is no data. | If the email does not arrive, check the topic's subscription, the topic policy, and the key policy (`cloudwatch.amazonaws.com`). |
| That `watchdog` runs | Both | `aws cloudwatch get-metric-statistics --namespace FSxN-S3AP-Patterns --metric-name ApprovalPendingHours --dimensions Name=FunctionName,Value=archive-verify-delete Name=Environment,Value=<stack> Name=UseCase,Value=archive-verify-delete --start-time <UTC time 3 hours ago> --end-time <current UTC time> --period 900 --statistics SampleCount` | At least one data point every 15 minutes. | Check the log `/aws/lambda/<stack>-watchdog` and the schedule rule. |
| A stop drill | Archive | On a test volume, run `aws stepfunctions stop-execution` after an approval, and read the state of the child executions with `aws stepfunctions list-map-runs --execution-arn <parent execution ARN>`. | Record what happens to the child executions when you stop the parent (not measured. Reason: time). Items in `APPROVED` remain, and another execution's `claim` does not delete them ("Measurement records"). | If the child executions do not stop, make the procedure also use `aws lambda put-function-concurrency --function-name <stack>-delete --reserved-concurrent-executions 0`. To release it, run `aws lambda delete-function-concurrency --function-name <stack>-delete`. |
| A restore drill for the ledger | Both | In a test environment, check `aws dynamodb describe-continuous-backups --table-name <stack>-ledger --query 'ContinuousBackupsDescription.PointInTimeRecoveryDescription'`, and run `aws dynamodb restore-table-to-point-in-time --source-table-name <stack>-ledger --target-table-name <stack>-ledger-restore-check --use-latest-restorable-time`. | `PointInTimeRecoveryStatus` is `ENABLED`. A table with the new name appears (a restore always creates a new table). | In this drill, decide the procedure that writes items from the restored table back to the original table. After you check it, delete the test table. |

#### Capacity, time, and cost

| Item | Applies to | How to check | Expected result | What to do if it fails |
|---|---|---|---|---|
| Lambda concurrency | Both | `aws lambda get-account-settings --query 'AccountLimit'` | `UnreservedConcurrentExecutions` is several times `MapConcurrency`. | If `Lambda.TooManyRequestsException` continues, items become `FAILED`. Lower `MapConcurrency`, or ask for a higher limit in Service Quotas. |
| `MapConcurrency` | Both | Choose the starting value in [Choosing the concurrency](#choosing-the-concurrency), and during a run watch `NetworkThroughputUtilization` of FSx for ONTAP and the latency of your business clients. | The peak utilization is 58 % or less, and the clients' p99 latency is within twice the value before the run. | Lower `MapConcurrency` by 1. |
| The polling interval for restore | Both | For your `RestoreMaxWaitHours`, use a `RestorePollMinutes` that is at least the value in the table in [Restore polling interval](#restore-polling-interval). | The value is at least the one in the table. In a version with the `Rules`, the template rejects a pair that is too short (for example, 1 minute with 24 hours or more) when you update the stack (I have not checked the evaluation of the `Rules` in CloudFormation itself. First try one pair that it rejects, `1` and `72`, and one pair that it accepts, `4` and `72`, in a change set). In a version without the `Rules`, the update succeeds, and the first restore fails with `InvalidConfiguration` (2026-12-08, once). Read the real number of events for one poll. After the first and second polls, run `aws stepfunctions get-execution-history --execution-arn <child execution ARN> --reverse-order --max-items 1 --query 'events[0].id'`, and take the difference. | If the difference is larger than 14, recompute the smallest value in the table. |
| Retrieval wait and approval validity in ingest | Ingest | When ingest uses an S3 Glacier `Standard` or slower retrieval, estimate whether (number of files ÷ `MapConcurrency`, rounded up) × (retrieval time + `RestorePollMinutes` ÷ 60), in hours, is below `ApprovalValidityHours`. With `MapConcurrency=1`, it is the number of files × (retrieval time + `RestorePollMinutes`) | The estimate is shorter than `ApprovalValidityHours`. For reference (2026-12-09 to 2026-12-10, one run each): with S3 Glacier Flexible Retrieval `Standard` and 5 files at `MapConcurrency=5`, the retrieval took 3 hours 1 minute to 3 hours 11 minutes and the whole execution 3 hours 30 minutes 26 seconds (`ApprovalValidityHours=1` gave 5/5 `APPROVAL_EXPIRED`, 24 gave 5/5 `INGEST_VERIFIED`). The serial run with `MapConcurrency=1` took 17 hours 31 minutes 14 seconds (5/5 `INGEST_VERIFIED` at 24). With S3 Glacier Deep Archive and `ApprovalValidityHours=72`, `Standard` took 8 hours 30 minutes 35 seconds and `Bulk` 36 hours 31 minutes 36 seconds. These are from one environment and are not a general rule | If the estimate exceeds `ApprovalValidityHours`, raise `MapConcurrency` or extend `ApprovalValidityHours`. Files refused for this reason appear in `approvalExpired` (the retrieval charge is already paid) |
| Scale and duration | Both | In [Scale and duration](#scale-and-duration), estimate the duration and the state transition cost from the file count. | One run holds a number of files that the approver can review, and it fits in the planned time window. | Split the work by `prefix`, set `maxFiles`, and repeat. |
| The retention decision | Both | Decide the retention of the ledger, `manifests/`, the copies from dry runs, and the logs with the person who manages the records. | The retention period and the way to delete after it expires are written in a document. | Do not delete the ledger or `manifests/` until you decide. |

#### Changes and removal

| Item | Applies to | How to check | Expected result | What to do if it fails |
|---|---|---|---|---|
| Review the change set before an update | Both | In the change set confirmation of `sam deploy` (`confirm_changeset = true`), read the output of `aws cloudformation describe-change-set --change-set-name <name> --stack-name <stack> --query "Changes[?ResourceChange.Replacement=='True'].ResourceChange.[LogicalResourceId,ResourceType]"`. | The change set does not replace the bucket, the ledger table, or the KMS key. | If it replaces any of them, do not run it. Check [Parameters that you do not change after deployment](#parameters-that-you-do-not-change-after-deployment). |
| Parameters that you do not change after deployment | Both | Read [Parameters that you do not change after deployment](#parameters-that-you-do-not-change-after-deployment), and check that no run waits for approval (`aws stepfunctions list-executions --state-machine-arn <ArchiveStateMachineArn> --status-filter RUNNING`). | No execution is running. | Wait until the executions end. To stop them, go to [Responding to failures](#responding-to-failures). |
| Switching `ApprovalSigning` | Both | Before the switch, check that no execution is running (`aws stepfunctions list-executions --state-machine-arn <ArchiveStateMachineArn> --status-filter RUNNING`, and the ingest state machine too) and that the ledger has no `APPROVED` or `INGEST_APPROVED` item. | No run waits for approval, and no approved item has been left unrun. A switch creates a new signing key, and this code refuses every ingest that you approved before the switch with `APPROVAL_SIGNATURE_INVALID` (all 10 files of 2 ingest runs, 2026-12-08). I derived the refusal of an archive deletion from the implementation and did not observe it. | After the switch, approve again any approved ingest or deletion that has not run yet. I did not check whether the old key verifies the records from before the switch. |
| Save before you remove the stack | Both | The public key ([Signing key storage](#signing-key-storage)), an export of the ledger, a copy of `manifests/`, and an export of the Step Functions execution history (Step Functions stops returning it 90 days after the execution ends). | The exported files are outside the stack. | Save them, and then run `aws cloudformation delete-stack`. |
| The Lambda runtime end date | Both | AWS lists the deprecation date of `python3.13` as 2029-06-30 ([AWS documentation](https://docs.aws.amazon.com/lambda/latest/dg/lambda-runtimes.html), checked 2026-12-08. The date is a plan and can change). | You have a plan to update 6 months before the date. | Change `Runtime` in `template.yaml` to a newer one, and run `tests/` and a dry run. |
| The maintenance window of the file system | Both | `aws fsx describe-file-systems --query 'FileSystems[].[FileSystemId,OntapConfiguration.WeeklyMaintenanceStartTime]'` | A run does not overlap the window (I did not measure what happens when they overlap. Reason: I cannot trigger it on purpose). | Move the time of the run. |
| Removal of a volume that has ONTAP auditing enabled | Ingest | Before you remove it, delete the audit configuration with `curl -sk --user fsxadmin -X DELETE "https://<management endpoint>/api/protocols/audit/<SVM UUID>"`, and check that `GET /api/protocols/audit?svm.name=<SVM name>` returns nothing. | The audit configuration is gone, and you can delete the log volume and the SVM (ONTAP 9.19.1P4D3, 2026-12-09, once). | When the configuration remained, the deletion of the log volume did not finish after a 30-minute wait (`Cannot delete the volume because it is configured to hold audit logs`), and the deletion of the SVM stopped with `BadRequest`. Right after the deletion, ONTAP returned 500 with "Final consolidation is in progress", and the second attempt succeeded. |

When the archive rows pass, go to the [Production run](#production-run).

### Responding to failures

When you receive a notification, first narrow the cause with the "Expected result" column, and then go to the "What to do" column. An alarm returns to `OK` in about 5 minutes, because the metric that the run emits at its end is a single data point. After the alarm returns to `OK`, the state of the files has not changed. The alarm list is in "Measurement method" under [Success metrics](#success-metrics).

| Symptom or alarm | How to check | Expected result | What to do |
|---|---|---|---|
| A notification of a failed execution (`ArchiveExecutionsFailedAlarm`, `RestoreExecutionsFailedAlarm`, or the email from the failure EventBridge rule) | `aws stepfunctions list-executions --state-machine-arn <ArchiveStateMachineArn> --status-filter FAILED --max-items 5`, and `aws stepfunctions get-execution-history --execution-arn <execution ARN> --reverse-order --max-items 20` | The `error` and `cause` of the last `ExecutionFailed`. A run that failed before the approval deleted nothing. | For an input mistake (a `runId` that is already used, or `dryRun` as a string), fix it and run with a new `runId`. For a permission mistake, read the log of the function, for example `delete`, at `/aws/lambda/<stack>-<function name>`. If the run failed after the approval, go to the "Pending deletions" row. |
| An approval-wait alarm (`ApprovalPendingAlarm`, `WatchdogHeartbeatAlarm`) | `aws ssm describe-parameters --parameter-filters Key=Path,Option=Recursive,Values=/<stack>/approvals --query 'Parameters[].[Name,LastModifiedDate]'`, and `aws sns list-subscriptions-by-topic --topic-arn <NotificationTopicArn>` | The `runId` that waits, and how long it has waited. If a subscription is `PendingConfirmation`, the email never arrived. | Tell the approver. If you will not approve, reject the run (`aws stepfunctions send-task-failure`) or wait for `ApprovalTimeoutHours` to end it. Either way, nothing is deleted. For `WatchdogHeartbeatAlarm`, check the log `/aws/lambda/<stack>-watchdog` and the schedule rule. |
| Pending deletions (`FilesStuckDeletingAlarm`) | Use the ledger query in "Recovering an interrupted deletion" to read the items that remain in `DELETING` and `APPROVED`. | The remaining keys and their `status`. `stuckDeleting` and `notDeleted` in the result JSON. | Start the archive state machine with `"resume": true` on the same `runId` ("Recovering an interrupted deletion"). `reconcile` tidies up, and this code asks for approval again for the files that remain. |
| Ingest did not copy an item (`IngestFailedAlarm`, `IngestNotCopiedAlarm`) | In the ingest result JSON (`manifests/<runId>-result.json`), read `approvalExpired` and `notCopied`. In the ledger, read the `reason` of the items in `FAILED`. | An item whose approval expired appears in `approvalExpired`, and the ledger has `notCopiedReason` set to `APPROVAL_EXPIRED`. An item whose signature did not match has the item result `NOT_APPROVED` (`reason` is `APPROVAL_SIGNATURE_INVALID`) and appears in `notCopied` of the result. The ledger stays `INGEST_APPROVED` and has no reason. This code deleted nothing. | For an expired approval, raise `ApprovalValidityHours` or set the ingest `tier` to `Standard`, and run the ingest again (you have already paid for the retrieval). For `FAILED`, read the `reason` in the ledger and the log of the `ingest` function. |
| A mismatched copy (`FilesMismatchAlarm`) | Read the items in `MISMATCH` in the ledger, and read the checksum of the copy with `aws s3api head-object --bucket <ArchiveBucketName> --key <archiveKey> --checksum-mode ENABLED`. | The original file is not deleted (this code drops a `MISMATCH` item from the delete set). The ledger value and the bucket value differ. | You cannot reuse the same `runId`. Find the cause (a rewrite, or a failed transfer), and run again with a new `runId`. Check the minimum storage duration before you delete the mismatched copy. |
| A mismatched restore (`RestoreMismatchAlarm`) | Read the items in `RESTORE_MISMATCH` in the ledger. | The copy on the Access Point does not match the ledger. | Check that the copy in the archive bucket is correct, and run the restore with `"retryMismatched": true` (this overwrites the mismatched copy on the Access Point). |
| Failed items (`FilesFailedAlarm`) | Read the items in `FAILED` in the ledger, then the `reason` in the ledger and the log of the relevant function. | The stage that failed (copy, hashing, or deletion) and the reason. For throttling, `Lambda.TooManyRequestsException`. | For throttling, lower `MapConcurrency`. For permissions, check the principal and the operation in `AccessDenied`. Run again with a new `runId`. |
| A restore does not finish | `aws s3api head-object --bucket <ArchiveBucketName> --key <archiveKey> --query Restore`, and `restoreOutcome` in the ledger. | `ongoing-request="true"` means that the retrieval is in progress. `RESTORE_TIMEOUT` means that the wait exceeded `RestoreMaxWaitHours`. | The retrieval time depends on the storage class and `tier` (measurements are in the restore section). Run the restore again for the items that timed out (a duplicate retrieval request counts as in progress). |
| Suspected wrong archive (the run selected files that you did not intend. You have not approved yet.) | `aws stepfunctions list-executions --state-machine-arn <ArchiveStateMachineArn> --status-filter RUNNING` | A run that waits for approval. No file is deleted. | Do not approve. Reject it (`send-task-failure`). The copies keep their minimum storage duration charge, so check before you delete them. |
| Suspected wrong deletion (files disappeared after an approval) | `aws stepfunctions stop-execution --execution-arn <parent execution ARN> --cause "<reason>"`, and `aws lambda put-function-concurrency --function-name <stack>-delete --reserved-concurrent-executions 0`. Read the items in `DELETED` in the ledger. | After you stop, this code rejects new calls that delete (I did not measure how the child executions stop. Reason: time. Check it in a stop drill). The archive bucket holds a copy of every deleted item. | Restore with the `restore` state machine. The waits below are single measurements: for S3 Glacier Flexible Retrieval, `Standard` took 3 hours 10 minutes and `Bulk` took 5 hours 28 minutes. For S3 Glacier Deep Archive, it took about 8 hours 21 minutes (the first file). After you confirm the cause, release the stop with `aws lambda delete-function-concurrency --function-name <stack>-delete`. |
| Suspected leak of an approver's or starter's credentials | Compare the `userIdentity` of the CloudTrail `SendTaskSuccess` (management) and `DeleteObject` (data) events with `approvedBy` in the ledger. Run `python3 tools/verify_approval_chain.py ...`. | The approval records match CloudTrail. `BREAK` means that someone rewrote the ledger or a record. | Remove the permissions of the suspect role in IAM, and delete the pending token with `aws ssm delete-parameter --name /<stack>/approvals/<runId>` (the run ends by timeout, and nothing is deleted). Preserve the ledger and `manifests/` (next row). |
| The ledger is corrupted or lost | `aws dynamodb describe-continuous-backups --table-name <stack>-ledger --query 'ContinuousBackupsDescription.PointInTimeRecoveryDescription'` | `ENABLED`, and the restorable range (`EarliestRestorableDateTime`, `LatestRestorableDateTime`). When you do not set `RecoveryPeriodInDays`, the default restorable period is the latest 35 days. The template does not set it ([Point-in-time backups for DynamoDB](https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/Point-in-time-recovery.html), checked 2026-12-08). | Restore to a table with a new name with `aws dynamodb restore-table-to-point-in-time`. To write back to the original table, follow the procedure that you decided in the ledger restore drill. Do not start a new run during the restore. |
| ONTAP REST is unreachable, or authentication fails | The log `/aws/lambda/<stack>-ontap-rest`, the outbound rules of `OntapRestSecurityGroup`, and the inbound rules on the FSx for ONTAP side. | A timeout points to the network route from the `ontap_rest` function to the ONTAP management endpoint (the security group or the subnet routes). A failed authentication points to a secret value that differs from the ONTAP management user's password. | Do not repeat failed authentications (ONTAP can lock a management user after repeated failures; check the number in the ONTAP documentation). Fix the value, and run again with `maxFiles` set to 1. |
| A Fargate task does not finish, or fails | `aws ecs list-tasks --cluster <stack>-archive --desired-status RUNNING`, and the log `/ecs/<stack>-archive-task` | When a task exceeds `FargateTimeoutSeconds` (default 7,200 seconds), the state stops with `States.Timeout`. The state machine retries once, and then the item becomes `FAILED`. | Check the image pull (ECR), the network route, and out-of-memory errors in the log. After you fix it, run again with a new `runId`. |
| An operation on the Access Point fails with `InvalidBucketState` (an SVM that joined AD) | Item 8 in [Deployment and operating prerequisites](#deployment-and-operating-prerequisites) | The domain controller is unreachable (the symptom that I observed). In one measurement on another file system, the failures started 65 seconds after I deleted the rule, and they continued until about 18 minutes after I restored it. | Restore the security group rule. A successful `HeadBucket` is not evidence that the domain controller is reachable. |
| An archive copy (`CopyArchive`, `CopySecond`, or the Fargate multipart copy) fails with `AccessDenied`, and nothing is created in the archive bucket (observed on 2026-12-21 in another environment, with an Access Point as the copy source) | In the CloudTrail data events, check whether a `GetObject` with `userIdentity.invokedBy` of `AWS Internal` and a 403 result appears in the same second as the failed `CopyObject`. On an NTFS-style volume, check whether the ONTAP audit has a record of that copy. | If the internal `GetObject` is 403 and the ONTAP audit has no record, the denial happened before the request reached ONTAP. In the observation of 2026-12-21 (`ap-northeast-1`, one first-generation `SINGLE_AZ_1` file system, ONTAP 9.19.1P4D3, 9 conditions, once each, all 403), changing the IAM role, the Access Point policy, or the parent ACL did not change the result. A copy from a bucket to an Access Point and a copy inside the same Access Point succeeded. This repository did not reproduce it with the `copyObject` of Step Functions. | The cause is not identified. Reading with `GetObject` from the Access Point and writing to the bucket with `PutObject` (multipart for large files) passed on the same day (SHA-256 matched, 2 files). The data goes through the client, so check the run time and the bandwidth for a Lambda function or Fargate task of this pattern. The detailed record (in Japanese): [Record of server-side copy from an Access Point that returned 403](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/blob/main/docs/ja/domains/data-utilization/notes/access-point-to-bucket-copy-denied.md). |
| An ingest fails with `AccessDenied`, and nothing is created at the destination (NTFS style) | Read the ACL of the destination parent with `icacls` or ONTAP REST. Read the `errorCode` of `CopyObject` in CloudTrail. | The parent ACL contains neither the Access Point user nor its group (6 of 6 runs on the workgroup server and 7 of 7 on the AD-joined SVM were denied). The implicitly created directories are not created either. | Add the Access Point user (or its group) to the parent ACL with the Modify permission, and ingest again. For the procedure, see [Applying permissions and auditing to ingested files](#applying-permissions-and-auditing-to-ingested-files). |
| The ONTAP audit has no record of the ingest (NTFS style) | Read back the audit settings (`enabled`, `events.file_operations`, `log_path`), and read the SACL of the parent. Close the log, and then read the log file. | Under a parent without a SACL, there were 0 records. The S3 path is recorded with `Source=HTTP` and a SID only, and `CopyObject` and `PutObject` have the same form. | Set a SACL on the parent. To check the calling IAM principal, use CloudTrail data events. |
| The Access Point of an LDAP UNIX user is `FAILED` (UNIX style) | `aws fsx describe-s3-access-point-attachments --names <name> --query 'S3AccessPointAttachments[0].[Lifecycle,LifecycleTransitionReason.Message]'`, and `curl -sk --user fsxadmin "https://<management endpoint>/api/svm/svms/<SVM UUID>?fields=nsswitch"` | About 40 seconds after creation, the state is `FAILED`, and `Message` is `Failed to lookup the provided user in ONTAP.` `OntapError` was empty in every `FAILED` case. | Check that the name exists in LDAP, the LDAP configuration, and `ldap` in both `passwd` and `group` of ns-switch. After you fix the cause, delete the `FAILED` Access Point with `aws fsx detach-and-delete-s3-access-point --name <name>` and create it again. |
| The LDAP server stopped (UNIX style) | `aws fsx describe-s3-access-point-attachments --query 'S3AccessPointAttachments[].[Name,Lifecycle]'`, and connectivity to port 389 of the LDAP server | The Access Point of an already resolved user stays `AVAILABLE`, and `CopyObject` and `PutObject` continue (96 of 96 in 32 minutes 25 seconds, 150 of 150 in 6 hours). Creating an Access Point with a name that ONTAP never resolved gives `FAILED`. | Restore LDAP. While it is stopped, do not create an Access Point with a new name. Stops of 32 minutes 25 seconds and 6 hours did not cause `MISCONFIGURED`, and I did not measure a longer stop. |
| The role of an OIDC identity is not assumed, or the Access Point returns `AccessDenied` | The client-side error, `aws iam get-role --role-name <role name> --query Role.AssumeRolePolicyDocument`, `aws s3control get-access-point-policy --account-id <12 digits> --name <Access Point name>`, and the CloudTrail `errorMessage` | A failed assume gave `Not authorized to perform sts:AssumeRoleWithWebIdentity` (3 of 3). An Access Point denial gave `with an explicit deny in a resource-based policy` (3 of 3). A failed assume did not appear in the trail that I used. | For a failed assume, compare `aud` and `sub` of the trust policy with the values in the token. For an Access Point denial, read whether `aws:PrincipalArn` of the policy contains the role. |
| Preserve evidence (after an incident) | The result of the ledger query, a copy of `manifests/`, an export from `aws stepfunctions get-execution-history`, `aws cloudwatch describe-alarm-history --alarm-name <alarm name> --history-item-type StateUpdate`, and the function logs. | The exported files are outside the stack. Step Functions stops returning the history 90 days after an execution ends, and CloudWatch stops returning the alarm history after 30 days. | Do this before you delete the stack or change the log retention. |

### Recovering an interrupted deletion

During a deletion, a Lambda function can stop, or its retries can run out, and the ledger keeps `DELETING` or `APPROVED`. Even when the alarm returns to `OK`, the state of the files does not change. When you receive a notification, check with the following command whether the ledger of that `runId` still has `DELETING` or `APPROVED` (`status` and `key` are reserved words in DynamoDB, so the expression uses `#s` and `#k`). If you change the values of `:a` and `:b`, you can also find items such as `FAILED`.

```bash
aws dynamodb query --table-name <stack>-ledger \
  --key-condition-expression 'runId = :r' \
  --filter-expression '#s IN (:a, :b)' \
  --expression-attribute-names '{"#s":"status","#k":"key"}' \
  --expression-attribute-values '{":r":{"S":"<runId>"},":a":{"S":"DELETING"},":b":{"S":"APPROVED"}}' \
  --projection-expression '#k, #s'
```

You can also tell from `COMPLETED_WITH_ERRORS`, `stuckDeleting`, and `notDeleted` in the result, and from `FilesStuckDeletingAlarm`. If you start the archive state machine with `"resume": true` on the same `runId`, `reconcile` tidies up as follows, and this code asks for approval again for the files that remain.

| Ledger | Access Point | Result of the cleanup |
|---|---|---|
| `DELETING` | The file is gone. | `DELETED` (the deletion had finished. `reconciled: true`). |
| `DELETING`, `APPROVED` | The file exists, and its ETag and size equal the ledger. | Returned to `VERIFIED`. Deleting it needs a new approval. |
| `DELETING`, `APPROVED` | The file exists, and it differs from the ledger. | `CHANGED`. |
| Either | An execution that holds the item is still running. | This code does not touch it. |

```bash
aws stepfunctions start-execution --state-machine-arn <ArchiveStateMachineArn> \
  --input '{"runId": "<runId>", "olderThanDays": 0, "resume": true, "dryRun": false, "requestedBy": "<your IAM principal ARN>"}'
```

With `ApprovalSigning=true` (the default), you can also use `"resume": true` with the same `runId`. The approval of a resumed run does not rewrite the first signature record (`manifests/<runId>-approval-signed.json`). This code appends it as the record of the next round, `manifests/<runId>/resume-<n>-approval-signed.json` (`n` starts at 2). The earlier records remain, and the new record continues the same signature chain. One `runId` accepts up to 50 approvals. After that, select again with a new `runId`.

A resumed round is the target of a new approval. This code writes the manifest of that round to `manifests/<runId>/resume-<n>.json` (the item list is in `resume-<n>-items.json`), and does not overwrite `manifests/<runId>.json` of the first round. The manifest that the first approval signed does not change. To check what the new approval covers, open `manifests/<runId>/resume-<n>.json`. The approval request notification shows the key of this round in `Manifest: s3://.../<manifestKey>`. `tools/verify_approval_chain.py` checks each record against the manifest that `manifestKey` of that record points to. When you do not use approval signing (`ApprovalSigning=false`), there is no record to protect, so the round stays at 1 and this code overwrites the manifest as before.

What I checked. A `resume` with signing worked on a real environment (2026-12-08, 15 files, `MapConcurrency=1`). I deleted 2 files and stopped the execution. Then I started it again with the same `runId` and `"resume": true`. `reconcile` returned the remaining 13 files to `VERIFIED`, this code wrote the new approval record `manifests/a4/resume-2-approval-signed.json` (13 files), and all 15 files became `DELETED` (once). In that version, the `resume` overwrote `manifests/<runId>.json` with the manifest of the 13 files, so the audit tool reported `manifest differs from manifestSha256` as a `BREAK` on the record of the first round (exit code 1; the links and the head of the chain matched). I separated the manifests by round to fix this. I checked the change to per-round manifests with unit tests (moto) only, not on a real environment.

If you need to restore an item that stays in `DELETING`, the restore state machine restores it from the copy in the archive bucket.

### Re-applying attributes

At the end of a restore, this code writes `manifests/<runId>-reapply.sh`. It covers only the `RESTORE_VERIFIED` files. A restored file has owner 0:1 (as NFSv3 shows it. With NFSv4.x, 0:2), mode 644, and a modification time equal to the time of the restore, so you re-apply the original values. Run the script as root on a host that mounts the volume over NFS.

```bash
MOUNT_ROOT=/mnt/<volume> sh reapply.sh
```

The script contains only `chown`, `chmod`, and `touch -d`. It checks the ledger values against a strict format and quotes each key as one shell word. A value that does not match the format becomes a comment and does not run. I did not try setting the owner, group, mode, and modification time with the ONTAP REST API, so the script leaves that route out.

- Before you run it, check `superuser` in the export policy rule that matches that host. The default of `-superuser` in an ONTAP export policy rule is `none`. With `none`, ONTAP maps requests from uid 0 to the anonymous user, and `chown` fails ([vserver export-policy rule create](https://docs.netapp.com/us-en/ontap-cli/vserver-export-policy-rule-create.html), checked 2026-12-08). Connect to the SVM management endpoint with SSH, and run `vserver export-policy rule show -policyname <policy name> -fields clientmatch,rorule,rwrule,superuser`. I did not record the export policy values of the environment that I checked.
- On an NTFS-style volume, the original ACL and owner do not come back. `reapply.sh` handles only the POSIX uid, gid, mode, and mtime. When a Windows user is the user of the Access Point, the owner of a restored file is that user, and the ACL was one inherited entry (Everyone, Full Control). I measured this with `PutObject` (ONTAP 9.19.1P4D1, 2026-11-30, in a [note in the Playbook](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/blob/main/docs/ja/domains/data-utilization/notes/s3-access-points-write-read-over-nfs-versions.md), in Japanese). With the `CopyObject` of an ingest, the owner was the Access Point user and the ACL was inherited from the destination parent (ONTAP 9.19.1P4D3, 2026-12-09, workgroup and AD-joined, 3 or more times each; [Applying permissions and auditing to ingested files](#applying-permissions-and-auditing-to-ingested-files)). I have no record of reading the ACL after a restore with the `CopyObject` of the restore state machine. If the original access rights are a requirement of your migration, you need separate work to re-apply the ACL after the restore.
- Suppose an NFS client looked up the file name before the restore and got "does not exist". That client can still fail to see the file for about 30 seconds after the restore. I measured 29.6 to 29.9 seconds with the default mounts of NFSv3, v4.0, and v4.1, 5 times each. The same note in the Hub records this.

### Update, remove, and redeploy

| Operation | What remains | What is deleted | Procedure |
|---|---|---|---|
| An update failed (`sam deploy`). | The state before the update (the default in `samconfig.toml.example` is `disable_rollback = false`). | The resources that the update had started to create. | Read the reason for the failure with `aws cloudformation describe-stack-events --stack-name <stack>`, fix the parameters, and run again. Do not update while any execution waits for approval. |
| Delete the stack. | The archive bucket, the ledger table, and the signing key (all `Retain`). | The Lambda functions, state machines, alarms, notification topic, log groups, the KMS keys for notifications and for task tokens (after a 7-day deletion wait), and the alias of the signing key. | Before you delete, store the public key of the signing key, export the logs and the ledger, and confirm that no execution is running. For what to save before you remove the stack, see "Changes and removal" in the pre-production checklist. |
| Recreate with the same stack name. | The ledger table `<stack>-ledger` and the archive bucket. | None. | Creation should fail because the ledger table name collides with the table that remains (I reasoned this from the fixed name and `Retain`. I did not recreate a stack to check). Until you decide to carry over the ledger, create the stack with a different name. Keep the old ledger read-only so that you can restore files of the old stack. |

If values that you entered with an older version of the template do not fit the constraints of the new version, the update fails before the deployment. The failing values include the following.

- `ArchiveBucketKmsKeyArn` is the ARN of an alias (the IAM statements did not match at run time and denied the call).
- `ArchivePrefix` does not end in `/`, or contains a space or a non-ASCII character such as Japanese.
- `VpcId` is empty while you set the 3 ONTAP REST parameters or `FargateImageUri`.
- `SecondCopyBucketName` equals `ArchiveBucketName`.
- `FargateImageUri` is a reference with neither a tag nor a digest.
- `AuditPrincipalArn` is the ARN of an account root or of a session.
- The pair of `FargateCpu` and `FargateMemory` does not match.

Before an update, read the current values with `aws cloudformation describe-stacks --stack-name <stack> --query "Stacks[0].Parameters"`, and compare them with the "Constraint" column in the parameter tables.

When you upgrade the version of this code, deploy the template and the function code in the same update. If only one of them changes, every deletion becomes `NOT_VERIFIED`, and every ingest with signing becomes `NOT_APPROVED` (both fail on the side of not deleting and not copying). If the `version` of a signature record is not `1`, `delete` and `ingest` reject it with `unsupported payload version`. Update only when no execution is running.

```bash
aws stepfunctions list-executions --state-machine-arn <ArchiveStateMachineArn> --status-filter RUNNING
```

#### Parameters that you do not change after deployment

| Parameter | What happens if you change it | When you may change it |
|---|---|---|
| `ArchiveBucketName`, `ArchivePrefix` | Only the bucket or prefix with the new value is allowed in the restore IAM, so you can no longer restore items that you copied with the old value. If you change them after an approval, the deletion of the items that this code has not yet deleted is also rejected as `NOT_VERIFIED`, because the check just before a deletion builds the bucket and the key from the current settings. If you change the bucket name, the stack creates a new bucket and the original bucket remains (`UpdateReplacePolicy: Retain`). | Do not change them. If you need another location, create a stack with a different stack name, and keep the original stack for restores. |
| `AccessPointAlias`, `AccessPointArn` | The function environment variables and IAM are replaced. A run that waits for approval tries to delete on the new Access Point. | When no execution is running and none waits for approval. |
| `ApprovalSigning` | `true` to `false`: the signature check before deletion goes away. `false` to `true`: an `APPROVED` item that has no signature record is not deleted (`NOT_APPROVED`). The signing key remains in both cases. `false` to `true` creates a new key, so after `true` to `false` to `true`, this code refuses every item that you approved before the switch with `APPROVAL_SIGNATURE_INVALID` (observed for all 10 files of 2 ingest runs, 2026-12-08; for an archive deletion, derived from the implementation). | When no execution is running and no item is `APPROVED` or `INGEST_APPROVED`. After the switch, approve again any approved ingest or deletion that has not run yet. |
| `RequireSeparateApprover` | With `false`, the comparison of the starter and the approver goes away. | When another person has approved the change. |
| `ApprovalTimeoutHours` | `watchdog` deletes tokens that are older than the new value plus 1 hour. If you lower the value, the tokens of runs that wait for approval disappear first. | When no run waits for approval. |
| `ApprovalValidityHours` | From the next call of `delete`, this code judges with the new validity. | When no `APPROVED` item remains. |
| `RestorePollMinutes`, `RestoreMaxWaitHours`, `MapConcurrency` | They take effect from new runs (the plan takes the value when a run starts). | Any time, within the range in "Restore polling interval". |
| `ExcludePatterns`, `ExcludePrefixes` | They take effect from new runs. If you set them empty, the default protection goes away. | Do not set them empty. |
| `IngestSourceBucketName` | From empty to a value: the stack creates the ingest functions, state machine, and roles. From a value to empty: the stack deletes them. The ledger items with `direction: INGEST` remain. | When no ingest run is in progress. |
| `VpcId`, `SubnetIds`, `OntapSecretArn`, `OntapManagementIp`, `VolumeUuid` | The stack creates or deletes the `ontap_rest` function. | When no execution is running. |
| `FargateImageUri` | The stack creates a new revision of the task definition and updates the state machine definition. Executions in progress keep using the old definition. | When no execution is running. |

Read the change set before an update. If it replaces the bucket, the ledger table, or a KMS key, do not run it.

```bash
aws cloudformation describe-change-set --change-set-name <name> --stack-name <stack> \
  --query "Changes[?ResourceChange.Replacement=='True'].ResourceChange.[LogicalResourceId,ResourceType]"
```

## Success metrics

### Outcome

This code moves rarely accessed files to an S3 Glacier storage class after verification and a person's approval, and it lowers the volume's used capacity. You can find the moved files in the ledger and restore them.

### Metrics

You decide the target values. This document gives no numbers.

| Category | Metric | Definition |
|---|---|---|
| Business outcome | Freed capacity | The difference in the volume's used capacity before and after a run (after snapshots are tidied up). Write down the value before the run, for example with `aws fsx describe-volumes`. `bytesDeleted` (in `-result.json`) is the total size of the deleted files, not the capacity that was freed. While snapshots remain, the volume's used capacity does not go down by the full size of the deleted files. For data with compression and deduplication, the freed capacity is smaller than the logical size. You can see the count and size of the target before a run in `count` and `totalBytes` in the manifest of a dry run. |
| Business outcome | Expected difference in the monthly storage charge | (the unit price difference × the GB that you move off the capacity pool) − (the charges for archive class storage, the added amount per object, and retrieval). For the unit prices, see [Cost estimate](#cost-estimate). The formula applies only to data that sits in the capacity pool. For data on SSD, the provisioned SSD capacity of a first-generation file system does not shrink (the AWS documentation says so), so I expect that moving it does not lower the SSD charge (my judgment; not measured; [When to use this code and when to choose another](#when-to-use-this-code-and-when-to-choose-another)). |
| Technical KPI | Verification match rate | `VERIFIED` ÷ (`VERIFIED` + `MISMATCH`) |
| Technical KPI | Files not deleted | The sum of `CHANGED`, `MISMATCH`, and `FAILED`. |
| Technical KPI | Restore verification match rate | `RESTORE_VERIFIED` ÷ (`RESTORE_VERIFIED` + `RESTORE_MISMATCH`) |
| Quality KPI | Files deleted without an approval | It must be 0. Count the `DELETED` items whose `approvedBy` or `approvedAt` is empty. |
| Cost KPI | The Lambda, Fargate, DynamoDB, S3 request, state transition, and archive class storage charges of each run | Compute it with the formula in [Cost estimate](#cost-estimate), from measurements with `dryRun=true` and a small `maxFiles`. |
| Go / No-Go | Technical conditions: in a real end-to-end run, all copied files are `VERIFIED`; a `CHANGED` file that you create on purpose is not deleted; a self-approval by the starter is rejected; a restore ends in `RESTORE_VERIFIED`. Business conditions: the expected savings exceed the operating cost (the approvers' time and handling restore requests); you have decided the entry point for restore requests and the target response time (including the restore time of the class); users have been told; the backups and their retention meet your policy. | Do not use `dryRun=false` on a production volume until all conditions are met. First decide who judges (the data owner, the approver, and the operations owner). For the checklist, see [Pre-production checklist](#pre-production-checklist). |

The Hub has the plan for a proof of concept (PoC) and the pre-production review items: the [pre-production review checklist](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/blob/main/docs/ja/playbooks/04-build/checklists/pre-production-review.md) and the [pre-migration inventory](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/blob/main/docs/ja/playbooks/01-assess/checklists/inventory.md) (both in Japanese). In a PoC of this code, raise `maxFiles` to 20, 200, and 2,000, and record the duration of the parent execution, the number of state transitions, and the Fargate seconds. From these records you can compute the value per file. The Playbook note [archive use cases and integrations](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/blob/main/docs/ja/domains/data-utilization/notes/archive-use-cases-and-integrations.md) (in Japanese) has a PoC plan template in its section on getting started.

### Measurement method

Use the Step Functions execution history and logs (`/aws/vendedlogs/states/<stack>-archive` and `-restore`, which hold no execution data), `manifests/<runId>-result.json`, `manifests/<runId>-approval.json`, the CloudWatch EMF metrics (`FilesVerified`, `FilesDeleted`, `FilesMismatch`, `FilesChanged`, `FilesFailed`, `FilesStuckDeleting`, `BytesVerified`, `BytesDeleted`, `RestoreVerified`, `RestoreMismatch`, and `ApprovalPendingHours`), and the ledger.

Find the alarms with `aws cloudwatch describe-alarms --alarm-name-prefix <stack>- --query 'MetricAlarms[].[AlarmName,StateValue]' --output table` (CloudFormation names them `<stack>-<logical ID>-<random>`). Every alarm notifies the notification topic.

| Alarm | When it goes off | State afterwards | Where to look first |
|---|---|---|---|
| `ArchiveExecutionsFailedAlarm`, `RestoreExecutionsFailedAlarm` | One or more executions fail, time out, or abort within 5 minutes. | Returns to `OK` in about 5 minutes. | "A notification of a failed execution" in "Responding to failures". |
| `ApprovalPendingAlarm` | An approval request has waited longer than `ApprovalAlarmHours` (default 24). | Returns to `OK` when the token disappears (approval, rejection, or timeout). | "An approval-wait alarm" in the same section. |
| `WatchdogHeartbeatAlarm` | The `watchdog` function has not emitted `ApprovalPendingHours` for 45 minutes (3 cycles of 15 minutes). | Returns to `OK` when it starts to emit again. | "An approval-wait alarm" in the same section (the `watchdog` log and the schedule). |
| `FilesStuckDeletingAlarm` | At the end of a run, `DELETING` or `APPROVED` items remain. | Returns to `OK` in about 5 minutes. The files stay as they are. | "Pending deletions" in the same section. |
| `FilesFailedAlarm` | At the end of a run, `FAILED` items exist (the run ends with `COMPLETED_WITH_ERRORS`). | Returns to `OK` in about 5 minutes. | "Failed items" in the same section. |
| `ApprovalSignatureInvalidAlarm` | Items were not deleted because the signature did not match. | Returns to `OK` in about 5 minutes. | `tools/verify_approval_chain.py` (before `resume`). |
| `FilesMismatchAlarm`, `RestoreMismatchAlarm` | A copy, or a restored file, did not match the ledger. | Returns to `OK` in about 5 minutes. The mismatched items remain. | "A mismatched copy" and "A mismatched restore" in the same section. |
| `IngestMismatchAlarm` (only when you deployed ingest) | An ingested file did not match its source. | Returns to `OK` in about 5 minutes. | `filesByStatus` in the ingest result. |
| `IngestFailedAlarm` (only when you deployed ingest) | At the end of an ingest run, `FAILED` items exist (an exception occurred at the copy stage, and the run counts as finished). | Returns to `OK` in about 5 minutes. | "Ingest did not copy an item" in "Responding to failures". |
| `IngestNotCopiedAlarm` (only when you deployed ingest) | An item that the listing included or that was approved remained without a copy. This includes an item whose approval expired while it waited for a retrieval (`APPROVAL_EXPIRED`) and an item whose signature did not match. | Returns to `OK` in about 5 minutes. | "Ingest did not copy an item" in "Responding to failures". |

An alarm sends a notification only when its state changes ([Using Amazon CloudWatch alarms](https://docs.aws.amazon.com/AmazonCloudWatch/latest/monitoring/AlarmThatSendsEmail.html), checked 2026-12-08). The metrics for `FilesStuckDeletingAlarm`, `FilesFailedAlarm`, `ApprovalSignatureInvalidAlarm`, `FilesMismatchAlarm`, `RestoreMismatchAlarm`, and `IngestMismatchAlarm` are emitted once at the end of a run, so these alarms return to `OK` in about 5 minutes. After an alarm returns to `OK`, the state of the files has not changed. When you receive a notification, use the ledger query in "Recovering an interrupted deletion" to check the items of that `runId`. If you configured an alarm to stay in `ALARM` for a long time, a later problem that happens in that period would not notify you, because the state does not change. This code gives priority to delivering the notification, and keeps the state in the ledger.

The `outcome` of a run is `COMPLETED_WITH_ERRORS` when `DELETING` or `APPROVED` remains, or when `FAILED` or `MISMATCH` remains (when only `CHANGED` remains, it is `COMPLETED`).

The notification topic is encrypted with a customer managed KMS key. The AWS managed key (`alias/aws/sns`) does not let you edit its key policy. For EventBridge and CloudWatch alarms to publish to an encrypted topic, you need a customer managed key that allows `kms:GenerateDataKey*` and `kms:Decrypt` to the service principals ([Amazon SNS key management](https://docs.aws.amazon.com/sns/latest/dg/sns-key-management.html), viewed 2026-11-26). In the run that checked exclusions and approval (2026-11-26), I confirmed that the EventBridge failure notification and the alarm notification arrive.

## Performance considerations

The default concurrency comes from three measurements (1,000 files of 256 KiB, one 5.3 GB file, and four 2 GiB files). The other items are design factors that I did not measure.

- This code reads each original file twice. The first read goes through the Access Point for hashing. The second read is by `CopyObject` on the server side. Read request charges apply, and for data in the capacity pool the capacity pool read charge also applies.
- The concurrency is `MapConcurrency` (default 1, for both archive and restore). In one measurement, Lambda read 5.3 GB (about 4.94 GiB) from the Access Point in 69.8 seconds. That is about 76 MB/s for one read stream, about 60 % of the 128 MBps throughput capacity of this environment. With two streams, the calculation gives about 152 MB/s, which exceeds the capacity. This code reads each file twice, and the same volume also serves your production reads and writes, so the default is 1. The next item gives the result with large files at a higher concurrency. For 1,000 files of 256 KiB, `MapConcurrency` 10 took 7 minutes 7 seconds for the whole run, shorter than the 69 minutes 10 seconds with 1. When you raise the value, watch `DataReadBytes` of the file system and the latency of your business clients during the run.
- I ran four 2 GiB files (`GLACIER`, a dry run up to hashing and copying) in parallel with an NFSv3 probe against the same volume (2026-12-06 UTC, first-generation `SINGLE_AZ_1` at 128 MBps, one run per setting). The probe was a small operation from another client: every 0.5 seconds it read 4 KiB with `O_DIRECT` and wrote 4 KiB with `O_DSYNC`, and measured the latency. This repository does not include it. In both settings the file system read 16 GiB, because this code reads each file twice. With `MapConcurrency` 4, hashing and copying finished in 1 minute 19 seconds. In the busiest minute, the file system read about 286 MB/s, `NetworkThroughputUtilization` peaked at 113 %, and CPU peaked at 43 % (the read rate is the 60-second `Sum` of `DataReadBytes` divided by 60, and utilization is the largest 60-second `Maximum`, both over a window from 1 minute before the run starts to 1 minute after it ends. I did not record which minute the 113 % came from or its denominator, and it does not fit the 58 % at 72 MB/s, so the two cannot be compared on one scale). The probe's read latency rose to p90 6.0 ms, p99 554 ms, and a maximum of 575 ms (p50 while waiting was 0.9 ms). The write latency was p99 8.3 ms. With `MapConcurrency` 1, the run took 4 minutes 30 seconds, the read rate was about 72 MB/s, utilization peaked at 58 %, and CPU peaked at 18 %. The probe's read latency was p99 2.7 ms with a maximum of 4.3 ms. On a 128 MBps file system, when you read large files with a `MapConcurrency` above 1, the read latency of other clients can reach hundreds of milliseconds. During a run, watch `DataReadBytes`, `NetworkThroughputUtilization`, and the clients' latency.
- The default of 5 GiB for `LargeFileThresholdBytes` comes from the limit of a single `CopyObject`. If one read stream stays at about 76 MB/s, the calculation says Lambda can read about 63 GiB in its 15 minutes (900 seconds). This rests on a single measurement.
- This code loads the whole `ListObjectsV2` result into the memory of one Lambda function. If you have more than a few million files, split the work by `prefix`.
- `selection=ATIME` walks the directories depth-first. The scan limit is 200,000 entries (`ONTAP_SCAN_LIMIT`). If the walk exceeds it, the function returns the partial result.
- The retrieval wait depends on the storage class and `tier`. AWS documents S3 Glacier Deep Archive as within 12 hours for `Standard` and within 48 hours for bulk retrievals. The default of `RestoreMaxWaitHours` is 72. For a class with a long wait, a larger `RestorePollMinutes` reduces the state transitions of polling. In my measurements of `Standard` and `Bulk` restores, the first file came back after 3 hours 10 minutes and 5 hours 28 minutes. With the default `MapConcurrency` of 1, the wait for each file adds up ("Restore"). In my measurement of a `Standard` restore through this code, the first file in S3 Glacier Deep Archive took about 8 hours 21 minutes (`MapConcurrency` 4, "Restore").
- This code stops a Fargate task at `FargateTimeoutSeconds` (default 7200 seconds). Each Task has a `TimeoutSeconds`, and a timeout is retried.

#### Scale and duration

| File count | `MapConcurrency` 1 | `MapConcurrency` 10 |
|---|---|---|
| 1,000 | 69 minutes 10 seconds (measured) | 7 minutes 7 seconds (measured) |
| 10,000 | About 11.5 hours (extrapolated at 4.15 seconds per file) | About 1.2 hours (extrapolated at 0.43 seconds per file) |
| 100,000 (the upper limit of `maxFiles`) | About 4.8 days | About 11.9 hours |

The 1,000-file row comes from files of 256 KiB, `GLACIER`, 2026-11-29 to 2026-11-30 UTC, one measurement each (including the wait for approval). The rows for 10,000 files and more extend the 1,000-file values linearly. I did not measure them (reason: cost and time). They do not hold for large files or for a long wait for approval. For a large file count, split the work by `prefix` and repeat runs with a set `maxFiles`. Choose a count that the deletion after approval can finish within `ApprovalValidityHours` (default 24 hours).

The deletion stage handles one file in each invocation. A Lambda execution environment reads the signature record (the list of all approved files) from S3 only once, and verifies it with KMS. The files that the same environment handles next reuse the verified record. The size of the signature record grows with the number of approved files. If you raise `MapConcurrency`, `kms:Verify` calls and signature record reads also grow with the number of execution environments. I did not measure the duration of the deletion stage alone, or the signature record reads for 10,000 files or more.

## Cost estimate

I read the billed amounts for two runs of 1,000 files of 256 KiB (see the table "Kinds of usage" in this section). The following are measured usage and a formula for estimating a cost from the published unit prices.

The state transitions per file in two end-to-end runs were as follows (one run each).

| Run | State transitions per file | Source |
|---|---|---|
| Archive dry run | 17 (119 ÷ 7), 18 (72 ÷ 4) | The 7-file run that includes 5.5 GiB, and the run that checked exclusions and approval |
| Archive production run (including deletion) | 18 (127 ÷ 7), 19.5 (78 ÷ 4) | The 7-file run that includes 5.5 GiB, and the run that checked exclusions and approval |
| Restore (`Expedited`; the run that checked exclusions and approval includes the verification after the restore) | 18 (107 ÷ 6), 14 (56 ÷ 4) | The 7-file run that includes 5.5 GiB, and the run that checked exclusions and approval |

For a storage class with a long wait, each poll adds state transitions.

"Measurement records" under "Usage" lists the number of requests for the 1,000-file runs.

The following is the bill for the 1,000-file runs (one day, 2026-11-30 UTC, ap-northeast-1, account-level values from Cost Explorer). S3, Lambda, and Step Functions have no data per resource, so these values are not tied to the two runs. The other S3 requests on the same day include other work, so I do not list them.

| Kind of usage | Quantity | Billed amount |
|---|---|---|
| Step Functions state transitions | 32,975 | $0.82 |
| PUT requests to S3 Glacier Flexible Retrieval | 2,031 | $0.07 |
| Lambda | Under $0.001 for each kind of usage | Under $0.001 |

Per 1,000 files, state transitions cost about $0.41 (about 16.5 per file), and PUTs to Glacier cost about $0.035. The figures exclude the storage charge and the minimum storage duration. For your own estimate, take the unit prices for your Region and date from the pricing pages.

The extra storage per object ([Comparing the Amazon S3 storage classes](https://docs.aws.amazon.com/AmazonS3/latest/userguide/storage-class-intro.html#sc-compare), viewed 2026-11-26):

| Class | Minimum storage duration | Extra amount per object, minimum billable size |
|---|---|---|
| S3 Glacier Instant Retrieval | 90 days | Minimum billable size 128 KB |
| S3 Glacier Flexible Retrieval | 90 days | 40 KB of metadata (32 KB at the unit price of this class and 8 KB at the S3 Standard unit price) |
| S3 Glacier Deep Archive | 180 days | 40 KB of metadata (32 KB at the unit price of this class and 8 KB at the S3 Standard unit price) |

The estimation formula has five terms. Add them to get the monthly cost. The first term is file count × state transitions per file × the state transition unit price. The second is the run time of Lambda and Fargate × the unit price. The third is file count × the unit price of requests such as `CopyObject`, `HeadObject`, and `DeleteObject`. The fourth is storage (data + file count × extra amount) × the class unit price. The fifth is the retrieval charge, when you restore. Take the unit prices from [Amazon S3 pricing](https://aws.amazon.com/s3/pricing/) and [AWS Step Functions pricing](https://aws.amazon.com/step-functions/pricing/), and check the Region and the date. This document gives no unit prices.

### Cost monitoring and fixed costs

- The upper limit of one run is `maxFiles` (default 1,000, maximum 100,000). Use 5 to 20 in a trial run.
- After you create the stack, these fixed costs remain. Two KMS keys (one for notifications and one for task tokens), and a third, the signing key, when `ApprovalSigning=true` (the default). Each costs 1 US dollar per month ([AWS KMS pricing](https://aws.amazon.com/kms/pricing/), checked 2026-12-08). There are 12 CloudWatch alarms (the 3 ingest alarms only when you deploy ingest). For their unit prices, see [Amazon CloudWatch pricing](https://aws.amazon.com/cloudwatch/pricing/), and check the Region and the date. When you use Fargate or a Lambda function in a VPC, you also need a NAT gateway (charged by the hour and by the GB processed). I did not measure this cost.
- Cost Explorer shows no cost per run, because S3, Lambda, and Step Functions report no data per resource. If you run several stacks, tag each stack and turn on cost allocation tags. After you turn them on, it takes time for them to take effect. You set up AWS Budgets and cost anomaly detection yourself. This stack does not create them.
- The state transitions of the restore wait grow with every `RestorePollMinutes`. One check uses 4 states (`WaitRestore`, `HeadRestore`, `CheckRestore`, and `RestoreStateChoice`), and each state is one transition (I counted this from the state machine definition. It is not a billing measurement). The wait transitions for one file are 4 × the ceiling of (retrieval time ÷ `RestorePollMinutes`). For S3 Glacier Deep Archive `Standard` (the first file took about 8 hours 21 minutes in my measurement), a wait with the default 30-minute interval takes about 17 checks and about 67 transitions. With a 5-minute interval, it takes about 101 checks and about 401 transitions. For a `tier` whose wait is several hours or more, raise `RestorePollMinutes`.
- Read and copy requests through the Access Point also incur S3 request charges. For the billing conditions of FSx for ONTAP S3 Access Points, check [FSx for ONTAP pricing](https://aws.amazon.com/fsx/netapp-ontap/pricing/). The request counts for the 1,000-file runs are under "Usage".
- A restore incurs the S3 Glacier retrieval charge, the retrieval request charge, storage for the temporary copy (`days` days), and the wait state transitions. Check the unit prices for each class and `tier` on [Amazon S3 pricing](https://aws.amazon.com/s3/pricing/).
- The copies from a dry run are also subject to the storage charge and the minimum storage duration of the archive class ([Cleaning up after a dry run](#cleaning-up-after-a-dry-run)). When `EnableArchiveVersioning=true`, versions from overwrites and deletions keep accumulating (this template has no rule that expires old versions).

## Governance note

> This code gives technical architecture guidance. It is not legal, compliance, or regulatory advice. Consult a qualified professional in your organization.

- The verification result and the approval are supporting signals for a person's final decision. This code does not use AI.
- If you must meet a retention or immutability requirement, this code does not support it. It does not use Object Lock or similar features, so a principal with permission can delete the objects.
- Output classification: the ledger and the manifests hold file paths, sizes, hashes, and attributes. A path can contain a person's name or a patient or case identifier, so the output `data_classification` defaults to `RESTRICTED` ("restricted access" in `shared/data_classification.py`). If the source data has a stricter classification, match it with the parameter `DataClassification`. You decide the classification. The file contents go into the archive bucket, so handle them at the same classification as the source data.
- Human review: every deletion goes through a person's approval. There is no automatic approval based on a confidence score. Ingest deletes nothing. The default of `requireApproval` is `true`, but `"requireApproval": false` runs it without approval. By default, this code does not delete when the principal that started the run and the principal that approved are the same. This comparison compares reported values and does not prove who the principal is. The control afterward is the `userIdentity` in CloudTrail.
- IAM: only the role of the `delete` function holds `s3:DeleteObject` on the Access Point. Only the restore state machine and the Fargate task role for restore hold `s3:PutObject` on the Access Point. The Fargate task for archive only copies, and it has neither the permission to delete original files nor to overwrite them. This code gives nobody the permission to delete ledger items. When you deploy ingest, the role of the ingest state machine joins the principals that hold `s3:PutObject` on the Access Point. Ingest deletes nothing. No function in this stack has permission to delete objects in the archive bucket. However, another principal in the same account that is allowed `s3:DeleteObject` can delete the copies. Just before a deletion, the `delete` function reads the copy again. If the copy is missing or differs from the ledger, the function does not delete the file on the volume (`NOT_VERIFIED`). You must limit the principals that can delete objects in the bucket, with IAM policies, service control policies, and the bucket policy. Versioning (`EnableArchiveVersioning`) makes overwrites and deletions recoverable, but it is not Object Lock, and a principal with permission can also delete versions.
- Audit: approvals and deletions remain in the ledger (`approvedBy`, `approvedAt`, `requestedBy`, `deletedBy`, and `deletedAt`), in `manifests/<runId>-approval.json`, and in the Step Functions execution history and logs. CloudTrail records a deletion only when the trail has S3 data events turned on. In the check of the approval and restore paths (2026-11-28), a trail that selected `AWS::S3::AccessPoint` for `resources.type` recorded 11 `DeleteObject` events, all from the role of the `delete` function.
- Number of copies: if you do not set a second copy, the object in the archive bucket is the only copy after a deletion. The approval notification says so.
- This is where information about a file remains when you receive a deletion request (for example, a request to erase personal data). This code does not delete any of these automatically. Your organization decides which to delete and when. This document is not a legal judgment.

  | Location | Information that remains | How long it remains |
  |---|---|---|
  | The archive bucket (including old versions when `EnableArchiveVersioning=true`) | The file contents | Until a principal with permission deletes it |
  | The bucket of the second copy | The file contents | Until a principal with permission deletes it |
  | The ledger (DynamoDB) | Path, size, checksums, uid, gid, mode, mtime, atime, and the approval records | Items have no expiry (TTL), and they remain after you delete the stack |
  | `manifests/` | The list with paths, the approval records, and the results | Until a principal with permission deletes them |
  | Volume snapshots, SnapMirror destinations, and volume backups | The contents of deleted files | According to each one's retention setting |
  | CloudTrail data events | Key names | According to the trail's settings |
  | The Step Functions execution history | It can contain file keys | 90 days after the execution closes |
  | Function logs | They can contain file keys (the log of the `delete` function prints the first 12 hexadecimal digits of the SHA-256 in place of the key) | `LogRetentionInDays` (default 90 days). They are deleted when you delete the stack. |
  | Alarm history | Alarm names and states | 30 days |

- Decide the retention of the ledger, `manifests/`, the copies from dry runs, and the logs with the person who manages the records, in advance. Until you decide, do not delete the ledger or `manifests/`.
- When you dispose of archived objects (for example by deleting them with an S3 lifecycle rule), the disposal does not go through this code's approval flow. Get a separate approval for the disposal. If an S3 lifecycle rule deletes the objects in the bucket, the ledger stays `DELETED` and keeps the record that a copy exists. I did not measure what happens if you start a restore after that.

## Constraints and unverified items

- A direct copy from an Access Point to a bucket in another Region returned `AccessDenied` (one attempt, one Access Point). The second copy supports only a bucket in the same Region.
- I checked only UNIX-style volumes. The size and mtime check cannot detect a change in content that leaves the size and mtime unchanged ("Behavior confirmed in end-to-end runs" under "Measurement records"). `chown` and `chmod` changed neither the ETag nor `LastModified` (a 64 KiB file, still the same after 30 seconds, 2026-12-06 UTC, one run). So the ETag and size check also cannot detect a change of owner or mode.
- This code reads attributes from a directory listing. It reads the whole parent directory for one file, so it is slow for large directories.
- Versioning of the archive bucket is not Object Lock. Versions remain, but a principal with permission can also delete versions.
- By default, this code does not select files larger than 50 GiB. If you include them with `allowOversize: true`, a restore requests the S3 Glacier retrieval but does not copy the file to the Access Point, and the ledger becomes `RESTORED_IN_BUCKET`. You download the file directly from the key in the bucket.
- `requestedBy` and `approver` are reported values. Check the separation per principal with IAM and CloudTrail.
- Ingest handles one source bucket per stack (`IngestSourceBucketName`). One run covers up to 1,000 files, and one Lambda function runs the `HeadObject` calls for the listing. An interrupted ingest run has no continuation. To ingest the same content again, use a new `runId`. Keys that are already copied become `EXISTS`.
- What I did not measure for ingest. Each reason falls in a category: technically difficult, or outside the scope of this check. The items are as follows. Whether the task role of Fargate (above 5 GiB) also needs `kms:Decrypt` (SSE-KMS source bucket; reason: out of scope). I measured S3 Glacier Deep Archive `Standard` and `Bulk`, the serial wait of 5 files with `MapConcurrency=1`, and ingest from an SSE-KMS source bucket on 2026-12-10 ("Results of the additional checks"). I did not measure the copy after an S3 Glacier Flexible Retrieval `Bulk` retrieval (reason: time). The 2026-12-07 checks did not measure the following four items, and I measured them on 2026-12-08 (see "Checks of the changed version on a real environment"). `INGEST_MISMATCH` when the copied content differs from the source (I reproduced it by running a process in parallel that rewrites the key at the destination Access Point), a 1,000-file run and a changed `MapConcurrency`, the verification of an ingest approval record with `tools/verify_approval_chain.py`, and ingest with `ApprovalSigning=false`.
- What I did not measure for LDAP UNIX users, OIDC, and UNIX-style auditing. The reason category is one of time, out of scope, or technically difficult. LDAP with a bind, and delay in LDAP responses (reason: time; I measured with anonymous access and one server). The transition to `MISCONFIGURED` (it did not occur during outages of 32 minutes 25 seconds and 6 hours; a longer outage, reason: time). The name of the layer that holds the old uid, and running `vserver nfs credentials flush` (reason: time; the REST call returned `404`). ONTAP auditing for an Access Point of an LDAP user (reason: time). Other ways to specify an FSx for ONTAP Access Point as an S3 Access Grants target (reason: two forms were rejected, so I tried no further). I measured LDAPS, STARTTLS, using an AD user as `UnixUser`, OIDC group filtering and behavior after token expiry, and SAML on 2026-12-10 ("Results of the additional checks").
- A gap remains between the check that does not overwrite and the write. FSx for ONTAP S3 Access Points accept no conditional writes (Limitations in "Access point compatibility" in the FSx for ONTAP User Guide, checked 2026-12-08). If someone creates a file with the same name after the check and before the write completes, the write overwrites it. For a file at or below the threshold (default 5 GiB), the gap runs from the check to the end of `CopyObject`. For a larger file, it runs from the Fargate task's check to the end of the multipart copy. I did not measure the length of the gap. If you take a volume snapshot before you restore, you can recover the overwritten content from the snapshot.
- The gap before a deletion: a delete on the Access Point does not support conditional deletes, so this code cannot detect a rewrite that happens between the `HeadObject` check and the delete. The gap is one API round trip.
- Restore and ingest do not restore the NTFS ACL and owner ("Re-applying attributes"). The ACL of an ingested file comes from inheritance from the destination parent ([Applying permissions and auditing to ingested files](#applying-permissions-and-auditing-to-ingested-files)).
- Do not give an ingest the directory of a table format (the ingest has no exclusion patterns). It cannot synchronize continuously ("Choosing how to ingest").

## Measurement records

I verified the behavior of this code with unit tests and with checks on AWS. I ran the checks on AWS from 2026-11-24 to 2026-12-10 (UTC) in ap-northeast-1 on FSx for ONTAP (ONTAP 9.19.1P4D1; I did not record the version for the checks of 2026-12-08 only, and the checks of 2026-12-09 used 9.19.1P4D3). I ran each item of 2026-12-09 3 or more times (except where I wrote the count), and I ran every other item once. Unless I say otherwise, the file system is first-generation `SINGLE_AZ_1` (128 MBps). I used a second-generation `MULTI_AZ_2` file system (384 MBps) once. I also checked an SVM that had joined AD once, on the same first-generation file system as the control SVM that had not joined AD (see the Active Directory item in "Behavior confirmed in end-to-end runs"). For the permission and audit checks of 2026-12-09, I created the SVM with a workgroup CIFS server and the AD-joined SVM on separate file systems (both first-generation `SINGLE_AZ_1`). I created the LDAP, OIDC, UNIX audit, and retrieval wait checks on yet another file system (first-generation `SINGLE_AZ_1`, 1,024 GiB, 128 MBps). The conclusions are as follows. (1) The flow of copying, verification, approval, deletion, restore, and ingest worked. (2) A deletion without approval, a mismatch between a copy and the ledger, and a rewrite while waiting for approval all left the file undeleted. (3) I wrote the parts that I did not measure in "What I did not check" and "Constraints and unverified items". If you need the evidence for a number, open the following collapsed section.

<details>
<summary>List of checks, results by step, usage, behavior confirmed in end-to-end runs, and signature, ingest, permission and audit, LDAP, and OIDC results (about 440 lines)</summary>

### List of checks

Under each heading, I give the environment, the conditions, and what I checked. Unless stated otherwise, the environment is the same as for the first item (checks of the AWS behavior that this code relies on).

#### Checks of the AWS behavior that this code relies on (2026-11-24, 2026-11-26)

Conditions: I checked each AWS behavior that this code relies on once on a real environment. The record is in the comparison document that the overview names. The environment was 2026-11-24 and 2026-11-26, ap-northeast-1, first-generation `SINGLE_AZ_1`, ONTAP 9.19.1P4D1, a UNIX-style volume, and UNIX root as the Access Point user.

- With `ChecksumAlgorithm=SHA256` on `CopyObject`, the bucket's `ChecksumSHA256` was `FULL_OBJECT` and equal to the file's SHA-256 (up to 8 MiB).
- For a 5.5 GiB multipart copy, the SHA-256 was `COMPOSITE`, and the CRC64NVME was `FULL_OBJECT` and matched.
- `--copy-source-if-match` with an old ETag returned `PreconditionFailed`.
- `DeleteObject` on an Access Point does not support `If-Match`.
- The Step Functions SDK integration accepted the Access Point alias as `Bucket`.

#### Unit tests and structure tests

Conditions: I checked these in this repository.

- Unit tests that use moto, and structure tests of the state machines and IAM.
- They do not connect to AWS.
- The tests check the permissions and settings in [Deployment and operating prerequisites](#deployment-and-operating-prerequisites).

#### The 7-file run that includes 5.5 GiB (2026-11-26)

Conditions: I checked each item once in the 7-file run that includes 5.5 GiB (2026-11-26, ap-northeast-1, first-generation `SINGLE_AZ_1`, ONTAP 9.19.1P4D1, UNIX-style volume, UNIX root as the Access Point user, `selection=ATIME`, `GLACIER`, 7 files).

- The selection by `accessed_time` through the ONTAP REST API, and the retrieval of uid, gid, mode, mtime, and atime (the path is the volume root, with no leading slash.
- `unix_permissions` comes back as the integer `640`).
- The Distributed Map `ItemReader` and `ResultWriter`.
- A 5.5 GiB multipart copy by Fargate (with `CopySourceIfMatch`, and the CRC64NVME matched the ledger).
- Hashing of a 5.3 GB (about 4.94 GiB) file in Lambda (69.8 seconds, 2048 MB of memory configured, 152 MB used).
- The second copy.
- Deletion after approval.
- A file that I rewrote over NFS while the run waited for approval became `CHANGED` and was not deleted.
- A rejected approval deleted nothing.
- A restore with `Expedited` (including the 5.5 GiB file), and a SHA-256 match for the 6 restored files (the remaining one of the 7 files was the rewritten file, and this code neither deleted nor restored it).
- Restoring uid, gid, mode, and mtime with `reapply.sh`.

#### The run that checked exclusions and approval (2026-11-26)

Conditions: I checked each item once in the run that checked exclusions and approval (2026-11-26, ap-northeast-1, first-generation `SINGLE_AZ_1`, ONTAP 9.19.1P4D1, UNIX-style volume, UNIX root as the Access Point user, `GLACIER`, with a second copy. The dry run used `selection=ATIME`. The production run used `selection=MTIME` and read attributes with ONTAP REST. Files from 64 B to 1 MiB, and a 51 GiB sparse file).

- Items that the 7-file run that includes 5.5 GiB did not cover.
- With `maxFiles=50`, the minimum size dropped three 64 B files and one 131,071 B file, and kept a 131,073 B file.
- The exclusion of `*.vmdk` and of a prefix for a legal hold.
- A 51 GiB sparse file was recorded in the ledger as `SKIPPED_TOO_LARGE` and was not copied.
- A `runId` that was already used, and a production input without `requestedBy`, stopped with an input error.
- An approval with the same ARN as the starting principal became `APPROVAL_REFUSED`, and nothing was deleted.
- A direct call of the `delete` function without approval returned `NOT_APPROVED` and deleted nothing.
- An approval by a different principal deleted 3 files, and the file that I rewrote while the run waited for approval remained as `CHANGED`.
- After the restore, the verification marked 3 files `RESTORE_VERIFIED`.
- The alarm could publish to a topic that is encrypted with KMS.

#### Direct calls of the delete function (2026-11-26)

Conditions: I checked each item once in the check of direct calls (2026-11-26, same account and same Access Point, `selection=MTIME`, `GLACIER`, no Fargate, eight files of 256 KiB, `MapConcurrency=1`).

- When I stopped an execution right after the approval, items remained in `APPROVED`.
- A direct call of the `delete` function for those items returned `NOT_APPROVED` (`approval not current`) with the `claim` of another execution, and `NOT_APPROVED` (`claiming execution is not running`) with the `claim` of the stopped execution's own ARN. Neither call deleted anything.
- `reconcile` returned the remaining items to `VERIFIED`.
- In the normal deletion of a running execution, every approved item became `DELETED`.
- After an approval and after a rejection, the task token parameter was gone.
- The stack's KMS key encrypted the token.

#### The approval and restore paths (2026-11-28)

Conditions: I checked each item once in the check of the approval and restore paths (2026-11-28, ap-northeast-1, first-generation `SINGLE_AZ_1`, ONTAP 9.19.1P4D1, UNIX-style volume, UNIX root as the Access Point user, `GLACIER`, with a second copy, with Fargate, `ApprovalTimeoutHours=1`, `ApprovalValidityHours=1`, `ApprovalAlarmHours=1`).

- When a temporary IAM role that was only for approval approved the run, 3 files (including the 5.5 GiB file) became `DELETED`.
- An approval by the principal that started the run was `APPROVAL_REFUSED`.
- In CloudTrail, the `userIdentity` of `SendTaskSuccess` (a management event) was the approval role for the accepted approval, and the starting principal for the rejected approval.
- All 11 `DeleteObject` events (a data event trail with `resources.type` of `AWS::S3::AccessPoint`) came from the role of the `delete` function, and `resources` held `AWS::FSx::Volume`, `AWS::S3::AccessPoint`, and `AWS::S3::Object`.
- For the restore of the 5.5 GiB file, a Fargate task ran the copy and the verification after the restore, and the result was `RESTORE_VERIFIED` (the SHA-256 matched the value that I recorded beforehand over NFS).
- A delete retry with the `claim` of a running execution marked an already deleted file `DELETED` (`already gone on retry`).
- When I started a run that had ended with `COMPLETED_WITH_ERRORS` with `"resume": true`, `reconcile` marked one file that was already gone `DELETED` and returned the one that remained to `VERIFIED`, and after approval that file was deleted.
- An `APPROVED` item that was more than 1 hour past its approval returned `NOT_APPROVED` (`approval not current`), even with the `claim` of a running execution. The control, with an approval time set to just before, became `DELETED`.
- When the wait for approval lasted about 69 minutes, `ApprovalPendingAlarm` went to `ALARM` and a notification arrived.
- After I put another file on the deleted path over NFS and restored, the item was `EXISTS`, and the SHA-256 of the NFS file did not change.
- When I replaced the copy in the archive bucket with a version that had other content and restored, the item was `RESTORE_MISMATCH`, and `RestoreMismatchAlarm` went to `ALARM`.
- When I made the original version the latest again and restored with `"retryMismatched": true`, the item became `RESTORE_VERIFIED`.
- Dry runs with `selection=ATIME`, 12 seconds and about 5 minutes after I set the atime to 2020 with `touch -d`, each selected 2 files.

#### Approval signature checks (2026-11-29)

Conditions: I checked each item once in the check of the approval signature (2026-11-29, ap-northeast-1, first-generation `SINGLE_AZ_1`, ONTAP 9.19.1P4D1, UNIX-style volume, UNIX root as the Access Point user, `selection=MTIME`, `GLACIER`, no second copy, no Fargate, files of 256 KiB, `ApprovalSigning=true`).

- The signed approval records, the verification before a deletion, the audit tool, and the match against CloudTrail.
- For details, see "[Approval signature results](#approval-signature-results)".

#### Follow-up checks (2026-11-29 to 2026-11-30 UTC)

Conditions: I checked each item once in the follow-up checks (2026-11-29 to 2026-11-30 UTC, ap-northeast-1 unless stated otherwise, first-generation `SINGLE_AZ_1`, ONTAP 9.19.1P4D1, UNIX-style volume, UNIX root as the Access Point user, `GLACIER`, `ApprovalSigning=true`, `ApprovalTimeoutHours=1`, and `MapConcurrency=1` unless stated otherwise).

- A wait for approval that ends with `States.Timeout`, and the watchdog that deletes a remaining task token.
- A restore with `Standard` and with `Bulk`.
- 1,000 files of 256 KiB with `MapConcurrency` 1 and 10.
- Reading a deleted file from a volume snapshot, and the capacity that comes back after a deletion.
- 10 runs of `selection=ATIME` about 10 seconds after `touch -a`.
- Replacing, restoring, and deleting a signed record and the head of the ledger chain.
- A second-generation Multi-AZ file system, a non-root UNIX user, and an NTFS-style volume with a local Windows user.
- A 51 GiB copy from an Access Point to a bucket.
- For details, see the sections below and "[Approval signature results](#approval-signature-results)".

#### Configuration checks (2026-12-06 UTC)

Conditions: I checked each item once in the configuration checks (2026-12-06 UTC, ap-northeast-1, first-generation `SINGLE_AZ_1` file system, 128 MBps, ONTAP 9.19.1P4D1, UNIX-style volume, UNIX root as the Access Point user unless stated otherwise, `ApprovalSigning=true`).

- An end-to-end run without an Access Point policy (same account, two files of 256 KiB, `DEEP_ARCHIVE`).
- A restore through this code of two 256 KiB files that sat in S3 Glacier Deep Archive, with `Standard` and `MapConcurrency` 4 (one run). Both were `RESTORE_VERIFIED` (the SHA-256 that I read over NFS matched the ledger), with owner 0:1, mode 644, and the result `COMPLETED`.
- A dry run of four 2 GiB files (`GLACIER`) with `MapConcurrency` 4 and 1, with a measurement of latency by an NFSv3 probe against the same volume.
- A restore from a SnapMirror destination (in the same SVM, `MirrorAllSnapshots`), and how long deleted files remain on the destination.
- An end-to-end run on an SVM that had joined Active Directory (AWS Managed Microsoft AD, NTFS-style volume), and the error when the domain controller is unreachable.
- With `allowOversize: true`, selection, hashing, copy, and deletion after approval of a 51 GiB file.
- The bill for two runs of 1,000 files on 2026-11-30 UTC (Cost Explorer).
- For details, see the sections below.

#### Ingest checks (2026-12-07 UTC)

Conditions: I checked each item once in the ingest checks (2026-12-07 UTC, ap-northeast-1, first-generation `SINGLE_AZ_1` file system, 128 MBps, ONTAP 9.19.1P4D1, a new UNIX-style volume, with UNIX root as the Access Point's file system user and with `ApprovalSigning=true` and `RestorePollMinutes=1`).

- Ingest of S3 Standard objects of 64 B and 1 MiB without approval, and with approval.
- A rejected approval, an approval by the starter, and an approval timeout, all of which copied nothing.
- A 256 KiB S3 Glacier Flexible Retrieval object with `Expedited`.
- `EXISTS` when the Access Point already has the same key.
- An object with POSIX metadata, and running `reapply.sh` over NFS.
- A 10 MiB object with a multipart SHA-256 (which you cannot use as a whole-object value).
- An object over 50 GiB (about 50.8 GiB), and one over 5 GiB that uses Fargate (about 5.08 GiB).
- For details, see "[Ingest results](#ingest-results)".

#### Checks of the changed version on a real environment (2026-12-08 UTC)

Conditions: I checked each item once (2026-12-08 UTC, ap-northeast-1, first-generation `SINGLE_AZ_1` file system, 128 MBps, a UNIX-style volume, with UNIX root as the Access Point's file system user. I did not record the ONTAP version in this check. I separated the starter's role and the approver's role, assumed them in separate sessions, and set `RequireSeparateApprover=true`, `ApprovalSigning=true`, and `ApprovalValidityHours=24`. The deployed version had the code from before the fixes for the defects that I describe below).

- I checked the flow from approval to deletion, `NOT_VERIFIED`, `MANIFEST_CHANGED`, and a `resume` with signing, in the archive process.
- I checked `EXISTS` and `FAILED` of a restore, and the rejection of `RestorePollMinutes=1`, in the restore process.
- I checked an ingest signature failure, ingest without signing, an expired approval (reproduced by rewriting the approval time), 1,000 files, and `INGEST_MISMATCH`, in the ingest process.
- I ran the audit tool against the whole chain and against concurrent approvals.
- I checked the update of the atime and the delay until it appears in the ONTAP file listing, the ETag after `chown` and `chmod`, and the class of an old version in a bucket with versioning enabled.
- I measured the time until an ingest retrieval finished for S3 Glacier Flexible Retrieval `Standard`, with `MapConcurrency` 1 and 4, 5 files per run, and `ApprovalValidityHours=24`. During the checks, I switched `ApprovalSigning` in both runs, so the signature check refused the copy after the retrieval for every file.
- The results are in "[Results of the checks of the changed version](#results-of-the-checks-of-the-changed-version)".

#### Checks of permissions and auditing on ingested files (2026-12-09 UTC)

Conditions: ap-northeast-1, ONTAP 9.19.1P4D3, first-generation `SINGLE_AZ_1` (1,024 GiB, 128 MBps), volumes with the NTFS style, and a WINDOWS Access Point user. The SVM with a workgroup CIFS server and the AD-joined SVM are on separate file systems. The Windows client is Windows Server 2022 (t3.large). I ran each item 3 or more times (except where I wrote the count).

- I read the owner and ACL of files that I ingested with `CopyObject` (the control is `PutObject`), with Windows and ONTAP REST.
- I set an ACL on the parent first, ingested, and read the ACL of the new files and directories. I also ingested into a control parent whose ACL did not contain the Access Point user.
- In the same run, I checked over SMB whether an allowed user and a user who is not allowed can open the same file.
- I enabled ONTAP auditing, and read the records of the S3 path and the SMB path under a parent with a SACL and under a parent without one (the control).
- I read the CloudTrail data events from the delivery S3 bucket.
- I ingested objects that have POSIX metadata.
- On the workgroup server, I ran the ingest state machine once with 5 files. On the AD-joined SVM, I made the domain controller unreachable once.
- The results are in "[Results of the permission and audit checks](#results-of-the-permission-and-audit-checks)".

### Environment and results by step

The environment is ap-northeast-1, an FSx for ONTAP first-generation `SINGLE_AZ_1` file system, ONTAP 9.19.1P4D1, a volume with the UNIX security style, and UNIX root as the Access Point's file system user. The run date is 2026-11-26 (times in Japan Standard Time), and I ran each step once. The configuration is `selection=ATIME`, `GLACIER`, with a second copy, and Fargate with arm64, 2 vCPU, and 8 GiB. The data is 6 small files (three of 64 B and three of 8 MiB, with owner 1234:5678, mode 640, and mtime and atime of 2020-01-02) and one file of 5,905,580,032 B.

| Step | Result | Duration |
|---|---|---|
| 1. Deploy | Succeeded. | |
| 2. Dry run (`dryRun=true`) | Succeeded. All 7 files were `VERIFIED` (6 SHA-256 matches and 1 CRC64NVME match), and the second copy was also `VERIFIED`. It deleted 0 bytes, and over NFS all 7 files remained. | 244 seconds (including about 70 seconds of waiting for approval) |
| 3. A rewrite while the run waits for approval | I overwrote 4 KiB of one file over NFS, keeping the same size (the mtime changed). After the approval, the file became `CHANGED` (an ETag or size mismatch) and was not deleted. | |
| 4. Production run (`dryRun=false`) and approval | 6 files became `DELETED`, and 1 file became `CHANGED`. `bytesDeleted` was 5,922,357,440. Over NFS, 6 files were gone, and only the rewritten file remained. | 310 seconds (172 seconds until the approval request, about 6 seconds from approval to completion) |
| 5. Restore (`tier=Expedited`, `days=1`) | 6 files became `RESTORED` (including the 5.5 GiB file). For all 6 files, the SHA-256 matched the value that I recorded over NFS before step 1. The 1 file in `CHANGED` was not a target. | 287 seconds (about 2.5 minutes for the 5 small files, and 2 minutes 38 seconds for the 5.5 GiB Fargate copy) |
| 6. Rejected approval (`send-task-failure`) | The execution ended with `REJECTED_OR_TIMED_OUT`, and 3 files stayed `VERIFIED`. `deletedBy` was empty, and over NFS all 3 files remained. | 16 seconds |
| Extra: hashing 5.3 GB (about 4.94 GiB) in Lambda | `VERIFIED` (the SHA-256 matched the NFS value), and the second copy was also `VERIFIED`. | The `record` function took 69.8 seconds (2048 MB of memory configured, 152 MB used). |
| Extra: duplicate restore request | The second request returned HTTP 409 `RestoreAlreadyInProgress`. The Step Functions SDK integration returns it as `S3.S3Exception`. | |

I removed every resource at the end and read back to confirm.

### Usage (one run each; not a bill)

| Run | Files | Duration | State transitions (parent + child Map runs) | Fargate tasks |
|---|---|---|---|---|
| Dry run | 7 | 244 seconds | 12 + 107 = 119 | 2 (hashing and copy 96 seconds, second copy 35 seconds) |
| Production run | 7 | 310 seconds | 13 + 114 = 127 | 2 (94 seconds, 35 seconds) |
| Restore | 6 | 287 seconds | 4 + 103 = 107 | 1 (156 seconds) |
| Rejection | 3 | 16 seconds | 10 + 45 = 55 | 0 |

- Total Lambda run time from CloudWatch. It includes failed invocations and excludes the 4.94 GiB run. `select`: 5.9 seconds in 13 invocations. `ontap_rest`: 13.4 seconds in 11 invocations (2 failed). `record`: 11.7 seconds in 17. `ledger`: 9.1 seconds in 34. `approval`: 4.3 seconds in 6. `delete`: 5.6 seconds in 7. `summarize`: 5.1 seconds in 5. `restore`: 9.2 seconds in 26.
- Fargate ran 5 tasks for about 416 seconds in total (2 vCPU, 8 GiB, arm64). DynamoDB (on-demand) used 68.5 read capacity units (RCU) and 74 write capacity units (WCU), as the total across all runs. The Fargate seconds for the restore in this table (156 seconds) and the duration of the 5.5 GiB copy in the table of steps (2 minutes 38 seconds) differ by 2 seconds. I did not record how I took each value, so I do not know which one is right.
- I measured S3 request counts only for the two runs of 1,000 files below. I did not measure them for the other runs (I did not turn on request metrics).

The state transitions of the run that checked exclusions and approval (2026-11-26, small files, with a second copy, `MapConcurrency=2`) were as follows. They are one run each, and they change with file size and path.

| Run | Target files | Duration | State transitions (parent + child Map runs) | Per file |
|---|---|---|---|---|
| Dry run | 4 | 66 seconds (including about 20 seconds of waiting for approval) | 12 + 60 = 72 | 18 |
| Production run (3 deleted, 1 `CHANGED`) | 4 | 45 seconds (including the wait for approval) | 14 + 64 = 78 | 19.5 |
| Restore (Expedited, with verification, 1 file `EXISTS`) | 4 | 192 seconds | 4 + 52 = 56 | 14 |

A production run of 1,000 files of 256 KiB, including approval (2026-11-29 to 2026-11-30 UTC, `selection=MTIME`, `GLACIER`). One run per setting.

| `MapConcurrency` | From the start to the approval request | Whole run |
|---|---|---|
| 1 | 36 minutes | 69 minutes 10 seconds |
| 10 | 3 minutes 37 seconds | 7 minutes 7 seconds |

Per run, the Lambda functions `record`, `ledger`, and `delete` were each invoked 1,000 times. The CloudTrail data events for the Access Point were 2,000 `GetObject`, 3,000 `HeadObject` (2,997 for the `MapConcurrency` 10 run; some log files had not arrived when I counted), 1,000 `DeleteObject`, 1,000 `CopyObject` (as the copy source), and 2 `ListObjects`. The request metrics of the archive bucket were about 1,012 PUT, 1,010 to 1,142 HEAD, and 1,007 GET. The billed amounts are in "Cost estimate". The `MapConcurrency` 10 measurement uses files of 256 KiB. The result of reading large files at a higher concurrency is in "Performance considerations".

### Behavior confirmed in end-to-end runs

These are behaviors that the design of this code relies on.

- With `selection=ATIME`, this code's own reads update `accessed_time` (the atime that I read over NFS after a dry run was the time of the run; 2026-11-26, one run). If you run once with `dryRun=true`, the hashing read sets each file's atime to the run time, so the same input with `dryRun=false` may select nothing. Two runs on 2026-11-26 ended with 0 files: a real run right after a dry run with the same input, and a run about 10 seconds after I reset the atime with `touch -d`. In a separate 7-file run, the real run right after the dry run selected all 7 files, with no atime reset recorded in between. I did not find the cause. If you run a real run right after a dry run with the same candidates, use `selection=MTIME` (`LastModified` does not change on a read). I ran the dry run of `selection=ATIME` about 10 seconds after `touch -a` ten times, and every one of the 10 runs selected the 2 files (neither of the 2 runs with 0 files reproduced). The copy of a dry run also reads the file, so the atime becomes the time that this code read it. In the measurement of 2026-12-08, I reproduced the condition in which the reselection after a dry run selects 0 files in 3 of 3 runs (see the explanation of `selection=ATIME` in "Processing flow"). Of the 0-file results of 2026-11-26 above, the real run right after the dry run has the same condition, but I have not explained why the real run with the same condition selected 7 files in the 7-file run.
- On the ETag, the official documentation and my measurement in this environment say the following. The official page ([Access point compatibility](https://docs.aws.amazon.com/fsx/latest/ONTAPGuide/access-points-for-fsxn-object-api-support.html), viewed 2026-11-26) says "The ETag reflects changes only to the contents of an object, not its metadata". In one measurement in this environment, three files with different content but the same size and the same mtime returned the same ETag. So this code treats a change of content that keeps the size and mtime as a change that the ETag and size check before a deletion does not catch. The check did detect a rewrite that kept the size and updated the mtime while the run waited for approval. Two runs showed this: step 3 of the 7-file run that includes 5.5 GiB, and the production run of the run that checked exclusions and approval.
- When you delete the last file through an Access Point, the empty parent directory is also deleted (confirmed in the run that checked exclusions and approval). The `CopyObject` of a restore creates the parent directory again.
- A restored file had owner 0:1, mode 644, and a modification time equal to the time of the restore. When I ran the generated `reapply.sh` as root on a host that mounts the volume over NFS, the file returned to its original uid, gid, mode, and mtime (1234:5678, 640, 2020-01-02 03:04:05). The SHA-256 of the content did not change.
- The restore state machine also selects a file that remained as `CHANGED` if a copy exists in the archive bucket. If the Access Point already has the same key, the item is `EXISTS` and this code does not overwrite it (confirmed for one item in the restore of the run that checked exclusions and approval).
- For the 5.5 GiB restore, the `Expedited` request was accepted, and the retrieval also finished within about 4 minutes.
- A run that nobody approved ended with `States.Timeout` after the wait for approval reached 1 hour 0 minutes 11 seconds, with `ApprovalTimeoutHours=1`. It went on to the rejection path of `summarize` and ended in `SUCCEEDED`. The items stayed `VERIFIED`, the files stayed on the volume, and `summarize` had deleted the task token parameter.
- A run that I stopped during the wait for approval left its task token. The `watchdog` function deleted it 2 hours 14 minutes after it was stored (the approval timeout of 1 hour plus 1 hour, and the schedule runs every 15 minutes). I confirmed this with the CloudTrail `DeleteParameter` event (by the role of the `watchdog` function).
- When I took a volume snapshot before the deletion, I could read the deleted file over NFS at `.snapshot/<name>/<path>`, and through an Access Point at the key `.snapshot/<name>/<path>`. Restoring over NFS with `cp -p` kept the owner, mode, and mtime. Restoring through the Access Point with `CopyObject` from the key `.snapshot/...` gave the Access Point user as the owner (0:1, 644) and the time of the copy as the mtime. The SHA-256 matched in both cases.
- Without a snapshot taken after I wrote the file, the capacity came back within 10 seconds after I deleted a 1 GiB file. With that snapshot, the snapshot used 1,253 MiB, which exceeds the 1,024 MiB reserved for snapshots, and about 229 MiB cut into the volume's used capacity. This agrees with the roughly 240 MiB of used capacity that remained.
- When the Access Point's file system user was a UNIX user other than root (`pcuser`, uid 65534), files in a directory that the user owns were deleted. In a root-owned directory with mode 755, the copy worked, but `DeleteObject` returned `AccessDenied`. The item stayed `DELETING`, the execution ended `SUCCEEDED`, the `summarize` result was `COMPLETED_WITH_ERRORS`, and the file remained.
- On second-generation Multi-AZ (`MULTI_AZ_2`, one HA pair, 384 MBps, ONTAP 9.19.1P4D1), archiving 3 files, approval, deletion, and an `Expedited` restore worked, and the result was `RESTORE_VERIFIED`. On an NTFS-style volume (an Access Point that uses a local Windows user of a CIFS server in a workgroup that had not joined Active Directory), archiving, deleting, and an `Expedited` restore of 3 files worked. The SHA-256 matched the original files.
- I copied a 51 GiB (54,760,833,024 B) file from an Access Point to a general purpose bucket with `aws s3 cp` (a multipart copy of 6,528 `UploadPartCopy` parts of 8 MiB). It took 3 minutes 9 seconds, 25 MB passed through the client's NIC, and the copy's SHA-256 matched. This did not go through this code. Without `allowOversize`, this code excludes files larger than 50 GiB.
- Even when the Access Point has no policy (`NoSuchAccessPointPolicy`), in the same account approval, selection, copy, `HeadObject`, and deletion worked with the stack's IAM roles alone (two 256 KiB files, `DEEP_ARCHIVE`, 2026-12-06 UTC, one run). So the policy that `tools/render_access_point_policy.py` generates is not required inside the same account. It is an additional restriction that narrows permissions.
- A SnapMirror destination (in the same SVM, policy `MirrorAllSnapshots`, a DP volume). After this code deleted 3 files, they remained on the destination until the next update. Restoring over NFS with `cp -p` kept the owner, mode, and mtime, and the SHA-256 matched. After one update, the deleted files were not in the destination's active file system. They were in the previous SnapMirror snapshot and not in the new one. I made two observations, once each. I did not measure the state after two or more updates, or the behavior with a policy that keeps snapshots. To keep a deleted file on the destination, I think you need a mechanism that retains a snapshot that holds the file, such as snapshots that you retain on the source (not confirmed).
- I ran an end-to-end test on an SVM that had joined Active Directory (AWS Managed Microsoft AD, `FileSystemAdministratorsGroup` set to "Domain Admins", with an intermediate OU, an NTFS-style volume, and a domain user as the Access Point user). Archiving, approval, deletion, and an `Expedited` restore of 3 files worked. The result was `RESTORE_VERIFIED`, and the SHA-256 matched. Then I revoked every inbound rule of the directory controller's security group, so that the domain controller was unreachable. Operations kept working for about 3 to 5 minutes. After that, `ListObjectsV2`, `GetObject`, and `PutObject` on that Access Point failed with `InvalidBucketState` ("The request is not valid for the current state of the bucket"), not `AccessDenied`. `HeadBucket` alternated between success and `409 Conflict`. The Access Point of an SVM on the same file system that had not joined AD kept working (the control). After I restored the rules, the Access Point recovered within 5 minutes. I observed this twice in one session (ONTAP 9.19.1P4D1).
- With `allowOversize: true`, I put a 51 GiB (54,760,833,024 B) file through this code (Fargate arm64, 2 vCPU, 8 GiB, `GLACIER`). Fargate ran the selection, hashing, and copy, and it took 13 minutes from the start to the approval request. The SHA-256 in the ledger matched the value that I computed over NFS. The object in the archive bucket had the same length and a CRC64NVME, and it became `DELETED` after approval (one run). A `Standard` restore of this file (`GLACIER`) finished about 3 hours 5 minutes after the request (one run).

#### Checks of LDAP UNIX users, UNIX volume auditing, retrieval waits, and OIDC (2026-12-09 UTC)

Conditions: ap-northeast-1, ONTAP 9.19.1P4D3, first-generation `SINGLE_AZ_1` (1,024 GiB, 128 MBps), a UNIX-style volume (the default Access Point user is root), and an NTFS-style volume (a workgroup CIFS server). The client is Amazon Linux 2023 (t3.large). The LDAP server is an Ubuntu 24.04 t3.small with OpenLDAP 2.6.10, plain text, and anonymous reads. The result tables give the count for each item.

- I created Access Points with an LDAP UNIX user as `UnixUser`, and checked the owner, the mode, a stop of the LDAP server, and a change of `uidNumber`.
- I added an NFSv4 audit ACE on a UNIX-style volume, and read the ONTAP audit records of S3 and NFS operations.
- I checked an ingest that waits for an S3 Glacier Flexible Retrieval `Standard` retrieval, with 5 files each on stacks with `ApprovalValidityHours` 1 and 24.
- I ingested 1,000 files into an NTFS-style volume.
- With an OIDC identity from Amazon Cognito, I checked the role assumption, the Access Point policy, CloudTrail, and the records on the file side. I tried S3 Access Grants.
- The results are in "[Results of the LDAP, OIDC, UNIX audit, and retrieval wait checks](#results-of-the-ldap-oidc-unix-audit-and-retrieval-wait-checks)".

#### Additional checks (2026-12-09 to 2026-12-10 UTC)

Conditions: ap-northeast-1, ONTAP 9.19.1P4D3, first-generation `SINGLE_AZ_1` (1,024 GiB, 128 MBps). The number of runs for each item is in "[Results of the additional checks](#results-of-the-additional-checks)" and in each subsection. I created the AD-joined SVM on a separate file system of the same configuration.

- I checked ingest that waits for the retrieval of S3 Glacier Deep Archive `Standard` and `Bulk` and of S3 Glacier Flexible Retrieval `Standard` (serial, `MapConcurrency=1`), with 5 files each
- I checked ingest from an SSE-KMS source bucket while changing the permissions of the roles
- I checked the change of an LDAP `uidNumber` and the ONTAP `unix-user` cache, LDAPS and STARTTLS, OIDC group filtering, token expiry, and SAML 2.0
- On an AD-joined SVM, I checked the owner and ACL of ingested files, the use of an AD name for a UNIX Access Point, Kerberos NFS, and 1,000 files under a parent with inheritance turned off
- I measured the 10 ingest cases again, 3 runs each (no approval, approval, rejection, approval by the same principal, timeout, `Expedited`, existing key, POSIX metadata, above 50 GiB, Fargate)

### What I did not check

- Retries after an S3 HTTP 503 `SlowDown` (it did not happen on AWS). The S3 service model has no error type for `SlowDown`. Two errors that I saw on AWS and that the model does not contain (a 409 for a duplicate restore request and a 412 for a failed precondition) both came back as `S3.S3Exception`. So the S3 SDK integration tasks retry `S3.S3Exception` together with `S3.SlowDownException`. A 412 is also retried up to 3 times, and then the file becomes `CHANGED`. Reason category: technically difficult (I had no means to trigger it on purpose).
- Throttling of `kms:Verify`. Reason category: technically difficult (it needs a request rate above the KMS quota).
- The use of SMB by this code itself. Reason category: out of scope (this code does not use SMB). On 2026-12-09, I did open ingested files over SMB from Windows to check their ACLs ("Results of the permission and audit checks").
- Approval paths other than SNS and Parameter Store. Reason category: out of scope (this code does not implement them).
- A configuration that uses a local group of a workgroup server in the ACL, audit logs in EVTX format, and setting a SACL with the ONTAP CLI (`vserver security file-directory ntfs sacl`). Reason category: out of scope (the NTFS checks of 2026-12-09 covered local users, the XML format, REST, and SMB).
- The ONTAP audit of an Access Point of an LDAP user. Reason category: time (I measured the UNIX-style audit with Access Points of root and of a local UNIX user).
- The behavior of an NTFS volume when you run `reapply.sh` over NFS. Reason category: out of scope (the write path is NFS root, and its effect on NTFS owners is a separate question).
- NTFS checks of an ingest with `RequireSeparateApprover=true`, of files larger than 5 GiB and the Fargate path, and of objects of 1 MiB or more. Reason category: time (I skipped creating the roles for the starter and the approver; the objects in the AD-joined checks were 21 bytes).
- Further SAML and OIDC items: renewing the certificate in the IdP metadata, SAML encryption, an assumed session after token invalidation in OIDC (`GlobalSignOut`), and a design that separates the IAM OIDC `aud`. Reason category: out of scope. Which of `NotOnOrAfter` of the SAML `SubjectConfirmationData` (1 minute) and `Conditions` (5 minutes) is effective. Reason category: time
- TLS for LDAP: certificate expiry (reason category: technically difficult; OpenSSL 3.0 `x509 -req` cannot create a certificate with a past expiry date), several LDAP servers, and the specification of the LDAPS procedure (reason category: time)
- Ingest on an AD-joined SVM: objects of 1 MiB or more, and removing `Everyone` later from a parent with inheritance turned off (reason category: out of scope). Waiting until a Kerberos ticket expires, the NFSv4 Kerberos audit event (it did not appear, but I did not check whether the audit event types were narrowed), and separating the cause of the failed `sec=sys` mount (reason category: time)
- Ingest that waits for a retrieval: how many minutes each file's retrieval took, the minute-level completion time of `Bulk` (reason category: time; the polling record has gaps), the copy after an S3 Glacier Flexible Retrieval `Bulk` retrieval (reason category: time), the permissions of the Fargate task role for an SSE-KMS source, and the limit of several parallel Fargate tasks above 5 GiB (reason category: out of scope)

### Ingest results

The environment is 2026-12-07 (UTC), ap-northeast-1, first-generation `SINGLE_AZ_1` (128 MBps), ONTAP 9.19.1P4D1, a UNIX-style volume that I created for this check (UNIX root as the Access Point user), `ApprovalSigning=true`, `ApprovalTimeoutHours=1`, `RestorePollMinutes=1`, and `MapConcurrency=1`. Fargate is arm64 with 2 vCPU and 8 GiB. I ran each case once. The durations are the times in the Step Functions execution history.

| Case | Result | Duration |
|---|---|---|
| `requireApproval: false`, S3 Standard objects of 64 B and 1 MiB | Both items were `INGEST_VERIFIED`. The expected value was the source's CRC64NVME. The SHA-256 that I read over NFS matched the source. | 9.3 seconds for the whole run (1.9 and 2.4 seconds per file) |
| The same 2 objects, with `requireApproval` omitted (default `true`) | While the run waited for approval, the Access Point had 0 files at the destination, and the ledger was `INGEST_LISTED`. I approved 27 seconds after the start, and both items became `INGEST_VERIFIED`. | 38.1 seconds for the whole run (2.2 seconds to record the approval, 7.4 seconds to copy and verify) |
| A rejected approval (`send-task-failure`) | `REJECTED_OR_TIMED_OUT`. The Access Point had 0 files, and the ledger stayed `INGEST_LISTED`. | 0.7 seconds from the rejection to the end |
| An approval by the same principal as the one reported as the starter | `APPROVAL_REFUSED`. The Access Point had 0 files, and the ledger stayed `INGEST_LISTED`. | 1.7 seconds from the approval to the end |
| An approval timeout (`ApprovalTimeoutHours=1`) | The wait for approval ended with `States.Timeout` exactly 1 hour 0 minutes 0 seconds after the request, and the result was `REJECTED_OR_TIMED_OUT`. The Access Point had 0 files, and the ledger stayed `INGEST_LISTED`. The task token parameter was gone. | 1.6 seconds from the timeout to the end (3,602.5 seconds for the whole run) |
| A 256 KiB S3 Glacier Flexible Retrieval object, `tier: Expedited` | `Expedited` was accepted, and I did not need to switch to `Standard`. This code requested the retrieval 0.8 seconds after the run started. The first check at the 1-minute interval (after 61 seconds) found it incomplete, and the second (after 122 seconds) found it complete, and the item became `INGEST_VERIFIED`. | 128.2 seconds for the whole run |
| The Access Point already has the same key (64 B on the Access Point, 128 B at the source) | `EXISTS`. The file on the Access Point stayed 64 B. The result was `COMPLETED`. | 5.0 seconds for the whole run |
| With POSIX metadata (`file-owner` 1234, `file-group` 5678, `file-permissions` 0100640, `file-mtime` 2020-01-02 03:04:05 UTC) | `INGEST_VERIFIED` and `reapply.sh`. Right after the copy, over NFS the file was 0:1 with mode 644. After I ran `reapply.sh` as root, it was 1234:5678, mode 640, and mtime 2020-01-02 03:04:05 UTC. The SHA-256 did not change. | 5.9 seconds for the whole run |
| A 10 MiB object that has a multipart SHA-256 (you cannot use it as a whole-object value) | Before the copy, the `ingest` function read the source and computed SHA-256 and CRC64NVME (0.6 seconds). `INGEST_VERIFIED`. The NFS SHA-256 matched the source. | 6.3 seconds for the whole run |
| 54,525,952,000 B (about 50.8 GiB, S3 Standard) | `RESTORED_IN_BUCKET`. The Access Point had 0 files. The result kept the `s3Uri`, and `outcome` was `COMPLETED_WITH_ERRORS`. | 5.1 seconds for the whole run |
| 5,452,595,200 B (about 5.08 GiB, S3 Standard, Fargate) | Fargate ran both the copy and the read-back. `INGEST_VERIFIED`. The NFS SHA-256 matched the source. The owner was 0:1, and the mode was 644. | 257.8 seconds for the whole run (150 seconds for the copy task, 102 seconds for the read-back task) |

In this check, new objects that I put into S3 with `PutObject` had a CRC64NVME even though I specified no checksum (`ChecksumType` of `HeadObject` was `FULL_OBJECT`). So the path that reads the source before the copy and computes the checksums ran for only one case, the multipart SHA-256 object.

### Approval signature results

The environment is ap-northeast-1, 2026-11-29 (2026-11-30 in Japan time), one stack with `ApprovalSigning=true`. Each run had 2 or 3 files of 256 KiB. The archive storage class was S3 Glacier Flexible Retrieval, and the volume was an NFS volume with FSx for ONTAP S3 Access Points. For the cases that check a rejection, I called the `delete` function directly while the approved execution was still running.

| What I checked | Result |
|---|---|
| A normal run | This code wrote a signed record. `aws kms verify --message-type DIGEST` on its `payloadSha256` returned `SignatureValid: true`, and with an all-zero digest it returned `KMSInvalidSignatureException`. |
| I rewrote `approvedBy` in the ledger after an approval | `NOT_APPROVED` (`approval signature invalid`). The file stayed on the volume. |
| I increased the size of one item by 1 in the signed record | Rejected the same way. The file stayed. |
| I deleted the signed record | Rejected the same way. After I restored the record, the same file was deleted. |
| The audit tool (both `--key-id` and `--offline-public-key`) | `OK` for a chain of 6 records. When I rewrote the record in the middle, it printed `BREAK` (`payloadSha256 does not match the payload`) and exited with code 1. The records before and after were `OK`. |
| CloudTrail | All 6 `SendTaskSuccess` events came from the approver and matched `approvedBy`. The 6 `kms:Sign` events by the role of the `approval` function matched the 6 signed records. The 8 `DeleteObject` data events by the role of the `delete` function matched the 8 `DELETED` items, and no event went to a file that I rejected. `validate-logs` reported that the digest files and the log files of the data event trail were valid. |
| I replaced the signed record of one execution with a copy of a valid record of another execution | The audit tool reported `BREAK` (`prevSignature` was not the signature of the previous record, and the chain head differed) and exited with code 1. When I restored the earlier object version, it returned to `OK`. You can return to an earlier version only when versioning is on for the archive bucket. With the default (`EnableArchiveVersioning=false`) you cannot. The record of this check does not show the versioning setting I used. |
| I deleted the item at the head of the ledger chain | The audit tool reported `BREAK` (the item at the head of the chain is missing) and exited with code 1. |
| The next approval after that deletion | This code accepted it, and the file was deleted (the `delete` function does not check that the chain is continuous). The `prevSignature` of that record was empty, and the audit tool reported `BREAK` for it. |

I read the `kms:Sign` and `SendTaskSuccess` events from the CloudTrail event history, because the trail that recorded management events in that account had log file integrity validation turned off. Step 1 of "Matching against CloudTrail" needs that validation turned on.

I checked the following with unit tests (moto) only.

- A rewrite of `approvedAt`, size, ETag, or checksums in the ledger.
- A signature made with a different key.
- A failure or an unreachable `kms:Verify`.
- `ApprovalSigning=false`, and concurrent approvals.
- The deletion of a record in the middle, or of the last record.

I did not check throttling of `kms:Verify`, or a run of 4 files or more. I checked three rows of the table on 2026-11-29 to 2026-11-30 (UTC) in the same environment. The three rows are: replacing a signed record with a copy of another execution's valid record, deleting the item at the head of the ledger chain, and the next approval after that deletion.

### Results of the checks of the changed version

The environment is the one in "Checks of the changed version on a real environment (2026-12-08 UTC)". I ran each case once (where a case states a count, it is that count). I measured only the ingest of 1,000 files twice, with `MapConcurrency` of 1 and of 4.

| What I checked | Result |
|---|---|
| The flow from approval to deletion (3 files, `dryRun=false`, the starter and the approver in sessions of different roles) | `COMPLETED`. The ledger had 3 items in `DELETED`, and `deletedBy` was the approver's session. The files on the volume were gone. `tools/verify_approval_chain.py` returned `OK` (1 record) and matched the head of the chain. |
| After the approval and before the deletion, I overwrote the copy in the archive bucket with different content | `NOT_VERIFIED`. With a `put-object` without a checksum, the reason was `ChecksumSHA256 absent on the archived object`. With a `put-object` that had the SHA-256 of the different content, it was `ChecksumSHA256 differs`. The files stayed on the volume, `outcome` was `COMPLETED_WITH_ERRORS`, and they appeared in `notDeleted`. The ledger `status` stayed `APPROVED`. |
| Before the approval, I rewrote `selectionRule.olderThanDays` in the manifest | The approval recorded `{approved: false, reason: MANIFEST_CHANGED}`, and `outcome` was `APPROVAL_REFUSED`. The ledger stayed `VERIFIED`, this code wrote no signed record, and the files stayed. |
| A `resume` with signing (15 files, stopped after 2 deletions) | This code wrote a new approval record, and all 15 files became `DELETED`. The record of the first round had a `BREAK` (the manifest was overwritten). For the flow, see "Recovering an interrupted deletion". |
| A restore when the Access Point already has the same key (`Expedited`, restore polling interval of 60 seconds, and I wrote different content to the Access Point before the S3 Glacier retrieval finished) | The item was `EXISTS`, the file on the volume kept the content that I wrote, the ledger stayed `DELETED`, and `outcome` was `COMPLETED`. The reason was not in the ledger. It was only in the execution output. |
| A restore when the copy in the archive bucket was gone | The item was `FAILED` (`S3.NoSuchKeyException`), `outcome` was `COMPLETED_WITH_ERRORS`, and the ledger stayed `DELETED` and had `restoreOutcome=FAILED` and `restoreError` (the AWS SDK error as a JSON string). This code wrote nothing to the volume. |
| A restore start with `RestorePollMinutes=1` and `RestoreMaxWaitHours=72` | CloudFormation accepted the update, and the restore failed in 1 second with `InvalidConfiguration` (60480 events). |
| Ingest, after I rewrote `size` in the ledger following the approval (with signing, during the `Expedited` retrieval wait for S3 Glacier Flexible Retrieval) | The item was `NOT_APPROVED` and was not copied. `outcome` was `COMPLETED_WITH_ERRORS`, and the item appeared in `notCopied` of the result. The ledger stayed `INGEST_APPROVED` with no reason. The audit tool did not report this rewrite (this version of the audit tool did not compare ledger values). |
| Ingest with `ApprovalSigning=false` (3 files) | All 3 items were `INGEST_VERIFIED`. There was no signed record, and the ledger had no `approvalSigKey` and no `approvalPayloadSha256`. |
| Ingest after I rewrote the approval time in the ledger to 2026-12-07T10:00Z (`ApprovalValidityHours=24`. This is a reproduction by a rewrite, not a real wait) | The ledger had `notCopiedReason=APPROVAL_EXPIRED` (the `status` was `INGEST_APPROVED`). The key appeared in `approvalExpired` and `notCopied` of the result, and `outcome` was `COMPLETED_WITH_ERRORS`. I did not check a real wait that exceeds the approval validity. |
| Ingest of 1,000 files (objects of 1 KiB, S3 Standard, `maxFiles` of 1,000) | With `MapConcurrency=1` it took 37 minutes 46 seconds, and with 4 it took 10 minutes 7 seconds (3.7 times faster). In both runs, 1,000 items were `INGEST_VERIFIED`. The times include an approval wait of 13 seconds. The child execution of one file had 11 state transitions and 3 Lambda invocations. I did not estimate the cost (I could not get the unit prices). |
| Ingest `INGEST_MISMATCH` (3 objects of 128 MiB. I ran a process in parallel that overwrote the key with 21 bytes right after the key appeared in the Access Point) | All 3 items were `INGEST_MISMATCH`, `outcome` was `COMPLETED_WITH_ERRORS`, and `mismatches` had 3 items. The overwritten 21-byte files stayed on the Access Point. The overwrite came 58 to 169 ms after the key became visible. I did not try small objects. |
| An ingest retrieval from S3 Glacier Flexible Retrieval (`GLACIER`) with `Standard` (four 256 KiB objects requested together with `MapConcurrency=4`, and a fifth that waited for a free slot) | The retrieval finished 3 hours 2 minutes 23 seconds, 3 hours 4 minutes 23 seconds, 3 hours 12 minutes 26 seconds, and 3 hours 13 minutes 27 seconds after the request (checked every 60 seconds, 2026-12-08, one run). AWS documents 3 to 5 hours. The four requests went out within 0.2 seconds, and they did not finish together. In another run, one object with `MapConcurrency=1` and a check every 30 minutes finished in 3 hours 0 minutes to 3 hours 30 minutes. The fifth file started after the first finished, 3 hours 2 minutes later. I did not measure the effect of object size (all 256 KiB), the time of day, or a second run. |
| The copy of an ingest after a `Standard` retrieval, and a 5-file wait with `MapConcurrency=1` | Not observed in these runs. Both runs (10 files in total) came after the `ApprovalSigning` switch, so the signature check refused every file with `NOT_APPROVED` and reason `APPROVAL_SIGNATURE_INVALID`. The last refusal came 3 hours 14 minutes and 3 hours 30 minutes after the approval, inside the 24-hour validity, so it was not an expiry. In the `MapConcurrency=1` run, files 2 to 5 were refused 3 hours 30 minutes after the approval, before any retrieval request. I observed the copy after a retrieval on 2026-12-09 in another environment ("Results of the LDAP, OIDC, UNIX audit, and retrieval wait checks"). I measured the serial run of 5 files with `MapConcurrency=1` separately on 2026-12-10 ("Results of the additional checks") |
| Switching `ApprovalSigning` from `true` to `false` and back to `true` (2 minutes, 2026-12-08) | The update to `false` deleted the alias and kept the key, and the update to `true` created a new key. All 10 files of the 2 ingest runs that I approved before the switch ended `APPROVAL_SIGNATURE_INVALID` with `kms:Verify failed: KMSInvalidSignatureException`. The ledger stayed `INGEST_APPROVED` with no reason. |
| The audit tool against the whole chain (15 records) | With concurrent approvals, the tool sorted two approvals 9 ms apart by time. So 3 records had a `BREAK` (`prevSignature is not the signature of the record before it`) although the chain was valid. The head of the chain matched the last record. The `BREAK` of the first round (the `resume` overwrote the manifest) was 1 more. The other records, including the record of 1,000 files, were `OK`. |
| The update of the atime (3 files each, atime set to 10 days before, then `olderThanDays=5`) | The explanation of `selection=ATIME` in "Processing flow" has the details. The atime became the current time in 3 of 3 runs after the dry run read, and in 3 of 3 runs after an NFS read and `touch -a`. The delay was more than 7 seconds and within 28 seconds (3 runs). I have not explained the 2 cases in which the selection right after I set the atime back selected 0 files. |
| The ETag and the update time after `chown` and `chmod` (3 files of 100,000 bytes) | For all 3 files, the ETag and `LastModified` did not change. 3 files with the same content had 3 different ETags. |
| In a bucket with versioning enabled, I replaced the same key with `CopyObject` to `GLACIER` | The storage class of the old version stayed `STANDARD`, and the new version was `GLACIER`. |
| The archive bucket of a stack with `EnableArchiveVersioning=false` | `get-bucket-versioning` returned `Suspended`. `DeleteObject` added a `null` delete marker. |

The checks found the following defects. This table also shows the state after I fixed each one. I checked the fixed code with unit tests (moto) only, and I have not deployed it to a real environment.

| Defect that the checks found | State after the fix |
|---|---|
| A `resume` overwrote `manifests/<runId>.json`, and the audit tool reported a `BREAK` on the first round. | I separated the manifests by round (`manifests/<runId>/resume-<n>.json`). Unit tests only. |
| With concurrent approvals (a few milliseconds apart), the audit tool reported a `BREAK` on records of a valid chain. | I changed the tool to walk the chain in order. Unit tests only. |
| The audit tool did not report a rewrite of `size` in the ledger after the approval. | I changed the tool to compare the ledger values. Unit tests only. |
| A restore did not write the result file. | I changed it to write the file. Unit tests only. |
| The reason for `EXISTS` of a restore was not in the ledger. | I changed it to write the reason to the ledger. Unit tests only. |
| CloudFormation accepted a pair of `RestorePollMinutes` and `RestoreMaxWaitHours` that does not fit. | I added `Rules` to the template. I checked it with `cfn-lint` and the SAM translation, and I have not checked the evaluation in CloudFormation. |
| Switching `ApprovalSigning` created a new signing key, and this code refused every approval from before the switch. With `MapConcurrency=1`, this code found the refusal only when each file's turn came. | I did not fix this. I wrote the switching conditions in the `ApprovalSigning` row, in Signing key storage, and in the parameters that you do not change after deployment. |
| An ingest signature failure, the `Suspended` state of `EnableArchiveVersioning=false`, and the atime update of a dry run. | I did not change the code. I wrote the actual behavior in this README. |

### Results of the permission and audit checks

The environment is the one in "Checks of permissions and auditing on ingested files (2026-12-09 UTC)". Each count in the table is the number of successes or expected results over the number of attempts.

| What I checked | Workgroup (local users) | AD-joined (domain users) |
|---|---|---|
| Owner and ACL (under a parent that inherits only Everyone) | `CopyObject` 3/3 and `PutObject` (control) 3/3: the owner is the Access Point user, and the ACL is one inherited entry (Everyone, Full Control). The owner of an implicitly created directory is the same. | `CopyObject` 4/4 and `PutObject` (control) 4/4: the same. The group is `Domain Users`. The owner shown by ONTAP REST also matched. |
| A parent ACL that contains the Access Point user (inheritance stopped, ACEs written explicitly) | `CopyObject` succeeded 6/6 for each of 2 parents with different conditions. The parent ACE was inherited by the files (`ID`) and the directories (`OICIID`). | `CopyObject` 8/8 (4 into existing directories and 4 into implicitly created directories, including 2 levels) and `PutObject` 6/6 succeeded under a parent that contains GrpA. The 3 parent entries were inherited, and `apply_to` in ONTAP REST matched the Windows display. |
| A parent ACL that does not contain the Access Point user | `CopyObject` 6/6 failed with `AccessDenied`. Neither the file nor the implicit directory was created. | `CopyObject` 3/3, `PutObject` 4/4 (including 1 into an implicit directory), and a listing 1/1 failed with `AccessDenied`. |
| Allow and deny over SMB | The allowed user succeeded in reading 9/9 and appending 9/9. The user who is not allowed was denied in reading 9/9, appending 9/9, and listing the parent 3/3. For the 6 control files that inherit only Everyone, both users succeeded 6/6. For files ingested by the state machine, the allowed user succeeded 7/7 and the user who is not allowed was denied 7/7. | The allowed user succeeded in reading, listing, creating, and appending 3/3. The user who is not allowed was denied 3/3 (2 denials and 1 "An unexpected network error" for the listing). The administrator user, who belongs to neither group, was also denied 3/3 (only reading the parent ACL succeeded 3/3, because that user is the owner). In the Everyone control, all 3 users succeeded 3/3. |
| ONTAP audit (S3 path) | Under a parent with a SACL, 3 `CopyObject` and 3 `PutObject` calls were recorded as 4656 (Create Object), and 3 `GetObject` calls as 4663 (Read Object). All have `Source=HTTP`, a SID only, and `SubjectUserName` of `Not Present`. No 4663 appeared for the written data. Under a parent without a SACL, there were 0 records. | 3 `CopyObject` and 3 `PutObject` calls were recorded as 4656, and 1 `GetObject` call as 4663. All have `Source=HTTP` and a SID only (`Not Present`). `CopyObject` and `PutObject` have the same fields and the same `HandleID` form. The read of the copy source does not appear. Under a parent without a SACL, there were 0 records. |
| ONTAP audit (SMB path) | The allowed user read 6 files. 4656 (Open Object) and 4663 were recorded with `Source=CIFS`, and the user name was resolved. | 3 reads by the allowed user, 3 reads by the user who is not allowed, and 1 write were recorded with `Source=CIFS`, and the user name and the domain name were resolved. The logon is 4624, Kerberos. |
| CloudTrail data events | 36/36 `CopyObject` calls were recorded (30 successes and 6 `AccessDenied`). I could read `userIdentity`, the destination key, and `x-amz-copy-source`. Each `CopyObject` added one `GetObject` record (`AWS Internal`). The logs arrived 9 to 301 seconds after the events (median 221 seconds). | 122/122 `CopyObject` calls were recorded (94 successes, 3 `AccessDenied`, and 25 `InvalidBucketState`). I could read the same fields, and 122 `AWS Internal` `GetObject` records were added. The file system user appears in no event. The logs arrived 10 to 457 seconds after the events (median 154 seconds). `resources` shows the source key in the form of an object under the Access Point (the source is another bucket, so no resource has this ARN). |
| An object with POSIX metadata | `CopyObject` COPY 3/3 and REPLACE 3/3 returned no error. The owner is the Access Point user, the ACL is one inherited Everyone entry, and the modification time is the time of the copy. `HeadObject` returned the values that I passed. In the control UNIX Access Point (3/3), the owner and the other attributes were not reflected either. | `CopyObject` COPY 3/3, `PutObject` 3/3, and REPLACE 1/1 gave the same result. The control without metadata (3/3) had the same owner and ACL. There is no alternate data stream for the metadata. |
| A run of the ingest state machine (once) | 5 files reached `INGEST_VERIFIED`, `bytesCopied` was 60, and the run took 26 seconds (including the approval operation, with `RequireSeparateApprover=false`). The owner is the Access Point user, and the ACL is inherited from the parent that I set. `reapply.sh` was generated, and I did not run it. | I did not measure this. |
| An unreachable domain controller (once) | Not applicable. | After I deleted all inbound rules, `CopyObject` and `PutObject` failed with `InvalidBucketState` starting 65 seconds later. After I restored the rules, the last failure of `CopyObject` and `PutObject` came 1,076 seconds later, and that of `ListObjectsV2` 1,350 seconds later. Of 84 calls after the restore, 21 `CopyObject`, 23 `PutObject`, and 21 `ListObjectsV2` calls failed. `HeadBucket` and `ListObjectsV2` sometimes succeeded while `CopyObject` and `PutObject` were failing. |

**One measurement was wrong.** In the first workgroup check, the read by the user who is not allowed succeeded 6 of 6 times. I think the connection reused an earlier connection to the same server IP address (a different share, for audit logs, under a different user), or the connection had failed. I had discarded the result of each connection, so I did not read the error. After I deleted all connections and measured again, 7 of 7 reads were denied. From then on, I displayed the success or failure of each connection.

Three results differed from my expectation. On the AD-joined SVM, I expected `SubjectUserName` in the ONTAP audit to resolve on the S3 path as well, but it stayed `Not Present` (Windows can translate the SID to `<domain>\<user name>`). The administrator user of the directory was not a member of Domain Admins, and when I did not put it in the parent ACL, listing under the parent failed. When I did not delete the audit configuration before deleting a volume that had auditing enabled, the deletion of the volume and the SVM stopped.

### Results of the LDAP, OIDC, UNIX audit, and retrieval wait checks

The environment is the one in "Checks of LDAP UNIX users, UNIX volume auditing, retrieval waits, and OIDC (2026-12-09 UTC)". Each count in the tables is the number of expected results over the number of attempts. Times are UTC.

These are the results of creating Access Points with an LDAP UNIX user. The create API returned `CREATING` every time.

| What I checked | Result |
|---|---|
| `ldapuser1`, before the LDAP setup | `FAILED` 1/1 (44 seconds). `Failed to lookup the provided user in ONTAP.` |
| `ldapuser1`, with LDAP and ns-switch set | `AVAILABLE` 3/3 |
| `ldapuser2`, same setup | `AVAILABLE` 1/1 (24 seconds) |
| Control: the ONTAP local UNIX user `localuser1` | `AVAILABLE` 3/3 (29 to 40 seconds) |
| Control: `nosuchuser`, which is in neither LDAP nor the local users | `FAILED` 3/3 (45 seconds) |
| The numeric UID `20001` as the name | `FAILED` 3/3 (45 seconds) |
| Control: `ldapuser5`, with `ldap` removed from `passwd` and `group` of ns-switch | `FAILED` 3/3 (39 seconds) |
| The same `ldapuser5`, 70 seconds after I set `files,ldap` back | `AVAILABLE` 3/3 (23 seconds) |

`OntapError` of `LifecycleTransitionReason` was empty in every `FAILED` case, and only `Message` held a value.

These are the owner and the mode 640 read results. The directory is `t1/` of the volume (mode 777), the copy source is a general purpose bucket in the same account, and NFSv3 owners come from `ls -ln`.

| What I checked | Result |
|---|---|
| Owner (NFSv3). On the Access Points of `ldapuser1`, `ldapuser2`, and `localuser1`, 3 `CopyObject` and 3 `PutObject` calls each | 6/6 each: 20001:20100, 20002:20200, and 30001:30100. The mode is 644 in every case. ONTAP does not use `memberUid` of `ldapgrp`. |
| Owner (NFSv4.1) | 65534:65534 on all three Access Points. I did not set the ID domain mapping. |
| Read a file with mode 640 (switching uid and gid with `setpriv`) | uid 20001 with gid 20100 read the file over NFSv3 3/3. uid 20002 with gid 20200 got `Permission denied` 3/3. NFSv4.1 gave the same result once each. S3 `GetObject` succeeded 3/3 on the Access Point of `ldapuser1` and got `AccessDenied` 3/3 on the Access Point of `ldapuser2`. |

These are the results of stopping the LDAP server (I stopped `slapd` and confirmed that port 389 was closed). Each probe ran `CopyObject`, `PutObject`, and `describe-s3-access-point-attachments` as one set, at regular intervals.

| Condition | Result |
|---|---|
| Default `ttl=P1D`. 15:26:04 to 15:31:12 (5 minutes 8 seconds). 14 sets at about 21-second intervals. The Access Point of `ldapuser1` | 28/28 succeeded (0.30 to 0.67 seconds). The state stayed `AVAILABLE`. |
| `ttl=PT1M`. 15:32:30 to 16:04:55 (32 minutes 25 seconds). 48 sets (18 at 12-second intervals and 30 at 55-second intervals). The Access Point of `ldapuser3` | 96/96 succeeded (0.28 to 0.79 seconds). The state stayed `AVAILABLE`. `MISCONFIGURED` did not occur. |
| `ttl=PT1M`. 2026-12-10 04:39:29 to 10:39:36 (6 hours 0 minutes 7 seconds). 25 sets (every 15 minutes). 3 Access Points of the LDAP user `ldapuser1` and 3 of an SVM-local user | 150/150 succeeded (0.70 to 1.35 seconds, one call 11.21 seconds). All 6 stayed `AVAILABLE`. `MISCONFIGURED` did not occur. Creating during the stop gave `AVAILABLE` 3/3 for `ldapuser1` and `FAILED` 3/3 for the never-resolved `ldapuser9` |
| Create an Access Point during the stop, with a resolved name (`ldapuser1` about 3 and 13 minutes after the stop, and `ldapuser3` 13 minutes after) | `AVAILABLE` 3/3 (12 to 22 seconds) |
| Create during the stop with `ldapuser9`, which is not in LDAP | `FAILED` 1/1 (43 seconds) |
| Change the LDAP `uidNumber` of `ldapuser3` from 20003 to 29003 (16:05:47, with LDAP running) | Three `PutObject` calls on the existing Access Point (after 5 seconds, about 1 minute 20 seconds, and about 3 minutes 50 seconds), and one call on a new Access Point that I created about 4 minutes later with `ttl=PT1M`, all created files with the uid 20003 from before the change. |

These are the results for the NFSv4 audit ACE on a UNIX volume. I set `v40_features.acl_enabled` and `v41_features.acl_enabled` on the SVM to `true` (confirmed by a read-back, once), and I added `U:fdSF:EVERYONE@:rwaDdxtTnNcCoy` to the parent `t2/audited/`. `t2/plain/` is the control without an audit ACE. The operations were S3 `CopyObject`, `PutObject`, and `GetObject` (the Access Point of root, 3 times each), NFSv3 writes and reads, NFSv4.1 writes and reads (root), and an NFSv4.1 write as `uid 20001` (once).

| What I checked | Result |
|---|---|
| 9 S3 operations (`audited`) | 9/9 succeeded. `AccessDenied` did not occur. There were 6 records of `4656 Create Object` and 3 of `4663 Read Object`, with `Source=HTTP` and `SubjectUnix Uid=0 Gid=1`. |
| NFS writes | NFSv3: `4656 Create Object` and `4663 Write Object` (`Uid=0 Gid=0`). NFSv4.1: `4656 Open Object`, `4663 Write Object`, and `4658 Close Object` (`Uid=0`; the write as `uid 20001` shows `Uid=20001 Gid=20100`). |
| NFS reads (after dropping the cache) | 9 records of `4663 Read Object` from 6 NFSv3 reads and 3 NFSv4.1 reads. Before I dropped the cache, there were 0 records. |
| All operations on `plain` (no audit ACE) | 0 records |

This is the ingest that waits for an S3 Glacier Flexible Retrieval `Standard` retrieval. The conditions are five 256 KiB objects (`GLACIER`, `tier=Standard`, `days=7`), a UNIX-style volume (Access Point of root), `ApprovalSigning=true` (not switched), `RequireSeparateApprover=false`, `MapConcurrency=5`, `RestorePollMinutes=30`, and `RestoreMaxWaitHours=72`. I started two stacks at the same time. The executions started at 15:22:18 to 15:22:19, and the approval was at 15:22:28.

| Item | `ApprovalValidityHours=1` | `ApprovalValidityHours=24` |
|---|---|---|
| Retrieval requests | 15:22:32 to 15:22:34 (5 requests) | 15:22:33 to 15:22:34 (5 requests) |
| From request to finished retrieval (`head-object` every 60 seconds) | 3 hours 1 minute 32 seconds to 3 hours 11 minutes | 3 hours 3 minutes 38 seconds to 3 hours 8 minutes 54 seconds |
| Time when the execution noticed completion (7th check at 30-minute intervals) | 18:52:40 to 18:52:41 | 18:52:40 to 18:52:41 |
| Result | 5/5 `APPROVAL_EXPIRED` (`COMPLETED_WITH_ERRORS`). No copy, and `bytesCopied=0`. The ledger stayed `INGEST_APPROVED`, and every item has `notCopiedReason=APPROVAL_EXPIRED`. | 5/5 `INGEST_VERIFIED` (`COMPLETED`). `bytesCopied=1,310,720`. |
| Whole execution | 3 hours 30 minutes 26 seconds | 3 hours 30 minutes 28 seconds |

The execution noticed completion up to 28 minutes 34 seconds after the retrievals finished (18:24 to 18:33). `APPROVAL_SIGNATURE_INVALID` did not occur. The 4-file retrievals of 2026-12-08 took 3 hours 2 minutes to 3 hours 13 minutes, which is the same range as this time.

This is the ingest of 1,000 files into an NTFS-style volume. The conditions are 1,000 objects of 1 KiB (`t4src/`), `MapConcurrency=4`, a WINDOWS Access Point (a local user of the workgroup server), and explicit ACEs that I added to the destination parent with ONTAP REST.

| What I checked | Result |
|---|---|
| One ingest | 1,000/1,000 `INGEST_VERIFIED`. It started 7 seconds after the approval. The whole execution took 10 minutes 2 seconds (the ingest Map took 9 minutes 43 seconds). `bytesCopied=1,024,000`. Mismatches, failures, and existing keys: 0. |
| One sampled file | The owner is the Access Point user. The ACL inherits the 3 entries of the parent (Administrators, the Access Point user, and Everyone). I could not remove the inherited `Everyone` entry with REST, so it remained. |

The UNIX ingest of 1,000 files took 10 minutes 7 seconds on a different file system (2026-12-08, `MapConcurrency=4`). Each is one measurement, so I do not read the 5-second difference as a difference in speed.

These are the results for the OIDC identity and S3 Access Grants. The IdP is an Amazon Cognito user pool (users `oidc-allowed` and `oidc-denied`, the group `ingest-writers` has only `oidc-allowed`, and the ID token is valid for 60 minutes). The Access Point user is a local UNIX user of ONTAP.

| What I checked | Result |
|---|---|
| Assume the OIDC role with the token of `oidc-allowed`, then `CopyObject` | The assume succeeded 3/3, and `CopyObject` succeeded 3/3. |
| Assume the same role with the token of `oidc-denied` | `AccessDenied` 3/3 (the assume failed). |
| Control: assume a role with a different trust `sub`, with the token of `oidc-allowed` | `AccessDenied` 1/1 (the assume failed). |
| Control: `CopyObject` with an Identity Center role | 6/6 succeeded (3 before I attached the Access Point policy, and 3 after). |
| Access Point policy: the allowed role | 3/3 succeeded. |
| Same policy: a role that is not allowed (the assume succeeded) | `AccessDenied` 3/3. No file was created. |
| Same policy: the Identity Center admin role in the exception | 3/3 succeeded. |
| CloudTrail | 11 successful management events of `AssumeRoleWithWebIdentity`. The 4 failed attempts left 0 events in the trail that I used and in `lookup-events`. There were 15 `CopyObject` data events (OIDC 6, Identity Center 6, and `AccessDenied` 3), and each had one `GetObject` event (`AWS Internal`). |
| File side | All 12 files (6 from OIDC and 6 from Identity Center) have uid 30001, gid 30100, and mode 644. The ONTAP audit has 12 records of `4656 Create Object` with `Source=HTTP` and `uid=30001 gid=30100`. |
| S3 Access Grants: a grant to a prefix of a general purpose bucket (the control) | Created 1/1. `GetDataAccess` returned `s3://<bucket>/t5/*` (after I added `s3:GetDataAccess` to the role; before that, `AccessDenied`). |
| S3 Access Grants: a grant that targets an FSx for ONTAP Access Point | With the alias as the bucket, I could not create the grant 1/1 (`InvalidAccessGrant`, a message that the requested S3 bucket was not found). With the Access Point ARN form, I could not create it 1/1 (`The specified Access Grant is invalid`). `GetDataAccess` with the alias as the target returned `AccessDenied` (no grant). |
| Registering the location | `InvalidIamRole` when the trust policy had no `aws:SourceArn` (once). It succeeded after I added the conditions. At cleanup, I deleted the grant, the location, the instance, and the role. |

These results differed from my expectation.

- After I stopped the LDAP server, data operations on the Access Point did not fail once in 32 minutes. Changing `ttl` to `PT1M` gave the same result. In a 6-hour stop (one run), `CopyObject` through the existing Access Points also succeeded 150 of 150. Together with the `uidNumber` change that did not take effect, I read this as ONTAP keeping the resolved values somewhere (I did not check the mechanism).
- A failure to resolve the user was not an API error. It became `FAILED` about 40 seconds later.
- On NFSv4.1, in an environment where I had not set the ID domain mapping, both the LDAP users and the local users showed 65534.
- A numeric UID as the name of `UnixUser` gave `FAILED`.
- The audit of a creation on the S3 path held only `Create Object`, without the `Write Object` that follows an NFS creation.
- I could not write a group condition key in the trust policy of the OIDC role.
- A failed `AssumeRoleWithWebIdentity` did not appear in the trail that I used.
- The `userIdentity.type` of the data events for an OIDC identity was `AssumedRole`, and `WebIdentityUser` appeared only in management events.

### Results of the additional checks

The environment is 2026-12-09 to 2026-12-10 (UTC), ap-northeast-1, ONTAP 9.19.1P4D3, first-generation `SINGLE_AZ_1` (1,024 GiB, 128 MBps). A run count is the number of times I repeated the same procedure with a new name (user, Access Point, execution ID). All times are UTC.

Ingest that waits for an S3 Glacier retrieval: 5 objects of 256 KiB, a UNIX-style volume, `RestorePollMinutes=30` and `RestoreMaxWaitHours=72`.

| Storage class and `tier` | `MapConcurrency` | `ApprovalValidityHours` | Whole execution | Request to retrieval complete | Result |
|---|---|---|---|---|---|
| S3 Glacier Deep Archive, `Standard` | 5 | 72 | 8 hours 30 minutes 35 seconds | 8 hours 10 minutes to 8 hours 25 minutes | 5/5 `INGEST_VERIFIED` |
| S3 Glacier Deep Archive, `Bulk` | 5 | 72 | 36 hours 31 minutes 36 seconds | 36 hours 1 minute to 36 hours 31 minutes | 5/5 `INGEST_VERIFIED` |
| S3 Glacier Flexible Retrieval, `Standard` | 1 | 24 | 17 hours 31 minutes 14 seconds | within 3 hours 30 minutes per file | 5/5 `INGEST_VERIFIED` |

- Observation: as in the table above (one run each). The child executions of the serial run ran one at a time (started at 23:35:25, 03:05:38, 06:35:50, 10:06:04 and 13:36:16), about 3 hours 30 minutes 12 seconds each. The 5 `Bulk` files ran in parallel and all noticed the completed retrieval at the 73rd check, which runs every 30 minutes (the retrieval was still in progress at the 72nd check, 36 hours 1 minute after the request)
- What the specification says (AWS documents these as typical times, not as guarantees or maximums): S3 Glacier Flexible Retrieval `Standard` takes 3 to 5 hours, S3 Glacier Deep Archive `Standard` within 12 hours (9 to 12 hours through Batch Operations) and `Bulk` within 48 hours ([Understanding archive retrieval options](https://docs.aws.amazon.com/AmazonS3/latest/userguide/restoring-objects-retrieval-options.html), checked 2026-12-12)
- Judgment: what I can say: the observations are inside the specified ranges. Putting 3 hours 30 minutes per file into the formula (number of files ÷ `MapConcurrency`, rounded up) × (retrieval time + `RestorePollMinutes`) gives 17 hours 30 minutes, which matches the measured 17 hours 31 minutes 14 seconds. The default `ApprovalValidityHours=24` is too short for `Bulk` at 36 hours 31 minutes. What I cannot say: how many minutes each file's retrieval took, and the minute-level completion time of `Bulk` (reason: time; my local polling record has gaps and I did not measure again)
- Next step: set `ApprovalValidityHours` longer than your estimate. For S3 Glacier Deep Archive `Bulk`, 72 works. A serial run of 10 files would take 35 hours (a calculation, not measured), so 24 is not enough

Ingest from a source bucket encrypted with SSE-KMS: 3 objects of 256 KiB, with the default permissions the template creates for the roles.

| Condition | Runs | Result | Failing stage |
|---|---|---|---|
| Default roles (no `kms:Decrypt`) | 3 | `COMPLETED_WITH_ERRORS`, 3 `FAILED`, 0 B copied | `GetObject` in `HashSource` (`IngestFunctionRole`) got `AccessDenied` for `kms:Decrypt` (finished in 16 to 18 seconds) |
| `kms:Decrypt` added to `IngestFunctionRole` only | 1 | `COMPLETED_WITH_ERRORS`, 3 `FAILED` | One stage later, in `IngestCopy` (the S3 `copyObject` of Step Functions, `IngestStateMachineRole`), `S3.AccessDeniedException` |
| Added to both roles | 3 | `COMPLETED`, 3 `INGEST_VERIFIED`, 786,432 B | None |

- What the specification says: downloading an SSE-KMS object requires `kms:Decrypt` on the key ([Using server-side encryption with AWS KMS keys](https://docs.aws.amazon.com/AmazonS3/latest/userguide/UsingKMSEncryption.html), checked 2026-12-10). The template description also says it does not add it
- Judgment: two roles need the permission (the function that reads for hashing and verification, and the state machine that calls the copy), and fixing only one moves the failure to the next stage. I did not measure whether the task role of Fargate (above 5 GiB) also needs it (reason: out of scope)
- Next step: if the source is SSE-KMS, add `kms:Decrypt` on that key to both `IngestFunctionRole` and `IngestStateMachineRole` before you approve

Re-measurement of the 10 ingest cases: `RequireSeparateApprover=true`, `ApprovalTimeoutHours=1`, `RestorePollMinutes=1`, `MapConcurrency=1`, 3 runs each.

| Case | Result (3 runs each) | Execution time |
|---|---|---|
| No approval (`requireApproval: false`), 64 B and 1 MiB | `COMPLETED`, 2 files `INGEST_VERIFIED` | 8.4 to 9.0 seconds |
| With approval (default), approved after about 30 seconds | `COMPLETED`, 2 files `INGEST_VERIFIED`. 0 files before the approval | 35.6, 42.1 and 42.7 seconds |
| Approval rejected | `REJECTED_OR_TIMED_OUT`, 0 files | 4.9 to 5.2 seconds |
| Approval by the same principal as the starter | `APPROVAL_REFUSED` | 5.0 to 5.1 seconds |
| Approval timeout (1 hour) | `REJECTED_OR_TIMED_OUT` (`States.Timeout`) | 3,602.2 to 3,603.5 seconds |
| S3 Glacier Flexible Retrieval, 256 KiB, `Expedited` | 1 file `INGEST_VERIFIED` | 127.8 to 128.1 seconds |
| The Access Point already has the same key (64 B; the source is 128 B) | 1 file `EXISTS`. The file in the Access Point stays 64 B | 4.2 to 4.5 seconds |
| POSIX metadata (owner 1234, group 5678, mode 0100640, mtime 2020-01-02 03:04:05 UTC) | 0:1 and mode 644 right after the copy. After `reapply.sh`: 1234:5678, 640, mtime 2020-01-02 03:04:05 UTC. The SHA-256 does not change | 11.5 to 13.8 seconds |
| 54,525,952,000 B (about 50.8 GiB) | `COMPLETED_WITH_ERRORS`, 1 file `RESTORED_IN_BUCKET`. 0 files in the Access Point | 4.2 to 5.5 seconds |
| 5,452,595,200 B (about 5.08 GiB), Fargate, 3 runs at the same time | 1 file `INGEST_VERIFIED`. The NFS SHA-256 matched the source in 3/3 | 409.2 to 410.6 seconds |

- Observation: the result category of all 10 cases matched the measurements of 2026-12-07 to 2026-12-08. The Fargate case took 409 to 411 seconds, against 257.8 seconds for a single run. In the POSIX metadata case the owner right after the copy was 0:1, and the gid differs by environment (it was 2 in the measurement of 2026-12-08)
- What the specification says: no statement on Fargate start-up and transfer time (checked 2026-12-10, page searched: the README of this code). The `show-creds` example in the AWS troubleshooting page shows the GID of root as `daemon` (gid 1)
- Judgment: the Fargate case differs in 3 concurrent runs, another instance of FSx for ONTAP, and a subnet through NAT, so I do not use it to compare speed. All I can say is that the same implementation verified 5.08 GiB in about 410 seconds
- Next step: when you write a time, state the conditions, such as "about 410 seconds with 3 runs at the same time (2026-12-10, 128 MBps)". When you write a gid, attach the `show-creds` output. Passing an STS ARN (`assumed-role/...`) as `requestedBy` was rejected with `InvalidInput` (8 runs). Pass the ARN of the IAM role

</details>

## Directory layout and tests

```text
archive-verify-delete/
├── template.yaml                # SAM: bucket, ledger, 10 Lambda functions, 3 state machines (archive, restore, ingest), Fargate (optional), 12 alarms
├── functions/{select,ontap_rest,record,ledger,approval,delete,summarize,restore,watchdog,ingest}/handler.py
├── statemachine/{archive,restore,ingest}.asl.json
├── fargate/{Dockerfile,entrypoint.py,requirements.txt}
├── tools/{render_access_point_policy,verify_approval_chain}.py
├── tests/
├── docs/architecture.md, architecture.en.md
└── samconfig.toml.example
```

The domain logic (checksums, input validation, the ledger, and the verification after a restore) is in [`shared/archive_verify/`](../../../shared/archive_verify/), and `shared/tests/` tests it. Reads and writes to the Access Point go through `shared/s3ap_helper.py`.

### Local tests

```bash
python3 -m pytest solutions/data-lifecycle/archive-verify-delete/tests/ -v
python3 -m pytest shared/tests/test_archive_verify_*.py shared/tests/test_s3ap_helper_copy.py -v
```

To confirm that the tests detect a broken deletion decision, I ran `test_does_not_delete_when_etag_changed` and `test_does_not_delete_when_size_differs_but_etag_equal` once against a stub with the ETag comparison removed. Both failed with `assert 'DELETED' == 'CHANGED'`. For the approval record check and the 50 GiB exclusion, I wrote the tests first and ran them against the code before the change. They failed with `assert 'DELETED' != 'DELETED'` and `KeyError: 'skippedTooLarge'`, and then I implemented the change.

## Related documents

- [Archiveless: Archive and Ingest Between FSx for ONTAP and S3 With Checks and Approval, as Reusable Serverless Code](https://dev.to/aws-builders/archiveless-archive-and-ingest-between-fsx-for-ontap-and-s3-with-checks-and-approval-as-reusable-3n2i) (Japanese: [Hatena Blog](https://hakobiya.hatenablog.com/entry/fsxn-s3ap-archive-verify-delete))
- [Free Up FSx for ONTAP Capacity Without Tracking Archived Files: Reusable Code to Archive to S3 Glacier With Approval](https://dev.to/aws-builders/free-up-fsx-for-ontap-capacity-without-tracking-archived-files-reusable-code-to-archive-to-s3-3j2m) (Japanese: [Hatena Blog](https://hakobiya.hatenablog.com/entry/fsxn-s3ap-archive-verify-delete-measured))
- [Use S3 Data as Files Under Access Permissions and Audit Logs on FSx for ONTAP: Reusable Serverless Ingest Code](https://dev.to/aws-builders/use-s3-data-as-files-under-access-permissions-and-audit-logs-on-fsx-for-ontap-reusable-serverless-5aoo) (Japanese: [Hatena Blog](https://hakobiya.hatenablog.com/entry/fsxn-s3ap-ingest-file-governance))
- [Architecture](docs/architecture.en.md)
- [S3 Access Points compatibility notes](../../../docs/s3ap-compatibility-notes.en.md)
- [Comparison of nine approaches to moving files to archive classes](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/blob/main/docs/ja/reference/comparison/archive-tiering-library-options.md) (in Japanese)
- [Uses and integrations for moving files to S3 Glacier classes and removing them from the volume (Hub)](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/blob/main/docs/ja/domains/data-utilization/notes/archive-use-cases-and-integrations.md) (Japanese)
- [Owner, ACL and audit for ingested files (Hub)](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/blob/main/docs/en/domains/security-governance/notes/access-point-authorization-layers.md#owner-acl-and-audit-for-files-created-by-ingest-copyobject)
- [Two authorization layers of an Access Point and the ingest measurements (Hub)](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/blob/main/docs/en/domains/security-governance/notes/access-point-authorization-layers.md)

---

<!-- playbook-reading:start -->
## Read before going to production

How the constraints that surface after deploying translate into design decisions is covered in the [FSx for ONTAP Adoption Playbook](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook). The same content in two places means the copy that stops being updated outlives the one that was corrected.

- [Data Utilization](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/tree/main/docs/en/domains/data-utilization) — constraints of reaching data through an access point (every pattern)
- [Data Protection](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/tree/main/docs/en/domains/data-protection) — where the decisions concentrate for this pattern
- [Build](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/tree/main/docs/en/playbooks/04-build) — run through before production (every pattern)
<!-- playbook-reading:end -->
