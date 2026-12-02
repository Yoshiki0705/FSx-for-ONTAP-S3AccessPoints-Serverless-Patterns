/**
 * The ARNs that replace a bare `*` in this backend's IAM policies.
 *
 * Every one of these existed as a comment first -- `resources: ["*"], // Restrict to
 * specific secret ARN in production` -- which is a TODO that reads as a decision. cdk-nag
 * reported each as `AwsSolutions-IAM5[Resource::*]`, and `security/cdk-nag-baseline.txt`
 * recorded them, so the gate could not tell a narrowing from a regression.
 *
 * Its own module for the reason `validate-authorization-config.ts` gives: reading
 * `backend.ts` for the presence of an ARN would confirm the code exists without
 * establishing its shape, and the shape is the whole of what these are.
 *
 * The deployment's partition, region and account arrive as an argument rather than being
 * read from `Aws.*` here, matching `scopeS3ApArns`. CDK pseudo-parameters resolve per stack
 * at deploy time but never to a literal, so a function that reached for them directly could
 * only be tested against `{"Ref": "AWS::Region"}` -- which is the same string for all three.
 *
 * What stays `*`, verified against the service authorization reference on 2026-08-28
 * rather than assumed:
 *
 *   `fsx:DescribeFileSystems`, `fsx:DescribeStorageVirtualMachines` and
 *   `fsx:DescribeS3AccessPointAttachments` define no resource type at all -- they answer
 *   for the account and Region of the endpoint.
 *
 *   `comprehend:DetectSentiment` and `DetectKeyPhrases` define none; `DetectEntities`
 *   defines only an optional custom `entity-recognizer-endpoint`, which this portal does
 *   not use.
 *
 *   `textract:DetectDocumentText` and `AnalyzeDocument` define only `adapter` and
 *   `adapterversion`, neither of which this portal creates.
 *
 *   `rekognition:DetectLabels` operates on bytes or an S3 reference, and AWS's own
 *   identity-based policy example grants it on `"*"`.
 *
 *   `s3:ListAllMyBuckets` is an account-level operation.
 */

import { isIP } from "node:net";

/** The deployment an ARN is built for. Pass the CDK pseudo-parameters. */
export interface Deployment {
  partition: string;
  region: string;
  account: string;
}

const glueArnPrefix = (deployment: Deployment): string =>
  `arn:${deployment.partition}:glue:${deployment.region}:${deployment.account}`;

/**
 * The ARN of the secret holding the ONTAP credentials.
 *
 * Secrets Manager appends six random characters to the name it stores, so a policy written
 * against the configured name has to end in a wildcard to match. That wildcard covers one
 * secret's versions, not other secrets: `ontap/admin-*` does not match `ontap/admin2`,
 * because the suffix separator is part of the literal.
 *
 * An operator who configured a full ARN gets it back unchanged -- they have already been
 * exact, and appending to an ARN would make it match nothing.
 *
 * Unset -- which is what `portal-config.example.ts` ships -- grants every secret in this
 * account and Region rather than interpolating to `secret:-*`. That ARN names a secret whose
 * name begins with a hyphen, so it matches nothing, and the ONTAP calls would fail as though
 * the role were wrong when the truth is that the deployment has no secret configured. The
 * same reasoning as the Object Lock bucket below: a policy naming none refuses every call.
 *
 * @param secretName The configured `ontapSecretName`, a name or a full ARN.
 * @param deployment The deployment's partition, region and account.
 */
export function ontapSecretArn(secretName: string, deployment: Deployment): string {
  if (secretName.startsWith("arn:")) return secretName;
  const { partition, region, account } = deployment;
  const prefix = `arn:${partition}:secretsmanager:${region}:${account}:secret:`;
  const name = secretName.trim();
  return name ? `${prefix}${name}-*` : `${prefix}*`;
}

/**
 * Whether a configured file system ID has the shape the FSx API accepts.
 *
 * Returns the reason when it does not, and `undefined` when it does or when it is unset.
 * Whether an unset ID is acceptable is the caller's decision: the read function degrades to
 * `configured: false`, and the write function in `backend.ts` stops synth.
 *
 * @param fileSystemId The configured `fsxFileSystemId`.
 */
