# ファイルポータルを ONTAP REST から FSx API へ移す設計

🌐 **Language / 言語**: 日本語 | [English](../en/portal-fsx-api-authz-design.md)

> **区分**: これは設計案です。画面はまだ FSx API に移っていません。各項目に出典の区分を付けます。**出典あり**は AWS ドキュメントの記載（URL を併記）、**実測**は [2026-11 アップデートのページ](fsx-ontap-2026-11-updates.md) に記録した 1〜2 回の測定、**提案**はこのページでの設計判断で、出典も実測もありません。サンプル実行の結果であり、本番の見積りではありません。認可の設計は法務・コンプライアンスの判断ではありません。

## 結論
ファイルポータル（`solutions/amplify-portal`）の 5 つの画面を、次の順で ONTAP REST API から Amazon FSx for NetApp ONTAP（以降 FSx for ONTAP）の FSx API へ移す案です。

1. SnapMirror の状態表示（読み取りのみ）
2. スナップショット
3. S3 Access Points 付きのクローン
4. クラスターピアと SVM ピア
5. バケットとのコピー

方針は 4 つです。

- **画面ごとに別の Lambda と別の IAM ロールにします。** 現在の `ResourceMgmtLambdaRole` は 1 つのロールが Secrets Manager、S3、DynamoDB、SVM 削除を持っています。FSx API の操作を足すと、1 つの侵害の影響範囲が広がります（提案）。
- **Cognito グループは現行の `storage-admin` を起点にします。** 新しいグループは、ピアの作成だけを分ける場合に限って検討します（提案）。
- **FSx API の読み取りは IAM でリソースを絞れません。書き込みは絞れます。** 絞れない読み取りは `Resource: "*"` を理由つきで残し、書き込みはファイルシステムの ARN とタグ条件で絞ります（出典あり、下の各画面）。
- **ONTAP REST に残す操作を明示します。** ロック（Tamperproof）、クォータ、ARP などです。

