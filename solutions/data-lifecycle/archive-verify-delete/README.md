# archive-verify-delete: アーカイブレスを実装する、確認と承認の付いたアーカイブと取り込みのワークフロー

🌐 **Language / 言語**: 日本語 | [English](README.en.md) | [한국어](README.ko.md) | [简体中文](README.zh-CN.md) | [繁體中文](README.zh-TW.md) | [Français](README.fr.md) | [Deutsch](README.de.md) | [Español](README.es.md)

📚 **ドキュメント**: [アーキテクチャ](docs/architecture.md) | [Architecture (EN)](docs/architecture.en.md)

## 概要

![2 段の構成図。アーカイブ処理では、Amazon FSx for NetApp ONTAP のボリュームのファイルを S3 Access Points 経由で S3 バケットへコピーし、整合性チェックと承認の後に元を取り除く。取り込み処理では、S3 バケットのオブジェクトを S3 Access Points 経由でボリュームへコピーし、何も取り除かない](https://raw.githubusercontent.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/12ba10ff95a062bda3ec88981a0a73da7b2b1488/docs/_assets/images/png/archive-ingest-overview@2x.png)

[暗い背景の版](https://raw.githubusercontent.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/12ba10ff95a062bda3ec88981a0a73da7b2b1488/docs/_assets/images/png/archive-ingest-overview-dark@2x.png)

Amazon FSx for NetApp ONTAP（以下 FSx for ONTAP。AWS のマネージドなファイルストレージ）のボリューム（ファイルの置き場）には、たとえば終わったプロジェクトのファイルが、何年も残るのにほとんど開かれず、容量を埋め続けます。逆に、S3 に置いたデータを、ファイルのアクセス権限と ONTAP の監査ログの下で使いたい場面もあります。アーカイブ処理に適しているのは、完了した案件の成果物、休止したプロジェクトの領域、保持期間中の研究・設計データなど、何年も残すのにほとんど開かれないデータを置くボリュームです。データの大半が数週間で作り直されて削除されるボリューム（定期的に自動削除する scratch、回帰テストや CI の出力）は適しません。何年も残るデータがほとんどなく、アーカイブしても空く容量が小さいためです。

アーカイブレスは、サーバーレスでサーバーの所在やリソースを意識しなくてよいのと同じように、アーカイブしたデータの所在やリソースを利用者（ファイルを使う人）が意識しなくてよくする考え方です。名前の「レス」は、サーバーレスの「レス」と同じ意味です。サーバーがなくなるわけではなく、利用者がその所在を意識しなくてよくなります。アーカイブも同じで、アーカイブは残り、その置き場所を利用者が管理しなくてよくなります。

archive-verify-delete（このコード）は、その考え方を FSx for ONTAP と Amazon S3 の間で実装します。処理は 2 つあります。アーカイブ処理（ボリュームから S3 Glacier 系のバケットへ）と、取り込み処理（S3 からボリュームへ）です。アーカイブレスという名前は両方を指します。

- **アーカイブ**: ボリュームにある、アクセス頻度の低いファイルを、S3 Glacier 系のストレージクラス（長期保管向けの低料金のクラス）のバケットへコピーします。コピーが元と一致することを整合性チェックで確かめ、人が承認した後に、元のファイルをボリュームから取り除いて、容量を空けます。
- **取り込み**: S3 のデータを、FSx for ONTAP のボリュームへファイルとしてコピーします。ファイルは、ファイルのアクセス権限（Windows の ACL、UNIX の所有者）と ONTAP の監査ログの下に置かれます。何も取り除きません。

名前 archive-verify-delete の `delete` は、アーカイブ処理で元のファイルを取り除く手順を指します。取り込み処理は、何も取り除きません。

どちらの処理も、AWS Step Functions（ワークフローのサービス）と AWS Lambda（関数の実行のサービス）による、確認と承認の付いたサーバーレスのワークフローです。ボリュームのファイルは、S3 Access Points（ボリュームを S3 の API で扱う入口）を通して読み書きします。

**アーカイブレスの範囲。** 透過的に開けるという意味ではありません。アーカイブして取り除いたファイルは、元のパスでは開けません。

**戻すときの待ち。** 戻すには、運用者が戻しの実行を起動して復元を要求し、S3 Glacier のオブジェクトの復元を待ちます。待ちは数分から 48 時間で、ストレージクラスと `tier`（S3 Glacier の復元の速さの指定）で決まります。利用者は、この待ちを受け入れる必要があります。

**所在を追わなくてよくする分担。** 台帳（DynamoDB のテーブル）が、すべてのファイルの行き先を記録します。ステートマシン（Step Functions のワークフロー）が、コピー、整合性チェック、取り除き、戻し、取り込みの作業を行います。運用中に人が行う日々の作業は、実行の起動と承認の 2 つです。ほかに、初回の設定（Access Point のポリシー、取り込む前の親フォルダーの ACL）と、戻した後の属性の付け直し（NFS でマウントしたホストでの実行）が要ります。実行を起動して承認する人を、この文書では「運用者」と呼びます（[この文書で使う言葉](#この文書で使う言葉)）。

**得られるもの。** 再利用できるコードです。AWS SAM のテンプレートが、ステートマシン 2 つ（`archive`、`restore`）と、`IngestSourceBucketName` を入れたときだけ作られる `ingest` を作ります。Lambda 関数は最大 10 個で、取り込みの関数と ONTAP REST の関数は、それぞれのパラメーターを入れたときだけ作られます。このコードは、リポジトリ FSx-for-ONTAP-S3AccessPoints-Serverless-Patterns（以下、パターン集）の `solutions/data-lifecycle/archive-verify-delete/` にあります。

**誰向けか。**

- 自分の組織に関係があるかを判断する方（IT 管理者、企画、管理職）: 「ボリュームの容量を空けたい」「S3 のデータを、ファイルの権限と監査の下で扱いたい」という課題があるかを、この概要で判断できます。ファイルを取り除く前には、人の承認が必ず入ります。
- 導入するエンジニア: AWS CLI と AWS SAM CLI が使え、FSx for ONTAP のボリュームに S3 Access Points を付けられる方です。

**始め方。** 次の 2 つのどちらかから始めます。前提（道具、権限、Access Point の条件）は、[用意するもの](#用意するもの)にあります。

- アーカイブ: ファイル 5 つ以下の dry run から始めます。元のファイルは取り除かず、決める値は 4 つだけです。[最初の dry run](#最初の-dry-run)
- 取り込み: 数件のオブジェクトを、運用者の承認を待ってから取り込みます。承認の前には何もコピーしません。[取り込みの最初の実行](#取り込みの最初の実行)

### 確認した範囲と判断に影響する制約

**確認した範囲。** 単体テストと、東京リージョン（ap-northeast-1）の実機で確かめました。確かめた内容と、確かめていないことは、[測定の記録](#測定の記録)と[制約と未確認事項](#制約と未確認事項)にあります。

**判断に影響する制約。**

- アーカイブして取り除いたファイルは、元のパスで開けません。戻しで復元を待つ時間は、数分から 48 時間です。48 時間は、AWS が記載する S3 Glacier Deep Archive の `Bulk` の通常の所要で、上限の保証ではありません（[パラメーターの選択](#パラメーターの選択)の `ApprovalValidityHours` と `RestorePollMinutes`）。戻しの待ちは、ファイル 1 つあたりの値です。`restore` の `tier` の既定は `Bulk`、`MapConcurrency` の既定は 1 なので、複数のファイルを戻す待ちは件数倍に積み上がります。見積もりの式は、[本番投入前の確認項目](#本番投入前の確認項目)の「取り込みの復元の待ちと承認の有効期間」の行にあります。
- バックアップではありません。コピーは 1 つ（2 つ目のバケットを設定したときは 2 つ）で、特定の時点の復旧点を持ちません（[バックアップとの役割分担](#バックアップとの役割分担)）。
- 不変性の仕組みは、アーカイブ用バケットに設定しません（[保持期間と不変性の扱い](#保持期間と不変性の扱い)）。
- 向く条件と向かない条件は、[向く条件と向かない条件](#向く条件と向かない条件)の表にあります。

### 読む順序

導入するときは、次の順に読みます。

| 段階 | 読む場所 | 得られるもの |
|---|---|---|
| 1. 前提の確認 | [用意するもの](#用意するもの) | 必要な道具、権限、Access Point の条件 |
| 2a. 最初の実行（アーカイブ） | [最初の dry run](#最初の-dry-run) | 5 ファイル以下をコピーして整合性チェックする（元のファイルは取り除かない）。決める値は 4 つだけ |
| 2b. 最初の取り除き（アーカイブ） | [最初の取り除き（テスト用）](#最初の取り除きテスト用) | テスト用の 1〜3 ファイルを、承認の後に実際に取り除き、結果を確かめる |
| 2c. 最初の戻し（アーカイブ） | [最初の戻し](#最初の戻し) | 2b で取り除いたファイルを 1 つ戻して、待ちと結果を確かめる |
| 2d. 最初の実行（取り込み） | [取り込みの最初の実行](#取り込みの最初の実行) | `IngestSourceBucketName` を加えてデプロイし、数件を承認の後に取り込む。何も取り除かない |
| 3. 自分の環境の値 | [パラメーターの選択](#パラメーターの選択) | 37 個のパラメーターを決める順序と根拠 |
| 4. 仕組みの理解 | [処理の流れ](#処理の流れ)、[承認の操作](#承認の操作) | 状態の遷移、承認と拒否の操作 |
| 5. 本番の前 | [本番投入前の確認項目](#本番投入前の確認項目)、[本番の実行](#本番の実行) | 本番のボリュームに取り除きを許す前の確認。行ごとに、アーカイブ、取り込み、共通のどれに要るかを示す。確認の後に、アーカイブの本番の実行を行う |
| 6. 参照 | [測定の記録](#測定の記録)、[制約と未確認事項](#制約と未確認事項) | 確かめた内容と、確かめていないこと |
| 困ったとき | [最初の実行でのつまずきと対処](#最初の実行でのつまずきと対処) | Python、SSO、既存の `samconfig.toml` など、環境による失敗 |

### 動作の要点

**ファイルの読み書きの経路。** コピー、整合性チェック、取り除き、戻しの作業は、S3 Access Points の S3 API で行います。NFS のマウントも SMB の共有も、これらの作業には要りません。例外は 2 つあります。最終アクセス時刻で選ぶ `selection=ATIME` と属性の取得は、ONTAP REST API（VPC 内の Lambda 関数、ONTAP の認証情報、管理エンドポイント）を使います。戻した後の所有者・モード・更新時刻の付け直しは、NFS でボリュームをマウントしたホストで行います。

アーカイブ処理で、1 つのファイルは次の順に進みます。コピーの整合性チェック（手順 3）に通ったファイルだけが、承認の一覧に載ります。承認の後、`delete` 関数が、`dryRun=false` の実行でファイルごとに、次の 6 つの条件を番号の順に確かめます。すべて満たしたときだけ、元のファイルを取り除きます。満たさないファイルは、取り除く対象から外れて残ります。

| 番号 | 条件 | 確かめる内容 | 満たさないときの項目の結果 |
|---|---|---|---|
| 1 | 承認した実行が実行中 | 台帳が `APPROVED` で、承認を記録した実行が、この `delete` を呼んだ実行と同じで、その実行がまだ動いている | `NOT_APPROVED` |
| 2 | 承認の有効期間 | 承認から `ApprovalValidityHours` 以内。承認の時刻を読めないときは、期限切れとして扱う | `NOT_APPROVED` |
| 3 | 2 つ目のコピーの整合性チェック | `SecondCopyBucketName` を設定したときだけ。2 つ目のコピーが整合性チェック済み（`VERIFIED`）である | `NOT_VERIFIED` |
| 4 | 承認の署名 | `ApprovalSigning` が `true`（既定）のときだけ。承認の署名の記録が KMS で検証でき、台帳の項目（承認者、時刻、実行、大きさ、ETag、チェックサム）と一致する | `NOT_APPROVED` |
| 5 | 直前の再確認 | アーカイブ用バケットのコピー（2 つ目があれば、それも）が今も存在し、`HeadObject` が返すチェックサムと大きさが台帳の値と一致する。コピー直後の整合性チェックとは別の 2 回目 | `NOT_VERIFIED` |
| 6 | 元のファイルの ETag と大きさ | Access Point 上の元のファイルの ETag（S3 がオブジェクトごとに返す値。内容のハッシュではありません。[この文書で使う言葉](#この文書で使う言葉)）と大きさが、台帳の値と同じ | `CHANGED` |

この表は、`functions/delete/handler.py` の `delete_one` から書きました。

1. 台帳（DynamoDB のテーブル）に、元のファイルの大きさ、ETag、SHA-256、CRC64NVME を記録する
2. アーカイブ用のバケットへ、ストレージクラスを指定して `CopyObject` でコピーする（キーは `<ArchivePrefix><runId>/<元のキー>`）
3. 整合性チェック: バケットが返すチェックサムと大きさを、台帳の値と比べる
4. 一致したファイルの一覧を、人が承認する。承認は台帳に `APPROVED` として記録される。起動した人と承認した人が同じなら、承認を拒否する（既定）。比べるのは申告された値で、主体（IAM のユーザーやロールなど、API を呼び出した側）の証明ではない
5. 台帳が `APPROVED` のファイルだけ、上の表の 6 つの条件を確かめる。すべて満たしたときだけ、元のファイルを取り除く

戻すときは、台帳から対象のファイルを探し、バケットのオブジェクトの復元を要求し、完了を待ち、Access Point へ `CopyObject` でファイルを戻します。戻したファイルは読み直して、台帳の SHA-256 と CRC64NVME と比べます。

### 保持期間と不変性の扱い

このコードは、S3 Object Lock、S3 Glacier Vault Lock、AWS Backup Vault Lock、SnapLock、スナップショットのロックを使いません。テンプレートにも書いていません。保持期間は設定しないので、アーカイブ用のバケットのオブジェクトは、権限があれば消せます。このコードの前提と、他の方法との比較は、Hub（FSx for ONTAP Adoption Playbook。FSx for ONTAP の導入の知見をまとめたナレッジベースのリポジトリ）の[アーカイブ用クラスへ移す 9 種類の仕組みの比較](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/blob/main/docs/ja/reference/comparison/archive-tiering-library-options.md) にあります。

### 向く条件と向かない条件

| 向く条件 | 向かない条件（別の手段を選ぶ） |
|---|---|
| アクセス頻度の低いファイルが、SSD の容量を占めている。ファイルシステムの SSD の容量を縮められる構成である | 第 1 世代のファイルシステムでは、SSD の確保容量は増やせるだけで、減らせません（AWS のドキュメントの記述）。そのため、ファイルを移しても SSD の料金は下がらないと考えます（この記述から導いた判断で、料金は測っていません）。第 2 世代と第 3 世代では縮められますが、数時間から数週間かかり、SSD の使用率が 80 % を超えると一時停止します（[File system storage capacity and IOPS](https://docs.aws.amazon.com/fsx/latest/ONTAPGuide/storage-capacity-and-IOPS.html)、2026-12-08 確認）。容量プールの階層化で足りるかを、先に確かめてください |
| 1 ファイルの大きさが 128 KiB 以上（既定の下限）で、1 つ 1 つが独立して読めるファイル | 小さいファイルが大半のボリューム。S3 Glacier Flexible Retrieval と S3 Glacier Deep Archive は 1 オブジェクトに 40 KB のメタデータ分が加わり、S3 Glacier Instant Retrieval は 1 オブジェクトを最低 128 KB として課金します（[Amazon S3 のストレージクラスの比較](https://docs.aws.amazon.com/AmazonS3/latest/userguide/storage-class-intro.html#sc-compare)、2026-11-26 確認）。小さいファイルでは、追加分が実体より大きくなります |
| 移す前に人が一覧を確認でき、承認の待ち時間が許される | 承認なしに自動で取り除きたい運用。このコードの取り除きは、承認なしでは行われません |
| 戻しで、S3 Glacier のオブジェクトの復元を、数分から 48 時間（ファイル 1 つあたり。クラスと `tier` による）待ってよい | 開いたまま書き続けるファイル（データベース、VM のディスクイメージ）、表形式のデータの一部だけを移す用途 |
| 保持期間や不変性の要件がない、または別の仕組みで満たす | 保持期間と不変性（WORM）を、このコードだけで満たす用途。このコードは Object Lock などを使いません |
| アーカイブ先のバケットのオブジェクトを、分析のサービスから直接読む必要がない | アーカイブしたファイルを、Amazon Athena で直接クエリしたい用途。Athena は、テーブルごとに `read_restored_glacier_objects` を `true` にしないと、S3 Glacier Flexible Retrieval と S3 Glacier Deep Archive のオブジェクトを読み飛ばします。`true` にしても読めるのは復元済みのオブジェクトで、Athena は復元しません。この設定は Apache Hive テーブルだけが対象です（[Query restored Amazon Glacier objects](https://docs.aws.amazon.com/athena/latest/ug/querying-glacier.html)、2026-12-08 確認）。この行は Athena について書いたもので、他の分析のサービスは扱っていません |

### バックアップとの役割分担

このコードのアーカイブは、バックアップではありません。コピーはアーカイブ用バケットに 1 つ（2 つ目のバケットを設定したときは 2 つ）あるだけで、特定の時点の復旧点を持たず、ボリューム全体を戻す手段にもなりません。守りたいものに応じて、手段を選びます。

| 守りたいもの | 向く手段 | 手段の側の条件（ドキュメントの記載、2026-12-08 確認） |
|---|---|---|
| 誤削除や破損から、ある時点のボリュームへ戻す | FSx for ONTAP のボリュームのバックアップ（自動の日次バックアップ、AWS Backup） | 復元先は、同じリージョンの FSx for ONTAP のファイルシステム上の新しいボリュームです。バックアップ用のスナップショットを取るとき、ボリュームの SSD 使用率が 98 % を超えるとバックアップは失敗します（[Protecting your data with volume backups](https://docs.aws.amazon.com/fsx/latest/ONTAPGuide/using-backups.html)） |
| 直近の誤削除を、ファイル単位で戻す | ボリュームのスナップショット | 同じボリュームの容量を使います。スナップショットが取り除いたファイルを保持している間は、ファイルの大きさの全部は空きません。測定では、書いた後にスナップショットを取った 1 GiB のファイルを取り除いて、使用量が約 800 MiB 減りました（ストレージ効率化ありのボリューム、1 回。スナップショットの使用量がスナップショット用の予約を超えた分が、ボリュームの使用量に食い込んだため。[実機の通しで確かめた挙動](#実機の通しで確かめた挙動)の記述と同じ測定）。スナップショットがなければ、10 秒以内に空きました |
| 別のファイルシステムへの複製 | SnapMirror | 宛先にも容量が要ります |
| アクセス頻度の低いファイルの長期保管と、ファイル単位の取り出し | このコード | 保持期間と不変性を満たしません。戻しで復元を待つ時間は、数分から 48 時間です |

FSx for ONTAP のボリュームの自動の日次バックアップは、ファイルシステムの作成時に既定で有効で、保持期間の既定は 30 日（最大 90 日）です（同じページ）。アーカイブして取り除いたファイルが、その期間はバックアップにも残ります。保持期間は、`aws fsx describe-file-systems --query "FileSystems[].[FileSystemId,OntapConfiguration.AutomaticBackupRetentionDays]"` で読めます。取り除きを承認する前に、バックアップの有無と保持期間が、組織の方針に合っているかを確かめてください。

アーカイブして取り除いたファイルが、スナップショット、SnapMirror の宛先、バックアップのどこにいつまで残るかの一覧と、S3 Access Points からスナップショットを読む経路の閉じ方は、FSx-for-ONTAP-Cyber-Resilience-Patterns の[削除の依頼と、削除後も残るコピー](https://github.com/Yoshiki0705/FSx-for-ONTAP-Cyber-Resilience-Patterns/blob/main/docs/data-protection/deletion-requests-and-retained-copies.md)にあります。復旧点を期限まで削除できない形で残したい場合の手順と制約は、同じリポジトリの [Tamperproof Snapshot](https://github.com/Yoshiki0705/FSx-for-ONTAP-Cyber-Resilience-Patterns/blob/main/docs/ontap-native/tamperproof-snapshot.md) にあります。このコード自身は、どちらのロックも設定しません。 <!-- allow:not-a-claim: このコードが設定しないものの記述で、ベンダーの制約の主張ではない -->

### この文書で使う言葉

| 言葉 | 意味 |
|---|---|
| 利用者 | ファイルを使う人です。戻したいファイルがあるときは、復元の待ちを受け入れる必要があります |
| 運用者 | 実行を起動して、承認する人です。運用中の日々の作業はこの 2 つです。初回の設定と、戻した後の属性の付け直しも、人が行います |
| 主体 | IAM のユーザーやロールなど、API を呼び出した側です。「起動した人と承認した人が同じ」は、この主体が同じことを指します |
| Access Point | ボリュームに付けた S3 Access Points の入口の 1 つ。S3 のバケットのように、エイリアス（バケット名の代わりに使う名前）で呼べます。機能の名前は「S3 Access Points」です |
| 台帳 | ファイルごとの状態（`SELECTED`、`VERIFIED`、`APPROVED`、`DELETED` など）と、チェックサム、属性、承認の記録を持つ DynamoDB のテーブル。キーは `(runId, key)` です |
| `runId` | 1 回の実行の識別子。アーカイブ用バケットのキーと台帳のキーに入ります。入力で指定しなければ、Step Functions の実行の名前が使われます |
| コピー | アーカイブ用バケットに作ったオブジェクト。2 つ目のコピーは、同じリージョンの別のバケットに作るもう 1 つです |
| dry run | `dryRun=true` の実行。コピーの作成と整合性チェックまでを行い、元のファイルは取り除きません。承認の待ちもあります |
| 戻し | コピーから、ボリュームの Access Point へファイルを戻す処理（`restore` ステートマシン）。S3 Glacier のオブジェクトを読める状態にする操作は「復元」と書き、戻しの一部です |
| ETag | S3 がオブジェクトごとに返す値です。FSx for ONTAP の S3 Access Points では、内容のハッシュではありません。この環境の測定（各 1 回）では、`touch` で更新時刻だけを変えると変わり、大きさと mtime が同じで内容だけが違う 3 ファイルは同じ値を返し、`chown` と `chmod` では変わりませんでした（[実機の通しで確かめた挙動](#実機の通しで確かめた挙動)）。このコードは、ETag を大きさや更新時刻の変化を見る値として台帳の値と比べ、内容の一致は SHA-256 と CRC64NVME で確かめます |
| SHA-256、CRC64NVME | ファイル全体の内容のチェックサムです |
| タスクトークン | Step Functions の `waitForTaskToken` が発行する、承認の応答を受けるための文字列。承認する人はこれを使って、承認か拒否を返します |
| `claim` | `delete` 関数を呼ぶときに渡す、呼び出した実行の ARN。台帳の `approvalExecutionArn` と一致する項目だけ取り除きます |
| `reconcile` | 中断した削除で残った `DELETING` と `APPROVED` の項目を、Access Point の状態に合わせて整理する `delete` 関数の動作。独立した Lambda 関数ではありません。同じ `runId` に `"resume": true` を付けて起動すると動きます |
| EMF | CloudWatch の Embedded Metric Format。関数のログからメトリクスを作る形式です |

## 最初の dry run

dry run（`dryRun=true`）は、選んだファイルをアーカイブ用バケットへコピーして整合性をチェックし、承認を待ちます。元のファイルは取り除きません。ただし、コピーはアーカイブ用のクラスに置かれるので、そのクラスの保管料金と最小保管期間（`GLACIER` は 90 日、`DEEP_ARCHIVE` は 180 日）が発生します。試すときは、ファイルを 5 つ以下にします。5.5 GiB を含む 7 ファイルの dry run は 244 秒かかりました（承認の待ち約 70 秒を含む。2026-11-26、1 回）。

### 用意するもの

- 道具: AWS CLI、AWS SAM CLI、Python 3（`tools/render_access_point_policy.py` と、承認の署名を確かめる `tools/verify_approval_chain.py` に使う。後者は `boto3` が要る）、Docker（5 GiB を超えるファイルを Fargate で扱うときと、手元に Python 3.13 がないときに要る）。Lambda 関数のランタイムは `python3.13` です（`template.yaml` の `Globals`）。Python や `boto3` で失敗するときは、[最初の実行でのつまずきと対処](#最初の実行でのつまずきと対処)にあります
- デプロイするアカウントの権限: CloudFormation のスタックと、スタックが作る IAM ロール、KMS キー、Lambda 関数、Step Functions のステートマシン、DynamoDB のテーブル、SNS のトピック、S3 のバケット、CloudWatch のアラーム、EventBridge のルールを作れること。SAM の初回のデプロイは、成果物を置く S3 のバケットも作ります（`samconfig.toml` の `resolve_s3 = true`）。`capabilities = "CAPABILITY_IAM"` は、スタックが IAM ロールを作るために要ります
- FSx for ONTAP のボリュームに付いた Access Point。次の 3 つを満たしてください
  - 状態が `AVAILABLE` であること
  - ネットワーク起点が `Internet` であること。Lambda 関数の大半と Step Functions は VPC の外から Access Point を呼ぶためです。VPC 起点の Access Point は、そのままでは使えません。ネットワーク起点は作成後に変えられないので、使えないときは、インターネット起点の Access Point を作り直します（確認と、VPC 起点での失敗の形は、本番投入前の確認項目にあります。VPC 起点でのこのコードの実行は、測っていません）
  - Access Point のファイルシステムユーザーが、対象のファイルを読めること。取り除く実行では、そのユーザーが親ディレクトリに書けることも要ります
- Access Point がまだないとき: 既存のボリュームには、`aws fsx create-and-attach-s3-access-point` か FSx のコンソールで付けます。ボリュームがマウントされている（ジャンクションパスがある）ことが条件です（[Creating access points](https://docs.aws.amazon.com/fsx/latest/ONTAPGuide/create-access-points.html)、2026-12-08 確認）。試すためのファイルシステムごと用意したいときは、このコードの検証用環境がある Hub の [S3 Access Points のコピー検証環境](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/tree/main/examples/s3-access-points-copy)（英語）が、使い捨ての環境を、テンプレート 1 つとスクリプトで作って消します。日本語の手順は[再構築手順のノート](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/blob/main/docs/ja/domains/data-utilization/notes/s3ap-copy-test-environment.md)にあります。その README の「Using this environment with archive-verify-delete」の表に、このコードの `AccessPointAlias`、`AccessPointArn`、`VolumeUuid`、`OntapManagementIp`、`OntapSecretArn`、`VpcId`、`SubnetIds` を、その環境のどの値から取るかが書かれています。費用と後始末は、同じ README の「Cost」と「Teardown」を先に読みます。本番の設計ではありません
- 試すファイル: 128 KiB 以上のファイル 5 つ以下。これより小さいファイルは、既定で選ばれません（`MinFileSizeBytes`）
- アーカイブ用バケットの名前（スタックが新しく作ります）と、承認の依頼を受け取るメールアドレス

Access Point のエイリアス、ARN、状態、付いているボリューム、ファイルシステムユーザー、ネットワーク起点は、次のコマンドで取ります。`Identity` の `Type` が `UNIX` か `WINDOWS` で、ユーザー名は `UnixUser` か `WindowsUser` の `Name` にあります（AWS CLI のモデルの `FileSystemIdentity` による。実機の出力は、この README では確かめていません）。

```bash
aws fsx describe-s3-access-point-attachments \
  --query "S3AccessPointAttachments[].{Name:Name,State:Lifecycle,Alias:S3AccessPoint.Alias,Arn:S3AccessPoint.ResourceARN,Volume:OntapConfiguration.VolumeId,Identity:OntapConfiguration.FileSystemIdentity}"
aws s3control get-access-point --account-id <12 桁のアカウント ID> --name <Access Point の名前> --query NetworkOrigin
```

### 手順

1. リポジトリのルートで、このコードのディレクトリへ移り、`samconfig.toml` を作ります。

   ```bash
   cd solutions/data-lifecycle/archive-verify-delete
   cp samconfig.toml.example samconfig.toml
   ```

2. `samconfig.toml` の次の 4 つだけを、自分の値に置き換えます。残りは既定のままで動きます。`AccessPointArn` は、サンプルのアカウント ID とリージョンも置き換えます。

   | パラメーター | 値 |
   |---|---|
   | `AccessPointAlias` | Access Point を調べるコマンドの `Alias`。末尾の `-ext-s3alias` まで全部 |
   | `AccessPointArn` | Access Point を調べるコマンドの `Arn` |
   | `ArchiveBucketName` | スタックが作る新しいバケットの名前。S3 の全アカウントで一意にします |
   | `NotificationEmail` | 承認の依頼を受け取るアドレス。試すだけなら、受信できなくても通ります（手順 4 の補足） |

   `<stack>` は、`samconfig.toml` の `stack_name`（サンプルの値は `fsxn-s3ap-archive-verify-delete`）です。以降のコマンドの `<stack>` は、この値に置き換えます。東京リージョン（`ap-northeast-1`）以外で試すときは、`samconfig.toml` の `region` と `AccessPointArn` のリージョンを同じ値にします。

3. ビルドしてデプロイします。変更セットの確認（`confirm_changeset = true`）には `y` を答えます。

   ```bash
   sam build && sam deploy
   ```

   スタックの状態が `CREATE_COMPLETE` になれば成功です。Access Point のポリシーは、dry run には要りません（同じアカウントでは、ポリシーなしで通ることを確認しました。「実機の通しで確かめた挙動」）。本番の前に付けます（[デプロイの後に付ける Access Point のポリシー](#デプロイの後に付ける-access-point-のポリシー)）。`ROLLBACK_COMPLETE` で終わったとき、SSO のトークン切れで止まったとき、前の検証の `samconfig.toml` を残したいときは、[最初の実行でのつまずきと対処](#最初の実行でのつまずきと対処)を見ます。

4. SNS の購読を確認します。`NotificationEmail` に届いたメールの確認のリンクを押します。押さないと、承認の依頼のメールが届かず、承認の待ちで止まります。

   ```bash
   aws cloudformation describe-stacks --stack-name <stack> --query 'Stacks[0].Outputs' > outputs.json
   aws sns list-subscriptions-by-topic --topic-arn <NotificationTopicArn> \
     --query 'Subscriptions[].SubscriptionArn'   # PendingConfirmation が残っていないこと
   ```

   `NotificationEmail` でメールを受信できないときも、試す実行は最後まで通ります。承認のタスクトークンは Parameter Store の `/<stack>/approvals/<runId>` にあり、`runId` は手順 5 で自分が決めるので、手順 6 にメールは要りません。この場合、承認の依頼と結果のメールは届きません。購読は `PendingConfirmation` のままです。2026-12-08 に、受信できない `example.com` のアドレスでデプロイし、承認から削除まで通ることを確認しました（1 回）。`NotificationEmail` には、パラメーターの `AllowedPattern` に合う値を入れます。

5. dry run を始めます。`<ArchiveStateMachineArn>` は `outputs.json` にあります。`runId` は自分で決めます（省略すると、Step Functions の実行の名前が使われます）。戻しと中断の整理で同じ `runId` を使うので、控えてください。

   `prefix` は、Access Point から見たキーのプレフィックスです。ボリュームのルートからの相対パスで、末尾は `/` にします。次のコマンドで、先頭にあるフォルダと、その下の 128 KiB 以上のファイルを調べ、該当が 5 つ以下になるフォルダを選びます（この 2 つのコマンドは、この README のために実行していません）。

   ```bash
   aws s3api list-objects-v2 --bucket <AccessPointAlias> --delimiter / --max-items 20 \
     --query 'CommonPrefixes[].Prefix'
   aws s3api list-objects-v2 --bucket <AccessPointAlias> --prefix <フォルダ>/ --max-items 50 \
     --query 'Contents[?Size>=`131072`].[Key,Size]'
   ```

   ```bash
   aws stepfunctions start-execution --state-machine-arn <ArchiveStateMachineArn> \
     --input '{"runId": "trial-001", "olderThanDays": 0, "prefix": "<試すファイルがあるフォルダ>/", "maxFiles": 5, "storageClass": "GLACIER"}'
   ```

   `storageClass` を省くと `DEEP_ARCHIVE`（最小保管期間 180 日）にコピーされます。例では、試す費用を抑えるため `GLACIER`（90 日）を明示しています。`olderThanDays` が 0 なので、`prefix` の下の、128 KiB 以上のファイルすべてが対象になります。本番では、選びたい日数を入れます。

6. 承認の依頼のメール（件名 `Approval needed: archive run trial-001`）が届くまで待ち、承認します。メールを受信できないときは、依頼を待たずに次のコマンドで承認できます（手順 4 の補足）。dry run も承認を待ちます。承認しないと、`ApprovalTimeoutHours`（既定 72 時間）で終わり、結果は `REJECTED_OR_TIMED_OUT` になります。dry run では、起動者と承認者を分ける検査は動かないので（段階 7 は `dryRun=false` のときだけ）、試すときは、自分の主体で承認できます。必要な権限は、トークンを読む `ssm:GetParameter` と KMS の復号、`states:SendTaskSuccess` です。

   ```bash
   TOKEN=$(aws ssm get-parameter --name /<stack>/approvals/trial-001 --with-decryption --query Parameter.Value --output text)
   aws stepfunctions send-task-success --task-token "$TOKEN" \
     --task-output "{\"approved\": true, \"approver\": \"$(aws sts get-caller-identity --query Arn --output text)\"}"
   ```

   本番の承認の決め方、承認者のロール、拒否の操作は、[承認の操作](#承認の操作)にあります。

7. 結果を確かめます。実行が `SUCCEEDED` で、結果のファイルの `outcome` が `DRY_RUN_COMPLETED` なら成功です。元のファイルはボリュームに残っています。

   ```bash
   aws s3 cp s3://<ArchiveBucketName>/manifests/trial-001-result.json -
   ```

   | `outcome` | 意味 |
   |---|---|
   | `DRY_RUN_COMPLETED` | コピーして整合性をチェックし、承認を受けて終わった。削除はしていない |
   | `NO_FILES` | 条件に合うファイルが 0 件だった。`prefix`、`olderThanDays`、`MinFileSizeBytes`、除外を見直す |
   | `NO_VERIFIED_FILES` | ファイルは選ばれたが、コピーの整合性チェックに通ったものが 0 件だった。台帳の `MISMATCH` と `FAILED` の項目を見る |
   | `REJECTED_OR_TIMED_OUT` | 承認が拒否されたか、`ApprovalTimeoutHours` が過ぎた。何も取り除かれていない |
   | `COMPLETED_WITH_ERRORS` | 削除の滞留、失敗、不一致が残った（dry run では `FAILED` と `MISMATCH`）。[障害時の対処](#障害時の対処)へ |

   実行が失敗したときは、Step Functions のコンソールで実行の履歴を開き、失敗した状態の `error` と `cause` を読みます。ログは `/aws/vendedlogs/states/<stack>-archive` にあります。ファイルのキーは、ログに出ません。

### dry run の後始末

dry run のコピーは、アーカイブ用バケットの `<ArchivePrefix>trial-001/` の下に残ります。dry run のたびに別の `runId` でコピーが増え、コピーごとに最小保管期間の料金が発生します。不要なコピーは、このスタックの関数には削除の権限がないので、権限のある主体が消します。最小保管期間より前に消すと、残りの日数分が課金されます。

```bash
aws s3 rm s3://<ArchiveBucketName>/<ArchivePrefix>trial-001/ --recursive
```

`EnableArchiveVersioning=true` のときは、削除マーカーと古い版が残ります。試すスタックを撤去する手順は、[更新、撤去、作り直し](#更新撤去作り直し) にあります。

次は、[最初の取り除き（テスト用）](#最初の取り除きテスト用)です。

### 最初の取り除き（テスト用）
dry run の次に、テスト用のファイルを実際に取り除いて、承認、取り除きの条件の確認、台帳の記録までを確かめます。この実行で取り除いたファイルが、[最初の戻し](#最初の戻し)の対象になります。取り除いたファイルは元のパスで開けなくなるので、取り除いてよいテスト用のファイルを 1〜3 個だけ使います。
この節の手順は、README の[起動時の入力](#アーカイブarchive-ステートマシン)の表と、コード（`functions/delete/handler.py`、`functions/approval/handler.py`、`shared/archive_verify/plan.py`）、`template.yaml` から導きました。この入力の組み合わせは、この README のために実行していません。承認から削除までの通しは、別の入力で 1 回確かめています（2026-12-08、[最初の dry run](#最初の-dry-run)の手順 4 の補足）。
始める前に、次を満たします。
- 取り除いてよいテスト用のファイル（128 KiB 以上）を、本番でないフォルダーに 1〜3 個置きます。128 KiB 未満のファイルは、既定では選ばれません（`MinFileSizeBytes`）。
- Access Point のユーザーが、そのファイルの親ディレクトリに書けるようにします。書けないと、コピーはできても `DeleteObject` が `AccessDenied` になり、項目は `DELETING` のまま、ファイルは残ります（[Access Point のファイルシステムユーザー](#access-point-のファイルシステムユーザー)）。
- 取り除いた後は、アーカイブ用バケットのコピーが、そのファイルの唯一の実体です（2 つ目のコピーを設定していないとき）。このコピーは、最初の戻しが済むまで消しません。dry run と同じく、保管料金と最小保管期間（`GLACIER` は 90 日、`DEEP_ARCHIVE` は 180 日）が発生します。

手順:
1. 承認の分担を決めます。
   - 2 人で試す場合: 起動する人と承認する人を、別の IAM ロールにします。`RequireSeparateApprover` は `true`（既定）のままにします（[承認者のロールと起動者のロールの例](#承認者のロールと起動者のロールの例)）。
   - 1 人で試す場合: 試すスタックだけ、`samconfig.toml` の `"RequireSeparateApprover=true"` を `"RequireSeparateApprover=false"` に替えて、`sam build && sam deploy` で更新します。承認待ちの実行がない間に行います（[更新、撤去、作り直し](#更新撤去作り直し)）。代わりに、起動した人が自分の実行を承認できるので、起動と承認を分ける検査は働きません。検証用の設定で、本番では `true` のままにします（[自分で承認すると `APPROVAL_REFUSED` になる](#自分で承認すると-approval_refused-になる)）。
2. 取り除く実行を始めます。`runId` は、dry run と別の値にします（使用済みの `runId` は入力エラーです）。`prefix` は、始める前に用意したテスト用のファイルがあるフォルダーで、末尾を `/` にします。`dryRun` は JSON の真偽値 `false` で、文字列 `"false"` は入力エラーです。
   ```bash
   aws stepfunctions start-execution --state-machine-arn <ArchiveStateMachineArn> \
     --input '{"runId": "trial-002", "olderThanDays": 0, "prefix": "<テスト用のファイルがあるフォルダ>/", "maxFiles": 3, "storageClass": "GLACIER", "dryRun": false}'
   ```
   `RequireSeparateApprover=true` のときは、入力に `requestedBy` を足し、値を起動する主体の ARN（`aws sts get-caller-identity --query Arn --output text` の出力）にします。`false` のときは省けます。
3. 承認します。承認の依頼のメール（件名 `Approval needed: archive run trial-002`）が届いたら、承認の前に、取り除く一覧を読み、取り除いてよいファイルだけが載っていることを確かめます（[承認の決め方](#承認の決め方)）。
   ```bash
   aws s3 cp s3://<ArchiveBucketName>/manifests/trial-002.json -
   ```
   承認と拒否のコマンドは、[承認のコマンド](#承認のコマンド)にあります。トークンは `/<stack>/approvals/trial-002` にあります。承認しないと、`ApprovalTimeoutHours`（既定 72 時間）で終わり、何も取り除かれません。
4. 結果を確かめます。次の 3 つがそろえば、取り除かれています。
   - 実行が `SUCCEEDED` で、結果のファイルの `outcome` が `COMPLETED` です。
     ```bash
     aws s3 cp s3://<ArchiveBucketName>/manifests/trial-002-result.json -
     ```
   - 台帳の項目の `status` が `DELETED` です。
     ```bash
     aws dynamodb get-item --table-name <stack>-ledger \
       --key '{"runId":{"S":"trial-002"},"key":{"S":"<キー>"}}' \
       --projection-expression '#s' --expression-attribute-names '{"#s":"status"}'
     ```
   - Access Point にそのキーがありません。
     ```bash
     aws s3api list-objects-v2 --bucket <AccessPointAlias> --prefix <キー>
     ```
   `outcome` が `COMPLETED_WITH_ERRORS` のときは、[障害時の対処](#障害時の対処)へ進みます。ほかの `outcome` の意味は、[最初の dry run](#最初の-dry-run)の手順 7 の表にあります。
5. 次は[最初の戻し](#最初の戻し)です。`runId` は `trial-002`、`keys` は取り除いたファイルのキーにします。
6. 1 人で試すために `RequireSeparateApprover=false` にしたスタックは、`true` に戻して更新するか、作り直します。

### 最初の戻し
アーカイブの実行で取り除いたテスト用のファイルを 1 つ戻して、待ちと結果を確かめます。テスト用の取り除き（`dryRun=false`。[最初の取り除き（テスト用）](#最初の取り除きテスト用)）の後に行います。dry run は何も取り除かないので、戻す対象がありません。取り除いたファイルは元のパスで開けないので、戻すには復元の要求と待ちが要ります。待ちは、ストレージクラスと `tier` で、数分から 48 時間です。
1. 戻すファイルを決めます。`runId` は、取り除いたアーカイブの実行のもの（例では `trial-002`）、`keys` は、アーカイブの入力で選んだときの、そのファイルのキーです。台帳で `DELETED` のファイルが対象になります。
2. `restore` のステートマシン（スタックの出力 `RestoreStateMachineArn`）を始めます。`restoreRunId` は自分で決めます。結果のファイルの名前に入ります。`tier` は `Expedited`、`Standard`、`Bulk` のどれかで、省くと `Bulk` です。
   ```bash
   aws stepfunctions start-execution --state-machine-arn <RestoreStateMachineArn> \
     --input '{"runId": "trial-002", "keys": ["<キー>"], "tier": "Standard", "restoreRunId": "restore-001"}'
   ```
3. 待ちます。実行は、`RestorePollMinutes`（既定 30 分）ごとに、復元が終わったかを確かめます。S3 Glacier Flexible Retrieval の `Standard` では、256 KiB のファイルの 1 つ目が、要求の 3 時間 10 分後に戻りました（1 回の観測。[戻し](#戻し)）。複数のファイルを戻すときは、`MapConcurrency` が 1 だと、待ちが件数ぶん積み上がります。
4. 結果を確かめます。実行が `SUCCEEDED` で、実行の出力の `reapply.outcome` が `COMPLETED` なら、ファイルは Access Point に戻り、台帳の SHA-256、CRC64NVME、大きさと一致しました（台帳の項目は `RESTORE_VERIFIED`）。`COMPLETED_WITH_ERRORS` のときは、[戻し](#戻し)にある 4 つの条件を見ます。結果のファイルは、次のコマンドで読めます。2026-12-08 の実機の戻し（2 回）では、結果のファイルは書かれず、結果は実行の出力にだけありました。読めないときは、実行の出力を読みます。この 2 つのコマンドは、この README のために実行していません。
   ```bash
   aws s3 cp s3://<ArchiveBucketName>/manifests/trial-002-restore-restore-001-result.json -
   aws s3api list-objects-v2 --bucket <AccessPointAlias> --prefix <キー>
   ```
5. 戻したファイルの所有者、モード、更新時刻は、元と違います。付け直す手順は、[属性の付け直し](#属性の付け直し)にあります。

入力の全項目は、[戻し（`restore` ステートマシン）](#戻しrestore-ステートマシン)にあります。

次は、[本番投入前の確認項目](#本番投入前の確認項目)のうち、「対象」が「アーカイブ」と「共通」の行を通します。そのあと[本番の実行](#本番の実行)を行います。

### 本番の実行

先に[最初の取り除き（テスト用）](#最初の取り除きテスト用)と[最初の戻し](#最初の戻し)を行います。本番のボリュームに削除を許す前に、[本番投入前の確認項目](#本番投入前の確認項目)のうち、「対象」が「アーカイブ」と「共通」の行を通します。削除まで行う実行は、`"dryRun": false` を JSON の真偽値で渡し、起動する主体の ARN を `requestedBy` に入れます。文字列の `"false"` は入力エラーになり、削除されません。

```bash
aws stepfunctions start-execution --state-machine-arn <ArchiveStateMachineArn> \
  --input "{\"runId\": \"prod-001\", \"olderThanDays\": 365, \"prefix\": \"projects/\", \"maxFiles\": 20, \"storageClass\": \"GLACIER\", \"dryRun\": false, \"requestedBy\": \"$(aws sts get-caller-identity --query Arn --output text)\"}"
```

承認は、起動した人とは別の主体で行います（[承認の操作](#承認の操作)）。実行が `SUCCEEDED` で、結果のファイルの `outcome` が `COMPLETED` なら、台帳は `DELETED` で、元のファイルは Access Point から消えています。確かめるコマンドは、[最初の取り除き（テスト用）](#最初の取り除きテスト用)の手順 4 と同じです（`runId` を替えます）。`COMPLETED_WITH_ERRORS` のときは、[障害時の対処](#障害時の対処)へ進みます。

## 取り込みの最初の実行

取り込みは、S3 バケットのオブジェクトを、Access Point 経由で FSx for ONTAP のボリュームへファイルとしてコピーします。何も取り除きません。アーカイブと違い、取り込みの入力に `dryRun` はありません（入力の検査は `shared/archive_verify/ingest.py` の `validate_ingest_input` にあります）。代わりに、`requireApproval` の既定値 `true` が、最初の実行の安全策になります。実行は、取り込む一覧を `manifests/<runId>.json` に書いて承認を待ち、承認の前には何もコピーしません。承認を拒否すれば、何もコピーされずに終わります。処理の全体は、[処理の流れの「取り込み」](#取り込み)にあります。

### 取り込みの前提

- 道具、デプロイする権限、Access Point の条件は、アーカイブと同じです（[用意するもの](#用意するもの)）。
- 取り込み元のバケット 1 つ。Access Point と同じリージョンの汎用バケットで、アーカイブ用バケットとは別です。スタックはこのバケットを作りません。SSE-KMS で暗号化したバケットは、デプロイの後に、`IngestFunctionRole` と `IngestStateMachineRole` の両方へ、そのキーの `kms:Decrypt` を足します。足さないと、全件が失敗します（[追加の確認結果](#追加の確認結果)）。
- 置き先。Access Point のファイルシステムユーザーが、置き先のディレクトリに書けることです。NTFS スタイルのボリュームでは、置き先の親ディレクトリの ACL に、このユーザー（またはそのグループ）を先に入れます（[取り込んだファイルへの権限と監査の適用](#取り込んだファイルへの権限と監査の適用)）。
- 試すオブジェクト。数件で、S3 Standard など、復元が要らないクラスのものを選びます。復元の要求が出るのは、S3 Glacier Flexible Retrieval と S3 Glacier Deep Archive のオブジェクトだけで、待ちと復元の料金が加わります（[取り込み](#取り込み)）。
- 起動する人と承認する人。`RequireSeparateApprover` の既定は `true` で、起動した人と同じ主体の承認は `APPROVAL_REFUSED` になります。1 人で試すときは、試すスタックだけ `RequireSeparateApprover=false` にします（検証用です。本番では `true` のままにします）。

### 取り込みの手順

1. 取り込み元のバケット名を入れて、デプロイします。必ず決める値は、アーカイブと同じ 4 つ（`AccessPointAlias`、`AccessPointArn`、`ArchiveBucketName`、`NotificationEmail`）と、取り込みの `IngestSourceBucketName` です。取り込みも `ArchiveBucketName` のバケットを使い、取り込む一覧と結果のファイルを `manifests/` に書きます。`samconfig.toml` の `"IngestSourceBucketName=\"\""` の行を、`"IngestSourceBucketName=<取り込み元のバケット名>"` に替えます。
   - スタックをまだ作っていないとき: [最初の dry run の手順](#手順)の 1〜4 を行います。
   - アーカイブ用にデプロイ済みのとき: 取り込みの実行中がないことを確かめて、`sam build && sam deploy` を実行します。変更セットでは、バケット、台帳テーブル、KMS キーの置き換えがないことを読みます（[デプロイ後に変えないパラメーター](#デプロイ後に変えないパラメーター)）。

   デプロイの後、スタックの出力にある `IngestStateMachineArn` を控えます。

   ```bash
   aws cloudformation describe-stacks --stack-name <stack> --query 'Stacks[0].Outputs' > outputs.json
   ```

2. Access Point にポリシーを付けているときは、取り込みのロールが入るように、ポリシーを作り直して付けます（[デプロイの後に付ける Access Point のポリシー](#デプロイの後に付ける-access-point-のポリシー)）。ポリシーを付けずに取り込みが通るかは、この README の記録から読み取れていません。

3. 取り込みを始めます。`runId` は自分で決め、使用済みの値は入力エラーになります。`maxFiles` は 5 にします（既定は 100）。`prefix` は取り込み元のバケットのキーの接頭辞で、`targetPrefix` は Access Point 上の置き先です。取り込み先のキーは `<targetPrefix><元のキー>` になります。`requestedBy` は、`RequireSeparateApprover=true` のとき必須です（`false` なら省けます）。

   ```bash
   aws stepfunctions start-execution --state-machine-arn <IngestStateMachineArn> \
     --input '{"runId": "ingest-trial-001", "sourceBucket": "<IngestSourceBucketName>", "prefix": "<試すオブジェクトがあるフォルダ>/", "targetPrefix": "ingest-trial/", "maxFiles": 5, "requestedBy": "<起動する主体の ARN>"}'
   ```

4. 承認します。承認の依頼のメールの件名は `Approval needed: ingest run ingest-trial-001` です。承認の前に、取り込む一覧（`manifests/ingest-trial-001.json`）を、アーカイブ用バケットから読めます。承認と拒否の操作は、アーカイブと同じです（[承認のコマンド](#承認のコマンド)。トークンは `/<stack>/approvals/ingest-trial-001` にあります）。一覧を見るだけで、何もコピーしないときは、拒否します。

5. 結果を確かめます。実行が `SUCCEEDED` で、結果のファイルの `outcome` が `COMPLETED` なら、全件が `INGEST_VERIFIED`（コピー先を読み直して整合性チェックが通った）か `EXISTS`（同じキーが Access Point に既にあり、上書きしなかった）です。

   ```bash
   aws s3 cp s3://<ArchiveBucketName>/manifests/ingest-trial-001-result.json -
   aws s3api list-objects-v2 --bucket <AccessPointAlias> --prefix ingest-trial/
   ```

   | `outcome` | 意味 |
   |---|---|
   | `COMPLETED` | 全件が `INGEST_VERIFIED` か `EXISTS` |
   | `COMPLETED_WITH_ERRORS` | `INGEST_MISMATCH`、`FAILED`、承認の期限切れなど、コピーされていない、または一致しない項目が残った。`INGEST_MISMATCH` のファイルは Access Point に残る。台帳の項目の状態と理由を読む |
   | `REJECTED_OR_TIMED_OUT` | 承認が拒否されたか、時間切れになった。何もコピーしていない |

   2 つ目のコマンド（`list-objects-v2`）は、この README のために実行していません。

### 取り込みの後始末

取り込んだファイルは、ボリュームに残ります。このコードは、取り込みでは何も取り除きません。不要なときは、ふだんのファイル操作で取り除きます。取り込みの一覧、結果、台帳の項目（`direction: INGEST`）は、アーカイブ用バケットと台帳に残ります。保持期間は、[本番投入前の確認項目](#本番投入前の確認項目)の「保持期間の決定」で決めます。

### 取り込みの本番の実行

最初の実行が通ったら、本番のボリュームへ取り込む前に、[本番投入前の確認項目](#本番投入前の確認項目)のうち、「対象」が「取り込み」と「共通」の行を通します。入力は、最初の実行（手順 3）と同じ形で、`runId` は新しい値にします。最初の実行と変える点は、次のとおりです。

- 起動する人と承認する人を分けます。`RequireSeparateApprover` は `true` のままにします（既定）。
- 置き先の親ディレクトリに、権限（NTFS スタイルは ACL、UNIX スタイルは所有者）と監査の設定を先に付けます（[取り込んだファイルへの権限と監査の適用](#取り込んだファイルへの権限と監査の適用)）。親の ACL に Access Point のユーザーがいないと、取り込みは `AccessDenied` で、何も作られません。
- S3 Glacier Flexible Retrieval か S3 Glacier Deep Archive のオブジェクトを取り込むときは、`ApprovalValidityHours`（既定 24）を、復元の待ちより長くします。待ちが長いと承認の期限が切れ、そのファイルはコピーされません（`NOT_APPROVED`、理由 `APPROVAL_EXPIRED`）。決め方は[選び方の根拠と警告](#選び方の根拠と警告)にあります。
- `maxFiles` を、最初の実行の 5 から、取り込みたい件数に変えます（既定は 100）。

## 最初の実行でのつまずきと対処

最初の dry run と、取り込みの最初の実行で起きたつまずきです（取り除きのテストは、[最初の取り除き（テスト用）](#最初の取り除きテスト用)）。環境によるもの（次の 5 項目）、取り込みに固有のもの（2 項目）、アーカイブの取り除きと取り込みに共通のもの（最後の 1 項目）があります。ここにない失敗は、[障害時の対処](#障害時の対処)にあります。

### Python と `boto3` の導入

`tools/verify_approval_chain.py` は `boto3` を import するので、実行する Python に `python3 -m pip install boto3` で入れます。macOS で Homebrew の Python を使うと、PEP 668（システムの Python を外部管理とみなす規則）のために `pip install` が拒否されます。仮想環境（`python3 -m venv .venv && .venv/bin/python -m pip install boto3`）を作り、`.venv/bin/python tools/verify_approval_chain.py ...` で実行します（2026-12-08、Homebrew の Python 3.15 で、`boto3` がないと `ModuleNotFoundError: No module named 'boto3'` になることを確認）。`tools/render_access_point_policy.py` が import するのは標準ライブラリの `argparse`、`json`、`sys` だけです。

### Python のバージョンと `sam build`

Lambda 関数のランタイムは `python3.13` です（`template.yaml` の `Globals`）。手元の Python のバージョンが `sam build` に合うかは、確かめていません。手元に Python 3.13 がないときは、`sam build --use-container` で、コンテナの中でビルドできます（Docker が要ります。[Building applications with sam build](https://docs.aws.amazon.com/serverless-application-model/latest/developerguide/using-sam-cli-build.html)、2026-12-08 確認）。

### `ROLLBACK_COMPLETE` で終わったスタック

`aws cloudformation describe-stack-events --stack-name <stack>` で失敗の理由を読み、スタックを削除してから、直して再実行します。

### `sam deploy` での SSO トークンの失効

IAM Identity Center（SSO）のプロファイルで `sam deploy` を実行すると、`Error when retrieving token from sso: Token has expired and refresh failed` で終わることがあります（SAM CLI 1.169.0、1 回。同じ時刻に `aws sts get-caller-identity` は成功していました）。短期の認証情報を環境変数に出して再実行すると、通りました。

```bash
eval "$(aws configure export-credentials --format env)"
sam deploy
```

### 前の検証の設定を残したままの再実行

手順 1 の `cp` は、既にある `samconfig.toml` を上書きします。前の検証の値が入った `samconfig.toml` と `.aws-sam/` があるコードのディレクトリを、そのまま使いたくないときは、`sam build --build-dir <ディレクトリ> --cache-dir <ディレクトリ>` と `sam deploy --config-file <ファイル>` で、別の場所を指定します（2026-12-09、リポジトリのファイルを編集せずに通りました、1 回。`sam build` の出力先を変えたときに、`sam deploy` へ渡すテンプレートの指定は、確かめていません）。

### 取り込みが `AccessDenied` で、何も作られない

NTFS スタイルのボリュームで、置き先の親ディレクトリの ACL に、Access Point のユーザー（またはそのグループ）がないと、`CopyObject` が `AccessDenied` で拒否され、ファイルもディレクトリも作られません（ワークグループは 6/6、AD 参加は 7/7 が拒否された）。親の ACL を `icacls` か ONTAP REST で読み、変更の権限の ACE を足してから、取り込み直します（[取り込んだファイルへの権限と監査の適用](#取り込んだファイルへの権限と監査の適用)、[障害時の対処](#障害時の対処)）。

### SSE-KMS のバケットから取り込むと、全件が失敗する

`IngestFunctionRole` と `IngestStateMachineRole` の両方へ、そのキーの `kms:Decrypt` を足します（[取り込みの前提](#取り込みの前提)）。

### 自分で承認すると `APPROVAL_REFUSED` になる

`RequireSeparateApprover` の既定が `true` で、起動した人と同じ主体の承認は拒否されるためです。アーカイブの取り除き（`dryRun=false`）も同じです（dry run は、この検査が動きません）。1 人で試すときは、試すスタックだけ `RequireSeparateApprover=false` にします（検証用です。本番では `true` のままにします）。
## パラメーターの選択

`template.yaml` のパラメーターは 37 個あります。次の順に決めます。

1. 必ず決める 4 個（区分「必須」。グループ 1）。テンプレートに既定値がありません
2. 使う機能を選ぶ（次の「機能ごとに決めるパラメーター」）。使わない機能のパラメーターは、既定のまま（空）にします
3. 既定のままでよいかを確かめる（区分「既定可」の 17 個。「既定のままにしない条件」）

| 区分 | 個数 | 意味 |
|---|---|---|
| 必須 | 4 | 既定値がありません。自分の環境の値を必ず入れます |
| 既定可 | 17 | 既定値のままデプロイでき、動きます。見直す条件は「選び方」の列にあります |
| 条件付き | 16 | その機能を使うときだけ決めます。使わないなら、空（または既定値）のままにします |

値は `samconfig.toml` の `parameter_overrides` に書きます（[`samconfig.toml` の書き方](#samconfigtoml-の書き方)）。パラメーターの型、既定値、制約の正本は `template.yaml` の `Parameters` です。この README の表は、その内容を決める順に並べたものです。

各パラメーターの調べ方と選び方は、「グループごとの表」のグループ 1〜10 の表にあります。CloudFormation のコンソールでデプロイするときは、同じ番号と順のグループで表示されます（グループ名は英語です）。AWS CLI と `sam deploy` はグループを表示しないので、この README のグループごとの表がその代わりです（`AWS::CloudFormation::Interface` はコンソールだけが使うキーです。[AWS のドキュメント](https://docs.aws.amazon.com/AWSCloudFormation/latest/UserGuide/aws-cloudformation-interface.html)、2026-12-08 確認）。

### 機能ごとに決めるパラメーター

| 使いたいこと | 決めるパラメーター | 使わないとき |
|---|---|---|
| 最終アクセス時刻（`selection=ATIME`）で選ぶ。所有者、グループ、モード、更新時刻を台帳に記録する | グループ 8 の `VpcId`、`SubnetIds` と、グループ 9 の `OntapSecretArn`、`OntapManagementIp`、`VolumeUuid`（この 3 点は一緒に）。必要なら `OntapVerifySsl`、`OntapPathPrefix` | すべて空のまま。選択は更新時刻（`MTIME`）で行い、属性は記録されません |
| `LargeFileThresholdBytes`（既定 5 GiB）を超えるファイルを扱う | グループ 10 の `FargateImageUri` と、グループ 8 の `VpcId`、`SubnetIds`。必要なら `FargateAssignPublicIp`、`FargateCpu`、`FargateMemory`、`FargateTimeoutSeconds` | `FargateImageUri` を空のまま。しきい値を超えるファイルは対象から外れ、結果の `skipped` に数えられます |
| S3 バケットからボリュームへ取り込む | グループ 7 の `IngestSourceBucketName` | 空のまま。取り込みのステートマシンは作られません |
| コピーを 2 つにする | グループ 2 の `SecondCopyBucketName` | 空のまま。削除の後は、アーカイブ用バケットのオブジェクトが唯一のコピーになります |
| アーカイブ用バケットを KMS で暗号化する | グループ 2 の `ArchiveBucketKmsKeyArn` | 空のまま。SSE-S3 になります |
| 署名した承認の記録を、`delete` 関数以外の主体が検証する | グループ 4 の `AuditPrincipalArn`（`ApprovalSigning=true` のとき） | 空のまま |

### グループごとの表

表の「調べ方」は、コンソールの経路か、`aws` と ONTAP のコマンドです。「決める人」は役割で、組織によって同じ人が兼ねます。

#### グループ 1: 必ず決める 4 個（Access Point と通知先）

| 名前 | 区分 | 型と既定値 | 制約 | 調べ方 | 選び方 | 決める人と、一緒に決めるもの |
|---|---|---|---|---|---|---|
| `AccessPointAlias` | 必須 | String、なし | AllowedPattern: `^[a-z0-9-]+-ext-s3alias$` | コンソール: FSx for ONTAP の画面で「ボリューム」から対象の ONTAP ボリュームを開き、「S3」を選んで Access Point を開く（[Viewing access point details](https://docs.aws.amazon.com/fsx/latest/ONTAPGuide/access-points-details.html)、2026-12-08 閲覧）。CLI: `aws fsx describe-s3-access-point-attachments --query "S3AccessPointAttachments[].{Name:Name,State:Lifecycle,Alias:S3AccessPoint.Alias,Arn:S3AccessPoint.ResourceARN,Volume:OntapConfiguration.VolumeId}"` | 選ぶ値ではなく、アーカイブ元のボリュームに付いた Access Point の別名（`<名前>-<ランダム>-ext-s3alias`）を末尾まで貼ります。条件は 3 つです。`State` が `AVAILABLE` であること。ネットワーク起点が `Internet` であること。ファイルシステムユーザーが、対象のファイルを読み、取り除けること（作成後に変えられません）。WINDOWS ユーザーの Access Point へ取り込むときは、置き先の親ディレクトリの ACL に、このユーザー（またはそのグループ）を入れます（[取り込んだファイルへの権限と監査の適用](#取り込んだファイルへの権限と監査の適用)）。確認のコマンドと根拠は、「選び方の根拠と警告」の `AccessPointAlias` にあります | ストレージ管理者。`AccessPointArn`（同じ Access Point の別の書き方）、`ArchiveBucketName`（同じリージョン） |
| `AccessPointArn` | 必須 | String、なし | AllowedPattern: `^arn:aws[a-z-]*:s3:[a-z0-9-]+:[0-9]{12}:accesspoint/[a-z0-9-]+$` | `AccessPointAlias` の行のコマンドの `Arn`（`S3AccessPoint.ResourceARN`） | 同じ Access Point の ARN（`arn:aws:s3:<リージョン>:<12 桁>:accesspoint/<名前>`）。IAM に両方の形式が要り、エイリアスだけを渡すと、デプロイは通って実行時に拒否されます | ストレージ管理者。`AccessPointAlias` |
| `ArchiveBucketName` | 必須 | String、なし | AllowedPattern: `^[a-z0-9][a-z0-9.-]{1,61}[a-z0-9]$` | 調べる値ではなく、新しく付ける名前です。使われていないことは `aws s3api head-bucket --bucket <名前>` で確かめます（404 が返れば、その名前は使われていません。403 は、その名前のバケットがあり、自分に権限がない場合です）。命名規則: [General purpose bucket naming rules](https://docs.aws.amazon.com/AmazonS3/latest/userguide/bucketnamingrules.html)（2026-12-08 閲覧） | スタックが作る新しいバケットの名前です（既存の名前ではデプロイが失敗します）。名前は、同じパーティションの全アカウント、全リージョンで一意です。3〜63 文字の小文字、数字、ピリオド、ハイフンで、`-s3alias` で終わる名前は Access Point のエイリアス用に予約されていて使えません。Access Point と同じリージョンに作られます。スタックを消してもバケットは残る（`DeletionPolicy: Retain`）ので、組織の命名規則と、残す期間を決めてから付けます | 基盤管理者。`AccessPointArn`、`ArchivePrefix`、`SecondCopyBucketName`、`IngestSourceBucketName` |
| `NotificationEmail` | 必須 | String、なし | AllowedPattern: `^[^@\s]+@[^@\s]+\.[^@\s]+$`；MaxLength 254 | 調べる値ではありません。承認する人全員が受け取れる宛先（配布リスト）を使います | 承認の依頼と実行の結果が届く宛先です。SNS のメールの購読は、受信者が確認のリンクを押すまで有効にならず、確認されない購読は 48 時間で削除されます（[Amazon SNS email subscription setup](https://docs.aws.amazon.com/sns/latest/dg/sns-email-notifications.html)、2026-12-08 閲覧）。スタックが作る購読は 1 つです。複数の人に送るときは、デプロイ後に購読を足します。個人のアドレスにすると、その人が不在のとき承認の依頼に誰も気づきません | 承認者の組織。`ApprovalTimeoutHours`、`ApprovalAlarmHours` |

#### グループ 2: アーカイブ用バケットと 2 つ目のコピー

| 名前 | 区分 | 型と既定値 | 制約 | 調べ方 | 選び方 | 決める人と、一緒に決めるもの |
|---|---|---|---|---|---|---|
| `ArchivePrefix` | 既定可 | String、`data/` | AllowedPattern: `^([A-Za-z0-9_-][A-Za-z0-9._-]*/)+$` | 調べる値ではありません | バケットの中の置き場所です。末尾が `/` の 1 つ以上のパス（例 `data/`、`archive/2026/`）にします。空にしません。IAM は `<ArchivePrefix>*` への読み取りを許すので、空だとマニフェストを含むバケット全体に広がり、`/` がないと `data` が `database/` にも一致します。保存されるキーは `<ArchivePrefix><runId>/<元のキー>` です | 基盤管理者。`ArchiveBucketName` |
| `EnableArchiveVersioning` | 既定可 | String、`false` | AllowedValues: true, false | 調べる値ではありません | `false` では、同じキーへの上書きが前のオブジェクトの削除になり、最小保管期間があるクラスでは早期削除の料金がかかりえます。キーに `runId` が入るので、通常の実行は同じキーを上書きしません。誤上書きから戻せるよう版を残したいときは `true` にします。保管量は増え、版も権限があれば消せるので Object Lock の代わりにはなりません。`false` のとき、テンプレートはバージョニングを「一度も有効にしていない」状態ではなく `Suspended`（一時停止）に設定します（`aws s3api get-bucket-versioning` が `Suspended` を返します）。この状態で `DeleteObject` を呼ぶと、バージョン ID が `null` の削除マーカーが付き、そのキーは読めなくなります。`true` のときの削除マーカーと違い、前の版は残りません（2026-12-08、1 回。`Suspended` の返答と、削除後の一覧に `null` の削除マーカーだけが見えたことを確認。上書きでは試していません）。版を残すには `true` にします | セキュリティ担当と基盤管理者。`ArchiveBucketKmsKeyArn` |
| `ArchiveBucketKmsKeyArn` | 条件付き | String、空（SSE-S3） | AllowedPattern: `^$\|^arn:aws[a-z-]*:kms:[a-z0-9-]+:[0-9]{12}:key/(mrk-[0-9a-f]{32}\|[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})$` | `aws kms describe-key --key-id alias/<別名> --query KeyMetadata.Arn --output text`（[KeyMetadata](https://docs.aws.amazon.com/kms/latest/APIReference/API_KeyMetadata.html)、2026-12-08 閲覧）。バケットと同じリージョンのキー | 空は SSE-S3、値ありは SSE-KMS です。鍵の利用を監査したい、鍵の無効化で読めなくしたい、組織の規程が KMS を求める、のどれかのときに指定します。別名ではなくキーの ARN（`key/<ID>`）を渡します（IAM の文がキーを ARN で指すため）。鍵の月額と KMS のリクエストの料金がかかります。単価はリージョンと日付を [AWS KMS の料金](https://aws.amazon.com/kms/pricing/) で確かめます | セキュリティ担当。`EnableArchiveVersioning`、`IngestSourceBucketName`（取り込みの元バケットの KMS とは別） |
| `SecondCopyBucketName` | 条件付き | String、空（作らない） | AllowedPattern: `^$\|^[a-z0-9][a-z0-9.-]{1,61}[a-z0-9]$` | `aws s3api list-buckets --query "Buckets[].Name"`、リージョンは `aws s3api get-bucket-location --bucket <名前>` | 空では、削除の後のコピーがアーカイブ用バケットの 1 つだけになります（承認の通知にそう書かれます）。値ありでは、同じリージョンの既存の別バケットにもコピーして、同じ整合性チェックをします。別リージョンは使えません（Access Point から別リージョンのバケットへの直接のコピーは `AccessDenied` だった。「制約と未確認事項」）。障害や誤削除に備えてコピーを 2 つにする要件があるときだけ指定します。バケットは事前に作っておきます（スタックは作りません） | データの持ち主とセキュリティ担当。`ArchiveBucketName`（別のバケットにする） |

#### グループ 3: 選ぶファイルの条件

| 名前 | 区分 | 型と既定値 | 制約 | 調べ方 | 選び方 | 決める人と、一緒に決めるもの |
|---|---|---|---|---|---|---|
| `MinFileSizeBytes` | 既定可 | Number、`131072`（128 KiB） | 0 以上 | 調べる値ではありません。ボリュームの小さいファイルの数は、マウントしたホストで `find <マウント先> -type f -size -128k -print -quit` などで有無を見ます | これ未満のファイルは選びません。S3 Standard-IA、S3 One Zone-IA、S3 Glacier Instant Retrieval は 1 オブジェクトに最低 128 KB を課金し、S3 Glacier Flexible Retrieval と S3 Glacier Deep Archive は 1 オブジェクトに 40 KB のメタデータを足します（[S3 のストレージクラスの比較](https://docs.aws.amazon.com/AmazonS3/latest/userguide/storage-class-intro.html#sc-compare)）。小さいファイルが多いボリュームでは、件数 × 40 KB が実体より大きくなりえます。実行ごとに、起動時の入力 `minSizeBytes` で下げられます | データの持ち主。`storageClass`（起動時の入力） |
| `ExcludePatterns` | 既定可 | CommaDelimitedList、VM のディスクイメージ、DB のデータとログ、表形式のメタデータの 16 パターン（全文は `template.yaml`） | なし | ボリュームにどの種類のファイルがあるかを、マウントしたホストで拡張子ごとに調べます（例 `find <マウント先> -type f -name '*.parquet' -print -quit`）。どのアプリがどのディレクトリを開いたままにするかは、アプリの担当者に聞きます | 既定は出発点で、完全な一覧ではありません。開いたまま書き続けるファイルと、他のファイルと一体で意味を持つファイル（例 `*.parquet`）の型を、自分の環境に合わせて足します。**スタックのパラメーターに値を書くと、既定の一覧は置き換わります**（足されません）。空にできるのは、この種のファイルがボリュームに 1 つもないときだけです。足し方は、「選び方の根拠と警告」の `ExcludePatterns` にあります | データの持ち主とアプリの担当者。`ExcludePrefixes` |
| `ExcludePrefixes` | 既定可 | CommaDelimitedList、空 | なし | 保全（リーガルホールド）、監査、係争中などで触ってはいけないフォルダを、データの持ち主と法務に聞いて一覧にします | 触ってはいけないフォルダの接頭辞（例 `legal-hold/`）をカンマで並べます。スタックの値は常に適用され、起動時の入力では追加だけで外せません。保全の対象かどうかは導入する組織の法務の判断で、このコードは代わりをしません。保全の対象があるなら、空のままにしません | データの持ち主。`ExcludePatterns` |
| `LargeFileThresholdBytes` | 既定可 | Number、`5368709120`（5 GiB） | 1048576〜5368709120 | 調べる値ではありません。Lambda の読み取り速度は、小さい `maxFiles` の `dryRun=true` を 1 回回し、`record` 関数の所要時間から見積もります | これを超えるファイルは Fargate が処理します。`FargateImageUri` が空だと対象から外れ、`skipped` に数えられます。既定は 1 回の `CopyObject` の上限です。Lambda は 15 分で打ち切られるので、1 本の読み取り速度 × 900 秒がこの値より小さいなら下げます（1 回の測定は 5.3 GB を 69.8 秒、約 76 MB/s）。範囲は 1 MiB〜5 GiB です | 基盤管理者。`FargateImageUri`、`FargateCpu`、`FargateMemory` |

#### グループ 4: 承認と職務の分離

| 名前 | 区分 | 型と既定値 | 制約 | 調べ方 | 選び方 | 決める人と、一緒に決めるもの |
|---|---|---|---|---|---|---|
| `RequireSeparateApprover` | 既定可 | String、`true` | AllowedValues: true, false | 調べる値ではありません | `true` では、削除する実行に起動者の ARN（`requestedBy`）が要り、承認者が同じ主体なら拒否します。本番では `true` のままにします。`false` は検証用で、起動者による自己承認を許します。値は呼び出す側の申告で、実際の主体は CloudTrail で確かめます。起動と承認の IAM ロールを分けて、初めて職務の分離になります | セキュリティ担当。`ApprovalSigning`、`requestedBy`（起動時の入力） |
| `ApprovalSigning` | 既定可 | String、`true` | AllowedValues: true, false | 調べる値ではありません | `true` では、承認ごとに KMS の非対称キーで署名し、削除の前に検証します。台帳やマニフェストの書き換えを、削除の前に検出します。費用はキー 1 つと `Sign`、`Verify` のリクエストです（単価は [AWS KMS の料金](https://aws.amazon.com/kms/pricing/) で確かめる）。`false` はキーを作らず、承認の記録の改ざんを検出しません。本番で `false` にするかは、組織が決めます。署名キーはスタックを削除しても残り、月額が続きます（[署名キーの保存](#署名キーの保存)）。`true` → `false` → `true` と切り替えると、署名キーが新しく作られ、切り替え前に承認した取り込みはすべて `APPROVAL_SIGNATURE_INVALID` で拒否されました（2026-12-08、2 回の実行の全 10 ファイル）。承認待ちの実行がない状態で切り替え、承認済みで未実行の取り込みと削除は、承認からやり直します（[署名キーの保存](#署名キーの保存)） | セキュリティ担当。`AuditPrincipalArn`、`RequireSeparateApprover` |
| `AuditPrincipalArn` | 条件付き | String、空（検証できるのは delete 関数のロールだけ） | AllowedPattern: `^$\|^arn:aws[a-z-]*:iam::[0-9]{12}:(role\|user)/[A-Za-z0-9+=,.@_/-]+$` | `aws iam get-role --role-name <名前> --query Role.Arn --output text` | `tools/verify_approval_chain.py` を実行する監査用の IAM ロール（またはユーザー）の ARN です。`kms:Verify` と `kms:GetPublicKey` だけが許され、`kms:Sign` は付きません。assumed-role のセッション ARN は渡しません。キーポリシーがこの ARN を名指しするので、ロールはデプロイの前に作ります（[承認者のロールと起動者のロールの例](#承認者のロールと起動者のロールの例)）。`ApprovalSigning=false` のときは無視されます | 監査担当。`ApprovalSigning` |
| `ApprovalTimeoutHours` | 既定可 | Number、`72` | 1〜720 | 承認する人に、いつまでに応答できるかを聞きます | 範囲は 1〜720。承認の待ちがこの時間を超えると、実行は `States.Timeout` で終わり、何も取り除かれません（1 時間で確認）。連休をまたぐ運用では長く、当日中に決める運用では短くします | 承認者の組織。`ApprovalAlarmHours`（これより小さくする）、`NotificationEmail` |
| `ApprovalValidityHours` | 既定可 | Number、`24` | 1〜720 | 件数と `MapConcurrency` から、承認の後の削除の所要を見積もります（256 KiB のファイル 1,000 個の実行は、`MapConcurrency=1` で全体 69 分 10 秒、10 で 7 分 7 秒。承認の待ちを含み、1 回ずつの値） | 範囲は 1〜720。承認から削除が済むまでの許容時間です。短いと、削除が済む前に承認が失効し、残りは `VERIFIED` に戻って再承認が要ります。長いと、承認の後に実行を止めたとき、承認済みの項目が有効なままの時間が延びます。取り込みでは、S3 Glacier の復元の待ちも、この時間に含まれます。既定の 24 は、S3 Glacier Deep Archive の `Bulk` に足りません。S3 Glacier Flexible Retrieval の `Standard` は、5 ファイルを `MapConcurrency=5` で取り込んだとき、復元が 3 時間 1 分〜3 時間 11 分で終わり、実行の全体は 3 時間 30 分 26 秒でした。このとき `ApprovalValidityHours=1` は 5/5 が `APPROVAL_EXPIRED`、24 は 5/5 が `INGEST_VERIFIED` でした（2026-12-09、各 1 回）。 S3 Glacier Deep Archive の `Bulk` は、`ApprovalValidityHours=72`、`MapConcurrency=5` で 36 時間 31 分 36 秒、5/5 が `INGEST_VERIFIED` でした。S3 Glacier Flexible Retrieval の `Standard` の直列の 5 ファイルは、`MapConcurrency=1`、24 で 17 時間 31 分 14 秒でした（2026-12-10、各 1 回。[追加の確認結果](#追加の確認結果)）。`Standard` 以下の取り出しで取り込むなら、復元の所要に `RestorePollMinutes` の遅れを足した時間より長くします。AWS の復元時間は通常の所要なので、さらに余裕を足します。根拠は、1 つの環境の各 1 回の観測で、一般則ではありません（[取り込み](#取り込み)）。根拠は、「選び方の根拠と警告」の `ApprovalValidityHours` にあります | セキュリティ担当と運用担当。`MapConcurrency`、`ApprovalTimeoutHours` |
| `ApprovalAlarmHours` | 既定可 | Number、`24` | 1〜720 | 調べる値ではありません | 範囲は 1〜720。承認の依頼がこの時間より長く答えを待つと `ApprovalPendingAlarm` が鳴ります。`ApprovalTimeoutHours` より小さくします（大きいと、警報の前に時間切れで終わります）。測定は 15 分ごとなので、1 時間未満にしても 15 分刻みでしか反応しません | 運用担当。`ApprovalTimeoutHours`、`NotificationEmail` |

#### グループ 5: 並列度と戻しの待ち

| 名前 | 区分 | 型と既定値 | 制約 | 調べ方 | 選び方 | 決める人と、一緒に決めるもの |
|---|---|---|---|---|---|---|
| `MapConcurrency` | 既定可 | Number、`1` | 1〜1000 | CloudWatch のファイルシステムのメトリクス `DataReadBytes` と `NetworkThroughputUtilization`、業務のクライアントのレイテンシを、実行中に見ます | 同時に処理するファイルの数で、アーカイブと戻しの両方で使われます。各ファイルは 2 回読まれ、同じボリュームが業務の読み書きも受けるので、既定は 1 です。上げる前に、業務への影響を測ります。実測値と、Lambda の同時実行数の上限に当たったときの動作は、「選び方の根拠と警告」の `MapConcurrency` と[並列度の決め方](#並列度の決め方)にあります。取り込みで S3 Glacier の `Standard` 以下の復元を使うときは、1 のままだと復元を 1 ファイルずつ待ちます（5 ファイルの直列は 17 時間 31 分 14 秒でした。[取り込み](#取り込み)）。上げると、復元の要求が同時に出ます（`MapConcurrency=5` で 5 つの要求が 2 秒の間に出て、3 時間 1 分〜3 時間 11 分で終わりました。2026-12-09、2 つのスタックで各 1 回）。承認の有効期間との関係は、`ApprovalValidityHours` の行にあります | 運用担当とストレージ管理者。`ApprovalValidityHours`、`RestorePollMinutes` |
| `RestorePollMinutes` | 既定可 | Number、`30` | 1〜720 | AWS が通常の所要として記載する時間（保証や最大値の記載ではありません）: S3 Glacier Flexible Retrieval は `Expedited` が 1〜5 分、`Standard` が 3〜5 時間、`Bulk` が 5〜12 時間。S3 Glacier Deep Archive は `Standard` が 12 時間以内、`Bulk` が 48 時間以内（[Understanding archive retrieval options](https://docs.aws.amazon.com/AmazonS3/latest/userguide/restoring-objects-retrieval-options.html)、2026-12-12 閲覧） | 範囲は 1〜720。復元の完了を確かめる間隔です。短いと状態遷移が増え、長いと完了に気づくのが遅れます。復元が数分で終わる `Expedited` は短く、数時間かかる `Standard`、`Bulk` と S3 Glacier Deep Archive は既定以上にします。`RestoreMaxWaitHours` に対して短すぎる値は、スタックの作成と更新の時点で拒否されます（テンプレートの `Rules` の `RestorePollMinutes1FitsRestoreMaxWaitHours` から `RestorePollMinutes7FitsRestoreMaxWaitHours`。CloudFormation 本体での評価は、まだ確かめていません）。拒否される組は、`1` 分なら `RestoreMaxWaitHours` が 24 以上、`2` 分なら 48 以上、`3` 分なら 72 以上、`4` 分なら 96 以上、`5` 分なら 120 以上、`6` 分なら 143 以上、`7` 分なら 167 以上です。`8` 分以上は 168 時間まで受け付けます。`Expedited` で短い間隔にするときは、`RestoreMaxWaitHours` も下げます（例: `RestorePollMinutes=1` と `RestoreMaxWaitHours=6`）。`Rules` のない版のスタックでは、更新は通り、最初の戻し（`restore` の `select`）が `InvalidConfiguration` で失敗します。2026-12-08 に、`RestorePollMinutes=1` と `RestoreMaxWaitHours=72` で 1 回確認し、実行は開始の 1 秒後に失敗しました（`RestorePollMinutes=1 is too short for RestoreMaxWaitHours=72: the wait would add up to 60480 events`）。実行時の拒否（`restore` と `ingest` の `select`）は、`Rules` と別に残っています（[履歴の上限に収まる最小値](#復元の待ちの間隔)）。実測の待ち時間は、「選び方の根拠と警告」の `RestorePollMinutes` にあります | 運用担当。`RestoreMaxWaitHours`、`tier`（戻しの入力） |
| `RestoreMaxWaitHours` | 既定可 | Number、`72` | 1〜168 | 使うストレージクラスと `tier` の復元時間を、[Understanding archive retrieval options](https://docs.aws.amazon.com/AmazonS3/latest/userguide/restoring-objects-retrieval-options.html)（2026-12-12 閲覧）で確かめます | 範囲は 1〜168。待ちの上限で、超えた項目は `RESTORE_TIMEOUT` と報告されます。S3 Glacier Deep Archive の `Standard` は 12 時間以内、`Bulk` は 48 時間以内が AWS の記載（通常の所要）で、72 はその 48 時間に余裕を足した値にあたります。Deep Archive の `Bulk` を使わないなら下げられます | 運用担当。`RestorePollMinutes`、`storageClass`（起動時の入力） |

#### グループ 6: ログとデータの分類

| 名前 | 区分 | 型と既定値 | 制約 | 調べ方 | 選び方 | 決める人と、一緒に決めるもの |
|---|---|---|---|---|---|---|
| `DataClassification` | 既定可 | String、`RESTRICTED` | AllowedValues: INTERNAL, RESTRICTED, HIGHLY_RESTRICTED, CUI, CONFIDENTIAL | 元データの分類を、組織のデータ分類表で確かめます | マニフェスト、結果、承認の記録に書く分類のラベルです。台帳とマニフェストにはファイルのパスが入り、パスには個人の名前や案件の識別子が入りえるので、既定は `RESTRICTED` です。元データの分類が違うときは、そちらに合わせます。選べる値は `INTERNAL`、`RESTRICTED`、`HIGHLY_RESTRICTED`（企業向け）と、`CUI`、`CONFIDENTIAL`（公共向け）です（定義は `shared/data_classification.py`）。分類を決めるのは導入する組織です | データの持ち主。`ArchiveBucketKmsKeyArn` |
| `LogRetentionInDays` | 既定可 | Number、`90` | AllowedValues: 1, 3, 5, 7, 14, 30, 60, 90, 120, 150, 180, 365, 400, 545, 731, 1096, 1827, 2192, 2557, 2922, 3288, 3653 | 組織のログ保持の規程を確かめます | スタックが作るすべてのロググループの保持日数です。CloudWatch Logs が受け付ける値だけを指定できます（1、3、5、7、14、30、60、90、120、150、180、365、400、545、731、1096、1827、2192、2557、2922、3288、3653。[PutRetentionPolicy](https://docs.aws.amazon.com/AmazonCloudWatchLogs/latest/APIReference/API_PutRetentionPolicy.html)、2026-12-08 閲覧） | 運用担当。`StateMachineLogLevel` |
| `StateMachineLogLevel` | 既定可 | String、`ERROR` | AllowedValues: ALL, ERROR, FATAL, OFF | 調べる値ではありません | `ERROR`（失敗だけ）、`ALL`（すべて）、`FATAL`、`OFF` から選びます。実行のデータ（ファイルのキー）は、どのレベルでもログに入りません。調査のあいだだけ `ALL` にし、ログの量と `LogRetentionInDays` の兼ね合いを見ます | 運用担当。`LogRetentionInDays` |

#### グループ 7: 取り込み処理（任意）

| 名前 | 区分 | 型と既定値 | 制約 | 調べ方 | 選び方 | 決める人と、一緒に決めるもの |
|---|---|---|---|---|---|---|
| `IngestSourceBucketName` | 条件付き | String、空（取り込みを作らない） | AllowedPattern: `^$\|^[a-z0-9][a-z0-9.-]{1,61}[a-z0-9]$` | `aws s3api list-buckets --query "Buckets[].Name"`、リージョンは `aws s3api get-bucket-location --bucket <名前>`、暗号化は `aws s3api get-bucket-encryption --bucket <名前>` | 空では、取り込みのステートマシンを作りません。値ありでは、そのバケット 1 つの読み取りと復元の要求だけを許します。Access Point への `CopyObject` は同じリージョンだけなので、元のバケットも同じリージョンです（[Access point compatibility](https://docs.aws.amazon.com/fsx/latest/ONTAPGuide/access-points-for-fsxn-object-api-support.html)、2026-12-08 閲覧）。アーカイブ用バケットは指定しません（ステートマシンが拒否します）。SSE-KMS のバケットは、デプロイの後に `IngestFunctionRole` と `IngestStateMachineRole` の両方へ、そのキーの `kms:Decrypt` を足します。片方だけでは、失敗の段階が次へ移るだけです（2026-12-10、[追加の確認結果](#追加の確認結果)）。デプロイの後は、取り込みのロールが入るように Access Point のポリシーを作り直します。NTFS スタイルのボリュームへ取り込むと、ファイルの所有者は Access Point の WINDOWS ユーザー、ACL は置き先の親からの継承になります。元のオブジェクトの `file-owner` などのメタデータは所有者や ACL に反映されず、`reapply.sh` は NFS 用です（NTFS のボリュームで実行したときの挙動は測っていません）。手順と測定の結果は、[取り込んだファイルへの権限と監査の適用](#取り込んだファイルへの権限と監査の適用)にあります | データの持ち主とストレージ管理者。`ArchiveBucketName`（別にする）、Access Point のポリシー（再生成） |

#### グループ 8: ONTAP REST と Fargate が共有するネットワーク（任意）

| 名前 | 区分 | 型と既定値 | 制約 | 調べ方 | 選び方 | 決める人と、一緒に決めるもの |
|---|---|---|---|---|---|---|
| `VpcId` | 条件付き | String、空（ONTAP REST と Fargate を作らない） | AllowedPattern: `^$\|^vpc-[0-9a-f]{8,}$` | `aws fsx describe-file-systems --file-system-ids <fs-ID> --query "FileSystems[0].VpcId"` | ONTAP REST か Fargate を使うときに指定します。値は 1 つで、両方に使われます。ONTAP の管理エンドポイントへは、ファイルシステムの VPC から届くので、その VPC を指定します | 基盤管理者。`SubnetIds`、`OntapSecretArn`、`FargateImageUri` |
| `SubnetIds` | 条件付き | CommaDelimitedList、空 | AllowedPattern: `^$\|^subnet-[0-9a-f]{8,}$` | `aws fsx describe-file-systems --file-system-ids <fs-ID> --query "FileSystems[0].SubnetIds"` でファイルシステムのサブネットを見て、`aws ec2 describe-route-tables --filters Name=association.subnet-id,Values=<subnet-ID> --query "RouteTables[].Routes[].[DestinationCidrBlock,GatewayId,NatGatewayId]"` で行き先を見ます | `VpcId` の中のサブネットを、カンマ区切りで 1 つ以上書きます。ONTAP REST の関数と Fargate のタスクは、同じサブネットを使います。ONTAP REST の関数には、管理エンドポイントに加えて、Secrets Manager と S3 へ届く経路（NAT ゲートウェイか VPC エンドポイント）が要ります。Fargate の経路は `FargateAssignPublicIp` の行を見ます。両方を使うなら、NAT のある非公開サブネットにします。理由は、「選び方の根拠と警告」の `SubnetIds` と[ネットワークの前提](#ネットワークの前提)にあります | 基盤管理者。`VpcId`、`FargateAssignPublicIp` |

#### グループ 9: ONTAP REST API（任意。3 点は一緒に決める）

| 名前 | 区分 | 型と既定値 | 制約 | 調べ方 | 選び方 | 決める人と、一緒に決めるもの |
|---|---|---|---|---|---|---|
| `OntapSecretArn` | 条件付き | String、空 | AllowedPattern: `^$\|^arn:aws[a-z-]*:secretsmanager:[a-z0-9-]+:[0-9]{12}:secret:[A-Za-z0-9/_+=.@-]+$` | `aws secretsmanager describe-secret --secret-id <名前> --query ARN --output text`。末尾の `-XXXXXX` までを含む完全な ARN を使います（[describe-secret](https://docs.aws.amazon.com/cli/latest/reference/secretsmanager/describe-secret.html)、2026-12-08 閲覧） | 値は JSON の `{"username": "...", "password": "..."}` です。確認は、ONTAP のファイルシステム全体の管理者 `fsxadmin` で行いました。読み取り専用の REST ロールで足りるかは、測っていません。管理者のユーザーを入れるときは、その理由と範囲を承認者に示してください。ファイルシステムごとに 1 つ作り、どのファイルシステム用かをタグ（`FileSystemId`）に書きます。認証に失敗する値を繰り返し送らないでください。理由とパスワードの渡し方は、「選び方の根拠と警告」の `OntapSecretArn` にあります | ストレージ管理者。`OntapManagementIp`、`VolumeUuid`、`VpcId` |
| `OntapManagementIp` | 条件付き | String、空 | AllowedPattern: `^$\|^[A-Za-z0-9]([A-Za-z0-9.-]*[A-Za-z0-9])?$` | コンソール: ファイルシステムの詳細の「Administration」タブに、管理エンドポイントの DNS 名と IP アドレスがあります（[Using the NetApp ONTAP CLI](https://docs.aws.amazon.com/fsx/latest/ONTAPGuide/managing-resources-ontap-apps.html)、2026-12-08 閲覧）。CLI: `aws fsx describe-file-systems --file-system-ids <fs-ID> --query "FileSystems[0].OntapConfiguration.Endpoints.Management.[IpAddresses[0],DNSName]"` | ファイルシステムの管理エンドポイント（SVM のものではありません）の IPv4 アドレスか DNS 名です。ファイルシステムの ENI に付いたセキュリティグループで、ONTAP REST の関数のセキュリティグループからの TCP 443 を許可します（ONTAP REST API は TCP 443。[Amazon VPC security groups](https://docs.aws.amazon.com/fsx/latest/ONTAPGuide/limit-access-security-groups.html)、2026-12-08 閲覧）。スタックが作るセキュリティグループの ID は、出力 `OntapRestSecurityGroupId` にあります。WINDOWS ユーザーの Access Point で ONTAP の監査や ACL の読み戻しを行う作業も、同じ管理エンドポイントを使いますが、スタックの関数とは別の作業です（[取り込んだファイルへの権限と監査の適用](#取り込んだファイルへの権限と監査の適用)） | ストレージ管理者。`OntapSecretArn`、`VolumeUuid`、`OntapVerifySsl` |
| `VolumeUuid` | 条件付き | String、空 | AllowedPattern: `^$\|^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$` | `aws fsx describe-volumes --volume-ids <fsvol-ID> --query "Volumes[0].OntapConfiguration.UUID" --output text`。`fsvol-ID` は、`AccessPointAlias` の行のコマンドの `Volume` です。VPC 内のホストからは ONTAP REST でも取れます: `GET /api/storage/volumes?name=<ボリューム名>&fields=uuid`（リファレンス: [NetApp ONTAP REST API Online Reference](https://library.netapp.com/ecmdocs/ECMLP2882307/html/index.html)） | Access Point を付けたボリュームの UUID です。`fsvol-` で始まる ID ではなく、8-4-4-4-12 の 16 進です。別のボリュームの UUID を入れると、選択の結果が空になり、原因がわかりにくくなります | ストレージ管理者。`AccessPointAlias`、`OntapManagementIp` |
| `OntapPathPrefix` | 条件付き | String、空 | なし | 調べる値ではありません | Access Point のルートが対応する、ボリューム内のパスです。空はボリュームのルートで、確認した構成はすべて空でした。空以外は測っていません | ストレージ管理者。`VolumeUuid` |
| `OntapVerifySsl` | 条件付き | String、`false` | AllowedValues: true, false | AWS の記載: ONTAP REST API は、TLS の検証を無効にするか、AWS の CA の証明書バンドル（`https://fsx-aws-certificates.s3.amazonaws.com/bundle-<リージョン>.pem`）を信頼します（[Using the ONTAP REST API](https://docs.aws.amazon.com/fsx/latest/ONTAPGuide/managing-resources-ontap-apps.html#netapp-ontap-api)、2026-12-08 閲覧） | `false` では、ONTAP の認証情報を、相手を認証しない接続で送ります（経路は VPC 内）。`true` は、現状のデプロイでは使えません（テンプレートが証明書を関数へ渡さないため）。`false` のまま、`OntapRestSecurityGroup` の送信先と、シークレットの権限を絞ります。本番でどちらを選ぶかは、組織のセキュリティの判断です。`true` が使えない根拠は、「選び方の根拠と警告」の `OntapVerifySsl` にあります | セキュリティ担当。`OntapManagementIp` |

#### グループ 10: Fargate（任意）

| 名前 | 区分 | 型と既定値 | 制約 | 調べ方 | 選び方 | 決める人と、一緒に決めるもの |
|---|---|---|---|---|---|---|
| `FargateImageUri` | 条件付き | String、空（Fargate を作らない） | AllowedPattern: `^$\|^[A-Za-z0-9.-]+(:[0-9]+)?/[A-Za-z0-9._/-]+(:[A-Za-z0-9._-]+(@sha256:[0-9a-f]{64})?\|@sha256:[0-9a-f]{64})$` | push したイメージ: `aws ecr describe-images --repository-name <リポジトリ名> --query "imageDetails[].[imageTags,imageDigest]"`。URI は `<アカウント>.dkr.ecr.<リージョン>.amazonaws.com/<リポジトリ>:<タグ>` か `...@sha256:<ダイジェスト>` です | 空では Fargate を作らず、`LargeFileThresholdBytes` を超えるファイルは対象から外れます。値ありでは、そのファイルを Fargate で処理します。タグより、`<リポジトリの URI>@sha256:<ダイジェスト>` の形を勧めます。イメージは arm64 でビルドします（[Fargate のイメージ](#fargate-のイメージ)）。勧める理由とダイジェストの取り方は、「選び方の根拠と警告」の `FargateImageUri` にあります | 基盤管理者。`VpcId`、`SubnetIds`、`LargeFileThresholdBytes`、`FargateCpu`、`FargateMemory` |
| `FargateAssignPublicIp` | 条件付き | String、`DISABLED` | AllowedValues: ENABLED, DISABLED | サブネットの行き先: `aws ec2 describe-route-tables --filters Name=association.subnet-id,Values=<subnet-ID> --query "RouteTables[].Routes[].[DestinationCidrBlock,GatewayId,NatGatewayId]"`（`0.0.0.0/0` の行き先が `igw-` なら公開サブネット、`nat-` なら NAT 経由） | タスクが、イメージを取得でき、S3 と DynamoDB を呼べる経路が要ります（AWS の記載: イメージの取得には、インターネットへの経路か、ECR の VPC エンドポイントが要る。[task networking options for Fargate](https://docs.aws.amazon.com/AmazonECS/latest/developerguide/fargate-task-networking.html)、2026-12-08 閲覧）。`ENABLED` は公開サブネットで公開 IP を付けます。`DISABLED` は非公開サブネットで NAT ゲートウェイを通ります。VPC エンドポイントだけで閉じる構成は、このコードでは確認していません | 基盤管理者とセキュリティ担当。`SubnetIds`、`FargateImageUri` |
| `FargateCpu` | 条件付き | String、`2048` | AllowedValues: 1024, 2048, 4096, 8192, 16384 | 調べる値ではありません | `1024`、`2048`、`4096`、`8192`、`16384` から選びます。測った構成は 2048（2 vCPU）と `FargateMemory=8192`（arm64）で、5.5 GiB と 51 GiB のファイルです。変える根拠にする測定はありません | 基盤管理者。`FargateMemory` |
| `FargateMemory` | 条件付き | String、`8192` | AllowedPattern: `^[0-9]{4,6}$` | 調べる値ではありません | MiB の整数です。`FargateCpu` との組は ECS の表で決まります: 1024 は 2048〜8192（1024 刻み）、2048 は 4096〜16384（1024 刻み）、4096 は 8192〜30720（1024 刻み）、8192 は 16384〜61440（4096 刻み）、16384 は 32768〜122880（8192 刻み）。組が合わないと TaskDefinition の作成が拒否されます（[Task definition parameters](https://docs.aws.amazon.com/AmazonECS/latest/developerguide/task_definition_parameters.html)、2026-12-08 閲覧） | 基盤管理者。`FargateCpu` |
| `FargateTimeoutSeconds` | 条件付き | Number、`7200` | 300〜86400 | 最大のファイルの所要を実測します（51 GiB のハッシュ計算とコピーは、2 vCPU、8 GiB の Fargate で、開始から承認の依頼まで 13 分でした） | 範囲は 300〜86400。Fargate の 1 タスク（1 ファイルのハッシュ計算とコピー、または戻しと整合性チェック）の上限です。最大のファイルの所要の数倍にします。タイムアウトは再試行の対象です | 運用担当。`LargeFileThresholdBytes`、`FargateCpu` |

### 選び方の根拠と警告

グループごとの表の「選び方」の列に収まらない、根拠と警告です。表の行と同じ名前の項目ごとに書きます。

- `AccessPointAlias`: ネットワーク起点は `aws s3control get-access-point --account-id <12 桁> --name <名前> --query NetworkOrigin` で確かめます。VPC 起点の Access Point は、その VPC の VPC エンドポイントを通らない要求を拒否するので、VPC の外で動く関数は通れません（[Configuring network access](https://docs.aws.amazon.com/fsx/latest/ONTAPGuide/configuring-network-access-for-s3-access-points.html)、2026-12-08 閲覧）。ファイルシステムユーザーは作成後に変えられません。選び方は [Access Point のファイルシステムユーザー](#access-point-のファイルシステムユーザー)にあります
- `ExcludePatterns`: 1 つだけ書くと、VM のディスクイメージとデータベースのファイルの保護が外れます。足すときは、`template.yaml` の既定の一覧の全体に続けて書くか、起動時の入力 `excludePatterns`（追加だけができる）を使います。区切りはカンマで、カンマを含む名前は書けません
- `ApprovalValidityHours`: 取り込みは、復元が終わったときに承認をもう一度確かめます。復元の待ちが長いと、承認の期限が切れ、そのファイルはコピーされません（`NOT_APPROVED`、理由 `APPROVAL_EXPIRED`）。S3 Glacier Deep Archive の `Bulk` は 48 時間以内、`Standard` は 12 時間以内が AWS の記載です（[Understanding archive retrieval options](https://docs.aws.amazon.com/AmazonS3/latest/userguide/restoring-objects-retrieval-options.html)、2026-12-12 閲覧）。取り込みの `tier` の既定は `Bulk` なので、`ApprovalValidityHours` を 48 より長い値（例 72）にするか、取り込みの `tier` を `Standard` にします。AWS の記載は通常の所要時間（`Bulk` は通常 48 時間以内、`Standard` は通常 12 時間以内）で、上限の保証ではありません。この値はアーカイブの削除の有効期間にも使う共有のパラメーターなので、上げると、承認の後に実行を止めたときに承認済みの項目が有効なままの時間も延びます。拒否された項目は、結果の JSON の `approvalExpired` と、台帳の `notCopiedReason=APPROVAL_EXPIRED` に残ります。復元の料金は払った後なので、`ApprovalValidityHours` を上げて、取り込みをやり直します。S3 Glacier Flexible Retrieval の `Standard` は、256 KiB のオブジェクト 5 つを `MapConcurrency=5`、`RestorePollMinutes=30` で取り込むと、復元の要求から完了まで 3 時間 1 分〜3 時間 11 分でした（2026-12-09、ap-northeast-1、2 つのスタックで各 1 回。AWS の記載は 3〜5 時間。[Understanding archive retrieval options](https://docs.aws.amazon.com/AmazonS3/latest/userguide/restoring-objects-retrieval-options.html)、2026-12-12 閲覧）。実行が完了に気づくのは 30 分ごとの確認で、復元の完了から最大 28 分 34 秒後でした。承認から実行の終了まで 3 時間 30 分 26 秒で、`ApprovalValidityHours=1` では 5/5 が `APPROVAL_EXPIRED`、24 では 5/5 が `INGEST_VERIFIED` でした。復元の料金は、期限切れのときも払った後です。`Standard` 以下の取り出しで取り込むなら、`ApprovalValidityHours` を、復元の所要に `RestorePollMinutes` の遅れを足した時間より長くします。`MapConcurrency=1` の直列の 5 ファイルは、実行の全体が 17 時間 31 分 14 秒で、`ApprovalValidityHours=24` に収まり、5/5 が `INGEST_VERIFIED` でした。S3 Glacier Deep Archive は、`MapConcurrency=5`、`ApprovalValidityHours=72` で、`Standard` が 8 時間 30 分 35 秒、`Bulk` が 36 時間 31 分 36 秒で、どちらも 5/5 が `INGEST_VERIFIED` でした（2026-12-10、各 1 回。[追加の確認結果](#追加の確認結果)）。値の根拠は 1 つの環境の観測で、一般則ではありません
- `MapConcurrency`: 128 MBps のファイルシステムで 2 GiB のファイル 4 つを処理しながら、同じボリュームへ別の NFS クライアントから 4 KiB を読むと、そのレイテンシは `MapConcurrency=4` で p99 554 ms、1 で p99 2.7 ms でした（1 回ずつ）。256 KiB のファイルが多いときは、10 で全体の所要が 69 分から 7 分に短くなりました。アカウントの Lambda の同時実行数の上限に当たると、`Lambda.TooManyRequestsException` を最大 3 回再試行し、尽きた項目は `FAILED` になります。取り込みで S3 Glacier の復元を待つとき、`MapConcurrency=1` はファイルごとに順に待つので、全体の所要は復元時間の約ファイル数倍です。`MapConcurrency=4` では、4 つの復元の要求が 0.2 秒以内に出て、5 つ目のファイルは空いた枠を待ちました（2026-12-08、S3 Glacier Flexible Retrieval の `Standard`、1 回）
- `RestorePollMinutes`: 実測の待ち時間（いずれも 1 回）は、S3 Glacier Flexible Retrieval の `Standard` で 1 つ目が 3 時間 10 分、`Bulk` で 5 時間 28 分、S3 Glacier Deep Archive の `Standard` で約 8 時間 21 分でした。AWS の記載は、S3 Glacier Flexible Retrieval の `Expedited` が 1〜5 分、`Standard` が 3〜5 時間、`Bulk` が 5〜12 時間、S3 Glacier Deep Archive の `Standard` が 12 時間以内、`Bulk` が 48 時間以内です（[Understanding archive retrieval options](https://docs.aws.amazon.com/AmazonS3/latest/userguide/restoring-objects-retrieval-options.html)、2026-12-12 閲覧）
- `SubnetIds`: Lambda を公開サブネットにつないでも、インターネットには出られません（[Enable internet access for VPC-connected Lambda functions](https://docs.aws.amazon.com/lambda/latest/dg/configuration-vpc-internet.html)、2026-12-08 閲覧）。Fargate のために公開サブネット（`FargateAssignPublicIp=ENABLED`）を選ぶと、同じサブネットの ONTAP REST 関数は、Secrets Manager と S3 へ届きません。公開サブネットにつないだ Lambda の ENI には、公開 IP が付かないためです
- `OntapSecretArn`: このコードが使う ONTAP REST API は、ボリュームのファイルの一覧と属性の読み取り（`/api/storage/volumes/{uuid}/files`）だけです。ONTAP の管理ユーザーは、認証の失敗の繰り返しでロックされることがあります。回数は ONTAP のドキュメントで確かめてください。パスワードをコマンド履歴に残さないよう、ファイル（権限 600）から渡します（[デプロイ前に値を集めるコマンド](#デプロイ前に値を集めるコマンド)の 5）
- `OntapVerifySsl`: `true` にすると、管理エンドポイントの証明書が公的な CA の署名ではないため、検証に失敗して選択の段階で止まります（実機で確認）。関数は環境変数 `ONTAP_CA_CERT_PATH` の証明書を読む実装を持ちますが、このテンプレートには、証明書を関数へ渡す設定がありません
- `FargateImageUri`: このイメージのタスクは、5 GiB を超えるファイルのチェックサムを台帳に書き、その値が削除の根拠になります。タグは別のイメージを指すように付け替えられます。ダイジェストは `aws ecr describe-images --repository-name <リポジトリ> --image-ids imageTag=<タグ> --query 'imageDetails[0].imageDigest' --output text` で取ります。タグで指定するときは、ECR のリポジトリのタグを変更不可（イミュータブル）にします。テンプレートは、タグか digest のある参照だけを受け付けます

### 一緒に決める組

次の組み合わせは、CloudFormation がデプロイの前に拒否するよう、テンプレートの `Rules` に設定しています。`Rules` の評価は、cfn-lint と SAM の変換では確かめましたが、CloudFormation 本体では評価を確認していません。

| 組 | 検査 | 失敗するときの CloudFormation の表示（英語） |
|---|---|---|
| ONTAP REST か Fargate を使う | `OntapSecretArn`、`OntapManagementIp`、`VolumeUuid`、`FargateImageUri` のどれかを設定したら、`VpcId` は空でない | `VpcId is required when any ONTAP REST parameter or FargateImageUri is set. Without it both features are silently left out. Set SubnetIds together with VpcId.` |
| ONTAP REST の 3 点 | `OntapSecretArn`、`OntapManagementIp`、`VolumeUuid` のどれかを設定したら、3 つとも設定 | `OntapSecretArn, OntapManagementIp and VolumeUuid must be set together. With only some of them the ONTAP REST function is not created and selection=ATIME fails at run time.` |
| 2 つ目のコピー | `SecondCopyBucketName` は `ArchiveBucketName` と別 | `SecondCopyBucketName must be a different bucket from ArchiveBucketName.` |
| 取り込みの元 | `IngestSourceBucketName` は `ArchiveBucketName` と別 | `IngestSourceBucketName must not be the archive bucket.` |
| 接頭辞 | `ArchivePrefix` は `manifests/` 以外 | `ArchivePrefix must not be manifests/, which holds the run manifests.` |
| 復元の待ちの間隔 | `RestorePollMinutes` が 1〜7 のとき、`RestoreMaxWaitHours` が、その間隔で履歴の上限に収まる範囲内（1 分は 23 以下、2 分は 47 以下、3 分は 71 以下、4 分は 95 以下、5 分は 119 以下、6 分は 142 以下、7 分は 166 以下。8 分以上は 168 まで） | `RestorePollMinutes=<n> is too short for this RestoreMaxWaitHours (the wait would overrun the 25,000-event execution history). Lower RestoreMaxWaitHours to <m> or less, or raise RestorePollMinutes.` |
| Fargate の CPU とメモリ | `FargateCpu` ごとの `FargateMemory`（MiB）。1024 は 2048〜8192、2048 は 4096〜16384（ここまで 1024 刻み）、4096 は 8192〜30720（1024 刻み）、8192 は 16384〜61440（4096 刻み）、16384 は 32768〜122880（8192 刻み）（[Amazon ECS の Task CPU and memory](https://docs.aws.amazon.com/AmazonECS/latest/developerguide/fargate-tasks-services.html)、2026-12-08 確認） | `For FargateCpu <n>, FargateMemory must be one of: …（MiB）.` |

`Rules` が検査できない組は、表の「選び方」で確かめます。

| 組 | 確かめること |
|---|---|
| `ApprovalAlarmHours` と `ApprovalTimeoutHours` | `ApprovalAlarmHours` を `ApprovalTimeoutHours` より小さくします（以上にすると、警報の前に時間切れで終わります） |
| `SubnetIds` と `VpcId` | `SubnetIds` は、`VpcId` の中のサブネットにします。`VpcId` を設定したら、`SubnetIds` も 1 つ以上設定します。空のままでは、ONTAP REST の関数と Fargate のタスクを置くサブネットがありません（`cfn-lint` は空の値を警告します。デプロイでの結果は、確かめていません） |
| `ApprovalValidityHours` と削除の所要 | 承認の後の削除が終わるまでより、長くします |
| `FargateAssignPublicIp` とサブネット | サブネットの種類（公開か、NAT 経由か）に合わせます |
| `AccessPointAlias` と `AccessPointArn` | 同じ Access Point の 2 つの書き方にします。IAM に両方が要り、片方だけだと、デプロイは通って実行時に拒否されます |

### 既定のままにしない条件

- `ExcludePatterns`: ボリュームに、既定の 16 パターンにない「開いたまま書き続けるファイル」や「他のファイルと一体のファイル」があるとき（例 `*.parquet`）
- `ExcludePrefixes`: 保全（リーガルホールド）の対象のフォルダがあるとき
- `DataClassification`: 元データの分類が `RESTRICTED` と違うとき
- `MapConcurrency`: ボリュームが業務の読み書きも受けている間は、1 のままにします
- `RequireSeparateApprover` と `ApprovalSigning`: 本番では `true` のままにします
- `ApprovalTimeoutHours`: 承認する人が応答できる時間と合っているかを、承認する人に確かめます
- `EnableArchiveVersioning`: 承認の記録とコピーを、上書きや誤削除から戻せるようにしたいとき、`true` にします

### デプロイ前に値を集めるコマンド

```bash
# 1. Access Point: エイリアス、ARN、状態、付いているボリューム、ファイルシステムユーザー
aws fsx describe-s3-access-point-attachments \
  --query "S3AccessPointAttachments[].{Name:Name,State:Lifecycle,Alias:S3AccessPoint.Alias,Arn:S3AccessPoint.ResourceARN,Volume:OntapConfiguration.VolumeId,Identity:OntapConfiguration.FileSystemIdentity}"
# 2. ネットワーク起点（Internet であること）
aws s3control get-access-point --account-id <12 桁のアカウント ID> --name <Access Point の名前> --query NetworkOrigin
# 3. ボリューム: UUID、セキュリティスタイル、スナップショットと階層化の設定、ジャンクションパス、ファイルシステム
aws fsx describe-volumes --volume-ids <fsvol-ID> \
  --query "Volumes[0].{Uuid:OntapConfiguration.UUID,Style:OntapConfiguration.SecurityStyle,Snapshot:OntapConfiguration.SnapshotPolicy,Tiering:OntapConfiguration.TieringPolicy.Name,Junction:OntapConfiguration.JunctionPath,FileSystem:FileSystemId}"
# 4. ファイルシステム: VPC、サブネット、管理エンドポイント
aws fsx describe-file-systems --file-system-ids <fs-ID> \
  --query "FileSystems[0].{Vpc:VpcId,Subnets:SubnetIds,MgmtIp:OntapConfiguration.Endpoints.Management.IpAddresses,MgmtDns:OntapConfiguration.Endpoints.Management.DNSName}"
# 5. ONTAP REST の認証情報（パスワードはファイルから渡す。creds.json は {"username":"<ユーザー名>","password":"<パスワード>"}、権限 600）
aws secretsmanager create-secret --name <名前> --secret-string file://creds.json --tags Key=FileSystemId,Value=<fs-ID>
aws secretsmanager describe-secret --secret-id <名前> --query ARN --output text
```

### `samconfig.toml` の書き方

- 空の値は `"Name=\"\""` と書きます。`"Name="` だけの行は、SAM CLI（1.169.0 で確認）が `is not a valid format` と拒否し、デプロイが始まりません。既定が空のパラメーターは、行を消してもかまいません
- リストは、カンマ区切りを 1 つの要素にし、空白を入れません（`"SubnetIds=subnet-0123456789abcdef0,subnet-0123456789abcdef1"`）
- `ExcludePatterns` の行は、サンプルにありません。値を書くと、既定の一覧は置き換わります。空にすると、既定の保護がすべて外れます
- サンプルのパラメーターの並びは、CloudFormation コンソールのグループと同じです

### Access Point のファイルシステムユーザー

Access Point のファイルシステムユーザーは、作成後に変えられません。選び直すときは、Access Point を作り直し、`AccessPointAlias` と `AccessPointArn` を差し替えます。

| ユーザー | このコードでの動き（環境は「測定の記録」） | 制約 |
|---|---|---|
| UNIX root | 所有者 1234:5678、モード 640 のファイルを読み、コピーし、取り除けた | 所有者とモードによる拒否が起きません。権限の境界は、AWS 側（IAM と Access Point のポリシー）だけになります |
| root 以外の UNIX ユーザー（`pcuser`、uid 65534、1 回測定） | 自分が所有するディレクトリのファイルは取り除かれた。root 所有の 755 のディレクトリでは、コピーはできたが `DeleteObject` が `AccessDenied` になり、項目は `DELETING` のまま、結果は `COMPLETED_WITH_ERRORS`、ファイルは残った | 対象のディレクトリに書き込めるユーザーを選びます。取り除けないファイルは残ります |
| LDAP の UNIX ユーザー（UNIX スタイル。名前を LDAP と ns-switch で解決する） | `ldapuser1` と `ldapuser2` で、作成が各 3/3 と 1/1 `AVAILABLE`。取り込んだファイルの所有者は、LDAP の `uidNumber` と主グループの `gidNumber`（NFSv3 で 20001:20100 と 20002:20200） | SVM の LDAP の構成と、ns-switch の `passwd` と `group` が要ります。解決できないと、約 40 秒後に `FAILED`。LDAP を止めても、解決済みのユーザーのデータ操作は 32 分 25 秒続きました。手順は [LDAP の UNIX ユーザーを Access Point のファイルシステムユーザーにする手順](#ldap-の-unix-ユーザーを-access-point-のファイルシステムユーザーにする手順) |
| AD のドメインユーザーの名前を `UnixUser` にする（UNIX スタイル） | SVM に同名の UNIX ユーザーがないと、`AVDGOVK\authorized` の形でもユーザー名だけでも、作成が `FAILED`（`Failed to lookup the provided user in ONTAP.`）。SVM の files に UNIX ユーザーを足すと `AVAILABLE`。名前マッピングの `win_unix` は参照されませんでした（2026-12-10、`FAILED` 7 回、`AVAILABLE` 2 回） | 先に SVM の files か LDAP に UNIX ユーザーを作り、uid と gid を決めます。AD の SID との対応が要るなら、NTFS スタイルのボリュームと WINDOWS の Access Point を使います。判断は [AD 参加の SVM での取り込みの判断](#ad-参加の-svm-での取り込みの判断) |
| Windows ユーザー（NTFS スタイル。AD に参加していない CIFS サーバーのローカルユーザーと、AD 参加の SVM のドメインユーザー） | 3 ファイルのアーカイブ、削除、`Expedited` の戻しが通った | AD 参加の SVM は、ドメインコントローラーへの到達性が要ります（[デプロイと運用の前提条件](#デプロイと運用の前提条件)の 8）。NTFS の所有者と ACL は戻りません（[属性の付け直し](#属性の付け直し)）。取り込みでは、置き先の親に先に ACL を付け、Access Point のユーザーを含めます（[取り込んだファイルへの権限と監査の適用](#取り込んだファイルへの権限と監査の適用)） |

### ネットワークの前提

Access Point は、ネットワーク起点が `Internet` のものを使います。`ontap_rest` 以外の 9 つの Lambda 関数は VPC の外で動き、Step Functions の SDK 統合も VPC の外から Access Point を呼ぶためです。ネットワーク起点は、作成後に変えられません。

| 構成要素 | 動く場所 | 届く先 | 経路の選択肢 |
|---|---|---|---|
| `select`、`record`、`ledger`、`approval`、`delete`、`summarize`、`restore`、`ingest`、`watchdog` の各関数 | VPC の外 | Access Point、アーカイブ用バケット、DynamoDB など | AWS の公開エンドポイント（設定は不要） |
| `ontap_rest` 関数 | `SubnetIds` の VPC の中 | ONTAP 管理エンドポイントの TCP 443、Secrets Manager、S3 | NAT ゲートウェイ、または Secrets Manager のインターフェイスエンドポイントと S3 のゲートウェイエンドポイント。公開サブネットに置いても、Lambda の ENI は公開 IP を持たず、外へ出られません（[AWS のドキュメント](https://docs.aws.amazon.com/lambda/latest/dg/configuration-vpc-internet.html)、2026-12-08 確認） |
| Fargate のタスク（5 GiB を超えるファイル） | `SubnetIds` の VPC の中 | Access Point、アーカイブ用バケット、DynamoDB、ECR、CloudWatch Logs | NAT ゲートウェイ、または公開サブネットと `FargateAssignPublicIp=ENABLED`。VPC エンドポイントだけで閉じる構成は、このコードでは測っていません |

ONTAP REST 関数が管理エンドポイントへ届くには、ファイルシステムのネットワークインターフェイスのセキュリティグループで、`OntapRestSecurityGroup` からの TCP 443 を許可します。このセキュリティグループの ID は、スタックの出力 `OntapRestSecurityGroupId` にあります。

```bash
aws cloudformation describe-stacks --stack-name <stack> \
  --query "Stacks[0].Outputs[?OutputKey=='OntapRestSecurityGroupId'].OutputValue" --output text
```

### 並列度の決め方

`MapConcurrency` は、同時に処理するファイルの数です。128 MBps の第 1 世代 `SINGLE_AZ_1` で、`MapConcurrency=1` のとき、ファイルシステムの `NetworkThroughputUtilization` は最大 58 %、同じボリュームへの NFS のプローブの読み取りは p99 2.7 ms でした。4 のときは、使用率が最大 113 %、p99 554 ms でした（2 GiB のファイル 4 つ、各 1 回。「Performance Considerations」）。測っていない構成では、次の出発点から 1 ずつ上げ、各段階でこの 2 つを見ます。

| スループット容量 | 出発点の `MapConcurrency` | 根拠 |
|---|---|---|
| 128 MBps（第 1 世代 `SINGLE_AZ_1`） | 1 | 測定済み |
| 384 MBps | 3 | `0.58 × 384 ÷ 72` の計算（1 本の読み取りを約 72 MB/s とした値）。測っていません |

戻す条件は、実行中の `NetworkThroughputUtilization` の最大が 58 % を超えたとき、または業務のクライアントの p99 が実行前の 2 倍を超えたときです。`MapConcurrency` を 1 つ下げます（新しい実行から効きます）。アカウントの Lambda の同時実行数（`aws lambda get-account-settings --query 'AccountLimit'` の `UnreservedConcurrentExecutions`）が `MapConcurrency` の数倍あることも確かめてください。

### 復元の待ちの間隔

戻しと取り込みの復元の待ちは、1 ファイルごとの実行の中で、`RestorePollMinutes` ごとに繰り返されます。1 回の実行の履歴は 25,000 イベントまでです。1 回の繰り返しは 14 イベントと数えました（Wait 2、Task 5、Task 5、Choice 2。イベントの種類から数えた値で、実行の履歴では測っていません）。上限の 80 % に収まらない `RestorePollMinutes` は、スタックの作成と更新のときにテンプレートの `Rules` が拒否します（CloudFormation 本体での評価は、まだ確かめていません）。`Rules` を通った値も、`restore` と `ingest` の `select` が `InvalidConfiguration` で拒否します。2026-12-08 の実機では、`Rules` のない版のスタックが `RestorePollMinutes=1`、`RestoreMaxWaitHours=72` の更新を受け付け、最初の戻しが 1 秒で `InvalidConfiguration` になりました。`RestorePollMinutes=1` で受け付ける `RestoreMaxWaitHours` は 23 以下です（`floor(24 × 60 ÷ 1) × 14` が 20,160 で、上限の 80 % の 20,000 を超えるため）。

| `RestoreMaxWaitHours` | 最大の繰り返し（`RestorePollMinutes=1` のとき） | 受け付ける `RestorePollMinutes` の最小値 |
|---|---|---|
| 6 | 360 | 1 |
| 24 | 1,440 | 2 |
| 48 | 2,880 | 3 |
| 72（既定） | 4,320 | 4 |
| 168（最大） | 10,080 | 8 |

### 起動時の入力

実行を始めるときの入力（JSON）です。テンプレートのパラメーターではありません。実装は `shared/archive_verify/plan.py` にあります。真偽値は、JSON の `true` / `false` で渡します。文字列 `"false"` は入力エラーです（CloudFormation のパラメーターは、`"true"` / `"false"` の文字列です）。

#### アーカイブ（`archive` ステートマシン）

| 名前 | 型 | 必須か | 既定値 | 範囲と内容 |
|---|---|---|---|---|
| `olderThanDays` | 整数 | 必須 | なし | 0 以上。`selection=MTIME` は最終更新から、`ATIME` は最終アクセスから、この日数が過ぎたファイルを選びます |
| `runId` | 文字列 | 任意 | Step Functions の実行の名前 | `[A-Za-z0-9._-]` の 1〜64 文字。`-items`、`-selection`、`-candidates`、`-approval`、`-approval-signed`、`-result`、`-reapply`、`-map-results`、`-delete-results`、`-ingest-results` で終わる値と、`-restore-` を含む値は入力エラー（`manifests/` 以下のキーが別の実行のものと同じになるため） |
| `dryRun` | 真偽値 | 任意 | `true` | `false` で削除まで行います。`true` でもコピーは作られます |
| `storageClass` | 文字列 | 任意 | `DEEP_ARCHIVE` | `GLACIER_IR`、`GLACIER`、`DEEP_ARCHIVE`。最小保管期間は、`GLACIER_IR` と `GLACIER` が 90 日、`DEEP_ARCHIVE` が 180 日です。`dryRun=true` でもこのクラスへ書くので、試す実行ではクラスを明示します |
| `selection` | 文字列 | 任意 | `MTIME` | `MTIME`、`ATIME`。`ATIME` には ONTAP REST のパラメーターが要ります |
| `maxFiles` | 整数 | 任意 | `1000` | 1〜100,000。1 回の実行の上限です。試す実行では 5〜20 にします |
| `prefix` | 文字列 | 任意 | 空 | 対象にするキーの接頭辞。先頭が `/` のもの、`..` を含む区切りは入力エラー |
| `requestedBy` | 文字列 | `dryRun=false` かつ `RequireSeparateApprover=true` のとき必須 | なし | 起動する主体の ARN（`aws sts get-caller-identity --query Arn --output text`）。2,048 文字以下 |
| `captureAttributes` | 文字列 | 任意 | `selection=ATIME` なら `ONTAP_REST`、それ以外は `NONE` | `NONE`、`ONTAP_REST`。`ONTAP_REST` には ONTAP REST のパラメーターが要ります |
| `minSizeBytes` | 整数 | 任意 | `MinFileSizeBytes`（131,072） | 0 以上。この大きさ未満のファイルを選びません |
| `excludePatterns`、`excludePrefixes` | 文字列の配列 | 任意 | 空 | 50 件以下、各 512 文字以下。スタックの値に追加されます（外せません） |
| `allowOversize` | 真偽値 | 任意 | `false` | `true` で 50 GiB を超えるファイルも選びます。戻しでは Access Point へコピーされません（`RESTORED_IN_BUCKET`） |
| `resume` | 真偽値 | 任意 | `false` | `true` で、中断した実行の `runId` に対する削除の整理（`reconcile`）と、再承認を行います |

#### 戻し（`restore` ステートマシン）

| 名前 | 型 | 必須か | 既定値 | 範囲と内容 |
|---|---|---|---|---|
| `runId` | 文字列 | 必須 | なし | 戻す対象の台帳の `runId`（アーカイブの実行のもの） |
| `keys` または `prefix` | 文字列の配列、または文字列 | どちらか 1 つ | なし | 戻すキーの一覧、または接頭辞。両方、またはどちらもない入力は入力エラー |
| `tier` | 文字列 | 任意 | `Bulk` | `Expedited`、`Standard`、`Bulk`。S3 Glacier の復元の階層です |
| `days` | 整数 | 任意 | `7` | 1〜365。復元した一時的なコピーを残す日数です |
| `retryMismatched` | 真偽値 | 任意 | `false` | `true` で、`RESTORE_MISMATCH` の項目だけを、バケットのコピーで上書きして戻し直します |
| `restoreRunId` | 文字列 | 任意 | Step Functions の実行の名前 | 戻しの実行の識別子。`runId` と同じ規則です |

#### 取り込み（`ingest` ステートマシン）

「処理の流れ」の「取り込み」の表にあります（`IngestSourceBucketName` を設定したときだけ使えます）。

## 処理の流れ

### アーカイブ

![構成図。AWS Step Functions が AWS Lambda、AWS Fargate、Amazon DynamoDB を呼び、承認を依頼する。ファイルはボリュームから S3 Access Points 経由で S3 Glacier のバケットへコピーされ、2 つ目のバケットは任意](https://raw.githubusercontent.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/12ba10ff95a062bda3ec88981a0a73da7b2b1488/docs/_assets/images/png/archive-direction-flow@2x.png)

[暗い背景の版](https://raw.githubusercontent.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/12ba10ff95a062bda3ec88981a0a73da7b2b1488/docs/_assets/images/png/archive-direction-flow-dark@2x.png)

起動時の入力は、「パラメーターの選択」の[起動時の入力](#アーカイブarchive-ステートマシン)にあります。`olderThanDays` が必須で、`dryRun` の既定は `true` です。`dryRun=false` の実行は、`RequireSeparateApprover=true`（既定）のとき、起動する主体の ARN を `requestedBy` に入れる必要があります。

| 段階 | 処理 | 実装 |
|---|---|---|
| 1. 選ぶ | `MTIME`: Access Point の `ListObjectsV2` の `LastModified`。`ATIME`: ONTAP REST API の `accessed_time`（VPC 内の Lambda）。除外（「選択から外すもの」の表）を適用する | `select`、`ontap_rest` |
| 2. 記録する | 大きさ、ETag、SHA-256、CRC64NVME、取れる場合は uid、gid、mode、mtime、atime を台帳へ。5 GiB 以下は Lambda、超える分は Fargate | `record`、Fargate のタスク |
| 3. コピーする | 5 GiB 以下は SDK 統合の `copyObject`（`SHA256`、台帳の ETag を `CopySourceIfMatch` に付ける）。超える分は Fargate のマルチパートコピー（`CRC64NVME`） | Step Functions、Fargate |
| 4. 整合性をチェックする | バケットの `HeadObject`（`ChecksumMode=ENABLED`）の大きさとチェックサムを台帳と比べる。一致しなければ `MISMATCH` で残し、取り除く対象から外す | `ledger` |
| 5. 2 つ目のコピー（任意） | 同じリージョンの別バケットへ Access Point からコピーし、同じ整合性チェックをする。不一致なら取り除く対象から外す | Step Functions、`ledger` |
| 6. 承認する | 一致した一覧を `manifests/<runId>.json` に書き、SNS で通知して `waitForTaskToken` で待つ。マニフェストと通知に入る内容は、この表の後に列挙する | `approval` |
| 7. 承認を記録する | `dryRun=false` のときだけ。承認者が起動者と同じなら拒否する。違えば一覧の各ファイルを台帳で `VERIFIED` から `APPROVED` にし、`manifests/<runId>-approval.json` を書く | `approval` |
| 8. 取り除く | 台帳が `APPROVED` のファイルだけ。ファイルごとに、Access Point とコピーを確かめ、すべての確認が通ったときだけ `DeleteObject` を呼ぶ。確認の中身と結果の扱いは、この表の後に列挙する | `delete` |
| 9. 記録する | `manifests/<runId>-result.json` と EMF のメトリクス（件数、バイト数、除外の件数）。`DELETING` か `APPROVED` が残れば `COMPLETED_WITH_ERRORS` | `summarize` |

段階 6 のマニフェストと通知には、次が入ります。

- マニフェストには、選択の条件（`selectionRule`）と、各ファイルの更新時刻（ONTAP が返したときは最終アクセス時刻）が入る。
- 通知には、選択の条件、ストレージクラスと最小保管期間、大きさ、マニフェストの SHA-256 が入る。
- コピーが 1 つだけのファイルがあるときは、通知にその警告も入る。
- 50 GiB を超えて Access Point へ戻せないファイルがあるときは、通知にその警告も入る（コピーでアーカイブ用バケットに残る）。
- 削除の承認のときは、通知に、バックアップの保持期間を確かめる 1 文も入る。

段階 8 は、ファイルごとに、[動作の要点](#動作の要点)の表の 6 つの条件を、番号の順に確かめます。すべて満たしたときだけ `DeleteObject` を呼びます。満たさないときの項目の結果は、同じ表にあります。コピーが無い、チェックサムが違う、無い、読めないときの status は `archive copy missing or changed: …` です。一時的な失敗（スロットリング、5xx）は再試行します。

`selection=ATIME` は、ボリュームの atime（最終アクセス時刻）の更新設定に依存します。使う前に、次の 2 つの設定を ONTAP で読みます。ONTAP REST API の非公開の CLI の読み出し `GET /api/private/cli/volume?volume=<ボリューム名>&fields=atime_update,atime_update_period` で読めます（ssh は要りません）。ONTAP のコマンドで読むときは、`ssh fsxadmin@<ファイルシステムの管理エンドポイントの DNS 名>` で接続し、`set -privilege advanced` の後で `volume show -vserver <SVM 名> -volume <ボリューム名> -fields atime-update,atime-update-period` を実行します（この ssh の経路は、この README のために実行していません）。ONTAP のコマンドリファレンスは、`-atime-update` を「ファイルを読んだときに inode の最終アクセス時刻を更新するか」の設定とし、既定を `true` と書いています。`-atime-update-period` は、更新と更新の間に空ける最小の秒数で、`-atime-update` が有効なときだけ使われます。既定値は、そのページに書かれていません（[volume modify](https://docs.netapp.com/us-en/ontap-cli/volume-modify.html)、2026-12-08 閲覧）。2026-12-08 に、第 1 世代 `SINGLE_AZ_1`（128 MBps）の 1 つのボリュームで REST の読み出しをすると、`atime_update` は `true`、`atime_update_period` は `0` でした（1 回。ほかの設定は測っていません）。

このコードの読み取りは、読んだファイルの atime を更新します。dry run（ハッシュ計算とコピーの読み取り）、Access Point 経由のそのほかの読み取り、NFS の読み取り、`touch -a` はどれも、atime を現在の時刻にします。そのため、`selection=ATIME` の dry run の直後に、同じ入力で `olderThanDays` が 1 以上の `selection=ATIME` を回すと、0 件になります。実測（2026-12-08、各 3 ファイル）は次のとおりです。10 日前に戻した atime のファイル 3 つを `olderThanDays=5` の dry run で選ぶと、3 回中 3 回、読んだ直後から atime が現在の時刻になり、同じ入力で続けて回した実行は 0 件を選びました。NFS の読み取りと `touch -a` でも、atime は現在の時刻になりました（3 ファイルずつ、3 回中 3 回）。更新が ONTAP のファイル一覧に現れるまでには遅れがあり、Access Point 経由の読み取りの後、7 秒より後、28 秒以内でした（3 回。読み取り後 7、20、21 秒では見えず、14、27、28 秒で見えた）。復元（戻し）の読み取りも同じボリュームを読みますが、戻しの読み取りが atime に与える影響は測っていません。`selection=ATIME` の対象にしたいファイルは、別の実行の前に読まないでください。dry run の後に同じ候補を本番で選びたいときは、`selection=MTIME` を使います。

説明できていない 0 件があります。6 回の確認のうち 2 回で、atime を戻した直後の選択が 0 件になり、8 秒後と 80 秒後に同じファイルが選ばれました。そのときの ONTAP の応答を取っていないので、上の遅れで説明できるかは確かめていません。`atime_update` と `atime_update_period` を変えた場合は測っていません。

`dryRun=true` でも段階 6 までは進みます。つまりコピーは行われ、アーカイブ用のクラスの保管料金（最小保管期間あり）が発生します。試すときは `maxFiles` を小さくしてください。削除は行われません。結果の `outcome` の意味は、「最初の dry run」の表にあります。削除の直前の確認は、コピー直後の整合性チェック（`VERIFIED`）から削除までの間（承認の待ちを含む）に、コピーが消えたり差し替わったりして、ボリュームのファイルだけが取り除かれる形を防ぎます。

台帳のステータスは `SELECTED`、`RECORDED`、`COPIED`、`VERIFIED`、`APPROVED`、`DELETING`、`DELETED`、`RESTORED`、`RESTORE_VERIFIED` の順に進み、途中の出口が `CHANGED`、`MISMATCH`、`FAILED`、`SKIPPED_TOO_LARGE`、`RESTORE_MISMATCH`、`RESTORED_IN_BUCKET` です。取り除けるのは `APPROVED`（`SecondCopyBucketName` を設定した場合は、2 つ目のコピーの整合性チェックも済んだもの）だけです。

使用済みの `runId` は入力エラーになります。ほかの実行が同じ `runId` で始めたばかりで、台帳に項目がまだない間も同じです（`already used by another execution`）。一覧が終わる前に失敗した実行の `runId` も使えないので、新しい `runId` を使います。中断した実行を続けるときだけ、同じ `runId` に `"resume": true` を付けます（[中断した削除の回復](#中断した削除の回復)）。`manifests/` 以下のキーと重なる語尾を持つ `runId` も入力エラーです（語尾の一覧は、[起動時の入力](#アーカイブarchive-ステートマシン)の `runId` の行）。

アーカイブ用バケットのキーに `runId` が入るので、dry run と本番、書き換えた後の再アーカイブが互いのオブジェクトを上書きしません。上書きはバージョニングがなければ前のオブジェクトの削除になり、最小保管期間のあるクラスでは早期削除の料金がかかりえます。コピーの途中で止まった実行（`SELECTED`、`RECORDED`、`COPIED` のまま残った項目）は、`resume` では続けられません。新しい `runId` で選び直すと、古い `runId` のコピーが、台帳が `VERIFIED` でないままアーカイブ用バケットに残ります。最小保管期間のあるクラスでは、早期削除の料金の対象になるので、古いコピーは、台帳の項目と突き合わせてから、権限のある主体が消します。

選択から外すもの:

| 条件 | 既定 | 理由 |
|---|---|---|
| 50 GiB を超える | 外して台帳に `SKIPPED_TOO_LARGE` を記録する。`allowOversize: true` で含められる | 公式のページ（[Access point compatibility](https://docs.aws.amazon.com/fsx/latest/ONTAPGuide/access-points-for-fsxn-object-api-support.html)、2026-11-26 閲覧）が "Maximum object size is 50 GiB for uploads, but you can download objects larger than that" と書いている。戻しは Access Point への書き込みなので、超えたファイルは Access Point へコピーしない。S3 Glacier の復元は要求し、台帳に `RESTORED_IN_BUCKET` を記録して、利用者が、バケットのキーから直接ダウンロードする |
| `MinFileSizeBytes` 未満 | 131,072 バイト（128 KiB）。入力の `minSizeBytes` で変えられる | [Amazon S3 のストレージクラスの比較](https://docs.aws.amazon.com/AmazonS3/latest/userguide/storage-class-intro.html#sc-compare)（2026-11-26 閲覧）によると、Standard-IA と Glacier Instant Retrieval は 1 オブジェクトあたり最低 128 KB で課金し、Glacier Flexible Retrieval と Deep Archive は 1 オブジェクトにつき 40 KB（32 KB はそのクラスの単価、8 KB は Standard の単価）のメタデータを加える。小さなファイルではこの分が実体より大きくなる |
| `ExcludePatterns`（glob）、`ExcludePrefixes` | `ExcludePatterns` は「パラメーターの選択」の表の既定値、`ExcludePrefixes` は空 | スタックの値は常に適用し、入力の `excludePatterns`、`excludePrefixes` は追加だけができる。保全（リーガルホールド）の対象の接頭辞はここに入れる |

Iceberg、Delta、Hive 形式の表のデータファイル、使用中のデータベースのファイル、VM のディスクイメージ（`*.vmdk`、`*.vhd`、`*.qcow2` など）は必ず除外してください。このコードは、ファイルを 1 つずつ移し、表のメタデータやファイルを開いているプロセスを知りません。表は表の機能（パーティションの切り離し、スナップショットの期限切れ）で整理してから、切り離した後のパスだけを対象にします。保全の対象かどうかの判断は導入する組織の法務の判断で、このコードは代わりをしません。

`ExcludePatterns` の既定値は、実在の事故が起きやすいファイルの型を並べた出発点で、完全な一覧ではありません。VM のディスクイメージ（`*.vmdk`、`*.vhd`、`*.vhdx`、`*.vdi`、`*.qcow2`）は、VM が開いたまま書き続けるので、1 ファイルずつ移すと壊れたコピーになります。データベースのデータとログのファイル（SQL Server の `*.mdf`、`*.ndf`、`*.ldf`、MySQL InnoDB の `*.ibd`、Oracle の `*.dbf`）は、データベースが開いて書き込みます。表形式のメタデータのディレクトリ（Delta の `_delta_log/`、Hudi の `.hoodie/`、Iceberg の `metadata/`）は、データファイルの一覧を持つので、データファイルだけを移すと表が壊れます。照合は大文字小文字を区別します（`*.VMDK` は一致しません）。Iceberg でない `metadata/` という名前のディレクトリも除外されます。`*.parquet` のような表のデータファイルは既定に入れていません。自分の環境の除外パターンを足してください。空にできるのは、この種のファイルがボリュームに一切ない場合だけです。

### 戻し

入力は `runId` と、`keys` または `prefix` のどちらか 1 つです。`tier`（既定 `Bulk`）と `days`（既定 7）を指定できます。

1. 台帳で `DELETED` のファイルを選ぶ。`DELETING` と `CHANGED` のファイルも、アーカイブ用バケットにコピーがあれば選ぶ（削除の中断で残った項目を戻せるように）
2. Access Point に同じキーが既にあれば `EXISTS` として残し、上書きしません。台帳の項目は `DELETED` のままで、`restoreRunId`、`restoreOutcome=EXISTS`、`restoreNote`（Access Point に既にファイルがあり、何も書かなかった旨）が付きます。この記録を台帳に書く変更は、単体テストだけで確かめていて、実機では確かめていません（2026-12-08 の実機の確認では、`EXISTS` の結果は実行の出力にだけあり、台帳は `DELETED` のままでした）。台帳の `status` を見ても、ボリュームにある既存のファイルが元のファイルと同じとは限りません。必要なら、そのファイルの SHA-256 をアーカイブ用バケットのコピーと比べます。この確認は 2 回行います。1 回目は復元の要求の前、2 回目は S3 Glacier の復元の待ちが終わった直後で、コピーの直前です。5 GiB を超えるファイルは、Fargate のタスクが書き始める直前にもう一度確認し、あれば書かずに失敗として残します（結果の `failed` に載ります）。確認と書き込みの間の窓は、「制約と未確認事項」にあります
3. S3 Glacier Flexible Retrieval と S3 Glacier Deep Archive のオブジェクトは `RestoreObject` を要求する（S3 Glacier Instant Retrieval は不要）
4. 完了待ちはポーリングです（`RestorePollMinutes` ごとに `HeadObject` の `Restore` ヘッダーを読み、`RestoreMaxWaitHours` で打ち切る）。EventBridge の `Object Restore Completed` は使っていません。バケットの EventBridge 通知は有効にしてあるので、後から切り替えられます
5. バケットから Access Point へ `CopyObject`（5 GiB 超は Fargate）。台帳は `RESTORED`
6. 戻したファイルを Access Point から読み直してハッシュを計算し、台帳の SHA-256、CRC64NVME、大きさと比べる（5 GiB 超は Fargate）。一致すれば `RESTORE_VERIFIED`、違えば `RESTORE_MISMATCH`
7. 属性の付け直し用スクリプト `manifests/<runId>-reapply.sh` と、この戻しの結果 `manifests/<runId>-restore-<restoreRunId>-result.json` を書く。スクリプトの対象は `RESTORE_VERIFIED` のファイルだけ。結果ファイルは、実行の出力の `reapply` と同じ内容（`outcome`、`files`、`restoreMismatch`、`restoredNotVerified`、`restoredInBucketOnly`、`failed`）に、`runId`、`restoreRunId`、`resultKey` などを足したもの。結果ファイルを書く変更は、単体テストだけで確かめていて、実機では確かめていません。2026-12-08 の実機の戻し（2 回）では書かれず、結果は実行の出力（`reapply.outcome`、`reapply.failed`）にだけありました

50 GiB（Access Point のアップロード上限）を超えるファイルは、S3 Glacier の復元を要求し、復元が終わった後に Access Point へはコピーしません。台帳は `RESTORED_IN_BUCKET` になり、理由は台帳の `restoreNote` に残ります。戻したファイルはアーカイブ用バケットの `archiveKey` にあるので、`aws s3 cp s3://<アーカイブ用バケット>/<archiveKey> <保存先>` でダウンロードします（一時コピーは `days` で指定した日数で消えます）。

戻しの結果（`manifests/<runId>-restore-<restoreRunId>-result.json` など、戻しの実行が書く結果）の `outcome` は、次の 4 つのどれかがあれば `COMPLETED_WITH_ERRORS`、どれもなければ `COMPLETED` です。

- `RESTORE_MISMATCH` の項目
- `RESTORED` のまま整合性チェックされていない項目
- 失敗した項目、または復元の待ちが `RestoreMaxWaitHours` を超えた項目（結果の `failed`）
- アーカイブ用バケットにだけ戻した項目（結果の `restoredInBucketOnly`。バケット、`archiveKey`、`s3Uri` を含む）

アーカイブ用バケットのコピーが消えていたときは、項目の結果が `FAILED` になり、台帳に `restoreOutcome=FAILED` と `restoreError` が付きます（`status` は `DELETED` のまま、ボリュームには何も書かれません）。`restoreError` は AWS SDK のエラー（`S3.NoSuchKeyException`）をそのまま JSON にした文字列で、読みやすい説明文ではありません。結果の `failed` に載り、`outcome` は `COMPLETED_WITH_ERRORS` です（2026-12-08、1 回。`EnableArchiveVersioning=false` のバケットで、コピーを `DeleteObject` した後に `Expedited` で戻した）。

50 GiB を超えるファイルの戻しは、AWS で 1 回確かめました（2026-12-06、ap-northeast-1、51 GiB のファイル、`Standard`）。復元済みのオブジェクトに対する戻しは 1 分以内に `RESTORED_IN_BUCKET` で終わり、結果は `COMPLETED_WITH_ERRORS` と `restoredInBucketOnly` の S3 URI でした。その URI から `aws s3 cp` で NFS のボリュームへコピーすると 420 秒かかり、SHA-256 は元のファイルと一致しました。

戻したファイルの所有者は 0:1、モードは 644、更新時刻は戻した時刻でした（「測定の記録」の環境の確認）。元の値は `CopyObject` では戻りません。

`RESTORE_MISMATCH` は、Access Point に戻したファイルが、台帳の値と一致しなかった項目です。既定では、戻しの対象に選びません。そのまま選ぶと、Access Point に同じキーのファイルがあるので、`EXISTS` として残るためです。やり直すときは、戻しの入力に `"retryMismatched": true`（JSON の真偽値）を付けます。この指定のとき、その `runId` の台帳が今 `RESTORE_MISMATCH` である項目だけが対象になり、Access Point にある不一致のファイルを、アーカイブ用バケットのコピーで上書きします。ほかのステータスの項目は、この指定でも既存のファイルを上書きしません。上書きの後は、これまでと同じ読み直しで `RESTORE_VERIFIED` か `RESTORE_MISMATCH` になります。

階層ごとの戻しの待ち（S3 Glacier Flexible Retrieval、1 回に 256 KiB のファイル 2 つ、`MapConcurrency=1`）: `Standard` は、1 つ目のファイルが要求の 3 時間 10 分後、2 つ目が 6 時間 17 分後に戻りました。`Bulk` は、1 つ目のファイルが要求の 5 時間 28 分後に戻り、2 つ目は 10 時間 54 分後に戻りました。戻しのステートマシンは、Map の中で `MaxConcurrency` = `MapConcurrency` として、ファイルごとに復元の要求と完了待ちを行います。既定の 1 では、2 つ目のファイルの復元要求は 1 つ目が戻った後に送られるので、N 個のファイルの実行は復元時間の約 N 倍かかります。待ちの長い階層で戻すときは、`MapConcurrency` を上げてください。この値は、アーカイブのときのコピーの並列度も決めます（[並列度の決め方](#並列度の決め方)）。待ちの間隔の制約は、[復元の待ちの間隔](#復元の待ちの間隔)にあります。51 GiB（54,760,833,024 B）のファイル 1 つの `Standard` の戻し（`GLACIER`）は、要求の約 3 時間 5 分後に完了しました（1 回）。S3 Glacier Deep Archive の `Standard` で、256 KiB のファイル 2 つを `MapConcurrency=4` で戻したところ（1 回）、1 つ目は要求の約 8 時間 21 分後、2 つ目はその 5 分後（`RestorePollMinutes=5` のポーリング間隔）に戻り、どちらも `RESTORE_VERIFIED` でした。`MapConcurrency` が 4 なので 2 つの復元要求は開始時にまとめて送られ、ファイルどうしは待ち合いませんでした。

### 取り込み

![構成図。AWS Step Functions が承認を依頼し、取り込み元の S3 バケットのオブジェクトを、S3 Glacier なら復元してから S3 Access Points 経由でボリュームへコピーし、読み戻す。既にあるキーは上書きしない](https://raw.githubusercontent.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/12ba10ff95a062bda3ec88981a0a73da7b2b1488/docs/_assets/images/png/ingest-from-bucket@2x.png)

[暗い背景の版](https://raw.githubusercontent.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/12ba10ff95a062bda3ec88981a0a73da7b2b1488/docs/_assets/images/png/ingest-from-bucket-dark@2x.png)

バケットにあるオブジェクトを、Access Point 経由で FSx for ONTAP のボリュームへコピーする処理です。アーカイブ処理とは逆の処理で、元のバケットのオブジェクトも、Access Point のファイルも取り除きません。アーカイブと違い、除外のパターンはありません。表形式のデータ（Iceberg、Delta、Hudi）のディレクトリを `prefix` に指定すると、データファイルとメタデータファイルを、1 ファイルずつ（1 回の実行で最大 1,000 件）コピーするので、表の一部だけがコピーされた状態になりえます。表のディレクトリは、取り込みの対象にしないでください。コピーする対象は台帳ではなく、元のバケットの一覧（`prefix`）か指定したキー（`keys`）から選びます。アーカイブ、戻しとは別のステートマシン（スタックの出力 `IngestStateMachineArn`）で、デプロイ時にパラメーター `IngestSourceBucketName` へ元のバケット名を入れたときだけ作られます。入力の `sourceBucket` はこの 1 つのバケットと同じでなければならず、IAM もこのバケットの読み取りに限っています。アーカイブ用バケットを元に指定すると、ステートマシンが拒否します。

| 入力 | 必須 | 既定 | 内容 |
|---|---|---|---|
| `runId` | 必須 | | 台帳の分類キー。使用済みの `runId` は入力エラー |
| `sourceBucket` | 必須 | | `IngestSourceBucketName` と同じバケット |
| `prefix` または `keys` | どちらか 1 つ | | 元のバケットの一覧に使う接頭辞、またはキーの配列。末尾が `/` のキー（フォルダのマーカー）は外す |
| `targetPrefix` | 任意 | 空 | Access Point 上の置き先。キーは `<targetPrefix><元のキー>`（`prefix` は削らない）。NTFS スタイルのボリュームでは、この置き先のディレクトリに先に ACL を付け、Access Point のユーザーを含めます（[取り込んだファイルへの権限と監査の適用](#取り込んだファイルへの権限と監査の適用)） |
| `tier`、`days` | 任意 | `Bulk`、7 | S3 Glacier Flexible Retrieval と S3 Glacier Deep Archive の復元。戻しと同じ |
| `requireApproval` | 任意 | `true` | JSON の真偽値。文字列 `"false"` は入力エラー |
| `requestedBy` | 承認ありで `RequireSeparateApprover=true` のとき必須 | | 起動する主体の ARN（申告） |
| `maxFiles` | 任意 | 100 | 1 回の実行の上限。最大 1,000。アーカイブの `maxFiles`（既定 1,000、最大 100,000）とは別の値 |

`requireApproval` の既定は `true` です。省略すると、一覧を `manifests/<runId>.json` に書いて人の承認を待ち、承認の前には何もコピーしません。承認を省くには、`"requireApproval": false` を JSON の真偽値で渡します。

1. 元のバケットを一覧し（`keys` は `HeadObject`）、ファイルごとに大きさ、ETag、ストレージクラス、全体のチェックサム、`file-owner`、`file-group`、`file-permissions`、`file-mtime` のメタデータを台帳へ `INGEST_LISTED` で記録する。項目には `direction: INGEST` が付く
2. `requireApproval: true` では、承認を、アーカイブと同じ `approval` 関数、タスクトークン、SNS 通知で求める。承認の有効期間は `ApprovalValidityHours`、署名は `ApprovalSigning` で、どちらもアーカイブと同じスタックのパラメーターを使う（取り込み専用の値はない）。`ApprovalSigning=true` のとき、取り込みの各ファイルは、コピーの前に `delete` 関数と同じ検証（署名記録が台帳の項目を覆っていること）を通る。合わないファイルはコピーされず、その項目の結果は `outcome: NOT_APPROVED`、`reason: APPROVAL_SIGNATURE_INVALID` になる（`status` は `approval signature invalid`）。この理由は Step Functions の項目の出力と、結果ファイルの `notCopied` に残る。台帳の項目は `INGEST_APPROVED` のままで、理由の属性は付かない（承認の期限切れだけが、台帳に `notCopiedReason` を書く）。2026-12-08 に、承認の後で台帳の `size` を書き換えて 1 回確かめた。起動者と同じ主体の承認は `APPROVAL_REFUSED`。承認された項目は `INGEST_APPROVED` になる。承認が拒否された場合と時間切れの場合は `REJECTED_OR_TIMED_OUT` で終わり、何もコピーしない。`false` では、待たずに手順 3 へ進む
3. ファイルごとに、承認ありなら、今の実行が `INGEST_APPROVED` にした項目であることと、承認が有効期間内であることを確かめる。Access Point に同じキーがあれば、`EXISTS` を記録して上書きしない。S3 Glacier の復元の待ちがあるファイルは、待ちの後にこの 2 つをもう一度確かめてからコピーする。復元の待ちが `ApprovalValidityHours` を超えると、承認の期限が切れ、そのファイルはコピーされない（`NOT_APPROVED`）。5 GiB を超えるファイルは、Fargate のタスクが書き始める直前にもう一度、同じキーの有無を確かめ、あれば書かずに、項目を `FAILED` にする
4. S3 Glacier Flexible Retrieval と S3 Glacier Deep Archive のオブジェクトは `RestoreObject` を要求し、`RestorePollMinutes` ごとに完了を確かめる（戻しと同じ）
5. 50 GiB を超えるオブジェクトは Access Point へコピーせず、`RESTORED_IN_BUCKET` を記録する（`restoreNote` と `s3Uri` が残る）。利用者が、バケットから `aws s3 cp s3://<元のバケット>/<キー> <NFS のマウント先>` でコピーする
6. 元のオブジェクトが全体のチェックサム（CRC64NVME、または単一パートの SHA-256）を持つときは、その値を期待値にする。持たないとき（複数パートの SHA-256 は部分の値の合成で、全体の値と比べられない）は、`ingest` 関数がコピーの前に元を読んで SHA-256 と CRC64NVME を計算する
7. `CopyObject` で Access Point へコピーする。一覧のときの ETag を `CopySourceIfMatch` に付けるので、一覧の後に元が変わると失敗する。5 GiB を超える分は Fargate のマルチパートコピー。台帳は `INGESTED`
8. Access Point から読み直して SHA-256 と CRC64NVME を計算し、期待値と大きさで比べる。一致なら `INGEST_VERIFIED`、違えば `INGEST_MISMATCH`。5 GiB を超える分は Fargate で読み直す

実行の最後に `manifests/<runId>-result.json` を書き、EMF のメトリクス（`IngestVerified`、`IngestMismatch`、`IngestExists`、`IngestFailed`、`IngestNotCopied`、`IngestBytesCopied`）を出し、通知を送り、残ったタスクトークンを消します。`outcome` は、全件が `INGEST_VERIFIED` か `EXISTS` なら `COMPLETED`、それ以外が残れば `COMPLETED_WITH_ERRORS` です。`INGEST_MISMATCH` のファイルは Access Point に残ります。この向きは何も取り除かないので、取り除くかどうかは結果を見て決めてください。

取り込みの項目はアーカイブの項目と混ざりません。項目に `direction: INGEST` が付き、ステータス名（`INGEST_LISTED`、`INGEST_APPROVED`、`INGESTED`、`INGEST_VERIFIED`、`INGEST_MISMATCH`、`EXISTS`）が重ならず、`APPROVED` にもならないので、`delete` 関数が選ぶことはありません。念のため、`delete` 関数は `direction` が `INGEST` の項目を `NOT_APPROVED` で拒否し、戻しの選択も外します。

S3 Glacier の `Standard` 以下の取り出しで取り込むときは、復元の待ちと承認の有効期間の関係を決めます。S3 Glacier Flexible Retrieval の `Standard` で、256 KiB のオブジェクト 5 つを `MapConcurrency=5`、`RestorePollMinutes=30` で取り込むと、5 つの復元の要求が 2 秒の間に出て、要求から復元の完了まで 3 時間 1 分〜3 時間 11 分でした（2026-12-09、ap-northeast-1、2 つのスタックで各 1 回。AWS の記載は 3〜5 時間）。実行が完了に気づくのは 30 分ごとの確認なので、復元が終わってから最大 28 分 34 秒後でした。承認から実行の終了まで、3 時間 30 分 26 秒です。同じ 5 ファイルを `ApprovalValidityHours=1` で取り込むと、5/5 が `APPROVAL_EXPIRED` でコピーされず（`COMPLETED_WITH_ERRORS`）、24 では 5/5 が `INGEST_VERIFIED`（`COMPLETED`）でした。1 のときは、復元が終わっていても、再確認が承認の 3 時間 30 分後で、有効期間を超えていました。復元の料金は、期限切れのときも払った後です。`ApprovalValidityHours` は、復元の所要に、`RestorePollMinutes` の遅れ（完了に気づくまでの最大）を足した時間より長くします。`MapConcurrency=1` では、次のファイルの復元の要求が、前のファイルの実行が終わった後に出るので、待ちがファイルの数だけ積み上がります。直列の 5 ファイルは、S3 Glacier Flexible Retrieval の `Standard`、`MapConcurrency=1`、`ApprovalValidityHours=24` で、実行の全体が 17 時間 31 分 14 秒でした（2026-12-10、1 回）。子の実行は 1 件ずつ順に動き、1 件あたり約 3 時間 30 分で、5 × 3.5 時間の 17 時間 30 分と一致します。S3 Glacier Deep Archive は、`MapConcurrency=5`、`ApprovalValidityHours=72` で、`Standard` が 8 時間 30 分 35 秒、`Bulk` が 36 時間 31 分 36 秒で、5/5 が `INGEST_VERIFIED` でした（各 1 回。復元の完了は要求から `Standard` が 8 時間 10 分〜8 時間 25 分、`Bulk` が 36 時間 1 分〜36 時間 31 分で、AWS の記載の 12 時間と 48 時間の内側）。見積もりの式は、(ファイル数 ÷ `MapConcurrency`、切り上げ) × (復元の所要時間 + `RestorePollMinutes` ÷ 60) 時間です。これらの値は 1 つの環境の、設定ごとに 1 回の観測で、一般則ではありません。`Expedited` の復元の後のコピーは通りました（2026-12-08、1 回）。

元のオブジェクトに POSIX メタデータ（`file-owner`、`file-group`、`file-permissions`、`file-mtime`。[Amazon S3 Files](https://docs.aws.amazon.com/AmazonS3/latest/userguide/s3-files-posix-permissions.html) と [FSx for Lustre](https://docs.aws.amazon.com/fsx/latest/LustreGuide/posix-metadata-support.html) のガイドにある形式）が付いているときは、`INGEST_VERIFIED` のファイルについて、戻しと同じ形の `manifests/<runId>-reapply.sh` を書きます。使い方は「属性の付け直し」と同じです。モードは下位 9 ビットだけを使い、setuid などは引き継ぎません。メタデータがなければ、所有者は Access Point のファイルシステムユーザー（この環境では 0:1、モード 644、更新時刻はコピーの時刻）になります。

```bash
aws stepfunctions start-execution --state-machine-arn <IngestStateMachineArn> \
  --input '{"runId": "ingest-001", "sourceBucket": "<IngestSourceBucketName>", "prefix": "incoming/", "targetPrefix": "imported/", "requestedBy": "<your IAM principal ARN>"}'
```

### 取り込みの使い分け

| 状況 | 向く手段 | 手段の側の条件 |
|---|---|---|
| 一度きり、1,000 件以下で、承認と整合性チェックを残したい | このコードの取り込み | 1 つのスタックで 1 つの元のバケットだけ。キーが既にあれば `EXISTS` で上書きしません。元のオブジェクトが更新されても、2 回目以降の実行で反映されません（継続的な同期の用途には使いません）。1,000 件の実行の所要時間は、1 KiB のオブジェクト 1,000 個（S3 Standard、`ApprovalSigning=true`、承認の待ち 13 秒を含む）で、`MapConcurrency=1` が 37 分 46 秒、4 が 10 分 7 秒でした（2026-12-08、各 1 回。NTFS スタイルのボリューム（ワークグループの CIFS サーバー、WINDOWS の Access Point、親に明示の ACL）に、同じ 1 KiB のオブジェクト 1,000 個を `MapConcurrency=4` で取り込むと、10 分 2 秒でした（2026-12-09、1 回）。UNIX の測定とは別のファイルシステムなので、速さの違いとは読みません。ほかのオブジェクトの大きさと復元を含む場合は測っていません。アーカイブ側は、256 KiB のファイル 1,000 個、`MapConcurrency=1` で 69 分 10 秒） |
| 取り込んだファイルに、NTFS の ACL と ONTAP の監査を適用したい（NTFS スタイルのボリューム） | このコードの取り込み。置き先の親ディレクトリに、先に ACL を付けます | 元のオブジェクトの権限とメタデータは引き継がれません。手順と測定の結果は、[取り込んだファイルへの権限と監査の適用](#取り込んだファイルへの権限と監査の適用)にあります |
| 取り込んだファイルの所有者を LDAP の UNIX ユーザーにし、NFSv4 の監査 ACE で監査したい（UNIX スタイルのボリューム）。呼び出し側を OIDC の ID にしたい | このコードの取り込み。Access Point のファイルシステムユーザーを LDAP の名前にし、呼び出し側は IAM のロールで絞ります | LDAP と ns-switch の設定が要ります。呼び出し側の ID は、ファイルの所有者にも ONTAP の監査にも出ません。手順と測定の結果は、[取り込んだファイルへの権限と監査の適用](#取り込んだファイルへの権限と監査の適用)の LDAP、OIDC、NFSv4 の小節にあります |
| S3 Glacier の復元を待ちながら取り込みたい（S3 Glacier Deep Archive、S3 Glacier Flexible Retrieval） | このコードの取り込み。承認の有効期間を、復元の待ちの見積もりより長くします | 復元の待ちは承認の有効期間に含まれます。`MapConcurrency=1` では、待ちがファイルの数だけ積み上がります。実測値と見積もりの式は、[取り込み](#取り込み)と[追加の確認結果](#追加の確認結果)にあります |
| 取り込み元のバケットが SSE-KMS で暗号化されている | このコードの取り込み。デプロイの後に、`IngestFunctionRole` と `IngestStateMachineRole` の両方へ、そのキーの `kms:Decrypt` を足します | テンプレートは `kms:Decrypt` を足しません。足さないと全件が `HashSource` の段階で失敗し、`IngestFunctionRole` だけに足すと `IngestCopy` の段階で失敗します（2026-12-10、各 3 件。[追加の確認結果](#追加の確認結果)） |
| 継続的な同期、1,000 件を超える移行、メタデータの完全な引き継ぎ（ACL を含む）が要る | 移行やレプリケーション用の AWS のサービスや、ONTAP の機能 | それぞれのドキュメントで、FSx for ONTAP の S3 Access Points への対応と、引き継げるメタデータを確かめて選びます |
| 手作業でよい、少数のファイル | `aws s3 cp` などで直接コピーする | 整合性チェックと承認の記録は、自分で残します |

### 取り込んだファイルへの権限と監査の適用

バケットのオブジェクトを取り込むと、ボリュームのファイルになり、NTFS の ACL（UNIX スタイルではモードと NFSv4 の ACL）と ONTAP の監査の対象になります。この節は、取り込みに合わせて権限と監査を設定する手順、期待する結果、失敗したときの見方、設計の指針を書きます。対象は 2 つです。NTFS セキュリティスタイルのボリュームと WINDOWS のファイルシステムユーザーを持つ Access Point は、「ACL と監査の設定手順」以降の小節にあります。UNIX セキュリティスタイルのボリュームと UNIX のファイルシステムユーザーを持つ Access Point は、LDAP、OIDC、NFSv4 の監査 ACE の小節にあります。この節は技術的な設計の指針で、法令や規制への適合を判断するものではありません。

#### 取り込みで解きたい要件と向く手段

確認日は 2026-12-09 です。右の列は、同じ要件に対する他の選択肢の条件で、手段の優劣を示すものではありません。

| 要件 | このコードの取り込みで満たす部分 | 別の手段が向く条件 |
|---|---|---|
| 部門ごとに、取り込んだファイルを見られる範囲を分ける | 置き先の親ディレクトリに先に付けた NTFS の ACL を、取り込んだファイルが継承する | オブジェクトごとに異なる権限を S3 API だけで付けたい。FSx for ONTAP の S3 Access Points の互換性の表は `PutObjectAcl` を非対応としています（[Access point compatibility](https://docs.aws.amazon.com/fsx/latest/ONTAPGuide/access-points-for-fsxn-object-api-support.html)）。ただし、バケットポリシーに当たる resource-based ポリシーとして、アクセスポイントのポリシーがあります。これで、バケットポリシーと同じ書き方で、許可と明示的な拒否を書けます（プレフィックス単位の絞り込みは、この Spoke では測っていません。測るには、FSx for ONTAP のアクセスポイントに、プレフィックスを条件にしたポリシーを付けた検証が要ります）。タグは、対応の一覧にある API（`GetObjectTagging` など）の範囲で使えます |
| SMB（Windows）の利用者に、バケットのデータを AD のグループ単位で渡す | AD 参加の SVM で、AD のグループを親の ACL に入れる | 1,000 件を超える移行や継続同期が要る。AWS DataSync は、S3 から SMB の場所へ複製するとき、所有者を指定したユーザーにし、権限を置き先の親から継承します（[Understanding how DataSync handles file and object metadata](https://docs.aws.amazon.com/datasync/latest/userguide/metadata-copied.html)） |
| 誰がいつ開いたかを、ファイル側の監査ログに残す | SACL を付けた親の下で、取り込んだファイルの作成と読み取りが ONTAP の監査に残る | 呼び出し元の IAM の主体や IP アドレスで絞りたい。これらは ONTAP の監査に出ないので、CloudTrail のデータイベントが向きます |
| 取り込んだデータを、スナップショット、SnapMirror、バックアップ、Autonomous Ransomware Protection（ARP）で保護する | ボリュームの機能で、取り込みは設定を変えない。この節の測定では設定していない | バケット側の保護（バージョニング、レプリケーション、ライフサイクル）で足りる。これらはバケットの機能です |
| バケットの過去データを、ボリュームへ一度だけ入れる | 一覧、承認、整合性チェックの記録つきで、1 つのバケットから取り込む | 継続同期、1,000 件を超える移行、メタデータの完全な引き継ぎ。「取り込みの使い分け」の表の「継続的な同期」の行 |
| バケットを正本のまま、NFS や SMB のファイルとして読む | 当てはまらない。取り込みは複製を作るので、データがバケットとボリュームの 2 か所に残る | Amazon S3 Files は、POSIX の所有者と権限をオブジェクトのユーザー定義メタデータに保存します（[POSIX permissions in S3 Files](https://docs.aws.amazon.com/AmazonS3/latest/userguide/s3-files-posix-permissions.html)）。AWS Storage Gateway の S3 File Gateway は、SMB の ACL を最大 10 エントリまで保存し、SACL を扱いません（[Using Windows ACLs to limit SMB file share access](https://docs.aws.amazon.com/filegateway/latest/files3/smb-acl.html)） |

#### 前提

- NTFS の手順は、ボリュームが NTFS セキュリティスタイルで、Access Point のファイルシステムユーザーが WINDOWS であることが前提です。UNIX スタイルのボリュームと UNIX ユーザーの権限は、モードビットか NFSv4 の ACL で判定されます（[Managing access point access](https://docs.aws.amazon.com/fsx/latest/ONTAPGuide/s3-ap-manage-access-fsxn.html)）。UNIX スタイルの手順と測定は、LDAP、OIDC、NFSv4 の監査 ACE の小節にあります
- SVM の CIFS サーバーが、ワークグループか AD 参加のどちらかであること。次の表の違いがあります
- SMB で ACL を付け、許可と拒否を確かめるための Windows のクライアントが 1 台あること。測定では Windows Server 2022（t3.large）を SSM のセッションで操作しました
- ONTAP の管理エンドポイントへ HTTPS で到達できる場所（ファイルシステムの VPC 内）と、ファイルシステムの管理者の資格情報があること。監査の設定と、ACL の読み戻しに使います。この作業はスタックの `OntapSecretArn` とは別で、管理者の資格情報をスタックのシークレットに入れる理由にはなりません

| 項目 | ワークグループの CIFS サーバー（ローカルユーザー） | AD 参加の SVM（ドメインユーザー） |
|---|---|---|
| Access Point の WINDOWS ユーザーの書き方 | `<CIFS サーバー名>\<ユーザー名>` | `<ドメイン>\<ユーザー名>` |
| 取り込んだファイルの所有者の表示 | `<CIFS サーバー名>\<ユーザー名>`、グループは `<CIFS サーバー名>\None` | `<ドメイン>\<ユーザー名>`、グループは `Domain Users` |
| ACL にユーザーやグループを足す | Windows クライアントの `icacls /grant` と `Set-Acl` は、5 通りとも翻訳のエラーで失敗した。.NET の `SetAccessControl` に SID を直接渡すと通った | `icacls` に、ドメインのグループ名を渡して通った |
| 部門単位の権限 | ローカルユーザーを 1 人ずつ ACL に入れた場合だけ測った。ローカルグループは測っていない | AD のグループ（測定では GrpA、GrpB）を ACL に入れた |
| ONTAP 監査の `SubjectUserName`（S3 の経路） | `Not Present`（SID だけ） | `Not Present`（SID だけ） |
| ONTAP 監査の `SubjectUserName`（SMB の経路） | 解決される | 解決される |
| ドメインコントローラーへの到達性 | 要らない | 要る。到達できないと `InvalidBucketState`（[デプロイと運用の前提条件](#デプロイと運用の前提条件)の 8） |

#### ACL と監査の設定手順

測定で使ったコマンドです。`<...>` は自分の環境の値に、例示のドメイン `EXAMPLE` と SVM の名前は読み替えます。

1. WINDOWS ユーザーの Access Point を作ります（取り込みに使うものが既にあれば不要）。ファイルシステムユーザーは作成後に変えられません。同じボリュームに 2 つ目の Access Point を作れました。

   ```bash
   echo '{"VolumeId": "<fsvol-ID>", "FileSystemIdentity": {"Type": "WINDOWS", "WindowsUser": {"Name": "EXAMPLE\\<ユーザー名>"}}}' > ap-config.json
   aws fsx create-and-attach-s3-access-point --name <Access Point の名前> --type ONTAP --ontap-configuration file://ap-config.json
   aws fsx describe-s3-access-point-attachments --names <Access Point の名前> --query 'S3AccessPointAttachments[0].[Lifecycle,S3AccessPoint.Alias]'
   ```

   `Lifecycle` が `AVAILABLE` になったら、エイリアスを `AccessPointAlias` に使います。

2. 置き先の親ディレクトリを SMB で作り、先に ACL を付けます。**Access Point のユーザー（またはそのユーザーを含むグループ）を、この ACL に入れます。** 入れないと、取り込みは `AccessDenied` で、何も作られません。

   AD 参加の SVM では、`icacls` にグループ名を渡します。管理に使うユーザーも ACL に入れます。入れないと、そのユーザーは親の下を一覧できなくなります。

   ```powershell
   net use \\<SVM の DNS 名>\<共有名> * /user:EXAMPLE\<管理ユーザー>
   mkdir \\<SVM の DNS 名>\<共有名>\<親>
   icacls \\<SVM の DNS 名>\<共有名>\<親> /inheritance:r /grant:r "EXAMPLE\GrpA:(OI)(CI)M" "NT AUTHORITY\SYSTEM:(OI)(CI)F" "BUILTIN\Administrators:(OI)(CI)F"
   ```

   ワークグループでは、`icacls` と `Set-Acl` がローカルユーザーの翻訳のエラーで失敗したので、Windows PowerShell 5.1 で、DACL だけを SID から書きます。ローカルユーザーの SID は、ONTAP REST の `/api/protocols/cifs/local-users` で読みます。`SetAccessRuleProtection` で継承を止めた後、すぐに ACE を足します。

   ```powershell
   $di  = New-Object System.IO.DirectoryInfo '\\<SVM の DNS 名>\<共有名>\<親>'
   $sec = $di.GetAccessControl([System.Security.AccessControl.AccessControlSections]::Access)
   $sec.SetAccessRuleProtection($true, $false)
   foreach ($r in @($sec.Access)) { [void]$sec.RemoveAccessRuleSpecific($r) }
   foreach ($g in @(@('<Access Point のユーザーの SID>', 'Modify'), @('S-1-5-32-544', 'FullControl'))) {
     $sid = New-Object System.Security.Principal.SecurityIdentifier($g[0])
     $sec.AddAccessRule((New-Object System.Security.AccessControl.FileSystemAccessRule($sid, $g[1], 'ContainerInherit,ObjectInherit', 'None', 'Allow')))
   }
   $di.SetAccessControl($sec)
   ```

3. 取り込みます。`CopyObject` を直接呼ぶ場合と、`ingest` ステートマシンに `targetPrefix` を渡す場合のどちらも、置き先のキーは `<親>/...` にします。

   ```bash
   aws s3api copy-object --bucket <AccessPointAlias> --key <親>/<キー> --copy-source <元のバケット>/<キー>
   ```

   ステートマシンでは、入力に `"targetPrefix": "<親>/"` を入れます。置き先は `<targetPrefix><元のキー>` です。

4. SMB で、許可されたユーザーと許可されていないユーザーが、同じファイルを開けるかを確かめます。**2 人の接続は、サーバー名を変えて作ります。** 同じサーバー名で資格情報を変えると、前の接続が引き継がれます。接続のたびに、終了コードを確かめます。

   ```powershell
   net use * /delete /y
   net use \\<SVM の DNS 名>\<共有名> * /user:EXAMPLE\<許可ユーザー>
   net use \\<SVM の IP アドレス>\<共有名> * /user:EXAMPLE\<非許可ユーザー>
   Get-Content \\<SVM の DNS 名>\<共有名>\<親>\<キー>
   Get-Content \\<SVM の IP アドレス>\<共有名>\<親>\<キー>
   ```

5. ONTAP の監査を有効にして、親に SACL を付けます。ログの置き場は、FSx の API で作った別のボリューム（測定では 5 GiB、接合パスは `/audit_logs`）です。次の本文は、読み戻した設定から組み立てたもので、実測で送った本文の全文は残していません。

   ```bash
   curl -sk --user fsxadmin -X POST "https://<管理エンドポイント>/api/protocols/audit" \
     -H 'Content-Type: application/json' \
     -d '{"svm": {"name": "<SVM 名>"}, "enabled": true, "log_path": "/audit_logs", "log": {"format": "xml"}, "events": {"file_operations": true, "cifs_logon_logoff": true}}'
   curl -sk --user fsxadmin "https://<管理エンドポイント>/api/protocols/audit?svm.name=<SVM 名>&fields=*"
   ```

   読み戻しで `enabled`、`events.file_operations`、`log_path` を確かめます。`events` に `authorization_policy_change` を入れると、`Unexpected argument` で拒否されました。

   親に付ける SACL は、Everyone に対する成功の監査（読み取りと書き込み）を、`ContainerInherit` と `ObjectInherit` で付けます。測定では、ワークグループは SMB で SACL を書き、AD 参加は ONTAP REST で付けました。SMB で書くユーザーには、先に `SeSecurityPrivilege` を与えます。

   ```bash
   curl -sk --user fsxadmin -X POST "https://<管理エンドポイント>/api/protocols/cifs/users-and-groups/privileges" \
     -H 'Content-Type: application/json' \
     -d '{"svm": {"name": "<SVM 名>"}, "name": "<CIFS サーバー名>\\<ユーザー名>", "privileges": ["sesecurityprivilege"]}'
   ```

   SACL の読み戻しは、`/api/protocols/file-security/permissions/<SVM の UUID>/<接合パスから始まるパスを URL エンコードした値>` です。ONTAP の CLI（`vserver security file-directory ntfs sacl`）での付け方は、測っていません。

6. CloudTrail で、Access Point のデータイベントを有効にします。次のコマンドは、CloudTrail のドキュメントの `resources.type` の値（`AWS::S3::AccessPoint`）から組み立てたもので、この測定では実行していません。測定では、全 Access Point を対象にした既存の trail と、名前が決まった接頭辞で始まる Access Point を対象にした trail を使いました。

   ```bash
   aws cloudtrail put-event-selectors --trail-name <trail の名前> \
     --advanced-event-selectors '[{"Name": "Access Point data events", "FieldSelectors": [{"Field": "eventCategory", "Equals": ["Data"]}, {"Field": "resources.type", "Equals": ["AWS::S3::AccessPoint"]}]}]'
   ```

7. ONTAP の監査のファイルと、CloudTrail のログを読んで、キーと時刻で突き合わせます。ONTAP のログは、ファイルを閉じる操作（ONTAP の `rotate-log` に当たる操作）の後に読めます。CloudTrail のデータイベントは、配信先の S3 のログファイルから読みます。

#### 期待する結果

条件: ONTAP 9.19.1P4D3、2026-12-09 UTC、ap-northeast-1、第 1 世代 `SINGLE_AZ_1`（1,024 GiB、128 MBps）、NTFS スタイルのボリューム。ワークグループの SVM と AD 参加の SVM は、別のファイルシステムです。項目ごとに 3 回以上（ステートマシンの通しと、ドメインコントローラーへの到達不能は 1 回）。回数と各環境の結果は、[権限と監査の確認結果](#権限と監査の確認結果)にあります。

| 確認する項目 | 期待する結果 |
|---|---|
| 取り込んだファイルの所有者と ACL | 所有者は Access Point の WINDOWS ユーザー。ACL は親からの継承。`PutObject` と同じ。暗黙に作られたディレクトリも同じ |
| 親の ACL に Access Point のユーザーがいない | `CopyObject` が `AccessDenied` で、ファイルもディレクトリも作られない |
| SMB での許可と拒否 | 許可ユーザーは読み取りと追記ができ、許可されていないユーザーは読み取り、追記、一覧が拒否される |
| ONTAP の監査（S3 の経路） | SACL のある親の下で、`CopyObject` が 4656（Create Object）、`Source=HTTP`、ユーザーは SID だけ（名前は `Not Present`）。`GetObject` は 4663（Read Object）。`CopyObject` と `PutObject` を区別するフィールドはない。SACL のない親の下は 0 件 |
| ONTAP の監査（SMB の経路） | `Source=CIFS`、ユーザー名が解決される |
| CloudTrail のデータイベント | `CopyObject` の呼び出し元（`userIdentity`）、置き先のキー、コピー元のバケットとキー（`x-amz-copy-source`）が読める。ファイルシステム側のユーザーは出ない |
| POSIX メタデータ（`file-owner` など）付きのオブジェクト | エラーにならず、所有者、ACL、更新時刻には反映されない。`HeadObject` は渡した値を返す |

#### 失敗時の見方

| 症状 | 確認したこと | 見方と対処 |
|---|---|---|
| `CopyObject` が `AccessDenied`、置き先に何も作られない | 親の ACL が、Access Point のユーザーを含まない構成で、ワークグループは 6/6、AD 参加は 7/7 が拒否された | 親の DACL を `icacls` か ONTAP REST で読み、Access Point のユーザーかそのグループの ACE を確かめる。足した後に取り込み直す |
| Access Point への操作が `InvalidBucketState`（AD 参加） | ドメインコントローラーのセキュリティグループの入力規則を全部削除した 1 回の測定で、65 秒後から `CopyObject` と `PutObject` が失敗した | ドメインコントローラーへの経路（セキュリティグループ）を戻す。`HeadBucket` の成功は到達性の証拠にならない。規則を戻した後も、失敗が約 18 分まで間欠的に続いた（1 回の観測） |
| `icacls /grant` や `Set-Acl` が「No mapping between account names and security IDs」「Some or all identity references could not be translated」（ワークグループ） | ローカルユーザーの SID を、クライアントが翻訳できなかったと考えている（未確認）。SID を直接書いても同じだった | 手順 2 の .NET の `SetAccessControl` で、DACL だけを書く |
| `icacls /inheritance:r` の後、所有者も子を作れない | 3 本の親で再現した | 継承を止めるのと同じ操作で、自分の ACE を足す |
| 許可されていないユーザーの読み取りが成功したように見える | 同じサーバー名への前の接続が残る、または接続の失敗を見ていなかった（1 回） | `net use * /delete /y` の後、サーバーを DNS 名と IP アドレスで使い分け、接続の終了コードを確かめて測り直す |
| 管理に使うユーザーが、親の一覧も `icacls` もできない（AD 参加） | 親の ACL に入れなかったディレクトリの管理者ユーザーは、Domain Admins のメンバーではなく、SVM のストレージ管理者の扱いにならなかった | 管理に使うユーザーも、親の ACL に入れる |
| SMB の一覧が、拒否ではなく「予期しないネットワーク エラー」になる（AD 参加） | 許可されていないユーザーの一覧 3 回のうち 1 回 | 原因は確かめていない。拒否と同じく、親の ACL を読んで確かめる |
| ONTAP の監査に記録がない | SACL のない親の下は 0 件。ログは、閉じるまで読めない | 親に SACL があるか、監査が `enabled` かを読み戻し、ログを閉じてから読む |

#### LDAP の UNIX ユーザーを Access Point のファイルシステムユーザーにする手順

UNIX セキュリティスタイルのボリュームの Access Point は、ファイルシステムユーザー（UNIX）を名前で受け取り、ONTAP がその名前を UID と GID に解決します。解決は SVM の name service switch（ns-switch）の設定で決まり、`passwd` と `group` の両方に、`files`（ONTAP のローカルの UNIX ユーザーと UNIX グループ）や `ldap` などの有効な source が要ります（[Troubleshooting S3 access point issues](https://docs.aws.amazon.com/fsx/latest/ONTAPGuide/troubleshooting-access-points-for-fsxn.html)、2026-12-09 確認）。`UnixUser` の項目は名前だけで、UID と GID を渡す項目はありません（[OntapUnixFileSystemUser](https://docs.aws.amazon.com/fsx/latest/APIReference/API_OntapUnixFileSystemUser.html)、2026-12-09 確認）。LDAP の UNIX ユーザーを使うと、取り込んだファイルの所有者を、LDAP の `uidNumber` と `gidNumber` にできます。

次のコマンドは、測定で使ったものです。`<...>` は自分の環境の値に読み替えます。ONTAP REST は、ファイルシステムの管理エンドポイントへ `fsxadmin` で呼びます。リクエストの本文は、読み戻した設定から組み立てたもので、実測で送った本文の全文は残していません。LDAP のサーバーは、同じ VPC の OpenLDAP 2.6.10（Ubuntu 24.04）で、ポート 389、平文、匿名の読み取りです。389 は、FSx for ONTAP のセキュリティグループから許可します。LDAPS、STARTTLS、バインドありは測っていません（理由: 時間）。

1. SVM の LDAP クライアントの構成を、RFC 2307 のスキーマで作ります。`schema` は、ONTAP の既定のスキーマ名 `RFC-2307`（大文字、ハイフン）で渡します。`rfc_2307` は、ONTAP がスキーマ名として受け付けず、コード 4915203 で拒否されました（1 回）。

   ```bash
   curl -sk --user fsxadmin -X POST "https://<管理エンドポイント>/api/name-services/ldap" \
     -H 'Content-Type: application/json' \
     -d '{"svm": {"name": "<SVM 名>"}, "servers": ["<LDAP サーバーの IP アドレス>"], "schema": "RFC-2307", "base_dn": "<ベース DN>", "port": 389, "min_bind_level": "anonymous"}'
   curl -sk --user fsxadmin "https://<管理エンドポイント>/api/name-services/ldap?svm.name=<SVM 名>&fields=*"
   ```

2. ns-switch の `passwd` と `group` を `files,ldap` にします。PATCH は非同期のジョブを返すので、読み戻しで確かめます。

   ```bash
   curl -sk --user fsxadmin -X PATCH "https://<管理エンドポイント>/api/svm/svms/<SVM の UUID>" \
     -H 'Content-Type: application/json' \
     -d '{"nsswitch": {"passwd": ["files", "ldap"], "group": ["files", "ldap"]}}'
   curl -sk --user fsxadmin "https://<管理エンドポイント>/api/svm/svms/<SVM の UUID>?fields=nsswitch"
   ```

3. LDAP にある名前を `UnixUser` に指定して、Access Point を作ります。作成の API は、ユーザーを解決できたかにかかわらず `CREATING` を返します。`describe-s3-access-point-attachments` で、`AVAILABLE` か `FAILED` になるまで待ちます。測定では 12〜45 秒でした。

   ```bash
   echo '{"VolumeId": "<fsvol-ID>", "FileSystemIdentity": {"Type": "UNIX", "UnixUser": {"Name": "<LDAP にあるユーザー名>"}}}' > ap-config.json
   aws fsx create-and-attach-s3-access-point --name <Access Point の名前> --type ONTAP --ontap-configuration file://ap-config.json
   aws fsx describe-s3-access-point-attachments --names <Access Point の名前> --query 'S3AccessPointAttachments[0].[Lifecycle,LifecycleTransitionReason.Message]'
   ```

4. 取り込みます（`CopyObject`、またはステートマシンの `targetPrefix`）。ファイルの所有者は、NFS でマウントして `ls -ln` で数値を読みます。ID ドメインの対応づけを設定していない環境では、NFSv4.1 の所有者がどのユーザーでも 65534 と表示されたので、所有者の確認は NFSv3 で行います（下の表）。

   ```bash
   aws s3api copy-object --bucket <AccessPointAlias> --key <キー> --copy-source <元のバケット>/<キー>
   sudo mount -t nfs -o vers=3 <SVM の NFS エンドポイント>:/<ジャンクション> /mnt/v3
   ls -ln /mnt/v3/<キー>
   ```

   SVM の unix-user のキャッシュの設定は、次のコマンドで読みます。測定では、`ttl` を既定の `P1D` と `PT1M` の 2 通りにしました（`PT1M` のときの読み戻しは、`ttl` と `negative_ttl` がともに `PT1M`）。

   ```bash
   curl -sk --user fsxadmin "https://<管理エンドポイント>/api/name-services/cache/unix-user/settings/<SVM の UUID>"
   ```

#### LDAP のユーザーで期待する結果

条件: ONTAP 9.19.1P4D3、2026-12-09 UTC、ap-northeast-1、第 1 世代 `SINGLE_AZ_1`（1,024 GiB、128 MBps）、UNIX セキュリティスタイルのボリューム。LDAP のユーザーは `ldapuser1`（uid 20001、主グループ gid 20100）と `ldapuser2`（uid 20002、主グループ gid 20200）。グループ `ldapgrp`（gid 20100）のメンバーは `ldapuser1` だけです。回数と各条件は、[LDAP、OIDC、UNIX の監査、復元待ちの確認結果](#ldapoidcunix-の監査復元待ちの確認結果)にあります。

| 確認する項目 | 期待する結果 |
|---|---|
| LDAP だけにあるユーザーで Access Point を作る | `AVAILABLE`（3/3）。LDAP の設定の前（1/1）、ns-switch から `ldap` を外した状態（3/3）、LDAP にもローカルにもない名前（3/3）、数値の UID を名前にした場合（3/3）は `FAILED`。API の呼び出しは成功し、39〜45 秒後に `FAILED` になる |
| 取り込んだファイルの所有者（NFSv3） | uid は LDAP の `uidNumber`、gid は LDAP の `gidNumber`（ユーザーの主グループ）、モード 644。`ldapuser1` は 20001:20100、`ldapuser2` は 20002:20200。`CopyObject` と `PutObject` で同じ（各 Access Point で 3 回ずつ）。グループの `memberUid` は使われない |
| 同じファイルの所有者（NFSv4.1） | LDAP のユーザーも、ローカルの UNIX ユーザー（対照）も、uid 65534、gid 65534（`nobody`）。NFSv3 では数値で読める。ID ドメインの対応づけを設定した場合は測っていない |
| モード 640 のファイルの読み取り（所有者 20001、グループ 20100） | uid 20001、gid 20100（所有者とグループが合う側）は NFSv3 で 3/3 読める。uid 20002、gid 20200 は 3/3 `Permission denied`。NFSv4.1 も同じ（各 1 回）。S3 では、`ldapuser1` の Access Point の `GetObject` は 3/3 成功、`ldapuser2` の Access Point は 3/3 `AccessDenied` |
| LDAP のサーバーの停止（`slapd` を停止し、ポート 389 を閉じた） | 解決済みのユーザーの Access Point は `AVAILABLE` のままで、`CopyObject` と `PutObject` が成功し続ける。`ttl=P1D` で 5 分 8 秒に 28/28、`ttl=PT1M` で 32 分 25 秒に 96/96。停止中に、解決済みの名前で Access Point を作ると `AVAILABLE`（3/3）、一度も解決していない名前では `FAILED`（1/1）。6 時間 0 分 7 秒の停止（`ttl=PT1M`、1 回）では、既存の Access Point 6 つへの `CopyObject` が 150/150 成功し、`MISCONFIGURED` は出なかった。停止中の作成は、解決済みの `ldapuser1` が 3/3 `AVAILABLE`、一度も解決していない `ldapuser9` が 3/3 `FAILED` |
| LDAP の `uidNumber` の変更 | 反映されない。既存の Access Point の `PutObject`、新しい Access Point の `PutObject`、ONTAP の `unix-user` のキャッシュを消した後に作った Access Point の `PutObject` は、既定の `ttl`（`P1D`）でも `PT1M` でも、各 3/3 が変更前の uid のファイルを作った。そのユーザー名の Access Point をすべて削除して作り直すと、変更後の uid（1/1）。最初の 1 本だけを削除して残りを残すと、変更前の uid（1/1） |

この結果から、次のことを前提にします。

- ユーザーは名前で渡します。数値の UID を名前の欄に渡したときの扱いは、確認した範囲のドキュメント（API リファレンスとユーザーガイド）には見当たらず、実機では 3/3 が `FAILED` でした。
- 解決した UID と GID は、リクエストごとに LDAP を引いていません。観測: LDAP の `uidNumber` を変えても、既存の Access Point も、キャッシュを消した後に作った新しい Access Point も、変更前の uid のままでした（各 3/3）。ONTAP 自身の LDAP の引き（`getpwbyname` 相当）は、変更後の uid を返しました。仕様の記述: `unix-user` のキャッシュは `ttl` の既定が 24 時間で、`user-by-name` の削除で消えます（[settings modify](https://docs.netapp.com/us-en/ontap-cli/vserver-services-name-service-cache-unix-user-settings-modify.html)、確認 2026-12-09）。AWS のページは、uid をいつ決めるか（作成時か、リクエストごとか）を書いていません（仕様に記述なし。確認 2026-12-10、探した範囲: Troubleshooting S3 access point issues、OntapFileSystemIdentity）。判断: 古い uid を保持している層は `unix-user` のキャッシュの外にあり、その名前は分かりません。「同じユーザー名の Access Point が 1 本でも残っていると、最初に解決した uid が使われる」という仮説を立てましたが、各 1 回の観測から立てたもので、機構は確かめていません。次の一手: `uidNumber` を変える運用では、そのユーザーの Access Point をすべて削除して作り直し、`ls -ln`（実際のファイル）と `vserver services access-check authentication show-creds -node <ノード> -vserver <SVM> -unix-user-name <名前> -show-partial-unix-creds true`（ONTAP の解決）の両方で確かめます。キャッシュの削除や `ttl` の短縮で反映されるとは書かないでください。詳細は [Hub のノート](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/blob/main/docs/ja/domains/security-governance/notes/access-point-authorization-layers.md#ldap-の-uidnumber-の変更とキャッシュの測定) にあります
- 6 時間より長い停止の動作は測っていません。6 時間 0 分 7 秒の停止（`ttl=PT1M`、1 回）でも、既存の Access Point は `MISCONFIGURED` になりませんでした。`aws fsx describe-s3-access-point-attachments` の `Lifecycle` と `LifecycleTransitionReason` を定期的に読みます。

#### LDAP の Access Point が FAILED になるときの見方

| 症状 | 確認したこと | 見方と対処 |
|---|---|---|
| 作成の約 40 秒後に `Lifecycle=FAILED`、`LifecycleTransitionReason.Message` が `Failed to lookup the provided user in ONTAP.` | LDAP の設定前、LDAP にもローカルにもない名前、数値の UID、ns-switch から `ldap` を外した状態の合計 10 回が、すべてこの形 | 順に確かめる。(1) 名前が LDAP に存在するか（`ldapsearch`）。(2) SVM の LDAP の構成を読む（手順 1 の読み戻し）。(3) ns-switch の `passwd` と `group` の両方に `ldap` があるか。(4) 名前を文字列で渡しているか。直したら、`FAILED` の Access Point を `aws fsx detach-and-delete-s3-access-point --name <名前>` で消して作り直す（`FAILED` のものは一覧に残る） |
| `LifecycleTransitionReason` の `OntapError` が空 | `FAILED` のどれでも空で、`Message` だけが入っていた | API リファレンスにある `OntapError` の欄は、この失敗では空だった。`Message` を読む |
| ONTAP で名前解決を確かめたいが、`show-creds` が `405 invalid operation` | `private/cli/vserver/services/access-check/authentication/show-creds` が `405`、`cluster/nodes` が 0 件（`fsxadmin` の REST、1 回） | 最初の 1 回は `405` で、REST では確かめられなかった。2026-12-10 の測定では、`-node`、`-vserver`、`-unix-user-name` を付けた `show-creds` が REST の private CLI で `200` を返した（各 1 回。呼び出しの形の違いが原因かは確かめていない）。Access Point の作成の成否でも確かめられる |
| ns-switch を `files,ldap` に戻した直後 | 70 秒後の作成が 3/3 `AVAILABLE` | 戻した後、待たずに作れた |
| LDAP が止まっている間の作成 | 解決済みの名前は `AVAILABLE`（3/3）、一度も解決していない名前は `FAILED`（1/1） | LDAP を戻してから作る |

#### LDAP の TLS の設定と確かめ方

LDAP のサーバーとの通信を TLS にするときの判断です。2026-12-10 の測定（ONTAP 9.19.1P4D3、ap-northeast-1、第 1 世代 `SINGLE_AZ_1`、OpenLDAP 2.6.10 の LDAP サーバー 1 台、自己署名の CA、各ケース 3 回、LDAP は匿名の読み取り）の要点です。ケースごとのサーバーのログと設定は [Hub のノート](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/blob/main/docs/ja/domains/security-governance/notes/access-point-authorization-layers.md#ldaps-と-starttls-の測定) にあります。

| ケース | ONTAP の LDAP の設定と、サーバーの証明書 | Access Point の作成（3 回） |
|---|---|---|
| 平文（対照） | ポート 389、TLS なし | 3/3 `AVAILABLE` |
| STARTTLS | ポート 389。サーバーの CA を SVM に入れ、証明書の SAN にサーバーの IP がある | 3/3 `AVAILABLE`（サーバーのログに `STARTTLS` と `TLS established`） |
| LDAPS | ポート 636（`ldaps_enabled`）、同じ証明書 | 3/3 `AVAILABLE` |
| SVM に入れていない CA が署名した証明書（STARTTLS と LDAPS の各 3 回） | 同上 | 6/6 `FAILED` |
| 証明書の CN と SAN がサーバーの IP と合わない（STARTTLS と LDAPS の各 3 回） | 同上 | 6/6 `FAILED` |
| サーバーが TLS を持たない（STARTTLS） | `slapd` が STARTTLS に `Protocol error (2)` を返す | 3/3 `FAILED` |

- 観測: `FAILED` の文言は、原因が何でもすべて `Failed to lookup the provided user in ONTAP` でした（15/15）。原因は ONTAP の LDAP の状態（`GET /api/name-services/ldap/{svm.uuid}?fields=status`）にあり、CA の不一致は `certificate verify failed (unable to get local issuer certificate)`、アドレスの不一致は `hostname (<IP>) does not match CN` と出ました。ONTAP は LDAP の設定を `PATCH` した時点で接続を検証し、証明書が不正だと `400`（`Certificate verification failed`）で拒否しました。`skip_config_validation=true` を付けると設定でき、状態は `down` になりました。証明書が不正なときに、平文へ戻ることはありませんでした。STARTTLS でポートを 636 にする `PATCH` は、`400`（`Cannot use port "636" when "ldaps_enabled" is "false"`）で拒否されました
- 仕様の記述: STARTTLS は、LDAP サーバーの自己署名のルート CA 証明書のインストールが要り、ポートは既定の 389 のままにします（[Create an LDAP client configuration](https://docs.netapp.com/us-en/ontap/nfs-config/create-ldap-client-config-task.html)、確認 2026-12-10）。REST の項目は [name-services/ldap](https://docs.netapp.com/us-en/ontap-restapi/name-services_ldap_endpoint_overview.html) にあります（確認 2026-12-10）。LDAPS の手順のページは読んでいません
- 判断: 分かること: 自己署名の CA を SVM に入れ、サーバーの証明書がその CA の署名で、サーバーのアドレスが CN か SAN と合えば、STARTTLS と LDAPS は動きます。CA の不一致、アドレスの不一致、サーバーが TLS を持たない場合は、Access Point を作れません。分からないこと: 証明書の期限切れ（理由: 技術的に難しい。OpenSSL 3.0 の `x509 -req` で過去の期限の証明書を作れない）、LDAP サーバーが複数ある場合、LDAPS の手順の仕様（理由: 時間）
- 次の一手: `servers` に IP を使うなら、証明書の SAN に同じ IP を入れます。LDAP の設定を変えたら、Access Point を作る前に `GET /api/name-services/ldap/{svm.uuid}?fields=status` を読み、状態が `down` のままでないことを確かめます。STARTTLS ではポートを変えません

#### AD 参加の SVM での取り込みの判断

2026-12-09 から 2026-12-10（UTC）の測定です。ONTAP 9.19.1P4D3、ap-northeast-1、第 1 世代 `SINGLE_AZ_1`（1,024 GiB、128 MBps）、AWS Managed Microsoft AD に参加した SVM（NFS v4.1 と監査を有効）、取り込みは `MapConcurrency=4`、`ApprovalSigning` あり。詳細は [Hub のノート](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/blob/main/docs/ja/domains/security-governance/notes/access-point-authorization-layers.md#ad-のドメインユーザー名を-unix-の-access-point-のユーザーにした測定) にあります。

- 所有者、ACL、監査（NTFS スタイルのボリューム、WINDOWS の Access Point）: 5 件の取り込みを 3 回行い、3/3 が `INGEST_VERIFIED` で、取り込んだ 15 件すべての所有者は Access Point のドメインユーザー、ACL は親からの継承でした。SMB の許可と拒否は 9 回中 9 回が期待どおり（取り込みのユーザーと同じ `authorized` は許可、`denied` と、Administrators ではない `Admin` は拒否）です。ONTAP の監査は `Source=HTTP` の 4656 と 4663 で、主体は SID だけ（`SubjectUserName` は `Not Present`）でした
- AD のドメインユーザーの名前を UNIX の Access Point のユーザーにする
  - 観測: `AVDGOVK\authorized` と `authorized` で、作成が `FAILED` でした。`win_unix` のマッピングがあっても同じです。SVM の files に同名の UNIX ユーザーを足すと `AVAILABLE` になり、ファイルの所有者は ONTAP REST で uid 21001、gid 1000、モード 644 でした（4 件中 2 件ずつ同値）
  - 仕様の記述: `UnixUser` は、ONTAP の ns-switch の passwd と group（files、ldap）で uid と gid に解決できる必要があります。名前マッピングは書かれていません（[Troubleshooting S3 access point issues](https://docs.aws.amazon.com/fsx/latest/ONTAPGuide/troubleshooting-access-points-for-fsxn.html)、確認 2026-12-10。探した範囲: 同ページ、`create-access-points.html`、`s3-ap-manage-access-fsxn.html`）
  - 判断: `UnixUser` の解決は passwd と group だけで、`win_unix` は使われません。UNIX の Access Point に AD のユーザーを使うには、SVM の files か LDAP に UNIX ユーザーが要ります。回数は、`AVDGOVK\authorized` と `authorized` が各 1 回、`denied` が 3 回で、UNIX ユーザーを足した後は 1 つの Access Point を 1 回作っただけです
  - 次の一手: UNIX スタイルのボリュームの Access Point には、先に `vserver services name-service unix-user create`（または LDAP）で uid と gid を決めてから作ります。AD の SID との対応が要るなら、NTFS スタイルのボリュームと WINDOWS の Access Point を使います
- NFS クライアントに所有者が `65534` と表示される
  - 観測: ONTAP REST は uid 20001（対照）と 21001 を返しましたが、NFSv4 のクライアントは対照を `65534 65534`、`authorized` を `21001 65534` と表示しました。クライアントには同名のユーザーとグループがありません
  - 仕様の記述: ONTAP は NFSv4 の所有者を名前で渡し、ID ドメインは NIS ドメイン、なければ DNS ドメインです（[Specify the user ID domain for NFSv4](https://docs.netapp.com/us-en/ontap/nfs-admin/specify-user-id-domain-nfsv4-task.html)、確認 2026-12-10）
  - 判断: 表示の差は、クライアント側で NFSv4 の名前の解決が失敗したためと考えています（推測）。ファイルの所有者そのものは ONTAP の値が正です。ただし `idmapd.conf` の `Domain` は未設定で、ドメインの一致は確かめていません
  - 次の一手: uid の比較は、ONTAP REST か `sec=sys` の NFSv3 で行います。NFSv4 で名前を一致させるなら、クライアントに同名のユーザーとグループを作ります
- Kerberos の NFS（`krb5`、`krb5i`、`krb5p`）で、チケットを消してもマウントが使える
  - 観測: 取り込んだファイルは、`authorized` が 3 つの方式すべてで読み取り、一覧、作成に成功し、`denied` は `krb5` で作成が `Permission denied`（3/3）でした。チケットなしで新しくマウントすると、`authorized` も `Permission denied`（3/3）でした。マウントを維持したまま `kdestroy` すると、読み取りも作成も成功しました（3 回）。取り込み（`Source=HTTP`）は Kerberos のログオン（4624）を伴いません。NFSv4 の Kerberos のログオンは監査に出ませんでした
  - 仕様の記述: RPCSEC_GSS のセキュリティコンテキストは、資格情報で確立する、両端が共有する状態です（[rpc.gssd(8)](https://man7.org/linux/man-pages/man8/rpc.gssd.8.html)、確認 2026-12-10）。コンテキストの有効期間とチケット削除の関係は、この man には書かれていません
  - 判断: 確立済みのコンテキストが使われ続けたと考えています（未確認。コンテキストの期限切れまで待っていません）。チケットの失効や削除で、使用中のマウントのアクセスが直ちに止まるとは限りません
  - 次の一手: 失効で止めたいときは、マウントを外します。チケットの有効期間（既定 10 時間）を過ぎるまで待つ測定は、していません（理由: 時間）
- NTFS スタイルのボリュームを `sec=sys` の NFS でマウントすると、`access denied by server` になることがある
  - 観測: `sec=sys` のマウントが 2 回失敗し、3 回目に成功しました。間に、export policy の rule、NFS の資格情報のキャッシュ、root の `unix_win` のマッピング（`root` から機械アカウント）を順に変えました
  - 仕様の記述: NFS の Kerberos の要件のページ（確認 2026-12-10）には、NTFS スタイルのボリュームで UNIX ユーザーを Windows ユーザーに引くマッピングが要るという記述がありません
  - 判断: 原因は root の `unix_win`、export policy の rule、キャッシュのどれかで、変えた条件が 3 つあるため切り分けられていません。root の `unix_win` が原因だと考えています（未確認）
  - 次の一手: NTFS スタイルのボリュームを NFS で使う手順には、root と各 UNIX ユーザーの `unix_win` を先に置きます。切り分けるなら、root の `unix_win` だけを外して、マウントが失敗に戻るかを 3 回測ります（この測定では行っていません）
- 継承を切った親の下へ 1,000 件
  - 観測: `icacls /inheritance:r` で継承を切った親（`authorized`、`GrpA`、Administrators、SYSTEM だけ）の下へ、1 KiB のオブジェクト 1,000 件を取り込みました。4 回すべてが 1,000/1,000 `INGEST_VERIFIED` で、全件の ACL は 4 つの主体だけで、Everyone を含みませんでした（ボリュームの既定を継承する対照の親では、1,000 件すべてが Everyone のフルコントロール）。所要は、単独の 2 回が 705.5 秒と 669.0 秒、他の実行と同時に流した 3 回が 642.5 秒、1,027.1 秒、637.4 秒（対照の親）でした。Lambda の失敗とスロットルは 0 です
  - 仕様の記述: 取り込みの並列度は `MapConcurrency`（今回 4）です。1 件あたりの所要の保証は、AWS の公開文書にありません（探した範囲: このコードの README のみ。AWS の文書は検索していません）
  - 判断: 同時に流した 3 回のうち 1,027.1 秒だけが遅く、原因は特定できていません。1 回の所要時間は一般化しません
  - 次の一手: 時間の見積もりは、単独の実行（1,000 件で 669〜705 秒、`MapConcurrency=4`）を使い、並列で流すときは個別に測ります

#### 呼び出し側を OIDC の ID にする構成

呼び出し側（`CopyObject` などを呼ぶ主体）を、IAM のユーザーやロールではなく、外部の OIDC の IdP の ID にする構成です。測定では、Amazon Cognito のユーザープールを IdP にしました。IAM に OIDC プロバイダーを登録し、ロールの信頼ポリシーで `sts:AssumeRoleWithWebIdentity` を許可します。引き受けたロールが、Access Point のポリシーと IAM のポリシーで認可されます。ファイルシステム側の認可は、OIDC の ID ではなく、Access Point のファイルシステムユーザーです。

1. IAM に OIDC プロバイダーを登録します。issuer は `https://cognito-idp.<リージョン>.amazonaws.com/<ユーザープール ID>`、クライアント ID は Cognito のアプリクライアントの ID です。次のコマンドは IAM のドキュメントの形で書いたもので、測定で実行した引数の全文は残していません。

   ```bash
   aws iam create-open-id-connect-provider \
     --url https://cognito-idp.<リージョン>.amazonaws.com/<ユーザープール ID> \
     --client-id-list <アプリクライアントの ID>
   ```

2. ロールの信頼ポリシーに、`aud` と `sub` の条件を書きます。`<ISS>` は、issuer から `https://` を除いた `cognito-idp.<リージョン>.amazonaws.com/<ユーザープール ID>` です。

   ```json
   {
     "Version": "2012-10-17",
     "Statement": [{
       "Effect": "Allow",
       "Principal": {"Federated": "arn:aws:iam::<アカウント ID>:oidc-provider/<ISS>"},
       "Action": "sts:AssumeRoleWithWebIdentity",
       "Condition": {"StringEquals": {"<ISS>:aud": "<アプリクライアントの ID>", "<ISS>:sub": "<許可するユーザーの sub>"}}
     }]
   }
   ```

   IAM の OIDC の既定の条件キーは `amr`、`aud`、`email`、`oaud`、`sub` です（[OIDC federation](https://docs.aws.amazon.com/IAM/latest/UserGuide/id_roles_providers_oidc.html)、2026-12-09 確認）。グループで絞ろうとして `<ISS>:cognito:groups` と `<ISS>:groups` を条件に書くと、`create-role` が `MalformedPolicyDocument: Conditions must be prefaced by a vendor.` で拒否されました（2 回）。測定では `sub` で絞りました。グループで絞る構成（Cognito の Pre token generation Lambda でグループ名を `principal_tags` に入れる）は、「[OIDC のグループによる絞り込み、トークンの期限切れ、SAML](#oidc-のグループによる絞り込みトークンの期限切れsaml)」にあります。ユーザープール側でグループごとにアプリクライアント（`aud`）を分ける設計は、測っていません（理由: 範囲外）。

3. Access Point のポリシーで、ロールを名指しで許可し、それ以外を拒否します。管理に使うロールは、例外に入れます。ポリシーは `aws s3control put-access-point-policy --account-id <12 桁> --name <Access Point の名前> --policy file://ap-policy.json` で付けます。

   ```json
   {
     "Version": "2012-10-17",
     "Statement": [
       {"Sid": "AllowOidcRole", "Effect": "Allow",
        "Principal": {"AWS": "arn:aws:iam::<アカウント ID>:role/<OIDC 用のロール>"},
        "Action": ["s3:PutObject", "s3:GetObject", "s3:ListBucket"],
        "Resource": ["arn:aws:s3:<リージョン>:<アカウント ID>:accesspoint/<Access Point の名前>", "arn:aws:s3:<リージョン>:<アカウント ID>:accesspoint/<Access Point の名前>/object/*"]},
       {"Sid": "DenyEveryoneElse", "Effect": "Deny", "Principal": {"AWS": "*"}, "Action": "s3:*",
        "Resource": ["arn:aws:s3:<リージョン>:<アカウント ID>:accesspoint/<Access Point の名前>", "arn:aws:s3:<リージョン>:<アカウント ID>:accesspoint/<Access Point の名前>/object/*"],
        "Condition": {"ArnNotLike": {"aws:PrincipalArn": ["arn:aws:iam::<アカウント ID>:role/<OIDC 用のロール>", "arn:aws:iam::<アカウント ID>:role/<管理用のロール>"]}}}
     ]
   }
   ```

4. IdP が発行した ID トークンで、ロールを引き受けて呼び出します。トークンはファイルに保存しないか、使った後に消します。

   ```bash
   aws sts assume-role-with-web-identity --role-arn <OIDC 用のロールの ARN> --role-session-name <ユーザーごとの名前> --web-identity-token file://<トークンのファイル>
   ```

   返った一時的な認証情報で `aws s3api copy-object` を呼びます。ユーザーを区別するには、ロールではなくセッション名（`roleSessionName`）と `sub` を使います。

測定の結果です。条件は、ONTAP 9.19.1P4D3、2026-12-09 UTC、ap-northeast-1、UNIX スタイルのボリューム、Access Point のユーザーは ONTAP のローカルの UNIX ユーザー（uid 30001、gid 30100）です。

| 確認する項目 | 期待する結果 |
|---|---|
| 許可ユーザーのトークンで引き受けて `CopyObject` | 引き受け 3/3 成功、`CopyObject` 3/3 成功 |
| 許可されていないユーザーのトークンで引き受け | 3/3 `AccessDenied`（`Not authorized to perform sts:AssumeRoleWithWebIdentity`）。信頼の `sub` が違うロールを許可ユーザーが引き受ける対照も `AccessDenied`（1/1） |
| Access Point のポリシーで、別のロールを拒否 | 許可したロールは 3/3 成功。引き受けは成功するがポリシーが許可しないロールは、3/3 `AccessDenied`（CloudTrail の `errorMessage` は `with an explicit deny in a resource-based policy`）で、ファイルは作られない。例外にした管理用の SSO のロールは 3/3 成功 |
| CloudTrail の管理イベント（`AssumeRoleWithWebIdentity`） | `userIdentity.type` は `WebIdentityUser`。`identityProvider`（issuer）、`userName`（`sub`）、`principalId`、`responseElements` の `subjectFromWebIdentityToken`、`provider`、`audience`、`requestParameters.roleArn`、`roleSessionName` に OIDC の ID が残る（成功 11 件） |
| CloudTrail のデータイベント（`CopyObject`、`GetObject`） | `userIdentity.type` は `AssumedRole`（`WebIdentityUser` ではない）。ロールの ARN にセッション名が付き、OIDC の ID は `sessionContext.webIdFederationData` の `federatedProvider` と `attributes`（`<ISS>:amr`、`:aud`、`:sub`）に残る。`CopyObject` 1 回ごとに `AWS Internal` の `GetObject` が 1 件付く |
| 失敗した `AssumeRoleWithWebIdentity` | 使った trail に 0 件（`lookup-events` でも 0 件）。失敗したのは 4 回。trail に出ない理由は確かめていない |
| ファイル側（所有者と ONTAP の監査） | OIDC の 6 回と SSO の 6 回の作成が、すべて uid 30001、gid 30100、ONTAP の監査は `Source=HTTP`、`uid=30001 gid=30100` の 12 件。OIDC の `sub`、ロール、セッション名は、ファイルにも監査にも出ない |

「誰が」呼んだかは CloudTrail、「どのファイルの ID で」作られたかは ONTAP の監査に残るので、キーと時刻で突き合わせます。CloudTrail の記録を使った trail は、このセッションが作ったものではない既存の trail でした。

S3 Access Grants で OIDC の ID に権限を渡す構成も試しました。S3 Access Grants のドキュメントが場所として挙げるのは、既定の `s3://`、バケット、バケットの中のプレフィックスです（[concepts](https://docs.aws.amazon.com/AmazonS3/latest/userguide/access-grants-concepts.html)、[locations](https://docs.aws.amazon.com/AmazonS3/latest/userguide/access-grants-location.html)、2026-12-09 確認）。FSx for ONTAP のドキュメントが Access Point の認可として挙げるのは、呼び出し元の IAM ポリシー、Access Point のポリシー、VPC エンドポイントのポリシー、SCP、ファイルシステムユーザーです（[Managing access point access](https://docs.aws.amazon.com/fsx/latest/ONTAPGuide/s3-ap-manage-access-fsxn.html)、2026-12-09 確認）。実測では、汎用バケットのプレフィックスへの grant は作れ、`GetDataAccess` が `s3://<バケット>/t5/*` を返しました（対照）。FSx for ONTAP の Access Point を対象にした grant は、エイリアスをバケットとして指定すると `InvalidAccessGrant`（要求した S3 バケットを見つけられない旨のメッセージ）、Access Point の ARN の形では `InvalidAccessGrant: The specified Access Grant is invalid` で、作れませんでした（各 1 回）。このため、呼び出し側の絞り込みは、Access Point のポリシーと IAM のロールで行います。場所を登録するロールの信頼ポリシーには、`aws:SourceArn` と `aws:SourceAccount` の条件が要りました（足す前は `InvalidIamRole`、1 回）。

#### OIDC のグループによる絞り込み、トークンの期限切れ、SAML

2026-12-10 の測定です。OIDC は Amazon Cognito のユーザープール（Essentials、Pre token generation Lambda の `V2_0`）、SAML は EC2 上の Keycloak 26.8.2（`start-dev`）を IdP にしました。Access Point のユーザーは ONTAP のローカルの UNIX ユーザー（uid 30001、gid 30100）です。詳細は [OIDC](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/blob/main/docs/ja/domains/security-governance/notes/access-point-authorization-layers.md#oidc-のグループによる絞り込みとトークンの期限) と [SAML](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/blob/main/docs/ja/domains/security-governance/notes/access-point-authorization-layers.md#saml-20-でサインインした呼び出し元) の Adoption Playbook のノートにあります。

- グループで絞る（OIDC）
  - 観測: Lambda が、グループ名を ID トークンの `https://aws.amazon.com/tags` の `principal_tags.group` に入れました。グループ `ingest-writers` の `oidc-allowed` と、グループなしの `oidc-denied` を、3 通りの絞り方で各 6 回試しました。信頼ポリシーの `aws:RequestTag/group` では、`oidc-denied` の引き受けが 6/6 `AccessDenied`。ロールの ID ポリシーの `aws:PrincipalTag/group`、または Access Point のポリシーの `aws:PrincipalTag/group` の `Deny` では、引き受けは 6/6 成功し、`CopyObject` が 6/6 `AccessDenied` でした。`oidc-allowed` は、どの絞り方でも 6/6 成功です。信頼ポリシーに `sts:TagSession` がないと、許可ユーザーも 6/6 `AccessDenied`（対照）でした。作られたファイル 42 件は、すべて uid 30001、gid 30100 で、OIDC の `sub` やグループはファイルの所有者に出ませんでした
  - 仕様の記述: IAM の OIDC の条件キーは `amr`、`aud`、`email`、`oaud`、`sub` で、グループは使えません（[OIDC federation](https://docs.aws.amazon.com/IAM/latest/UserGuide/id_roles_providers_oidc.html)、確認 2026-12-10）
  - 判断: グループで絞るには、IdP がグループをセッションタグ（`principal_tags`）として渡し、信頼ポリシーに `sts:TagSession` を許す必要があります。絞る場所は 3 つとも成立しました
  - 次の一手: 絞る場所は 1 つに決め、拒否を確かめるときは、引き受けの失敗（信頼ポリシー）と `CopyObject` の失敗（ID ポリシー、Access Point のポリシー）を区別して読みます
- トークンの期限切れ
  - 観測: `exp` の後も `AssumeRoleWithWebIdentity` は 288 秒後まで成功し、308 秒後に `ExpiredTokenException` になりました（3 トークンで 3/3 同じ境界、20 秒間隔の確認）。引き受け済みのセッション（`DurationSeconds=900`）は、トークンの期限切れの後も `CopyObject` に 3/3 成功し、引き受けから 900 秒を過ぎると 3/3 `ExpiredToken` でした
  - 仕様の記述: IAM は、クロックのずれのために、`exp` の後 5 分の猶予を設けます（[OIDC federation](https://docs.aws.amazon.com/IAM/latest/UserGuide/id_roles_providers_oidc.html)、確認 2026-12-10）
  - 判断: 観測の境界（288〜308 秒）は、仕様の 5 分と一致します。トークンの期限が切れても、5 分間は引き受けられ、引き受け済みのセッションはセッションの期限まで使えます。トークンを無効にしたとき（Cognito の `GlobalSignOut` など）に、引き受け済みのセッションが止まるかは分かりません（理由: 範囲外）
  - 次の一手: 呼び出し側を止めるときは、トークンの期限に頼らず、ロールのセッションの期限（`DurationSeconds`）を短くするか、Access Point のポリシーで拒否します（拒否の `Deny` が働くことは 6/6 で確かめました。セッションの途中でポリシーを変える操作は、測っていません）
- 失敗した引き受けは CloudTrail に出ない
  - 観測: 成功した `AssumeRoleWithWebIdentity` の 101 件は `userIdentity.type=WebIdentityUser` で、`requestParameters.principalTags` に `{"group":"ingest-writers"}`（87 件）か `{"group":"none"}`（14 件）が残りました。失敗（`AccessDenied` 18 回以上、`ExpiredTokenException` 20 回以上）は、ap-northeast-1 と us-east-1 の `lookup-events` で 0 件でした。データイベントの `userIdentity.type` は `AssumedRole` で、OIDC の `sub` などは `sessionContext.webIdFederationData` に残り、`principal_tags` は出ません
  - 仕様の記述: CloudTrail は、認証されていない `AssumeRoleWithWebIdentity` の要求を記録しますが、正当とみなせる条件を満たさない要求は記録されないことがあります（[Logging IAM and AWS STS API calls](https://docs.aws.amazon.com/IAM/latest/UserGuide/cloudtrail-integration.html)、確認 2026-12-10）
  - 判断: 観測は記述と食い違いません（記述が条件付きのため）。失敗が記録されない条件は分かりません
  - 次の一手: 失敗の監視は CloudTrail の管理イベントだけに頼らず、Cognito 側のログと IdP のログを併用します
- SAML 2.0 の呼び出し元
  - 観測（各 3 回）: Role 属性のある SAMLResponse で `assume-role-with-saml` が 3/3 成功し、`CopyObject` も 3/3 成功しました。同じ SAMLResponse を、有効期間内にもう 1 回使っても 3/3 成功しました。Role 属性のない SAMLResponse は 3/3 `InvalidIdentityToken`（`Invalid base64 SAMLResponse`）でした。発行の 330 秒後は 3/3 `ExpiredTokenException`（`Token must be redeemed within 5 minutes of issuance`）で、引き受け済みのセッションは 330 秒後も `CopyObject` が 3/3 成功しました。作られたファイル 9 件は uid 30001、gid 30100 で、SAML の NameID はファイルに出ませんでした
  - 仕様の記述: Role 属性は、1 つ以上のロールとプロバイダーの組を含む必要があります（[Configure SAML assertions](https://docs.aws.amazon.com/IAM/latest/UserGuide/id_roles_providers_create_saml_assertions.html)、確認 2026-12-10）。エラーの文言と、SAMLResponse の再利用は、仕様に記述なし（探した範囲: 同ページと `troubleshoot_saml.html`）
  - 判断: 拒否は仕様どおりですが、`Invalid base64 SAMLResponse` は原因（Role 属性の欠落）を示しません。「base64 が壊れている」と読んで IdP の符号化を疑うと、遠回りになります。SAMLResponse は 5 分以内なら再利用できます。Role 属性のない応答の後で、署名の欠落、非 ARN の Role 値、設定の反映のどれが原因だったかは、3 つを同時に直したので切り分けていません
  - 次の一手: このエラーが出たら、SAMLResponse をデコードして Role 属性の有無を先に見ます。SAMLResponse は、再利用できるので、記録に残しません。`SubjectConfirmationData` の `NotOnOrAfter`（1 分）と `Conditions`（5 分）のどちらが有効かは、測っていません（理由: 時間）
  - 呼び出し元の記録: CloudTrail の管理イベント `AssumeRoleWithSAML` は 6 件（成功 6 回と一致）で、`userIdentity.type=SAMLUser`、`userName` に NameID、`requestParameters` に `sAMLAssertionID` と `roleSessionName` が残ります。失敗した 6 回は 0 件でした。データイベントは `AssumedRole` で、ユーザーを示す場所は、ロールのセッション名だけです

#### UNIX ボリュームで NFSv4 の監査 ACE を付けて監査する手順

UNIX セキュリティスタイルのボリュームでは、SMB の SACL の代わりに、NFSv4 の ACL の監査 ACE で、ONTAP の監査の対象を決めます。測定の条件は、ONTAP 9.19.1P4D3、2026-12-09 UTC、ap-northeast-1、UNIX スタイルのボリューム（Access Point のユーザーは root）です。

1. SVM の NFSv4 の ACL を有効にします。既定は、`v40_features.acl_enabled` と `v41_features.acl_enabled` がともに `false` です。`nfs4_setfacl` は、有効にする前は使えません（クライアントには `nfs4-acl-tools` を入れます）。

   ```bash
   curl -sk --user fsxadmin -X PATCH "https://<管理エンドポイント>/api/protocols/nfs/services/<SVM の UUID>" \
     -H 'Content-Type: application/json' \
     -d '{"protocol": {"v40_features": {"acl_enabled": true}, "v41_features": {"acl_enabled": true}}}'
   curl -sk --user fsxadmin "https://<管理エンドポイント>/api/protocols/nfs/services/<SVM の UUID>?fields=protocol"
   ```

2. ONTAP の監査を有効にします。ログ用のボリュームは、NTFS の手順 5 と同じく、FSx の API で別に作ります（この測定の接合パスは `/audit_log`）。本文は、読み戻した設定から組み立てたものです。

   ```bash
   curl -sk --user fsxadmin -X POST "https://<管理エンドポイント>/api/protocols/audit" \
     -H 'Content-Type: application/json' \
     -d '{"svm": {"name": "<SVM 名>"}, "enabled": true, "log_path": "/audit_log", "log": {"format": "xml"}, "events": {"file_operations": true}}'
   ```

3. NFSv4.1 でマウントし、置き先の親に監査 ACE を付けます。`U` は監査の ACE、`f` と `d` はファイルとディレクトリへの継承、`S` と `F` は成功と失敗の記録です。読み戻しで、親の ACE と、その下に作った新しいファイルに継承された ACE（`U:SF:EVERYONE@:rwadxtTnNcCoy`）を確かめました。

   ```bash
   sudo mount -t nfs -o vers=4.1 <SVM の NFS エンドポイント>:/<ジャンクション> /mnt/v4
   sudo nfs4_setfacl -a U:fdSF:EVERYONE@:rwaDdxtTnNcCoy /mnt/v4/<親>
   sudo nfs4_getfacl /mnt/v4/<親>
   ```

4. `CopyObject`、`PutObject`、`GetObject` を実行し、ログを閉じて読みます。ログのファイル（`audit_<SVM 名>_D….xml`）が見えるまで、閉じてから 20〜60 秒かかりました。NFS の読み取りは、クライアントのページキャッシュを捨てる（`echo 3 > /proc/sys/vm/drop_caches`）まで、監査に 0 件でした。書き込みの直後の読み取りが、キャッシュから返るためです。

   ```bash
   curl -sk --user fsxadmin -X POST "https://<管理エンドポイント>/api/private/cli/vserver/audit/rotate-log" \
     -H 'Content-Type: application/json' -d '{"vserver": "<SVM 名>"}'
   ```

記録の結果です（NFSv4 の監査 ACE のある親の下。各 3 回、`uid 20001` の NFSv4.1 の書き込みは 1 回）。

| 操作 | 監査の記録 | `Source` | 主体 |
|---|---|---|---|
| S3 の `CopyObject`、`PutObject` | `4656 Create Object`（`CopyObject` と `PutObject` で同じ形。区別するフィールドはない。`4663 Write Object` は付かない） | HTTP | `SubjectUnix Uid=0 Gid=1`（Access Point の root。数値） |
| S3 の `GetObject` | `4663 Read Object` | HTTP | 同じ |
| NFSv3 の書き込み | `4656 Create Object` と `4663 Write Object` | NFSv3 | `Uid=0 Gid=0` |
| NFSv4.1 の書き込み | `4656 Open Object`、`4663 Write Object`、`4658 Close Object` | NFSv4 | `Uid=0`、`uid 20001` での書き込みは `Uid=20001 Gid=20100`（名前ではなく数値） |
| NFS の読み取り（キャッシュを捨てた後。NFSv3 は 6 回、NFSv4.1 は 3 回） | `4663 Read Object`（NFSv4 には `4656` と `4658` も付く） | NFSv3、NFSv4 | `Uid=0 Gid=0` |
| 監査 ACE のない親の下の全操作（S3 と NFS、各 3 回） | 0 件 | | |

NFSv4 の監査 ACE を付けても、Access Point の `CopyObject`、`PutObject`、`GetObject`（9/9）は `AccessDenied` になりませんでした。UNIX スタイルでは、NTFS の SMB の記録と違い、`SubjectUnix` に数値の uid と gid が入り、ユーザー名は入りません。IAM の主体は、監査に出ません。ログ用のボリュームの撤去は、NTFS と同じく、監査の設定を先に削除します（[障害時の対処](#障害時の対処)）。

#### 設計の指針

| 知りたいこと | 見る場所 | その記録に出ないもの |
|---|---|---|
| どの IAM の主体が、どのバケットのどのキーから、どのキーへコピーしたか | CloudTrail のデータイベント（`userIdentity`、`x-amz-copy-source`、`key`） | ファイルシステム側のユーザー（SID も） |
| どのファイル識別（SID）が、どのパスを作り、読んだか | ONTAP の監査（`Source=HTTP`）。SACL のある親の下だけ | IAM の主体、呼び出し元の IP アドレス（`SubjectIP` は AWS 側のアドレス）、コピーであること、コピー元の読み取り |
| 誰が SMB で開いたか | ONTAP の監査（`Source=CIFS`） | S3 の経路の操作 |

次の 2 つの表は、ID の種類ごとに、ファイルと記録に何が出るかをまとめたものです。1 つ目は Access Point のファイルシステムユーザーの種類、2 つ目は呼び出し側の ID の種類です。

| Access Point のファイルシステムユーザー | 取り込んだファイルの所有者 | ONTAP の監査の主体（S3 の経路） |
|---|---|---|
| ワークグループの CIFS サーバーのローカルユーザー（WINDOWS） | `<CIFS サーバー名>\<ユーザー名>`、グループは `<CIFS サーバー名>\None` | SID だけ。`SubjectUserName` は `Not Present` |
| AD のドメインユーザー（WINDOWS） | `<ドメイン>\<ユーザー名>`、グループは `Domain Users` | SID だけ。`SubjectUserName` は `Not Present` |
| LDAP の UNIX ユーザー（UNIX） | uid は LDAP の `uidNumber`、gid は LDAP の `gidNumber`（NFSv3 で読んだ数値） | LDAP のユーザーでの監査は測っていない（理由: 時間）。ローカルの UNIX ユーザーでは数値の uid と gid |
| ONTAP のローカルの UNIX ユーザー（UNIX） | ONTAP の unix-user の uid と gid（測定の `localuser1` は 30001:30100） | `SubjectUnix` の数値の uid と gid（`uid=30001 gid=30100`）。root は `Uid=0 Gid=1`。名前は出ない |

| 呼び出し側の ID | CloudTrail の主体 | ファイルの所有者と ONTAP の監査に出るか |
|---|---|---|
| IAM のロール（Identity Center のロールを含む） | データイベントの `userIdentity.type` は `AssumedRole`。ロールの ARN とセッション名が出る。Identity Center のユーザーは `onBehalfOf` | 出ない。所有者と監査の主体は、Access Point のファイルシステムユーザー |
| OIDC の ID（`AssumeRoleWithWebIdentity`） | 管理イベントは `WebIdentityUser`（`identityProvider`、`userName` が `sub`）。データイベントは `AssumedRole` で、OIDC の ID は `sessionContext.webIdFederationData` に残る | 出ない。所有者と監査の主体は、Access Point のファイルシステムユーザー |

- 監査は 2 つの記録で役割が違うので、キーと時刻で突き合わせます。CloudTrail のログファイルは、イベントの後 9〜457 秒で S3 に置かれました（ワークグループは 9〜301 秒の 36 件、AD 参加は 10〜457 秒の 122 件）。ONTAP のログは、閉じるまで読めません。`CopyObject` 1 回ごとに、コピー元の読み取りの `GetObject`（`AWS Internal`）の記録が 1 件付くので、件数を数えるときは除きます
- FSx for ONTAP の S3 Access Points の互換性の表は `PutObjectAcl` を非対応としているので（[Access point compatibility](https://docs.aws.amazon.com/fsx/latest/ONTAPGuide/access-points-for-fsxn-object-api-support.html)）、取り込んだファイルの ACL は、置き先の親からの継承だけで決まります。取り込みの前に、親へ ACL を付けます。取り込みの後に親の ACL を変えたときの、取り込み済みのファイルへの反映は、測っていません（理由: 範囲外）
- 取り込んだファイルと、暗黙に作られたディレクトリの所有者は、常に Access Point のユーザーです。取り込みを実行した人は所有者に出ないので、CloudTrail で追います。部門ごとの閲覧は、閲覧するグループを親の ACL に入れ、Access Point のユーザーには取り込みに要る範囲だけを与えます。測ったのは変更（Modify）の権限で、それより小さい権限で取り込めるかは、測っていません（理由: 時間）
- POSIX メタデータ（`file-owner`、`file-group`、`file-permissions`、`file-mtime`）は、NTFS のボリュームで所有者、ACL、更新時刻に反映されません。`HeadObject` の応答は渡したメタデータで、ファイルの実際の所有者ではないので、権限の確認に使いません。`reapply.sh` は NFS で POSIX の属性を戻すもので、NTFS の ACL と所有者は戻りません（[属性の付け直し](#属性の付け直し)）
- ONTAP の監査を有効にしたボリュームとログ用のボリュームは、撤去の前に監査の設定を削除します。監査の設定が残ると、ログ用のボリュームの削除が終わらず、SVM の削除が `BadRequest` で止まりました（[障害時の対処](#障害時の対処)）
- スナップショット、SnapMirror、ARP は、取り込み先のボリュームの設定です。この節の測定では設定していません。スナップショットと SnapMirror のこのコードでの動きは、「実機の通しで確かめた挙動」にあります

## 承認の操作

### 承認の決め方

承認は、削除してよいかの人の判断です。コピーの整合性チェックの一致は補助の信号で、判断の代わりをしません。保持や廃棄の規則、法令、保全（リーガルホールド）の対象かどうかの判断は、このコードの範囲外で、導入する組織が決めます。

| 役割 | 決めること | このコードでの操作 |
|---|---|---|
| データの持ち主 | 対象のフォルダと日数、保全の対象を外したこと、移した後の復元の要件 | 起動の入力（`prefix`、`olderThanDays`、`excludePrefixes`）を決める。承認の判断をする |
| 起動する人 | 入力を正しく入れること | `start-execution`。`requestedBy` に自分の ARN を入れる |
| 承認する人 | 一覧が承認してよい内容か | `send-task-success` または `send-task-failure`。起動する人とは別の IAM ロールにする |
| 運用の持ち主 | 通知先、アラームへの対応、戻しの依頼の入口 | 通知のトピックの購読、アラームの対応 |
| 監査の担当 | 承認と削除の記録の確認 | `AuditPrincipalArn` に指定したロールで `tools/verify_approval_chain.py` を実行する |

承認する人は、通知とマニフェスト（`manifests/<runId>.json`）で、次の項目を確かめます。マニフェストには、選択の条件（`selectionRule`）と、各ファイルの更新時刻（ONTAP が返したときは最終アクセス時刻）が入ります。

| 見るもの | 判断 |
|---|---|
| 件数と大きさの合計 | 想定した範囲か。桁が違えば拒否する |
| キーの接頭辞 | 対象のフォルダだけか。保全の対象が含まれていないか |
| 最終更新または最終アクセスの日付 | 選択の条件（`olderThanDays`）のとおりか |
| ストレージクラスと最小保管期間 | 選んだクラスと、最小保管期間（90 日または 180 日）を受け入れられるか |
| 2 つ目のコピーの有無 | なければ、削除の後は、アーカイブ用バケットのオブジェクトが唯一のコピーになる。受け入れられるか |
| 50 GiB を超えるファイルの有無 | あれば、Access Point へ戻せない。バケットからの取り出しで足りるか |
| バックアップの保持期間 | 削除の承認のとき、通知がバックアップの保持期間を確かめる 1 文を載せる。削除の前にバックアップがあるかを確かめる |

承認は CLI の操作です。データの持ち主が CLI を使わないときは、持ち主が一覧を確認して、チケットなどで承認し、承認する IAM ロールを持つ運用担当が `send-task-success` を実行します。この場合、`approver` は実行した運用担当の ARN になるので、持ち主の判断の記録は、チケットなど別の場所に残してください。`reference` に、そのチケットの番号などを書けます（次の「承認のコマンド」の `send-task-success`）。

### 承認のコマンド

承認の通知にはトークンを含めません。トークンは、Systems Manager Parameter Store の SecureString（`/<stack>/approvals/<runId>`）にあります。`<runId>` は、通知の件名（`Approval needed: archive run <runId>`）にあります。承認する人は、そのパラメーターを読める権限と、`states:SendTaskSuccess` の権限を持つ人です。

通知には、選択の条件、ストレージクラスと最小保管期間、人が読める大きさ、マニフェストの SHA-256 が載ります。マニフェストは、実行が書いた時点のダイジェストを実行の状態に保ち、承認を記録する時点の保存済みのマニフェストがそのダイジェストと違うと、`MANIFEST_CHANGED` で何も承認しません。通知の SHA-256 は、承認する人が `aws s3api get-object` などで取ったマニフェストのダイジェストと照合するための値です。

```bash
TOKEN=$(aws ssm get-parameter --name /<stack>/approvals/<runId> --with-decryption --query Parameter.Value --output text)
aws stepfunctions send-task-success --task-token "$TOKEN" \
  --task-output "{\"approved\": true, \"approver\": \"$(aws sts get-caller-identity --query Arn --output text)\", \"reference\": \"<チケット番号など、データの持ち主の了承の記録>\"}"
# 拒否:
aws stepfunctions send-task-failure --task-token "$TOKEN" --error Rejected --cause "<理由>"
```

`reference` は任意で、256 文字以下の文字列です。台帳（`approvalReference`）、`manifests/<runId>-approval.json`、`ApprovalSigning=true` のときは署名の記録に入ります。署名の記録に入った `reference` は、台帳の値を書き換えると検証に失敗します。文字列以外か 256 文字を超える値は `INVALID_REFERENCE` で、何も承認しません。

承認の後、`approval` 関数が `approver` を起動時の `requestedBy` と比べます（`RequireSeparateApprover=true`、既定）。同じ主体なら、何も `APPROVED` にせず、`APPROVAL_REFUSED` で終えます。ロールの ARN と、そのロールのセッションの ARN は、同じ主体として扱います。違えば、一覧の各ファイルを台帳で `APPROVED` にし、`approvedBy`、`approvedAt`、実行の ARN を記録します。`delete` 関数が取り除くのは、この記録のあるファイルだけです。関数を直接呼び出しても、承認の記録のないファイルは取り除かれません。

`approver` と `requestedBy` は、どちらも呼び出す側の申告です。起動者と承認者の比較は、申告された 2 つの値の比較で、別の主体が承認したことを強制する仕組みではなく、強制しているとは主張しません。台帳の `deletedBy` は、台帳の `approvedBy` から取ります。実際に起動した主体と承認した主体を示すのは、CloudTrail の `StartExecution` と `SendTaskSuccess` のイベントの `userIdentity` です。職務の分離を主体の単位で保証するには、起動と承認の IAM ロールを分けます。事後の統制は、CloudTrail の突き合わせで行います（「CloudTrail との突き合わせ」）。

### 承認の有効範囲とトークンの扱い

`delete` 関数が取り除くのは、次の 3 つを満たす項目だけです。台帳が `APPROVED` であること。`approvalExecutionArn` が、呼び出した実行の ARN（`claim`）と同じであること。`approvedAt` が `ApprovalValidityHours`（既定 24 時間）以内であること。承認の後に実行を止めると、`APPROVED` の項目が残ります。その項目の `approvalExecutionArn` は、別の実行の `claim` と一致しないので、`delete` 関数を直接呼んでも `NOT_APPROVED` になります。期間を過ぎた承認も同じです。残った項目は、`reconcile` が `VERIFIED` に戻します。`claim` に、停止した実行自身の ARN（台帳に載っています）を渡しても、その実行が `RUNNING` でなければ拒否します。実行の状態を読めないときも拒否します。

タスクトークンは、次の場面で削除します。承認が成立したとき、起動者と同じ主体の承認を拒否したとき（どちらも `approval` 関数）。承認が拒否された、時間切れになった、実行が失敗した後（アーカイブは `summarize` 関数、取り込みは `ingest` 関数）。実行がそこまで進まずに残ったトークンは、`watchdog` 関数が、承認のタイムアウトに 1 時間を足した時間を過ぎたものを削除します。トークンの Parameter Store のパラメーターは、スタックのカスタマー管理 KMS キー（出力 `ApprovalTokenKeyArn`）で暗号化されています。

トークンは、Parameter Store のほかに、Step Functions の実行の入力（`RequestApproval` が Lambda 関数へ渡すペイロード）にも含まれます。実行の履歴（`GetExecutionHistory`）にトークンが残るかは、確認していません。残る場合、`states:GetExecutionHistory` を許された主体は、Parameter Store と KMS の権限なしで、トークンを読めます。`states:SendTaskSuccess` と `states:SendTaskFailure` は、IAM でリソースを指定できず（[Step Functions の認可リファレンス](https://docs.aws.amazon.com/service-authorization/latest/reference/list_awsstepfunctions.html)、2026-11-26 確認）、このステートマシンの実行だけに絞れません。トークンを持つ者が、その実行を承認できます。したがって、承認する主体でないロールには、`states:SendTaskSuccess`、`states:SendTaskFailure` に加えて、`states:GetExecutionHistory` も許可しないでください。

### 承認者のロールと起動者のロールの例

作る順番があります。監査用のロールは、デプロイの前に作ります。`AuditPrincipalArn` にその ARN を渡し、キーポリシーがそれを名指しするためです。承認者のロールの `kms:Decrypt` の文は、デプロイの後に作ります。`Resource` の `ApprovalTokenKeyArn` が、デプロイ後のスタックの出力にあるためです。最初の版の文は、`Resource` を `key/*`（アカウントの KMS キー全体）にして、`kms:ViaService` の条件で絞れます。出力が手に入ったら、`ApprovalTokenKeyArn` に置き換えます。2026-12-08 の確認では、承認者と起動者のロールを別に作り、同じアカウントの別のセッションで引き受けて通しました。

承認者のロールの IAM ポリシーの例です。`StartExecution` は、このロールに付けないでください。

```json
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Sid": "ReadApprovalToken",
      "Effect": "Allow",
      "Action": "ssm:GetParameter",
      "Resource": "arn:aws:ssm:<region>:<account>:parameter/<stack>/approvals/*"
    },
    {
      "Sid": "DecryptApprovalToken",
      "Effect": "Allow",
      "Action": "kms:Decrypt",
      "Resource": "<ApprovalTokenKeyArn>",
      "Condition": {"StringEquals": {"kms:ViaService": "ssm.<region>.amazonaws.com"}}
    },
    {
      "Sid": "ReportApproval",
      "Effect": "Allow",
      "Action": ["states:SendTaskSuccess", "states:SendTaskFailure"],
      "Resource": "*"
    }
  ]
}
```

起動者のロールの例です。承認と、トークンを読む操作を、明示的に拒否します。

```json
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Sid": "StartArchiveRuns",
      "Effect": "Allow",
      "Action": "states:StartExecution",
      "Resource": ["<ArchiveStateMachineArn>", "<RestoreStateMachineArn>"]
    },
    {
      "Sid": "NeverApproveOrReadTheToken",
      "Effect": "Deny",
      "Action": ["states:SendTaskSuccess", "states:SendTaskFailure", "states:GetExecutionHistory"],
      "Resource": "*"
    },
    {
      "Sid": "NeverReadApprovalTokens",
      "Effect": "Deny",
      "Action": "ssm:GetParameter",
      "Resource": "arn:aws:ssm:<region>:<account>:parameter/<stack>/approvals/*"
    }
  ]
}
```

承認者のロールと起動者のロールを、同じ人に同時に割り当てないでください。同じ人が両方のロールを使える組織では、この分離は、組織の運用（申請と承認の分離）でしか守れません。

## 承認の記録の改ざん検知

台帳とマニフェストは、テーブルやバケットに書き込める主体なら書き換えられるデータです。誰が承認したか、ファイルのチェックサムが何かを書き換えられると、`delete` 関数はその書き換えに従います。`ApprovalSigning=true`（既定）では、受理した承認ごとに AWS KMS の非対称キーで署名し、直前の署名に連鎖させ、`delete` 関数が取り除く前にその署名を検証します。設計は公開されている 2 つの仕組みを延長したものです。[CloudTrail のログファイル整合性検証](https://docs.aws.amazon.com/awscloudtrail/latest/userguide/cloudtrail-log-file-validation-intro.html)は、毎時のダイジェストファイルに署名し、その署名が直前のダイジェストの署名を含みます（[独自の検証](https://docs.aws.amazon.com/awscloudtrail/latest/userguide/cloudtrail-log-file-custom-validation.html)）。[AWS KMS の非対称署名](https://aws.amazon.com/blogs/security/digital-signing-asymmetric-keys-aws-kms/)は、署名できる主体をキーポリシーが決め、[Verify](https://docs.aws.amazon.com/kms/latest/APIReference/API_Verify.html) の呼び出しは CloudTrail に記録されます。変更を検知するもので、防ぐものではありません。このコードは S3 Object Lock などの保持の設定を使いません。

### 署名の内容、署名する主体、検証する主体

`approval` 関数は、承認を受理すると（承認者の確認の後、どの項目も `APPROVED` にする前に）、正規化した JSON のペイロード（キーを昇順、空白なし、UTF-8、浮動小数点なし）を作り、その SHA-256 をスタックのキー（`ECC_NIST_P256`、`ECDSA_SHA_256`）で署名します。ペイロードは `version`、`runId`、`executionArn`、`approver`、`requestedBy`、`approvedAt`（台帳に書く値と同じもの）、`manifestKey`、`manifestSha256`（保存されたマニフェストのバイト列の SHA-256）、`items`（キー順に並べた、台帳にあるとおりの key、size、ETag、sha256、crc64nvme）、`prevSignature` です。記録 `manifests/<runId>-approval-signed.json` には、ペイロード、`payloadSha256`、base64 の `signature`、`keyId`、`signingAlgorithm` が入ります。承認した台帳の各項目には `approvalSigKey` と `approvalPayloadSha256` が付きます。

`prevSignature` は連鎖の先頭、つまり台帳の項目 `#CHAIN`/`head` の署名です。先頭は、直前の署名を条件にした条件付き更新で動かすので、同時の 2 つの承認が同じ直前の署名を指すことは起きません。負けた側は新しい先頭を読んで署名し直し、最大 10 回で、尽きると承認が失敗して何も `APPROVED` になりません。同じ承認の再試行（Step Functions がタスクを再試行します）は、同じ実行と同じ承認者の記録だけを、最初の試行が書いたものとして再利用します。同じ `runId` を `resume` した実行の承認は、前の記録を書き換えず、次の回の記録 `manifests/<runId>/resume-<n>-approval-signed.json`（`n` は 2 から。上限は「中断した削除の回復」）として、同じ連鎖に追記されます。その回のマニフェストも、最初の回の `manifests/<runId>.json` を上書きせず、`manifests/<runId>/resume-<n>.json`（項目の一覧は同じ場所の `resume-<n>-items.json`）に書かれ、記録の `manifestKey` がそれを指します。`runId` に `/` は使えないので、ほかの実行がこのキーに書くことはありません。

| 操作 | 主体 | 強制の仕組み |
|---|---|---|
| `kms:Sign` | `approval` 関数のロールだけ | キーポリシー。アカウントのルートの文は、`kms:Sign` と `kms:CreateGrant` を含みません。ただし、`kms:PutKeyPolicy` を許された主体は、キーポリシーを書き換えて署名を許可できます（この表の「キーの管理」の行） |
| `kms:Verify`、`kms:GetPublicKey` | `delete` 関数のロール、取り込みをデプロイしたときの `ingest` 関数のロール（`kms:Sign` は付かない）、設定した場合は `AuditPrincipalArn` | キーポリシーと、ロールの IAM ポリシーの同じ権限 |
| キーの管理 | アカウントのルート（キーポリシーの変更 `kms:PutKeyPolicy`、削除の予約 `kms:ScheduleKeyDeletion` を含む） | CloudTrail が `PutKeyPolicy` と `ScheduleKeyDeletion` を記録します |

`delete` 関数は、`DeleteObject` の前（claim と有効期間の確認の後）に、項目が指す記録を読み、`payload` からダイジェストを再計算し、スタックのキー ID で `kms:Verify` を呼び（ファイル内の `keyId` は書き換えられるので使いません）、台帳の項目と署名された項目を突き合わせます。見るのは `approvedBy`、`approvedAt`、実行の ARN、`requestedBy`、size、ETag、チェックサムです。記録がない、`kms:Verify` が失敗する（または届かない）、どれかが違う、のいずれでも、`NOT_APPROVED`（status は `approval signature invalid`）を返し、何も取り除きません。`ApprovalSigning=false` ではキーを作らず、`delete` 関数と `ingest` 関数は、署名の検証をしません。

費用: 非対称の KMS キー 1 つ、承認 1 回につき `Sign` 1 回、`delete` 関数が取り除くよう求められたファイル 1 つにつき `Verify` 1 回です（検証済みの記録は 1 回の呼び出しの中でキャッシュし、1 回の呼び出しは 1 ファイルを扱います）。単価はここに書きません。リージョンと日付を確かめて、[AWS KMS の料金](https://aws.amazon.com/kms/pricing/)から取ってください。AWS 上で確かめた内容は、「測定の記録」の「承認の署名の確認結果」にあります。

### 署名キーの保存

署名キーは、スタックを削除しても残ります（`DeletionPolicy: Retain`、`UpdateReplacePolicy: Retain`）。キーが消えると、残ったアーカイブ用バケットの署名記録を `kms:Verify` で検証できなくなるためです。次の 5 点を知っておいてください。

- キーの月額が残ります。AWS KMS の料金は、1 つのキーにつき月 1 米ドル（時間割。非対称キーも同額）です。署名と検証のリクエストは別に課金されます（[AWS KMS の料金](https://aws.amazon.com/kms/pricing/)、2026-12-08 確認。単価は変わるので、リージョンと日付を確かめてください）。削除が予約されたキーは課金されません（同じページ）
- 別名（`alias/<stack>-approval-signing`）は、スタックと一緒に消えます。スタックを削除する前に、出力 `ApprovalSigningKeyArn` のキー ID を控えてください。削除した後は、`aws kms list-keys` の一覧から、説明が `Signs the <stack> approval records` のキーを探します
- `ApprovalSigning` を `false` にする更新でも、キーは残ります。AWS の記載では、`Retain` は、スタックの更新でリソースがスタックから外れる場合にも適用されます（[DeletionPolicy attribute](https://docs.aws.amazon.com/AWSCloudFormation/latest/UserGuide/aws-attribute-deletionpolicy.html)、2026-12-08 確認）。実機では、`true` → `false` の更新で別名が消えてキーは残り、`false` → `true` の更新で新しいキーが作られました（2026-12-08、1 回。スタックのイベントで確認）
- `ApprovalSigning` を `true` → `false` → `true` と切り替えると、切り替え前に承認した取り込みは、すべて拒否されます。`delete` 関数と `ingest` 関数は、署名記録の `keyId` ではなく、関数の環境変数のキー（スタックの今のキー）で `kms:Verify` を呼ぶためです（実装を読んで確認）。実機では、切り替え前に承認した取り込み 2 回の全 10 ファイルが、`NOT_APPROVED`、理由 `APPROVAL_SIGNATURE_INVALID`（`kms:Verify failed: KMSInvalidSignatureException`）で拒否されました（2026-12-08）。アーカイブの `delete` の拒否は、同じ検証のコードを読んで導いたもので、実機では観測していません。切り替えは、承認待ちの実行がない状態で行います。切り替えた後は、承認済みで未実行の取り込みと削除を、承認からやり直します（アーカイブは `reconcile` と `resume`、取り込みは新しい `runId`）。切り替え前の記録を古いキーで検証できるかは、確かめていません
- 不要になったら、承認の記録の保存期間が終わってから、`aws kms schedule-key-deletion --key-id <キー ID>` で削除を予約します

デプロイの直後に、公開鍵を取り、アーカイブ用バケットとは別の保管場所（監査用のアカウントなど）に置いてください。公開鍵があれば、キーが消えた後も、`tools/verify_approval_chain.py --offline-public-key` で検証できます。

```bash
aws kms get-public-key --key-id alias/<stack>-approval-signing --query PublicKey --output text > approval-key.b64
```

### 監査ツールの実行

`tools/verify_approval_chain.py` は、`*-approval-signed.json` と、`resume` の回のキー（`<runId>/resume-<n>-approval-signed.json`）をすべて列挙し、連鎖の順（各記録が直前の署名を `prevSignature` に持つ順。先頭は `prevSignature` が空の記録）にたどります。`approvedAt` の順には並べません。同時の承認は、`approvedAt` を先に取ってから連鎖の先頭を条件付きで更新するので、数ミリ秒差の 2 つの承認は、時刻と逆の順に連なることがあるためです。たどれなかった記録（分岐、欠け、書き換えられた `prevSignature`）は、時刻の順で最後に足し、`prevSignature` の `BREAK` を報告します。記録ごとに次を確かめます。

- 署名が検証できること
- `prevSignature` が直前の記録の署名と等しいこと
- 最後の署名が台帳の連鎖の先頭と等しいこと
- 記録の `manifestKey` が指すマニフェストから `manifestSha256` を再計算した値が、記録と等しいこと。最初の回は `manifests/<runId>.json`、`resume` の回は `manifests/<runId>/resume-<n>.json` です。回ごとに自分のマニフェストと照合するので、`resume` で前の回の `BREAK` は出ません
- 記録が列挙するファイルについて、台帳の項目の大きさ、ETag、チェックサムが、署名したときの値と等しいこと。台帳の項目が消えている、大きさか ETag がない、値が違う、のどれも `BREAK` です。後の回で承認し直した項目は、後の回の記録と比べます。どの記録にも属さない項目も `BREAK` です。`approvedBy`、`approvedAt`、実行の ARN、`requestedBy`、`reference` は、この監査ツールは比べません（`delete` 関数は比べます）

記録ごとに `OK` か `BREAK` の 1 行を出し、1 つでも壊れていれば終了コード 1 で終わります。アーカイブ用バケットの `s3:GetObject` と `s3:ListBucket`、台帳の `dynamodb:GetItem`（記録が列挙するファイル 1 つにつき 1 回。1,000 ファイルなら 1,000 回）、`kms:Verify`（`--offline-public-key` を付けると不要）が要ります。

出力の読み方です（出力の文言は `tools/verify_approval_chain.py` のものです）。

| 出力 | 意味 | 見るもの |
|---|---|---|
| `OK    <runId> <承認時刻> approver=... files=<件数>`（記録ごと）と、最後の `OK    chain head matches the last record (<N> records)` | 全記録の署名、連鎖、マニフェスト、台帳の値が一致し、最後の署名が連鎖の先頭と等しい | なし |
| `BREAK <runId> ...: manifest differs from manifestSha256` | 記録が指すマニフェストが、承認のときと違う | そのマニフェストの書き換えか差し替え。ただし、マニフェストを回ごとに分ける変更を入れる前に `resume` した実行では、最初の回の記録が上書き後のマニフェストを指して、この `BREAK` になります。その記録は、上書きされた最初の回のマニフェストを復元できないため、直せません |
| `BREAK <runId> ...: prevSignature is not the signature of the record before it` | 連鎖の順で、直前の記録の署名を指していない | 記録の欠け、差し替え、分岐。連鎖の順にたどる版では、数ミリ秒差の並列の承認だけでは出ません |
| 台帳の値の `BREAK`（項目がない、大きさか ETag の欠け、値の違い、どの記録にも属さない項目） | 承認の後に、台帳の項目が書き換えられた | 台帳の項目と、署名した記録 |

```bash
python3 tools/verify_approval_chain.py \
  --bucket <ArchiveBucketName> --table <LedgerTableName> --key-id alias/<stack>-approval-signing
# without a kms:Verify call, from the public key:
aws kms get-public-key --key-id alias/<stack>-approval-signing --query PublicKey --output text > approval-key.b64
python3 tools/verify_approval_chain.py \
  --bucket <ArchiveBucketName> --table <LedgerTableName> --offline-public-key approval-key.b64
```

### CloudTrail との突き合わせ

署名が守るのは台帳とマニフェストで、人ではありません。次の突き合わせで、記録と CloudTrail が見たものを結びます。
1. `SendTaskSuccess` の管理イベントと、Access Point の S3 データイベントを記録する証跡を使い、ログファイルの整合性検証を有効にします。
2. `aws cloudtrail validate-logs --trail-arn <trail> --start-time <t>` を定期的に実行します。
3. 台帳の `approvedBy` を、同じ実行の `SendTaskSuccess` イベントの `userIdentity` と比べます。
4. 次の 2 組を、それぞれ比べます。台帳で `DELETED` の項目数と、`delete` 関数のロールによる `DeleteObject` のイベント数。署名済みの記録の数と、`approval` 関数のロールによる `kms:Sign` のイベント数

### 署名の確認が失敗したとき

`kms:Verify`、署名記録の読み取り、`states:DescribeExecution` が一時的に失敗したとき（スロットリング、5xx）は、削除を試みず、再試行します（10 秒から倍々、最大 5 回）。再試行が尽きたファイルは `APPROVED` のまま残り、`FilesStuckDeletingAlarm` が鳴ります。署名が合わないとき（記録がない、書き換えられている）の `NOT_APPROVED`（status は `approval signature invalid`）とは区別されます。後者は、項目に `approvalCheck=INVALID` の印がつき、結果ファイルの `approvalSignatureInvalid` とメトリクス `ApprovalSignatureInvalid` に数えられ、`ApprovalSignatureInvalidAlarm` が鳴ります。このアラームが鳴ったときは、`resume` の前に `tools/verify_approval_chain.py` を実行します。取り込みの項目には `approvalCheck=INVALID` の印は付きません（印を付けるのは `delete` だけです）。取り込みで署名が合わなかった項目は、`ApprovalSignatureInvalidAlarm` を鳴らしません（実装から導いた記述で、アラームが鳴らないことは実機で観測していません）。取り込みの失敗は、結果の `notCopied` と `IngestNotCopiedAlarm` で見ます。`ApprovalSigning` を切り替えた後は、切り替え前に承認した項目が、すべてこの形で拒否されます（[署名キーの保存](#署名キーの保存)）。台帳の項目は `INGEST_APPROVED` のままで、理由は付かないので、原因は実行の出力と `ingest` 関数のログ（`kms:Verify failed`）で読みます。

### 検知できないこと

- `approval` 関数のロールとして動ける主体は、`kms:Sign` を呼んで、新しい有効な記録に署名できます。
- アカウントごと消されると、記録、台帳、キーが一緒に消えます。
- 変更が見つかるのは、そのファイルの次の `delete` 呼び出しか次の監査のときで、変更の時点ではありません。
- `approver` と `requestedBy` は呼び出す側が申告した値です。署名はその値を固定しますが、正しいことは証明しません。
- 台帳の連鎖の先頭の項目が消されると、次の承認は受理され、そのファイルは取り除かれます。`delete` 関数は連鎖が続いているかを確かめないためです。その記録の `prevSignature` は空で、`BREAK` を報告するのは監査ツールだけです
- 承認の署名は、コピーの存在を固定しません。コピーの存在と整合性チェックは、削除の直前の確認（「処理の流れ」の段階 8）が見ます
- `EnableArchiveVersioning=false`（既定）では、上書きまたは削除された署名の記録を、アーカイブ用バケットから戻せません。署名の検知の後に記録を回復する必要があるなら、バージョニングを有効にします

## 運用と本番投入

### デプロイの後に付ける Access Point のポリシー

このスタックは Access Point を作らず（既存のものをパラメーターで受け取る）、そのポリシーも管理しません。ポリシーは、デプロイの後に付けます。スクリプトは、スタックの出力のロール ARN から、`s3:DeleteObject` を `delete` 関数のロールだけに、`s3:PutObject` を戻しのロールだけに許可するポリシーを作ります。取り込みをデプロイしたときは、出力にある取り込みの 2 つのロールも入ります（関数は読み取りと一覧、ステートマシンは書き込み）。

同じアカウントでは、ポリシーなしでも、スタックの IAM ロールだけで通ることを確認しました（「実機の通しで確かめた挙動」）。したがって、このポリシーは、動かすための必須ではなく、権限を絞る追加の制限です。ただし、Allow だけのポリシーは、ポリシーに名前の出ない他の主体の（IAM 側で許可された）操作を拒否しません。同じアカウントの別のロール（`s3:*` を持つものなど）が、Access Point 経由で `DeleteObject` できるかどうかは、測っていません。本番では、Access Point を使える主体を、IAM のポリシー、サービスコントロールポリシー、Access Point のポリシーで限ってください。

```bash
aws cloudformation describe-stacks --stack-name <stack> --query 'Stacks[0].Outputs' > outputs.json
python3 tools/render_access_point_policy.py --outputs outputs.json \
  --access-point-arn arn:aws:s3:<region>:<account>:accesspoint/<name> > ap-policy.json
aws s3control put-access-point-policy --account-id <account> --name <name> --policy file://ap-policy.json
```

Access Point に既にポリシーがあるときは、上書きになります。既存の文と合わせてから付けてください。取り込みを使い始めたとき（`IngestSourceBucketName` を設定したとき）は、取り込みのロールが入るように、ポリシーを作り直して付けます。

### Fargate のイメージ

5 GiB を超えるファイルを扱うときだけ、Fargate のイメージを作ります。リポジトリのルートで作り、自分の ECR リポジトリへ push して、`FargateImageUri` に指定します。このコードのディレクトリ（手順 1 の `cd` の先）にいるときは、ルートへ戻ってから実行してください。

```bash
cd <リポジトリのルート>
docker build --platform linux/arm64 \
  -f solutions/data-lifecycle/archive-verify-delete/fargate/Dockerfile -t <ecr-repo>:<tag> .
aws ecr describe-images --repository-name <リポジトリ> --image-ids imageTag=<tag> \
  --query 'imageDetails[0].imageDigest' --output text   # push の後に、ダイジェストを取る
```

このイメージのタスクは、5 GiB を超えるファイルのチェックサムを台帳に書き、書いた値が削除の根拠になります。次の点を守ってください。

- `FargateImageUri` は `<リポジトリの URI>@sha256:<ダイジェスト>` の形を勧めます。タグは別のイメージを指すように付け替えられます。タグで指定するときは、ECR のリポジトリのタグを変更不可（イミュータブル）にします。テンプレートは、タグか digest のある参照だけを受け付けます
- Dockerfile のベースイメージはダイジェストで固定し、Python の依存は推移的なものまで版とハッシュで固定してあります（`pip install --require-hashes --no-deps`）。更新の手順は、`fargate/Dockerfile` と `fargate/requirements.txt` の先頭のコメントにあります
- ベースイメージの更新、依存の更新、`shared/archive_verify/` の変更のときは、イメージを作り直して push し、`FargateImageUri` を更新します

### デプロイと運用の前提条件

次の表は、このコードが動くために満たされている必要がある、AWS 側の条件です。テンプレートを変えるときと、別の仕組みに移すときの確認項目にもなります。「このコードでの扱い」の列に、このコードがその条件をどう満たしているかを書きました。

| # | 条件 | 満たさないときの症状 | このコードでの扱い |
|---|---|---|---|
| 1 | `selection=ATIME` では、アーカイブのステートマシンのロールが ONTAP REST 関数を呼べる | 選択の段階で失敗する | ロールに `lambda:InvokeFunction` を付ける |
| 2 | ONTAP REST 関数が、FSx for ONTAP の管理エンドポイントの証明書を扱える。この証明書は公的な CA の署名ではない | 常に TLS を検証すると `CERTIFICATE_VERIFY_FAILED` で失敗する | パラメーター `OntapVerifySsl`（既定 `false`）。`false` の間、ONTAP の認証情報は相手を認証しない接続で送られる（経路は VPC 内） |
| 3 | 復元要求の二重投入を、進行中の復元として扱う。二重投入は HTTP 409 `RestoreAlreadyInProgress` で、Step Functions の SDK 統合は `S3.S3Exception` で返す | `S3.RestoreAlreadyInProgressException` を指定した `Catch` には一致せず、ファイルの失敗になる | `S3.S3Exception` を受けて完了待ちへ回す |
| 4 | ステートマシンのロールが、ログの配信先を設定できる | デプロイが `The state machine IAM Role is not authorized to access the Log Destination` で失敗する | ロールに `logs:CreateLogDelivery` などを付ける |
| 5 | `delete` と `restore` の関数が `s3:ListBucket` を持つ。持たない主体には、存在しないキーへの `HeadObject` が 404 ではなく 403 で返る | 消えた後の再試行と `reconcile` が 403 で失敗する | IAM と Access Point のポリシーの両方で `s3:ListBucket` を許可する |
| 6 | CloudWatch アラームが、KMS で暗号化したトピックへ発行できる。キーのポリシーとトピックのポリシーの両方に `cloudwatch.amazonaws.com` の許可が要る | アラームの通知が `CloudWatch Alarms is not authorized to perform: SNS:Publish` で失敗する | キーとトピックの両方のポリシーに文を置く |
| 7 | ステートマシンのロールが、`ecs:runTask.sync` の状態に要る `events:PutRule` などを持つ。Fargate を使わない（`FargateImageUri` が空）ときも、定義にこの状態があるので作成時に検査される | デプロイが `is not authorized to create managed-rule` で失敗する | 許可を `UseFargate` の条件の外に置く |
| 8 | Active Directory に参加した SVM の Access Point では、データ操作のために AD のドメインコントローラーへ届く | ドメインコントローラーに届かないと、約 3〜5 分後から Access Point への `ListObjectsV2`、`GetObject`、`PutObject` が `AccessDenied` ではなく `InvalidBucketState`（"The request is not valid for the current state of the bucket"）で失敗し、`HeadBucket` は成功と `409 Conflict` を交互に返す（ONTAP 9.19.1P4D1、2 回観測）。規則を戻すと 5 分以内に回復した。別のファイルシステム（ONTAP 9.19.1P4D3、2026-12-09、1 回）では、失敗の始まりが規則の削除の 65 秒後で、規則を戻した後も `CopyObject` と `PutObject` の失敗が約 18 分まで間欠的に続いた | このコードに専用の処理はない。ドメインコントローラーへの経路（セキュリティグループ）を保つ。`HeadBucket` の成功は到達性の証拠にならない |

### 本番投入前の確認項目

次の表は、`dryRun=false` を本番のボリュームに使う前に、順に確認する項目です。パラメーター名、コマンドの `<stack>`、`<runId>` などは、自分の環境の値に置き換えてください。「未測定」と書いた期待値は、このコードで測っていない値です。確かめてから進めてください。「対象」の列は、その行が、アーカイブ、取り込み、共通（両方）のどれに要るかを示します。取り込みだけを使うときは「アーカイブ」の行を、アーカイブだけを使うときは「取り込み」の行を、読み飛ばせます。

#### 接続と権限

| 項目 | 対象 | 確かめ方 | 期待する結果 | 失敗時の対処 |
|---|---|---|---|---|
| Access Point の `NetworkOrigin` と状態 | 共通 | `aws fsx describe-s3-access-point-attachments --query 'S3AccessPointAttachments[].{Name:Name,Lifecycle:Lifecycle,Vpc:S3AccessPoint.VpcConfiguration.VpcId}'` | 対象の Access Point の `Lifecycle` が `AVAILABLE`、`Vpc` が `null`（インターネット起点）。VPC 起点では、VPC の外から呼ぶ Lambda 関数と Step Functions が届かない（AWS の記載から。このコードでの実行は未測定。理由: 範囲外） | `NetworkOrigin` は作成後に変えられない。インターネット起点の Access Point を作り、`AccessPointAlias` と `AccessPointArn` を差し替える |
| Access Point のファイルシステムユーザー | 共通 | `aws fsx describe-s3-access-point-attachments --query 'S3AccessPointAttachments[].{Name:Name,Identity:OntapConfiguration.FileSystemIdentity}'`。`Identity` の `Type`（`UNIX` か `WINDOWS`）と、`UnixUser` か `WindowsUser` の `Name` を読む | UNIX root、root 以外のユーザー、Windows ユーザーのどれを使うかを、[Access Point のファイルシステムユーザー](#access-point-のファイルシステムユーザー)で決めてある。root 以外では、取り除けないファイルが `DELETING` のまま残る（実測は 「測定の記録」の `pcuser`） | ユーザーは作成後に変えられない。Access Point を作り直す |
| Access Point のポリシーが他の主体を止めるか | 共通 | ポリシーを付けた後、このスタック以外の同じアカウントのロール（`s3:*` を持つもの）で、テスト用の 1 ファイルに `aws s3api delete-object --bucket <AccessPointAlias> --key <テスト用のキー>` を実行する（本番のファイルでは行わない） | `AccessDenied`（未測定。理由: 時間。「測定の記録」は「ポリシーなしで通る」まで） | 成功した場合、Allow だけのポリシーは他の主体を止めていない。`Deny`（`ArnNotEquals` の `aws:PrincipalArn`）の文を足し、スタックのロールで通ることと、別のロールで `AccessDenied` になることを再確認する |
| 承認者のロールと起動者のロールが IAM で分かれている | 共通 | `aws iam simulate-principal-policy --policy-source-arn <起動者のロール> --action-names states:SendTaskSuccess ssm:GetParameter --resource-arns '*'`、同じ形で承認者のロールに `states:StartExecution` | 起動者のロールは `states:SendTaskSuccess` が許可されない。承認者のロールは `states:StartExecution` が許可されない | 権限を分ける。分けられない場合は、`approver` と `requestedBy` が申告の値であることを承認者に伝え、事後に CloudTrail の `userIdentity` で突き合わせる |
| ONTAP の認証情報の権限 | アーカイブ | シークレットのユーザーが、管理者ではなく、対象ボリュームのファイルを読み取り専用で許す REST ロール（`security login rest-role create -role <ロール> -api "/api/storage/volumes/<volume-uuid>/files" -access readonly -vserver <svm>`）のユーザーであること | `maxFiles` を 1 にした `selection=ATIME` の dry run が通る（このロールでの動作は未測定。理由: 時間） | 通らない場合は、拒否された API を `ontap_rest` のログで読み、ロールに足す範囲を最小で決める。管理者のユーザーを使う判断なら、理由と範囲を承認者に示す |
| ONTAP 管理エンドポイントの証明書の検証 | アーカイブ | `OntapVerifySsl` の値を読む。`false` のとき、`OntapRestSecurityGroup` の送信先を確認する | `false` の間、送信は ONTAP 管理エンドポイントの 443 と、AWS サービスへの経路だけ。証明書を検証する構成（`true`）は、現状のデプロイでは使えない（関数は環境変数 `ONTAP_CA_CERT_PATH` の証明書を読むが、テンプレートには証明書を渡す設定がない。未測定。理由: 技術的に未着手） | 送信を絞る。検証が必要なときは、証明書を関数へ渡す変更を入れて、FSx for ONTAP の証明書で通るかを先に確かめる |
| ONTAP 管理エンドポイントへの受信の許可 | アーカイブ | `aws cloudformation describe-stack-resources --stack-name <stack> --logical-resource-id OntapRestSecurityGroup --query 'StackResources[0].PhysicalResourceId'` で ID を取り、FSx for ONTAP のネットワークインターフェイスのセキュリティグループの受信規則に、この ID からの 443 があることを確かめる | 受信規則がある。`selection=ATIME` の dry run（`maxFiles` を 1）が通る | 規則を足す。タイムアウトで失敗する間は、再実行を続けない（ONTAP 側の認証の失敗の回数を増やさない） |
| ネットワーク経路 | アーカイブ（Fargate は両方） | [ネットワークの前提](#ネットワークの前提)のとおりに、`ontap_rest` と Fargate が届く先を確認する。公開サブネットに `ontap_rest` を置いていないこと | `maxFiles` を 1 にした `selection=ATIME` の dry run と、5 GiB を超えるファイルを 1 つ含む dry run が通る | 経路を足す（NAT、または VPC エンドポイント）。公開サブネットの Lambda は外へ出られない |
| アーカイブ用バケットのバージョニング | 共通 | `aws s3api get-bucket-versioning --bucket <ArchiveBucketName>` | `EnableArchiveVersioning=true` なら `Enabled`、`false`（既定）なら `Suspended`（2026-12-08、`false` で 1 回）。`Suspended` のバケットでは、`DeleteObject` が前の版を残さない `null` の削除マーカーを付ける | 署名の記録やコピーを上書きと削除から戻せるようにしたいときは、`EnableArchiveVersioning=true` にして更新する |
| 取り込み先の親ディレクトリの ACL（NTFS スタイル） | 取り込み | Windows から `icacls \\<SVM の DNS 名>\<共有名>\<親>`、または ONTAP REST の `/api/protocols/file-security/permissions/<SVM の UUID>/<URL エンコードしたパス>` を読む | Access Point のユーザー（またはそのグループ）に、変更の権限の ACE が継承つき（`(OI)(CI)`）である。取り込んだファイルの所有者は Access Point のユーザーで、ACL は親からの継承になる（ONTAP 9.19.1P4D3、2026-12-09、ワークグループと AD 参加、各 3 回以上） | 取り込みが `AccessDenied` で何も作られないときは、Access Point のユーザーを親の ACL に足す。ワークグループで `icacls /grant` が翻訳のエラーで失敗するときは、SID を直接渡して DACL を書く（[取り込んだファイルへの権限と監査の適用](#取り込んだファイルへの権限と監査の適用)） |
| ONTAP の監査（NTFS スタイル） | 取り込み | `curl -sk --user fsxadmin "https://<管理エンドポイント>/api/protocols/audit?svm.name=<SVM 名>&fields=*"` と、親の SACL を ONTAP REST で読む | `enabled` が `true`、`events.file_operations` が `true`、`log_path` が接合パスにあるログ用ボリューム。SACL のある親の下で、`CopyObject` が 4656（Create Object）、`Source=HTTP`、SID だけで記録される。SACL のない親の下は 0 件（ONTAP 9.19.1P4D3、2026-12-09、各 3 回以上） | 記録がないときは、親の SACL、監査の `enabled`、ログを閉じたかを確かめる。ログ用のボリュームは別に作る（[取り込んだファイルへの権限と監査の適用](#取り込んだファイルへの権限と監査の適用)） |
| LDAP の UNIX ユーザー（UNIX スタイル。ns-switch とキャッシュ） | 取り込み | `curl -sk --user fsxadmin "https://<管理エンドポイント>/api/name-services/ldap?svm.name=<SVM 名>&fields=*"`、`curl -sk --user fsxadmin "https://<管理エンドポイント>/api/svm/svms/<SVM の UUID>?fields=nsswitch"`、`aws fsx describe-s3-access-point-attachments --query 'S3AccessPointAttachments[].[Name,Lifecycle,LifecycleTransitionReason.Message]'` | LDAP の構成の `schema` が `RFC-2307`、`servers` と `base_dn` が自分の LDAP、ns-switch の `passwd` と `group` の両方に `ldap` がある。名前を指定した Access Point が `AVAILABLE`。取り込んだファイルの所有者が LDAP の `uidNumber` と `gidNumber`（ONTAP 9.19.1P4D3、2026-12-09、3 回以上）。LDAP を止めても、解決済みのユーザーのデータ操作は 32 分 25 秒続いた（96/96）が、`uidNumber` の変更は反映されなかった | `FAILED` は、名前、LDAP の構成、ns-switch の順に読む（[LDAP の Access Point が FAILED になるときの見方](#ldap-の-access-point-が-failed-になるときの見方)）。`uidNumber` を変える運用があるときは、反映をファイルの所有者で確かめる。反映させる手段は測っていない |
| OIDC の ID を呼び出し側にするときの信頼ポリシー | 取り込み | `aws iam get-role --role-name <ロール名> --query Role.AssumeRolePolicyDocument`、`aws s3control get-access-point-policy --account-id <12 桁> --name <Access Point の名前>` | 信頼ポリシーの条件が `aud` と `sub` など、IAM の OIDC の既定の条件キーだけ。許可されていないユーザーのトークンでは、引き受けが `AccessDenied`（3/3）。Access Point のポリシーが、ロールを名指しで許可し、それ以外を拒否する（2026-12-09、各 3 回） | 条件にグループ（`cognito:groups` など）を書くと、`create-role` が `MalformedPolicyDocument` で拒否する（2 回）。`sub` で絞るか、アプリクライアントを分ける設計にする（後者は未測定。理由: 時間）。失敗した引き受けは、使った trail に残らなかったので、クライアント側のエラーで切り分ける |
| NFSv4 の監査 ACE（UNIX スタイル） | 取り込み | `curl -sk --user fsxadmin "https://<管理エンドポイント>/api/protocols/nfs/services/<SVM の UUID>?fields=protocol"`、`nfs4_getfacl <親のパス>`、`curl -sk --user fsxadmin "https://<管理エンドポイント>/api/protocols/audit?svm.name=<SVM 名>&fields=*"` | `v40_features.acl_enabled` と `v41_features.acl_enabled` が `true`、親に `U:fdSF:EVERYONE@` の監査 ACE、監査が `enabled`。S3 の経路は `4656`（Create Object）、`4663`（Read Object）、`Source=HTTP`、数値の uid と gid で記録される。監査 ACE のない親の下は 0 件（ONTAP 9.19.1P4D3、2026-12-09、各 3 回） | NFSv4 の ACL を有効にしてから `nfs4_setfacl` を使う（既定は `false`）。NFS の読み取りが 0 件のときは、クライアントのページキャッシュを捨ててから読む。ログを閉じてから読む（[UNIX ボリュームで NFSv4 の監査 ACE を付けて監査する手順](#unix-ボリュームで-nfsv4-の監査-ace-を付けて監査する手順)） |
| CloudTrail のデータイベント（取り込みの呼び出し元の記録） | 取り込み | `aws cloudtrail get-event-selectors --trail-name <trail の名前>` で、`AWS::S3::AccessPoint` が対象か確かめる | 配信先の S3 のログに、`CopyObject` の `userIdentity`、置き先のキー、`x-amz-copy-source` が残る。イベントからログファイルが置かれるまでの遅れは、最大 457 秒（122 件、AD 参加）、最大 301 秒（36 件、ワークグループ）。ファイルシステム側のユーザーは出ない | 既定では記録されない。取り込みの前に有効にする。遅れの間は、記録が見えなくても取り込みの失敗とは限らない |

#### 承認、削除、戻し

| 項目 | 対象 | 確かめ方 | 期待する結果 | 失敗時の対処 |
|---|---|---|---|---|
| 最初の実行の入力 | アーカイブ | 入力に `storageClass` を書く。`maxFiles` を 20 にする。`dryRun` は書かない | 台帳の `archiveKey` のオブジェクトの `aws s3api head-object --bucket <ArchiveBucketName> --key <archiveKey> --query StorageClass` が、選んだクラスと一致する | 違うクラスでコピーされた場合、そのコピーは最小保管期間の分の料金が残る。消して、新しい `runId` でやり直す |
| 通知メールの購読 | 共通 | `aws sns list-subscriptions-by-topic --topic-arn <NotificationTopicArn> --query 'Subscriptions[].SubscriptionArn'` | `PendingConfirmation` がない。dry run の承認依頼のメールが届く。メールを受信できない試しのスタックでは、`PendingConfirmation` が残り、承認は Parameter Store のトークンで通る（2026-12-08、1 回） | 購読の確認のリンクを押す。届かないときは、迷惑メールの振り分けと、宛先が共有の宛先であることを確かめる。本番では、受信できる共有の宛先にする |
| 承認待ちのアラームの設定 | 共通 | `aws cloudformation describe-stacks --stack-name <stack> --query "Stacks[0].Parameters[?starts_with(ParameterKey, 'Approval')].[ParameterKey,ParameterValue]"` | `ApprovalAlarmHours` が `ApprovalTimeoutHours` より小さい（既定は 24 と 72） | `ApprovalAlarmHours` が `ApprovalTimeoutHours` 以上だと、承認待ちが時間切れで終わるまでアラームが鳴りません。`ApprovalAlarmHours` を小さくして更新する |
| 自己承認の拒否 | 共通 | 起動者と同じ主体で承認する（`send-task-success`） | `APPROVAL_REFUSED` で、何も `DELETED` にならない | `RequireSeparateApprover` が `true` かを確認する |
| 承認待ちの間の書き換え | アーカイブ | dry run ではなく、テスト用のボリュームで、承認の前に NFS で 1 ファイルを書き換える | 承認の後、そのファイルが `CHANGED` で残る | 台帳の `etag` と `size` を確認し、`delete` 関数のログを読む |
| dry run の後の `selection=ATIME` | アーカイブ | `selection=ATIME` の dry run（`olderThanDays` を 1 以上）の後、同じ入力でもう一度 `selection=ATIME` を回す。ボリュームの設定は、`GET /api/private/cli/volume?volume=<ボリューム名>&fields=atime_update,atime_update_period`（ONTAP REST）で読む | 2 回目は 0 件になる（`atime_update=true`、`atime_update_period=0` のボリュームで、3 回中 3 回。読んだファイルの atime が現在の時刻になる）。新しい atime が ONTAP のファイル一覧に現れるまでに、読み取りの後 7 秒より後、28 秒以内の遅れがある | 同じ候補を本番で選びたいときは、`selection=MTIME` にする。dry run の後に atime を戻した直後の選択が 0 件になる場合があり、2 回の観測は説明できていない（8 秒後と 80 秒後には選ばれた） |
| 戻しの通し | アーカイブ | 小さいファイルを取り除いて、`restore` を実行する。続けて、同じキーを Access Point に別の内容で書いてから戻す対照と、アーカイブ用バケットのコピーを消してから戻す対照を、テスト用のファイルで行う | `RESTORE_VERIFIED`、`reapply.sh` と `manifests/<runId>-restore-<restoreRunId>-result.json` が書かれる。所要時間が、選んだクラスと `tier` の実測（戻しの節）に近い。同じキーがあるときは項目が `EXISTS` で、ボリュームのファイルは書いた内容のまま。コピーがないときは項目が `FAILED`（`S3.NoSuchKeyException`）で、`outcome` が `COMPLETED_WITH_ERRORS`、台帳が `DELETED` のまま `restoreOutcome=FAILED` と `restoreError` を持つ（2026-12-08、各 1 回。このときの `EXISTS` の理由は、実行の出力にだけあった） | 戻しの待ちの設定を[復元の待ちの間隔](#復元の待ちの間隔)で確認する。結果ファイルがなければ、スタックが結果ファイルを書く版か確かめる |
| 署名の検証と公開鍵の保存 | 共通 | `python3 tools/verify_approval_chain.py --bucket <ArchiveBucketName> --table <LedgerTableName> --key-id alias/<stack>-approval-signing`（`boto3` を入れた Python で実行する）、`aws kms get-public-key --key-id alias/<stack>-approval-signing --query PublicKey --output text > approval-key.b64` | すべての記録が `OK` で、最後の行が `OK    chain head matches the last record (<N> records)`。`resume` の回も、その回のマニフェストと照合されて `OK`（2026-12-08 の実機では、`resume` の前の版で最初の回が `BREAK`、数ミリ秒差の並列の承認で 3 件の `BREAK` が出て、どちらも直した。直した版は単体テストのみ）。公開鍵のファイルを、スタックの外に保存した | `BREAK` は、台帳か記録の書き換え。[障害時の対処](#障害時の対処)の「承認者または起動者の認証情報の漏えいの疑い」へ |

#### 監視と停止

| 項目 | 対象 | 確かめ方 | 期待する結果 | 失敗時の対処 |
|---|---|---|---|---|
| アラームの疎通 | 共通 | `aws cloudwatch describe-alarms --alarm-name-prefix <stack>- --query 'MetricAlarms[].[AlarmName,StateValue]' --output table`、アラーム 1 つに `aws cloudwatch set-alarm-state --alarm-name <アラーム名> --state-value ALARM --state-reason drill` | すべて `OK` か `INSUFFICIENT_DATA`。`set-alarm-state` の後、通知のメールが届く（この状態の変更は、次の評価まで）。ただし、実行が 1 回もない間は、データがない | メールが届かないときは、トピックの購読、トピックのポリシー、キーのポリシー（`cloudwatch.amazonaws.com`）を確認する |
| `watchdog` の動作 | 共通 | `aws cloudwatch get-metric-statistics --namespace FSxN-S3AP-Patterns --metric-name ApprovalPendingHours --dimensions Name=FunctionName,Value=archive-verify-delete Name=Environment,Value=<stack> Name=UseCase,Value=archive-verify-delete --start-time <3 時間前の UTC> --end-time <現在の UTC> --period 900 --statistics SampleCount` | 15 分ごとに 1 件以上のデータがある | `/aws/lambda/<stack>-watchdog` のログと、スケジュールのルールを確認する |
| 停止の演習 | アーカイブ | テスト用のボリュームで、承認の後に `aws stepfunctions stop-execution` を実行し、`aws stepfunctions list-map-runs --execution-arn <親の実行の ARN>` で子の実行の状態を読む | 親の停止で、子の実行がどうなるかを記録する（未測定。理由: 時間）。`APPROVED` の項目が残り、別の実行の `claim` では取り除かれない（「測定の記録」） | 子の実行が止まらない場合は、`aws lambda put-function-concurrency --function-name <stack>-delete --reserved-concurrent-executions 0` を併用する手順にする。解除は `aws lambda delete-function-concurrency --function-name <stack>-delete` |
| 台帳の復元の演習 | 共通 | 検証用の環境で、`aws dynamodb describe-continuous-backups --table-name <stack>-ledger --query 'ContinuousBackupsDescription.PointInTimeRecoveryDescription'` を確認し、`aws dynamodb restore-table-to-point-in-time --source-table-name <stack>-ledger --target-table-name <stack>-ledger-restore-check --use-latest-restorable-time` を実行する | `PointInTimeRecoveryStatus` が `ENABLED`。新しい名前のテーブルができる（復元は新しいテーブルになる） | 復元したテーブルから元のテーブルへ項目を書き戻す手順を、この演習で決める。確認後、検証用のテーブルは消す |

#### 容量、時間、費用

| 項目 | 対象 | 確かめ方 | 期待する結果 | 失敗時の対処 |
|---|---|---|---|---|
| Lambda の同時実行数 | 共通 | `aws lambda get-account-settings --query 'AccountLimit'` | `UnreservedConcurrentExecutions` が `MapConcurrency` の数倍ある | `Lambda.TooManyRequestsException` が続くと項目は `FAILED` になる。`MapConcurrency` を下げる、または Service Quotas で引き上げを依頼する |
| `MapConcurrency` | 共通 | [並列度の決め方](#並列度の決め方)で出発点を決め、実行中に FSx for ONTAP の `NetworkThroughputUtilization` と業務のクライアントのレイテンシを見る | 使用率の最大が 58% 以下、クライアントの p99 が実行前の 2 倍以内 | `MapConcurrency` を 1 つ下げる |
| 戻しのポーリング間隔 | 共通 | `RestoreMaxWaitHours` に対して、[復元の待ちの間隔](#復元の待ちの間隔)の表の値以上の `RestorePollMinutes` | 表の値以上。`Rules` のある版では、足りない組（1 分と 24 時間以上など）は、更新の時点で拒否される（`Rules` の評価は CloudFormation 本体では未確認。まず拒否される組 `1` と `72`、受け付ける組 `4` と `72` を、変更セットで 1 回ずつ試す）。`Rules` のない版では、更新が通り、最初の戻しが `InvalidConfiguration` で失敗する（2026-12-08、1 回）。1 回のポーリングの実イベント数を、`aws stepfunctions get-execution-history --execution-arn <子の実行の ARN> --reverse-order --max-items 1 --query 'events[0].id'` で、1 回目と 2 回目のポーリングの後に読み、差を取る | 14 より大きければ、表の最小値を計算し直す |
| 取り込みの復元の待ちと承認の有効期間 | 取り込み | 取り込みで S3 Glacier の `Standard` 以下の取り出しを使うとき、(ファイル数 ÷ `MapConcurrency`、切り上げ) × (復元の所要時間 + `RestorePollMinutes` ÷ 60) 時間が、`ApprovalValidityHours` 未満か見積もる。`MapConcurrency=1` では、ファイル数 × (復元の所要 + `RestorePollMinutes`) | 見積もりが `ApprovalValidityHours` より短い。参考（2026-12-09〜2026-12-10、各 1 回）: S3 Glacier Flexible Retrieval の `Standard` は、5 ファイルを `MapConcurrency=5` で取り込んで、復元が 3 時間 1 分〜3 時間 11 分、実行の全体が 3 時間 30 分 26 秒（`ApprovalValidityHours=1` は 5/5 が `APPROVAL_EXPIRED`、24 は 5/5 が `INGEST_VERIFIED`）。`MapConcurrency=1` の直列は 17 時間 31 分 14 秒（24 で 5/5 が `INGEST_VERIFIED`）。S3 Glacier Deep Archive は `ApprovalValidityHours=72` で、`Standard` が 8 時間 30 分 35 秒、`Bulk` が 36 時間 31 分 36 秒。これらは 1 つの環境のもので、一般則ではない | 見積もりが `ApprovalValidityHours` を超えるときは、`MapConcurrency` を上げるか、`ApprovalValidityHours` を延ばす。超えて拒否された項目は、`approvalExpired` に出る（復元の料金は払った後） |
| 規模と所要時間 | 共通 | [規模と所要時間](#規模と所要時間)で、件数から所要時間と状態遷移の費用を見積もる | 1 回の実行が、承認者が一覧を確認できる件数で、予定の時間帯に収まる | `prefix` で分け、`maxFiles` を決めて繰り返す |
| 保持期間の決定 | 共通 | 台帳、`manifests/`、dry run のコピー、ログの保持期間を、記録を管理する人と決める | 決めた期間と、期限の後の消し方が文書にある | 決まるまで、台帳と `manifests/` は消さない |

#### 変更と撤去

| 項目 | 対象 | 確かめ方 | 期待する結果 | 失敗時の対処 |
|---|---|---|---|---|
| 更新前の変更セットの確認 | 共通 | `sam deploy` の変更セットの確認（`confirm_changeset = true`）で、`aws cloudformation describe-change-set --change-set-name <名前> --stack-name <stack> --query "Changes[?ResourceChange.Replacement=='True'].ResourceChange.[LogicalResourceId,ResourceType]"` を読む | バケット、台帳テーブル、KMS キーの置き換えがない | 置き換えがあるときは、実行しない。[デプロイ後に変えないパラメーター](#デプロイ後に変えないパラメーター)を確認する |
| デプロイ後に変えないパラメーター | 共通 | [デプロイ後に変えないパラメーター](#デプロイ後に変えないパラメーター)と、承認待ちの実行がないこと（`aws stepfunctions list-executions --state-machine-arn <ArchiveStateMachineArn> --status-filter RUNNING`） | 実行中の実行がない | 実行が終わるまで待つ。止める場合は[障害時の対処](#障害時の対処)へ |
| `ApprovalSigning` の切り替え | 共通 | 切り替えの前に、`aws stepfunctions list-executions --state-machine-arn <ArchiveStateMachineArn> --status-filter RUNNING` と、台帳で `APPROVED`、`INGEST_APPROVED` の項目がないことを確かめる（取り込みは `<IngestStateMachineArn>` も） | 承認待ちの実行と、承認済みで未実行の項目がない。切り替えると署名キーが新しく作られ、切り替え前に承認した取り込みはすべて `APPROVAL_SIGNATURE_INVALID` で拒否される（取り込み 2 回の全 10 ファイル、2026-12-08）。アーカイブの削除は実装からの導出で、実機では観測していない | 切り替えた後は、承認済みで未実行の取り込みと削除を、承認からやり直す。切り替え前の記録を古いキーで検証できるかは確かめていない |
| 撤去の前の保存 | 共通 | 公開鍵（[署名キーの保存](#署名キーの保存)）、台帳の書き出し、`manifests/` のコピー、Step Functions の実行履歴の書き出し（終了後 90 日で取得できなくなる） | 書き出したファイルが、スタックの外にある | 保存してから `aws cloudformation delete-stack` を実行する |
| Lambda のランタイムの期限 | 共通 | `python3.13` の廃止予定日は 2029-06-30（[AWS の記載](https://docs.aws.amazon.com/lambda/latest/dg/lambda-runtimes.html)、2026-12-08 確認。予定日で、変わりうる） | 期限の 6 か月前に、更新の計画がある | `template.yaml` の `Runtime` を新しいものに替え、`tests/` と dry run を通す |
| ファイルシステムのメンテナンス時間 | 共通 | `aws fsx describe-file-systems --query 'FileSystems[].[FileSystemId,OntapConfiguration.WeeklyMaintenanceStartTime]'` | 実行の時間帯と重ならない（重なったときの動作は未測定。理由: 意図して起こせない） | 時間帯をずらす |
| ONTAP の監査を有効にしたボリュームの撤去 | 取り込み | 撤去の前に `curl -sk --user fsxadmin -X DELETE "https://<管理エンドポイント>/api/protocols/audit/<SVM の UUID>"` で監査の設定を削除し、`GET /api/protocols/audit?svm.name=<SVM 名>` で空であることを確かめる | 監査の設定がなくなり、ログ用のボリュームと SVM を削除できる（ONTAP 9.19.1P4D3、2026-12-09、1 回） | 設定が残ると、ログ用のボリュームの削除が 30 分待っても終わらず（`Cannot delete the volume because it is configured to hold audit logs`）、SVM の削除が `BadRequest` で止まった。削除の直後は「Final consolidation is in progress」で 500 が返り、2 回目で成功した |

アーカイブの確認が済んだら、[本番の実行](#本番の実行)へ進みます。

### 障害時の対処

通知を受けたら、まず「見えるはずの結果」の列で原因を絞り、「対処」の列に進みます。アラームは、実行の終わりに出すメトリクスから、約 5 分で `OK` に戻ります。`OK` に戻っても、ファイルの状態は変わっていません。アラームの一覧は「成功の指標」の「測定の方法」にあります。


| 症状またはアラーム | 確かめ方 | 見えるはずの結果 | 対処 |
|---|---|---|---|
| 実行の失敗の通知（`ArchiveExecutionsFailedAlarm`、`RestoreExecutionsFailedAlarm`、失敗の EventBridge ルールのメール） | `aws stepfunctions list-executions --state-machine-arn <ArchiveStateMachineArn> --status-filter FAILED --max-items 5`、`aws stepfunctions get-execution-history --execution-arn <実行の ARN> --reverse-order --max-items 20` | 末尾の `ExecutionFailed` の `error` と `cause`。承認の前に失敗した実行は、何も取り除いていない | 入力の誤り（使用済みの `runId`、`dryRun` の文字列）は、直して新しい `runId` で実行する。権限の誤りは、`delete` などの関数のログ `/aws/lambda/<stack>-<関数名>` を読む。承認の後に失敗した場合は、「削除の滞留」の行へ |
| 承認待ちのアラーム（`ApprovalPendingAlarm`、`WatchdogHeartbeatAlarm`） | `aws ssm describe-parameters --parameter-filters Key=Path,Option=Recursive,Values=/<stack>/approvals --query 'Parameters[].[Name,LastModifiedDate]'`、`aws sns list-subscriptions-by-topic --topic-arn <NotificationTopicArn>` | 待っている `runId` と、その経過時間。購読が `PendingConfirmation` なら、メールが届いていない | 承認者に伝える。承認しない場合は、拒否（`aws stepfunctions send-task-failure`）するか、`ApprovalTimeoutHours` で終わるのを待つ。どちらでも、何も取り除かれない。`WatchdogHeartbeatAlarm` のときは、`/aws/lambda/<stack>-watchdog` のログとスケジュールのルールを確認する |
| 削除の滞留（`FilesStuckDeletingAlarm`） | 台帳の問い合わせ（「中断した削除の回復」の台帳の問い合わせ）で、`DELETING` と `APPROVED` が残る項目を読む | 残るキー、`status`。結果の JSON の `stuckDeleting` と `notDeleted` | 同じ `runId` に `"resume": true` を付けて、アーカイブのステートマシンを起動する（「中断した削除の回復」）。`reconcile` が整理し、残ったファイルは改めて承認を求める |
| 取り込みでコピーされなかった項目（`IngestFailedAlarm`、`IngestNotCopiedAlarm`） | 取り込みの結果の JSON（`manifests/<runId>-result.json`）の `approvalExpired` と `notCopied`、台帳で `FAILED` の項目の `reason` | 承認の期限が切れた項目は `approvalExpired` に出て、台帳の `notCopiedReason` が `APPROVAL_EXPIRED`。署名が合わなかった項目は、項目の結果が `NOT_APPROVED`（`reason` は `APPROVAL_SIGNATURE_INVALID`）で、結果の `notCopied` に載る。台帳は `INGEST_APPROVED` のままで、理由は付かない。何も取り除かれていない | 承認の期限切れは、`ApprovalValidityHours` を上げるか、取り込みの `tier` を `Standard` にして、取り込みをやり直す（復元の料金は払った後）。`FAILED` は、台帳の `reason` と `ingest` 関数のログを読む |
| コピーの不一致（`FilesMismatchAlarm`） | 台帳で `MISMATCH` の項目を読み、`aws s3api head-object --bucket <ArchiveBucketName> --key <archiveKey> --checksum-mode ENABLED` でコピーのチェックサムを読む | 元のファイルは取り除かれていない（`MISMATCH` は取り除く対象から外れる）。台帳の値と、バケットの値が違う | 同じ `runId` は使えない。原因（書き換え、転送の失敗）を調べて、新しい `runId` でやり直す。不一致のコピーは、最小保管期間を確認してから消す |
| 戻しの不一致（`RestoreMismatchAlarm`） | 台帳で `RESTORE_MISMATCH` の項目を読む | Access Point にあるコピーが、台帳と一致しない | アーカイブ用バケットのコピーが正しいことを確認し、`"retryMismatched": true` を付けて戻しを実行する（Access Point の不一致のコピーが上書きされる） |
| 失敗した項目（`FilesFailedAlarm`） | 台帳で `FAILED` の項目を読み、台帳の `reason` と、該当する関数のログを読む | 失敗した段階（コピー、ハッシュ計算、削除）と理由。スロットルなら `Lambda.TooManyRequestsException` | スロットルは `MapConcurrency` を下げる。権限は、`AccessDenied` の主体と操作を確認する。やり直しは新しい `runId` |
| 戻しが終わらない | `aws s3api head-object --bucket <ArchiveBucketName> --key <archiveKey> --query Restore`、台帳の `restoreOutcome` | `ongoing-request="true"` は復元中。`RESTORE_TIMEOUT` は `RestoreMaxWaitHours` の超過 | 復元の待ち時間は、クラスと `tier` で決まる（戻しの節の実測）。超過した項目は、もう一度戻しを実行する（復元の二重の要求は進行中として扱われる） |
| 誤アーカイブの疑い（意図しないファイルを選んだ。まだ承認していない） | `aws stepfunctions list-executions --state-machine-arn <ArchiveStateMachineArn> --status-filter RUNNING` | 承認待ちの実行。ファイルは取り除かれていない | 承認せず、拒否する（`send-task-failure`）。コピーは最小保管期間の料金が残るので、消す前に確認する |
| 誤削除の疑い（承認の後に、取り除かれたファイルがある） | `aws stepfunctions stop-execution --execution-arn <親の実行の ARN> --cause "<理由>"`、`aws lambda put-function-concurrency --function-name <stack>-delete --reserved-concurrent-executions 0`。台帳で `DELETED` の項目を読む | 止めた後は、新しい削除の呼び出しが拒否される（子の実行の止まり方は未測定。理由: 時間。停止の演習で確認する）。取り除かれた項目は、アーカイブ用バケットにコピーがある | 「戻し」のステートマシンで戻す。待ち時間は、実測の 1 回の値で、`Standard` の S3 Glacier Flexible Retrieval が 3 時間 10 分、`Bulk` が 5 時間 28 分、S3 Glacier Deep Archive が約 8 時間 21 分（1 つ目のファイル）。原因を確認したら、`aws lambda delete-function-concurrency --function-name <stack>-delete` で止めを解く |
| 承認者または起動者の認証情報の漏えいの疑い | CloudTrail の `SendTaskSuccess`（管理イベント）と `DeleteObject`（データイベント）の `userIdentity` を、台帳の `approvedBy` と突き合わせる。`python3 tools/verify_approval_chain.py ...` を実行する | 承認の記録と CloudTrail が一致する。`BREAK` は台帳または記録の書き換え | 疑いのあるロールの権限を IAM で外し、`aws ssm delete-parameter --name /<stack>/approvals/<runId>` で承認待ちのトークンを消す（実行は時間切れで終わり、何も取り除かれない）。台帳と `manifests/` を保全する（下の行） |
| 台帳の破損または消失 | `aws dynamodb describe-continuous-backups --table-name <stack>-ledger --query 'ContinuousBackupsDescription.PointInTimeRecoveryDescription'` | `ENABLED` と、復元できる範囲（`EarliestRestorableDateTime`、`LatestRestorableDateTime`）。復元できる期間は、`RecoveryPeriodInDays` を指定しないとき、既定で直近 35 日です。テンプレートは指定していません（[Point-in-time backups for DynamoDB](https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/Point-in-time-recovery.html)、2026-12-08 確認） | `aws dynamodb restore-table-to-point-in-time` で、新しい名前のテーブルに復元する。元のテーブルへの書き戻しは、台帳の復元の演習で決めた手順に従う。復元の間は、新しい実行を始めない |
| ONTAP REST に届かない、認証が失敗する | `/aws/lambda/<stack>-ontap-rest` のログ、`OntapRestSecurityGroup` の送信と、FSx for ONTAP 側の受信 | タイムアウトで失敗するときは、`ontap_rest` 関数から ONTAP の管理エンドポイントまでのネットワーク経路（セキュリティグループ、サブネットの経路）が原因です。認証が失敗するときは、シークレットの値が ONTAP の管理ユーザーのパスワードと違います | 認証の失敗を重ねない（ONTAP の管理ユーザーは、認証の失敗の繰り返しでロックされる設定がある。回数は ONTAP のドキュメントで確認）。値を直してから、`maxFiles` を 1 にして再実行する |
| Fargate のタスクが終わらない、失敗する | `aws ecs list-tasks --cluster <stack>-archive --desired-status RUNNING`、`/ecs/<stack>-archive-task` のログ | タスクが `FargateTimeoutSeconds`（既定 7,200 秒）を超えると `States.Timeout` で止まり、1 回再試行した後、その項目が `FAILED` になります | イメージの取得（ECR）、ネットワーク経路、メモリ不足（ログ）を確認する。直したら、新しい `runId` でやり直す |
| Access Point への操作が `InvalidBucketState` で失敗する（AD に参加した SVM） | [デプロイと運用の前提条件](#デプロイと運用の前提条件)の 8 | ドメインコントローラーへの到達性の欠落（実測の症状。別の環境の 1 回の測定では、始まりが 65 秒後、規則を戻した後の失敗が約 18 分まで続いた） | セキュリティグループの規則を戻す。`HeadBucket` の成功は、到達性の証拠にならない |
| アーカイブのコピー（`CopyArchive`、`CopySecond`、Fargate のマルチパートコピー）が `AccessDenied` で、アーカイブ用バケットに何も作られない（2026-12-21 に別の環境で観測した、Access Point をコピー元にした向き） | CloudTrail のデータイベントで、失敗した `CopyObject` と同じ秒の、`userIdentity.invokedBy` が `AWS Internal` の `GetObject` が 403 か。NTFS スタイルなら、ONTAP の監査に、そのコピーの記録があるか | 内部の `GetObject` が 403 で、ONTAP の監査に記録がなければ、拒否は ONTAP に届く前に起きている。2026-12-21 の観測（`ap-northeast-1`、第 1 世代 `SINGLE_AZ_1` の 1 つのファイルシステム、ONTAP 9.19.1P4D3、9 条件を各 1 回、すべて 403）では、IAM のロール、Access Point のポリシー、親の ACL を変えても結果は変わらず、バケットから Access Point へのコピーと、同じ Access Point の中のコピーは成功した。このリポジトリでは、Step Functions の `copyObject` での再現を試していない | 原因は特定できていない。Access Point から `GetObject` で読み、バケットへ `PutObject`（大きいファイルはマルチパート）で書く方法は、同じ日に通った（SHA-256 が一致、2 ファイル）。データがクライアントを通るので、このパターンの Lambda や Fargate では実行時間と帯域を確かめる。詳しい記録は [Access Point をコピー元にしたサーバー側コピーが 403 になる事象の記録](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/blob/main/docs/ja/domains/data-utilization/notes/access-point-to-bucket-copy-denied.md) |
| 取り込みが `AccessDenied` で、置き先に何も作られない（NTFS スタイル） | 置き先の親の ACL を `icacls` か ONTAP REST で読む。CloudTrail の `CopyObject` の `errorCode` | 親の ACL に、Access Point のユーザーもそのグループもない（ワークグループは 6/6、AD 参加は 7/7 が拒否された）。暗黙に作られるディレクトリも作られない | Access Point のユーザー（またはそのグループ）を、親の ACL に変更の権限で足し、取り込み直す。手順は [取り込んだファイルへの権限と監査の適用](#取り込んだファイルへの権限と監査の適用) |
| ONTAP の監査に取り込みの記録がない（NTFS スタイル） | 監査の設定を読み戻し（`enabled`、`events.file_operations`、`log_path`）、親の SACL を読む。ログを閉じてから、ログのファイルを読む | SACL のない親の下は 0 件。S3 の経路は `Source=HTTP`、SID だけで記録され、`CopyObject` と `PutObject` は同じ形で記録される | 親に SACL を付ける。呼び出し元の IAM の主体は、CloudTrail のデータイベントで確かめる |
| LDAP の UNIX ユーザーの Access Point が `FAILED`（UNIX スタイル） | `aws fsx describe-s3-access-point-attachments --names <名前> --query 'S3AccessPointAttachments[0].[Lifecycle,LifecycleTransitionReason.Message]'`、`curl -sk --user fsxadmin "https://<管理エンドポイント>/api/svm/svms/<SVM の UUID>?fields=nsswitch"` | 作成の約 40 秒後に `FAILED`、`Message` が `Failed to lookup the provided user in ONTAP.`。`OntapError` は `FAILED` のどれでも空 | 名前が LDAP にあるか、LDAP の構成、ns-switch の `passwd` と `group` の両方の `ldap` を確かめる。直してから、`FAILED` の Access Point を `aws fsx detach-and-delete-s3-access-point --name <名前>` で消して作り直す |
| LDAP のサーバーが止まった（UNIX スタイル） | `aws fsx describe-s3-access-point-attachments --query 'S3AccessPointAttachments[].[Name,Lifecycle]'`、LDAP のサーバーのポート 389 の疎通 | 解決済みのユーザーの Access Point は `AVAILABLE` のままで、`CopyObject` と `PutObject` が続く（32 分 25 秒で 96/96、6 時間で 150/150）。一度も解決していない名前の作成は `FAILED` | LDAP を戻す。止まっている間に、新しい名前の Access Point を作らない。`MISCONFIGURED` は 32 分 25 秒と 6 時間の停止では出ず、6 時間より長い停止は測っていない |
| OIDC の ID のロールが引き受けられない、または Access Point が `AccessDenied` | クライアント側のエラー、`aws iam get-role --role-name <ロール名> --query Role.AssumeRolePolicyDocument`、`aws s3control get-access-point-policy --account-id <12 桁> --name <Access Point の名前>`、CloudTrail の `errorMessage` | 引き受けの失敗は `Not authorized to perform sts:AssumeRoleWithWebIdentity`（3/3）。Access Point の拒否は、`with an explicit deny in a resource-based policy`（3/3）。失敗した引き受けは、使った trail に出なかった | 引き受けの失敗は、信頼ポリシーの `aud` と `sub` を、トークンの値と比べる。Access Point の拒否は、ポリシーの `aws:PrincipalArn` にロールがあるかを読む |
| 証跡の保全（インシデントの後） | 台帳の問い合わせの結果、`manifests/` のコピー、`aws stepfunctions get-execution-history` の書き出し、`aws cloudwatch describe-alarm-history --alarm-name <アラーム名> --history-item-type StateUpdate`、関数のログ | 書き出したファイルが、スタックの外にある。Step Functions の履歴は終了後 90 日、アラームの履歴は 30 日で取得できなくなる | スタックの削除や、ログの保持期間の変更の前に行う |

### 中断した削除の回復

削除の途中で Lambda 関数が止まる、再試行が尽きるなどして、台帳に `DELETING` か `APPROVED` が残ることがあります。アラームが `OK` に戻っても、ファイルの状態は変わりません。通知を受けたら、次のコマンドで、その `runId` の台帳に `DELETING` か `APPROVED` が残っていないかを確かめます（`status` と `key` は DynamoDB の予約語なので、式の中では `#s`、`#k` に置き換えています）。`:a` と `:b` の値を替えると、`FAILED` などの項目も探せます。

```bash
aws dynamodb query --table-name <stack>-ledger \
  --key-condition-expression 'runId = :r' \
  --filter-expression '#s IN (:a, :b)' \
  --expression-attribute-names '{"#s":"status","#k":"key"}' \
  --expression-attribute-values '{":r":{"S":"<runId>"},":a":{"S":"DELETING"},":b":{"S":"APPROVED"}}' \
  --projection-expression '#k, #s'
```

残っているかどうかは、結果の `COMPLETED_WITH_ERRORS`、`stuckDeleting`、`notDeleted` と、`FilesStuckDeletingAlarm` でも分かります。同じ `runId` に `"resume": true` を付けてアーカイブのステートマシンを起動すると、`reconcile` が次のように整理し、残ったファイルについて改めて承認を求めます。

| 台帳 | Access Point | 整理の結果 |
|---|---|---|
| `DELETING` | ファイルがない | `DELETED`（削除は済んでいた。`reconciled: true`） |
| `DELETING`、`APPROVED` | ファイルがあり、ETag と大きさが台帳と同じ | `VERIFIED` に戻す。消すには新しい承認が要る |
| `DELETING`、`APPROVED` | ファイルがあり、台帳と違う | `CHANGED` |
| どちらでも | その項目を持つ実行がまだ動いている | 触らない |

```bash
aws stepfunctions start-execution --state-machine-arn <ArchiveStateMachineArn> \
  --input '{"runId": "<runId>", "olderThanDays": 0, "resume": true, "dryRun": false, "requestedBy": "<your IAM principal ARN>"}'
```

`ApprovalSigning=true`（既定）のときも、同じ `runId` で `"resume": true` を使えます。`resume` の承認は、最初の署名の記録（`manifests/<runId>-approval-signed.json`）を書き換えず、次の回の記録として `manifests/<runId>/resume-<n>-approval-signed.json`（`n` は 2 から）に追記されます。前の記録は残り、同じ署名の連鎖に続きます。同じ `runId` の承認は 50 回までです。超えたときは、新しい `runId` で選び直します。

再開した回は、新しい承認の対象です。その回のマニフェストは、最初の回の `manifests/<runId>.json` を上書きせず、`manifests/<runId>/resume-<n>.json`（項目の一覧は `resume-<n>-items.json`）に書かれます。最初の承認が署名したマニフェストは変わりません。新しい承認が何を対象にするかは、`manifests/<runId>/resume-<n>.json` を開いて確かめます。承認の依頼の通知は、`Manifest: s3://.../<manifestKey>` で、この回のキーを示します。`tools/verify_approval_chain.py` は、各記録を、その記録の `manifestKey` が指すマニフェストと照合します。承認の署名を使わないとき（`ApprovalSigning=false`）は、守る記録がないので、回は 1 のままで、マニフェストは従来どおり上書きされます。

確かめた範囲です。署名ありの `resume`（2026-12-08、15 ファイル、`MapConcurrency=1`）は、実機で通りました。2 件を削除した後で実行を止め、同じ `runId` で `"resume": true` を付けて起動すると、`reconcile` が残り 13 件を `VERIFIED` に戻し、新しい承認の記録 `manifests/a4/resume-2-approval-signed.json`（13 件）が書かれ、15 件とも `DELETED` になりました（1 回）。その版は、`resume` が `manifests/<runId>.json` を 13 件のマニフェストで上書きしたため、監査ツールが最初の回の記録に `manifest differs from manifestSha256` の `BREAK` を出し（終了コード 1。連鎖のつながりと先頭は一致）、これを直すために、回ごとのマニフェストに分けました。回ごとのマニフェストへの変更は、単体テスト（moto）だけで確かめていて、実機では確かめていません。

`DELETING` のまま戻す必要があるときは、戻しのステートマシンがアーカイブ用バケットのコピーから戻します。

### 属性の付け直し

戻しの最後に、`manifests/<runId>-reapply.sh` が書かれます。対象は、`RESTORE_VERIFIED` のファイルだけです。戻したファイルの所有者は 0:1（NFSv3 で見た場合。NFSv4.x では 0:2）、モードは 644、更新時刻は戻した時刻になるので、元の値を付け直します。スクリプトは、NFS でボリュームをマウントしたホストで、root として実行します。

```bash
MOUNT_ROOT=/mnt/<volume> sh reapply.sh
```

スクリプトは `chown`、`chmod`、`touch -d` だけを含み、台帳の値は厳密な形式で検査し、キーはシェルのクォートで 1 語にします。形式に合わない値はコメントになり、実行されません。ONTAP REST API による所有者、グループ、モード、更新時刻の設定は試していないため、この経路は含めていません。

- 実行する前に、そのホストに当たるエクスポートポリシーのルールの `superuser` を確かめます。ONTAP のエクスポートポリシーのルールの `-superuser` の既定は `none` で、`none` では uid 0 の要求が匿名ユーザーに対応づけられ、`chown` は失敗します（[vserver export-policy rule create](https://docs.netapp.com/us-en/ontap-cli/vserver-export-policy-rule-create.html)、2026-12-08 確認）。SVM の管理エンドポイントへ SSH して、`vserver export-policy rule show -policyname <ポリシー名> -fields clientmatch,rorule,rwrule,superuser` を実行します。確認した環境のエクスポートポリシーの値は、記録していません
- NTFS スタイルのボリュームでは、元の ACL と所有者は戻りません。`reapply.sh` は POSIX の uid、gid、mode、mtime だけを扱います。Windows ユーザーを Access Point のユーザーにすると、戻したファイルの所有者はそのユーザーになり、ACL は継承された 1 行（Everyone、フルコントロール）でした（`PutObject` での測定。ONTAP 9.19.1P4D1、2026-11-30、Hub の[ノート](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/blob/main/docs/ja/domains/data-utilization/notes/s3-access-points-write-read-over-nfs-versions.md)）。取り込みの `CopyObject` では、所有者は Access Point のユーザー、ACL は置き先の親からの継承でした（ONTAP 9.19.1P4D3、2026-12-09、ワークグループと AD 参加、各 3 回以上。[取り込んだファイルへの権限と監査の適用](#取り込んだファイルへの権限と監査の適用)）。戻しのステートマシンの `CopyObject` で ACL を読んだ記録はありません。元のアクセス権が移行の要件なら、戻した後に ACL を付け直す作業が別に要ります
- 戻す前に、そのファイルの名前を一度引いて「存在しない」という結果を得た NFS クライアントは、戻した後も約 30 秒、そのファイルが見えないことがあります（NFSv3、v4.0、v4.1 の既定のマウントで 29.6〜29.9 秒、各 5 回。Hub のノート）

### 更新、撤去、作り直し

| 操作 | 残るもの | 消えるもの | 手順 |
|---|---|---|---|
| 更新に失敗した（`sam deploy`） | 更新前の状態（`samconfig.toml.example` の既定は `disable_rollback = false`） | 更新で作りかけたリソース | `aws cloudformation describe-stack-events --stack-name <stack>` で失敗の理由を読み、パラメーターを直して再実行する。承認待ちの実行がある間は更新しない |
| スタックの削除 | アーカイブ用バケット、台帳テーブル、署名キー（いずれも `Retain`） | Lambda 関数、ステートマシン、アラーム、通知トピック、ロググループ、通知用とタスクトークン用の KMS キー（削除の待機 7 日の後）、署名キーの別名 | 削除の前に、署名キーの公開鍵の保存、ログと台帳の書き出し、実行中の実行がないことの確認を済ませる。撤去の前の保存は「本番投入前の確認項目」の「変更と撤去」 |
| 同じスタック名での作り直し | 台帳テーブル `<stack>-ledger`、アーカイブ用バケット | なし | 台帳テーブルの名前が残ったものと衝突して、作成が失敗するはずです（固定名と `Retain` からの読み取りで、作り直しては確かめていません）。台帳を引き継ぐ判断をするまで、別のスタック名で作ります。旧台帳は、旧スタックのファイルの戻しのために、読み取りで残します |

古い版のテンプレートで入れた値が、新しい版の制約に合わないと、更新はデプロイの前に失敗します。例は、`ArchiveBucketKmsKeyArn` が別名（alias）の ARN の場合（実行時に IAM の文が一致せず、拒否されていた値）、`ArchivePrefix` が `/` で終わらない場合、`VpcId` が空のまま ONTAP REST の 3 点か `FargateImageUri` を設定している場合、`SecondCopyBucketName` が `ArchiveBucketName` と同じ場合のほかに、`FargateImageUri` がタグも digest もない参照の場合、`AuditPrincipalArn` がアカウントのルートやセッションの ARN の場合、`ArchivePrefix` に空白や日本語などの ASCII 以外の文字を使っている場合、`FargateCpu` と `FargateMemory` の組が合わない場合です。更新の前に、`aws cloudformation describe-stacks --stack-name <stack> --query "Stacks[0].Parameters"` で今の値を読み、パラメーターの表の「制約」の列と照らしてください。

このコードの版を上げるときは、テンプレートと関数のコードを同じ更新で入れます。片方だけだと、削除は全件 `NOT_VERIFIED`、署名ありの取り込みは全件 `NOT_APPROVED` になります（どちらも、取り除かない、コピーしない側に倒れます）。署名記録の `version` が `1` 以外のときは、`delete` と `ingest` が `unsupported payload version` で拒否します。更新は、実行中の実行がないときに行います。

```bash
aws stepfunctions list-executions --state-machine-arn <ArchiveStateMachineArn> --status-filter RUNNING
```

#### デプロイ後に変えないパラメーター

| パラメーター | 変えたときに起きること | 変えてよい条件 |
|---|---|---|
| `ArchiveBucketName`、`ArchivePrefix` | 新しい値のバケットまたは接頭辞だけが戻しの IAM に許可され、古い値でコピーした項目は戻せなくなる。承認の後に変えると、まだ取り除いていない項目の削除も `NOT_VERIFIED` で拒否される（削除の直前の確認が、バケットとキーを今の設定から組み立てるため）。バケット名を変えると、新しいバケットが作られ、元のバケットは残る（`UpdateReplacePolicy: Retain`） | 変えない。別の場所が要るときは、別のスタック名でスタックを作り、元のスタックは戻しのために残す |
| `AccessPointAlias`、`AccessPointArn` | 関数の環境変数と IAM が置き換わる。承認待ちの実行は、新しい Access Point に対して削除を試みる | 実行中の実行と承認待ちがないとき |
| `ApprovalSigning` | `true` → `false`: 削除の前の署名の検証がなくなる。`false` → `true`: 署名記録のない `APPROVED` の項目は取り除かれない（`NOT_APPROVED`）。署名キーは、どちらの場合も残る。`false` → `true` で新しいキーが作られ、`true` → `false` → `true` と切り替えると、切り替え前に承認した項目はすべて `APPROVAL_SIGNATURE_INVALID` で拒否される（取り込みの 2 回の全 10 ファイルで観測。2026-12-08。アーカイブの削除は実装からの導出） | 実行中の実行と、`APPROVED` と `INGEST_APPROVED` の項目がないとき。切り替えた後は、承認済みで未実行の取り込みと削除を、承認からやり直す |
| `RequireSeparateApprover` | `false` で、起動者と承認者の比較がなくなる | 変更を別の人が承認したとき |
| `ApprovalTimeoutHours` | `watchdog` は、新しい値に 1 時間を足した時間より古いトークンを削除する。値を下げると、承認待ちの実行のトークンが先に消える | 承認待ちの実行がないとき |
| `ApprovalValidityHours` | 次の `delete` の呼び出しから、新しい有効期間で判定する | `APPROVED` の項目が残っていないとき |
| `RestorePollMinutes`、`RestoreMaxWaitHours`、`MapConcurrency` | 新しく始める実行から反映される（値は実行の開始時に計画へ入る） | 自由。ただし「復元の待ちの間隔」の範囲で |
| `ExcludePatterns`、`ExcludePrefixes` | 新しい実行から反映される。空にすると既定の保護が外れる | 空にしない |
| `IngestSourceBucketName` | 空 → 値: 取り込みの関数、ステートマシン、ロールが作られる。値 → 空: それらが削除される。台帳の `direction: INGEST` の項目は残る | 取り込みの実行中がないとき |
| `VpcId`、`SubnetIds`、`OntapSecretArn`、`OntapManagementIp`、`VolumeUuid` | `ontap_rest` 関数が作られる、または削除される | 実行中の実行がないとき |
| `FargateImageUri` | 新しいタスク定義のリビジョンが作られ、ステートマシンの定義が更新される。実行中の実行は古い定義を使い続ける | 実行中の実行がないとき |

変更セットは、更新の前に読みます。バケット、台帳テーブル、KMS キーの置き換えがあるときは、実行しません。

```bash
aws cloudformation describe-change-set --change-set-name <名前> --stack-name <stack> \
  --query "Changes[?ResourceChange.Replacement=='True'].ResourceChange.[LogicalResourceId,ResourceType]"
```

## 成功の指標

### 成果

アクセス頻度の低いファイルを、整合性チェックと人の承認を経て S3 Glacier 系のクラスへ移し、ボリュームの使用量を下げる。移したファイルは台帳から探して戻せる。

### 指標

目標値は導入する組織が決めます。ここに数値は置きません。

| 区分 | 指標 | 定義 |
|---|---|---|
| Business Outcome | 解放した容量 | 実行の前後のボリュームの使用量の差（スナップショットの整理の後）。実行の前の値は、実行の前に `aws fsx describe-volumes` などで控えておく。`bytesDeleted`（`-result.json`）は取り除いたファイルの大きさの合計で、空いた容量ではない。スナップショットが残る間は、取り除いたファイルの大きさの全部はボリュームの使用量から下がらず、圧縮と重複排除を適用したデータでは、空く量が論理サイズより小さい。対象の件数と大きさは、dry run のマニフェストの `count` と `totalBytes` で、実行の前に分かる |
| Business Outcome | 月の保管料金の差の見込み | （容量プールから移した GB × 単価の差）−（アーカイブ用クラスの保管、1 オブジェクトの追加分、取り出しの料金）。単価は[費用の見積もり](#費用の見積もり)。容量プールに置かれたデータだけが、この式の対象です。SSD に置かれたデータは、第 1 世代のファイルシステムでは SSD の確保容量が減らない（AWS のドキュメントの記述）ので、移しても SSD の料金は下がらないと考えます（判断で、測っていません。[向く条件と向かない条件](#向く条件と向かない条件)） |
| Technical KPI | 整合性チェックの一致率 | `VERIFIED` ÷（`VERIFIED` + `MISMATCH`） |
| Technical KPI | 取り除かなかった件数 | `CHANGED` と `MISMATCH` と `FAILED` の合計 |
| Technical KPI | 戻しの整合性チェックの一致率 | `RESTORE_VERIFIED` ÷（`RESTORE_VERIFIED` + `RESTORE_MISMATCH`） |
| Quality KPI | 承認なしで取り除かれた件数 | 0 であること。`DELETED` で `approvedBy` か `approvedAt` が空の項目を数える |
| Cost KPI | 実行ごとの Lambda、Fargate、DynamoDB、S3 のリクエスト、状態遷移、アーカイブ用クラスの保管料金 | [費用の見積もり](#費用の見積もり)の式で、`dryRun=true` と小さい `maxFiles` の実測から出す |
| Go / No-Go | 技術の条件: 実環境の通しで、コピーした全件が `VERIFIED`、`CHANGED` を意図的に作ると取り除かれない、起動者の自己承認が拒否される、戻して `RESTORE_VERIFIED`。事業の条件: 見込みの削減額が運用の費用（承認の工数、戻しの依頼の対応）を上回る、戻しの依頼の入口と応答の目標時間（クラスの復元時間を含む）が決まっている、利用者への案内が済んでいる、バックアップの有無と保持期間が方針に合っている | 満たすまでは、本番のボリュームに `dryRun=false` を使わない。判定の担当（データの持ち主、承認する人、運用の持ち主）を先に決める。確認の項目は[本番投入前の確認項目](#本番投入前の確認項目) |

PoC の計画と、本番前の確認の項目は、Hub の [本番前のレビューのチェックリスト](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/blob/main/docs/ja/playbooks/04-build/checklists/pre-production-review.md) と [移行前の棚卸し](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/blob/main/docs/ja/playbooks/01-assess/checklists/inventory.md) にあります。このコードの PoC では、`maxFiles` を 20、200、2,000 と増やして、親の実行の所要、状態遷移の数、Fargate の秒数を記録すると、1 ファイルあたりの値が出せます。 PoC の計画表は、Hub の [自環境での始め方](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/blob/main/docs/ja/domains/data-utilization/notes/archive-use-cases-and-integrations.md#自環境での始め方) にあります。

### 測定の方法

Step Functions の実行履歴とログ（`/aws/vendedlogs/states/<stack>-archive`、`-restore`。実行のデータは含めない）、`manifests/<runId>-result.json`、`manifests/<runId>-approval.json`、CloudWatch の EMF メトリクス（`FilesVerified`、`FilesDeleted`、`FilesMismatch`、`FilesChanged`、`FilesFailed`、`FilesStuckDeleting`、`BytesVerified`、`BytesDeleted`、`RestoreVerified`、`RestoreMismatch`、`ApprovalPendingHours`）、台帳。

アラームは、`aws cloudwatch describe-alarms --alarm-name-prefix <stack>- --query 'MetricAlarms[].[AlarmName,StateValue]' --output table` で探します（CloudFormation が付ける名前は `<stack>-<論理 ID>-<乱数>` です）。通知は、すべて通知のトピックへ届きます。

| アラーム | 鳴る条件 | 鳴った後の状態 | 最初に見る場所 |
|---|---|---|---|
| `ArchiveExecutionsFailedAlarm`、`RestoreExecutionsFailedAlarm` | 実行の失敗、タイムアウト、中断が 5 分間に 1 件以上 | 約 5 分で `OK` に戻る | 「障害時の対処」の「実行の失敗の通知」 |
| `ApprovalPendingAlarm` | 承認の依頼が `ApprovalAlarmHours`（既定 24）より長く答えを待っている | トークンが消える（承認、拒否、時間切れ）と `OK` に戻る | 同「承認待ちのアラーム」 |
| `WatchdogHeartbeatAlarm` | `watchdog` 関数が `ApprovalPendingHours` を 45 分（15 分の周期 3 回）出していない | 出し始めると `OK` に戻る | 同「承認待ちのアラーム」（`watchdog` のログとスケジュール） |
| `FilesStuckDeletingAlarm` | 実行の終わりに `DELETING` か `APPROVED` が残った | 約 5 分で `OK` に戻る。ファイルは残ったまま | 同「削除の滞留」 |
| `FilesFailedAlarm` | 実行の終わりに `FAILED` の項目がある（実行は `COMPLETED_WITH_ERRORS` で終わる） | 約 5 分で `OK` に戻る | 同「失敗した項目」 |
| `ApprovalSignatureInvalidAlarm` | 署名が合わず、削除しなかった項目がある | 約 5 分で `OK` に戻る | `tools/verify_approval_chain.py`（`resume` の前） |
| `FilesMismatchAlarm`、`RestoreMismatchAlarm` | コピー、または戻したファイルが台帳と一致しなかった | 約 5 分で `OK` に戻る。不一致の項目は残る | 同「コピーの不一致」「戻しの不一致」 |
| `IngestMismatchAlarm`（取り込みをデプロイしたときだけ） | 取り込んだファイルが元と一致しなかった | 約 5 分で `OK` に戻る | 取り込みの結果の `filesByStatus` |
| `IngestFailedAlarm`（取り込みをデプロイしたときだけ） | 取り込みの実行の終わりに `FAILED` の項目がある（コピーの段階で例外が出た。実行は終わった扱い） | 約 5 分で `OK` に戻る | 同「取り込みでコピーされなかった項目」 |
| `IngestNotCopiedAlarm`（取り込みをデプロイしたときだけ） | 一覧に載った、または承認された項目が、コピーされずに残った。復元の待ちの間に承認の期限が切れた項目（`APPROVAL_EXPIRED`）と、署名が合わなかった項目を含む | 約 5 分で `OK` に戻る | 同「取り込みでコピーされなかった項目」 |

アラームは、状態が変わったときだけ通知します（[Using Amazon CloudWatch alarms](https://docs.aws.amazon.com/AmazonCloudWatch/latest/monitoring/AlarmThatSendsEmail.html)、2026-12-08 確認）。`FilesStuckDeletingAlarm`、`FilesFailedAlarm`、`ApprovalSignatureInvalidAlarm`、`FilesMismatchAlarm`、`RestoreMismatchAlarm`、`IngestMismatchAlarm` のメトリクスは、実行の終わりに 1 回だけ出るので、約 5 分で `OK` に戻ります。`OK` に戻っても、ファイルの状態は変わりません。通知を受けたら、「中断した削除の回復」の台帳の問い合わせで、その `runId` の項目を確かめてください。アラームを `ALARM` のまま長く保つ設定にすると、保っている間に起きた次の問題は、状態が変わらないので通知されません。このコードは、通知を届けることを優先し、状態は台帳に持たせます。

実行の結果の `outcome` は、`DELETING` か `APPROVED` が残ったとき、`FAILED` か `MISMATCH` が残ったときに `COMPLETED_WITH_ERRORS` になります（`CHANGED` だけが残ったときは `COMPLETED` です）。

通知のトピックはカスタマー管理の KMS キーで暗号化します。AWS 管理キー（`alias/aws/sns`）はキーのポリシーを編集できず、EventBridge と CloudWatch アラームが暗号化したトピックへ発行するには、サービスプリンシパルに `kms:GenerateDataKey*` と `kms:Decrypt` を許可したカスタマー管理キーが要るためです（[Amazon SNS のキー管理](https://docs.aws.amazon.com/sns/latest/dg/sns-key-management.html)、2026-11-26 閲覧）。除外と承認を確かめる通し（2026-11-26）で、EventBridge の失敗通知と、アラームの通知が届くことを確かめました。

## 性能の考慮

並列度の既定値は、次の 3 つの測定（256 KiB のファイル 1,000 個、5.3 GB の 1 ファイル、2 GiB のファイル 4 つ）から決めています。それ以外は設計上の要因で、測っていません。
- 元のファイルは 2 回読まれます。1 回目はハッシュ計算のために Access Point から読み、2 回目は `CopyObject` がサーバー側で読みます。読み取りのリクエスト料金がかかり、容量プールにあるデータには容量プールの読み取り料金もかかります
- 並列度は `MapConcurrency`（既定 1、アーカイブと戻しの両方）です。1 回の測定で、Lambda が Access Point から 5.3 GB（約 4.94 GiB）を 69.8 秒で読みました。1 本の読み取りで約 76 MB/s で、この環境のスループット容量 128 MBps の約 6 割です。2 本にすると約 152 MB/s で容量を超える計算になり、ファイルは 2 回読まれ、同じボリュームが業務の読み書きも受けるため、既定は 1 にしています。大きいファイルを高い並列度で読んだ結果は次の項目です。256 KiB のファイル 1,000 個では、`MapConcurrency` 10 の全体の所要は 7 分 7 秒で、1 の 69 分 10 秒より短くなりました。上げるときは実行中にファイルシステムの `DataReadBytes` と業務のクライアントのレイテンシを見てください
- 2 GiB のファイル 4 つ（`GLACIER`、ハッシュ計算とコピーまでの dry run）を、同じボリュームへの NFSv3 のプローブ（別のクライアントから、4 KiB を `O_DIRECT` で読み、4 KiB を `O_DSYNC` で書く操作を 0.5 秒ごとに行い、そのレイテンシを測る小さな操作。このリポジトリには含まれていません）と並行して測りました（2026-12-06 UTC、128 MBps の第 1 世代 `SINGLE_AZ_1`、設定ごとに 1 回）。どちらも 16 GiB を読みました。各ファイルが 2 回読まれるためです。`MapConcurrency` 4 では、ハッシュ計算とコピーが 1 分 19 秒で終わり、ファイルシステムの読み取りは最も忙しい 1 分で約 286 MB/s、`NetworkThroughputUtilization` は最大 113 %、CPU は最大 43 % でした（読み取りは `DataReadBytes` の 60 秒の `Sum` を 60 で割った値、使用率は 60 秒ごとの `Maximum` の最大で、どちらも実行の開始の 1 分前から終了の 1 分後までの窓の値です。113 % がどの 1 分の値かと分母は記録しておらず、72 MB/s が 58 % だったことと合わないので、2 つは同じ尺度として比べられません）。プローブの読み取りレイテンシは p90 6.0 ms、p99 554 ms、最大 575 ms に上がりました（待機中の p50 は 0.9 ms）。書き込みは p99 8.3 ms でした。`MapConcurrency` 1 では 4 分 30 秒で、読み取りは約 72 MB/s、使用率は最大 58 %、CPU は最大 18 %、プローブの読み取りは p99 2.7 ms、最大 4.3 ms でした。128 MBps のファイルシステムで大きいファイルを読むときに `MapConcurrency` を 1 より上げると、ほかのクライアントの読み取りレイテンシが数百 ms になることがあります。実行中は `DataReadBytes`、`NetworkThroughputUtilization`、クライアントのレイテンシを見てください
- `LargeFileThresholdBytes` の既定の 5 GiB は、1 回の `CopyObject` の上限で決まります。1 本の読み取りが約 76 MB/s で一定なら、Lambda の 15 分（900 秒）で約 63 GiB を読める計算ですが、1 点の測定です
- 一覧は `ListObjectsV2` の全件を 1 つの Lambda のメモリに載せます。数百万件を超える場合は、`prefix` で分けてください
- `selection=ATIME` はディレクトリを深さ優先でたどります。走査の上限は 200,000 エントリ（`ONTAP_SCAN_LIMIT`）で、超えたら途中までの結果を返します
- 復元の待ち時間はクラスと `tier` で決まります。S3 Glacier Deep Archive は標準で 12 時間以内、大容量で 48 時間以内が AWS の記載です。`RestoreMaxWaitHours` の既定は 72 です。待ちが長いクラスでは `RestorePollMinutes` を大きくすると、ポーリングの状態遷移が減ります。実測した `Standard` と `Bulk` の戻しでは、1 つ目のファイルが 3 時間 10 分と 5 時間 28 分で、既定の `MapConcurrency` 1 ではファイルごとの待ちが積み上がります（戻しの節）。このコードの戻しで測った `Standard` の戻しでは、S3 Glacier Deep Archive の 1 つ目のファイルが約 8 時間 21 分でした（`MapConcurrency` 4、戻しの節）
- Fargate のタスクは `FargateTimeoutSeconds`（既定 7200 秒）で打ち切ります。各 Task には `TimeoutSeconds` があり、タイムアウトは再試行の対象です

#### 規模と所要時間

| 件数 | `MapConcurrency` 1 | `MapConcurrency` 10 |
|---|---|---|
| 1,000 | 69 分 10 秒（測定） | 7 分 7 秒（測定） |
| 10,000 | 約 11.5 時間（1 件 4.15 秒で外挿） | 約 1.2 時間（1 件 0.43 秒で外挿） |
| 100,000（`maxFiles` の上限） | 約 4.8 日 | 約 11.9 時間 |

1,000 件の行は、256 KiB のファイル、`GLACIER`、2026-11-29〜2026-11-30 UTC、各 1 回の測定です（承認の待ちを含む）。10,000 件以上は、1,000 件の値を線形に延ばした計算で、測っていません（理由: 費用と時間）。ファイルが大きいときや、承認の待ちが長いときは、この値に当てはまりません。件数が多いときは、`prefix` で分け、`maxFiles` を決めた実行を繰り返します。承認の後の削除は、`ApprovalValidityHours`（既定 24 時間）の間に終わる件数にします。

削除の段階は、1 回の呼び出しで 1 ファイルを扱います。署名記録（承認した全ファイルの一覧）は、1 つの Lambda の実行環境につき 1 回だけ S3 から読み、KMS で検証します。その実行環境で続けて処理するファイルは、検証済みの記録を使います。署名記録の大きさは、承認したファイルの数に比例します。`MapConcurrency` を大きくすると、`kms:Verify` と署名記録の読み取りも、実行環境の数だけ増えます。削除の段階だけの所要時間と、10,000 件以上の署名記録の読み取りは、測っていません。

## 費用の見積もり

請求額は、256 KiB のファイル 1,000 個の 2 回の実行について読みました（この節の「使用量の種類」の表）。次は使用量の実測と、公開の単価の記載から見積もるための式です。

1 ファイルあたりの状態遷移は、2 回の通しで次のとおりでした（どちらも 1 回の値）。

| 実行 | 1 ファイルあたりの状態遷移 | 出典 |
|---|---|---|
| アーカイブの dry run | 17（119 ÷ 7）、18（72 ÷ 4） | 5.5 GiB を含む 7 ファイルの通し、除外と承認を確かめる通し |
| アーカイブの本番（削除を含む） | 18（127 ÷ 7）、19.5（78 ÷ 4） | 5.5 GiB を含む 7 ファイルの通し、除外と承認を確かめる通し |
| 戻し（`Expedited`。除外と承認を確かめる通しは戻した後の整合性チェックを含む） | 18（107 ÷ 6）、14（56 ÷ 4） | 5.5 GiB を含む 7 ファイルの通し、除外と承認を確かめる通し |

待ちの長いクラスでは、ポーリング 1 回ごとに状態遷移が増えます。

1,000 ファイルの実行のリクエスト数は、「測定の記録」の「使用量」にあります。

1,000 ファイルの実行の請求です（2026-11-30 UTC の 1 日分、ap-northeast-1、Cost Explorer のアカウント単位の値）。S3、Lambda、Step Functions はリソース単位のデータがなく、2 回の実行に紐づけた値ではありません。同じ日の他の S3 リクエストには別の作業の分が含まれるため、載せていません。

| 使用量の種類 | 数量 | 請求額 |
|---|---|---|
| Step Functions の状態遷移 | 32,975 | $0.82 |
| S3 Glacier Flexible Retrieval への PUT リクエスト | 2,031 | $0.07 |
| Lambda | 使用量の種類ごとに $0.001 未満 | $0.001 未満 |

1,000 ファイルあたりでは、状態遷移が約 $0.41（1 ファイルあたり約 16.5 回）、Glacier への PUT が約 $0.035 です。保管料金と最小保管期間は含みません。自分の見積もりでは、料金のページから、リージョンと日付に合う単価を取ってください。

1 オブジェクトあたりの追加の保管（[Amazon S3 のストレージクラスの比較](https://docs.aws.amazon.com/AmazonS3/latest/userguide/storage-class-intro.html#sc-compare)、2026-11-26 閲覧）:

| クラス | 最小保管期間 | 1 オブジェクトの追加分、最小の課金サイズ |
|---|---|---|
| S3 Glacier Instant Retrieval | 90 日 | 最小の課金サイズ 128 KB |
| S3 Glacier Flexible Retrieval | 90 日 | メタデータ 40 KB（32 KB はこのクラスの単価、8 KB は S3 Standard の単価） |
| S3 Glacier Deep Archive | 180 日 | メタデータ 40 KB（32 KB はこのクラスの単価、8 KB は S3 Standard の単価） |

見積もりの式: 月の費用 ≒ 件数 × 1 ファイルあたりの状態遷移 × 状態遷移の単価 + Lambda と Fargate の実行時間 × 単価 + 件数 ×（`CopyObject`、`HeadObject`、`DeleteObject` などのリクエストの単価）+ 保管（データ + 件数 × 追加分）× クラスの単価 + 戻すときの取り出しの料金。単価は [Amazon S3 の料金](https://aws.amazon.com/s3/pricing/) と [AWS Step Functions の料金](https://aws.amazon.com/step-functions/pricing/) で、リージョンと日付を確かめて入れてください。ここには単価を書きません。

### 費用の見張りと固定費

- 1 回の実行の上限は `maxFiles`（既定 1,000、最大 100,000）です。試す実行では 5〜20 にします
- スタックを作ると、次の固定費が残ります。KMS キーが 2 つ（通知用とタスクトークン用）、`ApprovalSigning=true`（既定）なら署名キーが 3 つ目です。1 つにつき月 1 米ドルです（[AWS KMS の料金](https://aws.amazon.com/kms/pricing/)、2026-12-08 確認）。CloudWatch のアラームは 12 個（取り込みのアラーム 3 個は、取り込みをデプロイしたときだけ）で、単価は [Amazon CloudWatch の料金](https://aws.amazon.com/cloudwatch/pricing/) で、リージョンと日付を確かめてください。Fargate か VPC 内の Lambda 関数を使うときは、NAT ゲートウェイ（時間と処理した GB の課金）も要ります。この値は測っていません
- Cost Explorer では、実行ごとの費用は取れません。S3、Lambda、Step Functions は、リソース単位のデータがないためです。複数のスタックを動かすときは、スタックごとにタグを付けて、コスト配分タグを有効にします。有効にした後、反映には時間がかかります。予算（AWS Budgets）やコストの異常検知は、導入する組織が設定します。このスタックは作りません
- 戻しの待ちの状態遷移は、`RestorePollMinutes` ごとに増えます。1 回の確認は 4 つの状態（`WaitRestore`、`HeadRestore`、`CheckRestore`、`RestoreStateChoice`）で、各状態が 1 遷移です（ステートマシンの定義から数えた値で、請求の測定ではありません）。ファイル 1 つあたりの待ちの遷移は、4 × 切り上げ（復元の所要時間 ÷ `RestorePollMinutes`）です。S3 Glacier Deep Archive の `Standard`（実測で最初のファイルが約 8 時間 21 分）を、既定の 30 分間隔で待つと、約 17 回の確認で約 67 遷移、5 分間隔だと約 101 回で約 401 遷移です。待ちが数時間以上の `tier` では、`RestorePollMinutes` を大きくします
- Access Point 経由の読み取りとコピーのリクエストにも、S3 のリクエストの料金がかかります。FSx for ONTAP の S3 Access Points の課金の条件は、[FSx for ONTAP の料金のページ](https://aws.amazon.com/fsx/netapp-ontap/pricing/) で確かめてください。1,000 ファイルの実行の件数は、「使用量」にあります
- 戻すときは、S3 Glacier の取り出しの料金、復元の要求の料金、一時的なコピーの保管（`days` 日）、待ちの状態遷移がかかります。クラスと `tier` ごとの単価は、[Amazon S3 の料金](https://aws.amazon.com/s3/pricing/) で確かめてください
- dry run のコピーも、アーカイブ用のクラスの保管料金と最小保管期間の対象です（[dry run の後始末](#dry-run-の後始末)）。`EnableArchiveVersioning=true` のときは、上書きと削除の版が残り続けます（古い版を期限切れにするルールは、このテンプレートにありません）

## ガバナンスに関する注記

> このコードは技術アーキテクチャガイダンスを提供します。法的・コンプライアンス・規制上の助言ではありません。組織は適格な専門家に相談してください。

- 整合性チェックの結果と承認は、人が最終判断をするための補助信号です。AI は使っていません
- 保持期間と不変性を満たす必要がある場合、このコードは対応していません。Object Lock などを使っていないので、権限があれば消せます
- 出力の分類: 台帳とマニフェストにはファイルのパス、大きさ、ハッシュ、属性が入ります。パスには個人の名前、患者や案件の識別子が入りうるため、出力の `data_classification` は既定で `RESTRICTED`（`shared/data_classification.py` の「限定されたアクセス」）です。元のデータの分類のほうが厳しいときは、パラメーター `DataClassification` でそちらに合わせてください。分類を決めるのは導入する組織です。ファイルの中身はアーカイブ用バケットに入るので、元のデータと同じ分類で扱ってください
- Human Review: 削除は、全件が人の承認を通ります。確信度による自動承認はありません。取り込みは何も削除せず、`requireApproval` の既定は `true` ですが、`"requireApproval": false` で承認なしに実行できます。既定では、起動した主体と承認した主体が同じなら削除しません。この比較は申告された値の比較で、主体の証明ではありません。事後の統制は CloudTrail の `userIdentity` です
- IAM: Access Point の `s3:DeleteObject` を持つのは `delete` 関数のロールだけ、Access Point への `s3:PutObject` を持つのは戻しのステートマシンと戻し用 Fargate のタスクロールだけです。アーカイブ用の Fargate のタスクはコピーするだけで、元のファイルを取り除す権限も上書きする権限も持ちません。台帳の項目を消す権限は誰にも与えていません。取り込みをデプロイしたときは、Access Point への `s3:PutObject` を持つ主体に取り込みのステートマシンのロールが加わります。取り込みは何も取り除きません。このスタックのどの関数も、アーカイブ用バケットのオブジェクトを削除する権限を持ちません。ただし、同じアカウントで `s3:DeleteObject` が許された他の主体は、コピーを削除できます。削除の直前に、`delete` 関数がコピーを読み直し、無い、または台帳と違う場合は、ボリュームのファイルを削除しません（`NOT_VERIFIED`）。バケットのオブジェクトを削除できる主体は、IAM のポリシー、サービスコントロールポリシー、バケットポリシーで、導入する組織が限ってください。バージョニング（`EnableArchiveVersioning`）は、上書きと削除を元に戻せる形にしますが、Object Lock ではなく、権限があればバージョンも消せます。
- 監査: 承認と削除は台帳（`approvedBy`、`approvedAt`、`requestedBy`、`deletedBy`、`deletedAt`）、`manifests/<runId>-approval.json`、Step Functions の実行履歴とログに残ります。CloudTrail に削除が残るのは、トレイルで S3 のデータイベントを有効にしたときだけです。承認と戻しの経路を確かめる確認（2026-11-28）では、`resources.type` に `AWS::S3::AccessPoint` を選んだトレイルに `DeleteObject` が 11 件残り、すべて `delete` 関数のロールでした
- コピーの数: 2 つ目のコピーを設定しないと、削除の後はアーカイブ用バケットのオブジェクトが唯一のコピーです。承認の通知はそのことを書きます
- 削除の要求（個人データの消去の要求など）が来たときに、ファイルの情報が残る場所です。このコードは、これらを自動では消しません。どれを消すか、いつ消すかは、導入する組織が決めます。この文書は、法務の判断ではありません

  | 場所 | 残る情報 | 残る期間 |
  |---|---|---|
  | アーカイブ用バケット（`EnableArchiveVersioning=true` のときは古い版も） | ファイルの中身 | 権限のある主体が消すまで |
  | 2 つ目のコピーのバケット | ファイルの中身 | 権限のある主体が消すまで |
  | 台帳（DynamoDB） | パス、大きさ、チェックサム、uid、gid、mode、mtime、atime、承認の記録 | 項目に期限（TTL）はなく、スタックを削除しても残る |
  | `manifests/` | パスを含む一覧、承認の記録、結果 | 権限のある主体が消すまで |
  | ボリュームのスナップショット、SnapMirror の宛先、ボリュームのバックアップ | 削除したファイルの中身 | それぞれの保持の設定による |
  | CloudTrail のデータイベント | キー名 | トレイルの設定による |
  | Step Functions の実行の履歴 | ファイルのキーを含む場合がある | 実行が閉じてから 90 日 |
  | 関数のログ | ファイルのキーを含む場合がある（`delete` 関数のログはキーの代わりに SHA-256 の先頭 12 桁を出す） | `LogRetentionInDays`（既定 90 日）。スタックの削除で消える |
  | アラームの履歴 | アラーム名と状態 | 30 日 |

- 台帳、`manifests/`、dry run のコピー、ログの保持期間は、記録を管理する人と先に決めます。決まるまで、台帳と `manifests/` は消しません
- アーカイブしたオブジェクトを廃棄するとき（S3 のライフサイクルなどで消すとき）は、このコードの承認の流れを通りません。廃棄の承認は、別に取ります。S3 のライフサイクルでバケットのオブジェクトを消すと、台帳は `DELETED` のままで、コピーがあるという記録を持ち続けます。その後に戻しを起動したときの動作は、測っていません

## 制約と未確認事項

- Access Point から別リージョンのバケットへの直接のコピーは `AccessDenied` でした（1 つの Access Point で 1 回）。2 つ目のコピーは同じリージョンのバケットだけを対象にしています
- UNIX スタイルのボリュームでの確認です。大きさと mtime を変えない内容の変更は ETag と大きさの確認で検出できません（「測定の記録」の「実機の通しで確かめた挙動」）。`chown` と `chmod` は、ETag も `LastModified` も変えませんでした（64 KiB のファイル、30 秒後も同じ、2026-12-06 UTC、1 回）。したがって、所有者とモードの変更も、ETag と大きさの確認では検出できません
- 属性の取得は、ディレクトリの一覧を使っています。1 ファイルのために親ディレクトリ全体を読むので、大きなディレクトリでは遅くなります
- アーカイブ用バケットのバージョニングは Object Lock ではありません。版は残りますが、権限があれば版も消せます
- 50 GiB を超えるファイルは既定で選びません。`allowOversize: true` で含めた場合、戻しでは S3 Glacier の復元を要求しますが Access Point へはコピーせず、台帳は `RESTORED_IN_BUCKET` になります。バケットのキーから直接ダウンロードします
- `requestedBy` と `approver` は申告です。主体の単位の分離は IAM と CloudTrail で確かめてください
- 取り込みは、1 つのスタックで 1 つの元のバケットだけを対象にします（`IngestSourceBucketName`）。1 回の実行は 1,000 件までで、一覧の `HeadObject` は 1 つの Lambda が行います。中断した実行を続ける仕組みはなく、同じ内容をもう一度取り込むときは新しい `runId` を使います。コピー済みのキーは `EXISTS` になります
- 取り込みで測っていないこと。理由の区分: 技術的に難しい、またはこの確認の範囲外。Fargate（5 GiB 超）のタスクのロールにも `kms:Decrypt` が要るか（SSE-KMS の元のバケット。理由: 範囲外）。S3 Glacier Deep Archive の `Standard` と `Bulk`、`MapConcurrency=1` の 5 ファイルの直列の待ち、SSE-KMS の元のバケットからの取り込みは、2026-12-10 に測りました（「追加の確認結果」）。S3 Glacier Flexible Retrieval の `Bulk` の復元の後のコピーは、測っていません（理由: 時間）。2026-12-07 の確認では測っていなかった次の 4 項目は、2026-12-08 に測りました（「変更後の版の実機の確認」）。コピーした内容が元と違うときの `INGEST_MISMATCH`（コピー先の Access Point のキーを書き換える処理を並走させて再現）、1,000 件の実行と `MapConcurrency` の変更、取り込みの承認記録に対する `tools/verify_approval_chain.py` の検証、`ApprovalSigning=false` での取り込み
- LDAP の UNIX ユーザー、OIDC、UNIX スタイルの監査で測っていないこと。理由の区分は、時間、範囲外、技術的に難しいのいずれかです。バインドありの LDAP、LDAP の応答の遅延（理由: 時間。測定は匿名で 1 台）。`MISCONFIGURED` への遷移（32 分 25 秒と 6 時間の停止では出なかった。6 時間より長い停止は、理由: 時間）。古い uid を保持している層の名前と、`vserver nfs credentials flush` の実行（理由: 時間。REST の呼び出しは `404`）。LDAP のユーザーの Access Point での ONTAP の監査（理由: 時間）。S3 Access Grants で FSx for ONTAP の Access Point を対象にする、ほかの指定の形（理由: 2 つの形が拒否されたので、これ以上は試していない）。LDAPS、STARTTLS、AD のユーザーを `UnixUser` にする構成、OIDC のグループによる絞り込みとトークンの期限切れ、SAML は、2026-12-10 に測りました（「追加の確認結果」）。
- 上書きしない確認と書き込みの間には、窓が残ります。FSx for ONTAP の S3 Access Points は条件付き書き込みに対応しないため（FSx for ONTAP User Guide の「Access point compatibility」の Limitations、2026-12-08 確認）、確認の後、書き込みの完了までに同名のファイルが作られると、上書きします。窓は、しきい値（既定 5 GiB）以下のファイルでは、確認から `CopyObject` の完了までです。それを超えるファイルでは、Fargate のタスクの確認から、複数パートのコピーが完了するまでです。窓の長さは、測っていません。戻す前にボリュームのスナップショットを取っておくと、上書きされた前の内容を、スナップショットから戻せます
- 取り除く前の確認の窓: Access Point の `DeleteObject` は条件付きの削除に対応していないため、`HeadObject` で確かめてから取り除くまでの間に書き換えられても、検出できません。この窓は API 呼び出し 1 往復分です
- 戻しと取り込みでは、NTFS の ACL と所有者を戻しません（「属性の付け直し」）。取り込んだファイルの ACL は、置き先の親からの継承で決まります（[取り込んだファイルへの権限と監査の適用](#取り込んだファイルへの権限と監査の適用)）
- 取り込みの対象に、表形式のデータのディレクトリを指定しないでください（除外のパターンがありません）。継続的な同期はできません（「取り込みの使い分け」）

## 測定の記録

このコードの動作は、単体テストと、AWS での実機の確認で確かめました。実機の確認は、2026-11-24 から 2026-12-10（UTC）まで、ap-northeast-1 の FSx for ONTAP（ONTAP 9.19.1P4D1。2026-12-08 の確認だけ、バージョンを記録していません。2026-12-09 の確認は 9.19.1P4D3）で行いました。2026-12-09 の確認は項目ごとに 3 回以上（回数を書いたものを除く）で、それ以外の各項目は 1 回ずつです。特に書かない限り、ファイルシステムは第 1 世代 `SINGLE_AZ_1`（128 MBps）です。第 2 世代の `MULTI_AZ_2`（384 MBps）は 1 回だけ使いました。AD に参加した SVM も 1 回だけです。対照にした、AD に参加していない SVM と同じファイルシステム（第 1 世代）に作りました（「実機の通しで確かめた挙動」の Active Directory の項目）。2026-12-09 の権限と監査の確認では、ワークグループの CIFS サーバーの SVM と AD 参加の SVM を、別のファイルシステム（どちらも第 1 世代 `SINGLE_AZ_1`）に作りました。LDAP、OIDC、UNIX の監査、復元待ちの確認は、さらに別のファイルシステム（第 1 世代 `SINGLE_AZ_1`、1,024 GiB、128 MBps）に作りました。結論は、(1) コピー、整合性チェック、承認、削除、戻し、取り込みの流れが通ったこと、(2) 承認のない削除、コピーの整合性チェックの不一致、承認待ちの間の書き換えは、ファイルを取り除かなかったこと、(3) 測っていない範囲は、「確認していないこと」と「制約と未確認事項」に書いたことです。数値の根拠が要るときは、次の折りたたみを開きます。

<details>
<summary>確認の一覧、手順ごとの結果、使用量、実機で確かめた挙動、署名と取り込みと権限と監査、LDAP と OIDC の確認結果（約 440 行）</summary>

### 確認の一覧

各項目の見出しの下に、環境と条件、確認した内容を書きます。環境は、断りのない限り、先頭の項目（前提にする AWS の動作の確認）と同じです。

#### 前提にする AWS の動作の確認（2026-11-24、2026-11-26）

条件: このコードが前提にする AWS の動作を実機で 1 回ずつ確認した（概要で挙げた比較資料に記録、2026-11-24 と 2026-11-26、ap-northeast-1、第 1 世代 `SINGLE_AZ_1`、ONTAP 9.19.1P4D1、UNIX スタイルのボリューム、Access Point のユーザーは UNIX root）

- `CopyObject` に `ChecksumAlgorithm=SHA256` を付けると、バケットの `ChecksumSHA256` が `FULL_OBJECT` でファイルの SHA-256 と一致した（8 MiB まで）。
- 5.5 GiB のマルチパートは SHA-256 が `COMPOSITE` になり、CRC64NVME は `FULL_OBJECT` で一致した。
- 古い ETag の `--copy-source-if-match` は `PreconditionFailed`。
- Access Point の `DeleteObject` は `If-Match` 非対応。
- Step Functions の SDK 統合で Access Point のエイリアスを `Bucket` に渡せた

#### 単体テストと構造のテスト

条件: このリポジトリで確認した

- moto を使った単体テストと、ステートマシンと IAM の構造のテスト。
- AWS には接続していません。
- [デプロイと運用の前提条件](#デプロイと運用の前提条件)の権限と設定は、テストで検査しています

#### 5.5 GiB を含む 7 ファイルの通し（2026-11-26）

条件: 5.5 GiB を含む 7 ファイルの通しで 1 回ずつ確認した（2026-11-26、ap-northeast-1、第 1 世代 `SINGLE_AZ_1`、ONTAP 9.19.1P4D1、UNIX スタイルのボリューム、Access Point のユーザーは UNIX root、`selection=ATIME`、`GLACIER`、7 ファイル）

- ONTAP REST API で、`accessed_time` による選択と、uid、gid、mode、mtime、atime の取得ができた。ルートはボリュームのルートで、パスの先頭にスラッシュを付けない。`unix_permissions` は `640` の整数で返った
- Distributed Map の `ItemReader` と `ResultWriter` が動いた
- Fargate が 5.5 GiB のマルチパートコピー（`CopySourceIfMatch` 付き）を行い、CRC64NVME が台帳と一致した
- Lambda が 5.3 GB（約 4.94 GiB）のハッシュを 69.8 秒で計算した（メモリ 2048 MB、使用 152 MB）
- 2 つ目のコピーが作られ、整合性チェックに通った
- 承認の後に、承認した 6 ファイルが `DELETED` になった
- 承認待ちの間に NFS で書き換えたファイルは `CHANGED` になり、取り除かれなかった
- 承認を拒否すると、何も取り除かれなかった
- `Expedited` の戻し（5.5 GiB を含む）が通り、戻した 6 ファイルの SHA-256 が一致した。7 ファイルのうち残る 1 ファイルは、書き換え済みで、削除も戻しもされていない
- `reapply.sh` で、uid、gid、mode、mtime が元の値に戻った

#### 除外と承認を確かめる通し（2026-11-26）

条件: 除外と承認を確かめる通しで 1 回ずつ確認した（2026-11-26、ap-northeast-1、第 1 世代 `SINGLE_AZ_1`、ONTAP 9.19.1P4D1、UNIX スタイルのボリューム、Access Point のユーザーは UNIX root、`GLACIER`、2 つ目のコピーあり。dry run は `selection=ATIME`、本番は `selection=MTIME` と ONTAP REST での属性取得。64 B から 1 MiB のファイルと 51 GiB の疎ファイル）

この通しは、5.5 GiB を含む 7 ファイルの通しで確かめていない項目を確かめました。

- `maxFiles=50` の選択で、64 B の 3 ファイルと 131,071 B の 1 ファイルが最小サイズで外れ、131,073 B は残った
- `*.vmdk` のファイルと、保全用に指定した接頭辞のファイルが、選択から外れた
- 51 GiB の疎ファイルが `SKIPPED_TOO_LARGE` として台帳に載り、コピーされなかった
- 使用済みの `runId` と、`requestedBy` のない本番の入力が、入力エラーで止まった
- 起動した主体と同じ ARN での承認が `APPROVAL_REFUSED` になり、何も取り除かれなかった
- `delete` 関数を承認なしで直接呼ぶと `NOT_APPROVED` になり、取り除かれなかった
- 別の主体の承認では 3 ファイルが取り除かれ、承認待ちに書き換えた 1 ファイルが `CHANGED` で残った
- 戻しの後の整合性チェックで、3 ファイルが `RESTORE_VERIFIED` になった
- アラームが、KMS で暗号化したトピックへ発行できた

#### 削除の関数の直接呼び出しの確認（2026-11-26）

条件: 直接呼び出しを確かめる確認で 1 回ずつ確認した（2026-11-26、同じアカウントの同じ Access Point、`selection=MTIME`、`GLACIER`、Fargate なし、256 KiB のファイル 8 つ、`MapConcurrency=1`）

- 承認の直後に実行を止めると、`APPROVED` の項目が残った。
- その項目への `delete` 関数の直接呼び出しは、別の実行の `claim` では `NOT_APPROVED`（`approval not current`）、止めた実行自身の ARN の `claim` でも `NOT_APPROVED`（`claiming execution is not running`）で、どちらも取り除かれなかった。
- `reconcile` は残った項目を `VERIFIED` に戻した。
- 実行中の実行の通常の削除では、承認した項目がすべて `DELETED` になった。
- 承認の後と拒否の後に、タスクトークンのパラメーターが消えていた。
- トークンは、スタックの KMS キーで暗号化されていた

#### 承認と戻しの経路の確認（2026-11-28）

条件: 承認と戻しの経路を確かめる確認で 1 回ずつ確認した（2026-11-28、ap-northeast-1、第 1 世代 `SINGLE_AZ_1`、ONTAP 9.19.1P4D1、UNIX スタイルのボリューム、Access Point のユーザーは UNIX root、`GLACIER`、2 つ目のコピーあり、Fargate あり、`ApprovalTimeoutHours=1`、`ApprovalValidityHours=1`、`ApprovalAlarmHours=1`）

- 承認専用の一時の IAM ロールで承認すると、3 ファイル（5.5 GiB を含む）が `DELETED` になった。
- 起動した主体と同じ主体の承認は `APPROVAL_REFUSED` だった。
- CloudTrail では、`SendTaskSuccess`（管理イベント）の `userIdentity` が、受理した承認では承認用のロール、拒否した承認では起動した主体だった。
- `DeleteObject`（`resources.type` が `AWS::S3::AccessPoint` のデータイベントのトレイル）は 11 件とも `delete` 関数のロールで、`resources` に `AWS::FSx::Volume`、`AWS::S3::AccessPoint`、`AWS::S3::Object` が入った。
- 5.5 GiB のファイルの戻しは、Fargate のタスクがコピーと戻した後の整合性チェックを行い、`RESTORE_VERIFIED` になった（SHA-256 は事前に NFS で記録した値と一致）。
- 実行中の実行の `claim` での削除の再試行は、既に消えたファイルを `DELETED`（`already gone on retry`）にした。
- `COMPLETED_WITH_ERRORS` で終わった実行を `"resume": true` で起動すると、`reconcile` が消えていた 1 件を `DELETED`、残っていた 1 件を `VERIFIED` にし、承認の後にその 1 件が取り除かれた。
- 承認から 1 時間を過ぎた `APPROVED` の項目は、実行中の実行の `claim` でも `NOT_APPROVED`（`approval not current`）で、承認時刻を直前にした対照は `DELETED` だった。
- 承認待ちが約 69 分続くと `ApprovalPendingAlarm` が `ALARM` になり、通知が届いた。
- 消えたパスに NFS で別のファイルを置いてから戻すと `EXISTS` で、NFS のファイルの SHA-256 は変わらなかった。
- アーカイブ用バケットのコピーを別の内容の版に差し替えて戻すと `RESTORE_MISMATCH` になり、`RestoreMismatchAlarm` が `ALARM` になった。
- 元の版を最新に戻して `"retryMismatched": true` で戻すと `RESTORE_VERIFIED` になった。
- `touch -d` で atime を 2020 年にした 12 秒後と約 5 分後の `selection=ATIME` の dry run は、どちらも 2 ファイルを選んだ

#### 承認の署名の確認（2026-11-29）

条件: 承認の署名を確かめる確認で 1 回ずつ確認した（2026-11-29、ap-northeast-1、第 1 世代 `SINGLE_AZ_1`、ONTAP 9.19.1P4D1、UNIX スタイルのボリューム、Access Point のユーザーは UNIX root、`selection=MTIME`、`GLACIER`、2 つ目のコピーなし、Fargate なし、256 KiB のファイル、`ApprovalSigning=true`）

- 署名した承認の記録の作成、削除の前の検証、監査ツールの実行、CloudTrail との突き合わせを確かめた。結果は「[承認の署名の確認結果](#承認の署名の確認結果)」にある

#### 追加の確認（2026-11-29〜2026-11-30 UTC）

条件: 追加の確認で 1 回ずつ確認した（2026-11-29〜2026-11-30 UTC、断りのない限りap-northeast-1、第 1 世代 `SINGLE_AZ_1`、ONTAP 9.19.1P4D1、UNIX スタイルのボリューム、Access Point のユーザーは UNIX root、`GLACIER`、`ApprovalSigning=true`、`ApprovalTimeoutHours=1`、断りのない限り `MapConcurrency=1`）

- 承認待ちが `States.Timeout` で終わることと、`watchdog` 関数が残ったタスクトークンを削除することを確かめた
- `Standard` と `Bulk` の戻しの待ち時間を測った
- 256 KiB のファイル 1,000 個の実行を、`MapConcurrency` 1 と 10 で測った
- ボリュームのスナップショットから、削除済みファイルを読めること、削除の後に戻る容量を確かめた
- `touch -a` の約 10 秒後に `selection=ATIME` の dry run を 10 回回し、選ばれるかを確かめた
- 署名した記録と、台帳の連鎖の先頭を、差し替え、復元、削除して、検知を確かめた
- 第 2 世代 Multi-AZ、root 以外の UNIX ユーザー、ローカルの Windows ユーザーを使う NTFS スタイルのボリュームで、アーカイブ、削除、戻しの結果を確かめた
- Access Point からバケットへ、51 GiB のファイルをコピーした
- 結果は、以下の各節と「[承認の署名の確認結果](#承認の署名の確認結果)」にある

#### 設定を変えた確認（2026-12-06 UTC）

条件: 1 回ずつ確認した（2026-12-06 UTC。環境は先頭の項目と同じで、ファイルシステムは 128 MBps、断りのない限り `ApprovalSigning=true`）

- Access Point にポリシーを付けない状態で、同じアカウントのスタックの IAM ロールだけで、承認から削除まで通った（256 KiB のファイル 2 つ、`DEEP_ARCHIVE`）
- S3 Glacier Deep Archive に置いた 256 KiB のファイル 2 つを、`Standard`、`MapConcurrency` 4 で戻した。どちらも `RESTORE_VERIFIED`（NFS で読んだ SHA-256 が台帳と一致）で、所有者 0:1、モード 644、結果 `COMPLETED` だった
- 2 GiB のファイル 4 つの dry run（`GLACIER`）を `MapConcurrency` 4 と 1 で回し、同じボリュームへの NFSv3 のプローブのレイテンシを測った
- SnapMirror の宛先（同じ SVM 内、`MirrorAllSnapshots`）から戻せることと、削除済みファイルが宛先に残る期間を確かめた
- Active Directory に参加した SVM（AWS Managed Microsoft AD、NTFS スタイルのボリューム）で、アーカイブから戻しまで通ることと、ドメインコントローラーに届かないときのエラーを確かめた
- `allowOversize: true` で、51 GiB のファイルの選択、ハッシュ計算、コピー、承認後の削除が通った
- 2026-11-30 UTC の 1,000 ファイルの 2 回の実行の請求を、Cost Explorer で読んだ
- 結果は、以下の各節にある

#### 取り込み処理の確認（2026-12-07 UTC）

条件: 1 回ずつ確認した（2026-12-07 UTC。環境は先頭の項目と同じで、ファイルシステムは 128 MBps、この確認のために作った新しい UNIX スタイルのボリューム、`ApprovalSigning=true`、`RestorePollMinutes=1`）

- S3 Standard の 64 B と 1 MiB を、承認なしと承認ありで取り込んだ
- 承認の拒否、起動者自身の承認、承認の時間切れのどれでも、何もコピーされなかった
- S3 Glacier Flexible Retrieval の 256 KiB を、`Expedited` で取り込んだ
- Access Point に同じキーがあるとき、`EXISTS` になり上書きされなかった
- POSIX メタデータの付いたオブジェクトを取り込み、NFS で `reapply.sh` を実行した
- 複数パートの SHA-256（全体の値として使えない）で置いた 10 MiB を取り込んだ
- 50 GiB 超（約 50.8 GiB）と、Fargate を使う 5 GiB 超（約 5.08 GiB）のオブジェクトを取り込んだ
- 結果は「[取り込みの確認結果](#取り込みの確認結果)」にある

#### 変更後の版の実機の確認（2026-12-08 UTC）

条件: 1 回ずつ確認した（2026-12-08 UTC、ap-northeast-1、第 1 世代 `SINGLE_AZ_1`（128 MBps）、UNIX スタイルのボリューム、Access Point のユーザーは UNIX root。ONTAP のバージョンは、この確認では記録していません。起動者のロールと承認者のロールを分け、別のセッションで引き受けて使い、`RequireSeparateApprover=true`、`ApprovalSigning=true`、`ApprovalValidityHours=24`。デプロイした版は、後述の欠陥を直す前のコードです）

- 承認から削除までの通し、`NOT_VERIFIED`、`MANIFEST_CHANGED`、署名ありの `resume` を、アーカイブ処理で確かめた
- 戻しの `EXISTS` と `FAILED`、`RestorePollMinutes=1` の拒否を、戻しの処理で確かめた
- 取り込みの署名の失敗、署名なし、承認の期限切れ（承認時刻の書き換えで再現）、1,000 件、`INGEST_MISMATCH` を、取り込み処理で確かめた
- 監査ツールを、連鎖の全体と、並列の承認に対して実行した
- ATIME の更新と、ONTAP のファイル一覧に現れるまでの遅れ、`chown` と `chmod` の後の ETag、バージョニングを有効にしたバケットでの古い版のクラスを確かめた
- 取り込みで、S3 Glacier Flexible Retrieval の `Standard` の復元が終わるまでの時間を、`MapConcurrency` 1 と 4 で測った。5 ファイルずつ、`ApprovalValidityHours=24`。どちらの実行も、検証の途中で `ApprovalSigning` を切り替えていたため、復元の後のコピーは全ファイルが署名の確認で拒否された
- 結果は「[変更後の版の確認結果](#変更後の版の確認結果)」にある

#### 取り込んだファイルへの権限と監査の確認（2026-12-09 UTC）

条件: ap-northeast-1、ONTAP 9.19.1P4D3、第 1 世代 `SINGLE_AZ_1`（1,024 GiB、128 MBps）、NTFS スタイルのボリューム、Access Point のユーザーは WINDOWS。ワークグループの CIFS サーバーの SVM と、AD 参加の SVM は、別のファイルシステム。Windows のクライアントは Windows Server 2022（t3.large）。項目ごとに 3 回以上（回数を書いたものを除く）

- `CopyObject`（対照は `PutObject`）で取り込んだファイルの所有者と ACL を、Windows と ONTAP REST で読んだ
- 親に先に ACL を付けて取り込み、新しいファイルとディレクトリの ACL を読んだ。Access Point のユーザーを親の ACL に入れない対照も取り込んだ
- 許可されたユーザーと許可されていないユーザーが、SMB で同じファイルを開けるかを、同じ実行で確かめた
- ONTAP の監査を有効にし、SACL を付けた親と付けない親（対照）で、S3 の経路と SMB の経路の記録を読んだ
- CloudTrail のデータイベントを、配信先の S3 から読んだ
- POSIX メタデータ付きのオブジェクトを取り込んだ
- ワークグループで、取り込みのステートマシンを 5 ファイルで 1 回通した。AD 参加で、ドメインコントローラーへの到達不能を 1 回作った
- 結果は「[権限と監査の確認結果](#権限と監査の確認結果)」にある

### 通しの環境と手順ごとの結果

環境は ap-northeast-1、FSx for ONTAP の第 1 世代 `SINGLE_AZ_1`、ONTAP 9.19.1P4D1、UNIX セキュリティスタイルのボリューム、Access Point のファイルシステムユーザーは UNIX root です。実行日は 2026-11-26（時刻は日本時間）、各手順は 1 回だけ実行しました。構成は `selection=ATIME`、`GLACIER`、2 つ目のコピーあり、Fargate は arm64 の 2 vCPU と 8 GiB です。データは小さい 6 ファイル（64 B が 3 つ、8 MiB が 3 つ。所有者 1234:5678、モード 640、mtime と atime は 2020-01-02）と、5,905,580,032 B のファイル 1 つです。

| 手順 | 結果 | 所要 |
|---|---|---|
| 1. デプロイ | 成功 | |
| 2. dry run（`dryRun=true`） | 成功。7 ファイルとも `VERIFIED`（SHA-256 一致 6、CRC64NVME 一致 1）、2 つ目のコピーも `VERIFIED`。削除 0 バイトで、NFS では 7 ファイルとも残った | 244 秒（承認の待ち約 70 秒を含む） |
| 3. 承認待ちの間の書き換え | NFS で 1 ファイルを同じ大きさのまま 4 KiB 上書き（mtime は更新）。承認後に `CHANGED`（ETag または大きさの不一致）になり、取り除かれなかった | |
| 4. 本番（`dryRun=false`）と承認 | 6 ファイルが `DELETED`、1 ファイルが `CHANGED`。`bytesDeleted` は 5,922,357,440。NFS では 6 ファイルが取り除かれ、書き換えた 1 ファイルだけが残った | 310 秒（承認要求まで 172 秒、承認から完了まで約 6 秒） |
| 5. 戻し（`tier=Expedited`、`days=1`） | 6 ファイルが `RESTORED`（5.5 GiB を含む）。SHA-256 は 6 ファイルとも手順 1 の前に NFS で記録した値と一致。`CHANGED` の 1 ファイルは対象外 | 287 秒（小さい 5 ファイルは約 2.5 分、5.5 GiB の Fargate コピーは 2 分 38 秒） |
| 6. 承認の拒否（`send-task-failure`） | 実行は `REJECTED_OR_TIMED_OUT` で終わり、3 ファイルは `VERIFIED` のまま。`deletedBy` は空で、NFS では 3 ファイルとも残った | 16 秒 |
| 追加: Lambda で 5.3 GB（約 4.94 GiB）のハッシュ | `VERIFIED`（SHA-256 が NFS の値と一致）、2 つ目のコピーも `VERIFIED` | `record` 関数 69.8 秒（メモリ 2048 MB 設定、使用 152 MB） |
| 追加: 復元要求の二重投入 | 2 回目は HTTP 409 `RestoreAlreadyInProgress`。Step Functions の SDK 統合は `S3.S3Exception` で返す | |

撤去は全リソースを消し、読み戻して確認しました。

### 使用量（1 回の実行。請求額ではない）

| 実行 | ファイル数 | 所要 | 状態遷移（親 + 子 Map 実行） | Fargate タスク |
|---|---|---|---|---|
| dry run | 7 | 244 秒 | 12 + 107 = 119 | 2 回（ハッシュとコピー 96 秒、2 つ目のコピー 35 秒） |
| 本番 | 7 | 310 秒 | 13 + 114 = 127 | 2 回（94 秒、35 秒） |
| 戻し | 6 | 287 秒 | 4 + 103 = 107 | 1 回（156 秒） |
| 拒否 | 3 | 16 秒 | 10 + 45 = 55 | 0 回 |

- Lambda の実行時間の合計（CloudWatch。失敗した実行を含み、4.94 GiB の実行は含まない）: `select` 13 回で 5.9 秒、`ontap_rest` 11 回で 13.4 秒（失敗 2 回）、`record` 17 回で 11.7 秒、`ledger` 34 回で 9.1 秒、`approval` 6 回で 4.3 秒、`delete` 7 回で 5.6 秒、`summarize` 5 回で 5.1 秒、`restore` 26 回で 9.2 秒
- Fargate は 5 タスクで合計約 416 秒（2 vCPU、8 GiB、arm64）。DynamoDB（オンデマンド）は読み取り 68.5 RCU、書き込み 74 WCU（全実行の合計）。この表の戻しの Fargate の秒数（156 秒）と、手順の表の 5.5 GiB のコピーの所要（2 分 38 秒）は 2 秒ずれています。それぞれの値の取り方を記録していないので、どちらが正しいかは決められません
- S3 のリクエスト数は、下の 1,000 ファイルの 2 回の実行だけ測りました。それ以外の実行は測っていません（リクエストメトリクスを有効にしていません）

除外と承認を確かめる通し（2026-11-26、小さいファイル、2 つ目のコピーあり、`MapConcurrency=2`）の状態遷移は次のとおりです。1 回ずつの値で、ファイルの大きさと経路で変わります。

| 実行 | 対象のファイル | 所要 | 状態遷移（親 + 子 Map 実行） | 1 ファイルあたり |
|---|---|---|---|---|
| dry run | 4 | 66 秒（承認の待ち約 20 秒を含む） | 12 + 60 = 72 | 18 |
| 本番（3 件削除、1 件 `CHANGED`） | 4 | 45 秒（承認の待ちを含む） | 14 + 64 = 78 | 19.5 |
| 戻し（Expedited、整合性チェックつき、1 件は `EXISTS`） | 4 | 192 秒 | 4 + 52 = 56 | 14 |

256 KiB のファイル 1,000 個、承認を含む本番の実行（2026-11-29〜2026-11-30 UTC、`selection=MTIME`、`GLACIER`）。設定ごとに 1 回です。

| `MapConcurrency` | 開始から承認の依頼まで | 全体の所要 |
|---|---|---|
| 1 | 36 分 | 69 分 10 秒 |
| 10 | 3 分 37 秒 | 7 分 7 秒 |

1 回の実行あたり、Lambda の呼び出しは `record`、`ledger`、`delete` が各 1,000 回でした。Access Point の CloudTrail データイベントは、`GetObject` 2,000、`HeadObject` 3,000（`MapConcurrency` 10 の実行は 2,997。数えた時点で届いていないログファイルがありました）、`DeleteObject` 1,000、`CopyObject` 1,000（コピー元として）、`ListObjects` 2 です。アーカイブ用バケットのリクエストメトリクスは、PUT が約 1,012、HEAD が 1,010〜1,142、GET が 1,007 でした。請求額は「費用の見積もり」にあります。`MapConcurrency` 10 の測定は 256 KiB のファイルです。大きいファイルを高い並列度で読んだ結果は「Performance Considerations」にあります。

### 実機の通しで確かめた挙動

このコードの設計で前提にしている挙動です。

- `selection=ATIME` では、このコード自身の読み取りが `accessed_time` を更新します（dry run の後に NFS で読んだ atime が、実行時刻になっていました。2026-11-26、1 回）。`dryRun=true` で一度回すと、ハッシュ計算の読み取りでファイルの atime が実行時刻になり、同じ入力で `dryRun=false` を回しても選ばれないことがあります。0 件で終了したのは、2026-11-26 の 2 回です（dry run の直後に同じ入力で回した本番と、`touch -d` で atime を戻した約 10 秒後の実行）。別の 7 ファイルの通しでは、dry run の後に atime を戻した記録がないまま、直後の本番が 7 ファイルを選びました。原因は特定していません。dry run の直後に同じ候補で本番を回すなら `selection=MTIME` を使ってください（`LastModified` は読み取りで変わりません）。`touch -a` の約 10 秒後に `selection=ATIME` の dry run を回す確認は、10 回中 10 回とも 2 ファイルを選びました（0 件だった 2 回は、どちらも再現しませんでした）。dry run のコピーもファイルを読むので、atime は読んだ時刻になります。2026-12-08 の測定では、dry run の後の再選択が 0 件になる条件を、3 回中 3 回再現しました（「処理の流れ」の `selection=ATIME` の説明）。上の 2026-11-26 の 0 件のうち、dry run の直後の本番は同じ条件ですが、7 ファイルの通しで同じ条件の本番が 7 件選んだ違いは説明できていません
- ETag について、公式の記述とこの環境の測定は次のとおりです。公式のページ（[Access point compatibility](https://docs.aws.amazon.com/fsx/latest/ONTAPGuide/access-points-for-fsxn-object-api-support.html)、2026-11-26 閲覧）は "The ETag reflects changes only to the contents of an object, not its metadata" と書いています。この環境の 1 回の測定では、同じ大きさと同じ mtime を持つ内容の違うファイル 3 つが、同じ ETag を返しました。したがって、このコードは、大きさと mtime が変わらない内容の変更は、取り除く前の ETag と大きさの確認で見つからないものとして扱います。承認待ちの間に大きさが同じまま mtime が更新された書き換えは検出されました（5.5 GiB を含む 7 ファイルの通しの手順 3、除外と承認を確かめる通しの本番）
- Access Point 経由で最後のファイルを取り除くと、空になった親ディレクトリも消えます（除外と承認を確かめる通しで確認）。戻しの `CopyObject` が親ディレクトリを作り直します
- 戻したファイルの所有者は 0:1、モードは 644、更新時刻は戻した時刻でした。NFS でボリュームをマウントしたホストで、生成された `reapply.sh` を root として実行すると、元の uid、gid、mode、mtime（1234:5678、640、2020-01-02 03:04:05）に戻り、内容の SHA-256 は変わりませんでした
- 戻しのステートマシンは、`CHANGED` で残ったファイルにもアーカイブ用バケットのコピーがあれば対象に選びます。Access Point に同じキーがあれば `EXISTS` で上書きしません（除外と承認を確かめる通しの戻しで 1 件を確認）
- 戻しの 5.5 GiB は `Expedited` の要求が受け付けられ、完了も約 4 分以内でした
- 承認されなかった実行は、`ApprovalTimeoutHours=1` で承認待ちが 1 時間 0 分 11 秒後に `States.Timeout` で終わり、拒否の `summarize` に進んで `SUCCEEDED` で終わりました。項目は `VERIFIED` のまま、ファイルはボリュームに残り、タスクトークンのパラメーターは `summarize` が削除していました
- 承認待ちの間に止めた実行は、タスクトークンを残しました。`watchdog` 関数は、保存から 2 時間 14 分後（承認のタイムアウト 1 時間に 1 時間を足した時間、スケジュールは 15 分ごと）にそれを削除しました。CloudTrail の `DeleteParameter` イベント（`watchdog` 関数のロールによる）で確認しました
- 削除の前にボリュームのスナップショットを取っておくと、削除したファイルは NFS では `.snapshot/<name>/<path>`、Access Point ではキー `.snapshot/<name>/<path>` で読めました。NFS で `cp -p` を使って戻すと、所有者、モード、mtime が残りました。Access Point 経由で `.snapshot/...` のキーから `CopyObject` で戻すと、所有者は Access Point のユーザー（0:1、644）、mtime はコピーの時刻になりました。SHA-256 はどちらも一致しました。
- ファイルを書いた後に取ったスナップショットがなければ、1 GiB のファイルを取り除くと容量は 10 秒以内に戻りました。そのスナップショットがあると、スナップショットの使用量は 1,253 MiB で、スナップショット用の予約 1,024 MiB を超え、約 229 MiB がボリュームの使用量に食い込みました。約 240 MiB の使用量が残ったことと合います
- Access Point のファイルシステムユーザーが root 以外の UNIX ユーザー（`pcuser`、uid 65534）の場合、そのユーザーが所有するディレクトリのファイルは取り除かれました。root が所有する 755 のディレクトリでは、コピーはできましたが `DeleteObject` が `AccessDenied` になり、項目は `DELETING` のまま、実行は `SUCCEEDED` で終わって `summarize` の結果は `COMPLETED_WITH_ERRORS`、ファイルは残りました
- 第 2 世代の Multi-AZ（`MULTI_AZ_2`、HA ペア 1 組、384 MBps、ONTAP 9.19.1P4D1）では、3 ファイルのアーカイブ、承認、削除、`Expedited` の戻しが通り、`RESTORE_VERIFIED` になりました。NTFS スタイルのボリューム（Active Directory に参加していないワークグループの CIFS サーバーのローカル Windows ユーザーを使う Access Point）では、3 ファイルのアーカイブ、削除、`Expedited` の戻しが通り、SHA-256 は元のファイルと一致しました。
- 51 GiB（54,760,833,024 B）のファイルを、Access Point から汎用バケットへ `aws s3 cp` でコピーしました（8 MiB の `UploadPartCopy` 6,528 パートのマルチパートコピー）。3 分 9 秒で、クライアントの NIC を通ったのは 25 MB、コピーの SHA-256 は一致しました。このコード自体を通した確認ではありません。このコードは `allowOversize` がなければ 50 GiB を超えるファイルを除外します
- Access Point にポリシーがなくても（`NoSuchAccessPointPolicy`）、同じアカウントでは、スタックの IAM ロールだけで承認、選択、コピー、`HeadObject`、削除が通りました（256 KiB のファイル 2 つ、`DEEP_ARCHIVE`、2026-12-06 UTC、1 回）。したがって `tools/render_access_point_policy.py` が作るポリシーは、同じアカウントの中では必須ではなく、権限を絞る追加の制限です
- SnapMirror の宛先（同じ SVM 内、ポリシー `MirrorAllSnapshots`、DP ボリューム）。このコードが 3 ファイルを削除した後も、次の更新までは宛先にその 3 ファイルが残りました。NFS の `cp -p` で戻すと、所有者、モード、mtime が残り、SHA-256 は一致しました。1 回更新した後は、削除したファイルは宛先のアクティブファイルシステムにありませんでした。直前の SnapMirror スナップショットにはあり、新しいスナップショットにはありませんでした。観測は、ここまでの 2 つです（1 回）。更新を 2 回以上行った後の状態と、保持するポリシーでの動作は、測っていません。取り除いたファイルを宛先に残し続けるには、そのファイルを含むスナップショットを残す仕組み（ソース側で残すスナップショットなど）が要ると考えています（未確認）
- Active Directory に参加した SVM（AWS Managed Microsoft AD、`FileSystemAdministratorsGroup` は "Domain Admins"、中間の OU あり、NTFS スタイルのボリューム、Access Point のユーザーはドメインユーザー）で、3 ファイルのアーカイブ、承認、削除、`Expedited` の戻しが通り、`RESTORE_VERIFIED` になって SHA-256 は一致しました。ディレクトリのコントローラーのセキュリティグループの受信規則をすべて取り消してドメインコントローラーに届かなくすると、約 3〜5 分は操作が通り続け、その後はその Access Point への `ListObjectsV2`、`GetObject`、`PutObject` が `AccessDenied` ではなく `InvalidBucketState`（"The request is not valid for the current state of the bucket"）で失敗し、`HeadBucket` は成功と `409 Conflict` を交互に返しました。AD に参加していない同じファイルシステムの SVM の Access Point は動き続けました（対照）。規則を戻すと 5 分以内に回復しました。1 つのセッションで 2 回観測しました（ONTAP 9.19.1P4D1）
- `allowOversize: true` で、51 GiB（54,760,833,024 B）のファイルをこのコードに通しました（Fargate arm64、2 vCPU、8 GiB、`GLACIER`）。選択、ハッシュ計算、コピーは Fargate で行われ、開始から承認の依頼まで 13 分でした。台帳の SHA-256 は NFS で計算した値と一致し、アーカイブ用バケットのオブジェクトは同じ長さで CRC64NVME を持ち、承認の後に `DELETED` になりました（1 回）。このファイルを `Standard`（`GLACIER`）で戻すと、要求から戻しの完了まで約 3 時間 5 分でした（1 回）

#### LDAP の UNIX ユーザー、UNIX ボリュームの監査、復元待ち、OIDC の確認（2026-12-09 UTC）
条件: ap-northeast-1、ONTAP 9.19.1P4D3、第 1 世代 `SINGLE_AZ_1`（1,024 GiB、128 MBps）、UNIX スタイルのボリューム（Access Point の既定のユーザーは root）と NTFS スタイルのボリューム（ワークグループの CIFS サーバー）。クライアントは Amazon Linux 2023（t3.large）。LDAP のサーバーは Ubuntu 24.04 の t3.small、OpenLDAP 2.6.10、平文、匿名。項目ごとの回数は、結果の表に書いた
- LDAP の UNIX ユーザーを `UnixUser` にした Access Point の作成、所有者、モード、LDAP のサーバーの停止、`uidNumber` の変更を確かめた
- UNIX スタイルのボリュームに NFSv4 の監査 ACE を付け、S3 と NFS の操作の ONTAP の監査の記録を読んだ
- S3 Glacier Flexible Retrieval の `Standard` の復元を待つ取り込みを、`ApprovalValidityHours` が 1 と 24 のスタックで、5 ファイルずつ確かめた
- NTFS スタイルのボリュームへ 1,000 件を取り込んだ
- Amazon Cognito を IdP にした OIDC の ID で、ロールの引き受け、Access Point のポリシー、CloudTrail、ファイル側の記録を確かめた。S3 Access Grants を試した
- 結果は「[LDAP、OIDC、UNIX の監査、復元待ちの確認結果](#ldapoidcunix-の監査復元待ちの確認結果)」にある

#### 追加の確認（2026-12-09〜2026-12-10 UTC）

条件: ap-northeast-1、ONTAP 9.19.1P4D3、第 1 世代 `SINGLE_AZ_1`（1,024 GiB、128 MBps）。項目ごとの回数は、「[追加の確認結果](#追加の確認結果)」と各小節に書きました。AD 参加の SVM の確認は、別のファイルシステム（同じ構成）に作りました

- S3 Glacier Deep Archive の `Standard` と `Bulk`、S3 Glacier Flexible Retrieval の `Standard`（`MapConcurrency=1` の直列）の復元を待つ取り込みを、5 ファイルずつ確かめた
- SSE-KMS で暗号化した取り込み元バケットからの取り込みを、ロールの権限を変えながら確かめた
- LDAP の `uidNumber` の変更と、ONTAP の `unix-user` のキャッシュ、LDAPS と STARTTLS、OIDC のグループによる絞り込み、トークンの期限切れ、SAML 2.0 を確かめた
- AD 参加の SVM で、取り込んだファイルの所有者と ACL、UNIX の Access Point に AD の名前を使う構成、Kerberos の NFS、継承を切った親への 1,000 件を確かめた
- 取り込みの 10 ケース（承認なし、承認あり、拒否、同じ主体の承認、時間切れ、`Expedited`、既存のキー、POSIX メタデータ、50 GiB 超、Fargate）を、各 3 回測り直した

### 確認していないこと

- S3 の HTTP 503 `SlowDown` を受けたときの再試行（実機では起きていません）。S3 のサービスモデルに `SlowDown` のエラーの型はなく、実機で見たモデルにない 2 つのエラー（409 の復元の二重投入と 412 の前提条件の不一致）はどちらも `S3.S3Exception` で返りました。そのため、S3 の SDK 統合のタスクは `S3.SlowDownException` と並べて `S3.S3Exception` も再試行します（412 も最大 3 回再試行してから、ファイルの `CHANGED` になります）。理由の区分: 技術的に難しい（意図して起こせない）
- `kms:Verify` のスロットリング。理由の区分: 技術的に難しい（KMS のクォータを超えるリクエスト率が要る）
- このコード自身の SMB の利用。理由の区分: 範囲外（このコードは SMB を使わない）。取り込んだファイルの ACL を確かめるために Windows から SMB で開く確認は、2026-12-09 に行いました（「権限と監査の確認結果」）
- SNS と Parameter Store 以外の承認の経路。理由の区分: 範囲外（このコードが実装していない）
- ワークグループのローカルグループを ACL に使う構成、EVTX 形式の監査ログ、ONTAP の CLI（`vserver security file-directory ntfs sacl`）での SACL の付け方。理由の区分: 範囲外（2026-12-09 の NTFS の確認は、ローカルユーザー、XML 形式、REST と SMB に絞った）
- LDAP のユーザーの Access Point に対する ONTAP の監査。理由の区分: 時間（UNIX スタイルの監査は、root とローカルの UNIX ユーザーの Access Point で測った）
- NFS で `reapply.sh` を実行したときの NTFS ボリュームの挙動。理由の区分: 範囲外（書き込みの経路が NFS の root で、NTFS の所有者に及ぼす影響は別の問い）
- `RequireSeparateApprover=true` の取り込みでの NTFS の確認、5 GiB を超えるファイルと Fargate の経路の NTFS の確認、1 MiB 以上のオブジェクトの取り込みの NTFS の確認。理由の区分: 時間（起動者と承認者のロールの作成を省いた。AD 参加の確認のオブジェクトは 21 バイト）
- SAML と OIDC の追加の項目: IdP のメタデータの証明書の更新、SAML の暗号化、OIDC のトークンの無効化（`GlobalSignOut`）の後の引き受け済みセッション、IAM の OIDC の `aud` を分ける設計。理由の区分: 範囲外。SAML の `SubjectConfirmationData` の `NotOnOrAfter`（1 分）と `Conditions`（5 分）のどちらが有効か。理由の区分: 時間
- LDAP の TLS: 証明書の期限切れ（理由の区分: 技術的に難しい。OpenSSL 3.0 の `x509 -req` で過去の期限の証明書を作れない）、LDAP サーバーが複数ある場合、LDAPS の手順の仕様（理由の区分: 時間）
- AD 参加の SVM の取り込み: 1 MiB 以上のオブジェクト、継承を切った親から `Everyone` を後で外す操作（理由の区分: 範囲外）。Kerberos のチケットの期限切れまで待つ測定、NFSv4 の Kerberos の監査イベント（出なかったが、監査のイベント種別を絞った可能性を確認していない）、`sec=sys` のマウント失敗の切り分け（理由の区分: 時間）
- 復元待ちの取り込み: 各ファイルの復元が何分で終わったか、`Bulk` の完了の分単位の時刻（理由の区分: 時間。ポーリングの記録が一部欠けた）、S3 Glacier Flexible Retrieval の `Bulk` の復元の後のコピー（理由の区分: 時間）、SSE-KMS の取り込み元での Fargate のタスクのロールの権限、5 GiB を超える Fargate の複数並列の上限（理由の区分: 範囲外）

### 取り込みの確認結果

環境は 2026-12-07（UTC）、ap-northeast-1、第 1 世代 `SINGLE_AZ_1`（128 MBps）、ONTAP 9.19.1P4D1、この確認のために作った UNIX スタイルのボリューム（Access Point のユーザーは UNIX root）、`ApprovalSigning=true`、`ApprovalTimeoutHours=1`、`RestorePollMinutes=1`、`MapConcurrency=1` です。Fargate は arm64 の 2 vCPU と 8 GiB です。各ケースは 1 回だけ実行しました。所要は Step Functions の実行履歴の時刻です。

| ケース | 結果 | 所要 |
|---|---|---|
| `requireApproval: false`、S3 Standard の 64 B と 1 MiB | 2 件とも `INGEST_VERIFIED`。期待値は元の CRC64NVME。NFS で読んだ SHA-256 は元のファイルと一致 | 実行全体 9.3 秒（ファイルごとに 1.9 秒と 2.4 秒） |
| 同じ 2 件を `requireApproval` を省いて（既定の `true`） | 承認待ちの間、Access Point の置き先は 0 件で、台帳は `INGEST_LISTED`。起動の 27 秒後に承認し、2 件とも `INGEST_VERIFIED` | 実行全体 38.1 秒（承認の記録 2.2 秒、コピーと整合性チェック 7.4 秒） |
| 承認の拒否（`send-task-failure`） | `REJECTED_OR_TIMED_OUT`。Access Point は 0 件、台帳は `INGEST_LISTED` のまま | 拒否から終了まで 0.7 秒 |
| 起動者として申告した主体と同じ主体の承認 | `APPROVAL_REFUSED`。Access Point は 0 件、台帳は `INGEST_LISTED` のまま | 承認から終了まで 1.7 秒 |
| 承認の時間切れ（`ApprovalTimeoutHours=1`） | 承認待ちが `States.Timeout` で、依頼の 1 時間 0 分 0 秒後に終わり、`REJECTED_OR_TIMED_OUT`。Access Point は 0 件、台帳は `INGEST_LISTED` のまま。タスクトークンのパラメーターは消えていた | 時間切れから終了まで 1.6 秒（実行全体 3,602.5 秒） |
| S3 Glacier Flexible Retrieval の 256 KiB、`tier: Expedited` | `Expedited` が受け付けられ、`Standard` へ切り替える必要はなかった。復元の要求は実行の 0.8 秒後。1 分間隔の 1 回目の確認（61 秒後）は未完了、2 回目（122 秒後）で完了し、`INGEST_VERIFIED` | 実行全体 128.2 秒 |
| Access Point に同じキーがある（Access Point は 64 B、元は 128 B） | `EXISTS`。Access Point のファイルは 64 B のまま。結果は `COMPLETED` | 実行全体 5.0 秒 |
| POSIX メタデータ付き（`file-owner` 1234、`file-group` 5678、`file-permissions` 0100640、`file-mtime` 2020-01-02 03:04:05 UTC） | `INGEST_VERIFIED` と `reapply.sh`。NFS でのコピー直後は 0:1、モード 644。`reapply.sh` を root で実行した後は 1234:5678、モード 640、更新時刻 2020-01-02 03:04:05 UTC。SHA-256 は変わらず | 実行全体 5.9 秒 |
| 複数パートの SHA-256 で置いた 10 MiB（全体の値として使えない） | コピーの前に `ingest` 関数が元を読んで SHA-256 と CRC64NVME を計算（0.6 秒）。`INGEST_VERIFIED`。NFS の SHA-256 は元と一致 | 実行全体 6.3 秒 |
| 54,525,952,000 B（約 50.8 GiB、S3 Standard） | `RESTORED_IN_BUCKET`。Access Point は 0 件。`s3Uri` が結果に残り、`outcome` は `COMPLETED_WITH_ERRORS` | 実行全体 5.1 秒 |
| 5,452,595,200 B（約 5.08 GiB、S3 Standard、Fargate） | コピーも読み直しも Fargate。`INGEST_VERIFIED`。NFS の SHA-256 は元と一致。所有者 0:1、モード 644 | 実行全体 257.8 秒（コピーのタスク 150 秒、読み直しのタスク 102 秒） |

この確認では、S3 へ `PutObject` で置いた新しいオブジェクトは、チェックサムを指定しなくても CRC64NVME を持っていました（`HeadObject` の `ChecksumType` は `FULL_OBJECT`）。そのため、コピーの前に元を読んで計算する経路が動いたのは、複数パートの SHA-256 の 1 件だけです。

### 承認の署名の確認結果

環境: ap-northeast-1、2026-11-29（日本時間では 11-30）、`ApprovalSigning=true` のスタック 1 つ、1 回の実行あたり 256 KiB のファイル 2 つか 3 つ、アーカイブのストレージクラスは S3 Glacier Flexible Retrieval、NFS ボリュームの FSx for ONTAP S3 Access Points。拒否を確かめたケースでは、承認した実行がまだ動いている間に `delete` 関数を直接呼び出しました。

| 確認した内容 | 結果 |
|---|---|
| 通常の実行 | 署名した記録が書かれました。その `payloadSha256` に対する `aws kms verify --message-type DIGEST` は `SignatureValid: true` を返し、すべて 0 のダイジェストでは `KMSInvalidSignatureException` を返しました |
| 承認の後に台帳の `approvedBy` を書き換えた場合 | `NOT_APPROVED`（`approval signature invalid`）。ファイルはボリュームに残りました |
| 署名した記録の中で 1 項目の size を 1 増やした場合 | 同じく拒否。ファイルは残りました |
| 署名した記録を削除した場合 | 同じく拒否。記録を戻した後は、同じファイルが削除されました |
| 監査ツール（`--key-id` と `--offline-public-key` の両方） | 6 件の記録の連鎖で `OK`。中央の記録を書き換えると `BREAK`（`payloadSha256 does not match the payload`）を出して終了コード 1。前後の記録は `OK` |
| CloudTrail | `SendTaskSuccess` イベント 6 件はすべて承認者によるもので、`approvedBy` と一致しました。`approval` 関数のロールによる `kms:Sign` イベント 6 件は、署名した記録 6 件に対応しました。`delete` 関数のロールによる `DeleteObject` データイベント 8 件は `DELETED` の 8 項目に対応し、拒否したファイルへのイベントはありませんでした。`validate-logs` は、データイベントの証跡のダイジェストファイルとログファイルを有効と報告しました |
| 1 つの実行の署名した記録を、別の実行の有効な記録の複製に差し替えた場合 | 監査ツールは `BREAK`（`prevSignature` が直前の記録の署名ではない。連鎖の先頭が異なる）を報告し、終了コード 1。署名の記録を前の版のオブジェクトに戻すと `OK` に戻りました。前の版に戻せるのは、アーカイブ用バケットのバージョニングが有効なときだけで、既定（`EnableArchiveVersioning=false`）では戻せません。この確認でのバージョニングの設定は、記録に残っていません |
| 台帳の連鎖の先頭の項目を削除した場合 | 監査ツールは `BREAK`（連鎖の先頭の項目がない）を報告し、終了コード 1 |
| その削除の後の次の承認 | 受理され、そのファイルは取り除かれました（`delete` 関数は連鎖の連続を確かめません）。その記録の `prevSignature` は空で、監査ツールはその記録に `BREAK` を報告しました |

`kms:Sign` と `SendTaskSuccess` のイベントは CloudTrail のイベント履歴から読みました。そのアカウントで管理イベントを記録する証跡は、ログファイルの整合性検証が無効だったためです。突き合わせの手順 1 には、この検証の有効化が必要です。

単体テスト（moto）だけで確かめた内容: 台帳の `approvedAt`、size、ETag、チェックサムの書き換え、別のキーで作った署名、`kms:Verify` の失敗と到達不能、`ApprovalSigning=false`、同時の承認、中央または最後の記録の削除。確かめていない内容: `kms:Verify` のスロットリング、4 ファイル以上の実行。「署名した記録を別の実行の複製に差し替えた場合」「台帳の連鎖の先頭の項目を削除した場合」「その削除の後の次の承認」の 3 行は、2026-11-29〜2026-11-30（UTC）に同じ環境で確認しました。

### 変更後の版の確認結果

環境は「変更後の版の実機の確認（2026-12-08 UTC）」のとおりです。各ケースは 1 回です（回数や件数を書いたものは、そのとおりです）。1,000 件の取り込みだけ、`MapConcurrency` を 1 と 4 にして 1 回ずつ測りました。

| 確認した内容 | 結果 |
|---|---|
| 承認から削除までの通し（3 ファイル、`dryRun=false`、起動者と承認者は別のロールのセッション） | `COMPLETED`。台帳は 3 件とも `DELETED` で、`deletedBy` は承認者のセッション。ボリュームのファイルは取り除かれた。`tools/verify_approval_chain.py` は `OK`（記録 1 件）で、連鎖の先頭と一致 |
| 承認の後、削除の前に、アーカイブ用バケットのコピーを別の内容で上書き | `NOT_VERIFIED`。チェックサム付きでない `put-object` では `ChecksumSHA256 absent on the archived object`、別の内容の SHA-256 を付けた `put-object` では `ChecksumSHA256 differs`。ファイルはボリュームに残り、`outcome` は `COMPLETED_WITH_ERRORS`、`notDeleted` に載った。台帳の `status` は `APPROVED` のまま |
| 承認の前に、マニフェストの `selectionRule.olderThanDays` を書き換え | 承認が `{approved: false, reason: MANIFEST_CHANGED}` を記録し、`outcome` は `APPROVAL_REFUSED`。台帳は `VERIFIED`、署名の記録は書かれず、ファイルは残った |
| 署名ありの `resume`（15 ファイル、2 件削除の後に停止） | 新しい承認の記録が書かれ、15 件とも `DELETED`。最初の回の記録に `BREAK`（マニフェストの上書き）。処理の流れは「中断した削除の回復」 |
| 戻しで、Access Point に同じキーがあるとき（`Expedited`、復元の待ちの間隔 60 秒、S3 Glacier の復元の完了の前に、Access Point へ別の内容を書いた） | 項目は `EXISTS`、ボリュームのファイルは書いた内容のまま、台帳は `DELETED`、`outcome` は `COMPLETED`。理由は台帳になく、実行の出力にだけあった |
| 戻しで、アーカイブ用バケットのコピーを消してあるとき | 項目は `FAILED`（`S3.NoSuchKeyException`）、`outcome` は `COMPLETED_WITH_ERRORS`、台帳は `DELETED` のまま `restoreOutcome=FAILED` と `restoreError`（AWS SDK のエラーの JSON の文字列）を持つ。ボリュームには何も書かれない |
| `RestorePollMinutes=1`、`RestoreMaxWaitHours=72` で戻しを開始 | 更新は CloudFormation が受け付け、戻しが 1 秒で `InvalidConfiguration`（60480 イベント）で失敗 |
| 取り込みで、承認の後に台帳の `size` を書き換え（署名あり、S3 Glacier Flexible Retrieval の `Expedited` の復元の待ち中） | 項目は `NOT_APPROVED`、コピーされない。`outcome` は `COMPLETED_WITH_ERRORS`、結果の `notCopied` に載る。台帳は `INGEST_APPROVED` のままで理由なし。監査ツールは、この書き換えを報告しなかった（この版の監査ツールは台帳の値を比べていなかった） |
| 取り込みで、`ApprovalSigning=false`（3 ファイル） | 3 件とも `INGEST_VERIFIED`。署名の記録はなく、台帳に `approvalSigKey` と `approvalPayloadSha256` がない |
| 取り込みで、承認時刻を台帳で 2026-12-07T10:00Z に書き換え（`ApprovalValidityHours=24`。実際の待ちではなく、書き換えによる再現） | 台帳に `notCopiedReason=APPROVAL_EXPIRED`（`status` は `INGEST_APPROVED`）。結果の `approvalExpired` と `notCopied` にキー、`outcome` は `COMPLETED_WITH_ERRORS`。実際に承認の有効期間を超える待ちでは確かめていません |
| 取り込みの 1,000 件（1 KiB のオブジェクト、S3 Standard、`maxFiles` 1,000） | `MapConcurrency=1` は 37 分 46 秒、4 は 10 分 7 秒（3.7 倍）。どちらも 1,000 件が `INGEST_VERIFIED`。承認の待ち 13 秒を含む。1 ファイルの子の実行は、状態 11 回の遷移、Lambda 3 回の呼び出し。金額は見積もっていません（単価を取れなかった） |
| 取り込みの `INGEST_MISMATCH`（128 MiB のオブジェクト 3 つ。キーが Access Point に現れた直後に 21 バイトで上書きする処理を並走） | 3 件とも `INGEST_MISMATCH`、`outcome` は `COMPLETED_WITH_ERRORS`、`mismatches` に 3 件。上書きされた 21 バイトのファイルは Access Point に残る。上書きは、キーが見えてから 58〜169 ms 後。小さいオブジェクトでは試していません |
| 取り込みで、S3 Glacier Flexible Retrieval（`GLACIER`）の `Standard` の復元（256 KiB のオブジェクト 4 つを `MapConcurrency=4` で同時に要求。5 つ目は空きの枠を待った） | 要求から復元の完了まで 3 時間 2 分 23 秒、3 時間 4 分 23 秒、3 時間 12 分 26 秒、3 時間 13 分 27 秒（60 秒ごとの確認、2026-12-08、1 回）。AWS の記載は 3〜5 時間。4 つの要求は 0.2 秒の間に出たが、同時には終わらなかった。1 つのオブジェクトを `MapConcurrency=1` で 30 分ごとに確認した別の実行では、3 時間 0 分〜3 時間 30 分で終わった。5 つ目のファイルは、1 つ目が終わった後（3 時間 2 分後）に始まった。測っていないのは、オブジェクトの大きさによる違い（すべて 256 KiB）、時間帯による違い、2 回目の実行 |
| 取り込みで、`Standard` の復元が終わった後のコピー、`MapConcurrency=1` の 5 ファイルの待ち | この実行では観測していない。2 回の実行（計 10 ファイル）は、`ApprovalSigning` を切り替えた後だったため、全ファイルが `NOT_APPROVED`、理由 `APPROVAL_SIGNATURE_INVALID` で、署名の確認で拒否された（承認から最後の拒否まで 3 時間 14 分と 3 時間 30 分で、有効期間 24 時間の内側。期限切れではない）。`MapConcurrency=1` の実行では、2〜5 つ目のファイルは、復元を要求する前に、承認の 3 時間 30 分後に拒否された。復元が終わった後のコピーは、2026-12-09 に別の環境で観測した（「LDAP、OIDC、UNIX の監査、復元待ちの確認結果」）。`MapConcurrency=1` の 5 ファイルの直列は、2026-12-10 に別に測った（「追加の確認結果」） |
| `ApprovalSigning` を `true` → `false` → `true` と切り替え（2 分間、2026-12-08） | `false` の更新で別名が消えてキーは残り、`true` の更新で新しいキーが作られた。切り替え前に承認した取り込み 2 回の全 10 ファイルが、`kms:Verify failed: KMSInvalidSignatureException` で `APPROVAL_SIGNATURE_INVALID`。台帳は `INGEST_APPROVED` のままで理由なし |
| 監査ツールの全体（記録 15 件） | 並列の承認で、数ミリ秒差（9 ms）の 2 つの承認を時刻順に並べたため、連鎖が正しいのに 3 件が `BREAK`（`prevSignature is not the signature of the record before it`）。連鎖の先頭は最後の記録と一致。最初の回の `BREAK`（`resume` のマニフェストの上書き）が別に 1 件。1,000 ファイルの記録を含む残りは `OK` |
| ATIME の更新（各 3 ファイル、atime を 10 日前にしてから、`olderThanDays=5`） | 「処理の流れ」の `selection=ATIME` の説明にある。dry run の読み取りで 3 回中 3 回、NFS の読み取りと `touch -a` で 3 回中 3 回、現在の時刻になった。遅れは 7 秒より後、28 秒以内（3 回）。atime を戻した直後の選択が 0 件になった 2 回は説明できない |
| `chown` と `chmod` の後の ETag と更新時刻（100,000 バイトのファイル 3 つ） | 3 つとも、ETag と `LastModified` は変わらなかった。同じ内容の 3 ファイルは、3 つの別の ETag |
| バージョニングを有効にしたバケットで、同じキーを `GLACIER` へ `CopyObject` で置き換え | 古い版のストレージクラスは `STANDARD` のまま、新しい版が `GLACIER` |
| `EnableArchiveVersioning=false` のスタックのアーカイブ用バケット | `get-bucket-versioning` は `Suspended`。`DeleteObject` が `null` の削除マーカーを付けた |

この確認で見つかった欠陥と、直した状態は次のとおりです。直した版のコードは、単体テスト（moto）だけで確かめていて、実機にはデプロイしていません。

| 見つかった欠陥 | 直した状態 |
|---|---|
| `resume` が `manifests/<runId>.json` を上書きし、監査ツールが最初の回に `BREAK` を出した | 回ごとのマニフェスト（`manifests/<runId>/resume-<n>.json`）に分けた。単体テストのみ |
| 並列の承認（数ミリ秒差）で、監査ツールが連鎖の正しい記録に `BREAK` を出した | 連鎖の順にたどる版にした。単体テストのみ |
| 監査ツールが、承認の後の台帳の `size` の書き換えを報告しなかった | 台帳の値を比べる版にした。単体テストのみ |
| 戻しが結果ファイルを書かなかった | 書く版にした。単体テストのみ |
| 戻しの `EXISTS` の理由が、台帳になかった | 台帳に書く版にした。単体テストのみ |
| `RestorePollMinutes` と `RestoreMaxWaitHours` の組を、CloudFormation が受け付けた | テンプレートの `Rules` を足した。`cfn-lint` と SAM の変換で確認し、CloudFormation での評価は未確認 |
| `ApprovalSigning` の切り替えで署名キーが新しくなり、切り替え前の承認がすべて拒否された。`MapConcurrency=1` では、拒否が各ファイルの順番まで見つからなかった | 直していない。切り替えの条件を、この README の `ApprovalSigning` の行、署名キーの保存、デプロイ後に変えないパラメーターに書いた |
| 取り込みの署名の失敗、`EnableArchiveVersioning=false` の `Suspended`、dry run の atime の更新 | コードは変えていない。この README に実際の挙動を書いた |

### 権限と監査の確認結果

環境は「取り込んだファイルへの権限と監査の確認（2026-12-09 UTC）」のとおりです。表の回数は、成功か期待どおりの結果だった回数 / 試した回数です。

| 確認した内容 | ワークグループ（ローカルユーザー） | AD 参加（ドメインユーザー） |
|---|---|---|
| 所有者と ACL（Everyone だけの継承の親の下） | `CopyObject` 3/3、`PutObject`（対照）3/3 とも、所有者は Access Point のユーザー、ACL は継承された Everyone のフルコントロール 1 行。暗黙に作られたディレクトリの所有者も同じ | `CopyObject` 4/4、`PutObject`（対照）4/4 とも同じ。グループは `Domain Users`。ONTAP REST の所有者の表示も一致 |
| Access Point のユーザーを含む親の ACL（継承を止めて明示） | 条件の違う 2 通りの親へ、`CopyObject` が各 6/6 成功。ファイルとディレクトリに親の ACE が継承された（ファイルは `ID`、ディレクトリは `OICIID`） | GrpA を含む親へ、`CopyObject` 8/8（既存のディレクトリ 4、暗黙に作られるディレクトリ 4。2 階層を含む）、`PutObject` 6/6 が成功。親の 3 行が継承され、ONTAP REST の `apply_to` が Windows の表示と一致 |
| Access Point のユーザーを含まない親の ACL | `CopyObject` 6/6 が `AccessDenied`。ファイルも暗黙のディレクトリも作られない | `CopyObject` 3/3、`PutObject` 4/4（暗黙のディレクトリへの 1 回を含む）、一覧 1/1 が `AccessDenied` |
| SMB の許可と拒否 | 許可ユーザーは、読み取り 9/9、追記 9/9 が成功。許可されていないユーザーは、読み取り 9/9、追記 9/9、親の一覧 3/3 が拒否。Everyone だけの継承のファイル 6 本（対照）は、2 人とも 6/6 成功。ステートマシンで取り込んだファイルも、許可 7/7 成功、非許可 7/7 拒否 | 許可ユーザーは、読み取り、一覧、作成、追記が 3/3 成功。許可されていないユーザーは 3/3 拒否（一覧は拒否 2 回と「予期しないネットワーク エラー」1 回）。どちらのグループでもない管理者のユーザーも 3/3 拒否（所有者のため親の ACL の読み取りだけ 3/3 成功）。Everyone の対照は 3 人とも 3/3 成功 |
| ONTAP の監査（S3 の経路） | SACL のある親の下で、`CopyObject` 3 回と `PutObject` 3 回が 4656（Create Object）、`GetObject` 3 回が 4663（Read Object）。`Source=HTTP`、SID だけで `SubjectUserName` は `Not Present`。書き込みデータの 4663 は出なかった。SACL のない親の下は 0 件 | `CopyObject` 3 回と `PutObject` 3 回が 4656、`GetObject` 1 回が 4663。`Source=HTTP`、SID だけで `Not Present`。`CopyObject` と `PutObject` で、項目も `HandleID` の形も同じ。コピー元の読み取りは出ない。SACL のない親の下は 0 件 |
| ONTAP の監査（SMB の経路） | 許可ユーザーが 6 ファイルを読み、4656（Open Object）、4663 が `Source=CIFS` で記録され、ユーザー名が解決された | 許可ユーザー 3 回、許可されていないユーザー 3 回の読み取りと、書き込み 1 回が `Source=CIFS` で記録され、ユーザー名とドメイン名が解決された。ログオンは 4624、Kerberos |
| CloudTrail のデータイベント | `CopyObject` 36/36 が記録された（成功 30、`AccessDenied` 6）。`userIdentity`、置き先のキー、`x-amz-copy-source` が読めた。`CopyObject` 1 回ごとに `AWS Internal` の `GetObject` の記録が 1 件付いた。ログの配信は、イベントの後 9〜301 秒（中央値 221 秒） | `CopyObject` 122/122 が記録された（成功 94、`AccessDenied` 3、`InvalidBucketState` 25）。同じ項目が読め、`AWS Internal` の `GetObject` が 122 件付いた。ファイルシステム側のユーザーはどのイベントにも出ない。配信は 10〜457 秒（中央値 154 秒）。`resources` に、コピー元のキーが Access Point の下のオブジェクトの形で載る（コピー元は別のバケットで、この ARN は実在しない） |
| POSIX メタデータ付きのオブジェクト | `CopyObject` の COPY 3/3、REPLACE 3/3 がエラーなし。所有者は Access Point のユーザー、ACL は Everyone の継承 1 行、更新時刻はコピーした時刻。`HeadObject` は渡した値を返した。対照の UNIX の Access Point（3/3）も、所有者などは反映されなかった | `CopyObject` の COPY 3/3、`PutObject` 3/3、REPLACE 1/1 が同じ結果。メタデータなしの対照 3/3 も同じ所有者と ACL。メタデータ用の代替データストリームはない |
| 取り込みのステートマシンの通し（1 回） | 5 ファイルが `INGEST_VERIFIED`、`bytesCopied` は 60、26 秒（承認の操作を含む。`RequireSeparateApprover=false`）。所有者は Access Point のユーザー、ACL は付けた親からの継承。`reapply.sh` が生成され、実行していない | 測っていない |
| ドメインコントローラーへの到達不能（1 回） | 該当しない | 入力規則を全部削除した後、65 秒後から `CopyObject` と `PutObject` が `InvalidBucketState`。規則を戻した後、`CopyObject` と `PutObject` の最後の失敗は 1,076 秒後、`ListObjectsV2` は 1,350 秒後。戻した後の 84 回のうち、`CopyObject` 21 回、`PutObject` 23 回、`ListObjectsV2` 21 回が失敗。`HeadBucket` と `ListObjectsV2` は、`CopyObject` と `PutObject` が失敗している間も成功することがあった |

**測定の誤りが 1 件ありました。** ワークグループの最初の確認で、許可されていないユーザーの読み取りが 6/6 成功しました。同じサーバーの IP アドレスへ、別の共有（監査ログ用）を別のユーザーで接続したままで、その接続を引き継いだ（または接続が失敗した）ためと考えています。接続の結果を捨てていたので、エラーは読んでいません。全接続を消して測り直すと 7/7 拒否でした。以降は接続の成否を表示しました。

この確認で期待と違った点は、次の 3 件です。AD 参加の SVM で、ONTAP の監査の `SubjectUserName` が S3 の経路でも解決されると期待しましたが、`Not Present` のままでした（SID は Windows で `<ドメイン>\<ユーザー名>` に翻訳できます）。ディレクトリの管理者ユーザーは Domain Admins のメンバーではなく、親の ACL に入れなかったとき、親の下の一覧が失敗しました。ONTAP の監査は、監査を有効にしたボリュームを削除する前に、設定を削除しないと、ボリュームと SVM の削除が止まりました。

### LDAP、OIDC、UNIX の監査、復元待ちの確認結果

環境は「LDAP の UNIX ユーザー、UNIX ボリュームの監査、復元待ち、OIDC の確認（2026-12-09 UTC）」のとおりです。表の回数は、期待どおりの結果だった回数 / 試した回数です。時刻は UTC です。

LDAP の UNIX ユーザーで Access Point を作った結果です。作成の API は、すべて `CREATING` を返しました。

| 確認した内容 | 結果 |
|---|---|
| `ldapuser1`。LDAP の設定の前 | `FAILED` 1/1（44 秒）。`Failed to lookup the provided user in ONTAP.` |
| `ldapuser1`。LDAP と ns-switch を設定済み | `AVAILABLE` 3/3 |
| `ldapuser2`。同じ設定 | `AVAILABLE` 1/1（24 秒） |
| 対照: ONTAP のローカルの UNIX ユーザー `localuser1` | `AVAILABLE` 3/3（29〜40 秒） |
| 対照: LDAP にもローカルにもない `nosuchuser` | `FAILED` 3/3（45 秒） |
| 数値の UID `20001` を名前に指定 | `FAILED` 3/3（45 秒） |
| 対照: `ldapuser5` で、ns-switch の `passwd` と `group` から `ldap` を外す | `FAILED` 3/3（39 秒） |
| 同じ `ldapuser5`。`files,ldap` に戻した 70 秒後 | `AVAILABLE` 3/3（23 秒） |

`LifecycleTransitionReason` の `OntapError` は、`FAILED` のどれでも空で、`Message` だけが入っていました。

取り込みと書き込みの所有者、モード 640 の読み取りです。ボリュームの `t1/`（モード 777）、コピー元は同じアカウントの汎用バケット、NFSv3 は `ls -ln` です。

| 確認した内容 | 結果 |
|---|---|
| 所有者（NFSv3）。`ldapuser1`、`ldapuser2`、`localuser1` の各 Access Point で、`CopyObject` 3 回と `PutObject` 3 回 | 6/6 ずつ、20001:20100、20002:20200、30001:30100。モードはすべて 644。`ldapgrp` の `memberUid` は使われていない |
| 所有者（NFSv4.1） | 3 つの Access Point とも 65534:65534。ID ドメインの対応づけは設定していない |
| モード 640 の読み取り（`setpriv` で uid と gid を切り替え） | uid 20001、gid 20100 は NFSv3 で 3/3 読めた。uid 20002、gid 20200 は 3/3 `Permission denied`。NFSv4.1 も各 1 回同じ。S3 の `GetObject` は、`ldapuser1` の Access Point で 3/3 成功、`ldapuser2` の Access Point で 3/3 `AccessDenied` |

LDAP のサーバーの停止（`slapd` を停止し、ポート 389 が閉じたことを確認）です。プローブは、`CopyObject`、`PutObject`、`describe-s3-access-point-attachments` を 1 組にして、一定の間隔で繰り返しました。

| 条件 | 結果 |
|---|---|
| 既定の `ttl=P1D`。15:26:04 から 15:31:12（5 分 8 秒）。14 回、約 21 秒間隔。`ldapuser1` の Access Point | 28/28 成功（0.30〜0.67 秒）。`AVAILABLE` のまま |
| `ttl=PT1M`。15:32:30 から 16:04:55（32 分 25 秒）。48 回（12 秒間隔 18 回、55 秒間隔 30 回）。`ldapuser3` の Access Point | 96/96 成功（0.28〜0.79 秒）。`AVAILABLE` のまま。`MISCONFIGURED` は出なかった |
| `ttl=PT1M`。2026-12-10 04:39:29 から 10:39:36（6 時間 0 分 7 秒）。25 回（15 分ごと）。LDAP のユーザー `ldapuser1` の Access Point 3 つと、SVM ローカルのユーザーの Access Point 3 つ | 150/150 成功（0.70〜1.35 秒、1 回だけ 11.21 秒）。6 つとも `AVAILABLE` のまま。`MISCONFIGURED` は出なかった。停止中の作成は、`ldapuser1` が 3/3 `AVAILABLE`、一度も解決していない `ldapuser9` が 3/3 `FAILED` |
| 停止中の Access Point の作成。解決済みの名前（`ldapuser1` を停止の約 3 分後と 13 分後、`ldapuser3` を 13 分後） | `AVAILABLE` 3/3（12〜22 秒） |
| 停止中の作成。LDAP にも存在しない `ldapuser9` | `FAILED` 1/1（43 秒） |
| LDAP の `ldapuser3` の `uidNumber` を 20003 から 29003 に変更（16:05:47、LDAP は稼働中） | 既存の Access Point の `PutObject` 3 回（5 秒後、約 1 分 20 秒後、約 3 分 50 秒後）と、`ttl=PT1M` で約 4 分後に作った新しい Access Point の 1 回が、すべて変更前の uid 20003 のファイルを作った |

UNIX ボリュームの NFSv4 の監査 ACE です。SVM の `v40_features.acl_enabled` と `v41_features.acl_enabled` を `true` にし（読み戻しで確認、1 回）、親 `t2/audited/` に `U:fdSF:EVERYONE@:rwaDdxtTnNcCoy` を付けました。`t2/plain/` は監査 ACE なしの対照です。操作は、S3 の `CopyObject`、`PutObject`、`GetObject`（root の Access Point、各 3 回）、NFSv3 の書き込みと読み取り、NFSv4.1 の書き込みと読み取り（root）、`uid 20001` の NFSv4.1 の書き込み（1 回）です。

| 確認した内容 | 結果 |
|---|---|
| S3 の 9 回（`audited`） | 9/9 成功。`AccessDenied` は出なかった。`4656 Create Object` が 6 件、`4663 Read Object` が 3 件、`Source=HTTP`、`SubjectUnix Uid=0 Gid=1` |
| NFS の書き込み | NFSv3 は `4656 Create Object` と `4663 Write Object`（`Uid=0 Gid=0`）。NFSv4.1 は `4656 Open Object`、`4663 Write Object`、`4658 Close Object`（`Uid=0`。`uid 20001` は `Uid=20001 Gid=20100`） |
| NFS の読み取り（キャッシュを捨てた後） | NFSv3 の 6 回と NFSv4.1 の 3 回で、`4663 Read Object` が 9 件。キャッシュを捨てる前は 0 件 |
| `plain`（監査 ACE なし）の全操作 | 0 件 |

S3 Glacier Flexible Retrieval の `Standard` の復元を待つ取り込みです。条件は、256 KiB のオブジェクト 5 つ（`GLACIER`、`tier=Standard`、`days=7`）、UNIX スタイルのボリューム（root の Access Point）、`ApprovalSigning=true`（切り替えなし）、`RequireSeparateApprover=false`、`MapConcurrency=5`、`RestorePollMinutes=30`、`RestoreMaxWaitHours=72` です。2 つのスタックを同じ時刻に起動し、実行の開始は 15:22:18 から 15:22:19、承認は 15:22:28 です。

| 項目 | `ApprovalValidityHours=1` | `ApprovalValidityHours=24` |
|---|---|---|
| 復元の要求 | 15:22:32〜15:22:34（5 件） | 15:22:33〜15:22:34（5 件） |
| 要求から復元の完了（60 秒ごとの `head-object`） | 3 時間 1 分 32 秒〜3 時間 11 分 | 3 時間 3 分 38 秒〜3 時間 8 分 54 秒 |
| 実行が完了に気づいた時刻（30 分間隔の 7 回目の確認） | 18:52:40〜18:52:41 | 18:52:40〜18:52:41 |
| 結果 | 5/5 が `APPROVAL_EXPIRED`（`COMPLETED_WITH_ERRORS`）。コピーなし、`bytesCopied=0`。台帳は `INGEST_APPROVED` のままで、全件に `notCopiedReason=APPROVAL_EXPIRED` | 5/5 が `INGEST_VERIFIED`（`COMPLETED`）。`bytesCopied=1,310,720` |
| 実行の全体 | 3 時間 30 分 26 秒 | 3 時間 30 分 28 秒 |

復元の完了（18:24〜18:33）から実行が気づくまでは、最大 28 分 34 秒でした。署名の不一致（`APPROVAL_SIGNATURE_INVALID`）は出ませんでした。2026-12-08 の 4 ファイルの復元は 3 時間 2 分〜3 時間 13 分で、今回と同じ範囲です。

NTFS スタイルのボリュームへの 1,000 件です。条件は、1 KiB のオブジェクト 1,000 個（`t4src/`）、`MapConcurrency=4`、WINDOWS の Access Point（ワークグループのローカルユーザー）、置き先の親に ONTAP REST で明示の ACE を足した状態です。

| 確認した内容 | 結果 |
|---|---|
| 取り込み 1 回 | 1,000/1,000 が `INGEST_VERIFIED`。承認の 7 秒後に開始。実行の全体 10 分 2 秒（取り込みの Map は 9 分 43 秒）。`bytesCopied=1,024,000`。不一致、失敗、既存は 0 |
| 抜き取り 1 本 | 所有者は Access Point のユーザー。ACL は親の 3 行（Administrators、Access Point のユーザー、Everyone）を継承。継承された `Everyone` の ACE は、REST で外せず残った |

UNIX の 1,000 件は、別のファイルシステムで 10 分 7 秒（2026-12-08、`MapConcurrency=4`）でした。どちらも 1 回の測定なので、差の 5 秒は速さの違いとは読みません。

OIDC の ID と S3 Access Grants です。IdP は Cognito のユーザープール（ユーザー `oidc-allowed` と `oidc-denied`、グループ `ingest-writers` は `oidc-allowed` だけ、ID トークンの有効期間 60 分）、Access Point のユーザーは ONTAP のローカルの UNIX ユーザーです。

| 確認した内容 | 結果 |
|---|---|
| `oidc-allowed` のトークンで OIDC 用のロールを引き受け、`CopyObject` | 引き受け 3/3、`CopyObject` 3/3 |
| `oidc-denied` のトークンで同じロールを引き受け | 3/3 が `AccessDenied`（引き受けられなかった） |
| 対照: `oidc-allowed` のトークンで、信頼の `sub` が違うロールを引き受け | 1/1 が `AccessDenied`（引き受けられなかった） |
| 対照: Identity Center のロールで `CopyObject` | 6/6 成功（Access Point のポリシーを付ける前に 3、付けた後に 3） |
| Access Point のポリシー。許可したロール | 3/3 成功 |
| 同じポリシー。許可されていないロール（引き受けは成功） | 3/3 `AccessDenied`。ファイルは作られなかった |
| 同じポリシー。例外にした Identity Center の管理用ロール | 3/3 成功 |
| CloudTrail | 管理イベントの `AssumeRoleWithWebIdentity`（成功）11 件。失敗した 4 回は、使った trail にも `lookup-events` にも 0 件。データイベントの `CopyObject` は 15 件（OIDC 6、Identity Center 6、`AccessDenied` 3）で、各 1 件の `GetObject`（`AWS Internal`）が付いた |
| ファイル側 | OIDC の 6 件と Identity Center の 6 件の 12 ファイルが、すべて uid 30001、gid 30100、モード 644。ONTAP の監査は、12 件の `4656 Create Object`、`Source=HTTP`、`uid=30001 gid=30100` |
| S3 Access Grants。汎用バケットのプレフィックスへの grant（対照） | 作成 1/1。`GetDataAccess` が `s3://<バケット>/t5/*` を返した（`s3:GetDataAccess` をロールに足した後。足す前は `AccessDenied`） |
| S3 Access Grants。FSx for ONTAP の Access Point を対象にした grant | エイリアスをバケットとして指定: 作成できなかった 1/1（`InvalidAccessGrant`、要求した S3 バケットを見つけられない旨のメッセージ）。Access Point の ARN の形: 作成できなかった 1/1（`The specified Access Grant is invalid`）。`GetDataAccess` の対象にエイリアスを渡すと `AccessDenied`（grant がない） |
| 場所の登録 | 信頼ポリシーに `aws:SourceArn` がないとき `InvalidIamRole`（1 回）。条件を足して成功。後片付けで、grant、場所、インスタンス、ロールを削除した |

この確認で期待と違った点は、次のとおりです。

- LDAP のサーバーを止めても、Access Point のデータ操作は 32 分間、1 回も失敗しませんでした。`ttl=PT1M` に変えても同じでした。6 時間の停止（1 回）でも、既存の Access Point への `CopyObject` 150/150 が成功しました。LDAP の `uidNumber` を変えても反映されなかったことと合わせて、解決済みの値が ONTAP のどこかに残っていると読めます（機構は確かめていません）。
- ユーザーの解決の失敗は、API のエラーではなく、約 40 秒後の `FAILED` でした。
- NFSv4.1 では、ID ドメインの対応づけを設定していない環境で、LDAP のユーザーもローカルのユーザーも 65534 と表示されました。
- 数値の UID を `UnixUser` の名前に渡すと、`FAILED` でした。
- S3 の経路の作成の監査は `Create Object` だけで、NFS の作成に付く `Write Object` は付きませんでした。
- OIDC のロールの信頼ポリシーに、グループの条件キーを書けませんでした。
- 失敗した `AssumeRoleWithWebIdentity` が、使った trail に出ませんでした。
- OIDC の ID のデータイベントの `userIdentity.type` は `AssumedRole` で、`WebIdentityUser` は管理イベントだけでした。

### 追加の確認結果

環境は、2026-12-09 から 2026-12-10（UTC）、ap-northeast-1、ONTAP 9.19.1P4D3、第 1 世代 `SINGLE_AZ_1`（1,024 GiB、128 MBps）です。回数は、同じ手順を新しい名前（ユーザー、Access Point、実行 ID）で行った回数です。時刻は UTC です。

S3 Glacier の復元を待つ取り込みです。256 KiB のオブジェクト 5 つ、UNIX スタイルのボリューム、`RestorePollMinutes=30`、`RestoreMaxWaitHours=72` です。

| ストレージクラスと `tier` | `MapConcurrency` | `ApprovalValidityHours` | 実行の全体 | 要求から復元の完了まで | 結果 |
|---|---|---|---|---|---|
| S3 Glacier Deep Archive、`Standard` | 5 | 72 | 8 時間 30 分 35 秒 | 8 時間 10 分〜8 時間 25 分 | 5/5 `INGEST_VERIFIED` |
| S3 Glacier Deep Archive、`Bulk` | 5 | 72 | 36 時間 31 分 36 秒 | 36 時間 1 分〜36 時間 31 分 | 5/5 `INGEST_VERIFIED` |
| S3 Glacier Flexible Retrieval、`Standard` | 1 | 24 | 17 時間 31 分 14 秒 | 1 件あたり 3 時間 30 分以内 | 5/5 `INGEST_VERIFIED` |

- 観測: 上の表のとおりです（各 1 回）。直列の子の実行は 1 件ずつ順に動き（開始は 23:35:25、03:05:38、06:35:50、10:06:04、13:36:16）、1 件あたり 3 時間 30 分 12 秒前後でした。`Bulk` の 5 件は並列で、どれも 30 分ごとの確認の 73 回目で復元の完了を検知しました（72 回目の 36 時間 1 分後はまだ復元中）
- 仕様の記述（AWS が通常の所要として書く時間で、保証や最大値の記載ではありません）: S3 Glacier Flexible Retrieval の `Standard` は 3〜5 時間、S3 Glacier Deep Archive の `Standard` は 12 時間以内（Batch Operations 経由は 9〜12 時間）、`Bulk` は 48 時間以内です（[Understanding archive retrieval options](https://docs.aws.amazon.com/AmazonS3/latest/userguide/restoring-objects-retrieval-options.html)、確認 2026-12-12）
- 判断: 分かること: 観測は仕様の範囲の内側で、見積もりの式（ファイル数 ÷ `MapConcurrency`、切り上げ）× (復元の所要 + `RestorePollMinutes`) に 1 件 3 時間 30 分を入れると 17 時間 30 分で、実測の 17 時間 31 分 14 秒と一致しました。既定の `ApprovalValidityHours=24` は、`Bulk` の 36 時間 31 分に足りません。分からないこと: 各ファイルの復元が何分で終わったか、`Bulk` の完了の分単位の時刻（理由: 時間。手元のポーリングの記録が一部欠け、測り直していない）
- 次の一手: `ApprovalValidityHours` は、見積もりより長くします。S3 Glacier Deep Archive の `Bulk` は 72 を使えます。直列の 10 ファイルなら 35 時間になる（計算で、測っていません）ので、24 では足りません

SSE-KMS で暗号化した取り込み元バケットです。256 KiB のオブジェクト 3 つ、ロールはテンプレートが作る既定の権限です。

| 条件 | 回数 | 結果 | 失敗の段階 |
|---|---|---|---|
| 既定のロール（`kms:Decrypt` なし） | 3 | `COMPLETED_WITH_ERRORS`、`FAILED` 3 件、コピー 0 B | `HashSource`（`IngestFunctionRole`）の `GetObject` が `kms:Decrypt` で `AccessDenied`（16〜18 秒で終了） |
| `IngestFunctionRole` だけに `kms:Decrypt` を足す | 1 | `COMPLETED_WITH_ERRORS`、`FAILED` 3 件 | 1 つ先の `IngestCopy`（Step Functions の S3 `copyObject`、`IngestStateMachineRole`）で `S3.AccessDeniedException` |
| 両方のロールに足す | 3 | `COMPLETED`、3 件が `INGEST_VERIFIED`、786,432 B | なし |

- 仕様の記述: SSE-KMS のオブジェクトをダウンロードするには、キーに対する `kms:Decrypt` が要ります（[Using server-side encryption with AWS KMS keys](https://docs.aws.amazon.com/AmazonS3/latest/userguide/UsingKMSEncryption.html)、確認 2026-12-10）。テンプレートの説明にも、足さないと書いてあります
- 判断: 権限を要するロールは 2 つ（ハッシュと検証を読む関数、コピーを呼ぶステートマシン）で、片方だけ直すと失敗の段階が次へ移るだけです。Fargate（5 GiB 超）のタスクのロールにも要るかは、測っていません（理由: 範囲外）
- 次の一手: 取り込み元が SSE-KMS なら、`IngestFunctionRole` と `IngestStateMachineRole` の両方に、そのキーへの `kms:Decrypt` を足してから承認します

取り込みの 10 ケースの再測定です。`RequireSeparateApprover=true`、`ApprovalTimeoutHours=1`、`RestorePollMinutes=1`、`MapConcurrency=1`、各 3 回です。

| ケース | 結果（各 3 回） | 実行の所要 |
|---|---|---|
| 承認なし（`requireApproval: false`）、64 B と 1 MiB | `COMPLETED`、2 件が `INGEST_VERIFIED` | 8.4〜9.0 秒 |
| 承認あり（既定）、約 30 秒後に承認 | `COMPLETED`、2 件が `INGEST_VERIFIED`。承認の前のファイルは 0 件 | 35.6、42.1、42.7 秒 |
| 承認の拒否 | `REJECTED_OR_TIMED_OUT`、ファイルは 0 件 | 4.9〜5.2 秒 |
| 起動者と同じ主体の承認 | `APPROVAL_REFUSED` | 5.0〜5.1 秒 |
| 承認の時間切れ（1 時間） | `REJECTED_OR_TIMED_OUT`（`States.Timeout`） | 3,602.2〜3,603.5 秒 |
| S3 Glacier Flexible Retrieval、256 KiB、`Expedited` | 1 件が `INGEST_VERIFIED` | 127.8〜128.1 秒 |
| Access Point に同じキーがある（64 B。取り込み元は 128 B） | 1 件が `EXISTS`。Access Point のファイルは 64 B のまま | 4.2〜4.5 秒 |
| POSIX メタデータ（所有者 1234、グループ 5678、モード 0100640、更新時刻 2020-01-02 03:04:05 UTC） | コピー直後は 0:1、モード 644。`reapply.sh` の後は 1234:5678、640、更新時刻 2020-01-02 03:04:05 UTC。SHA-256 は変わらない | 11.5〜13.8 秒 |
| 54,525,952,000 B（約 50.8 GiB） | `COMPLETED_WITH_ERRORS`、1 件が `RESTORED_IN_BUCKET`。Access Point のファイルは 0 件 | 4.2〜5.5 秒 |
| 5,452,595,200 B（約 5.08 GiB）、Fargate、3 本を同時に実行 | 1 件が `INGEST_VERIFIED`。NFS の SHA-256 は、3/3 取り込み元と一致 | 409.2〜410.6 秒 |

- 観測: 10 ケースの結果の区分は、2026-12-07 から 2026-12-08 の測定と一致しました。Fargate のケースは、1 本だけで流した 257.8 秒に対して 409〜411 秒でした。POSIX メタデータのケースでは、コピー直後の所有者が 0:1 で、gid は環境で違います（2026-12-08 の測定では 2）
- 仕様の記述: Fargate の起動と転送の時間は、仕様に記述なし（確認 2026-12-10、探した範囲: このコードの README）。AWS のトラブルシューティングのページの `show-creds` の例は、root の GID が `daemon`（gid 1）です
- 判断: Fargate は、3 本の同時実行、FSx for ONTAP の別の個体、NAT 経由のサブネットと条件が違うので、速さの比較に使いません。同じ実装で 5.08 GiB が 410 秒前後で検証済みになる、ということだけが言えます
- 次の一手: 時間を書くときは、「3 本同時で 410 秒前後（2026-12-10、128 MBps）」のように条件を添えます。gid を書くときは、`show-creds` の出力を添えます。`requestedBy` に STS の ARN（`assumed-role/...`）を渡すと、入力が `InvalidInput` で拒否されました（8 回）。IAM のロールの ARN を渡します

</details>

## ディレクトリ構成とテスト

```
archive-verify-delete/
├── template.yaml                # SAM。バケット、台帳、Lambda 関数 10 個、ステートマシン 3 個（archive、restore、ingest）、Fargate（任意）、アラーム 12 個
├── functions/{select,ontap_rest,record,ledger,approval,delete,summarize,restore,watchdog,ingest}/handler.py
├── statemachine/{archive,restore,ingest}.asl.json
├── fargate/{Dockerfile,entrypoint.py,requirements.txt}
├── tools/{render_access_point_policy,verify_approval_chain}.py
├── tests/
├── docs/architecture.md, architecture.en.md
└── samconfig.toml.example
```

ドメインのロジック（チェックサム、入力の検査、台帳、戻した後の整合性チェック）は [`shared/archive_verify/`](../../../shared/archive_verify/) にあり、`shared/tests/` でテストします。Access Point への読み書きは `shared/s3ap_helper.py` を通します。

### ローカルテスト

```bash
python3 -m pytest solutions/data-lifecycle/archive-verify-delete/tests/ -v
python3 -m pytest shared/tests/test_archive_verify_*.py shared/tests/test_s3ap_helper_copy.py -v
```

削除の判定が壊れると検出されることを確かめるため、ETag の比較を取り除いたスタブで `test_does_not_delete_when_etag_changed` と `test_does_not_delete_when_size_differs_but_etag_equal` を 1 回実行し、2 件とも `assert 'DELETED' == 'CHANGED'` で失敗することを確認しました。承認の記録の検査と 50 GiB の除外は、テストを先に書いて変更前のコードで実行し、`assert 'DELETED' != 'DELETED'` と `KeyError: 'skippedTooLarge'` で失敗することを確認してから実装しました。

## 関連ドキュメント

- [アーカイブレス：FSx for ONTAP と S3 の間で、アーカイブと取り込みを確認と承認つきで自動にする、再利用できるサーバーレスのコード](https://hakobiya.hatenablog.com/entry/fsxn-s3ap-archive-verify-delete)（英語版: [dev.to](https://dev.to/aws-builders/archiveless-archive-and-ingest-between-fsx-for-ontap-and-s3-with-checks-and-approval-as-reusable-3n2i)）
- [FSx for ONTAP のボリュームの容量を、アーカイブ先を追わずに空ける：整合性チェックと承認つきで S3 Glacier へコピーして元を取り除く、再利用できるコード](https://hakobiya.hatenablog.com/entry/fsxn-s3ap-archive-verify-delete-measured)（英語版: [dev.to](https://dev.to/aws-builders/free-up-fsx-for-ontap-capacity-without-tracking-archived-files-reusable-code-to-archive-to-s3-3j2m)）
- [S3 のデータを FSx for ONTAP のファイルとして取り込み、アクセス権限と監査ログの下で使う：再利用できるサーバーレスのコード](https://hakobiya.hatenablog.com/entry/fsxn-s3ap-ingest-file-governance)（英語版: [dev.to](https://dev.to/aws-builders/use-s3-data-as-files-under-access-permissions-and-audit-logs-on-fsx-for-ontap-reusable-serverless-5aoo)）
- [アーキテクチャ](docs/architecture.md)
- [S3 Access Points の互換性メモ](../../../docs/s3ap-compatibility-notes.md)
- [アーカイブ用クラスへ移す 9 種類の仕組みの比較](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/blob/main/docs/ja/reference/comparison/archive-tiering-library-options.md)
- [ファイルを S3 Glacier 系へ移してボリュームから取り除く用途と連携先（Hub）](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/blob/main/docs/ja/domains/data-utilization/notes/archive-use-cases-and-integrations.md)
- [取り込んだファイルの所有者・ACL・監査（Hub）](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/blob/main/docs/ja/domains/security-governance/notes/access-point-authorization-layers.md#取り込みcopyobjectで作ったファイルの所有者acl監査)
- [Access Point の認可の 2 層と、取り込みの測定（Hub）](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/blob/main/docs/ja/domains/security-governance/notes/access-point-authorization-layers.md)

---

<!-- playbook-reading:start -->
## 本番に出す前に読むもの

デプロイしたあとに当たる制約を、どう設計判断に翻訳するかは [FSx for ONTAP Adoption Playbook](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook) 側にあります。同じ内容を 2 か所に置くと、更新が止まった側が更新された側より長く残るためです。

- [データ活用](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/tree/main/docs/ja/domains/data-utilization) — S3 Access Point 経由の制約（全パターン共通）
- [データ保護](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/tree/main/docs/ja/domains/data-protection) — このパターンで判断が集中するところ
- [構築](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/tree/main/docs/ja/playbooks/04-build) — 本番前に通す（全パターン共通）
<!-- playbook-reading:end -->
