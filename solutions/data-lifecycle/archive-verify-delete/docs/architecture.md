# archive-verify-delete アーキテクチャ

🌐 **Language / 言語**: 日本語 | [English](architecture.en.md)

## 概要

アーカイブレスは、サーバーレスでサーバーの所在やリソースを意識しなくてよいのと同じように、アーカイブしたデータの所在やリソースを利用者が意識しなくてよくする考え方です。この構成は、その考え方を 2 つの処理で実装します。アーカイブ処理（アクセス頻度の低いファイルを S3 Glacier 系へコピーし、整合性チェックと承認の後にボリュームから取り除く）と、取り込み処理（S3 のデータをファイルとして Amazon FSx for NetApp ONTAP（以下 FSx for ONTAP）のボリュームへコピーし、アクセス権限と監査ログの下に置く）です。取り除いたファイルは元のパスでは開けず、戻すには復元の待ち（数分から 48 時間）が要ります。所在を追う代わりに、台帳がすべてのファイルの行き先を記録し、ステートマシンが作業を行い、運用中に人が行うのは起動と承認です（初回の設定と、戻した後の属性の付け直しも人が行います）。考え方と使い方の全体は [README](../README.md) にあります。

ファイルの読み書きと取り除きに NFS のマウントは使いません。ただし、最終アクセス時刻で選ぶ `selection=ATIME` と属性の取得は ONTAP REST API（VPC 内の Lambda）を使い、戻した後の所有者・モード・更新時刻の付け直しは NFS でボリュームをマウントしたホストが要ります。この文書は構成、権限、失敗時の挙動を示します。

## 構成

| 構成要素 | 役割 | 置き場所 |
|---|---|---|
| `archive` ステートマシン | 選ぶ、記録する、写す、照合する、承認を待つ、承認を記録する、消す、まとめる | Step Functions（Standard、Distributed Map） |
| `restore` ステートマシン | 台帳から選び、復元を要求し、待ち、Access Point へ戻し、戻したファイルを照合する | Step Functions（Standard、Distributed Map） |
| `ingest` ステートマシン | 元のバケットを一覧し、承認を待ち、Access Point へコピーし、チェックサムで照合する。何も消さない。`IngestSourceBucketName` を入れたときだけデプロイ | Step Functions（Standard） |
| `ingest`（関数） | 取り込みの補助（元のバケットの一覧、同名ファイルの確認、コピー、照合） | Lambda（VPC 外） |
| `select` | 入力の検査（`runId` の再利用の拒否）、`MTIME` での選択、`ATIME` の候補の確認、除外の適用 | Lambda（VPC 外） |
| `ontap_rest` | `accessed_time` による候補の列挙と、属性の取得 | Lambda（VPC 内。任意） |
| `record` | Access Point から読んでハッシュを計算し、台帳に書く | Lambda（VPC 外） |
| `ledger`（関数） | バケットの `HeadObject` を台帳と比べ、`VERIFIED` か `MISMATCH` にする。失敗を記録する | Lambda |
| `approval` | 承認用のマニフェスト（最初の回は `manifests/<runId>.json`、`resume` の回は `manifests/<runId>/resume-<n>.json`）を書き、タスクトークンを保管し、通知する。承認の後に承認者と起動者の分離を確かめ、台帳を `APPROVED` にする | Lambda |
| `delete` | `APPROVED` の項目だけ、ETag と大きさを確かめ、同じなら Access Point のファイルを消す。`reconcile` で中断した項目を整理する | Lambda |
| `summarize` | 結果の JSON、EMF のメトリクス、通知、トークンの削除 | Lambda |
| `restore`（関数） | 戻しの補助（選ぶ、存在確認、復元状態の判定、確定、戻した後の照合、再付与スクリプトと結果ファイル） | Lambda |
| `watchdog` | 承認の依頼が答えを待っている時間（`ApprovalPendingHours`）を 15 分ごとに出す | Lambda（EventBridge のスケジュール） |
| Fargate のタスク（アーカイブ用と戻し用） | 5 GiB を超えるファイルのハッシュとマルチパートコピー。戻しと戻した後の照合 | ECS Fargate（ARM64。任意。タスクロールは 2 つ） |
| 台帳 | `(runId, key)` ごとの状態、チェックサム、属性 | DynamoDB（PAY_PER_REQUEST、PITR、削除保護。削除保護は UpdateTable で外せる） |
| アーカイブ用バケット | 写したオブジェクト（`<prefix><runId>/<元のキー>`）とマニフェスト（`manifests/`） | S3（新規作成。Object Lock なし） |
| アラームと通知 | 実行の失敗、承認待ちの長さ、`watchdog` の停止、削除の滞留、`FAILED` の項目、承認の署名の不一致、写しや取り込みの不一致、取り込みでコピーされなかった項目（12 個。一覧は README の「Measurement Method」の節） | CloudWatch アラーム、SNS（カスタマー管理キーで暗号化） |