export function fsxFileSystemIdProblem(fileSystemId: string): string | undefined {
  const id = fileSystemId.trim();
  if (!id) return undefined;
  return /^fs-[0-9a-f]{8,}$/.test(id)
    ? undefined
    : `fsxFileSystemId "${id}" is not a file system ID (fs- followed by 8 or more hex digits)`;
}
/** The configuration of the S3 Access Points clone screen (screen 3). All three may be empty. */
export interface FsxCloneConfig {
  stateMachineArn: string;
  fileSystemUser: string;
  accessPointPrefix: string;
}
const STATE_MACHINE_ARN = /^arn:aws[a-z-]*:states:[a-z0-9-]+:\d{12}:stateMachine:[A-Za-z0-9_-]+$/;
/**
 * Whether the clone screen's configuration has a shape the template and the handler accept.
 *
 * An unset state machine ARN is not a problem: the screen then reports "not configured" and
 * the function's role gets no `states:` permission. Once the ARN is set, the file system user
 * is required and must not be root, so an access point cannot be created as the superuser by
 * a configuration oversight. The prefix must match the template's `AccessPointNamePrefix`
 * pattern, and the template's IAM for access point actions is scoped to it.
 *
 * @param config The configured `fsxClone*` values (empty string when unset).
 * @returns The reason, or `undefined` when the configuration is acceptable.
 */
export function fsxCloneConfigProblem(config: FsxCloneConfig): string | undefined {
  const arn = config.stateMachineArn.trim();
  const user = config.fileSystemUser.trim();
  const prefix = config.accessPointPrefix.trim();
  if (!/^[a-z0-9][a-z0-9-]{1,20}$/.test(prefix)) {
    return `fsxCloneAccessPointPrefix "${prefix}" must match ^[a-z0-9][a-z0-9-]{1,20}$ (the template's AccessPointNamePrefix)`;
  }
  if (!arn) return undefined;
  if (!STATE_MACHINE_ARN.test(arn)) {
    return `fsxCloneProvisionStateMachineArn "${arn}" is not a Step Functions state machine ARN`;
  }
  if (!user) {
    return "fsxCloneFileSystemUser is required when fsxCloneProvisionStateMachineArn is set: name the one non-root UNIX user every access point acts as";
  }
  if (user.toLowerCase() === "root") {
    return 'fsxCloneFileSystemUser must not be "root": an access point would read and write as the superuser';
  }
  return undefined;
}
/**
 * The executions of one state machine, for `states:DescribeExecution`.
 *
 * An execution ARN is the state machine ARN with `stateMachine` replaced by `execution`
 * and the execution name appended, so the pattern is derived rather than configured twice.
 * The wildcard is the execution name, which the caller of `startClone` chooses within the
 * function; the state machine name before it is fixed.
 *
 * @param stateMachineArn A validated state machine ARN.
 */
export function stateMachineExecutionArns(stateMachineArn: string): string[] {
  return [`${stateMachineArn.replace(":stateMachine:", ":execution:")}:*`];
}
const fsxArnPrefix = (deployment: Deployment): string =>
  `arn:${deployment.partition}:fsx:${deployment.region}:${deployment.account}`;
/**
 * The FSx ARNs an operation on one file system's resources names.
 *
 * Shapes are from the Service Authorization Reference for Amazon FSx. Two things the shapes
 * make easy to get wrong, and the tests pin: the file system ID sits in the `volume`,
 * `storage-virtual-machine`, `snapmirror-relationship`, `cluster-peer` and `svm-peer`
 * ARNs but NOT in the `snapshot` ARN, which carries the volume ID instead; and the
 * `Describe*` actions define no resource type, so they stay `*` and are not produced here.
 *
 * @param fileSystemId The configured, validated `fsxFileSystemId`.
 * @param deployment The deployment's partition, region and account.
 */
export function fsxFileSystemArn(fileSystemId: string, deployment: Deployment): string {
  return `${fsxArnPrefix(deployment)}:file-system/${fileSystemId}`;
}
/** Every volume of the file system. */
export function fsxVolumeArns(fileSystemId: string, deployment: Deployment): string[] {
  return [`${fsxArnPrefix(deployment)}:volume/${fileSystemId}/*`];
}
/**
 * The snapshots of one volume. Not scoped by file system: the ARN has no place for it, so a
 * grant over every volume's snapshots needs a tag condition to stay inside the file system.
 */
