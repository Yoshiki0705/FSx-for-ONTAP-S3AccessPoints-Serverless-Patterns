# FlexClone Serverless Patterns — Industry Use Cases

🌐 **Language / 言語**: 日本語 | [English](flexclone-serverless-patterns-en.md)

## Overview

FSx for ONTAP の FlexClone は、データコピーなしで瞬時に書き込み可能なボリュームコピーを作成する。
AWS マネージドサービスと組み合わせることで、サーバーレスな自動化パターンを実現できる。

本ドキュメントでは、FlexClone の作成からマルチプロトコルマウント、
そしてサーバーレスファイル処理までの統合パターンを業界別に整理する。

## Architecture: Serverless FlexClone Automation

> **クローンを作る窓口は 2 通り**
>
> このガイドのコード例は、ONTAP REST API でクローンを作る形です。VPC 内の Lambda が、Secrets Manager にある `fsxadmin` の資格情報で ONTAP の管理エンドポイントを呼びます。
>
> 2026-11-23 以降は、Amazon FSx の API でもクローンを作れます。`CreateVolume` の `OntapConfiguration` にある `CloneConfiguration` を使います。`ParentVolumeId` は必須で、`SnapshotId` は任意です。`SnapshotId` を指定しないと、ONTAP が親ボリュームの新しい Snapshot を作り、そこからクローンを作ります。CloudFormation の `AWS::FSx::Volume` にも `CloneConfiguration` があります。この窓口では、ONTAP の資格情報が要らず、Lambda を VPC の外で動かせます。親は同じファイルシステムのボリュームで、クローンは親と同じ SVM に作られます。ユーザーガイドの「Volume clones」は、クローンがある間、親のボリュームとクローンの元の Snapshot は残しておく必要がある、と記載しています。
>
> 窓口による違いとして、実測（第 1 世代 `SINGLE_AZ_1`、`ap-northeast-1`、2026-12-20、別リポジトリ FSx-for-ONTAP-Adoption-Playbook）では、Amazon FSx の API で作ったクローンは、要求から 1.4 秒以内（6 回）に `CREATING` として Amazon FSx の API に現れました。ONTAP REST API で作ったクローンが Amazon FSx の API に現れるまでは、別リポジトリの 1 回の観測で 1,177 秒、別の回は 1,258 秒でも現れませんでした。比較は[実測のノート](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/blob/main/docs/ja/domains/data-utilization/notes/a-console-clone-attaches-s3-access-points-in-minutes.md)にあります。
>
> Step Functions の Amazon FSx 連携は、2026-11-29 の確認で `CloneConfiguration` を受け付けず（`SCHEMA_VALIDATION_FAILED`）、クローンを作る 1 呼び出しだけを Lambda にしました。経緯は [FSx for ONTAP 2026-11 の更新](../ja/fsx-ontap-2026-11-updates.md)にあります。
>
> このリポジトリの環境では、Amazon FSx の API でクローンを作る形を、このガイドの例としては試していません。理由は、このガイドの例を実機で動かす予定が範囲に入っていないためです。

```mermaid
graph TD
    subgraph "Trigger Layer"
        EB[EventBridge Schedule / Rule]
        API[API Gateway]
        FP[FPolicy Event via SQS]
    end

    subgraph "Orchestration Layer"
        SF[Step Functions State Machine]
    end

    subgraph "Execution Layer"
        L1[Lambda: Create Snapshot]
        L2[Lambda: Create FlexClone]
        L3[Lambda: Create CIFS Share]
        L4[Lambda: Process Files via S3AP]
        L5[Lambda: Notify Completion]
    end

    subgraph "Storage Layer"
        ONTAP[FSx for ONTAP]
        S3AP[S3 Access Point]
        CLONE[FlexClone Volume]
    end

    subgraph "Consumer Layer"
        NFS3[NFSv3 Client]
        NFS4[NFSv4.1 Client]
        SMB[SMB/CIFS Client]
        LAMBDA[Lambda via S3AP]
    end

    EB --> SF
    API --> SF
    FP --> SF
    SF --> L1 --> ONTAP
    SF --> L2 --> CLONE
    SF --> L3 --> CLONE
    SF --> L4 --> S3AP
    SF --> L5

    CLONE --> NFS3
    CLONE --> NFS4
    CLONE --> SMB
    S3AP --> LAMBDA
```

