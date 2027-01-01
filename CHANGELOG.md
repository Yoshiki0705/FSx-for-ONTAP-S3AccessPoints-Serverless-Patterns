# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Conventional Commits](https://www.conventionalcommits.org/).

## [Unreleased]
### Added
- **archive-verify-delete: ingest direction.** A new `ingest` state machine (deployed only with the parameter `IngestSourceBucketName`) copies objects of a general purpose bucket (S3 Standard and the Glacier classes) to the Access Point: the objects come from the bucket listing, not from the ledger, `requireApproval` defaults to `true` and uses the existing approval function, a key that already exists is recorded as `EXISTS` and not overwritten, and the copy is read back and compared with the source checksum. Ledger items carry `direction: INGEST` and statuses that never include `APPROVED`, so the delete step never selects them. Measured once each in ap-northeast-1; see the pattern README.
- **File portal: Video generation tool (off by default).** Luma Ray v2 makes a 5-second video from a prompt (16:9 or 9:16, 540p or 720p) through Bedrock's asynchronous invoke in us-west-2, the only Region with the model, so the screen says before sending that the prompt and the video are processed and stored outside Japan. `video-generate-start` / `video-generate-status` keep each call inside AppSync's 30 s; the status call accepts only an invocation that wrote into the caller's own `videos/<hash>/` folder and returns a 10-minute presigned link. The output bucket is an existing one you name (`infrastructure/video-output-bucket.yaml` creates it in us-west-2); enabling without it stops the deploy. Run live on a throwaway Lambda on 2026-11-16 (540p in 36 s, 720p in 74 s), which found three defects now fixed, then deployed to a sandbox with CDK and used through AppSync, Cognito and the screen (`solutions/amplify-portal/docs/file-tools.md`)
- **File portal: Video analysis tool (off by default).** Nova 2 Lite reads the selected video straight from the access point (Bedrock Converse `video` block with the alias URI; no upload, no staging bucket) and answers a request about it in one call inside AppSync's 30 s: the model call has a 20 s read timeout, the action is cut at 25 s, and a video over `VIDEO_ANALYSIS_MAX_MB` (default 50) is refused before the model is called. The limit comes from a measurement (time follows the length of the video, not its size: 56 MB / 5 min took up to 18 s, 112 MB / 10 min timed out, 195 MB / 60 s took 12 s); an asynchronous route is left for a separate change. Same file checks as the other tools. The model sees frames only, not the audio (documented by AWS); asked about speech it invents an answer, so the screen says the audio is not analyzed and points to Minutes, and also warns that on-screen text can lose its last character (`solutions/amplify-portal/docs/file-tools.md`)
- **File portal: Minutes tool (off by default).** Amazon Transcribe transcribes a recording selected on the access point (read directly through its alias, no upload or staging bucket), with speaker labels, and the text model writes minutes. Two actions (`minutes-start`, `minutes-status`) keep each call inside AppSync's 30 s; the job name carries the caller's hash and the status call refuses any other. Same file checks as the other tools. Enable with `AMPLIFY_PORTAL_MINUTES_ENABLED=true` (adds a private transcript bucket that expires after 1 day and three Transcribe/S3 permissions). Unit-tested with stubs; run on 2026-11-16 against real Transcribe, an access point and Bedrock, then deployed to a sandbox with CDK and used through AppSync, Cognito and the screen as two users (`solutions/amplify-portal/docs/file-tools.md`)
- **File portal: Run code tool (off by default).** The model writes a Python program for a task on the selected file or typed text, the AgentCore built-in Code Interpreter runs it with no network, and the model answers from the output. Within AppSync's 30 s resolver limit: 25 s per request, 12 s and at most 2 runs. Only content the caller may read and AI may use enters the sandbox, under a fixed name and never in the model prompt. Enable with `AMPLIFY_PORTAL_CODE_EXECUTION_ENABLED=true` (adds three `bedrock-agentcore` actions on the one built-in interpreter ARN). Unit-tested with stubs and run on a live sandbox on 2026-11-15/16 (one request of 18.0 s with a time-out and a retry; a user outside the prefixes and a confidential file were refused) (`solutions/amplify-portal/docs/file-tools.md`)
- **File portal: viewers can save use cases.** Saving and deleting a use case moved from `toolsMutation` (write roles) to a new `toolsUseCaseMutation` that every portal role holds when roles are enforced, because a use case is the user's own template and writes nothing to the file system. Folder writes stay on `toolsMutation`; the handler refuses each kind of write unless its own endpoint's resolver set the flag (`solutions/amplify-portal/docs/file-tools.md`)
- **File portal: Tools section.** Translate, proofread and diagram (Mermaid) the selected file, extract a web page, generate an image saved into the folder, and save prompt templates as use cases (GenU-style tools). A new Lambda `functions/file-tools` reads files with the same checks and order as `ask-about-file`. Writes (saving into a folder, saving or deleting a use case) go only through `toolsMutation`, which the write roles hold when roles are enforced; its resolver sets `writeOperation`, so `toolsQuery` cannot write. Saved files never overwrite an existing name. Web extraction refuses non-public addresses and pins the connection to the checked address. Image generation is off by default (`AMPLIFY_PORTAL_IMAGE_GENERATION_ENABLED`) and runs in us-west-2, because Tokyo has no image model [E-019]; the screen says so. Shortcut buttons in the AI panel, 8 languages, `mermaid@12.3.0` added. Checked on a sandbox on 2026-11-15 (`solutions/amplify-portal/docs/file-tools.md`)
- **File portal: all industry patterns in the AI processing tab.** The job form lists UC1 to UC28 (and OPS1) with the industry and task in the selected language, in 8 languages. `startProcessing` now sends `pattern` in the Step Functions input, and an optional `stateMachineArns` map in `portal-config.ts` (pattern name to state machine ARN, published to AppSync as `SFN_ARN_<prefix>`) starts one state machine per pattern. A pattern without an entry still starts the single `stateMachineArn`. The ARNs are listed explicitly because the deployed stacks are named in more than one way (`fsxn-uc10-construction-bim`, `fsxn-construction-bim`, `fsxn-chemical-sds`)
- **File portal: industry agent templates.** The agent creator can start from 16 industry templates (contracts and policies, financial documents, quality and maintenance, clinical procedures, claims, ordinances, construction, education, HR, property and leases, logistics, telecom incidents, retail, traceability, lab and safety data, ESG and grants). A template fills in the name, description, system prompt, tools and category; every field stays editable
- **Step Functions × AgentCore Gateway pattern: optional `industry` input.** One of 21 industry ids (`shared/industry_focus.py`) adds the industry's points of attention to the summary prompt. Unknown values are ignored and never reach the prompt. `docs/demo-guide.md` lists the ids
### Fixed
- **File portal: wrong pattern names.** `UC3_HEALTHCARE_IMAGING`, `UC10_MEDIA_PRODUCTION` and `UC15_MANUFACTURING_QC` named industries that do not match the pattern carrying that number (UC3 is manufacturing analytics, UC10 construction BIM, UC15 defense satellite). They are removed from the `ProcessingPattern` enum; job history rows keep the old string. Before this change the selected pattern was used only in the execution name, so every choice started the same state machine