export function fsxSnapshotArns(volumeId: string, deployment: Deployment): string[] {
  return [`${fsxArnPrefix(deployment)}:snapshot/${volumeId}/*`];
}
/** Every SVM of the file system. */
export function fsxStorageVirtualMachineArns(
  fileSystemId: string,
  deployment: Deployment
): string[] {
  return [`${fsxArnPrefix(deployment)}:storage-virtual-machine/${fileSystemId}/*`];
}
/** SnapMirror relationships whose destination volume is on the file system. */
export function fsxSnapmirrorRelationshipArns(
  fileSystemId: string,
  deployment: Deployment
): string[] {
  return [`${fsxArnPrefix(deployment)}:snapmirror-relationship/${fileSystemId}/*/*`];
}
/** Cluster peers of the file system. */
export function fsxClusterPeerArns(fileSystemId: string, deployment: Deployment): string[] {
  return [`${fsxArnPrefix(deployment)}:cluster-peer/${fileSystemId}/*`];
}
/** SVM peers of the file system (the ARN carries the local SVM and the peer ID). */
export function fsxSvmPeerArns(fileSystemId: string, deployment: Deployment): string[] {
  return [`${fsxArnPrefix(deployment)}:svm-peer/${fileSystemId}/*/*`];
}
/** Cluster peers and SVM peers of the file system, with the file system's own ARN. */
export function fsxPeerArns(fileSystemId: string, deployment: Deployment): string[] {
  return [
    fsxFileSystemArn(fileSystemId, deployment),
    ...fsxClusterPeerArns(fileSystemId, deployment),
    ...fsxSvmPeerArns(fileSystemId, deployment),
  ];
}
/** The prefix every passphrase secret the portal creates starts with. Mirrored in `functions/fsx-peer-write`. */
export const FSX_PEER_SECRET_PREFIX = "fsx-peer-passphrase/";
/**
 * The passphrase secrets the portal may create and delete: the fixed name prefix and nothing else.
 *
 * Secrets Manager appends six characters to the name, but the portal's names end in a
 * random part of their own, so the wildcard after the prefix covers both.
 */
export function fsxPeerPassphraseSecretArns(deployment: Deployment): string[] {
  const { partition, region, account } = deployment;
  return [`arn:${partition}:secretsmanager:${region}:${account}:secret:${FSX_PEER_SECRET_PREFIX}*`];
}
/** The configuration of the peering screen (screen 4). Both may be empty. */
export interface FsxPeerConfig {
  allowedCidrs: string[];
  passphraseKmsKeyArn: string;
}
const KMS_KEY_ARN =
  /^arn:aws[a-z-]*:kms:[a-z0-9-]+:\d{12}:key\/([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}|mrk-[0-9a-f]{32})$/;
/**
 * Whether the peering screen's configuration has a shape the handler accepts.
 *
 * Unset is not a problem: with an empty allow list or no key the screen reports "not
 * configured", the function refuses every create, and the role gets no create permission, so
 * the other FSx screens keep working. What is refused is a value that would widen the
 * allow list or point at the wrong kind of key: a `/0` network, a CIDR that does not parse,
 * or a key given as an alias or an ID (an IAM `Resource` cannot name an alias).
 *
 * @param config The configured `fsxPeer*` values.
 * @returns The reason, or `undefined` when the configuration is acceptable.
 */
export function fsxPeerConfigProblem(config: FsxPeerConfig): string | undefined {
  for (const raw of config.allowedCidrs) {
    const cidr = raw.trim();
    const [address, length, ...rest] = cidr.split("/");
    const family = isIP(address ?? "");
    const max = family === 4 ? 32 : 128;
    const bits = Number(length);
    if (
      family === 0 ||
      rest.length > 0 ||
      !/^\d{1,3}$/.test(length ?? "") ||
      bits > max ||
      (address ?? "").includes("%")
    ) {
      return `fsxPeerAllowedCidrs entry "${cidr}" is not a CIDR such as 198.51.100.0/24`;
    }
    if (bits === 0) {
      return `fsxPeerAllowedCidrs entry "${cidr}" allows every address; name the peer cluster's intercluster LIF range`;
    }
  }
  const key = config.passphraseKmsKeyArn.trim();
  if (key && !KMS_KEY_ARN.test(key)) {
    return `fsxPeerPassphraseKmsKeyArn "${key}" is not a KMS key ARN (arn:aws:kms:<region>:<account>:key/<id>); an alias cannot be used`;
  }
  return undefined;
}
/**
 * The Athena workgroup this deployment queries through.
 *
 * No wildcard: the workgroup is fixed at deploy time, and the handlers read it from their
 * environment rather than from the request.
 *
 * @param workGroup The configured workgroup name.
 * @param deployment The deployment's partition, region and account.
 */
