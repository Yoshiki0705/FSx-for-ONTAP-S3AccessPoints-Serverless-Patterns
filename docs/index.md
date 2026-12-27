# ドキュメント索引 / Documentation Index

> このリポジトリは **FSx for ONTAP S3 Access Point の実装パターン**を持ちます。
> **仕様・上限値・設計判断の根拠**は [FSx for ONTAP Adoption Playbook](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook) 側にあります。
> 同じ内容を 2 か所に置くと、更新が止まった側が更新された側より長く残るためです。

## ここから始める

| やりたいこと | 行き先 |
|---|---|
| **初めて触る（前提の確認 → パラメータ → デプロイ → 動作確認 → 後片付け）** | [はじめに読む](ja/start-here.md) / [EN](en/start-here.md) |
| **どのパターンを deploy するか決める** | [パターン選択ガイド](pattern-selection-guide.md) / [EN](pattern-selection-guide.en.md) |
| FSx for ONTAP なしで試す | [Demo Mode ガイド](demo-mode-guide.md) |
| **仕様・上限値・設計判断の根拠を知る** | [Adoption Playbook](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook) — [ナビゲーション](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/blob/main/docs/ja/navigation.md) / [決定ツリー 8 本](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/tree/main/docs/ja/reference/decision-trees) |
| 本番に出す前に読む | 各パターン README 末尾の「本番に出す前に読むもの」 |
| 運用でコストと容量を下げる | [operations/](../operations/) の OPS1-7 |
| 利用者にブラウザから使わせる | [ファイルポータル](../solutions/amplify-portal/) |
| **2026-11 のアップデート（サーバー側コピー、スナップショット・クローン・SnapMirror の AWS 管理）を設計に反映する** | [アップデートと反映案](ja/fsx-ontap-2026-11-updates.md) / [EN](en/fsx-ontap-2026-11-updates.md)、テンプレートは [fsx-native-data-management](../infrastructure/fsx-native-data-management/) |
| **ファイルポータルの画面を ONTAP REST から FSx API へ移す設計（認可、IAM、監査、PR 分割）を読む** | [設計案](ja/portal-fsx-api-authz-design.md) / [EN](en/portal-fsx-api-authz-design.md) |
| 実際に踏んだ罠を引く | [作業別のノート](#作業別のノートdocsagent) |

## 関連プロジェクト

**このリポジトリだけでは完結しません。** 分担は次のとおりです。

| プロジェクト | 持っているもの |
|---|---|
| [FSx-for-ONTAP-Adoption-Playbook](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook) | **仕様・上限値・設計判断の根拠。** 業種別に「最初に読むモジュール」を示す読む順序、決定ツリー、実測した制約 |
| **このリポジトリ** | **動く実装。** 業種別 UC 28 + FlexCache/FlexClone 10 + 運用最適化 6 + ファイルポータル + GenAI / エッジ / イベント駆動 / SAP / HA |
| [S3-Burst-on-ONTAP-Files](https://github.com/Yoshiki0705/S3-Burst-on-ONTAP-Files) | S3 で収集 → FlexCache の NFS/SMB で利用。性能の実測値の出典 |
| [FSx-for-ONTAP-Observability-integrations](https://github.com/Yoshiki0705/FSx-for-ONTAP-Observability-integrations) | 監査ログの外部 SIEM 連携 |
| [FSx-for-ONTAP-Lakehouse-Integrations](https://github.com/Yoshiki0705/FSx-for-ONTAP-Lakehouse-Integrations) | Athena / Glue / Spark からの S3 AP 経由アクセス |
| [FSx-for-ONTAP-Cyber-Resilience-Patterns](https://github.com/Yoshiki0705/FSx-for-ONTAP-Cyber-Resilience-Patterns) | ARP + File Security + FPolicy の多層防御 |
| [FSx-for-ONTAP-Agentic-Access-Aware-RAG](https://github.com/Yoshiki0705/FSx-for-ONTAP-Agentic-Access-Aware-RAG) | アクセス制御対応の Agentic RAG (AWS CDK) |

## 作業別のノート（`docs/agent/`）

実際に踏んだ罠と、その作業をするときだけ必要になる規約。AGENTS.md はここへの索引だけを
持ち、ローカルの Kiro は該当する作業をしているときに自動でこれらへ誘導する。

| 作業 | ノート |
|------|--------|
| CloudFormation / SAM、デプロイ失敗 | [pitfalls-cfn-sam](agent/pitfalls-cfn-sam.md) |
| S3 Access Point / ONTAP REST API、AccessDenied | [pitfalls-s3ap-ontap](agent/pitfalls-s3ap-ontap.md) |
| FlexCache / SnapMirror / SVM ピアの作成・削除 | [pitfalls-flexcache-snapmirror](agent/pitfalls-flexcache-snapmirror.md) |
| ボリューム / FlexCache の作成・削除、SMB ローカルユーザー | [pitfalls-volume-lifecycle](agent/pitfalls-volume-lifecycle.md) |
| Active Directory 連携 / SMB / ドメイン参加 | [pitfalls-ad-smb](agent/pitfalls-ad-smb.md) |
| Bedrock / AgentCore / Quick / KNFSD | [pitfalls-genai-edge](agent/pitfalls-genai-edge.md) |
| SnapLock / WORM / Snapshot ロック | [pitfalls-snaplock](agent/pitfalls-snaplock.md) |
| ポータルの CDK / cdk-nag | [portal-cdk-quality-gates](agent/portal-cdk-quality-gates.md) |
| ポータル UI の文字列 / 8 言語 | [portal-i18n](agent/portal-i18n.md) |
| ポータル sandbox の削除 / 同一 VPC への 2 台目 | [portal-sandbox-lifecycle](agent/portal-sandbox-lifecycle.md) |
| ポータルの再デプロイで関数が直らない / デプロイ前後の検査 | [portal-redeploy-guards](agent/portal-redeploy-guards.md) |
| 他端末に渡すデモ環境（URL / アカウント） | [portal-demo-environment](agent/portal-demo-environment.md) |
| 作業を PR に切り分けて main に載せる | [landing-work](agent/landing-work.md) |
| コスト見積り / リソース停止 | [cost-awareness](agent/cost-awareness.md) |
| 依存追加 / Renovate | [dependency-updates](agent/dependency-updates.md) |
| 構成図の作成・再生成・エクスポート | [diagram-regeneration](agent/diagram-regeneration.md) |
| 新パターンの追加と公開判定 | [new-pattern](agent/new-pattern.md) |

## ドキュメント全体

### 1. 選ぶ・見積る

どのパターンを deploy するか、いくらかかるか、PoC をどう通すか。

| Document | Purpose |
|----------|---------|
| [Demo Mode Guide](demo-mode-guide.md) | Run without FSx for ONTAP |
| [Cost Calculator](cost-calculator.md) | Estimate monthly costs |
| [Comparison Alternatives](comparison-alternatives.md) | S3 AP vs EFS vs NFS vs DataSync + NFS Read Cache (FlexCache/KNFSD/File Cache) |
| [App foundation choices (EN)](en/scaffolding-and-backend-toolkit-choices.md) / [アプリの構築ツールの選択肢 (JA)](ja/scaffolding-and-backend-toolkit-choices.md) | Nx Plugin for AWS / AWS Blocks / Amplify Gen 2: measured resource counts and generated defaults for an equivalent starter, the fixed cost those defaults imply, how to choose, and why the portal is Amplify Gen 2 |
| [Deploy verification and teardown (EN)](en/scaffolding-deploy-verification.md) / [デプロイ検証と後片付けの手順 (JA)](ja/scaffolding-deploy-verification.md) | Deploying those same three outputs to AWS: the pitfall register mapped to upstream sources, the teardown order for deletion-protected and `Retain` resources, and what was measured live |
| [The same four features on three foundations (EN)](en/portal-parity-four-features.md) / [同じ 4 機能を 3 つの構築ツールで実装した記録 (JA)](ja/portal-parity-four-features.md) | Sign in, list, read and upload implemented on all three and run against one FSx for ONTAP S3 Access Point: how the permission differs, which layer refuses a malformed write, twelve captures side by side, and the pitfalls |
| [Beyond the four features (EN)](en/portal-parity-next-steps.md) / [4 機能の先へ (JA)](ja/portal-parity-next-steps.md) | Six stages past the four features, what each newly requires, where a VPC attachment and a standing charge first appear, and which stages can be skipped |
| [PoC Go/No-Go Template](poc-go-nogo-template.md) | PoC success criteria |
| [Partner/SI Checklist](partner-si-delivery-checklist.md) | Customer delivery workflow |
| [Pattern Selection Guide](pattern-selection-guide.md) | Customer situation → recommended UC |

### 2. 作る

動かし始めてから本番に出すまで。

| Document | Purpose |
|----------|---------|
| [はじめに読む (JA)](ja/start-here.md) / [Start here (EN)](en/start-here.md) | 5 段の順序と、各段で読むもの・打つコマンド。`make preflight` / `make smoke` / `make cleanup-retained` の位置づけを含む |
| [Customization Guide](customization-guide.md) | Adapt patterns to your workload |
| [Incident Response Playbook](incident-response-playbook.md) | Security incident handling |
| [S3AP Compatibility Notes](s3ap-compatibility-notes.md) | Known constraints + workarounds |
| [S3AP Performance](s3ap-performance-considerations.md) | Throughput design guidance |
| [Local Testing](local-testing-quick-start.md) | sam local + pytest setup |

### 3. ファイルポータル

利用者にブラウザから使わせる構成。ドキュメントが最も多い領域。

| Document | Purpose |
|----------|---------|
| **[Portal User Guide (EN)](en/portal-user-guide.md)** / [(JA)](ja/portal-user-guide.md) | For someone who signs in and uses the portal: sign-in, browsing, previewing, downloading, and **using it on a phone**. Also in ko / zh-CN / zh-TW / fr / de / es |
| **[Phone walkthrough (EN)](en/portal-mobile-guide.md)** / [(JA)](ja/portal-mobile-guide.md) | The same portal on a phone, one screenshot per step: sign-in, the drawer, row actions, bulk selection, upload, AI, snapshots, language and theme |
| [Portal Implementation Guide](../solutions/amplify-portal/docs/IMPLEMENTATION.md) | Portal architecture, config, component structure, modification log |
| [Portal UI Contributor Guide (JA)](../solutions/amplify-portal/docs/CONTRIBUTING-UI.md) / [(EN)](../solutions/amplify-portal/docs/CONTRIBUTING-UI.en.md) | Adding a feature or changing a screen: the dispatch contract and how to add an action, scoping and query keys, i18n and theming, irreversible operations, the gates to pass |
| [Admin Demo Guide (EN)](en/admin-resource-management-demo.md) | 26 admin + user demo scenarios |
| [管理者向けリソース管理 デモガイド (JA)](ja/admin-resource-management-demo.md) | 同 26 シナリオの日本語版 |
| [Portal Verification Results (EN)](../solutions/amplify-portal/docs/verification-results.en.md) | What is Live E2E vs live-read vs tests-only vs DemoMode, per feature |
| [ポータル検証結果 (JA)](../solutions/amplify-portal/docs/verification-results.md) | 機能ごとの検証区分（実機 E2E / 読み取り / テストのみ / DemoMode）と、未実行の書き込み操作の分類 |
| [FlexGroup Rebalance Measurements (EN)](../solutions/amplify-portal/docs/flexgroup-rebalance-verification.en.md) | Capacity rebalancing run end to end: the two runtime bounds absent from the API reference, the states ONTAP returns and does not document, and what a run with nothing to move looks like |
| [FlexGroup 容量リバランスの実測記録 (JA)](../solutions/amplify-portal/docs/flexgroup-rebalance-verification.md) | 容量リバランスの一巡。API リファレンスに無い 2 つの実行時間制約、未記載のボリューム状態、移動対象が無い実行の見え方 |
| [Write Verification Plan (EN)](../solutions/amplify-portal/docs/write-verification-plan.en.md) | Prerequisites, impact and rollback for the writes not yet run, plus the operations that reach the shared environment |
| [書き込み操作の検証計画 (JA)](../solutions/amplify-portal/docs/write-verification-plan.md) | 未実行の書き込み操作の前提・影響・戻し方。共有環境に影響が及ぶ操作の一覧 |
| [Identity & Visibility Measurements (EN)](en/portal-identity-verification-results.md) | Which files a signed-in portal user reaches: identity-only controlled experiments over S3 Access Points, what a presigned URL executes as, owner and mode as NFS sees them, WINDOWS-type identity, and the documented pitfalls this corrects |
| [identity と可視範囲の実測記録 (JA)](ja/portal-identity-verification-results.md) | サインインした利用者がどのファイルに届くか。identity だけを変えた対照実験、presigned URL が実行される identity、NFS 側から見た所有者と mode、WINDOWS タイプ、既存の罠の記述の訂正 |
| [Portal Getting Started](../solutions/amplify-portal/docs/GETTING-STARTED.md) | First deploy of the portal |
| [ONTAP Connection Guide](../solutions/amplify-portal/docs/ONTAP-CONNECTION-GUIDE.md) | VPC, secret and management LIF wiring — start with `make ontap-preflight` when a panel has no data |
| [Handover & Support Guide](../solutions/amplify-portal/docs/portal-handover-guide.md) | After the deploy: the three things to send a user, where every value is managed, and a reverse index from what the user said to what to check |
| [Portal Tabs Guide](../solutions/amplify-portal/docs/portal-tabs-guide.md) | What each sidebar section does |
| [Thumbnail Design (JA)](../solutions/amplify-portal/docs/thumbnail-design.md) / [(EN)](../solutions/amplify-portal/docs/thumbnail-design.en.md) | Why file-list thumbnails are generated in the backend, and what is not generated |
| [Admin Capability Map (JA)](../solutions/amplify-portal/docs/admin-capability-map.md) / [(EN)](../solutions/amplify-portal/docs/admin-capability-map.en.md) | What each reachable interface covers (AWS console / FSx API, ONTAP CLI, ONTAP REST API) and what this portal implements |
| [Resource Management Demo Guide (JA)](../solutions/amplify-portal/docs/resource-management-demo-guide.md) / [(EN)](../solutions/amplify-portal/docs/resource-management-demo-guide.en.md) | Panel-by-panel walkthrough |
| [AI Agent Demo Guide (JA)](../solutions/amplify-portal/docs/ai-agent-demo-guide.md) / [(EN)](../solutions/amplify-portal/docs/ai-agent-demo-guide.en.md) | Agent chat, directory and teams |
| [Amplify Gen2 CDK Patterns](../solutions/amplify-portal/docs/amplify-gen2-cdk-patterns.md) | Cross-stack data sources, VPC Lambda deploy cost, escape hatches |
| [Portal Cleanup Guide](../solutions/amplify-portal/docs/cleanup-guide.md) | Tearing the sandbox and its resources down |
| [AppSync Auth Troubleshooting](../solutions/amplify-portal/docs/TROUBLESHOOTING-APPSYNC-AUTH.md) | When Cognito group authorization fails |
| [File Portal UI Options](file-portal-amplify-gen2.md) | Amplify Gen2 / Nextcloud / Custom Build comparison, selection guide, implementation roadmap |
| [Nextcloud External Storage Setup](nextcloud-external-storage-s3ap.md) | Nextcloud + FSx for ONTAP S3 AP step-by-step configuration |
| [PoC → Production Guide (EN)](en/portal-poc-to-production.md) | DemoMode → production FSx for ONTAP connectivity migration checklist |
| [PoC → 本番移行ガイド (JA)](ja/portal-poc-to-production.md) | DemoMode から本番接続への移行手順（ネットワーク/認証/シークレット/監査/コスト） |
| [Scaling Guide (EN)](en/portal-scaling-guide.md) | Capacity planning, throughput sharing, QoS, component scaling, growth estimation |
| [スケーリングガイド (JA)](ja/portal-scaling-guide.md) | キャパシティプランニング、スループット共有、QoS、スケーリング特性 |
| [Accessibility Statement](en/portal-accessibility.md) | ARIA, keyboard navigation, screen reader compatibility, WCAG 2.1 AA note |

### 4. 実測記録

何をどこまで実機で確認したか。数値の出典。

| Document | Purpose |
|----------|---------|
| [監査ログボリューム — コンソールでの操作ポイント (JA)](ja/snaplock-audit-log-console-guardrails.md) | 実画面 3 枚。作成画面の警告が「ボリュームまで」で SVM とファイルシステムに触れないこと、保持期間の 3 欄が WORM ファイル用で監査ログの指定欄が無いこと、詰まった後に読むべきは `ライフサイクル移行メッセージ` であること、満了日時の読み方、2 つのフィールドの役割 |
| [Audit log volumes — console operating points (EN)](en/snaplock-audit-log-console-guardrails.md) | English version: what the console warning covers and does not, the three retention fields, the one field that carries the reason |

### 5. 移行する

既存のファイルサーバー、SaaS、AWS 以外のクラウドストレージから持ってくる。

| Document | Purpose |
|----------|---------|
| [SMB ACL Migration via Backup Operators](smb-acl-migration-backup-operators.md) | Windows file server → FSx for ONTAP with ACLs the copy account cannot read (`SeBackupPrivilege`/`SeRestorePrivilege`, robocopy `/B`, DataSync) |
| [SaaS・オンプレ・他クラウド → FSx for ONTAP 移行と連携 (JA)](ja/saas-to-fsx-ontap-migration.md) | コラボレーション SaaS、オンプレの Windows ファイルサーバー / NAS、AWS 以外のクラウドストレージからの移行。**今の構成の値をどのパラメータに入れるかの対応表**。DataSync が扱える群と扱えない群の判定、コラボレーション SaaS のテナント単位 管理者 API、権限・ネイティブ形式・付随データの写像、Nextcloud の `urn:oid` 罠、Bedrock KB による非移行の連携 |
| [Migration and integration from SaaS, on-premises and other clouds (EN)](en/saas-to-fsx-ontap-migration.md) | English version: the group test for DataSync coverage, tenant-wide admin APIs, the three mappings, the no-migration path, and **which parameter each existing value goes into** |

### 6. つなぐ

AgentCore / MCP / ワークショップ教材との接続。

| Document | Purpose |
|----------|---------|
| [Workshop EDA Integration Guide](workshop-eda-integration.md) | AWS Workshop modules mapped to UC patterns (EDA scenarios, Athena, Glue, AgentCore, Quick) |
| [Quick Desktop MCP Setup](quick-desktop-mcp-setup.md) | AgentCore MCP Gateway + Quick Desktop E2E setup (Import method, IaC, lessons learned) |
| [AgentCore MCP Demo Guide](demo-agentcore-mcp-quick-desktop.md) | E2E demo with screenshots: list_files, read_file, search_files results |
| [AgentCore MCP Remaining Issues](agentcore-mcp-remaining-issues.md) | Known issues tracker: Web UI bug, Desktop persistence, CUSTOM_JWT 403 |
| [AgentCore MCP Tools Reference](agentcore-mcp-tools.md) | Lambda tool definitions (list/read/search), input/output schemas, IAM policy |

### 7. AWS への機能要望

現状できないことと、要望として提出した内容。

| Document | Purpose |
|----------|---------|
| [SnapLock Audit Log Retention FR (JA)](aws-feature-requests/snaplock-audit-log-retention.md) | SL-1〜SL-3: 監査ログ保持期間の指定手段、無言で失敗する `DeleteVolume`、`AuditLogVolume` の表示と実態の不一致 |
| [SnapLock Audit Log Retention FR (EN)](aws-feature-requests/snaplock-audit-log-retention.en.md) | English version of SL-1 to SL-3 |
| [SaaS Gap Analysis (JA)](aws-feature-requests/file-portal-service-gap.md) | 15 SaaS 比較, AI エージェント動向, プロトコルアクセシビリティ |
| [SaaS Gap Analysis (EN)](aws-feature-requests/file-portal-service-gap.en.md) | English version of gap matrix + feature requests |
| [Lambda / HealthOmics S3 AP Gaps (JA)](aws-feature-requests/lambda-healthomics-s3ap-gaps.md) | FR-5/6/7: Lambda セルフマネージドコードストレージ・AWS HealthOmics と FSx for ONTAP S3 AP の統合ギャップ、AWS Support 提出用テキスト |
| [Lambda / HealthOmics S3 AP Gaps (EN)](aws-feature-requests/lambda-healthomics-s3ap-gaps.en.md) | English version: integration assessment, requested behavior, workaround architectures |

### 8. リファレンス

個別の仕様・制約・設計判断。

| Document | Purpose |
|----------|---------|
| [ONTAP Integration Notes](ontap-integration-notes.md) | NAS coexistence, identity, data protection, OT |
| [S3 Bucket User Guide](s3-bucket-user-guide.md) | Standard S3 vs FSx for ONTAP S3 AP differences |
| [Bedrock Inference Profiles](bedrock-inference-profiles.md) | Nova/Claude on-demand requirement, IAM (foundation-model + inference-profile), data residency, CI enforcement |
| [AD-Joined SVM S3 AP Prerequisites](en/ad-joined-svm-s3ap-prerequisites.md) | AD DC reachability, Internet-origin AP + VPC-external Lambda, same-account policy |
| [KNFSD + S3 AP Dual-Path Architecture](knfsd-s3ap-dual-path-architecture.md) | KNFSD File Cache + S3 AP complementary access for EDA/VFX/HPC/Genomics/Finance/Weather/Energy |
| [Tamperproof Snapshot Design](tamperproof-snapshot-design.md) | 3-layer design (volume enable / policy retention / individual lock), irreversibility rules, operation patterns |
| [構成図インデックス (JA)](architecture-diagrams.md) | 全 13 図のライト / ダーク両テーマ一覧、命名規則、再生成手順 |
| [Architecture Diagram Index (EN)](architecture-diagrams.en.md) | All 13 figures in light / dark, naming convention, regeneration steps |