VPC 内の Lambda は ONTAP の管理エンドポイントにだけ届き、Internet-origin の Access Point へは届かないため、機能を `ontap_rest`（VPC 内）と、それ以外（VPC 外）に分けています。

## 処理の流れ

```text
archive: Plan → [resume: ResumeReconcile → ResumeDefaults → PrepareManifest へ]
  → [MTIME: SelectMtime | ATIME: AtimeCandidates → SelectFromCandidates]
  → ProcessFiles (Distributed Map、ファイルごと):
       属性 → Record → (≤5 GiB: copyObject | >5 GiB: Fargate) → HeadArchived → CompareArchive
       → (任意) 2 つ目の写し → HeadSecond → CompareSecond
  → PrepareManifest → RequestApproval (waitForTaskToken) → ApprovalCheck → DryRunChoice
  → RecordApproval (起動者と承認者の分離、台帳を APPROVED に) → ApprovalRecordedChoice
  → DeleteFiles (Distributed Map、ファイルごとに delete) → Summarize
restore: Select → RestoreFiles (Distributed Map): Prepare → (復元要求 → 待つ) → copy
  → [50 GiB 超: コピーしない、RESTORED_IN_BUCKET] → Finalize (RESTORED) → 照合 (Lambda、5 GiB 超は Fargate) → RESTORE_VERIFIED / RESTORE_MISMATCH → ReapplyManifest
ingest: Select (元のバケットを一覧、台帳 INGEST_LISTED) → [requireApproval: RequestApproval (waitForTaskToken) → ApprovalCheck → RecordApproval (INGEST_APPROVED)]
  → IngestFiles (Distributed Map): Prepare (承認の確認、EXISTS) → (復元要求 → 待つ) → [50 GiB 超: コピーしない、RESTORED_IN_BUCKET]
  → [全体のチェックサムなし: HashSource] → copyObject (CopySourceIfMatch 付き、5 GiB 超は Fargate) → Finalize (INGESTED)
  → 照合 (Lambda、5 GiB 超は Fargate) → INGEST_VERIFIED / INGEST_MISMATCH → Summarize (結果、付け直しスクリプト)
```

削除の状態に着くには `RequestApproval`、`ApprovalCheck`、`DryRunChoice`、`RecordApproval` のすべてを通る必要があります。この性質はテスト（`test_definitions.py`）で、状態の遷移図から各状態を取り除いて到達できなくなることを確かめています。さらに `delete` 関数自身が、台帳の状態が `APPROVED` でない項目を消しません。関数を直接呼び出しても、承認の記録のない項目は消えません（`test_approval_gate.py`）。取り込み処理（`ingest` ステートマシン。`IngestSourceBucketName` を入れたときだけデプロイ）は何も消しません。台帳の項目に `direction: INGEST` が付き、ステータスに `APPROVED` が含まれず、`delete` 関数もその項目を拒否します（`test_ingest.py`）。

## 照合の方式

| ファイルの大きさ | 写し方 | チェックサム | 理由 |
|---|---|---|---|
| 5 GiB 以下 | `CopyObject` | `SHA256`（`FULL_OBJECT`） | バケットの値がファイルの SHA-256 と一致する |
| 5 GiB 超 | マルチパートの `UploadPartCopy` | `CRC64NVME`（`FULL_OBJECT`） | マルチパートの SHA-256 は `COMPOSITE` で、ファイル全体の値と一致しない |