## Pattern 1: Media/VFX — 連番ファイル処理パイプライン

### ユースケース

映画・アニメーション・VFX 制作では、レンダリング出力として大量の連番ファイル（EXR, PNG, TIFF）が
NFS 共有に書き込まれる。1 ショットで数千〜数万フレーム（例: `shot_001.0001.exr` 〜 `shot_001.2400.exr`）。

**課題**:
- レンダリング中のボリュームに対してポストプロセス（QC、サムネイル生成、メタデータ抽出）を
  実行すると I/O 競合が発生する
- 複数のアーティスト/部門が同じショットデータを参照しつつ独立した作業を行いたい
- レンダリング完了後のコンフォーム・カラーグレーディング用に特定フレーム時点のスナップショットが必要

**FlexClone + サーバーレスの解決策**:

```mermaid
sequenceDiagram
    participant RF as Render Farm (NFS)
    participant ONTAP as FSx for ONTAP
    participant SF as Step Functions
    participant L1 as Lambda: Snapshot
    participant L2 as Lambda: FlexClone
    participant L3 as Lambda: Process Frames
    participant S3AP as S3 Access Point
    participant SNS as SNS Notification

    RF->>ONTAP: Write frames (shot_001.0001.exr ... shot_001.2400.exr)
    Note over ONTAP: FPolicy detects render completion marker file
    ONTAP->>SF: FPolicy → SQS → EventBridge → Step Functions
    SF->>L1: Create Snapshot (render_complete_20260518)
    L1->>ONTAP: POST /api/storage/volumes/{uuid}/snapshots
    SF->>L2: Create FlexClone from Snapshot
    L2->>ONTAP: POST /api/storage/volumes (clone.parent_volume)
    Note over ONTAP: FlexClone created in < 1 second (zero data copy)
    SF->>L3: Process frames via S3 Access Point
    L3->>S3AP: ListObjectsV2 (prefix=shot_001/, suffix=.exr)
    L3->>S3AP: GetObject (each frame for thumbnail/QC)
    L3->>S3AP: PutObject (thumbnails, QC reports)
    SF->>SNS: Notify: "Shot 001 QC complete, clone ready for review"
```

### CloudFormation テンプレート構成

```yaml
# shared/cfn/flexclone-media-pipeline.yaml
AWSTemplateFormatVersion: "2010-09-09"
Transform: AWS::Serverless-2016-10-31

Parameters:
  ProjectPrefix:
    Type: String
    Default: "fsxn-s3ap"
  EnableFlexCloneMediaPipeline:
    Type: String
    Default: "false"
    AllowedValues: ["true", "false"]
  OntapMgmtIp:
    Type: String
    Description: ONTAP SVM 管理 IP
  OntapCredentialsSecret:
    Type: String
    Description: Secrets Manager シークレット名
  SvmUuid:
    Type: String
    Description: SVM UUID
  ParentVolumeUuid:
    Type: String
    Description: クローン元ボリューム UUID
  S3AccessPointAlias:
    Type: String
    Description: S3 AP エイリアス
  NotificationTopicArn:
    Type: String
    Description: 完了通知 SNS Topic ARN
  VpcId:
    Type: String
    Description: ONTAP REST API アクセス用 VPC ID
  SubnetIds:
    Type: CommaDelimitedList
    Description: Private Subnet IDs
  SecurityGroupId:
    Type: String
    Description: Security Group ID
```

### Step Functions ステートマシン定義

