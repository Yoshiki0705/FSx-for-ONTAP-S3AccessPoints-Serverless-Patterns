🌐 **Language / 言語**: [日本語](README.md) | [English](README.en.md) | [한국어](README.ko.md) | [简体中文](README.zh-CN.md) | 繁體中文 | [Français](README.fr.md) | [Deutsch](README.de.md) | [Español](README.es.md)

# 事件驅動 FPolicy — 檔案操作即時偵測模式

📚 **文件**: [架構圖](docs/architecture.zh-TW.md) | [示範指南](docs/demo-guide.zh-TW.md)

## 概述

在 ECS Fargate 上實作 ONTAP FPolicy External Server，將檔案操作事件即時傳遞到 AWS 服務（SQS → EventBridge）的無伺服器模式。

即時偵測透過 NFS/SMB 進行的檔案建立、寫入、刪除、重新命名操作，並透過 EventBridge 自訂匯流排路由到各種使用案例（合規稽核、安全監控、資料管線啟動等）。

### 適用情境

- 希望即時偵測檔案操作並立即執行動作
- 希望將 NFS/SMB 協定的檔案變更作為 AWS 事件處理
- 希望從單一事件來源路由到多個使用案例
- 希望在不阻擋檔案操作的情況下非同步處理（非同步模式）

### 不適用情境

- 需要事先阻擋/拒絕檔案操作（需要同步模式）
- 定期批次掃描即可滿足需求（建議使用 S3 AP 輪詢模式）
- 僅使用 NFSv4.2 協定的環境（FPolicy 不支援）
- 無法確保到 ONTAP REST API 的網路可達性的環境
- 希望偵測透過 S3 存取點寫入的資料（該路徑上的操作不會觸發 FPolicy 通知，即使使用 `mandatory` 同步政策也不會被阻擋。實測 2026-08-26，ONTAP 9.18.1P3D1 — 請使用 EventBridge Scheduler 輪詢或 ONTAP 原生稽核日誌）

### 主要功能

| 功能 | 說明 |
|------|------|
| 多協定支援 | 支援 NFSv3/NFSv4.0/NFSv4.1/SMB |
| 非同步模式 | 不阻擋檔案操作（無延遲影響） |
| XML 解析 + 路徑正規化 | 將 ONTAP FPolicy XML 轉換為結構化 JSON |
| SVM/Volume 名稱自動解析 | 從 NEGO_REQ 交握中自動取得 |
| EventBridge 路由 | 透過自訂匯流排按使用案例路由 |
| Fargate 任務 IP 自動更新 | ECS 任務重啟時自動反映 ONTAP engine IP |
| NFSv3 write-complete 等待 | 等待寫入完成後再發布事件 |

## 架構

```mermaid
graph LR
    subgraph "FSx for ONTAP"
        NFS["NFS/SMB 用戶端"]
        ONTAP["ONTAP FPolicy Engine"]
    end

    subgraph "ECS Fargate"
        FPS["FPolicy Server<br/>TCP :9898"]
    end

    subgraph "事件管線"
        SQS["SQS Queue"]
        BRIDGE["Bridge Lambda<br/>SQS → EventBridge"]
        EB["EventBridge<br/>自訂匯流排"]
    end

    subgraph "UC 目標"
        UC1["合規稽核"]
        UC2["安全監控"]
        UC3["資料管線"]
    end

    NFS -->|"檔案操作"| ONTAP
    ONTAP -->|"TCP 通知"| FPS
    FPS -->|"JSON 事件"| SQS
    SQS -->|"批次處理"| BRIDGE
    BRIDGE -->|"PutEvents"| EB
    EB -->|"規則"| UC1
    EB -->|"規則"| UC2
    EB -->|"規則"| UC3
```

### IP 自動更新機制

```mermaid
graph LR
    ECS["ECS Task<br/>State Change"]
    RULE["EventBridge Rule<br/>RUNNING 偵測"]
    UPDATER["IP Updater Lambda"]
    API["ONTAP REST API<br/>engine PATCH"]

    ECS -->|"RUNNING"| RULE
    RULE -->|"觸發"| UPDATER
    UPDATER -->|"更新 primary_servers"| API
```

## 前提條件

- AWS 帳戶及適當的 IAM 權限
- FSx for ONTAP 檔案系統（ONTAP 9.17.1 以上）
- VPC、私有子網路（與 FSx for ONTAP SVM 相同的 VPC）
- ONTAP 管理員憑證已註冊到 Secrets Manager
- ECR 儲存庫（用於 FPolicy Server 容器映像）
- VPC Endpoints（ECR、SQS、CloudWatch Logs、STS）

### VPC Endpoints 需求

