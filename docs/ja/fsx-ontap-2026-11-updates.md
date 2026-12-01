# FSx for ONTAP の 2026-11 アップデートと、サーバーレスパターンへの反映
🌐 **Language / 言語**: 日本語 | [English](../en/fsx-ontap-2026-11-updates.md)

> **区分**: 機能の範囲は AWS の What's New とドキュメントの記載です（2026-11-29 に閲覧）。「実機で確かめた」と書いた値は、`ap-northeast-1` の第 1 世代 `SINGLE_AZ_1`（ONTAP 9.19.1P4 の検証用ファイルシステム）で1〜2 回ずつ測った結果で、ばらつきは測っていません。サンプル実行であり、本番の見積りではありません。仕様・上限値・制約の根拠は [Adoption Playbook](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook) のノートが持ち、このページは出典として引くだけです。

## 結論
2026-11-22 と 11-23 の 2 つの告知で、このリポジトリの設計前提が 3 つ変わりました。

1. **スナップショット、クローン、SnapMirror を、ONTAP の資格情報なしに IAM だけで操作できます。** Amazon FSx コンソール、API、CloudFormation が対象です。これまでは、ONTAP の管理エンドポイントに届く VPC 内の Lambda と、`fsxadmin` 相当のシークレットが要りました。
2. **クローンは作成した瞬間から AWS の API に現れます。** ONTAP で作ったクローンは、AWS 側が気づくまで数百秒から千数百秒かかり、S3 Access Points を付けられませんでした（[Playbook の実測](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/blob/main/docs/ja/domains/data-utilization/notes/a-console-clone-attaches-s3-access-points-in-minutes.md)）。
3. **S3 の汎用バケットと S3 Access Points の間を、サーバー側でコピーできます**（`CopyObject` と `UploadPartCopy`、同一リージョン）。取得してアップロードし直す中継の Lambda や Fargate が要りません。

このリポジトリでは、1 と 2 を `infrastructure/fsx-native-data-management/` の 2 つの CloudFormation テンプレートに落としました。3 は Playbook と姉妹リポジトリの実測を出典に、ファイルポータルへの反映案として整理しました（実装は別 PR）。

## 調査範囲と出典
対象は 2026-06 から 2026-11 の AWS の告知とブログです。FSx for ONTAP、S3 Access Points、サーバーレス、AI の領域から、このリポジトリのパターンに関わるものを選びました。

