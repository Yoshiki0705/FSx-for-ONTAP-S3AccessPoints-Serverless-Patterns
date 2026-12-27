/**
 * FSx for ONTAP File Portal — Configuration Example
 *
 * SETUP:
 *   1. Copy this file:  cp portal-config.example.ts portal-config.ts
 *   2. Edit portal-config.ts with your environment values
 *   3. Edit src/portal-settings.ts for frontend settings (Upload tab, region, accountId)
 *   4. Deploy: make sandbox (or npx ampx sandbox)
 *
 * ALTERNATIVE: Set environment variables instead of editing the file:
 *   export AMPLIFY_PORTAL_REGION=ap-northeast-1
 *   export AMPLIFY_PORTAL_S3AP_ALIAS=my-s3-access-point01-abc123-s3alias
 *   export AMPLIFY_PORTAL_SFN_ARN=arn:aws:states:ap-northeast-1:123456789012:stateMachine:my-workflow
 *
 * Override order: environment variable > the literal in this file > off.
 *
 * The environment layer is part of this file rather than something the deployment
 * provides, which is why it is written out below for every value that has a variable.
 * It was absent until 2026-09-07: every variable named in this header, in the setup
 * guide and in the error messages `backend.ts` raises was read only by the copy of this
 * config that had never been distributed. So `AMPLIFY_PORTAL_DDB_GW_ENDPOINT_EXISTS=1`,
 * which the guide tells you to set when standing up a second sandbox in a shared VPC,
 * was ignored -- and the deployment it was meant to prevent is one that creates
 * everything else before failing on a route table that already holds the route.
 *
 * If you add a value here, give it a variable too. A configuration that can only be
 * changed by editing a file cannot be set by CI, and the instructions that say
 * otherwise are in three places.
 *
 * UPLOAD TAB (Storage Browser):
 *   The Upload tab uses Storage Browser for S3, which requires frontend-side config
 *   in src/portal-settings.ts. Set region, accountId, and s3ApAlias there.
 *   The Upload tab uses Cognito Identity Pool credentials (auto-provisioned by sandbox).
 */

export interface PortalConfig {
  region: string;
  s3ApAlias: string;
  stateMachineArn: string;
  /**
   * Optional. One state machine per processing pattern, keyed by the pattern name
   * (`UC10_CONSTRUCTION_BIM`, `OPS1_CAPACITY_RIGHTSIZING`). A pattern that is not listed
   * starts `stateMachineArn`. Each entry becomes an AppSync environment variable
   * (`SFN_ARN_UC10`); AppSync allows 50 per API.
   * Find the ARNs with `aws stepfunctions list-state-machines` after deploying the
   * patterns: the stack names differ between deployments, so they are not derived.
   */
  stateMachineArns?: Partial<Record<string, string>>;
  stateMachineResourceScope: string;
  s3ApResourceArns: string[];
  groupApMapping: Record<string, string>;

  // Path prefixes per Cognito group. Omit to derive them from `groupApMapping`
  // (each group gets `<group>/` and `shared/`), which is what happened before this
  // became configurable. See `portal-config.ts` for why it stayed optional.
  groupPathPrefixes?: Record<string, string[]>;

  // How accounts come into existence, and what signing in requires.
  signIn: {
    selfSignUpEnabled: boolean;
    mfa: "OFF" | "OPTIONAL" | "REQUIRED";
  };

  // Emit role-based AppSync rules instead of `allow.authenticated()`.
  // While false, any signed-in user can write and delete.
  enforceRoles: boolean;

  // Optional sample instrumentation: emit the application half of the
  // audit-correlation signal from the presigned-url function. Off by default;
  // omit or leave false unless you are correlating portal activity with FSx for
  // ONTAP audit logs in the Observability sibling project.
  enableS3apAppSignal?: boolean;

  // What a caller holding the `external` scope may do, regardless of role.
  externalDefaults: {
    aiEnabled: boolean;
    shareLinksByRole: Record<string, boolean>;
  };

  // GenU-style tools (Tools section). Optional: when omitted, the AMPLIFY_PORTAL_* variables
  // below decide, and image generation stays off.
  tools?: {
    webExtract?: boolean;
    imageGeneration?: { enabled: boolean; region?: string; modelId?: string };
    codeExecution?: boolean;
    minutes?: boolean;
    videoAnalysis?: { enabled: boolean; maxMegabytes?: number };
    videoGeneration?: { enabled: boolean; outputBucket?: string; region?: string };
  };
  bedrockKbId: string;

  // Bedrock Guardrails (PII detection/masking + content filtering)
  bedrockGuardrailId: string;
  bedrockGuardrailVersion: string;

  // VPC configuration (required for ONTAP REST API access)
  vpcId: string;
  vpcSubnetIds: string[];
  vpcSecurityGroupIds: string[];
  // Availability zones of `vpcSubnetIds`. Omit to assume `<region>a` and `<region>c`,
  // which is the layout FSx for ONTAP creates in most regions but not a rule.
  vpcAvailabilityZones?: string[];
  // Required whenever vpcId is set. See the assignment below for why.
  vpcRouteTableIds: string[];
  // True when another stack already routes DynamoDB in those route tables. A
  // route table holds one route per prefix list, so only one stack per VPC may
  // create the gateway endpoint; the rest reuse the route it installed.
  dynamoDbGatewayEndpointExists: boolean;
  // Data platforms that are not FSx for ONTAP. FSx file systems are discovered
  // from the control plane and never listed here. See the assignment below.
  declaredDataPlatforms: Array<{
    platform: string;
    systemId: string;
    name?: string;
    resourceType?: string;
    managementAddress?: string;
    secretName?: string;
  }>;
  // Regions and accounts to enumerate for FSx for ONTAP file systems. Empty means
  // this region and this account only. See the assignments below.
  discoveryRegions: string[];
  discoveryAccounts: string[];
  discoveryRoleName: string;
  // Escape hatch: deploy into a VPC with no block expiry, on purpose.
  allowNoBlockExpiry: boolean;

