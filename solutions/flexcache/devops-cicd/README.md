# FC7: DevOps FlexClone + S3AP — Dev/Test データリフレッシュ & CI/CD パイプライン統合

🌐 **Language / 言語**: 日本語 | [English](README.en.md) | [한국어](README.ko.md) | [简体中文](README.zh-CN.md) | [繁體中文](README.zh-TW.md) | [Français](README.fr.md) | [Deutsch](README.de.md) | [Español](README.es.md)

📚 **ドキュメント**: [アーキテクチャ図](docs/architecture.md) | [デモガイド](docs/demo-guide.md)

## 概要

ONTAP FlexClone と S3 Access Points を組み合わせ、**本番データの即時コピーをサーバーレスでアクセス可能にする**自動化パターン。

EBS Volume Clones（[AWS Blog](https://aws.amazon.com/blogs/storage/accelerate-development-workflows-with-amazon-ebs-volume-clones/)）が提供する「即時コピー → 開発利用 → 自動削除」のワークフローを、FSx for ONTAP の FlexClone + S3 Access Points でさらに進化させる。

### EBS Volume Clones との比較

| 特性 | EBS Volume Clones | FlexClone + S3AP (本 UC) |
|------|-------------------|--------------------------|
| コピー速度 | 即時（秒単位） | 即時（メタデータのみ） |
| ストレージ効率 | フルコピー（容量消費） | **スペース効率（変更ブロックのみ）** |
| アクセス方法 | EC2 アタッチ必須 | **S3 API（サーバーレス）** |
| AZ 制約 | same-AZ のみ | **VPC 外 Lambda からもアクセス可能** |
| 自動クリーンアップ | 手動/カスタム | **TTL ベース自動削除** |
| CI/CD 統合 | カスタム実装 | **Step Functions ネイティブ** |

## アーキテクチャ

```mermaid
graph TD
    A[CI/CD Pipeline<br/>GitHub Actions / CodePipeline] -->|Start Execution| B[Step Functions]
    B --> C[Clone Manager Lambda]
    C -->|ONTAP REST API| D[FlexClone 作成]
    D --> E[S3AP Provisioner Lambda]
    E -->|S3AP 設定| F[S3 Access Point]
    F --> G[Test Orchestrator Lambda]
    G -->|S3 API via S3AP| H[テスト実行]
    H --> I[Cleanup Lambda]
    I -->|ONTAP REST API| J[FlexClone 削除]
    
    K[EventBridge Scheduler] -->|TTL Sweep| I
    L[SNS] <-->|通知| G
    M[S3 Bucket] <-->|結果保存| G
```

## ユースケース

### 1. Dev/Test データリフレッシュ（日次）

本番ボリュームの FlexClone を毎日作成し、開発チームに S3AP alias を提供。翌日のクローン作成前に前日分を自動削除。

```bash
# 手動トリガー例
aws stepfunctions start-execution \
  --state-machine-arn arn:aws:states:ap-northeast-1:ACCOUNT:stateMachine:DevTestRefresh \
  --input '{"source_volume": "production_data", "ttl_hours": 24, "requester": "dev-team"}'
```

### 2. CI/CD パイプラインテストデータ（オンデマンド）

PR マージや nightly build 時に自動トリガー。テスト完了後に即座にクリーンアップ。

```yaml
# GitHub Actions 統合例
- name: Provision test data
  run: |
    EXECUTION_ARN=$(aws stepfunctions start-execution \
      --state-machine-arn ${{ secrets.STATE_MACHINE_ARN }} \
      --input '{"source_volume": "testdata_master", "test_suite": "integration"}' \
      --query 'executionArn' --output text)
    # Wait for completion
    aws stepfunctions describe-execution --execution-arn $EXECUTION_ARN --query 'status'
```

### 3. DR テスト（週次/月次）

本番データのクローンで DR 手順を検証。本番に影響なし。

## デプロイ

```bash
# 前提: AWS SAM CLI が必要です。sam build がコードと共有レイヤーを自動でパッケージングします。
sam build

sam deploy \
  --stack-name devops-flexclone-cicd \
  --parameter-overrides \
    OntapManagementIp=10.0.1.100 \
    OntapSecretName=fsxn/ontap-credentials \
    SvmName=svm1 \
    SourceVolumeName=production_data \
    SimulationMode=true \
  --capabilities CAPABILITY_NAMED_IAM
```

> **注意**: `template.yaml` は SAM CLI（`sam build` + `sam deploy`）で使用します。
> `aws cloudformation deploy` コマンドで直接デプロイする場合は `template-deploy.yaml` を使用してください（Lambda zip ファイルの事前パッケージングと S3 アップロードが必要です）。

## 成功指標

| Outcome | Metric | Measurement | Human Review |
|---------|--------|-------------|--------------|
| データプロビジョニング時間短縮 | Clone 作成完了時間 | < 60 秒（メタデータのみ） | ✅ |
| ストレージ効率 | Clone 容量消費 | < 5% of source volume | ✅ |
| CI/CD パイプライン高速化 | テストデータ準備時間 | Snapshot 比 90%+ 短縮 | ✅ |
| 自動クリーンアップ率 | TTL 超過クローン削除率 | 100% | — |
| テスト信頼性 | 本番同等データでのテスト成功率 | > 95% | ✅ |

## 制約事項

- FlexClone は同一アグリゲート内で作成される（IOPS は親と共有）
- S3AP 経由の書き込みは最大 5 GB（テストデータの書き込みが必要な場合は NFS 経由）
- NetworkOrigin 設定により Lambda の VPC 配置要件が変わる（詳細は steering 参照）
- FlexClone split を実行すると独立ボリュームになる（スペース効率を失う）
- **FSx API 反映遅延（SM-VAL-009）**: FlexClone は ONTAP REST API で作成されるため、FSx API（`describe-volumes`）に反映されるまで ~30 分かかる。S3 AP アタッチ（`create-and-attach-s3-access-point`）は FSx API にボリュームが表示された後にのみ可能。自動化する場合は `describe-volumes` で `fsvol-*` が返されるまでポーリングするロジックを実装すること
- **ONTAP の資格情報なしで同じ流れを作るテンプレート**: クローンの作成、S3 Access Points の付与、TTL 後の削除を FSx API だけで行う [`infrastructure/fsx-native-data-management/clone-with-s3ap.yaml`](../../../infrastructure/fsx-native-data-management/README.md) がある（東京、1 GiB のクローンで 79〜110 秒、2 回の観測。[背景と実測](../../../docs/ja/fsx-ontap-2026-11-updates.md)）。このパターンの VPC 内 Lambda と ONTAP REST API の経路は、そのまま残る
- **AWS 側でクローンを作る経路**: Amazon FSx コンソールのボリューム作成画面でクローンを作ると、ボリュームはクリックの約 7 秒後に `describe-volumes` に現れ、S3 Access Points は約 93 秒で `AVAILABLE` になった（東京、第 1 世代、1 回の観測。[Hub のノート](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/blob/main/docs/ja/domains/data-utilization/notes/a-console-clone-attaches-s3-access-points-in-minutes.md)）。この経路が呼ぶ `CreateVolume` のクローンの指定（`CloneConfiguration`）は、2026-11-23 に公開され（[What's New](https://aws.amazon.com/about-aws/whats-new/2026/11/amazon-fsx-for-netapp-ontap-additional-resources/)）、botocore 1.44.10 と AWS CLI v2 2.42.2 以降、および CloudFormation の `AWS::FSx::Volume` から指定できる。クローンへの S3 Access Points のアタッチは、2026-11-24 時点のユーザーガイドと API リファレンスに記載がない。ONTAP REST API でクローンを作る自動化では、上のポーリングが引き続き必要

---

<!-- playbook-reading:start -->
## 本番に出す前に読むもの

デプロイしたあとに当たる制約を、どう設計判断に翻訳するかは [FSx for ONTAP Adoption Playbook](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook) 側にあります。同じ内容を 2 か所に置くと、更新が止まった側が更新された側より長く残るためです。

- [データ活用](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/tree/main/docs/ja/domains/data-utilization) — S3 Access Point 経由の制約（全パターン共通）
- [ブロックストレージ](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/tree/main/docs/ja/domains/block-storage) — このパターンで判断が集中するところ
- [構築](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/tree/main/docs/ja/playbooks/04-build) — 本番前に通す（全パターン共通）
<!-- playbook-reading:end -->
