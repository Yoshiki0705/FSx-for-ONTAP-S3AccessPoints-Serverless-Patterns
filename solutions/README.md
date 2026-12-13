# Solutions Directory / ソリューションディレクトリ

このディレクトリのパターンを、カテゴリ別に整理しています。「パターン数」は、CloudFormation / SAM のテンプレート（`template*.yaml`）を持つディレクトリの数で、2026-12 にディスクから数えた値です。合計は書きません。ファイルポータル（`amplify-portal/`、`nextcloud-test/`）と `storage-browser-demo/` は、この表に含めていません。

| カテゴリ | ディレクトリ | パターン数 | 概要 |
|---------|-------------|-----------|------|
| 🏭 Industry | [`industry/`](industry/) | 28 | UC1-UC28 業界別 AI/ML パターン |
| 🔧 SAP | [`sap/`](sap/) | 1 | SAP/ERP 連携パターン |
| ⚡ FlexCache | [`flexcache/`](flexcache/) | 10 | FlexCache/FlexClone 活用パターン |
| 🤖 GenAI | [`genai/`](genai/) | 4 | Bedrock KB / Agentic AI パターン |
| 🛡️ HA | [`ha/`](ha/) | 1 | 高可用性監視パターン (LifeKeeper) |
| 📡 Event-Driven | [`event-driven/`](event-driven/) | 2 | FPolicy イベント駆動パターン |
| 🌐 Edge | [`edge/`](edge/) | 2 | CDN / エッジ配信 + Amazon IVS VOD 配信パターン |
| 🗄 Data lifecycle | [`data-lifecycle/archive-verify-delete/`](data-lifecycle/archive-verify-delete/) | 1 | アーカイブレスの実装。S3 Glacier 系へのアーカイブ処理（整合性チェック、承認の後に取り除く）と、S3 のデータをファイルとして取り込み権限と監査の下に置く取り込み処理。取り除いたファイルは元のパスで開けず、戻すには数分から 48 時間の待ちが要る |

## パターン選択ガイド

→ [docs/pattern-selection-guide.md](../docs/pattern-selection-guide.md)

## 新規パターン追加

→ [CONTRIBUTING.md](../CONTRIBUTING.md#新規パターンの追加方法)

## 共通アーキテクチャ

全パターンは以下の共通基盤を使用:
- **データアクセス**: `shared/s3ap_helper.py` (FSx for ONTAP S3 AP)
- **可観測性**: `shared/observability.py` (EMF + X-Ray)
- **データ分類**: `shared/data_classification.py`
- **Human Review**: `shared/human_review.py`
- **エラーハンドリング**: `shared/exceptions.py`

各パターンの詳細は個別の README を参照してください。各 README の末尾に、そのパターンを本番に出す前に読む [FSx for ONTAP Adoption Playbook](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook) のモジュールが 3 つ挙がっています。