export function athenaWorkGroupArn(workGroup: string, deployment: Deployment): string {
  const { partition, region, account } = deployment;
  return `arn:${partition}:athena:${region}:${account}:workgroup/${workGroup}`;
}

/**
 * The Glue catalog, database and table ARNs a read of one known table needs.
 *
 * Three ARNs rather than one: Glue authorizes a table read against the table, the database
 * holding it and the account's catalog, and omitting any of the three fails the call.
 *
 * For a caller that reads one table fixed at deploy time -- the audit log reads
 * `ATHENA_DATABASE`.`ATHENA_TABLE` from its environment and takes neither from the request
 * -- pass the table and the grant names it exactly. Omit it and the tables within that one
 * database become a wildcard.
 *
 * @param database The configured Glue/Athena database name.
 * @param deployment The deployment's partition, region and account.
 * @param table The table, when one deployment reads exactly one.
 */
export function glueReadArns(
  database: string,
  deployment: Deployment,
  table?: string
): string[] {
  const prefix = glueArnPrefix(deployment);
  return [
    `${prefix}:catalog`,
    `${prefix}:database/${database}`,
    `${prefix}:table/${database}/${table ?? "*"}`,
  ];
}

/**
 * The catalog, and every database and table in it, for this account and Region.
 *
 * The catalog browser and the ad-hoc query function take the database from the request --
 * `event.get("database")` -- because the point of both is to browse what the account holds.
 * Naming one database here would leave the UI listing databases it then cannot open, so the
 * database and table entries stay wildcards.
 *
 * Still narrower than the `*` this replaces: it is bound to one account and Region, and it
 * grants nothing on the Glue resources that are not catalog contents -- crawlers, jobs,
 * triggers, connections, dev endpoints, ML transforms, schema registries. Those share the
 * `glue:` namespace, and `*` covered all of them.
 *
 * @param deployment The deployment's partition, region and account.
 */
export function glueAnyDatabaseArns(deployment: Deployment): string[] {
  const prefix = glueArnPrefix(deployment);
  return [`${prefix}:catalog`, `${prefix}:database/*`, `${prefix}:table/*/*`];
}

/**
 * A DynamoDB table this deployment was pointed at, by name.
 *
 * For tables the portal does not create. A CDK-managed table exposes `table.tableArn`, which
 * is exact and needs none of this; these are the ones an operator names in the configuration,
 * so the ARN has to be built and may be unbuildable.
 *
 * Returns `undefined` when unset, which the caller renders as `*`. Interpolating an empty
 * name would give `table/`, which addresses no table, so every call would be denied for a
 * reason that reads as a broken grant rather than as missing configuration.
 *
 * @param tableName The configured table name, or an empty string.
 * @param deployment The deployment's partition, region and account.
 */
export function dynamoTableArn(
  tableName: string,
  deployment: Deployment
): string | undefined {
  const name = tableName.trim();
  if (!name) return undefined;
  const { partition, region, account } = deployment;
  return `arn:${partition}:dynamodb:${region}:${account}:table/${name}`;
}

/**
 * The bucket behind an `s3://bucket/prefix` location, and the objects under it.
 *
 * Athena is configured with an output location as a URI rather than a bucket name, and the
 * role running the query needs to write there. Parsing it here keeps the policy and the
 * handler's `ATHENA_OUTPUT_LOCATION` derived from the same configured value.
 *
 * Returns `undefined` for anything that is not an `s3://` URI naming a bucket -- unset, or a
 * value the operator mistyped -- rather than guessing. The caller renders that as `*`.
 *
 * The prefix in the URI is deliberately not carried into the ARN: Athena writes its results
 * under a per-query subdirectory of that prefix, and a grant fixed to the prefix itself would
 * refuse them.
 *
 * @param uri The configured `s3://` location.
 * @param deployment The deployment's partition, region and account.
 */
export function s3UriBucketArns(
  uri: string,
  deployment: Deployment
): string[] | undefined {
  const trimmed = uri.trim();
  if (!trimmed.startsWith("s3://")) return undefined;
  const bucket = trimmed.slice("s3://".length).split("/")[0];
  if (!bucket) return undefined;
  return bucketAndObjects(`arn:${deployment.partition}:s3:::${bucket}`);
}