## 表記と出典
| 区分 | 意味 | 例 |
|---|---|---|
| 出典あり | AWS ドキュメントの記載。URL を示す | [Service Authorization Reference（FSx）](https://docs.aws.amazon.com/service-authorization/latest/reference/list_amazonfsx.html) |
| 実測 | [2026-11 アップデート](fsx-ontap-2026-11-updates.md) の「実機で確かめた結果」の番号（#1〜#5）。`ap-northeast-1`、第 1 世代 `SINGLE_AZ_1`、1〜2 回 | #2: クローンと S3 Access Points の作成 |
| 提案 | このページの設計判断 | ロールの分け方 |

## 現在の構成
| 項目 | 現在 | 出典 |
|---|---|---|
| 経路 | VPC 内の Lambda が ONTAP の管理エンドポイントへ HTTPS で接続し、Secrets Manager の資格情報を使う | [管理機能マップ](../../solutions/amplify-portal/docs/admin-capability-map.md) |
| ロール | リソース管理は `ResourceMgmtLambdaRole` 1 つ。スナップショットは `ListSnapshotsFunction`（`protectionQuery` / `protectionMutation`） | `solutions/amplify-portal/amplify/backend.ts` |
| FSx API の利用 | SVM の一覧と削除（`fsx:DescribeStorageVirtualMachines` は `*`、`fsx:DeleteStorageVirtualMachine` は SVM の ARN） | 同上 |
| 認可 | AppSync で `allow.authenticated()` か `allow.groups(["storage-admin"])`。ストレージ側の権限が最後の砦 | [ポータル認可モデル](portal-authorization-model.md) |
| ARN の組み立て | `least-privilege-arns.ts` が `Deployment`（partition / region / account）を受け取って ARN を返す | `solutions/amplify-portal/amplify/least-privilege-arns.ts` |

**認可の置き場所が変わります。** ONTAP REST では ONTAP 側のロールが最後の砦でした。FSx API では、呼び出す Lambda の IAM ロールの権限が最後の砦になります（提案、[アップデートのページ](fsx-ontap-2026-11-updates.md#ファイルポータルへの反映案) と同じ認識）。

## 共通の設計
### 経路とネットワーク
FSx API を呼ぶ Lambda は VPC に入れません。管理エンドポイントに届く必要がなく、`clone-with-s3ap.yaml` の Lambda と Step Functions は VPC なしで動きました（実測 #2）。VPC に入れると FSx のインターフェースエンドポイントか NAT が要るため、VPC 外に置く判断は `platformDiscoveryFunction` と同じです（`backend.ts` のコメント）。

### ファイルシステム ID の設定
現在のポータル設定には、ファイルシステム ID を持つ項目がありません（復旧用の `restoreAllowedFileSystemIds` だけがあります）。ARN を絞るために、新しい設定項目 `fsxFileSystemId` を足します（提案）。

- 形は `fs-` と 16 進数 8 桁以上です（出典あり: [CreateClusterPeer の FileSystemId の Pattern](https://docs.aws.amazon.com/fsx/latest/APIReference/API_CreateClusterPeer.html)）。
- 未設定のときは、`*` に落とさず synth で止めます（提案）。既存の `ontapSecretArn` は未設定を `*` に倒しますが、書き込み権限を `*` に倒すと全ファイルシステムが対象になるためです。読み取りは元から `*` です。

### ARN の形
| リソース | ARN | 出典 |
|---|---|---|
| file-system | `arn:${Partition}:fsx:${Region}:${Account}:file-system/${FileSystemId}` | [Service Authorization Reference](https://docs.aws.amazon.com/service-authorization/latest/reference/list_amazonfsx.html) |
| volume | `.../volume/${FileSystemId}/${VolumeId}` | 同上 |
| snapshot | `.../snapshot/${VolumeId}/${SnapshotId}` | 同上 |
| storage-virtual-machine | `.../storage-virtual-machine/${FileSystemId}/${StorageVirtualMachineId}` | 同上 |
| snapmirror-relationship | `.../snapmirror-relationship/${FileSystemId}/${VolumeId}/${SnapmirrorRelationshipId}` | 同上 |
| cluster-peer | `.../cluster-peer/${FileSystemId}/${ClusterPeerId}` | 同上 |
| svm-peer | `.../svm-peer/${FileSystemId}/${StorageVirtualMachineId}/${StorageVirtualMachinePeerId}` | 同上 |

**snapshot の ARN にはファイルシステム ID が入りません。** 入るのはボリューム ID です。ファイルシステムで絞るには、ボリューム ID の列挙か、タグ条件（下記）が要ります。

### タグ条件
`aws:ResourceTag/${TagKey}` と `aws:RequestTag/${TagKey}` は、FSx のサービス認可リファレンスが、スナップショットの削除、ボリュームの作成、クラスターピアの作成などに対して条件キーとして挙げています（出典あり）。条件キーの一覧に載るのは、この 2 つ、`aws:TagKeys`、`fsx:ParentVolumeId`、`fsx:StorageVirtualMachineId`、`fsx:SnapmirrorSourcePath` などです。

- **実測した使い方**: クローン作成時に `aws:RequestTag/ManagedByStack` を要求し、削除時に `aws:ResourceTag/ManagedByStack` で絞りました（実測 #2、#4）。
- **提案**: ポータルが作るボリューム、スナップショット、Access Points の元になるボリュームに、タグ `ManagedBy=portal` を付け、削除と Access Points の取り外しはこのタグで絞ります。ポータル以外が作ったものは、ポータルから削除できません。この挙動は意図したもので、UI で理由を表示します（失敗モード 2）。
- `fsx:ParentVolumeId` と `fsx:StorageVirtualMachineId` は `CreateVolume` の条件キーとして載っていますが、ONTAP のクローン作成（`CloneConfiguration`）で評価されるかは確かめていません。使う前に、拒否されるべき要求で拒否されることを確かめます。
- ピアのアドレス（`PeerAddresses`）や `AllowedSvmMode` を IAM の条件で絞る手段は、上の条件キーの一覧にありません。これらは Lambda 側の許可リストで検査します（提案、画面 4）。

### 読み取り操作はリソースで絞れません
`DescribeSnapshots`、`DescribeSnapmirrorRelationships`、`DescribeClusterPeers`、`DescribeStorageVirtualMachinePeers`、`DescribeVolumes`、`DescribeS3AccessPointAttachments` は、サービス認可リファレンスで対象リソースの種類が空です（出典あり）。`least-privilege-arns.ts` の冒頭にある既存の記述と同じです。したがって `Resource: "*"` を理由つきで残します。応答の絞り込みは次のとおりです。

- `DescribeSnapmirrorRelationships` は、要求の `Filters` に `file-system-id` を渡せます（出典あり: [API リファレンス](https://docs.aws.amazon.com/fsx/latest/APIReference/API_DescribeSnapmirrorRelationships.html)。フィルターは 1 件まで）。ポータルの Lambda はこれを常に付けます（提案）。
- 付けないリクエストは、同じアカウントとリージョンの別ファイルシステムの関係も返します。IAM で防げないので、コードと単体テストで固定します（提案）。

### 監査と相関
- FSx のすべての API 呼び出しは CloudTrail にイベントとして記録されます（出典あり: [FSx for ONTAP の API 呼び出しの CloudTrail 記録](https://docs.aws.amazon.com/fsx/latest/ONTAPGuide/logging-using-cloudtrail-win.html)）。
- **呼び出し元は Lambda のロールで、操作した Cognito ユーザーは CloudTrail に残りません。** 既存の「ポータル操作履歴」と同じ形です（[ポータル認可モデル](portal-authorization-model.md#監査の-2-つのソース)）。ポータルの台帳（DynamoDB）に、`userId`・グループ・操作名・対象 ID・要求 ID を書き、CloudTrail とは要求 ID で突き合わせます（提案）。
- 要求 ID の渡し方として、`CreateClusterPeer` は冪等性のための `ClientRequestToken` を持ちます（出典あり）。ほかの操作の同等の項目は、操作ごとに API リファレンスで確認してから使います（未確認）。

## 画面ごとの設計
### 画面 1: SnapMirror の状態表示（読み取りのみ）
| 項目 | 内容 |
|---|---|
| 呼ぶ API | `DescribeSnapmirrorRelationships`。応答に `Healthy`、`LagTimeInMinutes`、`Lifecycle`、`State`、`TransferState`、`UnhealthyReason` が含まれます（出典あり: [API リファレンス](https://docs.aws.amazon.com/fsx/latest/APIReference/API_DescribeSnapmirrorRelationships.html)） |
| Cognito グループ | `storage-admin`（現在の SnapMirror パネルと同じ）。`auditor` に読み取りを開くかは別の判断で、この PR では開けません（提案） |
| AppSync | 読み取り用の別フィールド（例: `fsxReadQuery`）を新設し、`allow.groups(["storage-admin"])`（提案） |
| IAM アクション | `fsx:DescribeSnapmirrorRelationships` のみ |
| リソース | `*`（対象リソースの種類が空。出典あり） |
| ロール | 専用ロール 1 つ。Secrets Manager、S3、DynamoDB は持たせない。台帳への書き込みだけは別に必要（下の「監査と相関」） |
| CloudTrail | `DescribeSnapmirrorRelationships` |
| 実測 | ONTAP で作った関係が AWS の API に出るかは、アップデートのページの手順 2 で確かめる項目で、まだ結果がありません。移す前に 1 回実行します |

**移した後の差**: 今のパネルは宛先が当該クラスターにある関係だけを表示します（[管理機能マップ](../../solutions/amplify-portal/docs/admin-capability-map.md)）。FSx API の一覧が同じ範囲を返すかは、未確認です。確認するまで、既存の REST の画面を消さず、FSx API 版を並べて表示します（提案）。

### 画面 2: スナップショット
| 操作 | API | Cognito グループ | IAM アクションとリソース |
|---|---|---|---|
| 一覧 | `DescribeSnapshots` | 認証済み全員（現行の `protectionQuery` と同じ） | `fsx:DescribeSnapshots`、`*` |
| 作成 | `CreateSnapshot` | `storage-admin` | `fsx:CreateSnapshot` を、`volume/${FileSystemId}/*` と `snapshot/*/*` に。`fsx:TagResource` を、`aws:RequestTag/ManagedBy` が `portal` の要求だけに（提案） |
| 削除 | `DeleteSnapshot` | `storage-admin` | `fsx:DeleteSnapshot` を `snapshot/*/*` に、`aws:ResourceTag/ManagedBy` が `portal` のものだけ（提案） |

- `CreateSnapshot` の対象リソースは snapshot と volume の両方です（出典あり）。
- **ロックされたスナップショットの削除を FSx API で行ったときの挙動は未測定です。** ロック（Tamperproof）の有効化と設定は ONTAP REST に残し、削除ボタンはロック済みのスナップショットでは出しません（提案）。ロックの状態は ONTAP REST の読み取りで取る必要があるため、一覧は FSx API と ONTAP REST の両方を使う画面になります。両経路を持つ間は、VPC 内の Lambda を残します。
- ポリシーが自動で作るスナップショットにはタグがなく、条件つきの削除は拒否されます。意図した挙動ですが、UI は理由を示します（失敗モード 2）。
- スナップショットポリシーの作成や割り当ては `CreateSnapshotPolicy` などが FSx API にあります（出典あり）が、この PR の範囲に入れません。ONTAP REST のままです。

### 画面 3: S3 Access Points 付きのクローン
| 操作 | API | Cognito グループ | IAM |
|---|---|---|---|
| クローン作成 | `CreateVolume`（`CloneConfiguration`） | `storage-admin` | `fsx:CreateVolume` を `volume/${FileSystemId}/*` と `storage-virtual-machine/${FileSystemId}/*` に（元がスナップショットなら `snapshot/*/*` も）。`fsx:TagResource` を `aws:RequestTag/ManagedByStack` つきで |
| Access Points 付与 | `CreateAndAttachS3AccessPoint` | `storage-admin` | `fsx:CreateAndAttachS3AccessPoint` を `volume/${FileSystemId}/*` に。`s3:CreateAccessPoint`、`s3:GetAccessPoint`、`s3:PutAccessPointPolicy` を `accesspoint/<接頭辞>*` に |
| 取り外しと削除 | `DetachAndDeleteS3AccessPoint`、`DeleteVolume` | `storage-admin` | 両方を `volume/${FileSystemId}/*` に、`aws:ResourceTag/ManagedByStack` 条件つき。`s3:GetAccessPoint`、`s3:DeleteAccessPoint` を `accesspoint/<接頭辞>*` に |

- 出典あり: Access Points の作成に要る権限は `fsx:CreateAndAttachS3AccessPoint`、`s3:CreateAccessPoint`、`s3:GetAccessPoint` で、`s3:PutAccessPointPolicy` は任意の Access Point ポリシーを付けるときに要ります（[Creating an access point](https://docs.aws.amazon.com/fsx/latest/ONTAPGuide/fsxn-creating-access-points.html)）。
- 実測: この IAM の形は `infrastructure/fsx-native-data-management/clone-with-s3ap.yaml` で動きました（#2、#4）。**ポータルの Lambda に同じ権限を直接持たせず、このテンプレートの 2 つの Step Functions（Provision と Cleanup）を `states:StartExecution` で呼ぶ形を第一案にします**（提案）。理由は 3 つです。
  1. 検証済みの IAM がテンプレート側に閉じ、ポータルのロールは `StartExecution` と状態の読み取りだけで済みます。
  2. テンプレートは `infrastructure/` の配下で、IAM Policy Validation の対象です（下の「cdk-nag と IAM 検証への影響」）。
  3. TTL による自動削除が既にあります（実測 #4）。
- **Access Points の「ファイルシステムユーザー」**: 実測の Provision は UNIX の root を指定しました（#2）。ポータルから渡すときは、設定で固定した非特権のユーザーだけを許可し、利用者の入力で root を選べないようにします（提案）。
- 注意（実測）: 消えた Access Points に対する `DetachAndDeleteS3AccessPoint` は、タグ条件が評価できず `not authorized` になります。Cleanup の再実行は Access Points が残っている間だけ通ります。残ったボリュームは `delete-volume` で手で消します（アップデートのページ「見つかった制約」）。
- 注意（実測）: Step Functions の FSx モデルは `CloneConfiguration` を受け付けませんでした。クローンを作る 1 呼び出しだけ Lambda です。Lambda には botocore 1.44.10 以降が要り、boto3 を固定して同梱しています。
- 現在の「スナップショットからの復元」は FlexClone を Step Functions で作り、認証済み全員が呼べます（[ポータル認可モデル](portal-authorization-model.md)）。S3 Access Points 付きのクローンは新しいデータの入口を作るので、**グループは `storage-admin` に限ります**（提案）。

### 画面 4: クラスターピアと SVM ピア
| 操作 | API | Cognito グループ | IAM |
|---|---|---|---|
| 一覧 | `DescribeClusterPeers`、`DescribeStorageVirtualMachinePeers` | `storage-admin`、`peering-admin` | 両方 `*`（対象リソースの種類が空。出典あり） |
| クラスターピア作成 | `CreateClusterPeer` | `peering-admin`（決定済み、下記） | `fsx:CreateClusterPeer` を `cluster-peer/${FileSystemId}/*` と `file-system/${FileSystemId}` に（出典あり） |
| SVM ピア作成 | `CreateStorageVirtualMachinePeer` | `peering-admin` | 同アクションを `storage-virtual-machine/${FileSystemId}/*` と `svm-peer/${FileSystemId}/*/*` に（出典あり） |
| 変更 | `UpdateClusterPeer`、`UpdateStorageVirtualMachinePeer` | `peering-admin` | `cluster-peer/...`、`svm-peer/...` |
| 削除 | `DeleteClusterPeer`、`DeleteStorageVirtualMachinePeer` | `peering-admin`、`confirm: true` を要求 | 同じ ARN |

- **`CreateClusterPeer` は、同一 AWS アカウントの外にある ONTAP クラスターへの入口です。** API の説明は、ピアの相手を別の FSx for ONTAP ファイルシステム、または ONTAP クラスターと述べています（出典あり: [Service Authorization Reference](https://docs.aws.amazon.com/service-authorization/latest/reference/list_amazonfsx.html)、[API リファレンス](https://docs.aws.amazon.com/fsx/latest/APIReference/API_CreateClusterPeer.html)）。
- **パスフレーズは Secrets Manager のシークレットの ARN で渡します**（`PassphraseSecretArn`、プレーンテキストのシークレット、ファイルシステムと同じリージョン。出典あり）。現在の REST 版の「生成して 1 回だけ画面に表示する」手順は、この方式では成り立ちません。**決定（2026-12-01、プロジェクトの持ち主）: ポータルがシークレットを作ります。** 作成には `secretsmanager:CreateSecret` と、作ったシークレットの削除（`secretsmanager:DeleteSecret`）が要り、ロールの影響範囲が増えます。範囲を抑える条件を次のとおりにします（提案）。(1) ピア専用のロール（画面 4 のロール）だけがこの権限を持つ。(2) シークレットの名前を固定の接頭辞（例 `fsx-peer-passphrase/`）で始め、IAM の `Resource` をその接頭辞に絞る。(3) パスフレーズはサーバー側で生成し、画面にも CloudTrail のパラメーターにも出さない（`GetSecretValue` を画面のロールに与えない）。(4) 作成に失敗したピアのシークレットは、その場で削除する。(5) AWS 管理キーのシークレットは `PassphraseSecretArn is not accessible` で断られたため、カスタマー管理の KMS キーで暗号化する（[実測、2026-11-22](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/blob/main/docs/ja/domains/data-protection/notes/console-snapmirror-and-snapshot-policies-use-unpublished-api-operations.md)）。そのキーの利用権限と、FSx 側に要る権限は未確認です。
- `AllowedSvmMode`（`ALL` / `NONE` / `SPECIFIED`）は要求のパラメーターで、IAM の条件キーではありません。ポータルは `ALL` を拒否し、`SPECIFIED` と `NONE` だけを受けます（提案）。
- `PeerAddresses` は、Lambda の設定にある許可リスト（相手の intercluster LIF のアドレス範囲）と照合します（提案）。許可リストが空なら作成を拒否します。
- **決定（2026-12-01、プロジェクトの持ち主）: `peering-admin` グループを新設します。** ピアの作成、変更、削除、パスフレーズのシークレットの作成は、このグループだけが呼べます。一覧は `storage-admin` と `peering-admin` の両方が読めます（提案）。`amplify/auth/resource.ts` の `groups` に宣言し、precedence を明示します。宣言を忘れると新規デプロイで画面が丸ごと消えます（[ポータル CDK の罠](../agent/portal-cdk-quality-gates.md)）。グループの追加は PR 0 に含め、画面 4 の PR より先に入れます。

**実装した内容（画面 4、実装 PR）**
- 一覧は `fsxReadQuery` の `listClusterPeers` と `listSvmPeers`。`file-system-id` のフィルターを 1 つだけ送り、別のファイルシステムの行は捨てます（`DescribeSnapshots` で複数のフィルターが絞り込みにならなかった実測に合わせた）。`Describe*` の 2 つは対象リソースの種類が空（出典あり、Service Authorization Reference を 2026-12-01 に読んだ）なので `*` です。
- 書き込みは専用の `FsxPeerWriteFunction`（VPC 外、ONTAP 資格情報なし、専用ロール）と、`peering-admin` だけが呼べる `fsxPeerMutation`。`storage-admin` は名指ししていません。操作は `createClusterPeer`、`createSvmPeer`、`updateSvmPeer`（アプリケーションの変更）、`deleteClusterPeer`、`deleteSvmPeer`（どちらも `confirm: true` が要る）です。`UpdateClusterPeer` は呼びません。
- `AllowedSvmMode=ALL` は拒否し、`SPECIFIED` と `NONE` だけを受けます。`SPECIFIED` の SVM は設定したファイルシステムのものに限ります。
- `PeerAddresses` は、設定 `fsxPeerAllowedCidrs`（CIDR のリスト）に Python の `ipaddress` モジュールで照合します。リストが空なら作成はすべて拒否します。`/0` は synth で止めます。
- パスフレーズは `secrets` モジュールで生成する英数字 32 文字です（ONTAP の既定のポリシーは 8 文字以上を要求し、上限は記載を見つけられなかった。出典: [NetApp のドキュメント](https://docs.netapp.com/us-en/ontap-system-manager-classic/peering/task_preparing_for_cluster_peering.html)）。名前が `fsx-peer-passphrase/` で始まる新しいシークレットに、設定 `fsxPeerPassphraseKmsKeyArn` のカスタマー管理キーで保存し、タグ `ManagedBy=portal` を付けます。KMS キーが未設定なら作成を拒否します。
- パスフレーズは応答にも、ログにも、監査行にも入れません。FSx への要求に入るのはシークレットの ARN だけです。FSx が作成を断った場合（サービスがエラーコードを返した場合）は、そのシークレットを `ForceDeleteWithoutRecovery` で即時に削除します。この指定は、今の呼び出しで作ったばかりのシークレットの巻き戻しにだけ使います。タイムアウトなどで結果が分からない場合は、ピアが作られている可能性があるのでシークレットを残し、応答でその ARN を知らせます。
- **パスフレーズが操作者に届く経路**: 画面には出しません。応答と一覧は、シークレットの ARN だけを返します。操作者はその ARN を手がかりに、自分の IAM 権限（`secretsmanager:GetSecretValue` と、キーの `kms:Decrypt`）で Secrets Manager から値を読み、相手のクラスターで同じ値を入れてピアを作ります。ポータルのロールは `GetSecretValue` を持ちません。値を読める人は、キーポリシーと IAM で決まります。
- 削除は、`ListTagsForResource` で `ManagedBy=portal` を確かめてから呼びます。ポータル外で作られたピアは、一覧に「ポータル外」と出て、削除のボタンは出ません。IAM も `aws:ResourceTag/ManagedBy` で同じ条件を課します。パスフレーズのシークレットは、ピアを削除しても消しません。
- 作成の権限（`CreateClusterPeer`、`CreateStorageVirtualMachinePeer`、`TagResource`、Secrets Manager と KMS）は、`fsxPeerAllowedCidrs` と `fsxPeerPassphraseKmsKeyArn` の両方が設定されたときだけロールに付きます。どちらかが未設定なら、作成の応答は `configured: false` で、ほかの画面は影響を受けません。
- SVM ピアのアプリケーションは `SNAPMIRROR` と `FLEXCACHE` だけを受けます。`FILE_COPY` と `LUN_COPY` は、別のクラスターとのピアで ONTAP がエラー 9895996 で拒否した実測（[Playbook のノート](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/blob/main/docs/ja/domains/data-protection/notes/console-snapmirror-and-snapshot-policies-use-unpublished-api-operations.md)）に合わせて外しています。画面の説明には、SVM ピアは宛先側のファイルシステムからも作る必要があったと書いています。これは 2026-11-22 の観測（2 つのファイルシステムで、両側から作った）です。2026-12-21 の確認で、「両側から作る必要がある」はそのままの形では成り立たなくなりました。東京の 1 つのファイルシステム（同じファイルシステムの 2 つの SVM、クラスターピアなし、第 1 世代の `SINGLE_AZ_1`）で、片側から作った SVM ピアは 8 から 21 秒で `PEERED` になり（4 回）、もう一方の SVM ピアは承認の操作なしで、114 秒後、208 秒後、5 分 39 秒から 6 分 34 秒後（各 1 回）に現れました。現れる前に SnapMirror の関係を作ると `BadRequest` で断られ、宛先側からも SVM ピアを作ると、約 41 秒後に関係を作れました。引き続き成り立つのは、関係の作成に宛先 SVM から見た SVM ピアが要ることです。そのピアは数分以内に自動で現れ、待たずに進めるにはもう一方の側からも作れます。確認していないのは、コンソールの選択画面と「ボリュームのレプリケート」、クラスターピアのある別のファイルシステムの間、許可する SVM を限った `AllowedSvmMode`、ONTAP のバージョンです。そのためポータルの作成の流れは、関係を作る前に、もう一方の側のピアが現れるのを待つか、もう一方の側から作る必要があります。画面の説明は 2026-11-22 の文言のままで、ここでは変えていません（[Playbook のノート](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/blob/09f323031b37ada9237368f425eeb50a0a5b6bbd/docs/ja/domains/data-protection/notes/console-snapmirror-needs-the-svm-peer-on-the-destination-side.md)）。
- ONTAP のエラーコードは、`LifecycleTransitionReason` の値をそのまま一覧に出します。
- UI は、既存の ONTAP REST の画面（`PeeringManager`）の下に並べました。`usePortalRole` の `canManagePeers`（`peering-admin` グループ）が真のときだけ、作成と削除の操作が出ます。ポータルの「リソース管理」の節は `storage-admin` にだけ見えるため、`peering-admin` だけのアカウントはこの画面を開けません（当面は `storage-admin` との兼任が前提。表示条件の修正は別の PR で行う、2026-12-01 の決定）。 <!-- allow:not-a-claim: describes what this app permits, not a vendor limit -->

### 画面 5: バケットとのコピー
| 項目 | 内容 |
|---|---|
| 呼ぶ API | S3 の `CopyObject` と `UploadPartCopy`（FSx API ではなく S3 API） |
| Cognito グループ | `contributor` 以上かつ `external` でない（ファイルの書き込みと同じ。[ポータル認可モデル](portal-authorization-model.md)） |
| 範囲 | 既存のパス境界（`groupPathPrefixes`）を、コピー元とコピー先の両方に適用します（提案）。`storage-admin` の迂回は `external` を持たないことが条件、という既存の規則に従います |
| IAM | コピー元に `s3:GetObject` と `s3:GetObjectTagging`、コピー先に `s3:PutObject` と `s3:PutObjectTagging`（IAM のアクション名は `s3:GetObject` と `s3:PutObject` で、`CopyObject` 用の別名はない。[ポータル CDK の罠](../agent/portal-cdk-quality-gates.md)）。リソースは対象の Access Point とバケットの ARN。Access Point の ARN は `scopeS3ApArns` でリージョンとアカウントを埋める |
| サイズの上限 | 1 回の `CopyObject` は 5 GiB 超で `InvalidRequest`。その場合は `UploadPartCopy`（実測: アップデートのページ「バケットとのサーバー側コピーの実測」、出典は Playbook のノート） |
| 引き継がれないもの | 所有者、モード、更新時刻（同上）。UI は「権限は引き継がれない」と表示します（提案） |
| CloudTrail | S3 のデータイベント `CopyObject`、`UploadPart`（データイベントの記録を有効にした場合のみ）。呼び出し元はロールで、利用者は台帳で追います |
| AD 参加 SVM | Access Points のデータ操作はすべて AD ドメインコントローラーへの到達性を要求します（[AD 参加 SVM の前提](ad-joined-svm-s3ap-prerequisites.md)） |

## 操作ごとにロールを分ける理由
| 分ける単位 | 理由 | 区分 |
|---|---|---|
| 読み取りと書き込み | 読み取りのロールは書き込みの権限を持たず、台帳の書き込みも別にすることで、画面の不具合が状態変更に化けません | 提案 |
| 画面 2、3、4 の書き込み | スナップショットの誤削除、クローンによる新しいデータの入口、外部クラスターへのピアでは、失う範囲が違います | 提案 |
| **クラスターピアの作成** | `CreateClusterPeer` は AWS の外の ONTAP につながる入口です。同じロールがスナップショットも削除できると、1 つの侵害で外部にデータの転送経路を開けます。ロールを分ければ、スナップショット側が侵害されてもピアは作れません | 出典あり（API の説明）＋提案 |
| 既存の `ResourceMgmtLambdaRole` | シークレット、S3、DynamoDB、SVM 削除を既に持ちます。FSx API の書き込みを足さず、新しい Lambda に移します | 提案 |

ロールの分け方は、既存の `ResourceMgmtLambdaRole` のコメントにある方針（権限を狭める。`platformDiscoveryFunction` は FSx 読み取りだけを別の関数に置いた）と同じ向きです。

## 監査証跡
| 操作 | CloudTrail の eventName | 利用者の記録 |
|---|---|---|
| 状態の読み取り | `DescribeSnapmirrorRelationships`、`DescribeSnapshots`、`DescribeClusterPeers`、`DescribeStorageVirtualMachinePeers` | 台帳には書かない（読み取りが多いため）。必要なら画面 1 のみ書く（提案） |
| スナップショット | `CreateSnapshot`、`DeleteSnapshot` | 台帳に `userId`、グループ、スナップショット ID |
| クローン | `CreateVolume`、`CreateAndAttachS3AccessPoint`、`DetachAndDeleteS3AccessPoint`、`DeleteVolume`。S3 側は `CreateAccessPoint`、`DeleteAccessPoint` | 台帳に `userId`、元のボリューム ID、Access Point 名、TTL |
| ピア | `CreateClusterPeer`、`UpdateClusterPeer`、`DeleteClusterPeer`、`CreateStorageVirtualMachinePeer`、`UpdateStorageVirtualMachinePeer`、`DeleteStorageVirtualMachinePeer` | 台帳に `userId`、`PeerAddresses`、`AllowedSvmMode` |
| コピー | `CopyObject`、`UploadPartCopy`（データイベント） | 台帳に `userId`、コピー元とコピー先のキー |

- eventName が API 名と一致する点は、FSx のすべての API 呼び出しが記録されるというドキュメントの記載（出典あり）に基づく読みで、個々の eventName は実際のイベントで確かめていません。実装 PR で 1 件ずつ確認します。
- 台帳には `userId` と Cognito の `sub` を書き、メールアドレスは書きません（提案）。
- ピアの作成、変更、削除は、`UnattributedContainmentActions` と同じ型の警告を検討します。AppSync を経由しない呼び出しが届いたとき、警告を出します（提案、[ポータル認可モデル](portal-authorization-model.md#lambda-を直接呼ばれた場合の扱い)）。

## 失敗モードと UI の表示
| # | 失敗 | 原因 | UI の表示 | 区分 |
|---|---|---|---|---|
| 1 | `AccessDeniedException` | Lambda のロールに権限がない、またはグループの設定漏れ | 「この操作の権限がありません」と操作名を表示。再試行ボタンは出さない。管理者向けに CloudTrail の要求 ID を表示 | 提案 |
| 2 | ポータルが作っていないスナップショットやボリュームの削除が拒否される | タグ条件（`aws:ResourceTag/ManagedBy`）を満たさない | 実行前に `ListTagsForResource` でタグを読み、「ポータル以外が作成したボリュームです」と表示して、削除の API は呼ばない | 提案。`fsx:ListTagsForResource` は FSx のアクション（出典あり） |
| 3 | 作成が非同期で、状態が `CREATING` のまま返る | `CreateClusterPeer` は `CREATING` のまま返る（出典あり）。クローンは要求の約 2 秒後に API に現れ、約 57 秒で `CREATED`（実測 #1） | 「作成中」と表示し、状態を数秒おきに読む。タイムアウトは Access Points 付きで 110 秒と 79 秒の実測（#2）を目安に、余裕を持たせて決める（値は実装 PR で確定） | 出典あり・実測 |
| 4 | クローンは作れたが Access Points の付与が失敗 | `CreateAndAttachS3AccessPoint` の拒否、Access Point 名の衝突 | 「クローンは作成済み、Access Points は未付与」と分けて表示し、付与の再試行と、クローンの削除を並べて出す | 提案 |
| 5 | Cleanup 後の再実行が `not authorized` | 消えた Access Points に対する `DetachAndDeleteS3AccessPoint`（実測） | 「Access Points は削除済み。残ったボリュームは手動で削除してください」とボリューム ID を表示 | 実測 |
| 6 | ピアが確立しない | 相手側の承認待ち、または宛先のアドレスへの経路がない。`ClusterPeer` の応答は `Lifecycle` と `LifecycleTransitionReason.OntapError` を持つ（出典あり） | ONTAP のエラーコードとメッセージをそのまま表示し、相手側の承認が要る旨を添える | 出典あり・提案 |
| 7 | SnapMirror が不健全、遅れている | `Healthy` が `false`、`UnhealthyReason` あり、`LagTimeInMinutes` が閾値超過 | 理由と遅れを表示。閾値は設定で決める（ここでは数値を決めない）。`UNINITIALIZED` は「転送が始まっていません」と表示（実測 #5） | 出典あり・実測 |
| 8 | コピーが `InvalidRequest` | 1 回の `CopyObject` が 5 GiB 超 | 自動で `UploadPartCopy` に切り替える。切り替えられない場合はサイズ超過と表示 | 実測（Playbook の記録） |
| 9 | Lambda の SDK が古く `CloneConfiguration` を受け付けない | 同梱の botocore が古い | デプロイ時に拒否（単体テストでバージョンを固定）。実行時は汎用エラーではなく「SDK の版」と表示 | 実測 |
| 10 | 一覧が AWS 側と食い違う | FSx API 版と ONTAP REST 版の両方を並べる間の差 | 両方の取得時刻と件数を併記し、食い違いを隠さない | 提案 |

## ONTAP REST に残すもの
次の操作は ONTAP REST のままです。アップデートのページが VPC 内 Lambda の残る操作として挙げているもので、この設計では変えません。

| 操作 | 理由 |
|---|---|
| スナップショットのロック（Tamperproof）、ロックの有効化、保持期間 | 不可逆の操作。FSx API でのロックの扱いは未測定。確認と影響範囲の提示を既存のまま維持（[ポータル認可モデル](portal-authorization-model.md)） |
| SnapMirror の break、resync、一時停止、再開、転送中止、即時更新 | この設計の画面 1 は読み取りのみ。`UpdateSnapmirrorRelationship` で `State=SNAPMIRRORED` を送ると初期化できることは確認済み（実測 #5）だが、他の状態遷移は未測定 |
| クォータ、Qtree、エクスポートポリシー、SMB 共有、名前マッピング、QoS | アップデートのページが ONTAP REST のままと記載している操作（「VPC 内 Lambda が引き続き必要な操作」） |
| ARP/AI、Vscan、FPolicy、FlexCache の作成 | 同上 |
| クラスター情報、LIF、プロトコル、DNS | 対象の 5 画面に含まれない |
| スナップショットポリシーの割り当て | `CreateSnapshotPolicy` は FSx API にあるが、ボリュームへの割り当ての更新時の挙動は未確認（アップデートのページ「まだ確かめていないこと」） |

VPC 内の Lambda と `fsxadmin` 相当のシークレットは、これらのために残ります。

## cdk-nag と IAM 検証への影響
| 項目 | 内容 | 区分 |
|---|---|---|
| cdk-nag | 新しい読み取りの文（`Resource: "*"`）は `AwsSolutions-IAM5` の所見になります。CI は `security/cdk-nag-baseline.txt` と比較し、記録にない所見で落ちます。新しい所見は、理由つきで同じ PR に追加します | [ポータル CDK の品質ゲート](../agent/portal-cdk-quality-gates.md)、提案 |
| ワイルドカードの上限 | `backend-assertions.test.ts` が CDK の IAM ロールのワイルドカードの個数に上限（15）を置いています。読み取りの文が増えるとこの上限に近づくので、上限を引き上げる判断は、ワイルドカードの理由を示す PR の中で行います | 同上、提案 |
| 理由コメント | `resources: ["*"]` には `// Restrict to ... in production` 形式の理由が要ります。読み取りの `*` は「対象リソースの種類が空」と書きます | 同上 |
| ARN の組み立て | `least-privilege-arns.ts` に FSx の ARN を返す関数を足し、`Deployment` を引数に取る形に揃えます。`Aws.*` を直接読む関数は、単体テストではトークンの比較になります（同ファイルの冒頭の説明） | 提案 |
| IAM Policy Validation | ワークフローは `solutions/amplify-portal/amplify/**` の変更で起動しますが、検査するテンプレートは `solutions/industry` の `template.yaml` と `infrastructure/` の YAML です（`.github/workflows/iam-policy-validation.yml` を読んだ結果）。ポータルの CDK が生成する IAM は、この手順では検査されません | 観察 |
| 対策 | クローン用の IAM は `infrastructure/fsx-native-data-management/` のテンプレートにあり、検査の対象です。画面 2、4 の IAM は CDK にあるため、synth した出力を同じ検査に渡す変更を別 PR で検討します | 提案 |
| 新グループ | `peering-admin` を `defineAuth` の `groups` に宣言し、グループ宣言の drift 検査を通します（決定済み、PR 0） | 決定＋提案 |
| 新しい Lambda | Python 3.13、ARM64、タイムアウトと説明を明示します。AppSync のデータソースは API と同じスタックに置きます（クロススタックは不可） | [ポータル CDK の品質ゲート](../agent/portal-cdk-quality-gates.md) |
| ディスパッチ | `client.mutations.*` を直接呼ばず `src/lib/dispatch.ts` を通し、ハンドラーの引数を変えたら `src/lib/dispatchActions.ts` を再生成します | `AGENTS.md` |
| UI の文字列 | `ja.ts` に先に足し、他の 7 言語を足します。「SnapMirror」「FlexClone」「ARN」などの技術用語は訳しません。ハードコードしません | [ポータルの国際化](../agent/portal-i18n.md) |

## PR の分割とテスト計画
画面ごとに別 PR にします。1 つ前の PR が入るまで次を始めません（提案）。

| PR | 内容 | テスト |
|---|---|---|
| 0（準備） | `peering-admin` グループの宣言、`fsxFileSystemId` の設定項目と synth 時の形の検査、`least-privilege-arns.ts` の FSx 関数、台帳の項目、ロールの雛形 | ARN 関数の単体テスト（リテラルの期待値）。未設定で synth が止まること。`make drift` |
| 1 | SnapMirror の状態（読み取り）。専用 Lambda、専用ロール、`fsxReadQuery` | ハンドラーの単体テスト（`file-system-id` フィルターが常に付くこと）。**付けない版で落ちることを一度確認する**。cdk-nag の基準値の更新。実機: アップデートのページの手順 2 を実行し、REST の一覧と件数を比べる |
| 2 | スナップショット（一覧、作成、削除）。タグ条件 | ハンドラーの単体テスト。タグなしのスナップショットの削除が実行前に止まること。ロック済みの扱い。実機: 作成と削除を 1 回ずつ、拒否される操作を 1 回 |
| 3 | クローン（Step Functions の呼び出し） | ロールが `StartExecution` と読み取りだけを持つことの synth テスト。ファイルシステムユーザーが許可リスト外で拒否されること。実機: 実測 #2 と同じ手順を、ポータルの画面から 1 回 |
| 4 | ピア（作成、変更、削除）。専用ロール | `PeerAddresses` の許可リスト外と `AllowedSvmMode=ALL` が拒否されること。`confirm: true` なしで削除が拒否されること。AppSync を経由しない呼び出しの警告。実機: 同一アカウントの 2 つ目のファイルシステムとの間のピアを 1 回 |
| 5 | バケットとのコピー | パス境界が両端に適用されること（境界のコードを無効にして落ちることを確認）。5 GiB 超の切り替え。`external` の拒否。実機: 小さいファイルと 5 GiB 超のファイル |

全 PR 共通: `make test-quick`、`make lint`、`make drift`、`npm run build`、`npm test`、`npm run nag`（`solutions/amplify-portal`）。実機の確認は別途承認を得て行い、結果は区分（実測）を付けて記録します。

## まだ確かめていないこと
- ONTAP で作った SnapMirror の関係が `DescribeSnapmirrorRelationships` に出るか、宛先が当該クラスターにある関係だけを返すか
- ロック済みのスナップショットを FSx API で削除したときの挙動
- `fsx:ParentVolumeId` と `fsx:StorageVirtualMachineId` が ONTAP のクローン作成で評価されるか
- `CreateClusterPeer` の `PassphraseSecretArn` のシークレットに、呼び出し元のロールと FSx の側それぞれが何の権限を要するか
  - 実装では、呼び出し元のロールに `kms:GenerateDataKey`、`kms:Encrypt`、`kms:Decrypt`、`kms:DescribeKey` を、設定したキーに限り、`kms:ViaService` を Secrets Manager に絞って付けました。この 4 つが `CreateSecret` に過不足ないかは、実機で確かめていません（Secrets Manager のキーポリシーの例を根拠にした仮定）。
  - FSx の側は、Playbook の実測でコンソール経由では、キーポリシーに `fsx.amazonaws.com` の `kms:Decrypt` と `kms:DescribeKey`、シークレットのリソースポリシーに `fsx.amazonaws.com` の `secretsmanager:GetSecretValue` と `DescribeSecret` を足した構成が通りました。ポータルはこのどちらも作りません（`PutResourcePolicy` を持たず、キーポリシーはポータルの外の持ち物）。ポータルが作るシークレットでこの構成が要るかは未確認です。**決定（2026-12-01、プロジェクトの持ち主）: 実機で `PassphraseSecretArn is not accessible` が出た場合は、ポータルのロールに、`fsx-peer-passphrase/` で始まるシークレットに限った `secretsmanager:PutResourcePolicy` を足し、作成したシークレットに FSx の読み取りを許すリソースポリシーを付けます。** キーポリシーはキーの持ち主が用意します。
- `ManagedBy=portal` のタグを `CreateClusterPeer` と `CreateStorageVirtualMachinePeer` の `Tags` で付けたときに、`fsx:TagResource` の `aws:RequestTag` 条件が評価されるか、同じくシークレットの作成で評価されるか（スナップショットの設計と同じ前提で、ピアでは未測定）
- `DescribeClusterPeers` と `DescribeStorageVirtualMachinePeers` が `Tags` を返すか（ポータルは `ListTagsForResource` で読む）
- 各 API の CloudTrail の eventName と、`ClientRequestToken` に相当する項目があるかどうか
- 大きいボリューム、第 2・第 3 世代、Multi-AZ での所要時間（アップデートのページと同じ）

## 関連ドキュメント
- [FSx for ONTAP の 2026-11 アップデート](fsx-ontap-2026-11-updates.md)
- [ポータル認可モデル](portal-authorization-model.md)
- [ポータル認可設計](portal-authorization-design.md)
- [管理機能マップ](../../solutions/amplify-portal/docs/admin-capability-map.md)
- [ポータル CDK の品質ゲート](../agent/portal-cdk-quality-gates.md)
- [ポータルの国際化](../agent/portal-i18n.md)