  // Bucket backing the S3 Object Lock panel. Empty disables that panel.
  s3ObjectLockBucket: string;

  // Containment block expiry. All three are read by backend.ts and passed to the
  // ARP function; leaving one out puts the string "undefined" in its environment
  // and the function then fails on import. tests/infrastructure guards this.
  defaultBlockTtlHours: number;
  maxBlockTtlHours: number;
  blockSweepIntervalMinutes: number;
  // Notified when the containment sweep fails or stops running. Empty = nobody.
  alarmEmail: string;

  // ONTAP connection
  ontapMgmtIp: string;
  ontapSecretName: string;
  ontapSvmName: string;
  // The file system the FSx API screens operate on (fs-...). Required: the snapshot write
  // function is scoped to it, and synth stops when it is empty. Its shape is checked at synth.
  fsxFileSystemId: string;
  // S3 Access Points clone screen (screen 3). The portal starts the Provision state machine of
  // infrastructure/fsx-native-data-management/clone-with-s3ap.yaml and holds no clone IAM itself.
  // Empty state machine ARN: the screen says "not configured" and the role gets no states permission.
  fsxCloneProvisionStateMachineArn: string;
  // The one non-root UNIX user every clone's access point acts as. Required (and never "root")
  // once the state machine ARN is set; checked at synth.
  fsxCloneFileSystemUser: string;
  // Must equal the template's AccessPointNamePrefix (default "devclone-").
  fsxCloneAccessPointPrefix: string;
  // Cluster peer and SVM peer screen (screen 4). A peer connects the file system to an ONTAP
  // cluster outside this AWS account, so creating one needs both values below. Either empty:
  // the screen lists peers and deletes portal-created ones, every create is refused, and the
  // write role gets no create permission. Other screens are not affected.
  // CIDRs the peer cluster's intercluster LIF addresses must lie in. Empty list refuses every
  // create. A /0 is refused at synth.
  fsxPeerAllowedCidrs: string[];
  // Customer managed KMS key (key ARN, not an alias) that encrypts the passphrase secrets the
  // portal creates. FSx refused a secret under the AWS managed key (measured 2026-11-22).
  fsxPeerPassphraseKmsKeyArn: string;
  // Copy between the file portal's S3 Access Points and S3 buckets (screen 5). Each entry is a
  // bucket the portal may copy to and from; the caller picks an entry by its position and never
  // names a bucket. Empty list: the feature is off, the function is still created but its role
  // has no grant on any bucket, and the file explorer shows no copy action. The bucket must be
  // in the same Region as the Access Point. A bucket with default SSE-KMS encryption also needs
  // `kms:` permissions for the function's role, which this configuration does not add.
  //   bucket: bucket name. prefix: optional key prefix the copy is confined to ("" = whole bucket).
  //   label: what the UI shows.
  bucketCopyTargets: Array<{ bucket: string; prefix?: string; label: string }>;
  // Largest object, in GiB, that "copy to bucket" accepts. The copy runs in one Lambda invocation
  // (15 minutes), and the largest copy measured is 6 GiB, so this is a ceiling you set, not a
  // measured limit. A multipart copy that runs short of time stops and aborts its upload.
  bucketCopyMaxGiBToBucket: number;
  ontapVolumeName: string;

  // AWS Backup recovery-point listing (#459, read-only).
  // Vault names the recovery-points panel lists when the caller names none, and
  // the vault ARNs the read-only IAM role is scoped to. Empty disables the panel's
  // default listing (the caller must name a vault) and scopes the role to nothing.
  backupVaultNames: string[];
  backupVaultArns: string[];
  // Regions besides the function's own that the panel's Region selector offers (#461).
  // Empty means the selector is hidden and the panel reads the function's own Region.
  backupRegions: string[];

  // AWS Backup approval-gated restore (#460, write).
  // ARN of the restore role AWS Backup assumes to create the new volume; the SVM
  // ids and file system ids a restore may target. Empty restoreRoleArn disables the
  // write path (the handler answers "not configured" instead of calling
  // StartRestoreJob) and omits the iam:PassRole grant from the restore role.
  restoreRoleArn: string;
  restoreAllowedSvmIds: string[];
  restoreAllowedFileSystemIds: string[];
}

/**
 * Parse a comma-separated list of AWS resource IDs from the environment.
 *
 * Entries are trimmed before empties are dropped. Filtering on truthiness alone lets a
 * whitespace-only value through as a one-element list, which then looks like a
 * configured resource ID: the synth-time guard in backend.ts is satisfied and the
 * failure surfaces later as an opaque CloudFormation error about an ID that does not
 * exist.
 */
const idList = (raw: string | undefined, fallback: string[] = []): string[] => {
  const supplied = (raw ?? "")
    .split(",")
    .map((entry) => entry.trim())
    .filter(Boolean);
  return supplied.length > 0 ? supplied : fallback;
};

