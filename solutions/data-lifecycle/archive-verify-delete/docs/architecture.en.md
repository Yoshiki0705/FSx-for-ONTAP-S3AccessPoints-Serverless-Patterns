# archive-verify-delete architecture

🌐 **Language / 言語**: [日本語](architecture.md) | English

## Overview

Archiveless is the idea that, just as serverless lets users stop thinking about where servers are and which resources run them, users need not think about where archived data is kept or which resources hold it. This architecture implements the idea in two processes: the archive process (copy rarely accessed files to an S3 Glacier storage class, then remove them from the volume after an integrity check and approval) and the ingest process (copy S3 data to an Amazon FSx for NetApp ONTAP (FSx for ONTAP) volume as files, under file access permissions and audit logs). A removed file is no longer at its original path, and getting it back means waiting for a restore (minutes to 48 hours). Instead of tracking locations by hand, the ledger records where every file went, state machines do the work, and, during operation, people start runs and approve (people also do the setup and re-apply attributes after a restore). The [README](../README.en.md) covers the idea and how to use it.

Reading, writing, and removing files need no NFS mount. There are two exceptions. Selecting files by last access time (`selection=ATIME`) and reading file attributes use the ONTAP REST API (a Lambda function in the VPC). Re-applying the owner, mode, and modification time after a restore needs a host that mounts the volume over NFS. This page describes the components, the permissions, and what happens when something fails.

## Components

| Component | Role | Where it runs |
|---|---|---|
| `archive` state machine | Select, record, copy, verify, wait for approval, record the approval, delete, and summarize. | Step Functions (Standard, Distributed Map) |
| `restore` state machine | Select from the ledger, request the retrieval, wait, copy back to the Access Point, and verify the restored files. | Step Functions (Standard, Distributed Map) |
| `ingest` state machine | List the source bucket, wait for approval, copy to the Access Point, and verify the copy with checksums. It deletes nothing. The stack deploys it only when you set `IngestSourceBucketName`. | Step Functions (Standard) |
| `ingest` (function) | Helpers for ingest: list the source bucket, check for a file with the same key, copy, and verify. | Lambda (outside the VPC) |
| `select` | Validate the input (reject a reused `runId`), select by `MTIME`, check the `ATIME` candidates, and apply the exclusions. | Lambda (outside the VPC) |
| `ontap_rest` | List candidates by `accessed_time` and read file attributes. | Lambda (inside the VPC; optional) |
| `record` | Read each file from the Access Point, compute the hashes, and write them to the ledger. | Lambda (outside the VPC) |
| `ledger` (function) | Compare the bucket's `HeadObject` with the ledger and mark the item `VERIFIED` or `MISMATCH`. Record failures. | Lambda |
| `approval` | Write the manifest for approval (`manifests/<runId>.json` for the first round, `manifests/<runId>/resume-<n>.json` for a `resume` round), store the task token, and send the notification. After the approval, check that the approver and the starter differ, and mark the ledger items `APPROVED`. | Lambda |
| `delete` | For `APPROVED` items only, check the ETag and size, and delete the file on the Access Point if they match. Tidy up interrupted items with `reconcile`. | Lambda |
| `summarize` | Write the result JSON, emit the EMF metrics, send the notification, and delete the token. | Lambda |
| `restore` (function) | Helpers for restore: select, check existence, judge the retrieval state, finalize, verify after the restore, and write the re-apply script and the result file. | Lambda |
| `watchdog` | Emit the time that an approval request has waited (`ApprovalPendingHours`) every 15 minutes. | Lambda (EventBridge schedule) |
| Fargate tasks (one for archive, one for restore) | For files larger than 5 GiB: hashing and multipart copy, and the restore with its verification. | ECS Fargate (ARM64; optional; two task roles) |
| The ledger (table) | The state, checksums, and attributes of each `(runId, key)`. | DynamoDB (PAY_PER_REQUEST, PITR, deletion protection; you can remove deletion protection with UpdateTable) |
| The archive bucket | The copied objects (`<prefix><runId>/<original key>`) and the manifests (`manifests/`). | S3 (newly created; no Object Lock) |
| Alarms and notifications | Failed runs, the length of an approval wait, a stopped `watchdog`, pending deletions, `FAILED` items, approval signature mismatches, copy and ingest mismatches, and ingest items that were not copied (12 alarms; the list is in "Measurement method" in the README). | CloudWatch alarms and SNS (encrypted with a customer managed key) |