### Changed
- **Docs: the access point policy is named where the wording said bucket policy.** For an access point on a volume, the resource-based policy that corresponds to a bucket policy is the access point policy. `archive-verify-delete` (JA/EN), `docs/s3-bucket-user-guide` (JA/EN) and the HealthOmics/Lambda feature request (JA/EN) now use that term where they said bucket policy
- **File portal: video analysis checks whether a request needs the audio.** Nova's video understanding sees frames only, so a request about what was said got an invented answer. The text model now judges each request first; only a request that needs the audio gets a note in front of it, and the model then says the audio is not analyzed and answers from the picture. The note is not added to requests the picture answers, because the note in every request made the model refuse to read on-screen text. 19 of 20 sample requests were judged as intended (`solutions/amplify-portal/docs/file-tools.md`)
- **Directory restructuring**: All 42 pattern directories moved into `solutions/` category hierarchy
  - `solutions/industry/` (28 UC patterns)
  - `solutions/sap/erp-adjacent/`
  - `solutions/flexcache/` (7 FlexCache/FlexClone patterns)
  - `solutions/genai/` (2 GenAI patterns)
  - `solutions/ha/lifekeeper-monitoring/`
  - `solutions/event-driven/` (2 event-driven patterns)
  - `solutions/edge/content-delivery/`