`COMPOSITE` を返された場合、チェックサムが無い場合は、一致とみなさず `MISMATCH` にします。戻した後は、Access Point から読み直したファイルの SHA-256、CRC64NVME、大きさを台帳の値と比べ、`RESTORE_VERIFIED` か `RESTORE_MISMATCH` にします。`RESTORED` は「コピーの呼び出しが成功した」だけを意味します。

## 台帳

| 属性 | 内容 |
|---|---|
| `runId`（PK）、`key`（SK） | 実行とファイルのキー |
| `status` | `SELECTED`、`RECORDED`、`COPIED`、`VERIFIED`、`APPROVED`、`DELETING`、`DELETED`、`RESTORED`、`RESTORE_VERIFIED`、`RESTORE_MISMATCH`、`RESTORED_IN_BUCKET`、`CHANGED`、`MISMATCH`、`FAILED`、`SKIPPED_TOO_LARGE` |
| `size`、`etag`、`lastModified` | 一覧の時点の値。削除の直前に再確認する |
| `sha256`、`sha256B64`、`crc64nvme` | 5 GiB 以下は Lambda、超える分は Fargate が書く |
| `archiveBucket`、`archiveKey`、`storageClass` | 写し先（`archiveKey` は `<prefix><runId>/<元のキー>`） |
| `attrs` | `uid`、`gid`、`mode`、`mtime`、`atime`（取れる場合） |
| `secondCopyRequired`、`secondCopy` | 2 つ目の写しの要否と照合結果 |
| `approvedBy`、`approvedAt`、`approvalExecutionArn`、`requestedBy` | 承認の記録。承認の後の `approval` 関数だけが書く |
| `claimedBy` | 削除を保持している実行の ARN。削除の再試行が「自分の続き」かを判定する |
| `deletedBy`、`deletedAt`、`restoredAt`、`restoreRunId`、`restoreOutcome`、`restoreError`、`restoreNote` | 削除と戻しの記録。`deletedBy` は台帳の `approvedBy` から取る。`restoreOutcome` は `FAILED`、`RESTORE_TIMEOUT`、`EXISTS`（`restoreError` は AWS SDK のエラーの JSON の文字列、`restoreNote` は `EXISTS` と `RESTORED_IN_BUCKET` の理由）。これらを書いても `status` は変えない |

`APPROVED` への遷移は、承認の後の `approval` 関数が `VERIFIED` の項目にだけ行う条件付きの書き込みです。`DELETING` へは、`APPROVED` から、または自分の `claimedBy` が付いた `DELETING` からだけ移れます。このため、同じファイルを 2 つの実行が同時に消すことはなく、承認の記録のない項目は消えません。削除の呼び出しが例外で終わったときは、ファイルが消えたかどうかが分からないので、`DELETING` と `claimedBy` を残します。Step Functions の再試行は、Access Point の状態から決めます。ファイルが無ければ `DELETED` にし（`already gone on retry`）、あれば消します。

## IAM