A Lambda function in the VPC reaches only the ONTAP management endpoint. It does not reach an Access Point with an internet origin. For this reason, this code separates its functions into `ontap_rest` (inside the VPC) and all the others (outside the VPC).

## Processing flow

```text
archive: Plan → [resume: ResumeReconcile → ResumeDefaults → go to PrepareManifest]
  → [MTIME: SelectMtime | ATIME: AtimeCandidates → SelectFromCandidates]
  → ProcessFiles (Distributed Map, per file):
       attributes → Record → (≤5 GiB: copyObject | >5 GiB: Fargate) → HeadArchived → CompareArchive
       → (optional) second copy → HeadSecond → CompareSecond
  → PrepareManifest → RequestApproval (waitForTaskToken) → ApprovalCheck → DryRunChoice
  → RecordApproval (separate starter and approver; mark the ledger APPROVED) → ApprovalRecordedChoice
  → DeleteFiles (Distributed Map, `delete` for each file) → Summarize
restore: Select → RestoreFiles (Distributed Map): Prepare → (request retrieval → wait) → copy
  → [over 50 GiB: do not copy, RESTORED_IN_BUCKET] → Finalize (RESTORED) → verify (Lambda; Fargate over 5 GiB) → RESTORE_VERIFIED / RESTORE_MISMATCH → ReapplyManifest
ingest: Select (list the source bucket, ledger INGEST_LISTED) → [requireApproval: RequestApproval (waitForTaskToken) → ApprovalCheck → RecordApproval (INGEST_APPROVED)]
  → IngestFiles (Distributed Map): Prepare (check the approval, EXISTS) → (request retrieval → wait) → [over 50 GiB: do not copy, RESTORED_IN_BUCKET]
  → [no whole-object checksum: HashSource] → copyObject (with CopySourceIfMatch; Fargate over 5 GiB) → Finalize (INGESTED)
  → verify (Lambda; Fargate over 5 GiB) → INGEST_VERIFIED / INGEST_MISMATCH → Summarize (result, re-apply script)
```

To reach the deletion states, an execution must pass through all of `RequestApproval`, `ApprovalCheck`, `DryRunChoice`, and `RecordApproval`. The test `test_definitions.py` checks this property. It removes each of those states from the transition graph and confirms that the deletion states become unreachable. In addition, the `delete` function itself does not delete an item whose ledger status is not `APPROVED`. Even if you call the function directly, it does not delete an item that has no approval record (`test_approval_gate.py`). The ingest process (the `ingest` state machine, which the stack deploys only when you set `IngestSourceBucketName`) deletes nothing. A ledger item of the ingest process carries `direction: INGEST`, its statuses do not include `APPROVED`, and the `delete` function rejects such an item (`test_ingest.py`).

## Verification method

| File size | How this code copies | Checksum | Reason |
|---|---|---|---|
| 5 GiB or less | `CopyObject` | `SHA256` (`FULL_OBJECT`) | The value in the bucket equals the SHA-256 of the file (confirmed on AWS; see "Checks of the AWS behavior that this code relies on" in the README). |
| More than 5 GiB | Multipart `UploadPartCopy` | `CRC64NVME` (`FULL_OBJECT`) | A multipart SHA-256 is `COMPOSITE` and does not equal the SHA-256 of the whole file. |