| 日付 | 内容 | このリポジトリへの意味 | 出典 |
|---|---|---|---|
| 2026-11-23 | スナップショット、クローン、SnapMirror を FSx コンソール、API、CloudFormation で管理 | 管理面を VPC 外のサーバーレスで組める。ファイルポータルの機能表が古くなった | [What's New](https://aws.amazon.com/about-aws/whats-new/2026/11/amazon-fsx-for-netapp-ontap-additional-resources/) |
| 2026-11-22 | S3 Access Points でバケットと FSx の間をサーバー側コピー | 中継の取得・アップロードが不要になる | [What's New](https://aws.amazon.com/about-aws/whats-new/2026/11/s3-access-points-server-side-copy-fsx/) |
| 2026-11 | FSx 向け S3 Access Points の提供リージョンが拡大 | パターンの提供リージョンを増やせる。使うリージョンは作成要求で確かめる | [What's New](https://aws.amazon.com/about-aws/whats-new/2026/11/s3-access-points-fsx-regions/) |
| 2026-11-20 | 第 3 世代ファイルシステム | 作れるリージョンは告知と食い違う（Playbook の実測を参照） | [What's New](https://aws.amazon.com/about-aws/whats-new/2026/11/amazon-fsx-for-netapp-ontap-third-generation/) |
| 2026-10 | Step Functions のワークフローを AgentCore Gateway 経由でエージェントのツールにできる | 下のクローン発行の流れを、エージェントが呼べるツールにできる | [What's New](https://aws.amazon.com/about-aws/whats-new/2026/10/step-functions-workflows-ai-agent-tools/) |
| 2026-09 | AWS Backup の論理エアギャップボールトが FSx for ONTAP に対応 | 復旧層の設計（[ポータルの設計ガイド](../../solutions/amplify-portal/docs/data-protection-recovery-design.md)） | [What's New](https://aws.amazon.com/about-aws/whats-new/2026/09/aws-backup-air-gapped-vault-fsx-ontap/) |
| 2026-08 | バックアップをリージョンとアカウントをまたいでコピー | 二次コピーの置き場所が増える | [What's New](https://aws.amazon.com/about-aws/whats-new/2026/08/fsx-ontap-cross-region-backup-copy/) |
| 2026-06 | Step Functions が新しい AWS サービスの統合を数週間で自動追加 | 下の「Step Functions の FSx モデル」の制約は解消される可能性が高い | [What's New](https://aws.amazon.com/about-aws/whats-new/2026/06/aws-step-functions-integrations/) |

AWS ブログの事例として、[S&P Global の DR](https://aws.amazon.com/blogs/architecture/sp-globals-innovative-disaster-recovery-strategy-using-amazon-fsx-for-netapp-ontap-snapshots/)（SnapMirror のスナップショットから FlexClone で読み取り用の環境を作る）と、[Mycom の SaaS データ基盤](https://aws.amazon.com/blogs/storage/how-mycom-optimized-its-saas-data-fabric-with-amazon-s3-access-points-and-amazon-fsx-for-netapp-ontap/)（ボリュームに付けた S3 Access Points をデータレイクの入口にし、ファイルの権限を正本のまま残す）を確認しました。どちらもこのリポジトリのパターンと同じ構図です。

## 3 つの変化とパターンの対応
| 変化 | 以前の設計 | 2026-11 以降の設計 | 該当するパターン |
|---|---|---|---|
| ① コピー | EC2 や Lambda がオブジェクトを取得して書き込む | `CopyObject` / `UploadPartCopy` をクライアントが指示するだけ | バケットを経由する取り込みと書き出し全般。置き換えられる箇所の洗い出しは未着手 |
| ② 管理 | VPC 内 Lambda が ONTAP REST で操作する。`fsxadmin` のシークレットが要る | FSx API を VPC 外の Step Functions と Lambda から呼ぶ。IAM と CloudTrail で統制する | [FC7 devops-cicd](../../solutions/flexcache/devops-cicd/)、ファイルポータルのスナップショット・クローン・SnapMirror |
| ③ 活用 | クローンを ONTAP で作り、AWS に現れるまで待ってから S3 Access Points を付ける | クローンの作成と S3 Access Points の付与を、FSx API だけで続けて行う | 開発・テストのデータ、分析・AI の読み取り環境 |

**VPC 内 Lambda が引き続き必要な操作**: ファイルの一覧と読み書きを除く ONTAP 固有の操作（クォータ、ARP、FPolicy、Vscan、FlexCache の作成など）は、FSx API に操作がなく、ONTAP REST のままです。「管理面を全部サーバーレスにできる」のではなく、スナップショット、クローン、SnapMirror、そのポリシーとピアが対象です。

## 反映した成果物
`infrastructure/fsx-native-data-management/` に 2 つのテンプレートがあります（[README](../../infrastructure/fsx-native-data-management/README.md)）。

| テンプレート | 作るもの | ONTAP の資格情報 | VPC |
|---|---|---|---|
| `clone-with-s3ap.yaml` | 親ボリュームまたはスナップショットからのクローン、S3 Access Points、TTL 後の自動削除（2 つの Step Functions と小さな Lambda 1 つ） | 不要 | 不要 |
| `protection-baseline.yaml` | スナップショットポリシー、SnapMirror ポリシー、任意で SnapMirror 関係（`AWS::FSx::*` のリソース） | 不要 | 不要 |

### 実機で確かめた結果
| # | 確かめたこと | 結果 |
|---|---|---|
| 1 | `CreateVolume` に `CloneConfiguration` を送る（JunctionPath あり） | 要求の約 2 秒後に API に現れ、約 57 秒で `CREATED` |
| 2 | `clone-with-s3ap.yaml` の Provision を 2 回実行（1 GiB の UNIX ボリュームのクローン、ファイルシステムユーザーは UNIX の root） | 2 回とも成功し、110 秒と 79 秒でエイリアスを返した。1 回目のエイリアスに `PutObject` と `ListObjectsV2` が通り、ストレージクラスは `FSX_ONTAP` |
| 3 | `protection-baseline.yaml` をポリシーだけで作成し、削除 | どちらも成功。ONTAP の資格情報を使っていない |
| 4 | Cleanup の実行（TTL 600 秒で 1 回、TTL 60 秒で 1 回） | TTL 60 秒の回は、Provision の完了から 82 秒で成功し、ボリュームは `DELETING` に移った。TTL 600 秒の回は失敗した（下の「見つかった制約」の「Access Points の消えた後の確認」の行） |
| 5 | `protection-baseline.yaml` に `SourceVolumePath` と `DestinationVolumeId` を渡し、SnapMirror 関係まで作成して削除 | 関係は `CREATED`、状態は `UNINITIALIZED`。`State=SNAPMIRRORED` の更新で `SNAPMIRRORED`、`Healthy` が `true`。スタックの削除で関係も消えた |
| 6 | 同じ関係を、512 MiB の乱数ファイル（S3 Access Points の `PutObject` で書いた）を持つ 4 GiB のボリュームで作り、初期化 | 初期化の更新から約 21 秒後の確認で `SNAPMIRRORED`、転送は `success`。**`BytesTransferred` は 0、`Duration` は `PT0S` のまま**（約 10 分間、転送は `success` のまま不変）。宛先の CloudWatch `StorageUsed` は約 517 MiB で、データは届いていた。`LagTimeInMinutes` は 0。1 回の観測 |

SnapMirror 関係は、同じファイルシステム内の 1 GiB の RW ボリュームから DP ボリュームへ、`SourceVolumePath` を指定して作り、スタックごと削除しました（#5、1 回）。**CloudFormation が作る関係は `UNINITIALIZED` で、転送は始まりません。** `UpdateSnapmirrorRelationship` に `State=SNAPMIRRORED` を送ると初期化され、約 10 秒で `TransferState` が `success` になりました（空のボリュームなので 0 バイト）。初期化はテンプレートの外の操作です。

### 見つかった制約
| 項目 | 内容 | 対処 |
|---|---|---|
| Step Functions の FSx モデル | `CloneConfiguration` を受け付けない（2026-11-29、`SCHEMA_VALIDATION_FAILED`）。`createAndAttachS3AccessPoint` と `deleteVolume` などは通る | クローンを作る 1 呼び出しだけ Lambda にした。Step Functions が追従したら Lambda を外せる |
| Lambda の AWS SDK | クローンの指定には botocore 1.44.10 以降が要る。このリポジトリの開発用 `.venv` の SDK は古く、`CloneConfiguration` を受け付けなかった | Lambda に boto3 を固定して同梱した（`requirements.txt`） |
| `JunctionPath` | クローンの作成で必須（省略すると `Missing required parameter`） | 既定は `/<クローン名>` |
| AWS CLI | v2 の 2.42.2 以降が要る。古い版には `describe-snapmirror-relationships` などがない | 手順に版の確認を入れた |
| cfn-lint | 1.56 は新しいリソース型のスキーマを持たず E3006 を返す | 3 リソースに `ignore_checks: [E3006]` を付け、実際のデプロイで確かめた |
| 削除の統制 | Cleanup が任意のボリュームを消せると危険 | 作成時に付けるタグ `ManagedByStack` を IAM の条件にした |
| Access Points の消えた後の確認 | `DescribeS3AccessPointAttachments` は、消えた Access Points の名前に `FSx.S3AccessPointAttachmentNotFoundException`（FSx の大文字小文字に注意）を返す。初版は `Fsx.` と書いて捕まえられず、TTL 600 秒の Cleanup が失敗した | 2 つの状態でこの名前を捕まえるよう直し、TTL 60 秒で再実行して成功を確かめた |
| 消えた Access Points への `DetachAndDelete` | 消えた名前を渡すと、タグ条件を評価できず `not authorized` になる（NotFound にならない） | Cleanup の再実行は、Access Points が残っている間だけ通る。残ったボリュームは `delete-volume` で手で消す |

## ユースケース別のメリット
数値は 1 回の実測か、告知の記載です。

| ユースケース | 以前 | 2026-11 以降 | 確からしさ |
|---|---|---|---|
| 開発・テストのデータ更新（FC7） | ONTAP でクローンを作り、AWS に現れるまで約 30 分待つ | クローン作成と S3 Access Points の付与を、FSx API だけで約 2 分 | 1 回の実測（#2）。大きいボリューム、第 2・第 3 世代、Multi-AZ は未測定 |
| 分析・AI の読み取り環境 | 本番の S3 Access Points を直接読ませるか、バケットへコピー | クローンに別の S3 Access Points を付け、本番に影響させず Athena、Glue、Bedrock から読ませる | Playbook のコンソール実測。このリポジトリでは `PutObject` と一覧までを確認 |
| データ保護の自動化 | ONTAP の資格情報を持つ仕組みで SnapMirror とポリシーを設定 | CloudFormation で宣言し、CloudTrail に残す。状態は `DescribeSnapmirrorRelationships` で読む | ポリシーと同一ファイルシステム内の関係の作成・初期化・削除を確認（#3、#5）。別ファイルシステム間とクラスターピアは未実行 |
| バケットとの受け渡し | 取得してアップロードし直す中継 | サーバー側コピー | Playbook と姉妹リポジトリの実測を参照（所有者・権限・更新時刻はコピーで引き継がれない） |
| エージェントからの操作 | ONTAP の資格情報をエージェントに渡す | Step Functions を AgentCore Gateway のツールにして、IAM で範囲を絞る | 告知の記載。このリポジトリでは未実行 |

## ファイルポータルへの反映案
ファイルポータルは現在、スナップショット、クローン、SnapMirror、ピアを ONTAP REST API で操作しています（[管理機能マップ](../../solutions/amplify-portal/docs/admin-capability-map.md)）。2026-11-23 より前は AWS 側に操作面がなかったので、これが唯一の経路でした。今回から FSx API が使える領域があるため、画面ごとに経路を選び直します。

| 画面 | 現在 | FSx API を使う案 | 得るもの | 注意 |
|---|---|---|---|---|
| スナップショット一覧・作成・削除 | ONTAP REST（VPC 内 Lambda） | `DescribeSnapshots` / `CreateSnapshot` / `DeleteSnapshot` | 一覧が即時に AWS 側と一致。VPC 外で動く | ロック（Tamperproof）は ONTAP REST のまま |
| クローン作成（+ S3 Access Points） | ONTAP REST で作成。AWS に現れてから付与 | `CreateVolume` + `CreateAndAttachS3AccessPoint` | 待ち時間が約 30 分から数十秒に。付与まで 1 つの画面で完結 | 親と同じ SVM に作られる。クローンがある間は親を消せない |
| SnapMirror の状態と作成 | ONTAP REST | `DescribeSnapmirrorRelationships`（`Healthy`、`LagTimeInMinutes`、`TransferState`） | 資格情報が不要。ONTAP で作った関係も一覧に出る | 遅れは `LagTimeInMinutes` で読み、閾値を別に決める |
| クラスターピア・SVM ピア | ONTAP REST | `CreateClusterPeer` / `CreateStorageVirtualMachinePeer` ほか | 管理機能マップの「コンソールに操作面なし」が成り立たなくなった | `CreateClusterPeer` は AWS の外の ONTAP につながる入口。許可する範囲を絞る |
| バケットとのコピー | 画面なし | ポータルの IAM ロールが `CopyObject` / `UploadPartCopy` を実行する | ブラウザを経由しないコピー | 5 GiB 超は `UploadPartCopy`。50 GiB 超は Access Points へ書けない。所有者と権限は引き継がれない |

**認可の置き場所が変わります。** ONTAP REST ではストレージ側の権限が最後の砦でしたが、FSx API では呼び出す IAM ロールの権限がすべてです。Cognito のグループから許可する操作を決め、操作ごとに別のロールに分ける設計が要ります。この表は設計案で、まだ画面にはありません。実装は画面ごとの別 PR にします。

## バケットとのサーバー側コピーの実測（出典）
このリポジトリでは再測定していません。次の値は Playbook のノートにある実測で、条件は出典側に書かれています。

| 確かめたこと | 値 | 出典 |
|---|---|---|
| 6 GiB のファイルを `aws s3 cp`（768 パートの `UploadPartCopy`）でコピー | Access Point からバケットへ 24 秒、バケットから別の Access Point へ 129 秒。1 回の `CopyObject` は 5 GiB 超で `InvalidRequest` | [用途ノート](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/blob/main/docs/ja/domains/data-utilization/notes/s3-access-points-server-side-copy-use-cases.md) |
| 所有者・モード・更新時刻 | 引き継がれない。640 のファイルは 644、更新時刻はコピーした時刻になった | 同上 |
| S3 Files のバケットとの往復 | ボリュームからバケットへコピーしたファイルは、S3 Files のマウントで p50 約 1.5 秒で読めた。S3 Files で書いたファイルがバケットに出るまでは p50 約 64 秒 | [S3 Files との接続ノート](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/blob/main/docs/ja/domains/data-utilization/notes/s3-files-and-access-points-bridged-by-copy.md) |
| 制約（暗号化は SSE-FSX、ストレージクラスは `FSX_ONTAP`、Glacier 系は先に復元） | 制約ノートの表 | [制約ノート](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/blob/main/docs/ja/domains/data-utilization/notes/s3-access-point-constraints.md) |

## まだ確かめていないこと
- 別のファイルシステムの間、またはクラスターピアをまたぐ SnapMirror 関係の作成（クラスターピアの作成は AWS の外の ONTAP につながる操作で、承認と相手の用意が要る）。`BytesTransferred` が 0 のままになる条件と、増分転送での値
- ボリュームへのスナップショットポリシーの割り当てを `AWS::FSx::Volume` で行う場合の更新時の挙動
- 大きいボリュームのクローンの所要時間、第 2・第 3 世代、Multi-AZ
- サーバー側コピーの再測定（Playbook と姉妹リポジトリの記録を引く。このリポジトリでは所有者・権限・更新時刻・ストレージクラスの最小確認だけを行う予定）
- 既存パターンのうち、取得・アップロードの中継を置き換えられる箇所の洗い出し

## 自環境での確認手順
| # | 手順 | 確認できること |
|---|---|---|
| 1 | `aws --version` で AWS CLI v2 が 2.42.2 以降か確かめる | 新しい FSx のコマンドが使える版か |
| 2 | `aws fsx describe-snapmirror-relationships` を実行する | ONTAP で作った関係が AWS の API に出るか（読み取りのみ） |
| 3 | `sam build` と `sam deploy` で `clone-with-s3ap.yaml` を作り、Provision に親ボリュームを渡して実行する | クローンと S3 Access Points が約 2 分で作られるか |
| 4 | TTL の経過後に `describe-volumes` と `describe-s3-access-point-attachments` を実行する | Cleanup がクローンと Access Points を消したか |

テンプレートが作るのはクローンと Access Points だけで、親ボリュームには触りません。後片付けは、TTL を待つか、Cleanup の実行を手で開始します。
