# archive-verify-delete: Archive with S3 API Calls Only: Copy, Verify, Delete After Approval
🌐 **Language / 言語**: [日本語](README.md) | English | [한국어](README.ko.md) | [简体中文](README.zh-CN.md) | [繁體中文](README.zh-TW.md) | [Français](README.fr.md) | [Deutsch](README.de.md) | [Español](README.es.md)
📚 **Documentation**: [Architecture](docs/architecture.en.md)
## Overview

![Two-row diagram. Archive: files on the Amazon FSx for NetApp ONTAP volume are copied through S3 Access Points to an S3 bucket, checked and approved, then the originals are deleted. Ingest: objects in an S3 bucket are copied through S3 Access Points to the volume, and nothing is deleted.](https://raw.githubusercontent.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/24a63d0cbcf47d1cf2eed6858162f5fcadd7174c/docs/_assets/images/png/archive-ingest-overview-en@2x.png)

[Dark version](https://raw.githubusercontent.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/24a63d0cbcf47d1cf2eed6858162f5fcadd7174c/docs/_assets/images/png/archive-ingest-overview-en-dark@2x.png)

This pattern moves rarely read files on an Amazon FSx for NetApp ONTAP (FSx for ONTAP) volume to S3 Glacier storage classes. Reading, writing and deleting files uses the S3 API of S3 Access Points; no NFS mount is used for that. Two things do need more: selecting by last access time (`selection=ATIME`) and capturing attributes use the ONTAP REST API (a Lambda function inside the VPC, ONTAP credentials, the management endpoint), and putting owner, mode and modification time back after a restore needs a host that mounts the volume over NFS.
Each file goes through the steps below. A file whose conditions stop holding at any step is taken out of the delete set.
1. Record size, ETag, SHA-256 and CRC64NVME in a ledger (a DynamoDB table)
2. Copy it to an archive bucket with `CopyObject`, specifying the storage class (key `<prefix><runId>/<original key>`)
3. Compare the checksum the bucket returns with the ledger
4. A person approves the list of matching files. The approval is recorded in the ledger as `APPROVED`, and it is refused when the approver is the principal that started the run (default; the comparison is of declared values and is not proof of identity)
5. Only files the ledger shows as `APPROVED` are deleted, after checking that the Access Point's ETag and size still equal the ledger's

To restore, the pattern finds the files in the ledger, requests a restore in the bucket, waits for it, copies the files back to the Access Point with `CopyObject`, then reads each restored file back and compares it with the ledger's SHA-256 and CRC64NVME.
The pattern does not use S3 Object Lock, S3 Glacier Vault Lock, AWS Backup Vault Lock, SnapLock or snapshot locking, and none of them appears in the template. No retention period is set, so objects in the archive bucket can be deleted by anyone with permission.
The assumptions behind this pattern and a comparison with other approaches are in [Comparing 9 kinds of mechanisms for moving files to archive classes](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/blob/main/docs/en/reference/comparison/archive-tiering-library-options.md).
## What was measured and what was not
| Category | Content |
|---|---|
| Components checked once each on a real system (recorded in the comparison above; 2026-11-24 and 2026-11-26, ap-northeast-1, first-generation `SINGLE_AZ_1`, ONTAP 9.19.1P4D1, UNIX-style volume, Access Point user is UNIX root) | With `ChecksumAlgorithm=SHA256` on `CopyObject`, the bucket's `ChecksumSHA256` was `FULL_OBJECT` and equal to the file's SHA-256 (up to 8 MiB). For a 5.5 GiB multipart copy, SHA-256 became `COMPOSITE` and CRC64NVME was `FULL_OBJECT` and equal. `--copy-source-if-match` with an old ETag returned `PreconditionFailed`. The Access Point's `DeleteObject` returned `NotImplemented` when given `If-Match`. A Step Functions SDK integration accepted the Access Point alias as `Bucket` |
| Checked in this repository | Unit tests with moto, and tests of the state machine and IAM structure. No connection to AWS. The permissions and settings in "Deployment and operating prerequisites" below are checked by tests |
| Checked once each in the seven-file run including 5.5 GiB (2026-11-26, same environment as above, `selection=ATIME`, `GLACIER`, 7 files) | Selection by `accessed_time` and capture of uid, gid, mode, mtime and atime through the ONTAP REST API (the root is the volume root and the path has no leading slash; `unix_permissions` comes back as the integer `640`). The Distributed Map `ItemReader` and `ResultWriter`. A 5.5 GiB Fargate multipart copy (with `CopySourceIfMatch`; CRC64NVME equal to the ledger). Hashing of a 5.3 GB (about 4.94 GiB) file in Lambda (69.8 s, 2048 MB configured, 152 MB used). The second copy. Deletion after approval. A file rewritten over NFS while the run waited for approval became `CHANGED` and was not deleted. A rejected approval deleted nothing. Restore with `Expedited` (including the 5.5 GiB file) and equal SHA-256 for the 6 restored files (the seventh of the 7 files had been rewritten, so it was neither deleted nor restored). Restoring uid, gid, mode and mtime with `reapply.sh` |
| Checked once each in the exclusion-and-approval run (2026-11-26, same environment, `GLACIER`, second copy on. Dry run with `selection=ATIME`, real run with `selection=MTIME` and attributes from ONTAP REST. Files from 64 B to 1 MiB and one 51 GiB sparse file) | Items not covered by the seven-file run including 5.5 GiB. With `maxFiles=50`, three 64 B files and one 131,071 B file fell below the minimum size and a 131,073 B file stayed. `*.vmdk` and a legal-hold prefix were excluded. The 51 GiB sparse file was recorded as `SKIPPED_TOO_LARGE` and not copied. A reused `runId` and a real-run input without `requestedBy` stopped as input errors. An approval with the same ARN as the starter ended `APPROVAL_REFUSED` and nothing was deleted. Invoking the `delete` function directly without approval returned `NOT_APPROVED` and deleted nothing. With a different approver 3 files were deleted and the 1 file rewritten during the wait stayed as `CHANGED`. After the restore, 3 files were `RESTORE_VERIFIED`. Alarms published to the KMS-encrypted topic |
| Checked once each in the direct-invocation check (2026-11-26, same account and Access Point, `selection=MTIME`, `GLACIER`, no Fargate, eight 256 KiB files, `MapConcurrency=1`) | Stopping the execution right after the approval left `APPROVED` items. Calling the `delete` function directly on them returned `NOT_APPROVED` both with another execution's `claim` (`approval not current`) and with the stopped execution's own ARN as the `claim` (`claiming execution is not running`), and nothing was deleted. `reconcile` returned the remaining items to `VERIFIED`. A normal delete in a running execution turned every approved item `DELETED`. The task token parameter was gone after an approval and after a rejection. The token had been encrypted with the stack's KMS key |
| Checked once each in the approval-and-restore path check (2026-11-28, same environment, `GLACIER`, second copy on, Fargate on, `ApprovalTimeoutHours=1`, `ApprovalValidityHours=1`, `ApprovalAlarmHours=1`) | Approving with a temporary IAM role made only for approval turned 3 files (including 5.5 GiB) `DELETED`. An approval by the same principal as the starter was `APPROVAL_REFUSED`. In CloudTrail, the `userIdentity` of `SendTaskSuccess` (a management event) was the approver role for the accepted approval and the starting principal for the refused one. All 11 `DeleteObject` events (a data-event trail with `resources.type` `AWS::S3::AccessPoint`) came from the `delete` function's role, with `AWS::FSx::Volume`, `AWS::S3::AccessPoint` and `AWS::S3::Object` in `resources`. Restoring the 5.5 GiB file ran the copy and the post-restore verification in Fargate tasks and ended `RESTORE_VERIFIED` (SHA-256 equal to the value recorded over NFS beforehand). A delete retry with a running execution's `claim` turned a file that was already gone `DELETED` (`already gone on retry`). Starting an execution that ended `COMPLETED_WITH_ERRORS` with `"resume": true` made `reconcile` set the item that was gone to `DELETED` and the item still present to `VERIFIED`, and that item was deleted after approval. An `APPROVED` item more than 1 hour after its approval was `NOT_APPROVED` (`approval not current`) even with a running execution's `claim`; the control with the approval time set just before was `DELETED`. After about 69 minutes of a pending approval, `ApprovalPendingAlarm` went to `ALARM` and the notification arrived. Restoring after placing a different file at the deleted path over NFS gave `EXISTS`, and the SHA-256 of the NFS file did not change. Restoring after replacing the archive bucket copy with a version of different content gave `RESTORE_MISMATCH`, and `RestoreMismatchAlarm` went to `ALARM`. After making the original version current again, a restore with `"retryMismatched": true` ended `RESTORE_VERIFIED`. `selection=ATIME` dry runs 12 seconds and about 5 minutes after setting atime to 2020 with `touch -d` both selected the 2 files |
| Checked once each in the approval-signature check (2026-11-29, same environment, `selection=MTIME`, `GLACIER`, no second copy, no Fargate, 256 KiB files, `ApprovalSigning=true`) | Signed approval records, verification before delete, the audit tool and the CloudTrail reconciliation. Details in [Results on AWS](#results-on-aws) |
| Checked once each in the follow-up checks (2026-11-29 to 2026-11-30 UTC, same environment unless stated, `GLACIER`, `ApprovalSigning=true`, `ApprovalTimeoutHours=1`, `MapConcurrency=1` unless stated) | The approval wait ending with `States.Timeout` and the watchdog deleting a leftover task token. `Standard` and `Bulk` restores. 1,000 files of 256 KiB at `MapConcurrency` 1 and 10. Reading deleted files from a volume snapshot, and the space returned after a delete. 10 `selection=ATIME` runs about 10 seconds after `touch -a`. Replacing, restoring and deleting signed records and the ledger chain head. A second-generation Multi-AZ file system, a non-root UNIX user, and an NTFS-style volume with a local Windows user. A 51 GiB copy from the Access Point to a bucket. Details in the sections below and in [Results on AWS](#results-on-aws) |
| Checked once each in the configuration checks (2026-12-06 UTC, ap-northeast-1, the same first-generation `SINGLE_AZ_1` file system, 128 MBps, ONTAP 9.19.1P4D1, UNIX-style volume, Access Point user UNIX root unless stated, `ApprovalSigning=true`) | A run with no Access Point policy (same account, 2 files of 256 KiB, `DEEP_ARCHIVE`). Restoring 2 files of 256 KiB stored in S3 Glacier Deep Archive through the pattern at `Standard` and `MapConcurrency` 4 (once): both `RESTORE_VERIFIED` (SHA-256 read over NFS equal to the ledger), owner 0:1, mode 644, outcome `COMPLETED`. A dry run of 4 files of 2 GiB (`GLACIER`) at `MapConcurrency` 4 and 1, with an NFSv3 probe on the same volume measuring latency. Restoring from a SnapMirror destination (within one SVM, `MirrorAllSnapshots`) and how long deleted files stay on the destination. A run on an SVM joined to Active Directory (AWS Managed Microsoft AD, NTFS-style volume) and the error when the domain controllers are unreachable. A 51 GiB file selected, hashed, copied and deleted after approval with `allowOversize: true`. The bill of the two 1,000-file runs of 2026-11-30 UTC (Cost Explorer). Details in the sections below |
| Checked once each in the ingest-direction check (2026-12-07 UTC, ap-northeast-1, the same first-generation `SINGLE_AZ_1` file system, 128 MBps, ONTAP 9.19.1P4D1, a new UNIX-style volume, Access Point user UNIX root, `ApprovalSigning=true`, `RestorePollMinutes=1`) | Ingest of an S3 Standard 64 B and 1 MiB object without approval and with approval. Nothing copied after a rejection, an approval by the starting principal, or an approval timeout. An S3 Glacier Flexible Retrieval 256 KiB object with `Expedited`. `EXISTS` when the Access Point already has the key. An object with POSIX metadata and `reapply.sh` run over NFS. A 10 MiB object with a multipart SHA-256 (not usable as a whole-object value). An object above 50 GiB (about 50.8 GiB) and one above 5 GiB through Fargate (about 5.08 GiB). Details in "[Ingest measurements](#ingest-measurements)" |
### Environment and results per step
The environment is ap-northeast-1, first-generation FSx for ONTAP `SINGLE_AZ_1`, ONTAP 9.19.1P4D1, a volume with UNIX security style, and an Access Point whose file system user is UNIX root. The date is 2026-11-26 (times are Japan Standard Time), and each step was run once. The configuration was `selection=ATIME`, `GLACIER`, a second copy, and Fargate on arm64 with 2 vCPU and 8 GiB. The data was 6 small files (three of 64 B and three of 8 MiB, owner 1234:5678, mode 640, mtime and atime 2020-01-02) and one file of 5,905,580,032 B.
| Step | Result | Duration |
|---|---|---|
| 1. Deploy | Succeeded | |
| 2. Dry run (`dryRun=true`) | Succeeded. All 7 files `VERIFIED` (SHA-256 equal for 6, CRC64NVME equal for 1), and the second copy also `VERIFIED`. 0 bytes deleted, and all 7 files remained over NFS | 244 s (including about 70 s waiting for approval) |
| 3. Rewrite while waiting for approval | One file was overwritten over NFS with 4 KiB of the same size (mtime updated). After approval it became `CHANGED` (ETag or size differs) and was not deleted | |
| 4. Real run (`dryRun=false`) and approval | 6 files `DELETED`, 1 file `CHANGED`. `bytesDeleted` was 5,922,357,440. Over NFS the 6 files were gone and only the rewritten file remained | 310 s (172 s until the approval request, about 6 s from approval to completion) |
| 5. Restore (`tier=Expedited`, `days=1`) | 6 files `RESTORED` (including the 5.5 GiB file). SHA-256 equal for all 6 to the value recorded over NFS before step 1. The `CHANGED` file was not a target | 287 s (the 5 small files in about 2.5 minutes; the 5.5 GiB Fargate copy took 2 min 38 s) |
| 6. Approval rejected (`send-task-failure`) | The execution ended as `REJECTED_OR_TIMED_OUT`, 3 files stayed `VERIFIED`, `deletedBy` was empty, and all 3 files remained over NFS | 16 s |
| Extra: hashing 5.3 GB (about 4.94 GiB) in Lambda | `VERIFIED` (SHA-256 equal to the NFS value), and the second copy also `VERIFIED` | `record` function 69.8 s (2048 MB configured, 152 MB used) |
| Extra: duplicate restore request | The second request returned HTTP 409 `RestoreAlreadyInProgress`. The Step Functions SDK integration returns it as `S3.S3Exception` | |
All resources were removed afterwards, and the removal was confirmed by reading them back.
### Usage (one run each, not a bill)
| Run | Files | Duration | State transitions (parent + child Map executions) | Fargate tasks |
|---|---|---|---|---|
| Dry run | 7 | 244 s | 12 + 107 = 119 | 2 (hash and copy 96 s, second copy 35 s) |
| Real run | 7 | 310 s | 13 + 114 = 127 | 2 (94 s, 35 s) |
| Restore | 6 | 287 s | 4 + 103 = 107 | 1 (156 s) |
| Rejection | 3 | 16 s | 10 + 45 = 55 | 0 |
- Total Lambda duration (CloudWatch; includes failed invocations, excludes the 4.94 GiB run): `select` 13 invocations 5.9 s, `ontap_rest` 11 invocations 13.4 s (2 failed), `record` 17 invocations 11.7 s, `ledger` 34 invocations 9.1 s, `approval` 6 invocations 4.3 s, `delete` 7 invocations 5.6 s, `summarize` 5 invocations 5.1 s, `restore` 26 invocations 9.2 s
- Fargate: 5 tasks, about 416 s in total (2 vCPU, 8 GiB, arm64). DynamoDB (on-demand): 68.5 RCU read and 74 WCU written, totalled over all runs; the restore's Fargate seconds in this table (156 s) and the 5.5 GiB copy time in the step table (2 min 38 s) differ by 2 s; how each value was taken was not recorded, so neither value is preferred over the other
- S3 request counts were measured only in the two 1,000-file runs below. The other runs were not measured (request metrics were not enabled)
State transitions in the exclusion-and-approval run (2026-11-26, small files, second copy on, `MapConcurrency=2`), one run each; they vary with file size and path.

| Execution | Files | Duration | State transitions (parent + child Map executions) | Per file |
|---|---|---|---|---|
| dry run | 4 | 66 s (including about 20 s of approval wait) | 12 + 60 = 72 | 18 |
| real run (3 deleted, 1 `CHANGED`) | 4 | 45 s (including the approval wait) | 14 + 64 = 78 | 19.5 |
| restore (Expedited, with verification, 1 `EXISTS`) | 4 | 192 s | 4 + 52 = 56 | 14 |

1,000 files of 256 KiB, real run with approval (2026-11-29 to 2026-11-30 UTC, `selection=MTIME`, `GLACIER`), one run per setting.

| `MapConcurrency` | Start to approval request | Total |
|---|---|---|
| 1 | 36 min | 69 min 10 s |
| 10 | 3 min 37 s | 7 min 7 s |

Per run, the Lambda invocations were 1,000 each for `record`, `ledger` and `delete`. The CloudTrail data events of the Access Point showed `GetObject` 2,000, `HeadObject` 3,000 (2,997 in the `MapConcurrency` 10 run, because some log files had not been delivered when they were counted), `DeleteObject` 1,000, `CopyObject` 1,000 (as the copy source) and `ListObjects` 2. The archive bucket's request metrics showed about 1,012 PUT, 1,010 to 1,142 HEAD and 1,007 GET. The bill is in "Cost estimation". `MapConcurrency` 10 was measured with 256 KiB files. Results with large files at higher concurrency are in "Performance Considerations".
### Deployment and operating prerequisites
The template and the script that builds the policies are written to meet these conditions. Check them when changing the template or moving the design to another mechanism.
| # | Condition | Symptom when it is not met | How the pattern handles it |
|---|---|---|---|
| 1 | With `selection=ATIME`, the archive state machine's role can invoke the ONTAP REST function | The selection step fails | The role has `lambda:InvokeFunction` |
| 2 | The ONTAP REST function can handle the certificate on the FSx for ONTAP management endpoint, which is not signed by a public CA | Always verifying TLS fails with `CERTIFICATE_VERIFY_FAILED` | Parameter `OntapVerifySsl` (default `false`). While it is `false`, the ONTAP credentials are sent over a connection that does not authenticate the peer (the path stays inside the VPC) |
| 3 | A duplicate restore request is treated as a restore in progress. It returns HTTP 409 `RestoreAlreadyInProgress`, and the Step Functions SDK integration returns it as `S3.S3Exception` | A `Catch` for `S3.RestoreAlreadyInProgressException` does not match, and the file fails | `S3.S3Exception` is caught and routed to the wait loop |
| 4 | The state machine roles can configure the log destination | The deploy fails with `The state machine IAM Role is not authorized to access the Log Destination` | The roles have `logs:CreateLogDelivery` and the related permissions |
| 5 | The `delete` and `restore` functions have `s3:ListBucket`. For a caller without it, `HeadObject` on a missing key returns 403, not 404 | A retry after deletion and `reconcile` fail with 403 | `s3:ListBucket` is allowed in both IAM and the Access Point policy |
| 6 | CloudWatch alarms can publish to the KMS-encrypted topic. Both the key policy and the topic policy need to allow `cloudwatch.amazonaws.com` | Alarm notifications fail with `CloudWatch Alarms is not authorized to perform: SNS:Publish` | Both policies carry the statement |
| 7 | The state machine role has `events:PutRule` and the related permissions that `ecs:runTask.sync` states need. Without Fargate (`FargateImageUri` empty) the definitions still contain these states, so they are checked at creation | The deploy fails with `is not authorized to create managed-rule` | The permissions sit outside the `UseFargate` condition |
| 8 | On an Access Point of an SVM joined to Active Directory, the AD domain controllers are reachable for data operations | With the domain controllers unreachable, from about 3 to 5 minutes later `ListObjectsV2`, `GetObject` and `PutObject` on the Access Point fail with `InvalidBucketState` ("The request is not valid for the current state of the bucket"), not `AccessDenied`, and `HeadBucket` alternates between success and `409 Conflict` (ONTAP 9.19.1P4D1, observed twice). After the rules were restored, operations recovered within 5 minutes | The pattern has no dedicated handling. Keep the path to the domain controllers (the security group) open. A successful `HeadBucket` is not evidence that they are reachable |
### Behaviors confirmed in the end-to-end runs
The pattern's design relies on these behaviors.
- With `selection=ATIME`, the pattern's own reads update `accessed_time`. After one run with `dryRun=true`, the hashing read sets each file's atime to the run time, so the same input with `dryRun=false` may select nothing. It ended with 0 files once. In a separate seven-file run, the real run right after the dry run selected 7 files, with no atime reset recorded in between. The cause is not known. Use `selection=MTIME` to run the real job on the same candidates right after a dry run (`LastModified` is not changed by reads). Runs of `selection=ATIME` about 10 seconds after `touch -a` selected both files in 10 of 10 tries (the single zero-candidate run did not reproduce). The copy in a dry run also reads the file, so its atime becomes the copy time
- On the ETag, the official wording and the measurement here are these. The official page ([Access point compatibility](https://docs.aws.amazon.com/fsx/latest/ONTAPGuide/access-points-for-fsxn-object-api-support.html), read 2026-11-26) says "The ETag reflects changes only to the contents of an object, not its metadata". In one measurement in this environment, three files with the same size and mtime and different contents returned the same ETag. The pattern therefore treats the ETag-and-size check before deletion as unable to detect a content change that keeps size and mtime. A same-size rewrite that updated mtime during the approval wait was detected (step 3 of the seven-file run including 5.5 GiB, and the real run of the exclusion-and-approval run) [E-023]
- Deleting the last file in a directory through the Access Point also removes the now-empty parent directory (seen in the exclusion-and-approval run). The restore `CopyObject` recreates it
- Restored files had owner 0:1, mode 644, and the restore time as mtime. Running the generated `reapply.sh` as root on a host that mounts the volume over NFS put back the original uid, gid, mode and mtime (1234:5678, 640, 2020-01-02 03:04:05) without changing the SHA-256 of the contents
- The restore state machine also selects a file left as `CHANGED` when the archive bucket holds its copy. If the Access Point already has the key, it is left as `EXISTS` and not overwritten (seen once in the restore of the exclusion-and-approval run)
- The `Expedited` restore request for the 5.5 GiB file was accepted and completed within about 4 minutes
- An execution that was not approved ended the approval wait with `States.Timeout` after 1 h 0 min 11 s (`ApprovalTimeoutHours=1`), went to the rejected summary and ended `SUCCEEDED`. The items stayed `VERIFIED`, the files stayed on the volume, and the `summarize` function had deleted the task token parameter
- An execution stopped while it waited for approval left its task token. The `watchdog` function deleted it 2 h 14 min after it was stored (approval timeout 1 h plus 1 h, schedule every 15 minutes), confirmed by the CloudTrail `DeleteParameter` event made by the watchdog function's role
- With a volume snapshot taken before `DeleteObject`, the deleted files stayed readable over NFS under `.snapshot/<name>/<path>` and through the Access Point under the key `.snapshot/<name>/<path>`. Restoring over NFS with `cp -p` kept owner, mode and mtime. Restoring with `CopyObject` through the Access Point from the `.snapshot/...` key gave the Access Point user's owner (0:1, 644) and the copy time as mtime. The SHA-256 was equal both ways.
- Without a snapshot taken after the file was written, deleting a 1 GiB file returned its space within 10 seconds. With such a snapshot, the snapshot used 1,253 MiB against a 1,024 MiB snapshot reserve, so about 229 MiB spilled into the volume's used space. That matches the roughly 240 MiB that stayed used
- With an Access Point whose file system user is a non-root UNIX user (`pcuser`, uid 65534), files in a directory that user owns were deleted. In a root-owned 755 directory the copies were made, but `DeleteObject` returned `AccessDenied`, the items stayed `DELETING`, the execution ended `SUCCEEDED` with the summary outcome `COMPLETED_WITH_ERRORS`, and the files stayed
- On a second-generation Multi-AZ file system (`MULTI_AZ_2`, 1 HA pair, 384 MBps, ONTAP 9.19.1P4D1), archive, approval, delete and an `Expedited` restore of 3 files worked and ended `RESTORE_VERIFIED`. On an NTFS-style volume (an Access Point with a local Windows user of a workgroup CIFS server that is not joined to Active Directory), archive, delete and an `Expedited` restore of 3 files worked, with SHA-256 equal to the originals.
- A 51 GiB (54,760,833,024 B) file was copied from the Access Point to a general purpose bucket with `aws s3 cp` (a multipart copy of 6,528 `UploadPartCopy` parts of 8 MiB) in 3 min 9 s, with 25 MB through the client's network interface, and the SHA-256 of the copy matched. This did not go through the pattern, which excludes files above 50 GiB unless `allowOversize` is set
- With no Access Point policy (`NoSuchAccessPointPolicy`), approval, select, copy, `HeadObject` and delete all worked in the same account with the stack's IAM roles only (2 files of 256 KiB, `DEEP_ARCHIVE`, 2026-12-06 UTC, once). So the policy rendered by `tools/render_access_point_policy.py` is a further restriction, not a requirement, within one account
- A SnapMirror destination (within one SVM, policy `MirrorAllSnapshots`, DP volume). After the pattern deleted 3 files, the destination still had them until the next update. Copying them back with `cp -p` over NFS kept owner, mode and mtime, and the SHA-256 was equal. After one update, the destination's active file system no longer had a deleted file; the previous SnapMirror snapshot still had it and the newer one did not. So with `MirrorAllSnapshots` a deleted file stays on the destination only until the next-but-one update, unless a snapshot that contains it is retained (a vault, or a snapshot retained on the source). Retention policies were not tried (once)
- An SVM joined to Active Directory (AWS Managed Microsoft AD, `FileSystemAdministratorsGroup` set to "Domain Admins", with the intermediate OU, NTFS-style volume, Access Point user a domain user): archive, approval, delete and an `Expedited` restore of 3 files worked and ended `RESTORE_VERIFIED`, with SHA-256 equal. With the domain controllers made unreachable (all ingress rules revoked on the directory's controllers security group), operations kept working for about 3 to 5 minutes. After that, `ListObjectsV2`, `GetObject` and `PutObject` on that Access Point failed with `InvalidBucketState` ("The request is not valid for the current state of the bucket"), not `AccessDenied`, and `HeadBucket` alternated between success and `409 Conflict`. An Access Point on an SVM of the same file system that is not joined to AD kept working (control). After the rules were restored, operations recovered within 5 minutes. Observed twice in one session (ONTAP 9.19.1P4D1)
- With `allowOversize: true`, a 51 GiB (54,760,833,024 B) file went through the pattern (Fargate arm64, 2 vCPU, 8 GiB, `GLACIER`). Fargate selected, hashed and copied it, and 13 minutes passed from the start to the approval request. The ledger SHA-256 equalled the SHA-256 computed over NFS, the archive object had the same length and a CRC64NVME, and after approval it was `DELETED` (once). Restoring this file with `Standard` (`GLACIER`) took about 3 h 5 min from the request until the restore was ready (once)
### Not checked
- Retries on an HTTP 503 `SlowDown` from S3 (none occurred in the runs). `SlowDown` is not an error shape in the S3 service model, and the two unmodelled errors seen in real runs (the 409 for a repeated restore request and the 412 for a failed precondition) both arrived as `S3.S3Exception`. The S3 SDK tasks therefore retry `S3.S3Exception` next to `S3.SlowDownException` (a 412 is also retried up to 3 times before the file becomes `CHANGED`). Reason category: technically difficult (S3 returns it on its own schedule, so it could not be triggered at will)
- Throttling of `kms:Verify`. Reason category: technically difficult (it needs a request rate above the KMS quota)
- Windows clients over SMB. Reason category: out of scope (this pattern uses no SMB)
- Approval channels other than SNS and Parameter Store. Reason category: out of scope (the pattern does not implement them)
### Remaining write window before deletion
One write window remains in the check before deletion. The Access Point's `DeleteObject` does not support conditional deletes, so a write between the `HeadObject` check and the delete is not detected. The window is one API round trip.
## Flow
### Archive

![Diagram. AWS Step Functions calls AWS Lambda, AWS Fargate and Amazon DynamoDB and asks an approver. Files go from the volume through S3 Access Points to an S3 Glacier bucket; a second bucket is optional.](https://raw.githubusercontent.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/24a63d0cbcf47d1cf2eed6858162f5fcadd7174c/docs/_assets/images/png/archive-direction-flow-en@2x.png)

[Dark version](https://raw.githubusercontent.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/24a63d0cbcf47d1cf2eed6858162f5fcadd7174c/docs/_assets/images/png/archive-direction-flow-en-dark@2x.png)

`olderThanDays` is required. `dryRun` defaults to `true`. A run with `dryRun=false` needs the starting principal's ARN in `requestedBy` when `RequireSeparateApprover=true` (default).
| Step | Processing | Implementation |
|---|---|---|
| 1. Select | `MTIME`: `LastModified` from the Access Point's `ListObjectsV2`. `ATIME`: `accessed_time` from the ONTAP REST API (Lambda inside the VPC). Apply the exclusions (table below) | `select`, `ontap_rest` |
| 2. Record | Size, ETag, SHA-256, CRC64NVME, and uid, gid, mode, mtime, atime where available, into the ledger. Lambda up to 5 GiB, Fargate above | `record`, Fargate task |
| 3. Copy | Up to 5 GiB: the SDK integration's `copyObject` (`SHA256`, the ledger's ETag as `CopySourceIfMatch`). Above: Fargate multipart copy (`CRC64NVME`) | Step Functions, Fargate |
| 4. Verify | Compare size and checksum from the bucket's `HeadObject` (`ChecksumMode=ENABLED`) with the ledger. A mismatch stays as `MISMATCH` and leaves the delete set | `ledger` |
| 5. Second copy (optional) | Copy from the Access Point to another bucket in the same Region and verify the same way. A mismatch leaves the delete set | Step Functions, `ledger` |
| 6. Approve | Write the matching list to `manifests/<runId>.json`, notify through SNS, wait with `waitForTaskToken`. The notification says so when there is only one copy and when files cannot be restored | `approval` |
| 7. Record the approval | Only when `dryRun=false`. Refuse when the approver is the starter. Otherwise move each listed file from `VERIFIED` to `APPROVED` in the ledger and write `manifests/<runId>-approval.json` | `approval` |
| 8. Delete | Only files the ledger shows as `APPROVED`. Check ETag and size per file; `DeleteObject` if unchanged, otherwise keep as `CHANGED` | `delete` |
| 9. Record | `manifests/<runId>-result.json` and EMF metrics (counts, bytes, exclusions). `COMPLETED_WITH_ERRORS` when `DELETING` or `APPROVED` items remain | `summarize` |
Even with `dryRun=true` the run goes through step 6. Copies are made and storage in the archive class is charged (with a minimum storage duration). Keep `maxFiles` small when trying it. Nothing is deleted.
Ledger statuses advance through `SELECTED`, `RECORDED`, `COPIED`, `VERIFIED`, `APPROVED`, `DELETING`, `DELETED`, `RESTORED`, `RESTORE_VERIFIED`, with exits `CHANGED`, `MISMATCH`, `FAILED`, `SKIPPED_TOO_LARGE`, `RESTORE_MISMATCH` and `RESTORED_IN_BUCKET`. Only `APPROVED` files (and, when a second copy is required, whose second copy is also verified) can be deleted.

A `runId` that was already used is an input error. To continue an interrupted run, give the same `runId` with `"resume": true` (see "Recovering from an interrupted delete" below). The archive key carries the `runId`, so a dry run and a real run, or a re-archive after a rewrite, do not overwrite one another's objects. Without versioning an overwrite deletes the earlier object, which can mean an early-deletion charge in classes with a minimum storage duration.

What the selection leaves out:

| Condition | Default | Why |
|---|---|---|
| Above 50 GiB | Left out and recorded as `SKIPPED_TOO_LARGE` in the ledger. `allowOversize: true` includes them | The official page ([Access point compatibility](https://docs.aws.amazon.com/fsx/latest/ONTAPGuide/access-points-for-fsxn-object-api-support.html), read 2026-11-26) says "Maximum object size is 50 GiB for uploads, but you can download objects larger than that". A restore writes through the Access Point, so a larger file is not copied there. The S3 Glacier restore is requested, the ledger records `RESTORED_IN_BUCKET`, and the operator downloads the file from the bucket key [E-021] |
| Below `MinFileSizeBytes` | 131,072 bytes (128 KiB). The input's `minSizeBytes` changes it | According to [Comparing the Amazon S3 storage classes](https://docs.aws.amazon.com/AmazonS3/latest/userguide/storage-class-intro.html#sc-compare) (read 2026-11-26), Standard-IA and Glacier Instant Retrieval bill at least 128 KB per object, and Glacier Flexible Retrieval and Deep Archive add 40 KB of metadata per object (32 KB at that class's rate, 8 KB at the Standard rate). For small files that is more than the data itself |
| `ExcludePatterns` (globs), `ExcludePrefixes` | `ExcludePatterns`: the list below; `ExcludePrefixes`: empty | The stack's values always apply; the input's `excludePatterns` and `excludePrefixes` can only add. Put legal-hold prefixes here |

Always exclude data files of Iceberg, Delta or Hive tables, files of a running database, and VM disk images (`*.vmdk`, `*.vhd`, `*.qcow2` and the like). The pattern moves files one at a time and knows nothing about table metadata or the process that holds a file open. Tidy a table with the table's own features (detach partitions, expire snapshots) and target only the paths left after that. Whether something is under legal hold is your legal team's decision; the pattern does not make it.
The default of `ExcludePatterns` is a starting point, not a complete list; it names file types that commonly cause real damage. VM disk images (`*.vmdk`, `*.vhd`, `*.vhdx`, `*.vdi`, `*.qcow2`) are written continuously while the VM is open, so a file-by-file copy is a broken copy. Database data and log files (SQL Server `*.mdf`, `*.ndf`, `*.ldf`; MySQL InnoDB `*.ibd`; Oracle `*.dbf`) are held open and written by the database. Table-format metadata directories (Delta `_delta_log/`, Hudi `.hoodie/`, Iceberg `metadata/`) list the data files, so moving only the data files breaks the table. Matching is case-sensitive (`*.VMDK` does not match). A directory named `metadata/` that is not an Iceberg table is excluded too. Table data files such as `*.parquet` are not in the default; add the patterns that fit your volume. Set the parameter to empty only if the volume holds none of these.
### Restore
The input is `runId` and exactly one of `keys` or `prefix`. `tier` (default `Bulk`) and `days` (default 7) are optional.
1. Select `DELETED` files from the ledger. `DELETING` and `CHANGED` files are selected too when the archive bucket holds their copy (so items left by an interrupted delete can be restored)
2. If the Access Point already has the key, leave it as `EXISTS` and do not overwrite
3. Request `RestoreObject` for S3 Glacier Flexible Retrieval and S3 Glacier Deep Archive objects (not needed for S3 Glacier Instant Retrieval)
4. Waiting is by polling (read the `Restore` header from `HeadObject` every `RestorePollMinutes`, give up after `RestoreMaxWaitHours`). EventBridge `Object Restore Completed` is not used; the bucket's EventBridge notifications are on, so this can be switched later
5. `CopyObject` from the bucket back to the Access Point (Fargate above 5 GiB). The ledger says `RESTORED`
6. Read the restored file back through the Access Point, hash it, and compare with the ledger's SHA-256, CRC64NVME and size (Fargate above 5 GiB). A match is `RESTORE_VERIFIED`, a difference `RESTORE_MISMATCH`
7. Write the attribute reapply script `manifests/<runId>-reapply.sh`, for `RESTORE_VERIFIED` files only

For a file above 50 GiB (the Access Point upload limit), the pattern requests the S3 Glacier restore and, once it completes, does not copy the file to the Access Point. The ledger becomes `RESTORED_IN_BUCKET` with the reason in `restoreNote`. The restored file is in the archive bucket at its `archiveKey`; download it with `aws s3 cp s3://<archive-bucket>/<archiveKey> <destination>` (the temporary copy expires after the number of days given in `days`). The result of the final step (`reapply`) has `outcome` `COMPLETED_WITH_ERRORS` when there is any `RESTORE_MISMATCH` file, any file still `RESTORED` without verification, any file that failed or ran past the wait limit (`failed`), or any file restored to the bucket only (`restoredInBucketOnly`: bucket, `archiveKey`, `s3Uri`); otherwise it is `COMPLETED`. This was checked once on AWS (2026-12-06, ap-northeast-1, a 51 GiB file, `Standard`). A restore of the already restored object ended within one minute with `RESTORED_IN_BUCKET`, and the result was `COMPLETED_WITH_ERRORS` with the S3 URI in `restoredInBucketOnly`. Copying that object with `aws s3 cp` to the NFS-mounted volume took 420 seconds, and its SHA-256 matched the original file.

Restored files had owner 0:1, mode 644, and the restore time as mtime (checked in the environment above). `CopyObject` does not restore the original values.
A `RESTORE_MISMATCH` file is not selected for restore by default: its copy on the Access Point did not match the ledger, and selecting it would leave it as `EXISTS`. To redo it, add `"retryMismatched": true` (a JSON boolean) to the restore input. Only then are the items that the ledger of that `runId` currently shows as `RESTORE_MISMATCH` selected, and the mismatched copy on the Access Point is overwritten with the bucket's copy. Items in any other status never overwrite an existing file, with or without the flag. After the overwrite, the same read-back ends in `RESTORE_VERIFIED` or `RESTORE_MISMATCH`.

Restore waits by tier (S3 Glacier Flexible Retrieval, 2 files of 256 KiB per run, `MapConcurrency=1`): with `Standard`, the first file was restored 3 h 10 min after the request and the second 6 h 17 min after. With `Bulk`, the first file was restored 5 h 28 min after the request and the second 10 h 54 min after. The restore state machine requests and waits for each file's restore inside the Map at `MaxConcurrency` = `MapConcurrency`. With the default 1, the second file's restore request is sent only after the first file is restored, so a run of N files takes about N times the restore time. Until this changes, raise `MapConcurrency` for restores of slow tiers. The value also sets the copy concurrency when archiving. For one 51 GiB (54,760,833,024 B) file, a `Standard` restore (`GLACIER`) completed about 3 h 5 min after the request (once). For two files of 256 KiB in S3 Glacier Deep Archive restored at `Standard` and `MapConcurrency=4` (once), the first file was restored about 8 h 21 min after the request and the second 5 minutes later (the `RestorePollMinutes=5` poll interval); both were `RESTORE_VERIFIED`. With `MapConcurrency` 4 both restore requests were sent at the start, so the files did not wait for each other.
### Ingest

![Diagram. AWS Step Functions asks for approval. Objects in the source S3 bucket are restored first if they are in S3 Glacier, copied through S3 Access Points to the volume and read back. An existing key is not overwritten.](https://raw.githubusercontent.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/24a63d0cbcf47d1cf2eed6858162f5fcadd7174c/docs/_assets/images/png/ingest-from-bucket-en@2x.png)

[Dark version](https://raw.githubusercontent.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/24a63d0cbcf47d1cf2eed6858162f5fcadd7174c/docs/_assets/images/png/ingest-from-bucket-en-dark@2x.png)

Ingest copies objects that already live in a general purpose bucket to the FSx for ONTAP volume through the Access Point. It runs the opposite way to the archive and deletes nothing: neither the objects in the source bucket nor the files on the Access Point. The objects are chosen from the source bucket's listing (`prefix`) or from the keys given (`keys`), not from the ledger. It is a separate state machine from archive and restore (stack output `IngestStateMachineArn`), created only when the parameter `IngestSourceBucketName` names the source bucket at deploy time. The input `sourceBucket` has to equal that one bucket, and IAM is limited to reading it. The state machine rejects the archive bucket as a source.

| Input | Required | Default | Meaning |
|---|---|---|---|
| `runId` | yes | | Partition key of the ledger. A `runId` that is already used is an input error |
| `sourceBucket` | yes | | The bucket named by `IngestSourceBucketName` |
| `prefix` or `keys` | exactly one | | Prefix for the listing of the source bucket, or an array of keys. Keys ending in `/` (folder markers) are left out |
| `targetPrefix` | no | empty | Where the files go on the Access Point. The key is `<targetPrefix><source key>` (`prefix` is not stripped) |
| `tier`, `days` | no | `Bulk`, 7 | Restore of S3 Glacier Flexible Retrieval and S3 Glacier Deep Archive objects. As in the restore |
| `requireApproval` | no | `true` | A JSON boolean. The string `"false"` is an input error |
| `requestedBy` | with approval and `RequireSeparateApprover=true` | | ARN of the principal that starts the run (declared) |
| `maxFiles` | no | 100 | Limit for one run. At most 1,000 |

The default of `requireApproval` is `true`. If you omit it, the run writes the listing to `manifests/<runId>.json`, waits for a person to approve it, and copies nothing before that. To skip the approval, pass `"requireApproval": false` as a JSON boolean.

1. List the source bucket (`HeadObject` for `keys`) and record, per object, the size, ETag, storage class, whole-object checksum and the `file-owner`, `file-group`, `file-permissions` and `file-mtime` metadata in the ledger as `INGEST_LISTED`. The item carries `direction: INGEST`
2. With `requireApproval: true`, ask for approval through the same `approval` function, task token, SNS notification, `ApprovalValidityHours` and `ApprovalSigning` as the archive. An approval by the principal that started the run is `APPROVAL_REFUSED`. Approved items become `INGEST_APPROVED`; a rejection and a timeout end as `REJECTED_OR_TIMED_OUT`. None of them copies anything. With `false` the run goes on to step 3 without waiting
3. Per object, with approval, check that this execution set `INGEST_APPROVED` and that the approval is inside its validity window. If the Access Point already has the key, record `EXISTS` and do not overwrite it
4. For S3 Glacier Flexible Retrieval and S3 Glacier Deep Archive objects, request `RestoreObject` and check for completion every `RestorePollMinutes`, as the restore does
5. An object above 50 GiB is not copied to the Access Point; the ledger gets `RESTORED_IN_BUCKET` (with `restoreNote` and `s3Uri`). Copy it from the bucket with `aws s3 cp s3://<source bucket>/<key> <NFS mount path>`
6. If the source object carries a whole-object checksum (CRC64NVME, or the SHA-256 of a single-part upload), that value is the expected value. If it does not (a multipart SHA-256 is a combination of part values and cannot be compared with the SHA-256 of the file), the `ingest` function reads the source and computes SHA-256 and CRC64NVME before the copy
7. Copy to the Access Point with `CopyObject`. The ETag from the listing is passed as `CopySourceIfMatch`, so a source that changed after the listing fails the copy. Objects above 5 GiB use the Fargate multipart copy. The ledger becomes `INGESTED`
8. Read the file back through the Access Point, compute SHA-256 and CRC64NVME, and compare them and the size with the expected values. A match is `INGEST_VERIFIED`; a difference is `INGEST_MISMATCH`. Objects above 5 GiB are read back by Fargate

At the end the run writes `manifests/<runId>-result.json`, emits EMF metrics (`IngestVerified`, `IngestMismatch`, `IngestExists`, `IngestBytesCopied`), sends a notification and deletes a task token that is still stored. The `outcome` is `COMPLETED` when every object is `INGEST_VERIFIED` or `EXISTS`, and `COMPLETED_WITH_ERRORS` when anything else is left. A file in `INGEST_MISMATCH` stays on the Access Point. This direction deletes nothing, so decide from the result whether to remove it.

Ingest items do not mix with archive items. An item carries `direction: INGEST`, its status names (`INGEST_LISTED`, `INGEST_APPROVED`, `INGESTED`, `INGEST_VERIFIED`, `INGEST_MISMATCH`, `EXISTS`) do not overlap with the archive ones, and it never becomes `APPROVED`, so the `delete` function cannot select it. As a second guard the `delete` function refuses an item whose `direction` is `INGEST` with `NOT_APPROVED`, and the restore selection leaves such items out.

If a source object carries POSIX metadata (`file-owner`, `file-group`, `file-permissions`, `file-mtime`, in the format of the [Amazon S3 Files](https://docs.aws.amazon.com/AmazonS3/latest/userguide/s3-files-posix-permissions.html) and [FSx for Lustre](https://docs.aws.amazon.com/fsx/latest/LustreGuide/posix-metadata-support.html) guides), the run writes `manifests/<runId>-reapply.sh`, in the same form as the restore, for the `INGEST_VERIFIED` files. Use it as described in "Reapplying attributes". Only the lower nine bits of the mode are used, so setuid and similar bits are not carried over. Without metadata, the owner is the file system user of the Access Point (0:1, mode 644 and the time of the copy as mtime in this environment).

```bash
aws stepfunctions start-execution --state-machine-arn <IngestStateMachineArn> \
  --input '{"runId": "ingest-001", "sourceBucket": "<IngestSourceBucketName>", "prefix": "incoming/", "targetPrefix": "imported/", "requestedBy": "<your IAM principal ARN>"}'
```
### Ingest measurements
Environment: 2026-12-07 (UTC), ap-northeast-1, first-generation `SINGLE_AZ_1` (128 MBps), ONTAP 9.19.1P4D1, a UNIX-style volume created for this check (Access Point user UNIX root), `ApprovalSigning=true`, `ApprovalTimeoutHours=1`, `RestorePollMinutes=1`, `MapConcurrency=1`. Fargate was arm64 with 2 vCPU and 8 GiB. Each case ran once. Durations are the times in the Step Functions execution history.

| Case | Result | Duration |
|---|---|---|
| `requireApproval: false`, S3 Standard 64 B and 1 MiB | Both `INGEST_VERIFIED`. The expected value was the source CRC64NVME. The SHA-256 read over NFS equals the source file's | 9.3 s for the execution (1.9 s and 2.4 s per file) |
| The same two objects with `requireApproval` omitted (default `true`) | While waiting, the target on the Access Point had 0 objects and the ledger said `INGEST_LISTED`. Approved 27 s after the start; both `INGEST_VERIFIED` | 38.1 s for the execution (2.2 s to record the approval, 7.4 s for copy and check) |
| Rejection (`send-task-failure`) | `REJECTED_OR_TIMED_OUT`. 0 objects on the Access Point; the ledger stayed `INGEST_LISTED` | 0.7 s from the rejection to the end |
| Approval by the principal declared as the starter | `APPROVAL_REFUSED`. 0 objects on the Access Point; the ledger stayed `INGEST_LISTED` | 1.7 s from the approval to the end |
| Approval timeout (`ApprovalTimeoutHours=1`) | The wait for approval ended with `States.Timeout` 1 h 0 min 0 s after the request, then `REJECTED_OR_TIMED_OUT`. 0 objects on the Access Point; the ledger stayed `INGEST_LISTED`. The task token parameter was gone | 1.6 s from the timeout to the end (3,602.5 s for the execution) |
| S3 Glacier Flexible Retrieval 256 KiB, `tier: Expedited` | `Expedited` was accepted, so no switch to `Standard` was needed. The restore was requested 0.8 s into the run. The first check (61 s, 1-minute interval) found it not ready, the second (122 s) found it ready, and the object ended `INGEST_VERIFIED` | 128.2 s for the execution |
| The Access Point already has the key (64 B there, 128 B at the source) | `EXISTS`. The file on the Access Point stayed 64 B. The outcome was `COMPLETED` | 5.0 s for the execution |
| With POSIX metadata (`file-owner` 1234, `file-group` 5678, `file-permissions` 0100640, `file-mtime` 2020-01-02 03:04:05 UTC) | `INGEST_VERIFIED` and a `reapply.sh`. Right after the copy, NFS showed 0:1 and mode 644. After running `reapply.sh` as root it showed 1234:5678, mode 640 and mtime 2020-01-02 03:04:05 UTC; the SHA-256 did not change | 5.9 s for the execution |
| 10 MiB stored with a multipart SHA-256 (not usable as a whole-object value) | Before the copy the `ingest` function read the source and computed SHA-256 and CRC64NVME (0.6 s). `INGEST_VERIFIED`. The SHA-256 over NFS equals the source's | 6.3 s for the execution |
| 54,525,952,000 B (about 50.8 GiB, S3 Standard) | `RESTORED_IN_BUCKET`. 0 objects on the Access Point. The `s3Uri` is in the result and the `outcome` is `COMPLETED_WITH_ERRORS` | 5.1 s for the execution |
| 5,452,595,200 B (about 5.08 GiB, S3 Standard, Fargate) | Fargate did the copy and the read-back. `INGEST_VERIFIED`. The SHA-256 over NFS equals the source's. Owner 0:1, mode 644 | 257.8 s for the execution (copy task 150 s, read-back task 102 s) |

In this check every new object put into S3 with `PutObject` carried a CRC64NVME even though no checksum was requested (`ChecksumType` of `HeadObject` was `FULL_OBJECT`). The path that reads the source and computes the digest before the copy therefore ran for one object only, the one with the multipart SHA-256.
### Recovering from an interrupted delete
A Lambda that stops mid-delete or exhausted retries can leave items as `DELETING` or `APPROVED` in the ledger. The result shows this as `COMPLETED_WITH_ERRORS`, `stuckDeleting` and `notDeleted`, and `FilesStuckDeletingAlarm` fires. Starting the archive state machine with the same `runId` and `"resume": true` runs `reconcile`, which settles the items as below, then asks for a new approval for the files that remain.
| Ledger | Access Point | Result |
|---|---|---|
| `DELETING` | No file | `DELETED` (the delete had happened; `reconciled: true`) |
| `DELETING`, `APPROVED` | File present, ETag and size equal the ledger | Back to `VERIFIED`; deleting needs a new approval |
| `DELETING`, `APPROVED` | File present, differs from the ledger | `CHANGED` |
| Either | The execution that holds the item is still running | Left alone |
```bash
aws stepfunctions start-execution --state-machine-arn <ArchiveStateMachineArn> \
  --input '{"runId": "<runId>", "olderThanDays": 0, "resume": true, "dryRun": false, "requestedBy": "<your IAM principal ARN>"}'
```
When an item left as `DELETING` has to be brought back, the restore state machine restores it from the archive bucket's copy.
## Approval
The notification does not contain the task token. The token is in a Systems Manager Parameter Store SecureString (`/<stack>/approvals/<runId>`). An approver is someone with permission to read that parameter and to call `states:SendTaskSuccess`.
```bash
TOKEN=$(aws ssm get-parameter --name /<stack>/approvals/<runId> --with-decryption --query Parameter.Value --output text)
aws stepfunctions send-task-success --task-token "$TOKEN" \
  --task-output "{\"approved\": true, \"approver\": \"$(aws sts get-caller-identity --query Arn --output text)\"}"
# Reject:
aws stepfunctions send-task-failure --task-token "$TOKEN" --error Rejected --cause "<reason>"
```
After approval, the `approval` function compares `approver` with the `requestedBy` of the start input (`RequireSeparateApprover=true`, default). The same principal ends the run as `APPROVAL_REFUSED` without marking anything `APPROVED`. A role ARN and a session ARN of that role count as the same principal. Otherwise each listed file becomes `APPROVED` in the ledger with `approvedBy`, `approvedAt` and the execution ARN. The `delete` function deletes only files with this record; invoking it directly deletes nothing that lacks one.

`approver` and `requestedBy` are both declared by the callers. The ledger's `deletedBy` is taken from its `approvedBy`. The principals that actually started and approved are in CloudTrail's `StartExecution` and `SendTaskSuccess` events. To guarantee separation of duties per principal, separate the starting and approving roles in IAM. The comparison of starter and approver compares two declared values. It does not enforce that a different principal approved, and this document does not claim that it does. The control after the fact is CloudTrail's `userIdentity`: match the principals that ran `StartExecution` and `SendTaskSuccess`.
### Approval validity and the task token
The `delete` function deletes only items whose ledger status is `APPROVED`, whose `approvalExecutionArn` equals the current execution, and whose `approvedAt` is within `ApprovalValidityHours` (default 24 hours). If an execution is stopped after the approval, the `APPROVED` items remain, but they do not match another execution's `claim`, so calling the `delete` function directly returns `NOT_APPROVED`. An approval older than the window is refused the same way. `reconcile` returns the remaining items to `VERIFIED`. A `claim` that is the stopped execution's own ARN (the ledger shows it) is refused too unless that execution is `RUNNING`. The call is also refused when the execution's state cannot be read.

The task token is deleted when the approval is accepted (the `approval` function), when an approval by the starter's own principal is refused, and after a rejection, a timeout or a failed execution (`summarize`). A token left behind by an execution that never reached `summarize` is deleted by `watchdog` once it is older than the approval timeout plus one hour. The token is encrypted with the stack's customer-managed KMS key (output `ApprovalTokenKeyArn`), so reading it takes `ssm:GetParameter` and `kms:Decrypt` on that key.

An example IAM policy for the approver role. IAM cannot scope `states:SendTaskSuccess` and `states:SendTaskFailure` to a resource ([Step Functions authorization reference](https://docs.aws.amazon.com/service-authorization/latest/reference/list_awsstepfunctions.html), viewed 2026-11-26) [E-024], so they cannot be limited to this state machine's executions. Whoever holds the token can answer that execution, so what can be narrowed is the path to the token. Do not give this role `StartExecution`.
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
## Tamper evidence for approval records
The ledger and the manifests are plain data: a principal that can write to the table or the bucket can change who approved a run or which checksum a file has, and the `delete` function would act on the change. With `ApprovalSigning=true` (the default) each accepted approval is signed with an AWS KMS asymmetric key and chained to the previous signature, and `delete` verifies the signature before it deletes. The design extends two published mechanisms: [CloudTrail log file integrity validation](https://docs.aws.amazon.com/awscloudtrail/latest/userguide/cloudtrail-log-file-validation-intro.html) signs an hourly digest file whose signature covers the previous digest's signature ([custom validation](https://docs.aws.amazon.com/awscloudtrail/latest/userguide/cloudtrail-log-file-custom-validation.html)), and [AWS KMS asymmetric signing](https://aws.amazon.com/blogs/security/digital-signing-asymmetric-keys-aws-kms/) lets the key policy decide who can sign, with every [Verify](https://docs.aws.amazon.com/kms/latest/APIReference/API_Verify.html) call logged in CloudTrail. This detects a change; it does not prevent one, and the pattern uses no S3 Object Lock or other retention setting.
### What is signed, who signs, who verifies
When the `approval` function accepts an approval (after the approver check, before any item becomes `APPROVED`) it builds a canonical JSON payload (sorted keys, no whitespace, UTF-8, no floats) and signs its SHA-256 with the stack's key (`ECC_NIST_P256`, `ECDSA_SHA_256`). The payload holds `version`, `runId`, `executionArn`, `approver`, `requestedBy`, `approvedAt` (the value written to the ledger), `manifestKey`, `manifestSha256` (SHA-256 of the manifest object as stored), `items` (key, size, ETag, sha256 and crc64nvme as the ledger holds them, sorted by key) and `prevSignature`. The record `manifests/<runId>-approval-signed.json` holds the payload, `payloadSha256`, the base64 `signature`, `keyId` and `signingAlgorithm`. Each approved ledger item gets `approvalSigKey` and `approvalPayloadSha256`.
`prevSignature` is the signature of the chain head, the ledger item `#CHAIN`/`head`. The head moves with a conditional write that requires the previous signature, so two concurrent approvals never both extend the same predecessor; the loser reads the new head and signs again, up to 10 times, and then the approval fails and nothing becomes `APPROVED`. A retry of the same approval (Step Functions retries the task) reuses the record the first attempt wrote. A run that already has a record from another execution or approver is refused.
| Operation | Who | How it is enforced |
|---|---|---|
| `kms:Sign` | The `approval` function's role only | Key policy. The account-root statement lists administrative actions and not `kms:Sign`, so an IAM policy cannot grant signing to anyone else |
| `kms:Verify`, `kms:GetPublicKey` | The `delete` function's role, and `AuditPrincipalArn` when set | Key policy, and the same permissions in the roles' IAM policies |
| Key administration | The account root (key policy edits, scheduling deletion) | CloudTrail records `PutKeyPolicy` and `ScheduleKeyDeletion` |
Before `DeleteObject` (after the claim and validity checks) the `delete` function reads the record the item names, recomputes the digest from `payload`, calls `kms:Verify` with the stack's key id (not the `keyId` in the file, which can be edited), and compares the ledger item with the signed entry: `approvedBy`, `approvedAt`, the execution ARN, `requestedBy`, size, ETag and checksum. A missing record, a failed or unreachable `kms:Verify`, or any difference returns `NOT_APPROVED` with the status `approval signature invalid`, and nothing is deleted. With `ApprovalSigning=false` no key is created and both functions behave as before.
Cost: one asymmetric KMS key, one `Sign` request per approval, and one `Verify` request per file the `delete` function is asked to delete (the verified record is cached within one invocation, and each invocation handles one file). No price is given here; take it from the [AWS KMS pricing page](https://aws.amazon.com/kms/pricing/) for your Region and date. What was confirmed on AWS is listed under [Results on AWS](#results-on-aws).
### Running the audit tool
`tools/verify_approval_chain.py` lists every `*-approval-signed.json`, orders them by `approvedAt`, verifies each signature, checks that each `prevSignature` equals the signature of the record before it and that the last signature equals the ledger's chain head, and recomputes `manifestSha256` from the manifest as stored now. It prints one `OK` or `BREAK` line per record and exits 1 on any break. It needs `s3:GetObject` and `s3:ListBucket` on the archive bucket, `dynamodb:GetItem` on the ledger, and `kms:Verify` (or, with `--offline-public-key`, none).
```bash
python3 tools/verify_approval_chain.py \
  --bucket <ArchiveBucketName> --table <LedgerTableName> --key-id alias/<stack>-approval-signing
# without a kms:Verify call, from the public key:
aws kms get-public-key --key-id alias/<stack>-approval-signing --query PublicKey --output text > approval-key.b64
python3 tools/verify_approval_chain.py \
  --bucket <ArchiveBucketName> --table <LedgerTableName> --offline-public-key approval-key.b64
```
### Reconciling with CloudTrail
The signature covers the ledger and the manifest, not the people. These checks tie the records to what CloudTrail saw:
1. Use a trail that records the management event `SendTaskSuccess` and the S3 data events for the Access Point, with log file integrity validation enabled.
2. Run `aws cloudtrail validate-logs --trail-arn <trail> --start-time <t>` periodically.
3. Compare the ledger's `approvedBy` with the `userIdentity` of the `SendTaskSuccess` event for the same execution.
4. Compare the count of `DELETED` items with the `DeleteObject` events made by the `delete` function's role, and the `kms:Sign` events by the `approval` function's role with the number of signed records.
### What stays undetected
- A principal that can act as the `approval` function's role can call `kms:Sign` and sign a new, valid record.
- Deleting the whole account removes the records, the ledger and the key together.
- A change is found at the next `delete` call for that file or the next audit run, not when it happens.
- `approver` and `requestedBy` are values the callers declared; the signature fixes them, it does not prove them.
- Once the ledger's chain head item is deleted, the next approval is accepted and its files are deleted, because the `delete` function does not check that the chain is continuous. That record has an empty `prevSignature`, and only the audit tool reports `BREAK`
### Results on AWS
Environment: ap-northeast-1, 2026-11-29, one stack with `ApprovalSigning=true`, runs of 2 or 3 files of 256 KiB each, archive class S3 Glacier Flexible Retrieval, FSx for ONTAP S3 Access Points on an NFS volume. For the refused cases the `delete` function was invoked directly while the approving execution was still running.
| Check | Result |
|---|---|
| Normal run | Signed record written. `aws kms verify --message-type DIGEST` on its `payloadSha256` returned `SignatureValid: true`; an all-zero digest returned `KMSInvalidSignatureException` |
| Ledger `approvedBy` changed after approval | `NOT_APPROVED` (`approval signature invalid`); the file stayed on the volume |
| Size of one item in the signed record increased by 1 | Same refusal; the file stayed |
| Signed record deleted | Same refusal. After the record was put back, the same file was deleted |
| Audit tool, `--key-id` and `--offline-public-key` | `OK` for a chain of 6 records. With the middle record edited: `BREAK` (`payloadSha256 does not match the payload`) and exit 1; neighbours `OK` |
| CloudTrail | 6 `SendTaskSuccess` events, all by the approver, matching `approvedBy`. 6 `kms:Sign` events by the `approval` function's role for 6 signed records. 8 `DeleteObject` data events by the `delete` function's role for the 8 `DELETED` items, none for the refused files. `validate-logs` reported the digest and log files of the data-event trail valid |
| Signed record of one run replaced by a copy of another run's valid record | The audit tool reported `BREAK` (`prevSignature` is not the previous record's signature; the chain head differs) and exit code 1. Restoring the earlier object version brought it back to `OK` |
| Ledger chain head item deleted | The audit tool reported `BREAK` (no chain head item) and exit code 1 |
| Next approval after that deletion | Accepted, and its files were deleted (the `delete` function does not check chain continuity). The record had an empty `prevSignature`, and the audit tool reported `BREAK` on it |
The `kms:Sign` and `SendTaskSuccess` events were read from CloudTrail Event history, because the trail that holds management events in that account had log file validation off. Step 1 of the reconciliation needs it on.
Covered only by the unit tests (moto): changes to `approvedAt`, size, ETag or checksum in the ledger, a signature made by another key, `kms:Verify` failing or unreachable, `ApprovalSigning=false`, concurrent approvals, and a removed middle or last record. Not tested: `kms:Verify` throttling and runs with more than 3 files. The last three rows of the table above were checked on 2026-11-29 to 2026-11-30 (UTC) in the same environment.
## Reapplying attributes
At the end of a restore, `manifests/<runId>-reapply.sh` is written. Run it as root on a host that mounts the volume over NFS.
```bash
MOUNT_ROOT=/mnt/<volume> sh reapply.sh
```
The script contains only `chown`, `chmod` and `touch -d`. Ledger values are checked against strict formats, and each key is made a single shell word by quoting. A value that does not match becomes a comment and is not executed. Whether the ONTAP REST API can set owner, group, mode and modification time has not been verified, so that route is not implemented.
## Deployment
### Prerequisites
- Both the alias and the ARN of the Access Point (IAM needs both forms; a policy with only the alias deploys but is denied at run time)
- An Access Point policy. This stack does not create the Access Point (it takes an existing one as a parameter) and does not manage its policy, so attach it after the deploy as shown below. Without it, the same account still worked with the stack's IAM roles only (see "Behaviors confirmed in the end-to-end runs"). The policy is a further restriction, so attach it for least privilege
- A name for the archive bucket (the stack creates it: `DeletionPolicy: Retain`, Block Public Access, SSE-S3 by default, optional KMS, EventBridge notifications on, TLS required)
- Only for `selection=ATIME` and attribute capture: VPC, subnets, a secret with the ONTAP credentials, the management endpoint, the volume UUID, `OntapVerifySsl`. The FSx for ONTAP management endpoint's certificate is not signed by a public CA, so the default is `false` (no verification). In that mode the ONTAP credentials travel over a connection whose peer is not authenticated (the path stays inside the VPC). With `true` verification fails and the run stops at selection (seen on a live system). The VPC Lambda needs a route to Secrets Manager and S3 (VPC endpoints or NAT)
- Only for files above 5 GiB: an image in ECR. The Access Point is Internet-origin, so the Fargate subnets need a NAT gateway or a public IP
- A confirmed notification subscription. An SNS email subscription does nothing until the recipient clicks the confirmation link; without it nobody sees the approval request
- Only for ingest: the name of the source general purpose bucket (parameter `IngestSourceBucketName`). The stack's IAM is limited to reading and requesting restores on this bucket. An SSE-KMS source bucket needs `kms:Decrypt` added to the ingest roles, which this template does not add
### Steps
```bash
cd solutions/data-lifecycle/archive-verify-delete
cp samconfig.toml.example samconfig.toml   # replace every <PLACEHOLDER>
sam build && sam deploy
```
After the deploy, attach the Access Point policy. The script renders, from the role ARNs in the stack outputs, a policy that grants `s3:DeleteObject` to the `delete` function's role only and `s3:PutObject` to the restore roles only. When ingest is deployed, the two ingest roles in the outputs are included as well (the function reads and lists, the state machine writes).
```bash
aws cloudformation describe-stacks --stack-name <stack> --query 'Stacks[0].Outputs' > outputs.json
python3 tools/render_access_point_policy.py --outputs outputs.json \
  --access-point-arn arn:aws:s3:<region>:<account>:accesspoint/<name> > ap-policy.json
aws s3control put-access-point-policy --account-id <account> --name <name> --policy file://ap-policy.json
aws sns list-subscriptions-by-topic --topic-arn <NotificationTopicArn> \
  --query 'Subscriptions[].SubscriptionArn'   # no PendingConfirmation left
```
If the Access Point already has a policy this replaces it; merge the existing statements first.
For Fargate, build the image from the repository root, push it to your own ECR repository, and set `FargateImageUri`.
```bash
docker build --platform linux/arm64 \
  -f solutions/data-lifecycle/archive-verify-delete/fargate/Dockerfile -t <ecr-repo>:<tag> .
```
Run first with `dryRun` omitted (that is, `true`).
```bash
aws stepfunctions start-execution --state-machine-arn <ArchiveStateMachineArn> \
  --input '{"olderThanDays": 365, "prefix": "projects/", "maxFiles": 20, "excludePatterns": ["*.vmdk"]}'
```
To delete, pass `"dryRun": false` as a JSON boolean and put the starting principal in `requestedBy`. The string `"false"` is an input error and nothing is deleted.
## Directory layout
```
archive-verify-delete/
├── template.yaml                # SAM: bucket, ledger, 9 Lambda functions, 2 state machines, Fargate (optional), alarms
├── functions/{select,ontap_rest,record,ledger,approval,delete,summarize,restore,watchdog,ingest}/handler.py
├── statemachine/{archive,restore,ingest}.asl.json
├── fargate/{Dockerfile,entrypoint.py,requirements.txt}
├── tools/{render_access_point_policy,verify_approval_chain}.py
├── tests/
├── docs/architecture.md, architecture.en.md
└── samconfig.toml.example
```
The domain logic (checksums, input validation, ledger, verification after restore) is in [`shared/archive_verify/`](../../../shared/archive_verify/) and tested in `shared/tests/`. Access Point reads and writes go through `shared/s3ap_helper.py`.
## Local tests
```bash
python3 -m pytest solutions/data-lifecycle/archive-verify-delete/tests/ -v
python3 -m pytest shared/tests/test_archive_verify_*.py shared/tests/test_s3ap_helper_copy.py -v
```
To confirm that a broken delete decision is caught, `test_does_not_delete_when_etag_changed` and `test_does_not_delete_when_size_differs_but_etag_equal` were run once against a stub with the ETag comparison removed; both failed with `assert 'DELETED' == 'CHANGED'`. The approval-record check and the 50 GiB exclusion were written test-first and run once against the earlier code, failing with `assert 'DELETED' != 'DELETED'` and `KeyError: 'skippedTooLarge'`, before they were implemented.
## Success Metrics
### Outcome
Move rarely read files to S3 Glacier storage classes after verification and human approval, reduce the volume's used capacity, and be able to find and restore moved files from the ledger.
### Metrics
Target values are yours to set; none are given here.
| Category | Metric | Definition |
|---|---|---|
| Business Outcome | Capacity freed | Difference in volume used space before and after the run (after snapshots are tidied). `bytesDeleted` (`-result.json`) is the total size of deleted files, not the space freed: while snapshots remain the volume's usage does not fall, and for compressed or deduplicated data less space is freed than the logical size |
| Business Outcome | Expected monthly storage saving | (GB moved off the capacity pool × price difference) − (archive class storage, per-object overhead, retrieval charges). Prices: see "Cost estimation" below |
| Technical KPI | Verification match rate | `VERIFIED` ÷ (`VERIFIED` + `MISMATCH`) |
| Technical KPI | Files not deleted | Sum of `CHANGED`, `MISMATCH` and `FAILED` |
| Technical KPI | Restore verification match rate | `RESTORE_VERIFIED` ÷ (`RESTORE_VERIFIED` + `RESTORE_MISMATCH`) |
| Quality KPI | Files deleted without approval | Must be 0. Count `DELETED` items with an empty `approvedBy` or `approvedAt` |
| Cost KPI | Lambda, Fargate, DynamoDB, S3 requests, state transitions and archive class storage per run | Estimate with the formula in "Cost estimation" from a measured `dryRun=true` run with a small `maxFiles` |
| Go / No-Go | Technical: in a run on the real environment, every copied file is `VERIFIED`, a deliberately created `CHANGED` file is not deleted, a self-approval by the starter is refused, restored files are `RESTORE_VERIFIED`. Business: the expected saving exceeds the operating cost (approval effort, handling restore requests); the entry point and target response time for restore requests (including the class's restore time) are decided; users have been told | Do not use `dryRun=false` on a production volume until all are met. Name who decides each (data owner, approver, operations owner) first |

PoC planning and pre-production checks are in the FSx for ONTAP Adoption Playbook's [pre-production review checklist](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/blob/main/docs/ja/playbooks/04-build/checklists/pre-production-review.md) and [pre-migration inventory](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/blob/main/docs/ja/playbooks/01-assess/checklists/inventory.md) (both in Japanese). For this pattern's PoC, raising `maxFiles` through 20, 200 and 2,000 while recording parent duration, state transitions and Fargate seconds gives per-file values. A PoC plan table is in the section on getting started in your own environment of the Playbook's [archive use cases and integrations note](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/blob/main/docs/ja/domains/data-utilization/notes/archive-use-cases-and-integrations.md) (in Japanese).
### Measurement Method
Step Functions execution history and logs (`/aws/vendedlogs/states/<stack>-archive` and `-restore`, without execution data), `manifests/<runId>-result.json`, `manifests/<runId>-approval.json`, CloudWatch EMF metrics (`FilesVerified`, `FilesDeleted`, `FilesMismatch`, `FilesChanged`, `FilesFailed`, `FilesStuckDeleting`, `BytesVerified`, `BytesDeleted`, `RestoreVerified`, `RestoreMismatch`, `ApprovalPendingHours`), and the ledger.

Alarms (all to the notification topic):

| Alarm | Condition |
|---|---|
| `ArchiveExecutionsFailedAlarm`, `RestoreExecutionsFailedAlarm` | One or more failed, timed-out or aborted executions in 5 minutes |
| `ApprovalPendingAlarm` | An approval request has waited longer than `ApprovalAlarmHours` (default 24) |
| `FilesStuckDeletingAlarm` | A run ended with `DELETING` or `APPROVED` items |
| `FilesMismatchAlarm` | An archived copy did not match (`MISMATCH`) |
| `RestoreMismatchAlarm` | A restored file did not match the ledger |
The notification topic is encrypted with a customer managed KMS key. The AWS managed key (`alias/aws/sns`) has a key policy that cannot be edited, and EventBridge and CloudWatch alarms can publish to an encrypted topic only with a customer managed key that allows the service principals `kms:GenerateDataKey*` and `kms:Decrypt` ([Amazon SNS key management](https://docs.aws.amazon.com/sns/latest/dg/sns-key-management.html), read 2026-11-26). The second run confirmed that EventBridge failure notifications and alarm notifications arrive. [E-022]
## Performance Considerations
The default concurrency is based on the one measurement below. The rest are design factors and were not measured.
- Each source file is read twice: once through the Access Point for hashing, and once server-side by `CopyObject`. Read requests are charged, and data in the capacity pool also incurs capacity pool read charges
- Concurrency is `MapConcurrency` (default 1, for both archive and restore). In one measurement a Lambda function read 5.3 GB (about 4.94 GiB) through the Access Point in 69.8 seconds, about 76 MB/s on one stream, which is about 60% of this environment's 128 MBps throughput capacity. Two streams would be about 152 MB/s, above that capacity. Each file is read twice and the same volume serves your users, so the default is 1. Large files at higher concurrency are in the next item. With 1,000 files of 256 KiB, `MapConcurrency` 10 took 7 min 7 s in total against 69 min 10 s at 1. Before raising it, watch the file system's `DataReadBytes` and client latency during a run
- 4 files of 2 GiB (`GLACIER`, a dry run that hashes and copies) were measured together with an NFSv3 probe on the same volume that read 4 KiB with `O_DIRECT` and wrote 4 KiB with `O_DSYNC` every 0.5 seconds (2026-12-06 UTC, first-generation `SINGLE_AZ_1`, 128 MBps, one run per setting). Both runs read 16 GiB, because each file is read twice. At `MapConcurrency` 4 the hash-and-copy phase finished in 1 min 19 s, file system reads reached about 286 MB/s in the busiest minute, `NetworkThroughputUtilization` rose to 113 % and CPU to 43 %. The probe's read latency rose to p90 6.0 ms, p99 554 ms and a maximum of 575 ms (idle p50 0.9 ms); write p99 was 8.3 ms. At `MapConcurrency` 1 the phase took 4 min 30 s, reads were about 72 MB/s, utilization reached 58 % and CPU 18 %, and the probe's read p99 was 2.7 ms with a maximum of 4.3 ms. With large files on a 128 MBps file system, raising `MapConcurrency` above 1 can make other clients see read latency of hundreds of milliseconds. Watch `DataReadBytes`, `NetworkThroughputUtilization` and client latency during a run
- The 5 GiB default for `LargeFileThresholdBytes` follows from the single-request `CopyObject` limit. At the speed above Lambda's 15 minutes would cover about 63 GiB, but that is one data point
- The listing loads every `ListObjectsV2` result into one Lambda's memory. Split with `prefix` beyond a few million objects
- `selection=ATIME` walks directories depth-first. The scan limit is 200,000 entries (`ONTAP_SCAN_LIMIT`); past it, partial results are returned
- Restore waiting time depends on the class and `tier`. AWS documents S3 Glacier Deep Archive as within 12 hours for Standard and 48 hours for Bulk. `RestoreMaxWaitHours` defaults to 72. For classes with long waits, a larger `RestorePollMinutes` means fewer polling transitions. In the measured `Standard` and `Bulk` restores the first file took 3 h 10 min and 5 h 28 min, and at the default `MapConcurrency` of 1 each file's wait adds up (see the restore section). In a `Standard` restore through the pattern, the first S3 Glacier Deep Archive file took about 8 h 21 min (`MapConcurrency` 4, see the restore section)
- Fargate tasks are bounded by `FargateTimeoutSeconds` (default 7200 s). Every Task has a `TimeoutSeconds`, and a timeout is retried
## Cost estimation
The bill was read for the two runs of 1,000 files of 256 KiB (the table below). Below are measured usage values and published per-object terms to estimate from.
State transitions per file in the two runs (one run each):

| Execution | State transitions per file | Source |
|---|---|---|
| Archive dry run | 17 (119 ÷ 7), 18 (72 ÷ 4) | The seven-file run including 5.5 GiB; the exclusion-and-approval run |
| Archive real run (including deletes) | 18 (127 ÷ 7), 19.5 (78 ÷ 4) | Same |
| Restore (`Expedited`; the exclusion-and-approval run with verification) | 18 (107 ÷ 6), 14 (56 ÷ 4) | Same |
Classes with long waits add transitions with every poll.
Request counts for the 1,000-file runs are in the usage section above.

Bill of the 1,000-file runs (the whole day of 2026-11-30 UTC, ap-northeast-1, account-level values from Cost Explorer). For S3, Lambda and Step Functions the figures are account-level totals for the day, so they are not tied to the two runs. Other S3 requests of that day include work from other sessions and are not listed.

| Usage type | Quantity | Cost |
|---|---|---|
| Step Functions state transitions | 32,975 | $0.82 |
| PUT requests into S3 Glacier Flexible Retrieval | 2,031 | $0.07 |
| Lambda | below $0.001 per usage type | below $0.001 |

Per 1,000 files that is about $0.41 in state transitions (about 16.5 per file) and about $0.035 in Glacier PUT requests. Storage and the minimum storage duration come on top. For your own estimate, take prices from the pricing pages for your Region and date.
Per-object storage terms ([Comparing the Amazon S3 storage classes](https://docs.aws.amazon.com/AmazonS3/latest/userguide/storage-class-intro.html#sc-compare), read 2026-11-26):

| Class | Minimum storage duration | Per-object overhead, minimum billable size |
|---|---|---|
| S3 Glacier Instant Retrieval | 90 days | Minimum billable object size 128 KB |
| S3 Glacier Flexible Retrieval | 90 days | 40 KB of metadata (32 KB at this class's rate, 8 KB at the S3 Standard rate) |
| S3 Glacier Deep Archive | 180 days | 40 KB of metadata (same split) |
Formula: monthly cost ≈ files × transitions per file × price per transition + Lambda and Fargate duration × price + files × (request prices for `CopyObject`, `HeadObject`, `DeleteObject` and the like) + storage (data + files × overhead) × class price + retrieval charges when restoring. Take prices from [Amazon S3 pricing](https://aws.amazon.com/s3/pricing/) and [AWS Step Functions pricing](https://aws.amazon.com/step-functions/pricing/) for your Region and date; none are written here.
## Governance Note
> This pattern provides technical architecture guidance. It is not legal, compliance or regulatory advice. Consult qualified professionals.
- Verification results and the approval are assistive signals for a person's final decision. No AI is used
- The pattern does not meet retention or immutability requirements. Object Lock and similar features are not used, so anyone with permission can delete
- Output classification: the ledger and manifests contain file paths, sizes, hashes and attributes. A path can contain a person's name or a patient or case identifier, so outputs carry `data_classification` `RESTRICTED` by default ("Restricted — Limited access" in `shared/data_classification.py`). When the data's own classification is stricter, set the `DataClassification` parameter to it. You decide the classification. File contents go to the archive bucket; treat them as the original data is classified
- Human Review: approval is required for every run. There is no confidence-based auto-approval. By default, nothing is deleted when the starter and the approver are the same principal. This compares declared values and is not proof of identity; CloudTrail `userIdentity` is the after-the-fact control
- IAM: only the `delete` function's role holds `s3:DeleteObject` on the Access Point, and only the restore state machine and the restore Fargate task role hold `s3:PutObject` there. The archive Fargate task only copies and can neither delete nor overwrite source files. No principal can delete ledger items When ingest is deployed, the role of the ingest state machine also holds `s3:PutObject` on the Access Point. Ingest deletes nothing.
- Audit: approvals and deletes are recorded in the ledger (`approvedBy`, `approvedAt`, `requestedBy`, `deletedBy`, `deletedAt`), `manifests/<runId>-approval.json`, and Step Functions history and logs. CloudTrail records the deletes only when a trail has S3 data events enabled. In the approval-and-restore path check (2026-11-28), a trail with `resources.type` `AWS::S3::AccessPoint` recorded 11 `DeleteObject` events, all from the `delete` function's role
- Number of copies: without a second copy, the archive bucket's object is the only copy after deletion. The approval notification says so
## Constraints and unverified items
- A direct copy from the Access Point to a bucket in another Region returned `AccessDenied` (one Access Point, once). The second copy only targets buckets in the same Region
- Checked on a UNIX-style volume. A content change that keeps size and mtime is not detected by the ETag-and-size check (see "Behaviors confirmed in the end-to-end runs"). Whether `chown` changes the ETag was not checked
- Attribute capture uses directory listings, reading the whole parent directory for one file; large directories are slow
- Versioning on the archive bucket is not Object Lock. Versions remain, but anyone with permission can delete them
- Files above 50 GiB are not selected by default. If included with `allowOversize: true`, a restore requests the S3 Glacier restore but does not copy them to the Access Point, and the ledger records `RESTORED_IN_BUCKET`; download them from the bucket key
- `requestedBy` and `approver` are declared values. Check separation per principal with IAM and CloudTrail
- Ingest reads one source bucket per stack (`IngestSourceBucketName`). One run takes at most 1,000 objects, and one Lambda function makes the listing's `HeadObject` calls. An interrupted run is not resumed; to ingest the same content again, use a new `runId`. Keys that were already copied come back as `EXISTS`
- Not measured for ingest (reason: technically hard, or outside this check): `INGEST_MISMATCH` when the copy differs from the source (unit tests only, because the test had no means to corrupt a copy on purpose), an SSE-KMS source bucket, S3 Glacier Deep Archive and the `Standard` and `Bulk` tiers, a 1,000-object run and a changed `MapConcurrency`, signature verification of an ingest approval record with `tools/verify_approval_chain.py` (the principal used was not `AuditPrincipalArn`; the chain head matched), and ingest with `ApprovalSigning=false`
## Related documents
- [Architecture](docs/architecture.en.md)
- [S3 Access Points compatibility notes](../../../docs/s3ap-compatibility-notes.md)
- [Comparison of 9 mechanisms for moving files to archive classes](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/blob/main/docs/ja/reference/comparison/archive-tiering-library-options.md) (in Japanese)

---

<!-- playbook-reading:start -->
## Read before going to production

How the constraints that surface after deploying translate into design decisions is covered in the [FSx for ONTAP Adoption Playbook](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook). The same content in two places means the copy that stops being updated outlives the one that was corrected.

- [Data Utilization](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/tree/main/docs/en/domains/data-utilization) — constraints of reaching data through an access point (every pattern)
- [Data Protection](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/tree/main/docs/en/domains/data-protection) — where the decisions concentrate for this pattern
- [Build](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/tree/main/docs/en/playbooks/04-build) — run through before production (every pattern)
<!-- playbook-reading:end -->