If the bucket returns `COMPOSITE`, or no checksum, this code does not count it as a match and marks the item `MISMATCH`. After a restore, this code compares the SHA-256, CRC64NVME, and size of the file that it read back from the Access Point with the ledger values, and sets `RESTORE_VERIFIED` or `RESTORE_MISMATCH`. `RESTORED` means only that the copy call succeeded.

## The ledger

| Attribute | Content |
|---|---|
| `runId` (PK), `key` (SK) | The run and the file key. |
| `status` | `SELECTED`, `RECORDED`, `COPIED`, `VERIFIED`, `APPROVED`, `DELETING`, `DELETED`, `RESTORED`, `RESTORE_VERIFIED`, `RESTORE_MISMATCH`, `RESTORED_IN_BUCKET`, `CHANGED`, `MISMATCH`, `FAILED`, `SKIPPED_TOO_LARGE`. |
| `size`, `etag`, `lastModified` | The values at the time of the listing. This code checks them again just before a deletion. |
| `sha256`, `sha256B64`, `crc64nvme` | Lambda writes them for files of 5 GiB or less. Fargate writes them for larger files. |
| `archiveBucket`, `archiveKey`, `storageClass` | The destination of the copy (`archiveKey` is `<prefix><runId>/<original key>`). |
| `attrs` | `uid`, `gid`, `mode`, `mtime`, and `atime` (when available). |
| `secondCopyRequired`, `secondCopy` | Whether a second copy is required, and its verification result. |
| `approvedBy`, `approvedAt`, `approvalExecutionArn`, `requestedBy` | The approval record. Only the `approval` function writes it, after an approval. |
| `claimedBy` | The ARN of the execution that holds the deletion. It lets a retry of a deletion decide whether it continues its own work. |
| `deletedBy`, `deletedAt`, `restoredAt`, `restoreRunId`, `restoreOutcome`, `restoreError`, `restoreNote` | The records of a deletion and a restore. `deletedBy` is taken from `approvedBy` in the ledger. `restoreOutcome` is `FAILED`, `RESTORE_TIMEOUT`, or `EXISTS` (`restoreError` is the AWS SDK error as a JSON string, and `restoreNote` is the reason for `EXISTS` and `RESTORED_IN_BUCKET`). Writing them does not change `status`. |

The move to `APPROVED` is a conditional write that the `approval` function makes after an approval, and only for items that are `VERIFIED`. An item can move to `DELETING` only from `APPROVED`, or from a `DELETING` that carries its own `claimedBy`. As a result, two executions never delete the same file at the same time, and an item without an approval record is never deleted. If a delete call ends with an exception, this code does not know whether the file was deleted, so it leaves `DELETING` and `claimedBy` in place. A Step Functions retry decides from the state of the Access Point. If the file is gone, it sets `DELETED` (`already gone on retry`). If the file exists, it deletes it.

## IAM