```json
{
  "Comment": "FlexClone Media Pipeline — Snapshot → Clone → Process → Notify",
  "StartAt": "CreateSnapshot",
  "States": {
    "CreateSnapshot": {
      "Type": "Task",
      "Resource": "${CreateSnapshotFunctionArn}",
      "Parameters": {
        "volume_uuid.$": "$.volume_uuid",
        "snapshot_name.$": "$.snapshot_name"
      },
      "Next": "CreateFlexClone"
    },
    "CreateFlexClone": {
      "Type": "Task",
      "Resource": "${CreateFlexCloneFunctionArn}",
      "Parameters": {
        "parent_volume_uuid.$": "$.volume_uuid",
        "snapshot_name.$": "$.snapshot_name",
        "clone_name.$": "$.clone_name",
        "junction_path.$": "$.junction_path"
      },
      "Next": "WaitForCloneOnline"
    },
    "WaitForCloneOnline": {
      "Type": "Wait",
      "Seconds": 5,
      "Next": "ProcessFrames"
    },
    "ProcessFrames": {
      "Type": "Task",
      "Resource": "${ProcessFramesFunctionArn}",
      "Parameters": {
        "s3ap_alias.$": "$.s3ap_alias",
        "prefix.$": "$.frame_prefix",
        "output_prefix.$": "$.output_prefix"
      },
      "Next": "NotifyCompletion"
    },
    "NotifyCompletion": {
      "Type": "Task",
      "Resource": "arn:aws:states:::sns:publish",
      "Parameters": {
        "TopicArn.$": "$.notification_topic",
        "Message.$": "States.Format('FlexClone {} ready. {} frames processed.', $.clone_name, $.frame_count)"
      },
      "End": true
    }
  }
}
```

### Lambda: FlexClone 作成（VPC 内実行）