| 主体 | 主な権限 | 持たない権限 |
|---|---|---|
| `delete` | Access Point の `s3:GetObject`、`s3:DeleteObject`、`s3:ListBucket`、台帳の `GetItem`、`UpdateItem`、`Query`、実行の状態の読み取り（`states:DescribeExecution`。`reconcile`）、削除の直前に写しを読み直すための、アーカイブ用バケット（2 つ目の写しがあるときはそのバケットも）の `<ArchivePrefix>*` の `s3:GetObject` と `s3:ListBucket`、`ApprovalSigning=true` のとき `manifests/*` の `s3:GetObject` と署名キーの `kms:Verify`、`kms:GetPublicKey` | 他のバケットへの書き込み、`kms:Sign` |
| `approval` | 台帳の `Query`、`GetItem`、`UpdateItem`、`manifests/*` の読み書き、`/<stack>/approvals/*` への `PutParameter` と `DeleteParameter`、`sns:Publish`、`ApprovalSigning=true` のとき署名キーの `kms:Sign` | 削除、`kms:Verify` |
| `record` | Access Point の `s3:GetObject`、台帳の `PutItem` | 削除、Access Point への書き込み、台帳の更新 |
| `select` | Access Point の `ListBucket`、`GetObject`、`manifests/*` の読み書き、台帳の `Query`、`PutItem` | 削除、Access Point への書き込み |
| `ledger` | 台帳の `GetItem`、`PutItem`、`UpdateItem`。S3 の権限はありません（バケットの `HeadObject` は `archive` ステートマシンが行い、この関数は結果を台帳の値と比べます） | S3 のすべての操作、Access Point への書き込み |
| `summarize` | 台帳の `Query`、`manifests/*` の `s3:PutObject`、`/<stack>/approvals/*` の `ssm:DeleteParameter`、`sns:Publish` | 削除、Access Point への書き込み、台帳の更新 |
| `restore`（Lambda） | 台帳の `Query`、`GetItem`、`UpdateItem`、Access Point の `s3:GetObject` と `s3:ListBucket`、`manifests/*` の `s3:PutObject`、アーカイブ用バケットの `<ArchivePrefix>*` の `s3:GetObject` | 削除、Access Point への `s3:PutObject`、`s3:RestoreObject`（復元の要求は `restore` ステートマシンが行う） |
| `ingest`（Lambda。`IngestSourceBucketName` を入れたときだけ） | 台帳の `Query`、`GetItem`、`PutItem`、`UpdateItem`、取り込み元の 1 つのバケットの `s3:GetObject` と `s3:ListBucket`、Access Point の `s3:GetObject` と `s3:ListBucket`、`manifests/*` の `s3:PutObject`、`/<stack>/approvals/*` の `ssm:DeleteParameter`、`sns:Publish`、`ApprovalSigning=true` のとき `manifests/*` の `s3:GetObject` と署名キーの `kms:Verify`、`kms:GetPublicKey` | 削除、Access Point への `s3:PutObject`、`kms:Sign` |
| `watchdog` | `/<stack>/approvals` の `ssm:GetParametersByPath`、`/<stack>/approvals/*` の `ssm:DeleteParameter` | 台帳、S3、Access Point の権限すべて |
| `ontap_rest`（VPC 内。任意） | `OntapSecretArn` のシークレットだけの `secretsmanager:GetSecretValue`、`manifests/*` の `s3:PutObject`、VPC への接続に要る権限（`AWSLambdaVPCAccessExecutionRole`） | 削除、Access Point の権限、台帳の権限 |
| アーカイブ用 Fargate のタスクロール | Access Point の `GetObject`、`ListBucket`、アーカイブ用バケットの読み書き、台帳の `UpdateItem` | 削除、Access Point への書き込み |
| 戻し用 Fargate のタスクロール | Access Point の `GetObject`、`PutObject`、アーカイブ用バケットの読み取り、台帳の `GetItem`、`UpdateItem`、取り込みをデプロイしたときは取り込み元の 1 つのバケットの `s3:GetObject`（取り込みの 5 GiB を超えるファイルのコピーと読み戻しにも、このロールを使います） | 削除 |
| `archive` ステートマシンのロール | Lambda の呼び出し、`CopyObject` に必要な S3 の読み書き、ECS の起動（アーカイブ用タスクだけ） | `s3:DeleteObject`、Access Point への書き込み |
| `restore` ステートマシンのロール | Lambda の呼び出し、アーカイブ用バケットの `s3:GetObject` と `s3:RestoreObject`（復元の要求）、Access Point への `PutObject`（`CopyObject`）、ECS の起動（戻し用タスクだけ） | `s3:DeleteObject` |
| `ingest` ステートマシンのロール（`IngestSourceBucketName` を入れたときだけ） | `ingest` と `approval` の呼び出し、取り込み元の 1 つのバケットの `s3:GetObject` と `s3:RestoreObject`、Access Point への `PutObject`（`CopyObject`）、`manifests/*` の読み書き、ECS の起動（戻し用タスクだけ） | `s3:DeleteObject` |