| Principal | Main permissions | Permissions it does not have |
|---|---|---|
| `delete` | `s3:GetObject`, `s3:DeleteObject`, and `s3:ListBucket` on the Access Point, `GetItem`, `UpdateItem`, and `Query` on the ledger, and reading the state of an execution (`states:DescribeExecution`; `reconcile`). To read the copy again just before a deletion, it also has `s3:GetObject` and `s3:ListBucket` on `<ArchivePrefix>*` in the archive bucket (and in the second bucket, when you use one). When `ApprovalSigning=true`, it has `s3:GetObject` on `manifests/*` and `kms:Verify` and `kms:GetPublicKey` on the signing key. | Writing to other buckets, and `kms:Sign`. |
| `approval` | `Query`, `GetItem`, and `UpdateItem` on the ledger, read and write on `manifests/*`, `PutParameter` and `DeleteParameter` on `/<stack>/approvals/*`, `sns:Publish`, and, when `ApprovalSigning=true`, `kms:Sign` on the signing key. | Deleting, and `kms:Verify`. |
| `record` | `s3:GetObject` on the Access Point, and `PutItem` on the ledger. | Deleting, writing to the Access Point, and updating the ledger. |
| `select` | `ListBucket` and `GetObject` on the Access Point, read and write on `manifests/*`, and `Query` and `PutItem` on the ledger. | Deleting, and writing to the Access Point. |
| `ledger` (function) | `GetItem`, `PutItem`, and `UpdateItem` on the ledger. It has no S3 permission. The `archive` state machine sends `HeadObject` to the bucket, and this function compares the result with the ledger value. | All S3 operations, and writing to the Access Point. |
| `summarize` | `Query` on the ledger, `s3:PutObject` on `manifests/*`, `ssm:DeleteParameter` on `/<stack>/approvals/*`, and `sns:Publish`. | Deleting, writing to the Access Point, and updating the ledger. |
| `restore` (Lambda function) | `Query`, `GetItem`, and `UpdateItem` on the ledger, `s3:GetObject` and `s3:ListBucket` on the Access Point, `s3:PutObject` on `manifests/*`, and `s3:GetObject` on `<ArchivePrefix>*` in the archive bucket. | Deleting, `s3:PutObject` on the Access Point, and `s3:RestoreObject` (the `restore` state machine requests retrievals). |
| `ingest` (Lambda function; only when you set `IngestSourceBucketName`) | `Query`, `GetItem`, `PutItem`, and `UpdateItem` on the ledger, `s3:GetObject` and `s3:ListBucket` on the one source bucket, `s3:GetObject` and `s3:ListBucket` on the Access Point, `s3:PutObject` on `manifests/*`, `ssm:DeleteParameter` on `/<stack>/approvals/*`, and `sns:Publish`. When `ApprovalSigning=true`, it also has `s3:GetObject` on `manifests/*` and `kms:Verify` and `kms:GetPublicKey` on the signing key. | Deleting, `s3:PutObject` on the Access Point, and `kms:Sign`. |
| `watchdog` | `ssm:GetParametersByPath` on `/<stack>/approvals`, and `ssm:DeleteParameter` on `/<stack>/approvals/*`. | All ledger, S3, and Access Point permissions. |
| `ontap_rest` (inside the VPC; optional) | `secretsmanager:GetSecretValue` on the `OntapSecretArn` secret only, `s3:PutObject` on `manifests/*`, and the permissions that a VPC connection needs (`AWSLambdaVPCAccessExecutionRole`). | Deleting, Access Point permissions, and ledger permissions. |
| The Fargate task role for archive | `GetObject` and `ListBucket` on the Access Point, read and write on the archive bucket, and `UpdateItem` on the ledger. | Deleting, and writing to the Access Point. |
| The Fargate task role for restore | `GetObject` and `PutObject` on the Access Point, read on the archive bucket, `GetItem` and `UpdateItem` on the ledger, and, when you deploy ingest, `s3:GetObject` on the one ingest source bucket (the ingest copy and read-back of files larger than 5 GiB also use this role). | Deleting. |
| The role of the `archive` state machine | Invoking Lambda, the S3 read and write that `CopyObject` needs, and starting ECS (the archive task only). | `s3:DeleteObject`, and writing to the Access Point. |
| The role of the `restore` state machine | Invoking Lambda, `s3:GetObject` and `s3:RestoreObject` on the archive bucket (the retrieval request), `PutObject` (`CopyObject`) on the Access Point, and starting ECS (the restore task only). | `s3:DeleteObject`. |
| The role of the `ingest` state machine (only when you set `IngestSourceBucketName`) | Invoking `ingest` and `approval`, `s3:GetObject` and `s3:RestoreObject` on the one source bucket, `PutObject` (`CopyObject`) on the Access Point, read and write on `manifests/*`, and starting ECS (the restore task only). | `s3:DeleteObject`. |