- CI workflows split shared and pattern tests to avoid importlib namespace collision
- Makefile targets updated for new directory paths
- All 8 README translations updated with new paths
- 170+ documentation files updated with new directory references

### Added
- Shared-backup-vault lab under `infrastructure/shared-backup-vault-lab/`: CloudFormation templates, deploy/verify/teardown scripts, a stub-based test harness, a Playwright UI spec, and a ja+en README, runbook and verification record. The record table is empty and its status reads "not yet run on real environment".
- `solutions/ha/lifekeeper-monitoring/README.en.md` (English README with Success Metrics)
- `solutions/ha/lifekeeper-monitoring/docs/demo-guide.md` (DemoMode deployment guide)
- Sample LifeKeeper log files in `test-data/ha-lifekeeper-monitoring/`

### Fixed
- `persist-credentials: false` added to all `actions/checkout` steps in `ci.yml`
- Pattern selection guide stale path reference
- Demo guide `cd` commands updated to new paths

## [0.18.0] — 2026-06-20

### Added
- HA LifeKeeper Monitoring pattern (SIOS LifeKeeper + FSx for ONTAP)
- SAM template, Lambda handlers (discovery/processing/report), Step Functions
- Bedrock-powered root cause analysis and health scoring
- 37 unit tests passing
- Architecture documentation with SIOS/AWS blog references

## [0.17.0] — 2026-06-15

### Added
- UC30 `solutions/genai/quick-agentic-workspace` (Amazon Q-style agentic workspace)
- UC29 `solutions/genai/kb-selfservice-curation` (Bedrock KB self-service)
- RAG evaluation framework with mock harness

## [0.16.0] — 2026-06-10

### Added
- FlexCache patterns (FC1-FC7): anycast-dr, dynamic-render-workflow, rag-enterprise-files,
  automotive-cae, life-sciences-research, gaming-build-pipeline, devops-cicd
- Edge content delivery pattern with CDN vendor-neutral approach

## [0.15.0] — 2026-06-01

### Added
- Event-driven FPolicy pipeline (ECS Fargate TCP server + EventBridge)
- Event-driven prototype with latency reporter

## [0.14.0] — 2026-05-20

### Added
- UC19-UC28 industry patterns (adtech through chemical-sds-management)
- Multi-language README support (8 languages)
- Demo guides in 8 languages per pattern

## [0.13.0] — 2026-05-10

### Added
- UC15-UC18 industry patterns (defense-satellite through telecom-network-analytics)
- TriggerMode HYBRID support across all UC patterns
- Shared observability module (EMF metrics + X-Ray tracing)

## [0.12.0] — 2026-04-25

### Added
- UC9-UC14 industry patterns (autonomous-driving through insurance-claims)
- SageMaker inference integration (UC9)
- Cross-region client for multi-region patterns

## [0.11.0] — 2026-04-10

### Added
- SAP/ERP adjacent pattern
- UC7-UC8 (genomics-pipeline, energy-seismic)
- FPolicy protobuf/XML parser in shared/

## [0.10.0] — 2026-03-25

### Added
- UC1-UC6 core patterns (legal-compliance through semiconductor-eda)
- Shared Python modules (s3ap_helper, ontap_client, fsx_helper, exceptions)
- Property-based tests with Hypothesis
- CI/CD pipeline (cfn-lint, pytest, bandit, deploy)