/**
 * Read the MFA mode from an environment variable, refusing anything else.
 *
 * Raised rather than defaulted, because the values differ only in a word: `REQUIRE`,
 * `required` and `ON` are all things somebody would write meaning `REQUIRED`, and any of
 * them silently falling back to `OPTIONAL` would leave a deployment believing MFA is
 * enforced when each user is choosing for themselves.
 */
const mfaMode = (raw: string | undefined): "OFF" | "OPTIONAL" | "REQUIRED" => {
  if (raw === undefined || raw === "") return "OPTIONAL";
  if (raw === "OFF" || raw === "OPTIONAL" || raw === "REQUIRED") return raw;
  throw new Error(
    `AMPLIFY_PORTAL_MFA is "${raw}", which is not a mode. Use OFF, OPTIONAL or REQUIRED. ` +
      "Left to fall back, a misspelling would read as OPTIONAL, which means each user " +
      "decides for themselves."
  );
};

/**
 * Parse a JSON object from the environment, naming the variable when it will not parse.
 *
 * A malformed value would otherwise surface as `SyntaxError: Unexpected token` with
 * nothing to say which variable produced it.
 */
const jsonObject = <T>(raw: string | undefined, variable: string, fallback: T): T => {
  if (raw === undefined || raw.trim() === "") return fallback;
  try {
    return JSON.parse(raw) as T;
  } catch (error) {
    // The parser's own error is rethrown with the variable's name prepended, rather
    // than wrapped in a new one. `new Error(message, { cause })` is the usual way to
    // keep the original, but the second argument needs ES2022 and this project targets
    // ES2020; rethrowing keeps the position the parser reported and the stack with it.
    if (error instanceof Error) {
      error.message = `${variable} is not valid JSON: ${error.message}`;
    }
    throw error;
  }
};

