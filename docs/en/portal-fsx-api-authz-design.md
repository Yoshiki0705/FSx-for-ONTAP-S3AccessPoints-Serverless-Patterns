# Moving file portal screens from the ONTAP REST API to the FSx API

🌐 **Language / 言語**: [日本語](../ja/portal-fsx-api-authz-design.md) | English

> **Scope**: This is a design proposal. No screen has moved to the FSx API yet. Every item carries a source label. **Documented** means an AWS documentation statement (URL given). **Measured** means a one-or-two-run measurement recorded in the [2026-11 updates page](fsx-ontap-2026-11-updates.md). **Proposal** means a design decision made on this page, with neither a documentation source nor a measurement. These are sample runs, not production estimates. The authorization design is not a legal or compliance judgment.

## Conclusion
This proposal moves five screens of the file portal (`solutions/amplify-portal`) from the ONTAP REST API to the Amazon FSx API for Amazon FSx for NetApp ONTAP (FSx for ONTAP), in this order:

1. SnapMirror status (read-only)
2. Snapshots
3. Clones with S3 Access Points
4. Cluster peers and SVM peers
5. Copy to and from buckets

There are four principles.

- **One Lambda function and one IAM role per screen.** Today a single `ResourceMgmtLambdaRole` holds Secrets Manager, S3, DynamoDB and SVM deletion. Adding FSx API operations to it would widen the blast radius of one compromise (proposal).
- **Start from the existing `storage-admin` Cognito group.** Add a new group only if peer creation is split off (proposal).
- **FSx API reads use `Resource: "*"`, with the reason stated; writes are scoped.** Writes are scoped by file system ARN and tag conditions (documented, per screen below).
- **State what stays on ONTAP REST.** Snapshot locking (Tamperproof), quotas, ARP and similar.