/**
 * A bucket and the objects in it.
 *
 * Both entries are required and neither substitutes for the other: a bucket-level action is
 * denied by an ARN carrying `/*`, and an object-level action is denied by one without it.
 *
 * The object entry is a wildcard because object keys cannot be enumerated in advance. That
 * is the wildcard cdk-nag reports as `Resource::<bucket>/*`, and it is the one that cannot
 * be removed.
 *
 * @param bucketArn The bucket's ARN.
 */
export function bucketAndObjects(bucketArn: string): string[] {
  return [bucketArn, `${bucketArn}/*`];
}

/** One bucket the file portal may copy to and from (screen 5). */
export interface BucketCopyTarget {
  bucket: string;
  /** Key prefix the copy is confined to. Empty or absent: the whole bucket. */
  prefix?: string;
  label: string;
}

/** Most targets the function's policy lists. Each adds object and bucket ARNs to one policy. */
export const MAX_BUCKET_COPY_TARGETS = 10;

const BUCKET_NAME = /^[a-z0-9][a-z0-9.-]{1,61}[a-z0-9]$/;

/** A configured prefix as the function uses it: no leading slash, one trailing slash, or empty. */
export function normalizeBucketCopyPrefix(prefix: string | undefined): string {
  const cleaned = (prefix ?? "").trim().replace(/^\/+/, "");
  return cleaned === "" ? "" : `${cleaned.replace(/\/+$/, "")}/`;
}

/**
 * Whether the configured copy targets have a shape the policy and the handler accept.
 *
 * Refused here rather than discovered at deploy: a `*` or `?` in a prefix would be read by IAM
 * as a wildcard and widen the grant, and a `..` segment or an empty segment names no object the
 * handler would accept.
 *
 * @param targets The configured `bucketCopyTargets`.
 * @returns The reason, or `undefined` when the list is acceptable (an empty list is).
 */
export function bucketCopyTargetsProblem(targets: BucketCopyTarget[]): string | undefined {
  if (targets.length > MAX_BUCKET_COPY_TARGETS) {
    return `bucketCopyTargets has ${targets.length} entries; at most ${MAX_BUCKET_COPY_TARGETS} are allowed`;
  }
  const seen = new Set<string>();
  for (const [index, target] of targets.entries()) {
    const where = `bucketCopyTargets[${index}]`;
    if (!BUCKET_NAME.test(target.bucket ?? "")) {
      return `${where}.bucket "${target.bucket}" is not a bucket name (3-63 lowercase letters, digits, dots, hyphens)`;
    }
    if (!(target.label ?? "").trim() || target.label.length > 40) {
      return `${where}.label must be 1-40 characters`;
    }
    const prefix = normalizeBucketCopyPrefix(target.prefix);
    if (/[*?]/.test(prefix) || prefix.includes("//") || prefix.split("/").includes("..") || prefix.length > 512) {
      return `${where}.prefix "${target.prefix}" must not contain * or ?, an empty segment or "..", and is at most 512 characters`;
    }
    const identity = `${target.bucket}/${prefix}`;
    if (seen.has(identity)) return `${where} repeats ${identity}`;
    seen.add(identity);
  }
  return undefined;
}

/** What the copy function's role may touch in one configured bucket. */
export interface BucketCopyGrant {
  bucketArn: string;
  /** Objects: `bucketAndObjects`' object entry for a whole bucket, `<bucket>/<prefix>*` otherwise. */
  objectArn: string;
  /** `<prefix>*` for the `s3:prefix` condition, or `undefined` for a whole bucket. */
  listPrefix?: string;
}

/**
 * The ARNs the bucket side of the copy function needs, one grant per configured target.
 *
 * A target without a prefix covers `bucketAndObjects`. A target with one gets the bucket ARN
 * (for the existence check) and only the objects under the prefix, so the role cannot read or
 * write the rest of the bucket. One grant per target, so a whole-bucket target does not widen
 * the condition of another bucket's prefixed target.
 *
 * @param targets The configured, already validated, `bucketCopyTargets`.
 * @param partition The deployment's partition.
 */
export function bucketCopyGrants(targets: BucketCopyTarget[], partition: string): BucketCopyGrant[] {
  return targets.map((target) => {
    const bucketArn = `arn:${partition}:s3:::${target.bucket}`;
    const prefix = normalizeBucketCopyPrefix(target.prefix);
    return prefix === ""
      ? { bucketArn, objectArn: bucketAndObjects(bucketArn)[1] }
      : { bucketArn, objectArn: `${bucketArn}/${prefix}*`, listPrefix: `${prefix}*` };
  });
}