ECS Fargate（Private Subnet）正常運作需要以下 VPC Endpoints：

| VPC Endpoint | 用途 |
|-------------|------|
| `com.amazonaws.<region>.ecr.dkr` | 容器映像拉取 |
| `com.amazonaws.<region>.ecr.api` | ECR 驗證 |
| `com.amazonaws.<region>.s3` (Gateway) | ECR 映像層取得 |
| `com.amazonaws.<region>.logs` | CloudWatch Logs |
| `com.amazonaws.<region>.sts` | IAM 角色驗證 |
| `com.amazonaws.<region>.sqs` | SQS 訊息傳送 ★必要 |

## 部署步驟

### 1. 建置並推送容器映像

```bash
# 建立 ECR 儲存庫
aws ecr create-repository \
  --repository-name fsxn-fpolicy-server \
  --region ap-northeast-1

# ECR 登入
aws ecr get-login-password --region ap-northeast-1 | \
  docker login --username AWS --password-stdin \
  <ACCOUNT_ID>.dkr.ecr.ap-northeast-1.amazonaws.com

# 建置 & 推送（從 event-driven-fpolicy/ 目錄執行）
docker buildx build --platform linux/arm64 \
  -f server/Dockerfile \
  -t <ACCOUNT_ID>.dkr.ecr.ap-northeast-1.amazonaws.com/fsxn-fpolicy-server:latest \
  --push .
```

### 2. SAM 部署

#### Fargate 模式（預設）

```bash
# 前提條件：需要 AWS SAM CLI。'sam build' 會自動打包程式碼與共用層。
sam build

sam deploy \
  --stack-name fsxn-fpolicy-event-driven \
  --parameter-overrides \
    ComputeType=fargate \
    VpcId=<your-vpc-id> \
    SubnetIds=<subnet-1>,<subnet-2> \
    FsxnSvmSecurityGroupId=<fsxn-sg-id> \
    ContainerImage=<ACCOUNT_ID>.dkr.ecr.ap-northeast-1.amazonaws.com/fsxn-fpolicy-server:latest \
    FsxnMgmtIp=<svm-mgmt-ip> \
    FsxnSvmUuid=<svm-uuid> \
    FsxnCredentialsSecret=<secret-name> \
  --capabilities CAPABILITY_NAMED_IAM \
  --resolve-s3 \
  --region ap-northeast-1
```

> **注意**: `template.yaml` 用於 SAM CLI（`sam build` + `sam deploy`）。
> 如需使用原生 `aws cloudformation deploy` 部署，請改用 `template-deploy.yaml`（需要預先封裝 Lambda zip 檔案並上傳至 S3 儲存貯體）。

#### EC2 模式（固定 IP、低成本）

```bash
# 前提條件：需要 AWS SAM CLI。'sam build' 會自動打包程式碼與共用層。
sam build

sam deploy \
  --stack-name fsxn-fpolicy-event-driven \
  --parameter-overrides \
    ComputeType=ec2 \
    VpcId=<your-vpc-id> \
    SubnetIds=<subnet-1> \
    FsxnSvmSecurityGroupId=<fsxn-sg-id> \
    ContainerImage=<ACCOUNT_ID>.dkr.ecr.ap-northeast-1.amazonaws.com/fsxn-fpolicy-server:latest \
    InstanceType=t4g.micro \
    FsxnMgmtIp=<svm-mgmt-ip> \
    FsxnSvmUuid=<svm-uuid> \
    FsxnCredentialsSecret=<secret-name> \
  --capabilities CAPABILITY_NAMED_IAM \
  --resolve-s3 \
  --region ap-northeast-1
```

> **Fargate vs EC2 選擇標準**：
> - **Fargate**：注重可擴展性、託管營運、包含 IP 自動更新
> - **EC2**：成本最佳化（~$3/月 vs ~$54/月）、固定 IP（無需更新 ONTAP engine）、支援 SSM

### 3. ONTAP FPolicy 設定

```bash
# 透過 SSH 連線到 FSx for ONTAP SVM 後執行以下命令

# 1. 建立 External Engine
fpolicy policy external-engine create \
  -vserver <SVM_NAME> \
  -engine-name fpolicy_aws_engine \
  -primary-servers <FARGATE_TASK_IP> \
  -port 9898 \
  -extern-engine-type asynchronous

# 2. 建立 Event
fpolicy policy event create \
  -vserver <SVM_NAME> \
  -event-name fpolicy_aws_event \
  -protocol cifs,nfsv3,nfsv4 \
  -file-operations create,write,delete,rename

# 3. 建立 Policy
fpolicy policy create \
  -vserver <SVM_NAME> \
  -policy-name fpolicy_aws \
  -events fpolicy_aws_event \
  -engine fpolicy_aws_engine \
  -is-mandatory false

# 4. 設定 Scope（選用）
fpolicy policy scope create \
  -vserver <SVM_NAME> \
  -policy-name fpolicy_aws \
  -volumes-to-include "*"

# 5. 啟用 Policy
fpolicy enable \
  -vserver <SVM_NAME> \
  -policy-name fpolicy_aws \
  -sequence-number 1
```

