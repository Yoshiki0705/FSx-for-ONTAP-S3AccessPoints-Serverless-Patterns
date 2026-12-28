# OPS3: Tiering Optimizer — FabricPool ティアリング最適化

🌐 **Language / 言語**: 日本語 | [English](README.en.md)

---

## 概要

FSx for ONTAP のボリュームティアリングポリシーを分析し、コールドデータの
Capacity Pool ティアへの最適な階層化を推奨するパターン。
ポリシー変更によるコスト削減額を事前に試算します。

**参考リンク**:
- [Volume data tiering (AWS Docs)](https://docs.aws.amazon.com/fsx/latest/ONTAPGuide/volume-data-tiering.html)
- [Best practices for enterprise deployments](https://docs.aws.amazon.com/prescriptive-guidance/latest/fsx-ontap-enterprise-deployment/best-practices.html)
- [How a customer reduced storage TCO by 28%](https://aws.amazon.com/blogs/storage/how-a-customer-reduced-storage-tco-by-28-with-amazon-fsx-for-netapp-ontap/)

---

## 推奨ロジック

| 現在のポリシー | 条件 | 推奨 |
|:-------------:|------|------|
| `none` | — | `auto` (31日クーリング) に変更 |
| `snapshot-only` | Capacity Pool > 50 GB | `auto` にアップグレード |
| `auto` | cooling > 14日 & Pool > 100 GB | cooling を 14日に短縮 |
| `all` | — | 推奨なし (既に最大階層化) |

> このツールは階層化ポリシーとクーリング期間を推奨します。読み出し時にコールドデータを SSD へ戻す挙動は `cloud-retrieval-policy` で別途制御され、FSx for ONTAP のユーザーガイドの [Volume storage capacity](https://docs.aws.amazon.com/fsx/latest/ONTAPGuide/volume-storage-capacity.html) に説明があり、Hub の [階層化ポリシーの比較](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/blob/main/docs/ja/reference/comparison/tiering-policies.md) が値ごとの挙動を比べています。

---

## コスト試算

| ティア | 単価 (ap-northeast-1) | 備考 |
|-------|:---------------------:|------|
| SSD | ~$0.125/GB/月 | プライマリ |
| Capacity Pool | ~$0.021/GB/月 | コールドデータ |
| **差額** | **~$0.104/GB/月** | SSD → Pool 移行時の節約 |

---

## 出力

### CloudWatch カスタムメトリクス (Namespace: `FSxOps`)

| メトリクス | 単位 | 意味 |
|-----------|:----:|------|
| `TieringPotentialSavingsUSD` | None | ポリシー変更で見込める月額削減の試算 |
| `TieringRecommendationCount` | Count | 生成された推奨の件数 |

### S3 レポート

`data_classification` フィールドを含みます（既定 `INTERNAL`、環境変数 `DATA_CLASSIFICATION` で上書き可）。

## 成功指標

| 成果 | 指標 | 目標 | 人による確認 |
|------|------|------|:-----------:|
| コールドデータの階層化 | Capacity Pool 上の容量比率 | 増加傾向 | ✅ |
| コスト削減 | `TieringPotentialSavingsUSD` の実現額 | 試算比 70% 以上 | ✅ |
| ポリシー網羅 | `none` ポリシーのボリューム数 | 0 | ✅ |
| 実行の安定性 | ワークフロー成功率 | > 99% | — |
| レイテンシへの影響 | 階層化後の読み取りレイテンシ | 業務要件の範囲内 | ✅ |

> **試算の性質**: 削減額はテンプレートのパラメータで与えた単価と、現在の Capacity Pool 容量から算出した見積りです。AWS の請求額ではありません。実際の移行量はアクセスパターンとクーリング期間に依存するため、試算どおりにはなりません。

## テスト

```bash
python3 -m pytest operations/tiering-optimizer/tests/ -v
make test-ops3
```

## Governance Note

ティアリングポリシーの変更は可逆的ですが、policy=all への変更は
全ユーザデータを Capacity Pool に移動するため、読み取りレイテンシが
数十ミリ秒に増加します。本番ワークロードへの適用前にテスト環境で検証してください。

---

<!-- playbook-reading:start -->
## 本番に出す前に読むもの

デプロイしたあとに当たる制約を、どう設計判断に翻訳するかは [FSx for ONTAP Adoption Playbook](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook) 側にあります。同じ内容を 2 か所に置くと、更新が止まった側が更新された側より長く残るためです。

- [運用](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/tree/main/docs/ja/playbooks/05-operate) — このパターンで判断が集中するところ
- [性能](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/tree/main/docs/ja/domains/performance) — 次に読む
- [構築](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/tree/main/docs/ja/playbooks/04-build) — 本番前に通す（全パターン共通）
<!-- playbook-reading:end -->