You allow permissions on the Access Point on both sides: in the IAM role and in the Access Point policy. In the role, this code writes both the alias form (`arn:aws:s3:::<alias>/*`) and the Access Point ARN form (`accesspoint/<name>/object/*`). If only one form is present, the deployment can succeed and the run can still be denied. This stack does not create an Access Point (it takes an existing one as a parameter) and does not manage its policy. So you build the policy from the role ARNs in the stack outputs with `tools/render_access_point_policy.py`, and attach it with `aws s3control put-access-point-policy` (the README section "Access Point policy to attach after deployment"). The policy allows `s3:DeleteObject` only to the role of the `delete` function, and `s3:PutObject` only to the restore roles and the role of the ingest state machine. The tests (`test_definitions.py` and `test_review_followup.py`) check three things. The only resource with `s3:DeleteObject` is the `delete` function. Only the two restore principals and the ingest state machine have `s3:PutObject` on the Access Point. The template contains no property or action for Object Lock, Vault Lock, SnapLock, or a retention period. The template does not use IAM to restrict the values that can be written to a ledger item. It reduces the number of principals that can update an item instead.

## Failure scenarios and blast radius

| Failure | Result | Blast radius |
|---|---|---|
| Someone rewrites the file after the copy. | The ETag does not match, so the item becomes `CHANGED`. This code does not delete it. | That file |
| Someone rewrites the file during the copy. | `CopySourceIfMatch` returns `PreconditionFailed`, and the item becomes `CHANGED`. | That file |
| The checksum in the bucket differs from the ledger, or is missing. | `MISMATCH`. This code does not delete it. | That file |
| Someone rewrites the file between the verification and the deletion. | This code does not detect it (in the checks, `DeleteObject` on an Access Point did not accept `If-Match`). | That file. The gap is one API round trip. |
| The approver does not respond. | The run stops at `ApprovalTimeoutHours` with `REJECTED_OR_TIMED_OUT`. Nothing is deleted. `ApprovalPendingAlarm` warns you first. | The run |
| The starter approves their own run (`RequireSeparateApprover=true`). | `RecordApproval` rejects it with `APPROVAL_REFUSED`. No item becomes `APPROVED`, and nothing is deleted. | The run |
| Signing the approval, or updating the head of the chain, fails (`ApprovalSigning=true`). | `RecordApproval` fails and the run goes to `SummarizeFailed`. No item becomes `APPROVED`, and nothing is deleted. | The run |
| Someone rewrote the ledger or a signed record, a record is missing, or `kms:Verify` fails (`ApprovalSigning=true`). | `delete` returns `NOT_APPROVED` (status `approval signature invalid`). This code does not delete the file. `tools/verify_approval_chain.py` checks the whole chain in the order of the chain: the signatures, `prevSignature`, the manifest that each record points to, and the size, ETag, and checksums of the ledger items (the README section "Tamper detection for approval records"). If you switch `ApprovalSigning` from `true` to `false` and back to `true`, the signing key changes, and this row refuses every approval from before the switch (observed for ingest; derived from the verification code for `delete`). | That file |
| You pass `dryRun` as a string. | An input error. Nothing happens. | The run |
| You start a run with a `runId` that was already used. | An input error (the run continues only if you add `resume`). | The run |
| A Lambda function or a Fargate task fails. | After the retries, the item is `FAILED`, and the ledger keeps the reason. This code does not delete the file. | That file |
| A Fargate task does not end. | At `FargateTimeoutSeconds` (default 7200 seconds), `States.Timeout`. This code retries once, and then the item is `FAILED`. | That file |
| An exception occurs after a delete call (a timeout, or a failed ledger write). | The item keeps `DELETING` and `claimedBy`. The retry looks at the Access Point. If the file is gone, it sets `DELETED`. If the file exists, it deletes it. | That file |
| The retries ran out, or an execution stopped and left `DELETING` or `APPROVED`. | The result is `COMPLETED_WITH_ERRORS`, and `FilesStuckDeletingAlarm` notifies you. You tidy up with `resume` (the README section "Recovering an interrupted deletion"). | That file |
| A restored file differs from the ledger. | `RESTORE_MISMATCH`, and `RestoreMismatchAlarm` notifies you. This code leaves the file out of the attribute re-apply script. | That file |
| A restored file is larger than the upload limit of an Access Point (50 GiB). | This code requests the S3 Glacier retrieval but does not copy, and the item becomes `RESTORED_IN_BUCKET`. It appears in `restoredInBucketOnly` in the result, and `outcome` is `COMPLETED_WITH_ERRORS`. | That file |
| A restore item fails, or exceeds the wait limit. | This code records the reason on the ledger item (`restoreOutcome` and `restoreError`; it does not change the status). The item appears in `failed` in the result, and `outcome` is `COMPLETED_WITH_ERRORS`. This code also writes the result to `manifests/<runId>-restore-<restoreRunId>-result.json` (I checked the writing with unit tests only. In the real restores of 2026-12-08, the result was only in the execution output). | That file |
| The restore destination already has a file with the same name. | `EXISTS`. This code does not overwrite it. It writes `restoreOutcome=EXISTS` and `restoreNote` to the ledger and does not change `status` (I checked the writing with unit tests only. In the real check of 2026-12-08, the reason remained only in the execution output). | That file |
| The ingest destination is an NTFS-style volume, and the ACL of the destination parent does not contain the Access Point user (or its group). | `CopyObject` to the Access Point fails with `AccessDenied`, and neither the file nor the implicit directory is created (I measured this by calling `CopyObject` directly, and I did not measure the state of the state machine item). The owner of an ingested file is the Access Point user, and the ACL is inherited from the parent ([README](../README.en.md#applying-permissions-and-auditing-to-ingested-files)). | That file |
| The ingest destination is a UNIX-style volume, and ONTAP fails to resolve the name of `UnixUser` (LDAP and ns-switch). | The create call of the Access Point returns no error, and about 40 seconds later the state becomes `FAILED` (`Failed to lookup the provided user in ONTAP.`). You see it with `describe-s3-access-point-attachments`. The `FAILED` Access Point stays in the list ([README](../README.en.md#how-to-read-an-ldap-access-point-that-becomes-failed)). | Access Point |
| The LDAP server stopped (UNIX style). | The Access Point of an already resolved user stays `AVAILABLE`, and data operations continue (96 of 96 in a stop of 32 minutes 25 seconds). Creating an Access Point with a new name gives `FAILED`. A change of the LDAP `uidNumber` does not take effect ([README](../README.en.md#expected-results-with-an-ldap-user)). | Access Point |
| In an ingest, the wait for an S3 Glacier retrieval exceeds the approval validity. | The recheck after the retrieval gives `APPROVAL_EXPIRED` (`NOT_APPROVED`), and this code does not copy the file. You have already paid for the retrieval. With `ApprovalValidityHours=1`, 5 of 5 files expired, and with 24, 0 of 5 (2026-12-09, once each). | That file |
| The caller's OIDC identity does not satisfy the trust policy of the role or the Access Point policy. | The assume gets `AccessDenied`, or the Access Point gets `AccessDenied` (`with an explicit deny in a resource-based policy`). This code creates no file. The OIDC identity appears neither as the file owner nor in the ONTAP audit, and it remains in CloudTrail ([README](../README.en.md#configuration-with-an-oidc-identity-as-the-caller)). | That call |

## Rollback

You can stop an archive run before approval, after the copy, and this code deletes no file. After a deletion, you restore with the `restore` state machine. Items that remain in `DELETING` or `CHANGED` are also selected for a restore if a copy exists in the archive bucket. The objects in the archive bucket and the ledger remain after you delete the stack (`DeletionPolicy: Retain`).

## Output classification

The ledger and the manifests hold file paths, and a path can contain a person's name or a case identifier, so `data_classification` defaults to `RESTRICTED` ("restricted access" in `shared/data_classification.py`). You can change it with the parameter `DataClassification`. Handle the file contents at the same classification as the source data.