## 設定參數列表

| 參數 | 說明 | 預設值 | 必要 |
|-----------|------|----------|------|
| `ComputeType` | 執行環境選擇 (fargate/ec2) | `fargate` | |
| `VpcId` | 與 FSx for ONTAP 相同 VPC 的 ID | — | ✅ |
| `SubnetIds` | Fargate 任務或 EC2 放置的 Private Subnet | — | ✅ |
| `FsxnSvmSecurityGroupId` | FSx for ONTAP SVM 的 Security Group ID | — | ✅ |
| `ContainerImage` | FPolicy Server 容器映像 URI | — | ✅ |
| `FPolicyPort` | TCP 監聽連接埠 | `9898` | |
| `WriteCompleteDelaySec` | NFSv3 write-complete 等待秒數 | `5` | |
| `Mode` | 運作模式 (realtime/batch) | `realtime` | |
| `DesiredCount` | Fargate 任務數（僅 Fargate 時） | `1` | |
| `Cpu` | Fargate 任務 CPU（僅 Fargate 時） | `256` | |
| `Memory` | Fargate 任務記憶體 MB（僅 Fargate 時） | `512` | |
| `InstanceType` | EC2 執行個體類型（僅 EC2 時） | `t4g.micro` | |
| `KeyPairName` | SSH 金鑰對名稱（僅 EC2 時，可省略） | `""` | |
| `EventBusName` | EventBridge 自訂匯流排名稱 | `fsxn-fpolicy-events` | |
| `FsxnMgmtIp` | FSx for ONTAP SVM 管理 IP | — | ✅ |
| `FsxnSvmUuid` | FSx for ONTAP SVM UUID | — | ✅ |
| `FsxnEngineName` | FPolicy external-engine 名稱 | `fpolicy_aws_engine` | |
| `FsxnPolicyName` | FPolicy 原則名稱 | `fpolicy_aws` | |
| `FsxnCredentialsSecret` | Secrets Manager 密鑰名稱 | — | ✅ |

## 成本結構

### 常駐元件

| 服務 | 組態 | 每月估算 |
|---------|------|---------|
| ECS Fargate | 0.25 vCPU / 512 MB × 1 任務 | ~$9.50 |
| NLB | 內部 NLB（用於健康檢查） | ~$16.20 |
| VPC Endpoints | SQS + ECR + Logs + STS (4 Interface) | ~$28.80 |

### 按量計費元件

| 服務 | 計費單位 | 估算（1,000 事件/天） |
|---------|---------|------------------------|
| SQS | 請求數 | ~$0.01/月 |
| Lambda (Bridge) | 請求 + 執行時間 | ~$0.01/月 |
| Lambda (IP Updater) | 請求（僅任務重啟時） | ~$0.001/月 |
| EventBridge | 自訂事件數 | ~$0.03/月 |

> **最小組態**：Fargate + NLB + VPC Endpoints，**~$54.50/月**起。

## 清理

```bash
# 1. 停用 ONTAP FPolicy
# 透過 SSH 連線到 FSx for ONTAP SVM
fpolicy disable -vserver <SVM_NAME> -policy-name fpolicy_aws

# 2. 刪除 CloudFormation 堆疊
aws cloudformation delete-stack \
  --stack-name fsxn-fpolicy-event-driven \
  --region ap-northeast-1

aws cloudformation wait stack-delete-complete \
  --stack-name fsxn-fpolicy-event-driven \
  --region ap-northeast-1

# 3. 刪除 ECR 映像（選用）
aws ecr delete-repository \
  --repository-name fsxn-fpolicy-server \
  --force \
  --region ap-northeast-1
```

## Supported Regions

本模式使用以下服務：