export const config: PortalConfig = {
  // ─── Required ───────────────────────────────────────────────────────────

  /**
   * AWS Region where your FSx for ONTAP and Step Functions are deployed.
   *
   * Must be the region your AWS credentials deploy into. It is not what decides where
   * the backend goes -- the credentials are -- so a disagreement produces a deployment
   * whose Step Functions endpoint, DynamoDB gateway endpoint and availability zones all
   * name another region while synthesising cleanly. `backend.ts` refuses that rather
   * than building it.
   */
  region: process.env.AMPLIFY_PORTAL_REGION || "ap-northeast-1",

  /**
   * S3 Access Point alias for FSx for ONTAP volume.
   * Find this in: AWS Console → FSx → File Systems → S3 Access Points tab
   * Format: "<ap-name>-<random>-s3alias"
   *
   * For DemoMode (no FSx for ONTAP): use a regular S3 bucket name.
   * Leave empty to show "No files" in the Files tab.
   */
  s3ApAlias: process.env.AMPLIFY_PORTAL_S3AP_ALIAS || "",

  /**
   * Step Functions state machine ARN, for the `startProcessing` mutation.
   *
   * Find this in: AWS Console → Step Functions → State Machines
   *
   * If you haven't deployed a UC pattern yet, create a test machine:
   *   make sfn-test-create
   * Then paste the ARN here.
   *
   * Empty means processing is not configured, and the mutation says so. This used to
   * hold a placeholder ARN naming account 123456789012, which was worse than empty in
   * both directions: it deployed as though the feature were configured, and the resolver
   * ignored this field entirely in favour of a literal of its own. Publishing it to the
   * resolver as an AppSync environment variable is what made the field the single
   * source; leaving it empty is now a legible state rather than a broken one.
   */
  stateMachineArn: process.env.AMPLIFY_PORTAL_SFN_ARN || "",
  stateMachineArns: {},

  // ─── Optional (defaults work for sandbox) ──────────────────────────────

  /**
   * IAM scope for Step Functions.
   * Sandbox: "*" (all state machines)
   * Production: restrict to specific ARN pattern
   */
  stateMachineResourceScope: process.env.AMPLIFY_PORTAL_SFN_SCOPE || "*",

  /**
   * IAM scope for S3 AP access.
   * Sandbox: all access points in all regions
   * Production: restrict to specific AP ARN
   *
   * DemoMode (regular S3 bucket): S3 AP ARNs won't work for regular buckets.
   * Add bucket ARNs explicitly:
   *   "arn:aws:s3:::your-bucket-name",
   *   "arn:aws:s3:::your-bucket-name/*",
   *
   * These ARNs are the resource scope of the Storage Browser's direct path to S3, which
   * `amplify/direct-s3-access.ts` grants per Cognito group. **Who** may write is the role
   * (`contributor`, `storage-admin`); **where** is this list. Left as the wildcard, a
   * contributor writes to any access point in the account, including one belonging to
   * another group -- the group-to-access-point routing in `groupApMapping` is applied by
   * the Lambda handlers and does not reach this path. Narrow it before production.
   *
   * Two things happen to what you put here, both in `amplify/direct-s3-access.ts`:
   *
   *   A `*` in the region or account position is replaced by the deployment's own, so the
   *   default below grants this account rather than every account. Read the synthesised
   *   policy if you want to see it; `scopeS3ApArns` is the function.
   *
   *   An access-point *name* left as `*` is refused at synth once `groupApMapping` routes
   *   any group to its own access point, because on this path that wildcard cancels the
   *   isolation the mapping asks for.
   */
  s3ApResourceArns: [
    "arn:aws:s3:*:*:accesspoint/*",
    "arn:aws:s3:*:*:accesspoint/*/object/*",
    // DemoMode: uncomment and set your bucket name
    // "arn:aws:s3:::your-demo-bucket",
    // "arn:aws:s3:::your-demo-bucket/*",
  ],

  /**
   * Group-based S3 AP routing.
   * Maps Cognito groups to S3 AP aliases (each with a different File System Identity).
   * See interface definition above for examples.
   * Empty = disabled (all users share the default s3ApAlias).
   */
  groupApMapping: jsonObject(
    process.env.AMPLIFY_PORTAL_GROUP_AP_MAPPING,
    "AMPLIFY_PORTAL_GROUP_AP_MAPPING",
    {} as Record<string, string>
  ),

  /**
   * Path prefixes per Cognito group, independent of the access point routing.
   *
   * Commented out on purpose: while it is absent, the prefixes are derived from
   * `groupApMapping` exactly as before. Uncomment when the two need to differ --
   * separate access points sharing one prefix, or one access point with the
   * prefixes doing the separating.
   *
   * A group absent from this map is unrestricted, so list every group you intend
   * to confine. `storage-admin` is exempt regardless, unless it also holds
   * `external`.
   *
   *   groupPathPrefixes: {
   *     "team-a": ["teams/a/", "shared/"],
   *     "partner-acme": ["exchange/acme/"],
   *   },
   *
   * Left undefined when the variable is unset, rather than defaulting to `{}`. The two
   * are not the same thing: `backend.ts` derives the prefixes from `groupApMapping` only
   * when this is undefined, and `{}` would read as "prefixes configured, none of them
   * restricting anything".
   */
  groupPathPrefixes: process.env.AMPLIFY_PORTAL_GROUP_PATH_PREFIXES
    ? jsonObject(
        process.env.AMPLIFY_PORTAL_GROUP_PATH_PREFIXES,
        "AMPLIFY_PORTAL_GROUP_PATH_PREFIXES",
        {} as Record<string, string[]>
      )
    : undefined,

  /**
   * How accounts are created, and what signing in requires.
   */
  signIn: {
    /**
     * Whether anybody may register themselves with a verified email address.
     *
     * **False.** The sign-in page is public, so leaving this open means anybody who
     * reaches it can create an account. Accounts exist because somebody created them,
     * which is what makes the audit trail worth reading — every account traces back to
     * whoever issued it.
     *
     * Create accounts, including for outside members, deliberately:
     *
     *   aws cognito-idp admin-create-user --user-pool-id <pool> \
     *     --username partner@example.net \
     *     --user-attributes Name=email,Value=partner@example.net Name=email_verified,Value=true
     *
     * Set it to true only for a deployment that wants open registration — a public
     * demo being the case that does.
     *
     * Closed unless the variable is exactly "true", so an unset or misspelled value
     * leaves registration closed. Opening it is the decision that needs saying out loud.
     */
    selfSignUpEnabled: process.env.AMPLIFY_PORTAL_SELF_SIGN_UP === "true",

    /**
     * Multi-factor authentication: "OFF", "OPTIONAL" or "REQUIRED".
     *
     * "OPTIONAL" is what shipped, and it means each user decides — so it is "OFF"
     * for everyone who does not go looking for it. Use "REQUIRED" when MFA needs to
     * be true of every session rather than available.
     */
    mfa: mfaMode(process.env.AMPLIFY_PORTAL_MFA),
  },

  /**
   * Emit the role-based AppSync authorization rules.
   *
   * **True.** Writes require `contributor` or `storage-admin`; the audit trail requires
   * `auditor` or `storage-admin`. Reading, previewing, downloading and searching stay
   * open to any signed-in user.
   *
   * The rules name Cognito groups, and a user holding none matches none of them — so a
   * user who has not been granted a role can browse but not write. That is the intended
   * state, and it is the state five administrative endpoints have always been in: they
   * require `storage-admin` regardless of this setting, so a deployment has never been
   * fully usable until somebody granted a group.
   *
   * On a new deployment, grant yourself a role before signing in:
   *
   *   make portal-grant-roles ARGS='--apply --assign you@example.com=storage-admin,internal'
   *
   * Then sign out and in again. Groups travel in the ID token, so a session opened
   * before the grant does not carry it — this is also why granting a role to somebody
   * already signed in does not take effect until they re-authenticate.
   *
   * Setting it to false makes `fileMutation` and `folderMutation` accept any signed-in
   * user, which means any of them can delete anything. Only useful for a demo where
   * nobody is going to be granted roles at all.
   *
   * On unless the variable is exactly "false", so a typo lands on the restrictive side.
   */
  enforceRoles: process.env.AMPLIFY_PORTAL_ENFORCE_ROLES !== "false",

  /**
   * Optional sample instrumentation. When true, the presigned-url function emits
   * the application half of the audit-correlation join — the join key on
   * (object key, operation, time window) — as a CloudWatch EMF record in the
   * `FSxONTAPAppSignals` namespace. The correlation/join side lives in the
   * Observability sibling project.
   *
   * **False.** This is opt-in: leave it off unless you are joining portal
   * activity against FSx for ONTAP audit logs. It emits nothing when off.
   */
  enableS3apAppSignal: false,

  /**
   * Limits applied to a caller holding the `external` scope, whatever their role.
   *
   * `external` means a member with no Windows or UNIX account on the file system,
   * identified only by an email address. Both settings below are about where data
   * goes rather than who may call what, which is why they are here and not in the
   * AppSync rules.
   */
  externalDefaults: {
    /**
     * Whether outside members may use the AI endpoints (summarise, extract text,
     * ask about a file, detect labels, analyse text, semantic search).
     *
     * False sends nothing from their files to a model. Turn it on only when the
     * data an outside member can reach is cleared for that, and note the calls are
     * billed per token.
     */
    aiEnabled: process.env.AMPLIFY_PORTAL_EXTERNAL_AI_ENABLED === "true",

    /**
     * Whether outside members may mint share links (presigned URLs and QR codes),
     * decided per role.
     *
     * There is no universal answer, so this is left to the organisation. A share
     * link is a bearer credential: it works without AWS credentials until it
     * expires, so whoever the recipient forwards it to has the same access.
     *
     * A role absent from this map is denied. `{}` therefore denies everyone, which
     * is the shipped default.
     *
     *   shareLinksByRole: {
     *     viewer: false,        // may read, may not redistribute
     *     contributor: true,    // exchanging files with your side is the point
     *     "storage-admin": true,
     *   },
     */
    shareLinksByRole: jsonObject(
      process.env.AMPLIFY_PORTAL_EXTERNAL_SHARE_LINKS_BY_ROLE,
      "AMPLIFY_PORTAL_EXTERNAL_SHARE_LINKS_BY_ROLE",
      {} as Record<string, boolean>
    ),
  },

  /**
   * Bedrock Knowledge Base ID.
   * Find in: AWS Console → Bedrock → Knowledge Bases → ID column
   * Leave empty to disable full-text search.
   */
  bedrockKbId: process.env.AMPLIFY_PORTAL_BEDROCK_KB_ID || "",
  /**
   * GenU-style tools: translate, proofread, diagram and run a saved use case on a file,
   * extract a web page, and generate an image into a folder.
   * Image generation is off unless enabled. Its model runs in `region`, which can be
   * outside Japan: the prompt and the generated image are then processed there, and the
   * Tools screen says so before the user sends anything.
   * Web extraction fetches pages from the function (internet egress) and refuses private,
   * link-local and metadata addresses.
   */
  tools: {
    webExtract: process.env.AMPLIFY_PORTAL_WEB_EXTRACT_ENABLED !== "false",
    imageGeneration: {
      enabled: process.env.AMPLIFY_PORTAL_IMAGE_GENERATION_ENABLED === "true",
      region: process.env.AMPLIFY_PORTAL_IMAGE_GENERATION_REGION || "us-west-2",
      modelId: process.env.AMPLIFY_PORTAL_IMAGE_GENERATION_MODEL_ID || "stability.stable-image-core-v1:1",
    },
    // Code execution: the model writes a Python program and the AgentCore built-in Code
    // Interpreter runs it with no network, on the selected file or typed text only. Off
    // unless enabled. Up to 2 runs of 12 s each within 25 s per request.
    codeExecution: process.env.AMPLIFY_PORTAL_CODE_EXECUTION_ENABLED === "true",
    // Minutes: Amazon Transcribe turns a recording on the access point into text with speaker
    // labels, then the text model writes minutes. Adds a private transcript bucket (objects
    // expire after 1 day) and the Transcribe permissions. Off unless enabled.
    minutes: process.env.AMPLIFY_PORTAL_MINUTES_ENABLED === "true",
    // Video analysis (Nova 2 Lite reads the video straight from the access point, in one call).
    // maxMegabytes: a larger file is refused before the model is called, because the call has to
    // finish inside AppSync's 30 s. The default is the measured limit (docs/file-tools.md); raise it
    // only after measuring your own videos.
    videoAnalysis: {
      enabled: process.env.AMPLIFY_PORTAL_VIDEO_ANALYSIS_ENABLED === "true",
      maxMegabytes: Number(process.env.AMPLIFY_PORTAL_VIDEO_ANALYSIS_MAX_MB || 50),
    },
    // Video generation (Luma Ray v2, us-west-2 only). The prompt and the video are processed and
    // stored outside Japan, and the Tools screen says so before anything is sent. The output bucket
    // must already exist in that Region: deploy infrastructure/video-output-bucket.yaml there and use its
    // BucketName. Enabling without outputBucket stops the deploy.
    videoGeneration: {
      enabled: process.env.AMPLIFY_PORTAL_VIDEO_GENERATION_ENABLED === "true",
      outputBucket: process.env.AMPLIFY_PORTAL_VIDEO_GENERATION_BUCKET || "",
      region: process.env.AMPLIFY_PORTAL_VIDEO_GENERATION_REGION || "us-west-2",
    },
  },

  /**
   * Bedrock Guardrail ID and version for PII detection/masking.
   * Create in: AWS Console → Bedrock → Guardrails → Create guardrail
   * Leave empty to disable guardrails (AI responses unfiltered).
   *
   * Recommended configuration:
   *   - PII: ANONYMIZE for EMAIL, PHONE; BLOCK for SSN, CREDIT_CARD
   *   - Content: BLOCK SEXUAL/VIOLENCE at HIGH strength
   */
  bedrockGuardrailId: process.env.AMPLIFY_PORTAL_BEDROCK_GUARDRAIL_ID || "",
  bedrockGuardrailVersion: process.env.AMPLIFY_PORTAL_BEDROCK_GUARDRAIL_VERSION || "DRAFT",

  // ─── VPC & ONTAP (required for Admin/DataProtection/ARP features) ──────

  /**
   * VPC where FSx for ONTAP ENIs reside.
   * Find: aws fsx describe-file-systems --file-system-ids <fs-id> \
   *         --query "FileSystems[0].{VpcId:VpcId,SubnetIds:SubnetIds}"
   * Leave empty to deploy without VPC (admin panels show "ONTAP connection required").
   */
  vpcId: (process.env.AMPLIFY_PORTAL_VPC_ID || "").trim(),
  vpcSubnetIds: idList(process.env.AMPLIFY_PORTAL_VPC_SUBNET_IDS),
  vpcSecurityGroupIds: idList(process.env.AMPLIFY_PORTAL_VPC_SG_IDS),

  /**
   * Availability zones of the subnets above.
   *
   * Omitted, `backend.ts` assumes `<region>a` and `<region>c`. That is the layout FSx
   * for ONTAP creates in most regions, and it is only used to resolve subnet selection
   * -- the subnets themselves are named explicitly above -- but it is an assumption
   * rather than a rule, so set it when your subnets are anywhere else:
   *
   *   aws ec2 describe-subnets --subnet-ids <id> \
   *     --query "Subnets[].AvailabilityZone" --output text
   */
  vpcAvailabilityZones: idList(process.env.AMPLIFY_PORTAL_VPC_AVAILABILITY_ZONES),

  /**
   * Route tables associated with vpcSubnetIds. Required whenever vpcId is set.
   *
   * Creates a DynamoDB gateway endpoint, which the VPC functions need to reach
   * the containment block ledger. A Lambda ENI has no public IP, so a subnet
   * whose default route is an internet gateway gives the function no egress at
   * all — interface endpoints cover Secrets Manager, but DynamoDB has no path
   * unless one is added. Gateway endpoints are not billed.
   *
   * Left unset, containment still works but nothing expires: blocks land on the
   * cluster and the scheduled sweep never sees them. The response reports
   * expiryTracked: false rather than implying the block will lift itself.
   *
   *   aws ec2 describe-route-tables \
   *     --filters "Name=association.subnet-id,Values=<subnet-id>" \
   *     --query "RouteTables[].RouteTableId" --output text
   *
   * Deploying with vpcId set and this empty is refused, because the result looks
   * complete while expiry does not run. Set allowNoBlockExpiry to accept that.
   */
  vpcRouteTableIds: idList(process.env.AMPLIFY_PORTAL_VPC_ROUTE_TABLE_IDS),

  /**
   * Set true when a DynamoDB gateway endpoint already routes the route tables
   * above, so this stack reuses that route instead of installing its own.
   *
   * Check before the first deployment into a shared VPC:
   *   aws ec2 describe-route-tables --route-table-ids <rtb-id> \
   *     --query "RouteTables[].Routes[?DestinationPrefixListId!=null]"
   *
   * Leaving it false where one exists fails the data stack at create time with
   * "already has a route with destination-prefix-list-id", and rolls the stack
   * back after roughly two minutes of successful resource creation.
   *
   * Keep the expression in a form `scripts/portal_preflight.py` recognises (`=== "1"`,
   * `!== "0"`, or a bare literal). Replaced with a helper call, that check reports SKIP
   * and a wrong value goes undetected until the rollback.
   */
  dynamoDbGatewayEndpointExists: process.env.AMPLIFY_PORTAL_DDB_GW_ENDPOINT_EXISTS === "1",

  /**
   * Data platforms above the SVM layer that the control plane cannot report.
   *
   * FSx for ONTAP file systems are discovered automatically -- two read-only FSx
   * calls, no ONTAP credential, no route to the management LIF -- so they do not
   * belong here. What does: an on-premises ONTAP cluster, a Cloud Volumes ONTAP
   * instance, or a container on a platform whose management interface is not the
   * ONTAP REST API.
   *
   * A declaration is a claim. The platform appears only once a probe answers for
   * it, and a platform this build cannot probe is left out with the reason
   * recorded, so the selector never offers a scope no action can use. Adding an
   * entry for a platform with no probe registered is therefore a no-op in the UI
   * by design, visible in the inventory's `hidden` list.
   *
   *   declaredDataPlatforms: [
   *     {
   *       platform: "ONTAP_CLUSTER",
   *       systemId: "lab-cluster-1",
   *       name: "Lab cluster",
   *       resourceType: "cluster",
   *       managementAddress: "192.0.2.10",
   *       secretName: "lab/ontap-credentials",
   *     },
   *   ]
   */
  declaredDataPlatforms: [],

  /**
   * How wide the FSx for ONTAP search is.
   *
   * Empty regions means the region the portal runs in; empty accounts means only
   * its own. A file system in a region nobody listed is not reported as hidden --
   * it is never looked for, which is the one absence the inventory cannot explain.
   *
   * `discoveryRoleName` is the same role name in every listed account, assumed as
   * `arn:aws:iam::<account>:role/<name>`. It needs `fsx:DescribeFileSystems` and
   * `fsx:DescribeStorageVirtualMachines` and must trust this deployment's
   * discovery function. Without it, listed accounts are skipped rather than
   * attempted, because an attempt with no role fails as an authorization error
   * against the portal's own account and reads as a problem here.
   *
   *   discoveryRegions: ["ap-northeast-1", "us-east-1"],
   *   discoveryAccounts: ["111122223333"],
   *   discoveryRoleName: "PortalDiscoveryReader",
   */
  discoveryRegions: idList(process.env.AMPLIFY_PORTAL_DISCOVERY_REGIONS),
  discoveryAccounts: idList(process.env.AMPLIFY_PORTAL_DISCOVERY_ACCOUNTS),
  discoveryRoleName: (process.env.AMPLIFY_PORTAL_DISCOVERY_ROLE_NAME || "").trim(),
  allowNoBlockExpiry: process.env.AMPLIFY_PORTAL_ALLOW_NO_BLOCK_EXPIRY === "1",

  /**
   * Bucket used by the S3 Object Lock panel in Data Protection.
   *
   * Left empty, the panel reports that no bucket is configured rather than
   * failing — the handler already treats an empty value as "feature off".
   */
  s3ObjectLockBucket: process.env.S3_OBJECT_LOCK_BUCKET || "",

  /**
   * Expiry applied to a containment block when the caller does not name one.
   *
   * A bounded default matters more than a long one. An expiry that has to be
   * requested is an expiry that gets forgotten, and a block nobody remembers is
   * indistinguishable from an outage.
   */
  defaultBlockTtlHours: Number(process.env.PORTAL_DEFAULT_BLOCK_TTL_HOURS || "24"),

  /**
   * Longest expiry a single request may ask for. 0 removes the ceiling.
   *
   * 30 days, chosen on which instrument is right rather than which number is
   * safe. An ONTAP deny rule covers one SVM; a principal that must stay locked
   * out longer than an investigation runs should be disabled in the directory,
   * which covers the whole estate and is visible to whoever owns the account
   * lifecycle.
   *
   * Note what this does not catch: someone typing 90 meaning days gets 90 hours,
   * and no ceiling detects that. What catches it is `expiresAt` in the response.
   * Raise this if your incident practice needs longer holds, or set 0 and bound
   * it elsewhere.
   *
   * Must be at or above defaultBlockTtlHours, or synth fails — otherwise every
   * block that did not name its own expiry would be refused for exceeding a
   * limit the caller never set.
   */
  maxBlockTtlHours: Number(process.env.PORTAL_MAX_BLOCK_TTL_HOURS || String(24 * 30)),

  /**
   * How often the sweep looks for blocks whose expiry has passed.
   *
   * This bounds how long a block outlives its expiry, so it is a coarser control
   * than it appears: at 60, "expires in 1h" can mean up to two. It also sets the
   * period of both sweep alarms, so raising it slows detection of a sweep that
   * has stopped running.
   */
  blockSweepIntervalMinutes: Number(process.env.PORTAL_BLOCK_SWEEP_INTERVAL_MINUTES || "15"),

  /**
   * Address to notify when the containment sweep fails or stops running.
   *
   * Left empty, the alarms still exist and are visible in the console, but the
   * SNS topic has no subscriber so nothing reaches a person. Blocks not expiring
   * is a silent condition, which is the reason the alarms exist at all.
   */
  alarmEmail: (process.env.PORTAL_ALARM_EMAIL || "").trim(),

  /**
   * ONTAP management LIF IP address.
   * Find: aws fsx describe-file-systems --file-system-ids <fs-id> \
   *         --query "FileSystems[0].OntapConfiguration.Endpoints.Management.IpAddresses[0]"
   */
  ontapMgmtIp: process.env.ONTAP_MGMT_IP || "",

  /**
   * Secrets Manager secret containing ONTAP credentials.
   * Secret must have: {"username": "fsxadmin", "password": "..."}
   *
   * **Must be the secret for the same file system as `ontapMgmtIp` above.** An account
   * with two file systems has two `fsxadmin` accounts with two passwords, and pairing one
   * cluster's address with the other's credentials is not a configuration that merely
   * fails to connect: ONTAP answers `6691623 "User is not authorized."`, and `fsxadmin`
   * is measured at `max-failed-login-attempts=5` with `lockout-duration=0` — five
   * attempts take the cluster's administrative credential out of service, and waiting
   * does not restore it.
   *
   * Tag the secret so the pair can be checked without anybody logging in:
   *
   *   aws secretsmanager tag-resource --secret-id <secret> \
   *     --tags Key=FileSystemId,Value=fs-0123456789abcdef0
   *
   * Then `make ontap-preflight FS_ID=fs-0123456789abcdef0` verifies it. Without the tag
   * that stage reports SKIP rather than passing, because a pair that authenticates
   * against the wrong cluster is indistinguishable from a correct one until it is tried.
   */
  ontapSecretName: process.env.ONTAP_SECRET_NAME || "",

  /** SVM name (default SVM for operations) */
  ontapSvmName: process.env.ONTAP_SVM_NAME || "",
  /** File system ID (fs-...) the FSx API screens are scoped to. Required; synth stops when unset. */
  fsxFileSystemId: process.env.FSX_FILE_SYSTEM_ID || "",
  /** ARN of the clone-with-s3ap.yaml Provision state machine. Empty: the clone screen is "not configured". */
  fsxCloneProvisionStateMachineArn: process.env.FSX_CLONE_PROVISION_STATE_MACHINE_ARN || "",
  /** The non-root UNIX user the clone access points act as. Required when the ARN is set; "root" is refused. */
  fsxCloneFileSystemUser: process.env.FSX_CLONE_FILE_SYSTEM_USER || "",
  /** Access point name prefix; must equal the template's AccessPointNamePrefix. */
  fsxCloneAccessPointPrefix: process.env.FSX_CLONE_ACCESS_POINT_PREFIX || "devclone-",
  /** CIDRs the peer addresses must lie in (comma-separated in the environment). Empty: no create. */
  fsxPeerAllowedCidrs: (process.env.FSX_PEER_ALLOWED_CIDRS || "")
    .split(",")
    .map((cidr) => cidr.trim())
    .filter((cidr) => cidr !== ""),
  /** Key ARN for the passphrase secrets. Empty: no create. */
  fsxPeerPassphraseKmsKeyArn: process.env.FSX_PEER_PASSPHRASE_KMS_KEY_ARN || "",
  /** Buckets the file portal may copy to and from (screen 5). Empty: the feature is off. */
  bucketCopyTargets: [],
  /** Size ceiling for "copy to bucket", in GiB. */
  bucketCopyMaxGiBToBucket: 50,

  /** Default volume name for snapshot/lock operations */
  ontapVolumeName: process.env.ONTAP_VOLUME_NAME || "",

  /**
   * AWS Backup vault names the recovery-points panel lists by default (#459).
   *
   * Comma-separated. The read-only panel lists FSx for ONTAP recovery points in
   * these vaults when the caller does not name one. Empty means the panel shows
   * nothing until a vault is named.
   *   export AMPLIFY_PORTAL_BACKUP_VAULT_NAMES=Default,lag-vault
   */
  backupVaultNames: idList(process.env.AMPLIFY_PORTAL_BACKUP_VAULT_NAMES),

  /**
   * AWS Backup vault ARNs the recovery-points IAM role is scoped to (#459).
   *
   * Comma-separated. ListRecoveryPointsByBackupVault, DescribeRecoveryPoint and
   * DescribeBackupVault are granted on exactly these ARNs; ListBackupVaults is an
   * account-level list and stays on "*". Empty scopes the role to nothing, so set
   * these to the ARNs of the vaults in backupVaultNames.
   *   export AMPLIFY_PORTAL_BACKUP_VAULT_ARNS=arn:aws:backup:ap-northeast-1:123456789012:backup-vault:Default
   *
   * To read a vault another account shared through AWS RAM (#461), add that vault's
   * ARN here too. It carries the OWNER's account ID and the vault's Region, for
   * example arn:aws:backup:us-east-1:111122223333:backup-vault:shared-lag-vault.
   * The role is not granted any other vault, so a shared vault whose ARN is not
   * listed is refused by IAM. Which ARN the service evaluates for a shared vault is
   * not yet confirmed in a real account (unverified). Prefer exact ARNs over a
   * `backup-vault:*` wildcard, which would put a new cdk-nag finding on the role.
   */
  backupVaultArns: idList(process.env.AMPLIFY_PORTAL_BACKUP_VAULT_ARNS),

  /**
   * Regions besides the function's own that the recovery-points panel may read (#461).
   *
   * Comma-separated Region names. The panel shows a Region selector only when this is
   * non-empty. One request reads one Region, and the handler refuses any Region that
   * is neither its own nor listed here, because ListBackupVaults cannot be scoped to
   * a Region in IAM. Restores are still started in the function's own Region only.
   *
   * Adding a Region is not enough to read this account's own vaults there. Also add
   * the ARN of each vault to read in that Region to AMPLIFY_PORTAL_BACKUP_VAULT_ARNS:
   * ListBackupVaults is granted on "*", so the vault names appear in the selector, but
   * ListRecoveryPointsByBackupVault is granted only on the ARNs in that list, and an
   * ARN contains the Region. Selecting a vault whose ARN is missing is refused by IAM
   * (AccessDeniedException). Use exact ARNs, not a wildcard.
   *   export AMPLIFY_PORTAL_BACKUP_REGIONS=us-east-1,eu-west-1
   */
  backupRegions: idList(process.env.AMPLIFY_PORTAL_BACKUP_REGIONS),

  /**
   * ARN of the AWS Backup restore role the restore write path passes (#460).
   *
   * AWS Backup assumes this role to create the new FSx for ONTAP volume. Point it
   * at the account's existing AWS Backup default/custom restore role (trust
   * backup.amazonaws.com, AWSBackupServiceRolePolicyForRestores) rather than minting
   * a second high-privilege role in the portal synth. Empty disables the write path:
   * the handler answers "not configured" instead of calling StartRestoreJob, and the
   * restore role's iam:PassRole grant is omitted.
   *   export AMPLIFY_PORTAL_RESTORE_ROLE_ARN=arn:aws:iam::123456789012:role/AWSBackupDefaultServiceRole
   */
  restoreRoleArn: process.env.AMPLIFY_PORTAL_RESTORE_ROLE_ARN || "",

  /**
   * Storage virtual machine ids a restore may target (#460).
   *
   * Comma-separated. A restore places the new volume into the existing file system
   * that owns the chosen SVM, so the restore handler refuses any SVM outside this
   * set. Empty means no SVM is allowed, so a restore is refused until configured.
   *   export AMPLIFY_PORTAL_RESTORE_SVM_IDS=svm-01234567890abcdef
   */
  restoreAllowedSvmIds: idList(process.env.AMPLIFY_PORTAL_RESTORE_SVM_IDS),

  /**
   * File system ids a restore may target (#460).
   *
   * Comma-separated. An optional second allowlist beside the SVM allowlist (the
   * ONTAP restore metadata has no separate file-system key — the target is implied
   * by the SVM). Empty means the file-system check is not enforced.
   *   export AMPLIFY_PORTAL_RESTORE_FILE_SYSTEM_IDS=fs-01234567890abcdef
   */
  restoreAllowedFileSystemIds: idList(process.env.AMPLIFY_PORTAL_RESTORE_FILE_SYSTEM_IDS),
};
