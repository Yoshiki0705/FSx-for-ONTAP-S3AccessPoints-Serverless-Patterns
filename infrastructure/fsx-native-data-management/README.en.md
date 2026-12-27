# fsx-native-data-management — clone and protection baseline with the FSx API only
🌐 **Language / 言語**: [日本語](README.md) | English

Two templates that use the Amazon FSx API and CloudFormation resources published on 2026-11-23 for snapshots, clones and SnapMirror. They need no ONTAP credentials and no VPC. Background and measurements are in [the 2026-11 updates note](../../docs/en/fsx-ontap-2026-11-updates.md).

| Template | Creates |
|---|---|
| `clone-with-s3ap.yaml` | A clone of a parent volume or snapshot, an S3 Access Point, deletion after a TTL |
| `protection-baseline.yaml` | A snapshot policy, a SnapMirror policy and optionally a SnapMirror relationship |

## Prerequisites
- AWS CLI v2 2.42.2 or later (`aws --version`)
- An FSx for ONTAP file system and the volume to clone (a clone is created in its parent's SVM)
- SAM CLI (`clone-with-s3ap.yaml` contains one Lambda function)

## clone-with-s3ap.yaml
```bash
sam build -t clone-with-s3ap.yaml
sam deploy --guided --capabilities CAPABILITY_IAM \
  --parameter-overrides FileSystemId=fs-0123456789abcdef0
```
Input to Provision (`<stack>-provision`):
```json
{
  "parentVolumeId": "fsvol-0123456789abcdef0",
  "svmId": "svm-0123456789abcdef0",
  "cloneName": "devclone_a",
  "accessPointName": "devclone-a",
  "fileSystemIdentity": { "Type": "UNIX", "UnixUser": { "Name": "root" } },
  "ttlSeconds": 3600
}
```
Add `snapshotId` to clone from that snapshot. Pass the `alias` in the output as the S3 `--bucket`. `accessPointName` must start with `AccessPointNamePrefix` (default `devclone-`).
- Cloning an NTFS volume needs a Windows user in `fileSystemIdentity`.
- Without `ttlSeconds`, `DefaultTtlSeconds` applies. Provision ends after starting a Cleanup execution; to cancel the TTL, `stop-execution` that execution.
- Cleanup can delete only volumes that carry the `ManagedByStack` tag. After the access point is removed it ends once `DeleteVolume` is accepted and does not wait for the volume to finish deleting.
- Only the clone-creating Lambda is needed because the Step Functions FSx model does not accept `CloneConfiguration` (2026-11-29). When it does, replace that state with an SDK integration.

### Calling it from the file portal
Below the snapshot screen, the file portal (`solutions/amplify-portal`) has a "Clones with S3 Access Points" section that calls this Provision state machine. The portal holds no clone IAM; its function has only `states:StartExecution` on this one state machine and read access to its executions. Set these in `portal-config.ts`:

| Setting | Value |
|---|---|
| `fsxCloneProvisionStateMachineArn` | The stack output `ProvisionStateMachineArn`. When unset, the screen says it is not configured and the role gets no `states:` permission |
| `fsxCloneFileSystemUser` | The one UNIX user name the access points act as. **Use a non-root user.** Synth stops when it is empty or root |
| `fsxCloneAccessPointPrefix` | The same value as this stack's `AccessPointNamePrefix` (default `devclone-`) |

Only volumes of the file system in `fsxFileSystemId` are accepted as parents, and the SVM is taken from the parent. The user cannot choose the file system user or the SVM. The retention is 1 to 720 hours; after it, Cleanup deletes the clone and its access points.

## protection-baseline.yaml
```bash
aws cloudformation deploy --template-file protection-baseline.yaml --stack-name fsx-protection \
  --parameter-overrides FileSystemId=fs-0123456789abcdef0
```
- Only the policies are created. Assigning them to volumes is separate.
- `RetentionPeriod` is not set. Setting it locks snapshots and the period cannot be shortened.
- To create a SnapMirror relationship, set `FileSystemId` to the destination file system and pass `SourceVolumePath` (`svm:volume`) and the `DestinationVolumeId` of an existing DP volume. Creation and deletion were checked within one file system (Tokyo, once). The relationship is created `UNINITIALIZED`; initialize it with `UpdateSnapmirrorRelationship` and `State=SNAPMIRRORED`. On a volume holding 512 MiB, `BytesTransferred` in `TransferState` stayed 0 after initialization even though the data had reached the destination (one observation); judge completion by `State` and `LagTimeInMinutes`.
- cfn-lint 1.56 does not know the new resource types, so the three resources carry `ignore_checks: [E3006]`.

## Cleanup
Clones made by Provision are deleted by the TTL. Delete the stacks with `aws cloudformation delete-stack`. The parent volume is never touched.