| 服務 | 區域限制 |
|---------|-------------|
| FSx for ONTAP | [支援區域列表](https://docs.aws.amazon.com/general/latest/gr/fsxn.html) |
| ECS Fargate | 幾乎所有區域可用 |
| EventBridge | 所有區域可用 |
| SQS | 所有區域可用 |

## 已驗證環境

| 項目 | 值 |
|------|-----|
| AWS 區域 | ap-northeast-1（東京） |
| FSx for ONTAP 版本 | ONTAP 9.17.1P6 |
| FSx 組態 | SINGLE_AZ_1 |
| Python | 3.12 |
| 部署方式 | CloudFormation（標準） |

## 協定支援矩陣

| 協定 | FPolicy 支援 | 備註 |
|-----------|:-----------:|------|
| NFSv3 | ✅ | 需要 write-complete 等待（預設 5 秒） |
| NFSv4.0 | ✅ | 建議 |
| NFSv4.1 | ✅ | 建議（掛載時明確指定 `vers=4.1`）。**ONTAP 9.15.1 及以上版本支援** |
| NFSv4.2 | ❌ | ONTAP FPolicy monitoring 不支援 |
| SMB | ✅ | 作為 CIFS 協定偵測 |

> **重要**：`mount -o vers=4` 可能會協商為 NFSv4.2，請明確指定 `vers=4.1`。

> **ONTAP 版本說明**：NFSv4.1 FPolicy monitoring 支援在 ONTAP 9.15.1 中引入。更早版本僅支援 SMB、NFSv3 和 NFSv4.0。詳情請參閱 [NetApp FPolicy 事件設定文件](https://docs.netapp.com/us-en/ontap/nas-audit/plan-fpolicy-event-config-concept.html)。

## 參考連結

- [NetApp FPolicy 文件](https://docs.netapp.com/us-en/ontap-technical-reports/ontap-security-hardening/create-fpolicy.html)
- [ONTAP REST API 參考](https://docs.netapp.com/us-en/ontap-automation/)
- [ECS Fargate 文件](https://docs.aws.amazon.com/AmazonECS/latest/developerguide/AWS_Fargate.html)
- [EventBridge 自訂匯流排](https://docs.aws.amazon.com/eventbridge/latest/userguide/eb-create-event-bus.html)
- [AWS Workshop: Event-Driven Processing (Module 15)](https://catalog.us-east-1.prod.workshops.aws/workshops/9cd82e0b-8348-456b-932a-818b9e5825a1/en-US/15-event-processing)
- [Workshop EDA 整合指南](../../../docs/workshop-eda-integration.md)

## Workshop 比較：輪詢 vs 事件驅動

> [AWS Workshop Module 15: Event-Driven Processing](https://catalog.us-east-1.prod.workshops.aws/workshops/9cd82e0b-8348-456b-932a-818b9e5825a1/en-US/15-event-processing)

Workshop 的 Event-Driven Processing 模組使用 **EventBridge Scheduler + Lambda** 定期讀取 S3 AP 上的 EDA 模擬日誌，偵測 UVM_FATAL 錯誤並傳送 SNS 警示。由於 S3 AP 不支援 S3 Event Notifications，這是一種替代方法。

本模式（FPolicy）是即時偵測檔案操作的更進階方法。

### 觸發方式選擇指南

| 方式 | 延遲 | 實作複雜度 | 成本 | 適用情境 |
|------|------|------|------|------|
| **EventBridge Scheduler** (Workshop Module 15) | 分鐘到小時 | 低 | 低（僅 Lambda 呼叫次數） | 批次分析、每日/每小時報告、PoC |
| **FPolicy → EventBridge**（本模式） | 秒到分鐘 | 高（ECS + FPolicy 設定） | 中（ECS Fargate 持續運作） | 即時安全監控、即時通知、合規 |
| S3 Event Notifications | — | — | — | ❌ S3 AP 不支援（無法使用） |

### 建議的分階段導入

1. **Phase 1 (PoC)**：Workshop 方式 — 以 EventBridge Scheduler 輪詢日誌（TriggerMode=POLLING）
2. **Phase 2 (正式環境)**：FPolicy 方式 — 即時偵測檔案寫入（TriggerMode=EVENT_DRIVEN）
3. **Phase 3 (混合)**：兩者並用 — FPolicy 即時處理 + Scheduler 定期批次彙總（TriggerMode=HYBRID）

> 建議在 Workshop 中體驗輪詢方式之後，依正式環境的需求逐步遷移到 FPolicy 方式。

---

<!-- playbook-reading:start -->

## 上線前需要閱讀的內容

部署後才會遇到的限制如何轉化為設計決策，記錄在 [FSx for ONTAP Adoption Playbook](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook)。同一內容放在兩處時，停止更新的那份會比已修正的那份留存更久。

- [資料活用](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/tree/main/docs/en/domains/data-utilization) — 透過存取點存取資料的限制（所有模式通用）
- [效能](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/tree/main/docs/en/domains/performance) — 該模式的決策集中之處
- [建置](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/tree/main/docs/en/playbooks/04-build) — 上線前通讀（所有模式通用）

<!-- playbook-reading:end -->
