# FSx for ONTAP S3 Access Points — Serverless Patterns

![tests](https://img.shields.io/badge/tests-2%2C162%2B%20passed-brightgreen) ![cfn-lint](https://img.shields.io/badge/cfn--lint-0%20errors-brightgreen) ![ruff](https://img.shields.io/badge/ruff-0%20errors-brightgreen) ![region](https://img.shields.io/badge/verified-ap--northeast--1-blue)

🌐 **Language / 言語**: 日本語 | [English](README.en.md) | [한국어](README.ko.md) | [简体中文](README.zh-CN.md) | [繁體中文](README.zh-TW.md) | [Français](README.fr.md) | [Deutsch](README.de.md) | [Español](README.es.md)

---

> FSx for ONTAP 上のエンタープライズ NAS データを、**データコピーなしに** S3 API 経由でサーバーレス処理する **パターン**のリファレンス実装集です。
>
> 28 業界別 UC + 7 Operations (OPS) + 10 FlexCache/FlexClone/SnapMirror + GenAI + SAP + HA 監視 + Event-Driven + Edge 配信 + ファイルポータル UI

| | |
|---|---|
| ![Amplify Gen2 ポータル](solutions/amplify-portal/docs/screenshots/portal-sidebar-layout.png) | ![Nextcloud External Storage](solutions/nextcloud-test/docs/screenshots/nextcloud-files-view.png) |
| *Amplify Gen2: ファイルブラウズ・AI 処理・ストレージ管理・データ保護を統合* | *Nextcloud: S3 AP 経由で NAS ファイルをブラウザから閲覧・共有* |

---

## はじめる

初めての方は **[はじめに読む — 前提の確認から後片付けまでの順序](docs/ja/start-here.md)**（[English](docs/en/start-here.md)）から。前提の確認 → パラメータ → デプロイ → 動作確認 → 後片付けの 5 段を、各段で読むものと打つコマンドだけで示しています。目的が決まっている場合は下の表から直接進んでください。

| やりたいこと | ガイド | 所要時間 |
|---|---|---|
| FSx なしでデモを試す | [Demo Mode Guide](docs/demo-mode-guide.md) | 5 分 |
| 構成図を見る（ライト / ダーク） | [構成図インデックス](docs/architecture-diagrams.md) | 5 分 |
| S3 AP のディレクトリ設計・性能特性を理解する | [設計考慮事項](docs/design-considerations.md) | 15 分 |
| ストレージ方式を比較する（S3 AP / EFS / NFS / DataSync）| [代替アーキテクチャ比較](docs/comparison-alternatives.md) | 15 分 |
| パターンを AWS にデプロイ | [Deployment Guide](docs/guides/deployment-guide.md) | 30 分 |
| 自分のワークロードに合うパターンを探す | [Pattern Selection Guide](docs/pattern-selection-guide.md) | 15 分 |
| コストを見積もる | [Cost Calculator](docs/cost-calculator.md) | 5 分 |
| ハンズオン Lab 環境を構築 | [Hands-on Lab IaC](infrastructure/handson-lab/) | 60 分 |
| 他端末でポータルのデモをする（URL とアカウントの払い出し） | [ポータル引き渡しガイド](solutions/amplify-portal/docs/portal-handover-guide.md) | 15 分 |

### ファイルポータル — 役割ごとの入口

Web UI からファイルを閲覧・処理する場合の動線です。まず
[UI の選択肢（Amplify Gen2 / Nextcloud / カスタム）](docs/file-portal-amplify-gen2.md)
で方式を決め、決まっている場合は以下から自分の役割のガイドに進んでください。

| 役割 | 最初に読むもの | 続き | 所要時間 |
|---|---|---|---|
| **利用者**（招待されて使う） | [ユーザーガイド (JA)](docs/ja/portal-user-guide.md) / [EN](docs/en/portal-user-guide.md) | [スマートフォン](docs/ja/portal-mobile-guide.md) / [早見表](docs/ja/portal-quick-reference.md) / [セクション構成](solutions/amplify-portal/docs/portal-tabs-guide.md) / [アクセシビリティ](docs/ja/portal-accessibility.md) | 10 分 |
| **インフラ担当**（デプロイ・運用） | [Getting Started](solutions/amplify-portal/docs/GETTING-STARTED.md) | [Deployment Runbook (JA)](docs/ja/portal-deployment-runbook.md) / [EN](docs/en/portal-deployment-runbook.md) / [ONTAP 接続](solutions/amplify-portal/docs/ONTAP-CONNECTION-GUIDE.md) / [認可設計](docs/ja/portal-authorization-design.md) / [引き渡し](solutions/amplify-portal/docs/portal-handover-guide.md) / [クリーンアップ](solutions/amplify-portal/docs/cleanup-guide.md) | 15 分 |
| **Amplify 開発者**（拡張する） | [ポータル UI を拡張する](solutions/amplify-portal/docs/CONTRIBUTING-UI.md) | [Gen2 + CDK 設計判断](solutions/amplify-portal/docs/amplify-gen2-cdk-patterns.md) / [実装ガイド](solutions/amplify-portal/docs/IMPLEMENTATION.md) / [CDK 品質ゲート](docs/agent/portal-cdk-quality-gates.md) / [8 言語 UI](docs/agent/portal-i18n.md) | 20 分 |
| **評価する**（まず動きを見たい） | [Portal Demo Guide (JA)](docs/ja/portal-demo-guide.md) / [EN](docs/en/portal-demo-guide.md) | [検証結果（どこまで実機確認済みか）](solutions/amplify-portal/docs/verification-results.md) / [PoC から本番へ](docs/ja/portal-poc-to-production.md) | 5 分 |

> 全ガイドの一覧は [ファイルポータル UI の選択肢 — 読者別の実装ガイド](docs/file-portal-amplify-gen2.md#すでに-amplify-gen2-に決めている場合--読者別の実装ガイド) にあります。

---

<details>
<summary><strong>📂 全パターン一覧（クリックで展開）</strong></summary>

### 業界別ユースケース (UC1-UC28 + SAP)

| # | ディレクトリ | 業界 | 概要 |
|---|---|---|---|
| UC1 | [`legal-compliance/`](solutions/industry/legal-compliance/) | 法務 | NTFS ACL 監査・コンプライアンスレポート |
| UC2 | [`financial-idp/`](solutions/industry/financial-idp/) | 金融 | 帳票 OCR・エンティティ抽出 |
| UC3 | [`manufacturing-analytics/`](solutions/industry/manufacturing-analytics/) | 製造 | IoT センサー・品質検査画像分析 |
| UC4 | [`media-vfx/`](solutions/industry/media-vfx/) | メディア | VFX レンダリング品質チェック |
| UC5 | [`healthcare-dicom/`](solutions/industry/healthcare-dicom/) | 医療 | DICOM 匿名化 |
| UC6 | [`semiconductor-eda/`](solutions/industry/semiconductor-eda/) | 半導体 | GDS/OASIS バリデーション |
| UC7 | [`genomics-pipeline/`](solutions/industry/genomics-pipeline/) | ゲノミクス | FASTQ/VCF 品質チェック |
| UC8 | [`energy-seismic/`](solutions/industry/energy-seismic/) | エネルギー | SEG-Y 地震探査データ解析 |
| UC9 | [`autonomous-driving/`](solutions/industry/autonomous-driving/) | 自動運転 | 映像/LiDAR 前処理 |
| UC10 | [`construction-bim/`](solutions/industry/construction-bim/) | 建設 | BIM モデル管理 |
| UC11 | [`retail-catalog/`](solutions/industry/retail-catalog/) | 小売 | 商品画像タグ付け |
| UC12 | [`logistics-ocr/`](solutions/industry/logistics-ocr/) | 物流 | 配送伝票 OCR |
| UC13 | [`education-research/`](solutions/industry/education-research/) | 教育 | 論文分類・引用分析 |
| UC14 | [`insurance-claims/`](solutions/industry/insurance-claims/) | 保険 | 損害査定 |
| UC15 | [`defense-satellite/`](solutions/industry/defense-satellite/) | 防衛 | 衛星画像解析 |
| UC16 | [`government-archives/`](solutions/industry/government-archives/) | 政府 | 公文書・FOIA |
| UC17 | [`smart-city-geospatial/`](solutions/industry/smart-city-geospatial/) | スマートシティ | 地理空間データ |
| UC18 | [`telecom-network-analytics/`](solutions/industry/telecom-network-analytics/) | 通信 | CDR/ネットワークログ分析 |
| UC19 | [`adtech-creative-management/`](solutions/industry/adtech-creative-management/) | 広告 | クリエイティブ管理 |
| UC20 | [`travel-document-processing/`](solutions/industry/travel-document-processing/) | 旅行 | 予約文書処理 |
| UC21 | [`agri-food-traceability/`](solutions/industry/agri-food-traceability/) | 農業・食品 | トレーサビリティ |
| UC22 | [`transportation-maintenance/`](solutions/industry/transportation-maintenance/) | 運輸 | 設備点検・保守 |
| UC23 | [`sustainability-esg-reporting/`](solutions/industry/sustainability-esg-reporting/) | ESG | メトリクス抽出 |
| UC24 | [`nonprofit-grant-management/`](solutions/industry/nonprofit-grant-management/) | NPO | 助成金管理 |
| UC25 | [`utilities-asset-inspection/`](solutions/industry/utilities-asset-inspection/) | 電力 | ドローン/SCADA 分析 |
| UC26 | [`real-estate-portfolio/`](solutions/industry/real-estate-portfolio/) | 不動産 | 物件画像・契約書 |
| UC27 | [`hr-document-screening/`](solutions/industry/hr-document-screening/) | HR | 履歴書スクリーニング |
| UC28 | [`chemical-sds-management/`](solutions/industry/chemical-sds-management/) | 化学 | SDS・ラボノート |
| SAP | [`sap/erp-adjacent/`](solutions/sap/erp-adjacent/) | SAP/ERP | IDoc・EDI 処理 |

### FlexCache / FlexClone / SnapMirror (FC1-FC10)

| # | ディレクトリ | パターン |
|---|---|---|
| FC1 | [`flexcache/anycast-dr/`](solutions/flexcache/anycast-dr/) | AnyCast / DR フェイルオーバー |
| FC2 | [`flexcache/dynamic-render-workflow/`](solutions/flexcache/dynamic-render-workflow/) | ジョブ単位 FlexCache 動的管理 |
| FC3 | [`flexcache/rag-enterprise-files/`](solutions/flexcache/rag-enterprise-files/) | Permission-aware RAG |
| FC4 | [`flexcache/automotive-cae/`](solutions/flexcache/automotive-cae/) | CAE シミュレーション分析 |
| FC5 | [`flexcache/life-sciences-research/`](solutions/flexcache/life-sciences-research/) | 研究データ分類 |
| FC6 | [`flexcache/gaming-build-pipeline/`](solutions/flexcache/gaming-build-pipeline/) | ゲームアセット品質チェック |
| FC7 | [`flexcache/devops-cicd/`](solutions/flexcache/devops-cicd/) | FlexClone Dev/Test & CI/CD |
| FC8 | [`flexcache/same-region-s3ap/`](solutions/flexcache/same-region-s3ap/) | S3 AP + FlexCache 同一リージョン読み取り加速 |
| FC9 | [`flexcache/cross-region-s3ap/`](solutions/flexcache/cross-region-s3ap/) | S3 AP + FlexCache クロスリージョン配信（<3 秒） |
| FC10 | [`flexcache/snapmirror-cross-region-dr/`](solutions/flexcache/snapmirror-cross-region-dr/) | S3 AP + SnapMirror クロスリージョン DR（RTO ~3 分） |

### GenAI / HA / Event-Driven / Edge / File Portal

| ディレクトリ | 概要 |
|---|---|
| [`genai/kb-selfservice-curation/`](solutions/genai/kb-selfservice-curation/) | Bedrock KB セルフサービス運用 |
| [`genai/quick-agentic-workspace/`](solutions/genai/quick-agentic-workspace/) | エージェント型ワークスペース |
| [`ha/lifekeeper-monitoring/`](solutions/ha/lifekeeper-monitoring/) | HA LifeKeeper AI 監視 |
| [`event-driven/fpolicy/`](solutions/event-driven/fpolicy/) | FPolicy イベント駆動パイプライン |
| [`edge/content-delivery/`](solutions/edge/content-delivery/) | CDN/エッジ配信（ベンダー非依存） |
| [`amplify-portal/`](solutions/amplify-portal/) | ファイルポータル UI（Amplify Gen2） |
| [`nextcloud-test/`](solutions/nextcloud-test/) | ファイルポータル UI（Nextcloud Docker） |

### データライフサイクル
| ディレクトリ | 概要 |
|---|---|
| [`data-lifecycle/archive-verify-delete/`](solutions/data-lifecycle/archive-verify-delete/) | アーカイブレス（アーカイブしたデータの所在やリソースを利用者が意識しなくてよくする考え方）の実装。アクセス頻度の低いファイルを S3 Glacier 系のバケットへコピーし、整合性チェックと承認の後にボリュームから取り除く。別の処理として、S3 のデータを FSx for ONTAP のボリュームへファイルとして取り込み、アクセス権限と監査ログの下に置く取り込み処理も、同じ AWS SAM テンプレートで持つ。取り除いたファイルは元のパスで開けず、戻すには数分から 48 時間の待ちが要る |

### インフラ・共通

| ディレクトリ | 概要 |
|---|---|
| [`shared/`](shared/) | 共通 Python モジュール（S3ApHelper, OntapClient, Observability） |
| [`operations/`](operations/) | 運用最適化 7 パターン（容量/効率/ティアリング/スナップショット/コスト/QoS/ONTAP カタログ） |
| [`infrastructure/handson-lab/`](infrastructure/handson-lab/) | ハンズオン Lab IaC（VPC/AD/FSx/EC2/S3AP） |
| [`infrastructure/s3ap-data-collection/`](infrastructure/s3ap-data-collection/) | S3 AP データ収集インフラ（設計 TIPS 組込テンプレート） |
| [`docs/`](docs/) | 設計ガイド・ベンチマーク（40+ ドキュメント） |
| [`scripts/`](scripts/) | デプロイ・ベンチマーク・ユーティリティ |
| [`.github/workflows/`](.github/workflows/) | CI（lint → test → security → report）とガードレール検査。デプロイは行わない |

</details>

---

## アーキテクチャ

```
EventBridge Scheduler (定期実行)
  └→ Step Functions State Machine
      ├→ Discovery Lambda: S3 AP からファイル一覧取得
      ├→ Map State (並列): 各ファイルを AI/ML で処理
      └→ Report Lambda: 結果レポート → SNS 通知
```

全パターンが共有する基本フロー。AI/ML サービス（Bedrock, Textract, Comprehend, Rekognition）は UC ごとに異なります。

<details>
<summary><strong>Mermaid 図で見る（クリックで展開）</strong></summary>

```mermaid
graph TB
    EBS[EventBridge Scheduler] --> SFN[Step Functions]
    SFN --> DL[Discovery Lambda<br/>S3 AP ListObjectsV2]
    SFN --> PL[Processing Lambda<br/>AI/ML 処理]
    SFN --> RL[Report Lambda<br/>通知]
    DL --> S3AP[S3 Access Point]
    PL --> S3AP
    S3AP --> FSXN[FSx for ONTAP Volume]
    PL --> AI[Bedrock / Textract /<br/>Comprehend / Rekognition]
```

</details>

<details>
<summary><strong>カテゴリ別アーキテクチャ（FlexCache, GenAI, HA, Event-Driven, Edge）</strong></summary>

各カテゴリの詳細なアーキテクチャ図:
- [FlexCache / FlexClone](docs/industry-workload-mapping.md)
- [GenAI (Bedrock KB / Agentic)](solutions/genai/kb-selfservice-curation/docs/architecture.md)
- [HA LifeKeeper Monitoring](solutions/ha/lifekeeper-monitoring/README.md)
- [Event-Driven FPolicy](solutions/event-driven/fpolicy/README.md)
- [Edge / CDN](solutions/edge/content-delivery/docs/architecture.md)
- [File Portal (Amplify Gen2)](solutions/amplify-portal/README.md)

</details>

---

<details>
<summary><strong>📖 ドキュメントガイド（セキュリティ・運用・設計）</strong></summary>

### ファイルポータル

| ドキュメント | 内容 |
|---|---|
| **[ユーザーガイド (JA)](docs/ja/portal-user-guide.md) / [EN](docs/en/portal-user-guide.md)** | 招待された利用者向け。サインイン、閲覧、プレビュー、ダウンロード、**スマートフォンでの利用**。ko / zh-CN / zh-TW / fr / de / es もあり |
| [Portal Demo Guide (JA)](docs/ja/portal-demo-guide.md) / [EN](docs/en/portal-demo-guide.md) | スクリーンショット付きデモフロー (15 分) |
| [Deployment Runbook (JA)](docs/ja/portal-deployment-runbook.md) / [EN](docs/en/portal-deployment-runbook.md) | デプロイ・削除の運用手順 + トラブルシューティング |
| [Portal Authorization Design (JA)](docs/ja/portal-authorization-design.md) / [EN](docs/en/portal-authorization-design.md) | RBAC 設計 (Viewer/Contributor/Storage Admin/Auditor) |
| [File Portal UI Options](docs/file-portal-amplify-gen2.md) | Amplify / Nextcloud / Custom Build の選び方 |
| [構成図インデックス (JA)](docs/architecture-diagrams.md) / [EN](docs/architecture-diagrams.en.md) | 全 13 図の一覧（ライトテーマ = 既定 / ダークテーマ） |
| [Portal README](solutions/amplify-portal/README.md) | セットアップ全手順 + Known Pitfalls |

### セキュリティ・データ保護

| ドキュメント | 内容 |
|---|---|
| [S3 AP Authorization Model (JA)](docs/s3ap-authorization-model.md) / [EN](docs/s3ap-authorization-model.en.md) | IAM + File System Identity の二重認可モデル |
| [SaaS Gap Analysis (JA)](docs/aws-feature-requests/file-portal-service-gap.md) / [EN](docs/aws-feature-requests/file-portal-service-gap.en.md) | 15 SaaS との機能比較 + プロトコルアクセシビリティ |
| [AD-Joined SVM Prerequisites](docs/en/ad-joined-svm-s3ap-prerequisites.md) | AD 連携 S3 AP の前提条件と制約 |
| [Incident Response Playbook](docs/incident-response-playbook.md) | セキュリティインシデント対応手順 |

### S3 AP 技術詳細

| ドキュメント | 内容 |
|---|---|
| [S3AP Compatibility Notes](docs/s3ap-compatibility-notes.md) | API 互換性・Presigned URL・制約 |
| [S3AP Performance Considerations](docs/s3ap-performance-considerations.md) | スループット設計・FlexCache 活用 |
| [ONTAP Integration Notes](docs/ontap-integration-notes.md) | マルチプロトコル共存・ID マッピング |

### 運用

| ドキュメント | 内容 |
|---|---|
| [Demo Mode Guide](docs/demo-mode-guide.md) | FSx for ONTAP なしで検証する方法 |
| [Cost Calculator](docs/cost-calculator.md) | パターン別月額見積もり |
| [Local Testing Quick Start](docs/local-testing-quick-start.md) | ローカル pytest + sam local |

</details>

---

## S3 Access Point の主要制約

> この表は制約の一覧です。**それぞれをどう設計判断に翻訳するか**は [FSx for ONTAP Adoption Playbook](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook) 側にあります。

| 制約 | 回避策 |
|---|---|
| S3 Event Notifications 非対応 | EventBridge Scheduler ポーリング（FPolicy は AP 経由の書き込みを検知しない。実測 2026-08-26 / ONTAP 9.18.1P3D1） |
| オブジェクトサイズ上限 50 GB（単一 PutObject は 5 GB） | 5 GB 超は Multipart Upload で対応 |
| Athena 結果を S3AP に書き戻し不可 | 標準 S3 バケットに出力 |
| SSE-FSX のみ | ボリュームの KMS 設定で暗号化 |

詳細: [S3AP Compatibility Notes](docs/s3ap-compatibility-notes.md) | [Compatibility Matrix](https://github.com/Yoshiki0705/FSx-for-ONTAP-Lakehouse-Integrations/blob/main/docs/en/compatibility-matrix.md)

---

<details>
<summary><strong>📚 関連記事・リポジトリ</strong></summary>

### 記事シリーズ

dev.to では**シリーズを 2 つに分けています**。読者が違うためです（S3 AP はデータ処理パイプラインを
設計する人、ファイルポータルは利用者に Web UI を渡す人）。シリーズ名とタグの規約は
[dev.to シリーズ構成とタグ付けの規約](docs/devto-series-cleanup-guide.md) にあります。

#### シリーズ 1: FSx for ONTAP S3 Access Points（サーバーレスパターン集）

| トピック | 日本語 | English |
|---|---|---|
| 42 パターンの出発点 | [はてなブログ](https://hakobiya.hatenablog.com/entry/fsxn-s3ap-serverless-part1-introduction) | [dev.to](https://dev.to/aws-builders/industry-specific-serverless-automation-patterns-with-fsx-for-ontap-s3-access-points-3e0a) |
| 本番アーキテクチャ | [はてなブログ](https://hakobiya.hatenablog.com/entry/fsxn-s3ap-serverless-part2-production-architecture) | — |
| 運用ベースライン | [はてなブログ](https://hakobiya.hatenablog.com/entry/fsxn-s3ap-serverless-part3-operational-baseline) | [dev.to](https://dev.to/aws-builders/production-rollout-vpc-endpoint-auto-detection-and-the-cdk-no-go-fsx-for-ontap-s3-access-3lni) |
| FPolicy Event-Driven | [はてなブログ](https://hakobiya.hatenablog.com/entry/fsxn-s3ap-serverless-part4-event-driven-fpolicy) | [dev.to](https://dev.to/aws-builders/fpolicy-event-driven-pipeline-multi-account-stacksets-and-cost-optimization-fsx-for-ontap-s3-5bd6) |
| 28 業種パターン | [はてなブログ](https://hakobiya.hatenablog.com/entry/fsxn-s3ap-serverless-part5-field-ready-28-patterns) | [dev.to](https://dev.to/aws-builders/from-serverless-patterns-to-field-ready-reference-architecture-fsx-for-ontap-s3-access-points-dhj) |
| GenAI 統合 | [はてなブログ](https://hakobiya.hatenablog.com/entry/fsxn-s3ap-serverless-part6-genai-42-patterns) | — |

#### シリーズ 2: FSx for ONTAP File Portal（ファイルポータル）

全 7 回。記事と出典の対応は [ファイルポータル記事シリーズ (JA)](docs/devto-file-portal-series.md) / [EN](docs/devto-file-portal-series.en.md) にあります。

| トピック | 日本語 | English |
|---|---|---|
| ブラウザからの到達 | [Hatena](https://hakobiya.hatenablog.com/entry/fsxn-file-portal-1-browser-access) | [dev.to](https://dev.to/aws-builders/adding-a-file-portal-to-fsx-for-ontap-s3-access-points-choosing-between-amplify-gen2-and-887) |
| ランサムウェア対応と WORM 保持 | [Hatena](https://hakobiya.hatenablog.com/entry/fsxn-file-portal-2-ransomware-worm) | [dev.to](https://dev.to/aws-builders/embedding-storage-operations-into-a-file-portal-from-arpai-incident-response-to-regulatory-1oih) |
| AI エージェント統合 | [Hatena](https://hakobiya.hatenablog.com/entry/fsxn-file-portal-3-ai-agent-mcp) | [dev.to](https://dev.to/aws-builders/embedding-ai-agents-into-a-file-portal-from-agentcore-mcp-to-multi-agent-teams-part-3-19m1) |
| 運用操作の委譲と記録 | [Hatena](https://hakobiya.hatenablog.com/entry/fsxn-file-portal-4-storage-operations) | [dev.to](https://dev.to/aws-builders/putting-fsx-for-ontap-operations-on-a-file-portal-on-aws-182-actions-and-the-design-of-425g) |
| 実機で止められたもの | [Hatena](https://hakobiya.hatenablog.com/entry/fsxn-file-portal-5-what-only-the-cluster-tells-you) | [dev.to](https://dev.to/aws-builders/what-i-learned-driving-fsx-for-ontap-from-a-file-portal-on-aws-flexgroup-creation-capacity-3gkd) |
| ONTAP 機能の到達範囲 | [Hatena](https://hakobiya.hatenablog.com/entry/fsxn-file-portal-6-outside-the-portal) | [dev.to](https://dev.to/aws-builders/what-i-left-off-the-file-portal-on-aws-how-far-fsx-for-ontap-features-reach-and-the-work-handed-hk8) |
| 構築ツールの比較 | [Hatena](https://hakobiya.hatenablog.com/entry/fsxn-file-portal-7-nx-blocks-amplify-gen2) | [dev.to](https://dev.to/aws-builders/what-a-stack-deletion-leaves-behind-nx-plugin-for-aws-10-aws-blocks-and-amplify-gen-2-compared-10fg) |


### 関連リポジトリ

| リポジトリ | 概要 |
|---|---|
| [FSx-for-ONTAP-Adoption-Playbook](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook) | **判断の場所。** ストレージ方式・移行方式・監視経路の決定木。このリポジトリは「FSx for ONTAP に決まったあと」を扱うので、まだ決まっていない場合はこちらから |
| [FSx-for-ONTAP-App-Modernization-Patterns](https://github.com/Yoshiki0705/FSx-for-ONTAP-App-Modernization-Patterns/blob/main/docs/ja/stage-3-s3-access-points.md) | 段階 3 で、アプリケーションの処理の一部を FSx for ONTAP S3 Access Points 経由で AWS Lambda に移す（計画段階、未測定）。その先の処理パターンはこのリポジトリにある |
| [FSx-for-ONTAP-Observability-integrations](https://github.com/Yoshiki0705/FSx-for-ONTAP-Observability-integrations) | 可観測性統合 (ARP/AI 自動対応、メトリクス、アラート) |
| [FSx-for-ONTAP-Agentic-Access-Aware-RAG](https://github.com/Yoshiki0705/FSx-for-ONTAP-Agentic-Access-Aware-RAG) | アクセス制御対応の Agentic RAG（CDK + Amazon Bedrock） |
| [FSx-for-ONTAP-Lakehouse-Integrations](https://github.com/Yoshiki0705/FSx-for-ONTAP-Lakehouse-Integrations) | Lakehouse 統合（Databricks, Snowflake, Athena, Glue, EMR） |
| [S3-Burst-on-ONTAP-Files](https://github.com/Yoshiki0705/S3-Burst-on-ONTAP-Files) | S3 API で収集したデータを FSx for ONTAP 上で正本として管理し、FlexCache で NFS / SMB 拠点へ提供（スループット実測の出典） |
| [VMware-Migration-EC2-ONTAP](https://github.com/Yoshiki0705/VMware-Migration-EC2-ONTAP) | VMware → EC2 + FSx for ONTAP 移行 |

### AWS 公式リソース

| リソース | 概要 |
|---|---|
| [AWS Workshop: Amazon Quick + FSx for ONTAP S3 AP](https://catalog.us-east-1.prod.workshops.aws/workshops/9cd82e0b-8348-456b-932a-818b9e5825a1/en-US/08-quicksuite/61-setup) | Quick Suite と S3 AP 連携のハンズオン Lab |
| [AWS Storage Blog: AI-powered analytics on enterprise file data](https://aws.amazon.com/blogs/storage/enabling-ai-powered-analytics-on-enterprise-file-data-configuring-s3-access-points-for-amazon-fsx-for-netapp-ontap-with-active-directory/) | AD 構成の S3 AP + Amazon Quick 連携手順 |
| [Guidance: Scaling EDA on AWS](https://aws.amazon.com/solutions/guidance/scaling-electronic-design-automation-on-aws/) | 半導体 EDA ワークフローのクラウドスケーリング |
| [Semiconductor Design on AWS (Whitepaper)](https://docs.aws.amazon.com/whitepapers/latest/semiconductor-design-on-aws/semiconductor-design-on-aws.pdf) | 半導体設計ワークフローのリファレンスアーキテクチャ |

</details>

<details>
<summary><strong>🔧 開発者向け（テスト・コントリビュート）</strong></summary>

### セットアップ

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
```

### テスト

```bash
# ユニットテスト + プロパティベーステスト (1223 tests)
pytest shared/tests/ -v

# Amplify ポータル CDK ハーネス + コンポーネント (177 tests)
cd solutions/amplify-portal && npx vitest run

# S3 統合テスト (floci, 9 tests / 0.26s)
docker run -d -p 4566:4566 floci/floci:latest
pytest shared/tests/integration/ -v
docker stop floci-test

# Python リンター
ruff check . && ruff format --check .

# CloudFormation 検証
cfn-lint solutions/industry/*/template.yaml

# IAM ポリシー検証 (AWS 認証情報必要)
python scripts/validate-iam-policies.py solutions/industry/*/template.yaml
```

### CDK / IaC 品質ゲート (6 層防御)

| 層 | ツール | 検査対象 |
|:---:|------|---------|
| 1 | cfn-lint | テンプレート構文 |
| 2 | cdk-nag (AwsSolutionsChecks) | AWS コンプライアンス |
| 3 | gitleaks + zizmor | シークレット + Actions セキュリティ |
| 4 | IAM Access Analyzer | 過剰権限検知 |
| 5 | CDK ハーネステスト | 構造リグレッション |
| 6 | floci 統合テスト | S3 API 動作検証 |

詳細: [IaC Governance Patterns](solutions/amplify-portal/docs/iac-governance-patterns.md)

### 技術スタック

Python 3.13 | CloudFormation + SAM | Lambda (ARM64) | Step Functions | EventBridge | Bedrock / Textract / Comprehend / Rekognition | Secrets Manager | Athena + Glue | Amplify Gen2 (React + AppSync + Cognito) | cdk-nag | floci

### コントリビュート

Issue や Pull Request を歓迎します。[CONTRIBUTING.md](CONTRIBUTING.md) を参照してください。

</details>

---

## ライセンス

MIT — [LICENSE](LICENSE)

---

🌐 [日本語](README.md) | [English](README.en.md) | [한국어](README.ko.md) | [简体中文](README.zh-CN.md) | [繁體中文](README.zh-TW.md) | [Français](README.fr.md) | [Deutsch](README.de.md) | [Español](README.es.md)