この例は ONTAP REST API の形です。Amazon FSx の API の形は、[Architecture の引用ブロック](#architecture-serverless-flexclone-automation)にあります。

```python
"""Lambda: Create FlexClone volume via ONTAP REST API.

VPC 内で実行（ONTAP 管理 LIF へのアクセスに必要）。
"""

import json
import os
import urllib3
import boto3

http = urllib3.PoolManager(cert_reqs="CERT_NONE")


def get_ontap_credentials():
    """Secrets Manager から ONTAP 認証情報を取得。"""
    client = boto3.client("secretsmanager")
    secret = client.get_secret_value(SecretId=os.environ["ONTAP_CREDENTIALS_SECRET"])
    return json.loads(secret["SecretString"])


def handler(event, context):
    creds = get_ontap_credentials()
    mgmt_ip = os.environ["ONTAP_MGMT_IP"]
    headers = urllib3.make_headers(basic_auth=f"{creds['username']}:{creds['password']}")
    headers["Content-Type"] = "application/json"

    # Create FlexClone
    body = {
        "name": event["clone_name"],
        "svm": {"uuid": os.environ["SVM_UUID"]},
        "clone": {
            "parent_volume": {"uuid": event["parent_volume_uuid"]},
            "parent_snapshot": {"name": event["snapshot_name"]},
            "is_flexclone": True,
        },
        "nas": {
            "path": event["junction_path"],
            "security_style": event.get("security_style", "unix"),
        },
    }

    resp = http.request(
        "POST",
        f"https://{mgmt_ip}/api/storage/volumes",
        body=json.dumps(body).encode(),
        headers=headers,
    )

    result = json.loads(resp.data.decode())
    if resp.status >= 400:
        raise Exception(f"FlexClone creation failed: {result}")

    return {
        "clone_name": event["clone_name"],
        "clone_uuid": result.get("uuid", ""),
        "junction_path": event["junction_path"],
        "status": "created",
    }
```

### Lambda: 連番フレーム処理（VPC 外実行 — S3AP 経由）

```python
"""Lambda: Process sequential frames via S3 Access Point.

VPC 外で実行（Internet-origin S3AP へのアクセスに必要）。
S3 API 経由で EXR/PNG フレームを読み取り、サムネイル生成・QC レポート作成。
"""

import os
import boto3
from PIL import Image
from io import BytesIO

s3 = boto3.client("s3")


def handler(event, context):
    s3ap_alias = event["s3ap_alias"]
    prefix = event["prefix"]  # e.g., "shots/shot_001/"
    output_prefix = event["output_prefix"]  # e.g., "shots/shot_001/thumbnails/"

    # List all frames in the shot directory
    paginator = s3.get_paginator("list_objects_v2")
    frames = []
    for page in paginator.paginate(Bucket=s3ap_alias, Prefix=prefix):
        for obj in page.get("Contents", []):
            if obj["Key"].endswith((".exr", ".png", ".tiff", ".jpg")):
                frames.append(obj["Key"])

    # Process each frame (generate thumbnail)
    processed = 0
    for frame_key in frames:
        try:
            response = s3.get_object(Bucket=s3ap_alias, Key=frame_key)
            img = Image.open(BytesIO(response["Body"].read()))
            img.thumbnail((256, 256))

            thumb_buffer = BytesIO()
            img.save(thumb_buffer, format="JPEG", quality=80)
            thumb_buffer.seek(0)

            thumb_key = f"{output_prefix}{os.path.basename(frame_key)}.thumb.jpg"
            s3.put_object(Bucket=s3ap_alias, Key=thumb_key, Body=thumb_buffer.read())
            processed += 1
        except Exception as e:
            print(f"Error processing {frame_key}: {e}")

    return {
        "frame_count": len(frames),
        "processed": processed,
        "prefix": prefix,
        "output_prefix": output_prefix,
    }
```

## Pattern 2: DevOps/Database — サーバーレス環境リフレッシュ

### ユースケース

開発・テスト環境のデータベースを本番データから定期的にリフレッシュする。
従来は数時間かかるデータコピーが、FlexClone で秒単位に短縮される。

**対象ワークロード**: Oracle, SAP HANA, PostgreSQL, MySQL

```mermaid
graph LR
    EB[EventBridge<br/>Daily Schedule] --> SF[Step Functions]
    SF --> L1[Lambda: Snapshot<br/>Production Volume]
    SF --> L2[Lambda: FlexClone<br/>for Dev/Test]
    SF --> L3[Lambda: Create<br/>CIFS/NFS Export]
    SF --> L4[Lambda: Notify<br/>Dev Team]
    L2 --> CLONE[FlexClone Volume<br/>Instant Copy]
    CLONE --> DEV[Dev DB Server<br/>NFSv4.1 Mount]
    CLONE --> TEST[Test DB Server<br/>SMB Mount]
```

### EventBridge スケジュール（日次リフレッシュ）

```yaml
  DailyRefreshSchedule:
    Type: AWS::Scheduler::Schedule
    Properties:
      Name: !Sub "${ProjectPrefix}-daily-db-refresh"
      ScheduleExpression: "cron(0 2 * * ? *)"  # 毎日 AM 2:00
      FlexibleTimeWindow:
        Mode: "OFF"
      Target:
        Arn: !GetAtt FlexCloneStateMachine.Arn
        RoleArn: !GetAtt SchedulerRole.Arn
        Input: !Sub |
          {
            "volume_uuid": "${ParentVolumeUuid}",
            "snapshot_name": "daily_refresh",
            "clone_name": "dev_db_${!timestamp}",
            "junction_path": "/dev_db_latest",
            "security_style": "ntfs",
            "create_cifs_share": true,
            "notification_topic": "${NotificationTopicArn}"
          }
```

## Pattern 3: EDA/半導体 — 並列シミュレーション分岐

### ユースケース

半導体設計では、同一デザインライブラリに対して複数のシミュレーション条件を並列実行する。
FlexClone により、数 TB のライブラリを各シミュレーションジョブに瞬時に提供。

```mermaid
graph TD
    DESIGN[Design Library<br/>Parent Volume<br/>2 TB] --> SNAP[Snapshot: pre_sim_run]
    SNAP --> C1[FlexClone: sim_corner_fast<br/>NFSv3 Mount → Compute Farm]
    SNAP --> C2[FlexClone: sim_corner_slow<br/>NFSv3 Mount → Compute Farm]
    SNAP --> C3[FlexClone: sim_corner_typical<br/>NFSv3 Mount → Compute Farm]
    C1 --> R1[Results via S3AP → Lambda → Report]
    C2 --> R2[Results via S3AP → Lambda → Report]
    C3 --> R3[Results via S3AP → Lambda → Report]
```

**AWS Guidance 参考**: [Scaling Electronic Design Automation on AWS](https://aws.amazon.com/solutions/guidance/scaling-electronic-design-automation-on-aws/) — Lambda による FlexCache/FlexClone 自動化パターン。

## Pattern 4: Healthcare/Genomics — 研究データセット分岐

### ユースケース

ゲノミクス研究では、大規模リファレンスデータセット（数百 GB）を各研究者に提供する。
FlexClone により、各研究者が独立した書き込み可能コピーを持ちつつ、
共通データは物理的に 1 コピーのみ保持。

```yaml
# Step Functions input for research dataset branching
{
  "volume_uuid": "parent-genomics-reference-uuid",
  "snapshot_name": "reference_v3.2",
  "researchers": [
    {"name": "researcher_a", "clone_name": "genomics_study_a", "protocol": "nfsv4"},
    {"name": "researcher_b", "clone_name": "genomics_study_b", "protocol": "nfsv4"},
    {"name": "researcher_c", "clone_name": "genomics_study_c", "protocol": "smb"}
  ]
}
```

Step Functions の Map ステートで並列 FlexClone 作成:

```json
{
  "Type": "Map",
  "ItemsPath": "$.researchers",
  "Iterator": {
    "StartAt": "CreateResearcherClone",
    "States": {
      "CreateResearcherClone": {
        "Type": "Task",
        "Resource": "${CreateFlexCloneFunctionArn}",
        "End": true
      }
    }
  }
}
```

### 再現性の記録

エージェントに研究データを渡す実験では、どの版のデータで実験したかを後から作り直せる必要がある。上の入力には `volume_uuid` と `snapshot_name` が既にある。Amazon FSx for NetApp ONTAP のボリュームでこのパターンを使うときは、次の識別子を実験ごとの記録に足す。

| 識別子 | 取り方 | 使い道 |
|---|---|---|
| 元のボリューム（クローンの元のボリューム）の UUID | 入力の `volume_uuid` をそのまま記録する | どのボリュームから分岐したかの特定 |
| Snapshot の UUID | ONTAP REST の `GET /api/storage/volumes/{volume.uuid}/snapshots?name=<snapshot-name>&fields=uuid` で、クローンを作る前に引く | Snapshot の名前が付け直されても同じ版を指す照合 |
| クローンの名前 | 入力の `clone_name` | 実験とクローンの対応づけ |
| アクセスポイントの ARN | `aws fsx describe-s3-access-point-attachments` の出力 | エージェントが読んだ入口の特定 |
| IAM のプリンシパル | エージェントに割り当てたロールの ARN | 読み取った主体の特定 |
| CloudTrail のイベント ID | データイベントの `eventID` | 読み取りの記録との照合 |

再現するときは、記録した Snapshot の UUID が指す Snapshot から新しいクローンを作り直し、同じ入力を得る。Snapshot の名前は付け直せるので、名前ではなく UUID で照合する。

古い版の読み取りには注意がいる。FSx for ONTAP のボリュームに付けた S3 Access Points では、Snapshot の中身が `.snapshot/<Snapshot 名>/<パス>` のキーに対する `GetObject` で読めた。`ListObjectsV2` にはそのキーが出なかった。これは 2026-11-24 に ap-northeast-1 の第 1 世代 SINGLE_AZ_1、ONTAP 9.19.1P4、UNIX スタイルのボリュームで、ファイルシステムのユーザーを root にして測った記録で、クローンのアクセスポイントでは測っていない。記録は FSx for ONTAP Cyber Resilience Patterns の[削除の依頼と削除後も残るコピー](https://github.com/Yoshiki0705/FSx-for-ONTAP-Cyber-Resilience-Patterns/blob/main/docs/data-protection/deletion-requests-and-retained-copies.md)にある。エージェントのロールに別の版を読ませない場合は、アクセスポイントポリシーで `<アクセスポイント ARN>/object/.snapshot/*` への `s3:GetObject` を拒否する。

```json
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Effect": "Deny",
      "Principal": {"AWS": "<agent-role-arn>"},
      "Action": "s3:GetObject",
      "Resource": "<access-point-arn>/object/.snapshot/*"
    }
  ]
}
```

クローンの作成は、2026-11-23 の [What's New](https://aws.amazon.com/about-aws/whats-new/2026/11/amazon-fsx-for-netapp-ontap-additional-resources/) で、`CreateVolume` の `OntapConfiguration` にある `CloneConfiguration` により、Amazon FSx API と AWS CloudFormation からも行えるようになった。

版の作り方、並列の実験の数、HealthOmics との境界を含む判断の全体は、Hub のノート[研究データセットをエージェントに渡すときの再現性](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/blob/main/docs/ja/domains/data-utilization/notes/reproducible-research-datasets-for-agents.md)にある。

## Pattern 5: Financial Services — 監査用ポイントインタイムコピー

### ユースケース

規制要件により、特定時点のデータ状態を改ざん不可能な形で保存する必要がある。
FlexClone + SnapLock で、監査用の WORM コピーを瞬時に作成。

```mermaid
graph LR
    TRIGGER[Compliance Event<br/>or Quarterly Schedule] --> SF[Step Functions]
    SF --> SNAP[Lambda: Create Snapshot<br/>audit_Q2_2026]
    SF --> CLONE[Lambda: Create FlexClone<br/>Read-Only Junction]
    SF --> LINEAGE[Lambda: Record Lineage<br/>input_checksum + timestamp]
    SF --> NOTIFY[SNS: Audit Copy Ready<br/>for Compliance Team]
```

## Multi-Protocol Mount Patterns

### NFSv3 マウント（Linux — レンダーファーム、HPC）

```bash
# 高スループット設定（メディア/EDA 向け）
sudo mount -t nfs -o vers=3,hard,timeo=600,retrans=2,rsize=1048576,wsize=1048576,nconnect=16 \
    ${NFS_SERVER}:${JUNCTION_PATH} /mnt/flexclone/nfsv3

# /etc/fstab エントリ（永続マウント）
# ${NFS_SERVER}:${JUNCTION_PATH} /mnt/flexclone/nfsv3 nfs vers=3,hard,nconnect=16,rsize=1048576,wsize=1048576 0 0
```

### NFSv4.1 マウント（Linux — セキュリティ重視）

```bash
# Kerberos 認証対応（金融/医療向け）
sudo mount -t nfs -o vers=4.1,hard,timeo=600,retrans=2,sec=krb5p \
    ${NFS_SERVER}:${JUNCTION_PATH} /mnt/flexclone/nfsv4

# 標準設定
sudo mount -t nfs -o vers=4.1,hard,timeo=600,retrans=2 \
    ${NFS_SERVER}:${JUNCTION_PATH} /mnt/flexclone/nfsv4
```

### SMB/CIFS マウント（Linux — マルチプロトコル環境）

```bash
# AD 参加済み環境
sudo mount -t cifs //${SMB_SERVER}/${SHARE_NAME} /mnt/flexclone/smb \
    -o sec=ntlmsspi,credentials=/etc/smb_credentials,vers=3.0,rsize=130048,wsize=130048

# 認証情報ファイル (/etc/smb_credentials)
# username=svc_render
# password=<password>
# domain=STUDIO.LOCAL
```

### SMB マウント（Windows — net use / PowerShell）

```powershell
# Command Prompt
net use Z: \\svm1.studio.local\render_output /user:STUDIO\svc_render /persistent:yes

# PowerShell
$cred = New-Object System.Management.Automation.PSCredential("STUDIO\svc_render", (ConvertTo-SecureString "password" -AsPlainText -Force))
New-PSDrive -Name Z -PSProvider FileSystem -Root "\\svm1.studio.local\render_output" -Credential $cred -Persist
```

### S3 API アクセス（Lambda — サーバーレス処理）

```python
# Lambda から S3 Access Point 経由でアクセス（VPC 外実行）
import boto3

s3 = boto3.client("s3")

# FlexClone ボリュームのファイルを S3 API で読み取り
response = s3.list_objects_v2(
    Bucket="fsxn-clone-s3ap-xxx-ext-s3alias",
    Prefix="shots/shot_001/",
    MaxKeys=1000,
)
for obj in response.get("Contents", []):
    print(f"Frame: {obj['Key']} Size: {obj['Size']}")
```

## Industry Use Case Summary

| 業界 | ワークロード | FlexClone の価値 | プロトコル | サーバーレス統合 |
|------|-------------|-----------------|-----------|----------------|
| メディア/VFX | レンダリング連番ファイル (EXR, PNG) | レンダリング中の I/O 競合回避、QC 用即時コピー | NFSv3 (高スループット) | Lambda + S3AP でサムネイル/QC 自動生成 |
| アニメーション | ショットデータ分岐 | アーティスト別の独立作業環境を秒単位で提供 | NFSv3/NFSv4.1 | Step Functions で並列クローン作成 |
| DevOps/DB | 本番 DB リフレッシュ | 数 TB の DB を秒単位でクローン、開発環境に提供 | NFSv4.1 / SMB | EventBridge 日次スケジュール + Step Functions |
| EDA/半導体 | デザインライブラリ並列シミュレーション | 各シミュレーション条件に独立コピーを瞬時提供 | NFSv3 (nconnect=16) | Lambda で FlexCache/FlexClone 自動化 |
| 医療/ゲノミクス | リファレンスデータセット分岐 | 研究者ごとの書き込み可能コピー | NFSv4.1 (sec=krb5p) | Step Functions Map ステートで並列作成 |
| 金融/コンプライアンス | 監査用ポイントインタイムコピー | 規制要件の WORM コピーを瞬時作成 | SMB (NTFS ACL) | Lambda + Lineage 記録 |
| 製造/CAE | CAD/シミュレーションデータ | エンジニアチーム別の独立環境 | NFSv3 / SMB | EventBridge + Step Functions |
| VDI | ゴールデンイメージ | デスクトップ即時プロビジョニング | SMB (NTFS) | API Gateway → Step Functions |

## References

- [AWS Blog: Accelerate development refresh cycles with FSx for ONTAP cloning](https://aws.amazon.com/blogs/storage/accelerate-development-refresh-cycles-and-optimize-cost-with-amazon-fsx-for-netapp-ontap-cloning/)
- [AWS Docs: Process files serverlessly using Lambda](https://docs.aws.amazon.com/fsx/latest/ONTAPGuide/tutorial-process-files-with-lambda.html)
- [AWS Guidance: Scaling EDA on AWS](https://aws.amazon.com/solutions/guidance/scaling-electronic-design-automation-on-aws/)
- [AWS Blog: Run containerized applications with FSx for ONTAP and EKS](https://aws.amazon.com/blogs/storage/run-containerized-applications-efficiently-using-amazon-fsx-for-netapp-ontap-and-amazon-eks/)
- [NetApp: FlexClone for infrastructure operations](https://www.netapp.com/customers/it-use-cases/flexcone/)
- [NetApp Docs: Create a FlexClone volume](https://docs.netapp.com/us-en/ontap/volumes/create-flexclone-task.html)
- [AWS Docs: Mounting volumes on Windows clients](https://docs.aws.amazon.com/fsx/latest/ONTAPGuide/attach-windows-client.html)
- [AWS rePost: Mount FSx for ONTAP CIFS share on Linux EC2](https://repost.aws/knowledge-center/ec2-mount-fsx-ontap-cifs)
