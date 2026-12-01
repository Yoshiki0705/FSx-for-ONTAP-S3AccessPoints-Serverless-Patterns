# fsx-native-data-management — FSx API だけで作るクローンと保護の基本構成
🌐 **Language / 言語**: 日本語 | [English](README.en.md)

2026-11-23 に公開された Amazon FSx API と CloudFormation のリソースで、スナップショット、クローン、SnapMirror を扱う 2 つのテンプレートです。ONTAP の資格情報も VPC も使いません。背景と実測は [2026-11 アップデートと反映案](../../docs/ja/fsx-ontap-2026-11-updates.md) にあります。

| テンプレート | 作るもの |
|---|---|
| `clone-with-s3ap.yaml` | 親ボリュームまたはスナップショットからのクローン、S3 Access Points、TTL 後の削除 |
| `protection-baseline.yaml` | スナップショットポリシー、SnapMirror ポリシー、任意で SnapMirror 関係 |

## 前提
- AWS CLI v2 が 2.42.2 以降（`aws --version`）
- FSx for ONTAP のファイルシステムと、クローン元のボリューム（クローンは親と同じ SVM に作られる）
- SAM CLI（`clone-with-s3ap.yaml` は Lambda を 1 つ含む）

## clone-with-s3ap.yaml
```bash
sam build -t clone-with-s3ap.yaml
sam deploy --guided --capabilities CAPABILITY_IAM \
  --parameter-overrides FileSystemId=fs-0123456789abcdef0
```
Provision の入力（`<stack>-provision`）:
```json
{
  "parentVolumeId": "fsvol-0123456789abcdef0",
  "svmId": "svm-0123456789abcdef0",
  "cloneName": "devclone_a",
  "accessPointName": "devclone-a",
  "fileSystemIdentity": { "Type": "UNIX", "UnixUser": { "Name": "root" } },
  "ttlSeconds": 3600
}
```
`snapshotId` を足すと、そのスナップショットからのクローンになります。出力の `alias` を S3 の `--bucket` に渡します。`accessPointName` は `AccessPointNamePrefix`（既定 `devclone-`）で始めます。
- NTFS のボリュームのクローンには、`fileSystemIdentity` に Windows ユーザーが要ります。
- `ttlSeconds` を省略すると `DefaultTtlSeconds` を使います。Provision は Cleanup の実行を開始して終わります。TTL を取り消すなら、その実行を `stop-execution` します。
- Cleanup は `ManagedByStack` タグのあるボリュームだけを消せます。Access Points の削除後は `DeleteVolume` を受け付けた時点で終わり、ボリュームの削除完了は待ちません。
- クローンを作る Lambda だけが必要な理由は、Step Functions の FSx モデルが `CloneConfiguration` を受け付けないためです（2026-11-29）。受け付けるようになれば、その状態を SDK 統合に置き換えます。

### ファイルポータルからの呼び出し
ファイルポータル（`solutions/amplify-portal`）のスナップショット画面の下に、この Provision ステートマシンを呼ぶ「S3 Access Points 付きのクローン」があります。ポータルはクローンの IAM を持たず、`states:StartExecution`（このステートマシンだけ）と実行状態の読み取りだけを持ちます。`portal-config.ts` に次を設定します。

| 設定項目 | 値 |
|---|---|
| `fsxCloneProvisionStateMachineArn` | スタックの出力 `ProvisionStateMachineArn`。未設定なら画面は「未設定」と表示し、ロールに `states:` の権限は付きません |
| `fsxCloneFileSystemUser` | Access Points が使う UNIX ユーザー名（1 つに固定）。**root 以外を指定します。** 未設定または root だとデプロイ（synth）が止まります |
| `fsxCloneAccessPointPrefix` | このスタックの `AccessPointNamePrefix` と同じ値（既定 `devclone-`） |

親ボリュームはポータルの `fsxFileSystemId` のファイルシステムのものだけを受け付け、SVM は親から取ります。利用者の入力でファイルシステムユーザーや SVM は選べません。保持時間は 1〜720 時間で、この時間を過ぎると Cleanup がクローンと Access Points を削除します。

## protection-baseline.yaml
```bash
aws cloudformation deploy --template-file protection-baseline.yaml --stack-name fsx-protection \
  --parameter-overrides FileSystemId=fs-0123456789abcdef0
```
- ポリシーだけが作られます。ボリュームへの割り当ては別です。
- `RetentionPeriod` は設定しません。設定するとスナップショットがロックされ、短くできません。
- SnapMirror 関係を作るには、宛先のファイルシステムで `FileSystemId` を指定し、`SourceVolumePath`（`svm:volume`）と既存の DP ボリュームの `DestinationVolumeId` を渡します。同じファイルシステム内で作成と削除を確かめました（東京、1 回）。関係は `UNINITIALIZED` で作られるので、`UpdateSnapmirrorRelationship` に `State=SNAPMIRRORED` を送って初期化します。512 MiB のデータを持つボリュームでは、初期化後も `TransferState` の `BytesTransferred` は 0 のままでした（宛先にはデータが届いていた、1 回の観測）。完了は `State` と `LagTimeInMinutes` で見ます。
- cfn-lint 1.56 は新しいリソース型を知らないので、3 リソースに `ignore_checks: [E3006]` を付けています。

## 後片付け
Provision が作ったクローンは TTL で消えます。スタックは `aws cloudformation delete-stack` で消します。親ボリュームには触りません。