Access Point への権限は、IAM のロール側と Access Point のポリシー側の両方で許可します。ロール側は、エイリアス形式（`arn:aws:s3:::<alias>/*`）と Access Point ARN 形式（`accesspoint/<name>/object/*`）の両方を書いています。片方だけだとデプロイできても、実行時に拒否されることがあります。このスタックは Access Point を作らず（既存のものをパラメーターで受け取る）、そのポリシーも管理しないため、スタックの出力のロール ARN から `tools/render_access_point_policy.py` で作り、`aws s3control put-access-point-policy` で付けます（README の「デプロイの後に付ける Access Point のポリシー」）。ポリシーは `s3:DeleteObject` を `delete` 関数のロールだけに、`s3:PutObject` を戻しのロールと取り込みのステートマシンのロールだけに許可します。テスト（`test_definitions.py`、`test_review_followup.py`）は、`s3:DeleteObject` を持つリソースが `delete` 関数だけであること、Access Point への `s3:PutObject` を持つのが戻しの 2 つと取り込みのステートマシンだけであること、Object Lock、Vault Lock、SnapLock、保持期間に当たるプロパティとアクションがテンプレートにないことを確かめます。このテンプレートは、台帳の項目に書き込む値を IAM で絞っていません。代わりに、項目を更新できる主体の数を減らしています。

## 失敗の想定と影響範囲