## Notation and sources
| Label | Meaning | Example |
|---|---|---|
| Documented | An AWS documentation statement, with URL | [Service Authorization Reference for FSx](https://docs.aws.amazon.com/service-authorization/latest/reference/list_amazonfsx.html) |
| Measured | A numbered row (#1 to #5) in the "measured results" table of the [2026-11 updates](fsx-ontap-2026-11-updates.md). `ap-northeast-1`, first-generation `SINGLE_AZ_1`, one or two runs | #2: clone with S3 Access Points |
| Proposal | A design decision on this page | How roles are split |

## Current configuration
| Item | Today | Source |
|---|---|---|
| Path | A Lambda function in the VPC connects to the ONTAP management endpoint over HTTPS with a Secrets Manager credential | [Admin capability map](../../solutions/amplify-portal/docs/admin-capability-map.en.md) |
| Roles | One `ResourceMgmtLambdaRole` for resource management. Snapshots use `ListSnapshotsFunction` (`protectionQuery` / `protectionMutation`) | `solutions/amplify-portal/amplify/backend.ts` |
| FSx API use | SVM listing and deletion (`fsx:DescribeStorageVirtualMachines` on `*`, `fsx:DeleteStorageVirtualMachine` on SVM ARNs) | same |
| Authorization | AppSync `allow.authenticated()` or `allow.groups(["storage-admin"])`. Storage-side permission is the last line | [Portal authorization model](portal-authorization-model.md) |
| ARN construction | `least-privilege-arns.ts` takes a `Deployment` (partition / region / account) and returns the ARN | `solutions/amplify-portal/amplify/least-privilege-arns.ts` |

**Where authorization lives changes.** With ONTAP REST, the ONTAP-side role was the last line. With the FSx API, the IAM role of the calling Lambda function is the last line (proposal, same reading as the [updates page](fsx-ontap-2026-11-updates.md#proposed-changes-for-the-file-portal)).

## Shared design
### Path and networking
Lambda functions that call the FSx API stay outside the VPC. They do not need to reach the management endpoint, and the Lambda function and Step Functions in `clone-with-s3ap.yaml` ran without a VPC (measured, #2). Putting them in a VPC would require an FSx interface endpoint or NAT. This is the same reasoning as `platformDiscoveryFunction` (comment in `backend.ts`).

### File system ID setting
The portal configuration has no file system ID item today (only `restoreAllowedFileSystemIds` for recovery). To scope ARNs, add a new setting `fsxFileSystemId` (proposal).

- The shape is `fs-` followed by eight or more hex digits (documented: the `FileSystemId` pattern in [CreateClusterPeer](https://docs.aws.amazon.com/fsx/latest/APIReference/API_CreateClusterPeer.html)).
- When unset, synth stops instead of falling back to `*` (proposal). The existing `ontapSecretArn` falls back to `*` when unset, but a write grant that falls back to `*` would cover every file system. Reads are already `*`.

### ARN shapes
| Resource | ARN | Source |
|---|---|---|
| file-system | `arn:${Partition}:fsx:${Region}:${Account}:file-system/${FileSystemId}` | [Service Authorization Reference](https://docs.aws.amazon.com/service-authorization/latest/reference/list_amazonfsx.html) |
| volume | `.../volume/${FileSystemId}/${VolumeId}` | same |
| snapshot | `.../snapshot/${VolumeId}/${SnapshotId}` | same |
| storage-virtual-machine | `.../storage-virtual-machine/${FileSystemId}/${StorageVirtualMachineId}` | same |
| snapmirror-relationship | `.../snapmirror-relationship/${FileSystemId}/${VolumeId}/${SnapmirrorRelationshipId}` | same |
| cluster-peer | `.../cluster-peer/${FileSystemId}/${ClusterPeerId}` | same |
| svm-peer | `.../svm-peer/${FileSystemId}/${StorageVirtualMachineId}/${StorageVirtualMachinePeerId}` | same |

**The snapshot ARN carries no file system ID.** It carries the volume ID. Scoping by file system therefore needs either an enumerated list of volume IDs or the tag condition below.

### Tag conditions
The FSx service authorization reference lists `aws:ResourceTag/${TagKey}` and `aws:RequestTag/${TagKey}` as condition keys for snapshot deletion, volume creation, cluster peer creation and others (documented). The keys it lists are those two, `aws:TagKeys`, `fsx:ParentVolumeId`, `fsx:StorageVirtualMachineId`, `fsx:SnapmirrorSourcePath` and a few others.

- **Measured usage**: clone creation required `aws:RequestTag/ManagedByStack`, and deletion was scoped by `aws:ResourceTag/ManagedByStack` (measured, #2 and #4).
- **Proposal**: tag what the portal creates (volumes, snapshots, and the volume behind an Access Point) with `ManagedBy=portal`, and scope deletion and detachment by that tag. Anything created outside the portal cannot be deleted from the portal. This is intended, and the UI says why (failure mode 2).
- `fsx:ParentVolumeId` and `fsx:StorageVirtualMachineId` are listed for `CreateVolume`, but whether they are evaluated for an ONTAP clone (`CloneConfiguration`) has not been tested. Before relying on either, confirm that a request that should be denied is denied.
- The condition key list has no key for peer addresses (`PeerAddresses`) or `AllowedSvmMode`. These are checked against an allow-list in the Lambda function (proposal, screen 4).

### Reads cannot be scoped by resource
`DescribeSnapshots`, `DescribeSnapmirrorRelationships`, `DescribeClusterPeers`, `DescribeStorageVirtualMachinePeers`, `DescribeVolumes` and `DescribeS3AccessPointAttachments` have an empty resource type in the service authorization reference (documented). This matches the existing note at the top of `least-privilege-arns.ts`. They keep `Resource: "*"` with a stated reason. Response narrowing:

- `DescribeSnapmirrorRelationships` accepts a `file-system-id` entry in `Filters` (documented: [API reference](https://docs.aws.amazon.com/fsx/latest/APIReference/API_DescribeSnapmirrorRelationships.html); at most one filter). The portal Lambda function always sets it (proposal).
- A request without the filter also returns relationships on other file systems in the same account and Region. IAM cannot prevent that, so code and a unit test pin it (proposal).

### Audit and correlation
- CloudTrail records every FSx API call as an event (documented: [Monitoring FSx for ONTAP API calls with CloudTrail](https://docs.aws.amazon.com/fsx/latest/ONTAPGuide/logging-using-cloudtrail-win.html)).
- **The caller is the Lambda role, and the Cognito user who acted does not appear in CloudTrail.** This is the same shape as the existing portal operation history ([Portal authorization model](portal-authorization-model.md#two-audit-sources)). The portal ledger (DynamoDB) records `userId`, group, operation, target ID and a request ID, and is matched to CloudTrail by request ID (proposal).
- For passing a request ID, `CreateClusterPeer` has an idempotency `ClientRequestToken` (documented). Whether the other operations have an equivalent is to be checked per operation in the API reference before use (unconfirmed).

## Per-screen design
### Screen 1: SnapMirror status (read-only)
| Item | Content |
|---|---|
| API | `DescribeSnapmirrorRelationships`. The response includes `Healthy`, `LagTimeInMinutes`, `Lifecycle`, `State`, `TransferState` and `UnhealthyReason` (documented: [API reference](https://docs.aws.amazon.com/fsx/latest/APIReference/API_DescribeSnapmirrorRelationships.html)) |
| Cognito group | `storage-admin` (same as the current SnapMirror panel). Whether to open read access to `auditor` is a separate decision and is not part of this PR (proposal) |
| AppSync | A new read field (for example `fsxReadQuery`) with `allow.groups(["storage-admin"])` (proposal) |
| IAM action | `fsx:DescribeSnapmirrorRelationships` only |
| Resource | `*` (empty resource type; documented) |
| Role | One dedicated role. No Secrets Manager, S3 or DynamoDB. Ledger writes need a separate grant (see "Audit and correlation") |
| CloudTrail | `DescribeSnapmirrorRelationships` |
| Measured | Whether a relationship created in ONTAP appears through the AWS API is step 2 of the self-check list on the updates page, and has no result yet. Run it once before moving the screen |

**Difference after the move**: the current panel shows only relationships whose destination is on this cluster ([admin capability map](../../solutions/amplify-portal/docs/admin-capability-map.en.md)). Whether the FSx API list returns the same range is unconfirmed. Until it is confirmed, keep the existing REST screen and show the FSx API version beside it (proposal).

### Screen 2: Snapshots
| Operation | API | Cognito group | IAM action and resource |
|---|---|---|---|
| List | `DescribeSnapshots` | All signed-in users (same as current `protectionQuery`) | `fsx:DescribeSnapshots` on `*` |
| Create | `CreateSnapshot` | `storage-admin` | `fsx:CreateSnapshot` on `volume/${FileSystemId}/*` and `snapshot/*/*`. `fsx:TagResource` only when `aws:RequestTag/ManagedBy` is `portal` (proposal) |
| Delete | `DeleteSnapshot` | `storage-admin` | `fsx:DeleteSnapshot` on `snapshot/*/*`, only where `aws:ResourceTag/ManagedBy` is `portal` (proposal) |

- The resource types for `CreateSnapshot` are both snapshot and volume (documented).
- **The behavior of deleting a locked snapshot through the FSx API has not been measured.** Enabling and configuring locks (Tamperproof) stays on ONTAP REST, and the delete button is hidden for locked snapshots (proposal). Lock state must be read through ONTAP REST, so the list screen uses both the FSx API and ONTAP REST. While both paths exist, the VPC Lambda function stays.
- Snapshots created by a snapshot policy have no tag, and a conditional delete is denied for them. This is intended, and the UI explains it (failure mode 2).
- `CreateSnapshotPolicy` and related operations exist in the FSx API (documented), but they are outside this PR and stay on ONTAP REST.

### Screen 3: Clones with S3 Access Points
| Operation | API | Cognito group | IAM |
|---|---|---|---|
| Create clone | `CreateVolume` (`CloneConfiguration`) | `storage-admin` | `fsx:CreateVolume` on `volume/${FileSystemId}/*` and `storage-virtual-machine/${FileSystemId}/*` (plus `snapshot/*/*` when the source is a snapshot). `fsx:TagResource` with `aws:RequestTag/ManagedByStack` |
| Attach Access Points | `CreateAndAttachS3AccessPoint` | `storage-admin` | `fsx:CreateAndAttachS3AccessPoint` on `volume/${FileSystemId}/*`. `s3:CreateAccessPoint`, `s3:GetAccessPoint`, `s3:PutAccessPointPolicy` on `accesspoint/<prefix>*` |
| Detach and delete | `DetachAndDeleteS3AccessPoint`, `DeleteVolume` | `storage-admin` | Both on `volume/${FileSystemId}/*` with an `aws:ResourceTag/ManagedByStack` condition. `s3:GetAccessPoint`, `s3:DeleteAccessPoint` on `accesspoint/<prefix>*` |

- Documented: creating an access point needs `fsx:CreateAndAttachS3AccessPoint`, `s3:CreateAccessPoint` and `s3:GetAccessPoint`. `s3:PutAccessPointPolicy` is needed to add an optional access point policy ([Creating an access point](https://docs.aws.amazon.com/fsx/latest/ONTAPGuide/fsxn-creating-access-points.html)).
- Measured: this IAM shape worked in `infrastructure/fsx-native-data-management/clone-with-s3ap.yaml` (#2, #4). **The first option is not to give the portal Lambda function these permissions directly, but to have it start the two Step Functions state machines of that template (Provision and Cleanup) with `states:StartExecution`** (proposal), for three reasons:
  1. The validated IAM stays in the template, and the portal role needs only `StartExecution` and status reads.
  2. The template is under `infrastructure/`, which IAM Policy Validation covers (see "cdk-nag and IAM validation impact").
  3. Automatic deletion after a TTL already exists (measured, #4).
- **File system user for the Access Points**: the measured Provision run used the UNIX root user (#2). When the portal passes it, it allows only a non-privileged user fixed in configuration, so that user input cannot select root (proposal).
- Note (measured): `DetachAndDeleteS3AccessPoint` on an Access Point that was already deleted answers `not authorized`; the tag condition has nothing to evaluate. A Cleanup rerun succeeds only while the Access Points still exist. A leftover volume is removed by hand with `delete-volume` (updates page, "Constraints found").
- Note (measured): the Step Functions FSx model did not accept `CloneConfiguration`. Only the clone-creating call is a Lambda function, which needs botocore 1.44.10 or later and bundles a pinned boto3.
- The current "restore from snapshot" creates a FlexClone through Step Functions and is callable by all signed-in users ([Portal authorization model](portal-authorization-model.md)). A clone with S3 Access Points creates a new entry point to the data, so **its group is limited to `storage-admin`** (proposal).

### Screen 4: Cluster peers and SVM peers
| Operation | API | Cognito group | IAM |
|---|---|---|---|
| List | `DescribeClusterPeers`, `DescribeStorageVirtualMachinePeers` | `storage-admin`, `peering-admin` | Both on `*` (empty resource type; documented) |
| Create cluster peer | `CreateClusterPeer` | `peering-admin` (decided, below) | `fsx:CreateClusterPeer` on `cluster-peer/${FileSystemId}/*` and `file-system/${FileSystemId}` (documented) |
| Create SVM peer | `CreateStorageVirtualMachinePeer` | `peering-admin` | Same action on `storage-virtual-machine/${FileSystemId}/*` and `svm-peer/${FileSystemId}/*/*` (documented) |
| Update | `UpdateClusterPeer`, `UpdateStorageVirtualMachinePeer` | `peering-admin` | `cluster-peer/...`, `svm-peer/...` |
| Delete | `DeleteClusterPeer`, `DeleteStorageVirtualMachinePeer` | `peering-admin`, `confirm: true` required | Same ARNs |

- **`CreateClusterPeer` is an entry point to an ONTAP cluster outside this AWS account.** The API describes the peer as another FSx for ONTAP file system or an ONTAP cluster (documented: [Service Authorization Reference](https://docs.aws.amazon.com/service-authorization/latest/reference/list_amazonfsx.html), [API reference](https://docs.aws.amazon.com/fsx/latest/APIReference/API_CreateClusterPeer.html)).
- **The passphrase is passed as the ARN of a Secrets Manager secret** (`PassphraseSecretArn`, a plaintext secret in the same Region as the file system; documented). The current REST flow of "generate, then show once on screen" does not carry over. **Decision (2026-12-01, project owner): the portal creates the secret.** Creating and cleaning it up needs `secretsmanager:CreateSecret` and `secretsmanager:DeleteSecret`, which enlarges the role's blast radius. The limits are (proposal): (1) only the peering role (the role of screen 4) holds the permission; (2) secret names start with a fixed prefix (for example `fsx-peer-passphrase/`) and the IAM `Resource` is limited to it; (3) the passphrase is generated server-side and is never shown on screen or in CloudTrail parameters (no `GetSecretValue` for the screen's role); (4) a secret created for a peer that fails to create is deleted at once; (5) a secret under the AWS managed key was refused with `PassphraseSecretArn is not accessible`, so use a customer managed KMS key ([measurement, 2026-11-22](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/blob/main/docs/ja/domains/data-protection/notes/console-snapmirror-and-snapshot-policies-use-unpublished-api-operations.md), in Japanese). The permissions the key and FSx need are not confirmed.
- `AllowedSvmMode` (`ALL` / `NONE` / `SPECIFIED`) is a request parameter and not an IAM condition key. The portal rejects `ALL` and accepts only `SPECIFIED` and `NONE` (proposal).
- `PeerAddresses` is checked against an allow-list in Lambda configuration (the address ranges of the peer's intercluster LIFs) (proposal). An empty allow-list rejects creation.
- **Decision (2026-12-01, project owner): add a `peering-admin` group.** Only this group may create, change or delete peers and create the passphrase secret. Both `storage-admin` and `peering-admin` may read the list (proposal). Declare it in `groups` in `amplify/auth/resource.ts` with an explicit precedence; forgetting the declaration removes whole screens in a fresh deployment ([portal CDK pitfalls](../agent/portal-cdk-quality-gates.md)). The group is added in PR 0, before the screen 4 PR.

**What was implemented (screen 4, implementation PR)**
- Lists are `listClusterPeers` and `listSvmPeers` on `fsxReadQuery`. They send one `file-system-id` filter and drop rows of other file systems (matching the measurement that combined filters did not narrow `DescribeSnapshots`). Both `Describe*` actions define no resource type (documented; Service Authorization Reference, read 2026-12-01), so they use `*`.
- Writes go through a dedicated `FsxPeerWriteFunction` (outside the VPC, no ONTAP credential, its own role) behind `fsxPeerMutation`, which only `peering-admin` can call. `storage-admin` is not named. Actions: `createClusterPeer`, `createSvmPeer`, `updateSvmPeer` (applications), `deleteClusterPeer`, `deleteSvmPeer` (both need `confirm: true`). `UpdateClusterPeer` is not called.
- `AllowedSvmMode=ALL` is rejected; only `SPECIFIED` and `NONE` are accepted. SVMs under `SPECIFIED` must belong to the configured file system.
- `PeerAddresses` is checked with Python's `ipaddress` module against the `fsxPeerAllowedCidrs` setting (a list of CIDRs). An empty list rejects every create. A `/0` stops synth.
- The passphrase is 32 letters and digits from the `secrets` module (ONTAP's default policy requires at least 8 characters, and no upper limit was found; source: [NetApp documentation](https://docs.netapp.com/us-en/ontap-system-manager-classic/peering/task_preparing_for_cluster_peering.html)). It is stored in a new secret whose name starts with `fsx-peer-passphrase/`, encrypted with the customer managed key in `fsxPeerPassphraseKmsKeyArn` and tagged `ManagedBy=portal`. Creation is rejected while the key is unset.
- The passphrase is not in the response, the logs or the audit line. The request to FSx carries only the secret's ARN. If FSx refuses the create (the service answered with an error code), the secret is deleted at once with `ForceDeleteWithoutRecovery`, used only to roll back a secret the same call just created. When the outcome is unknown (a timeout, for example) the peer may exist, so the secret is kept and its ARN is returned.
- **How the passphrase reaches the operator**: the screen does not show it. The response and the list return only the secret's ARN. The operator reads the value from Secrets Manager with their own IAM permissions (`secretsmanager:GetSecretValue` and `kms:Decrypt` on the key) and enters the same value when creating the peer on the other cluster. The portal's role has no `GetSecretValue`. Who can read the value is decided by the key policy and IAM.
- Delete reads the tags with `ListTagsForResource` and calls the API only when `ManagedBy=portal` is present. Peers created outside the portal show as "Outside the portal" and have no delete button; IAM adds the same condition with `aws:ResourceTag/ManagedBy`. Deleting a peer does not delete its passphrase secret.
- The create permissions (`CreateClusterPeer`, `CreateStorageVirtualMachinePeer`, `TagResource`, Secrets Manager and KMS) are attached to the role only when both `fsxPeerAllowedCidrs` and `fsxPeerPassphraseKmsKeyArn` are set. Otherwise a create answers `configured: false` and the other screens are unaffected.
- SVM peer applications accepted: `SNAPMIRROR` and `FLEXCACHE` only. `FILE_COPY` and `LUN_COPY` are left out because ONTAP refused them for a peer in another cluster with error 9895996 ([Playbook note](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/blob/main/docs/ja/domains/data-protection/notes/console-snapmirror-and-snapshot-policies-use-unpublished-api-operations.md), in Japanese). The screen text says that the SVM peer also had to be created from the destination file system. That is the observation of 2026-11-22 (two file systems, created from both sides). A check on 2026-12-21 no longer supports "must be created from both sides": on one Tokyo file system (two SVMs of that file system, no cluster peer, `SINGLE_AZ_1` first generation), an SVM peer created from one side reached `PEERED` in 8 to 21 seconds (4 runs), and the other side's SVM peer appeared without acceptance after 114 s, 208 s and 5 min 39 s to 6 min 34 s (each once). Creating a SnapMirror relationship before it appeared was refused with `BadRequest`; after the peer was also created from the destination side, the relationship could be created about 41 s later. What still holds is that the relationship needs an SVM peer seen from the destination SVM; it appeared by itself within minutes, or can be created from the other side to avoid waiting. Not tested: the console pickers and "Replicate volume", pairs across file systems with a cluster peer, a restricted `AllowedSvmMode`, and the ONTAP version. For the portal, the create flow therefore has to wait for the other side's peer or create it from the other side before a relationship is created; the screen text still carries the 2026-11-22 wording and is not changed here ([Playbook note](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/blob/09f323031b37ada9237368f425eeb50a0a5b6bbd/docs/ja/domains/data-protection/notes/console-snapmirror-needs-the-svm-peer-on-the-destination-side.md), in Japanese).
- ONTAP error codes from `LifecycleTransitionReason` are shown in the list as returned.
- The UI sits below the existing ONTAP REST panel (`PeeringManager`). Create and delete controls appear only when `canManagePeers` from `usePortalRole` (group `peering-admin`) is true. The portal's Resource management section is visible to `storage-admin` only, so an account that is `peering-admin` alone cannot open this screen (for now it must also hold `storage-admin`; fixing the visibility is a separate PR, decided 2026-12-01). <!-- allow:not-a-claim: describes what this app permits, not a vendor limit -->

### Screen 5: Copy to and from buckets
| Item | Content |
|---|---|
| API | S3 `CopyObject` and `UploadPartCopy` (S3 API, not the FSx API) |
| Cognito group | `contributor` or higher, and not `external` (same as file writes; [Portal authorization model](portal-authorization-model.md)) |
| Scope | Apply the existing path boundary (`groupPathPrefixes`) to both source and destination (proposal). The existing rule holds that the `storage-admin` bypass requires not holding `external` |
| IAM | `s3:GetObject` and `s3:GetObjectTagging` on the source, `s3:PutObject` and `s3:PutObjectTagging` on the destination (there is no `s3:CopyObject` action; [portal CDK pitfalls](../agent/portal-cdk-quality-gates.md)). Resources are the target Access Point and bucket ARNs. Access Point ARNs get region and account filled in by `scopeS3ApArns` |
| Size | A single `CopyObject` over 5 GiB returns `InvalidRequest`; use `UploadPartCopy` (measured: "Server-side copy measurements" on the updates page, sourced from Playbook notes) |
| Not carried over | Owner, mode and modification time (same source). The UI states that permissions are not carried over (proposal) |
| CloudTrail | S3 data events `CopyObject` and `UploadPart` (only when data event logging is enabled). The caller is the role; the user is traced through the ledger |
| AD-joined SVM | Every Access Points data operation needs reachability to the AD domain controller ([AD-joined SVM prerequisites](ad-joined-svm-s3ap-prerequisites.md)) |

## Why roles are split per operation
| Split | Reason | Label |
|---|---|---|
| Read vs write | A read role holds no write permission, and ledger writes are granted separately, so a UI defect cannot turn into a state change | Proposal |
| Writes of screens 2, 3, 4 | Wrongly deleting a snapshot, opening a new data entry point through a clone, and peering with an external cluster lose different things | Proposal |
| **Cluster peer creation** | `CreateClusterPeer` is an entry point to an ONTAP outside AWS. If the same role could also delete snapshots, one compromise could open a data transfer path outward. With separate roles, compromising the snapshot role does not allow creating peers | Documented (API description) plus proposal |
| Existing `ResourceMgmtLambdaRole` | It already holds secrets, S3, DynamoDB and SVM deletion. FSx API writes are not added to it; they go to new Lambda functions | Proposal |

This follows the direction of the existing comments in `backend.ts` (narrow the grant; `platformDiscoveryFunction` keeps FSx reads in a separate function).

## Audit trail
| Operation | CloudTrail eventName | User record |
|---|---|---|
| Status reads | `DescribeSnapmirrorRelationships`, `DescribeSnapshots`, `DescribeClusterPeers`, `DescribeStorageVirtualMachinePeers` | Not written to the ledger (volume of reads). Screen 1 only, if needed (proposal) |
| Snapshots | `CreateSnapshot`, `DeleteSnapshot` | Ledger: `userId`, group, snapshot ID |
| Clones | `CreateVolume`, `CreateAndAttachS3AccessPoint`, `DetachAndDeleteS3AccessPoint`, `DeleteVolume`. On the S3 side `CreateAccessPoint`, `DeleteAccessPoint` | Ledger: `userId`, source volume ID, Access Point name, TTL |
| Peers | `CreateClusterPeer`, `UpdateClusterPeer`, `DeleteClusterPeer`, `CreateStorageVirtualMachinePeer`, `UpdateStorageVirtualMachinePeer`, `DeleteStorageVirtualMachinePeer` | Ledger: `userId`, `PeerAddresses`, `AllowedSvmMode` |
| Copy | `CopyObject`, `UploadPartCopy` (data events) | Ledger: `userId`, source and destination keys |

- That eventName equals the API name is a reading based on the documented statement that every FSx API call is recorded. Individual eventNames have not been checked against real events. The implementation PRs confirm them one by one.
- The ledger records `userId` and the Cognito `sub`, not the email address (proposal).
- For peer create, update and delete, consider a warning of the same type as `UnattributedContainmentActions`, raised when a call arrives without going through AppSync (proposal; [Portal authorization model](portal-authorization-model.md#what-happens-when-the-lambda-is-invoked-directly)).

## Failure modes and UI display
| # | Failure | Cause | UI display | Label |
|---|---|---|---|---|
| 1 | `AccessDeniedException` | The Lambda role lacks a permission, or a group setting is missing | "You do not have permission for this operation", with the operation name. No retry button. The CloudTrail request ID is shown for administrators | Proposal |
| 2 | Deleting a snapshot or volume the portal did not create is denied | The tag condition (`aws:ResourceTag/ManagedBy`) is not satisfied | Before executing, read the tags with `ListTagsForResource` and show "created outside the portal" and do not call the delete API | Proposal. `fsx:ListTagsForResource` is an FSx action (documented) |
| 3 | Creation is asynchronous and returns in `CREATING` | `CreateClusterPeer` returns while `CREATING` (documented). A clone appeared in the API about 2 seconds after the request and reached `CREATED` in about 57 seconds (measured, #1) | Show "creating" and poll every few seconds. For the timeout, take the measured 110 and 79 seconds for Access Points (#2) as a guide and add margin (value fixed in the implementation PR) | Documented, measured |
| 4 | The clone was created but attaching Access Points failed | `CreateAndAttachS3AccessPoint` was denied, or the Access Point name collides | Show "clone created, Access Points not attached" as two states, with retry-attach and delete-clone side by side | Proposal |
| 5 | A Cleanup rerun answers `not authorized` | `DetachAndDeleteS3AccessPoint` on an Access Point that is gone (measured) | Show "Access Points already deleted; delete the remaining volume by hand", with the volume ID | Measured |
| 6 | The peer does not establish | Awaiting approval on the other side, or an unreachable address. The `ClusterPeer` response has `Lifecycle` and `LifecycleTransitionReason.OntapError` (documented) | Show the ONTAP error code and message as returned, and note that approval on the other side is required | Documented, proposal |
| 7 | SnapMirror unhealthy or lagging | `Healthy` is `false`, `UnhealthyReason` is set, or `LagTimeInMinutes` exceeds a threshold | Show the reason and lag. The threshold is a setting (no number is fixed here). `UNINITIALIZED` shows "transfer has not started" (measured, #5) | Documented, measured |
| 8 | Copy returns `InvalidRequest` | A single `CopyObject` over 5 GiB | Switch to `UploadPartCopy` automatically. If it cannot switch, show that the size is over the limit | Measured (Playbook record) |
| 9 | The Lambda SDK is too old and rejects `CloneConfiguration` | The bundled botocore is old | Rejected at deploy time (a unit test pins the version). At run time show "SDK version", not a generic error | Measured |
| 10 | The list differs from the AWS side | Difference between the FSx API and ONTAP REST versions while both are shown | Show both fetch times and counts, and do not hide the difference | Proposal |

## What stays on ONTAP REST
These operations stay on ONTAP REST. The updates page lists them as the operations that still need the in-VPC Lambda function, and this design does not change that.

| Operation | Reason |
|---|---|
| Snapshot locking (Tamperproof), enabling locking, retention | Irreversible. How the FSx API treats locks is unmeasured. Keep the existing confirmation and impact statement ([Portal authorization model](portal-authorization-model.md)) |
| SnapMirror break, resync, pause, resume, abort transfer, immediate update | Screen 1 is read-only. Sending `State=SNAPMIRRORED` through `UpdateSnapmirrorRelationship` initialized a relationship (measured, #5), but other state transitions are unmeasured |
| Quotas, Qtrees, export policies, SMB shares, name mappings, QoS | Listed on the updates page as staying on ONTAP REST |
| ARP/AI, Vscan, FPolicy, FlexCache creation | Same |
| Cluster information, LIFs, protocols, DNS | Not part of the five screens in scope |
| Assigning a snapshot policy | `CreateSnapshotPolicy` exists in the FSx API, but update behavior for assigning it to a volume is unconfirmed (updates page, "Not yet checked") |

The in-VPC Lambda function and the `fsxadmin`-equivalent secret remain for these.

## cdk-nag and IAM validation impact
| Item | Content | Label |
|---|---|---|
| cdk-nag | New read statements (`Resource: "*"`) are reported as `AwsSolutions-IAM5`. CI compares against `security/cdk-nag-baseline.txt` and fails on a finding not recorded there. Add new findings, with reasons, in the same PR | [Portal CDK quality gates](../agent/portal-cdk-quality-gates.md), proposal |
| Wildcard cap | `backend-assertions.test.ts` caps the number of wildcard resources in CDK IAM roles (15). More read statements approach the cap; raise it only in a PR that states the reason for each wildcard | same, proposal |
| Reason comments | `resources: ["*"]` needs a `// Restrict to ... in production` style reason. For reads, write "empty resource type" | same |
| ARN construction | Add FSx ARN functions to `least-privilege-arns.ts` taking a `Deployment` argument. A function that reads `Aws.*` directly is tested against tokens, not literals (explanation at the top of that file) | Proposal |
| IAM Policy Validation | The workflow starts on changes under `solutions/amplify-portal/amplify/**`, but the templates it checks are `template.yaml` under `solutions/industry` and the YAML under `infrastructure/` (from reading `.github/workflows/iam-policy-validation.yml`). IAM generated by the portal CDK is not checked by that step | Observation |
| Response | The clone IAM lives in the `infrastructure/fsx-native-data-management/` templates, which are checked. The IAM for screens 2 and 4 is in CDK, so passing synthesized output to the same check is considered in a separate PR | Proposal |
| New group | Declare `peering-admin` in `groups` of `defineAuth` and pass the group-declaration drift check (decided, PR 0) | Decision + proposal |
| New Lambda functions | Python 3.13, ARM64, with explicit timeout and description. AppSync data sources go in the same stack as the API (cross-stack is a deploy failure) | [Portal CDK quality gates](../agent/portal-cdk-quality-gates.md) |
| Dispatch | Do not call `client.mutations.*` directly; go through `src/lib/dispatch.ts`, and regenerate `src/lib/dispatchActions.ts` when handler arguments change | `AGENTS.md` |
| UI strings | Add to `ja.ts` first, then the other seven languages. Technical terms such as SnapMirror, FlexClone and ARN are not translated. No hard-coded strings | [Portal i18n](../agent/portal-i18n.md) |

## PR breakdown and test plan
One PR per screen. The next PR does not start until the previous one is merged (proposal).

| PR | Content | Tests |
|---|---|---|
| 0 (preparation) | Declare the `peering-admin` group; The `fsxFileSystemId` setting with a shape check at synth, FSx functions in `least-privilege-arns.ts`, ledger fields, role skeleton | Unit tests for the ARN functions (literal expectations). Synth stops when unset. `make drift` |
| 1 | SnapMirror status (read). Dedicated Lambda function, dedicated role, `fsxReadQuery` | Handler unit test (the `file-system-id` filter is always set). **Confirm once that the version without the filter fails the test.** Update the cdk-nag baseline. On a real file system: run step 2 of the updates page and compare with the REST list and count |
| 2 | Snapshots (list, create, delete). Tag condition | Handler unit tests. Deleting an untagged snapshot stops before execution. Handling of locked snapshots. On a real file system: one create, one delete, one denied operation |
| 3 | Clones (calling Step Functions) | Synth test that the role holds only `StartExecution` and reads. A file system user outside the allow-list is rejected. On a real file system: the same procedure as measured #2, once from the portal screen |
| 4 | Peers (create, update, delete). Dedicated role | `PeerAddresses` outside the allow-list and `AllowedSvmMode=ALL` are rejected. Delete without `confirm: true` is rejected. Warning for calls that bypass AppSync. On a real file system: one peer to a second file system in the same account |
| 5 | Copy to and from buckets | The path boundary applies at both ends (disable the boundary code and confirm the test fails). Switch for objects over 5 GiB. `external` is rejected. On a real file system: a small file and a file over 5 GiB |

Common to every PR: `make test-quick`, `make lint`, `make drift`, and in `solutions/amplify-portal` `npm run build`, `npm test` and `npm run nag`. Runs on a real file system need separate approval, and their results are recorded with a "measured" label.

## Not yet confirmed
- Whether a SnapMirror relationship created in ONTAP appears in `DescribeSnapmirrorRelationships`, and whether it returns only relationships whose destination is on this cluster
- The behavior of deleting a locked snapshot through the FSx API
- Whether `fsx:ParentVolumeId` and `fsx:StorageVirtualMachineId` are evaluated for an ONTAP clone
- What permissions the caller's role and FSx each need on the `PassphraseSecretArn` secret of `CreateClusterPeer`
  - The implementation gives the caller's role `kms:GenerateDataKey`, `kms:Encrypt`, `kms:Decrypt` and `kms:DescribeKey` on the configured key only, limited with `kms:ViaService` to Secrets Manager. Whether these four are what `CreateSecret` needs has not been tried on a real account (an assumption based on the Secrets Manager key policy example).
  - For FSx, the Playbook measurement through the console passed with a key policy that allows `fsx.amazonaws.com` `kms:Decrypt` and `kms:DescribeKey`, and a secret resource policy that allows `fsx.amazonaws.com` `secretsmanager:GetSecretValue` and `DescribeSecret`. The portal creates neither (its role has no `PutResourcePolicy`, and the key policy belongs to the key's owner). Whether a secret the portal creates needs that setup is unconfirmed. **Decision (2026-12-01, project owner): if a live run returns `PassphraseSecretArn is not accessible`, the portal's role gets `secretsmanager:PutResourcePolicy` limited to secrets starting with `fsx-peer-passphrase/`, and the portal attaches a resource policy that lets FSx read the secret it created.** The key's owner prepares the key policy.
- Whether the `aws:RequestTag` condition of `fsx:TagResource` is evaluated for the `Tags` of `CreateClusterPeer` and `CreateStorageVirtualMachinePeer`, and for tags on secret creation (same assumption as the snapshot design; not measured for peers)
- Whether `DescribeClusterPeers` and `DescribeStorageVirtualMachinePeers` return `Tags` (the portal reads them with `ListTagsForResource`)
- The CloudTrail eventName of each API, and whether an equivalent of `ClientRequestToken` exists
- Duration on large volumes, second and third generation, and Multi-AZ (same as the updates page)

## Related documents
- [FSx for ONTAP 2026-11 updates](fsx-ontap-2026-11-updates.md)
- [Portal authorization model](portal-authorization-model.md)
- [Portal authorization design](portal-authorization-design.md)
- [Admin capability map](../../solutions/amplify-portal/docs/admin-capability-map.en.md)
- [Portal CDK quality gates](../agent/portal-cdk-quality-gates.md)
- [Portal i18n](../agent/portal-i18n.md)