| 失敗 | 結果 | 影響範囲 |
|---|---|---|
| 写した後にファイルが書き換えられた | ETag の不一致で `CHANGED`。消さない | そのファイル |
| 写している間に書き換えられた | `CopySourceIfMatch` が `PreconditionFailed`。`CHANGED` | そのファイル |
| バケットのチェックサムが台帳と違う、または無い | `MISMATCH`。消さない | そのファイル |
| 照合と削除の間に書き換えられた | 検出できない（Access Point の `DeleteObject` が条件付き削除に非対応） | そのファイル。窓は API 呼び出し 1 往復分 |
| 承認者が応答しない | `ApprovalTimeoutHours` で打ち切り、`REJECTED_OR_TIMED_OUT`。消さない。`ApprovalPendingAlarm` が先に知らせる | 実行 |
| 起動者が自分で承認した（`RequireSeparateApprover=true`） | `RecordApproval` が拒否し、`APPROVAL_REFUSED`。何も `APPROVED` にならず、消さない | 実行 |
| 承認の署名または連鎖の先頭の更新に失敗した（`ApprovalSigning=true`） | `RecordApproval` が失敗して `SummarizeFailed`。何も `APPROVED` にならず、消さない | 実行 |
| 台帳または署名済みの記録が書き換えられた、記録が無い、`kms:Verify` が失敗した（`ApprovalSigning=true`） | `delete` が `NOT_APPROVED`（status は `approval signature invalid`）。消さない。全体の突き合わせは `tools/verify_approval_chain.py`。連鎖の順に、署名、`prevSignature`、記録が指すマニフェスト、台帳の大きさ・ETag・チェックサムを確かめる（README の「承認の記録の改ざん検知」）。`ApprovalSigning` を `true` → `false` → `true` と切り替えると署名キーが新しくなり、切り替え前の承認はすべてこの行で拒否される（取り込みで観測。`delete` は同じ検証のコードからの導出） | そのファイル |
| `dryRun` を文字列で渡した | 入力エラー。何も起きない | 実行 |
| 使用済みの `runId` で開始した | 入力エラー（`resume` を付けた場合だけ続行） | 実行 |
| Lambda や Fargate が失敗した | Retry の後に `FAILED`。台帳に理由が残る。消さない | そのファイル |
| Fargate のタスクが終了しない | `FargateTimeoutSeconds`（既定 7200 秒）で `States.Timeout`。1 回再試行し、`FAILED` | そのファイル |
| 削除の呼び出しの後で例外（タイムアウト、台帳の書き込み失敗） | 項目は `DELETING` と `claimedBy` を残す。再試行が Access Point を見て、無ければ `DELETED`、あれば消す | そのファイル |
| 再試行が尽きた、または実行が止まって `DELETING`、`APPROVED` が残った | 結果は `COMPLETED_WITH_ERRORS`。`FilesStuckDeletingAlarm` が知らせる。`resume` で整理する（README の「中断した削除の回復」） | そのファイル |
| 戻したファイルが台帳と違う | `RESTORE_MISMATCH`。`RestoreMismatchAlarm` が知らせる。属性の付け直しの対象から外れる | そのファイル |
| 戻したファイルが Access Point のアップロード上限（50 GiB）を超える | S3 Glacier の復元は要求し、コピーはせず `RESTORED_IN_BUCKET`。結果の `restoredInBucketOnly` に載り、`outcome` は `COMPLETED_WITH_ERRORS` | そのファイル |
| 戻しの項目が失敗する、または待ちの上限を超える | 台帳の項目に理由を記録する（`restoreOutcome`、`restoreError`。ステータスは変えない）。結果の `failed` に載り、`outcome` は `COMPLETED_WITH_ERRORS`。結果は `manifests/<runId>-restore-<restoreRunId>-result.json` にも書く（書く変更は単体テストのみ。2026-12-08 の実機の戻しでは、実行の出力にだけあった） | そのファイル |
| 戻し先に同名のファイルがある | `EXISTS` で上書きしない。台帳に `restoreOutcome=EXISTS` と `restoreNote` を書き、`status` は変えない（書く変更は単体テストのみ。2026-12-08 の実機の確認では、実行の出力にだけ残った） | そのファイル |
| 取り込み先が NTFS スタイルのボリュームで、置き先の親の ACL に Access Point のユーザー（またはそのグループ）がない | Access Point への `CopyObject` が `AccessDenied` で、ファイルも暗黙のディレクトリも作られない（`CopyObject` を直接呼んだ測定。ステートマシンの項目の状態は測っていない）。取り込んだファイルの所有者は Access Point のユーザー、ACL は親からの継承（[README](../README.md#取り込んだファイルへの権限と監査の適用)） | そのファイル |
| 取り込み先が UNIX スタイルのボリュームで、`UnixUser` の名前の解決（LDAP と ns-switch）に失敗する | Access Point の作成の API はエラーにならず、約 40 秒後に `FAILED`（`Failed to lookup the provided user in ONTAP.`）。`describe-s3-access-point-attachments` で分かる。`FAILED` の Access Point は一覧に残る（[README](../README.md#ldap-の-access-point-が-failed-になるときの見方)） | Access Point |
| LDAP のサーバーが止まった（UNIX スタイル） | 解決済みのユーザーの Access Point は `AVAILABLE` のままで、データ操作が続く（32 分 25 秒の停止で 96/96）。新しい名前の作成は `FAILED`。LDAP の `uidNumber` の変更は反映されない（[README](../README.md#ldap-のユーザーで期待する結果)） | Access Point |
| 取り込みで、S3 Glacier の復元の待ちが承認の有効期間を超える | 復元の後の再確認で `APPROVAL_EXPIRED`（`NOT_APPROVED`）。コピーしない。復元の料金は払った後。`ApprovalValidityHours=1` では 5/5 が期限切れ、24 では 0/5（2026-12-09、各 1 回） | そのファイル |
| 呼び出し側の OIDC の ID が、ロールの信頼ポリシーまたは Access Point のポリシーを満たさない | 引き受けが `AccessDenied`、または Access Point が `AccessDenied`（`with an explicit deny in a resource-based policy`）。ファイルは作られない。OIDC の ID はファイルの所有者にも ONTAP の監査にも出ず、CloudTrail に残る（[README](../README.md#呼び出し側を-oidc-の-id-にする構成)） | その呼び出し |

## ロールバック

アーカイブは、写した後であれば、承認の前に実行を止めればファイルは消えません。消した後は「戻し」のステートマシンで戻します。`DELETING` や `CHANGED` のまま残った項目も、アーカイブ用バケットに写しがあれば戻しの対象に選ばれます。アーカイブ用バケットのオブジェクトと台帳は、スタックを削除しても残ります（`DeletionPolicy: Retain`）。

## 出力の分類

台帳とマニフェストにはファイルのパスが入り、パスには個人の名前や案件の識別子が入りうるため、`data_classification` は既定で `RESTRICTED`（`shared/data_classification.py` の「限定されたアクセス」）です。パラメーター `DataClassification` で変えられます。ファイルの中身は元のデータと同じ分類で扱います。
