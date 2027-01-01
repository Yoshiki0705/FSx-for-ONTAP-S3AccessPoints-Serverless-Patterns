# FPolicy 設定指南

🌐 **Language / 言語**: [日本語](fpolicy-setup-guide.md) | [English](fpolicy-setup-guide-en.md) | [한국어](fpolicy-setup-guide-ko.md) | [简体中文](fpolicy-setup-guide-zh-CN.md) | 繁體中文 | [Français](fpolicy-setup-guide-fr.md) | [Deutsch](fpolicy-setup-guide-de.md) | [Español](fpolicy-setup-guide-es.md)

**Phase 10 — ONTAP FPolicy 事件驅動整合**

## 概述

本指南說明如何使用 FSx for ONTAP 的 FPolicy 功能，
將檔案操作事件轉送到 AWS 服務（SQS → EventBridge → Step Functions）
所需的設定步驟。

## 前提條件

### AWS 端
- 已部署 `shared/cfn/fpolicy-ingestion.yaml` 堆疊
- 已部署 `shared/cfn/fpolicy-routing.yaml` 堆疊
- 已取得 SQS Ingestion Queue URL
- 已取得 FPolicy Engine Lambda ARN

### ONTAP 端
- 已建立 FSx for ONTAP 檔案系統
- 已設定 SVM（Storage Virtual Machine）
- 可以使用管理員權限存取

## 架構

```
ONTAP SVM（檔案操作）
  → FPolicy Engine（外部伺服器 / Lambda）
    → SQS Ingestion Queue
      → SQS → EventBridge Bridge Lambda
        → EventBridge Custom Bus
          → 依 UC 劃分的 EventBridge Rule
            → Step Functions
```

## ONTAP FPolicy 設定步驟

### Step 1: 註冊 FPolicy 外部引擎

```bash
# 透過 ONTAP CLI 註冊外部引擎（ONTAP 9.11+ 建議格式）
# Note: `vserver` 前綴已不建議使用，但保持向下相容
# 指定 FPolicy Engine Lambda 的 Function URL 或 ALB 端點

fpolicy policy external-engine create \
  -vserver <svm_name> \
  -engine-name fpolicy-aws-engine \
  -primary-servers <fpolicy_engine_endpoint_ip> \
  -port 9898 \
  -extern-engine-type asynchronous \
  -ssl-option no-auth
```

**參數說明：**
- `-vserver`：SVM 名稱
- `-engine-name`：引擎識別名稱（任意）
- `-primary-servers`：FPolicy Engine 的端點 IP
- `-port`：FPolicy Engine 的接聽連接埠
- `-extern-engine-type`：`asynchronous`（非同步模式 = 僅通知，不阻擋）
- `-ssl-option`：SSL 設定（正式環境建議 `server-auth`）

### Step 2: 定義 FPolicy 事件

```bash
# 定義要監控的檔案操作
fpolicy policy event create \
  -vserver <svm_name> \
  -event-name fpolicy-file-events \
  -protocol cifs \
  -file-operations create,write,delete,rename \
  -filters first-write
```

**參數說明：**
- `-event-name`：事件定義名稱
- `-protocol`：監控協定（`cifs` = SMB、`nfsv3`、`nfsv4`）
- `-file-operations`：監控的操作
- `-filters`：`first-write` = 僅在首次寫入時通知（減少重複）

### Step 3: 建立 FPolicy 政策

```bash
# 建立 FPolicy 政策
fpolicy policy create \
  -vserver <svm_name> \
  -policy-name fpolicy-aws-notify \
  -events fpolicy-file-events \
  -engine fpolicy-aws-engine \
  -is-mandatory false
```

**參數說明：**
- `-policy-name`：政策名稱
- `-events`：Step 2 中建立的事件定義
- `-engine`：Step 1 中建立的外部引擎
- `-is-mandatory`：`false` = 即使引擎連線失敗也允許檔案操作

### Step 4: 啟用 FPolicy 政策

```bash
# 啟用政策（優先順序 1 = 最高優先順序）
fpolicy enable \
  -vserver <svm_name> \
  -policy-name fpolicy-aws-notify \
  -sequence-number 1
```

### Step 5: 設定範圍（選用）

```bash
# 僅監控特定磁碟區/目錄時
fpolicy policy scope create \
  -vserver <svm_name> \
  -policy-name fpolicy-aws-notify \
  -volumes-to-include vol1,vol2 \
  -export-policies-to-include default
```

## 運作驗證

### 確認 FPolicy 連線狀態

```bash
# 確認 FPolicy 引擎的連線狀態
fpolicy show-engine \
  -vserver <svm_name> \
  -engine-name fpolicy-aws-engine

# 確認 FPolicy 政策的狀態
fpolicy show \
  -vserver <svm_name>
```

### 建立測試檔案

```bash
# 透過 SMB/NFS 建立測試檔案
echo "test" > /mnt/fsxn/vol1/products/test-fpolicy.txt

# 確認訊息是否已抵達 SQS 佇列
aws sqs get-queue-attributes \
  --queue-url <ingestion_queue_url> \
  --attribute-names ApproximateNumberOfMessages
```

### 確認 EventBridge 事件

```bash
# 在 CloudWatch Logs 中確認 Bridge Lambda 的日誌
aws logs filter-log-events \
  --log-group-name /aws/lambda/fsxn-fpolicy-bridge-<stack_name> \
  --start-time $(date -d '5 minutes ago' +%s000)
```

## 疑難排解

### 問題 1: FPolicy 引擎無法連線

**症狀**：`fpolicy show-engine` 顯示 `disconnected` 狀態

**原因與處理：**
1. 確認 Security Group 是否允許連接埠 9898 的輸入流量
2. 確認 FPolicy Engine 的端點 IP 是否正確
3. 確認 FPolicy Engine Lambda/ECS 任務是否已啟動

### 問題 2: 事件未抵達 SQS

**症狀**：檔案操作之後 SQS 佇列仍為空

**原因與處理：**
1. 確認 FPolicy 政策已啟用（`fpolicy show`）
2. 確認範圍設定中包含目標磁碟區
3. 在 FPolicy Engine Lambda 的 CloudWatch Logs 中確認錯誤
4. 確認已設定 `-is-mandatory false`（為 true 時，連線失敗會阻擋檔案操作）

### 問題 3: 結構描述驗證失敗

**症狀**：DLQ 中堆積訊息

**原因與處理：**
1. 確認 DLQ 訊息的 `validation_errors` 欄位
2. 確認 FPolicy Engine 的事件轉換邏輯
3. 確認與 JSON Schema（`shared/schemas/fpolicy-event-schema.json`）的一致性

### 問題 4: EventBridge 規則不相符

**症狀**：SQS → EventBridge 成功，但 Step Functions 未啟動

**原因與處理：**
1. 確認 EventBridge 規則的模式（檔案路徑前綴、副檔名）
2. 在 CloudTrail 中確認 EventBridge 事件的傳遞狀態
3. 確認 Step Functions 的執行角色具有 `states:StartExecution` 權限

## 安全注意事項

### 正式環境建議設定

1. **SSL/TLS**：以 `-ssl-option server-auth` 啟用加密通訊
2. **網路隔離**：將 FPolicy Engine 放在 Private Subnet 中
3. **IAM 最小權限**：FPolicy Engine Lambda 僅允許傳送到 SQS
4. **DLQ 監控**：為 DLQ 訊息數量設定警示
5. **日誌保留**：設定 CloudWatch Logs 的保留期限（建議 30 天）

### Lambda 封裝注意事項（Phase 10 部署經驗）

1. **jsonschema 版本**：請使用 `4.17.x`。`4.18+` 依賴 `rpds-py`，在 ARM64 Lambda 環境中會發生原生二進位相容性問題
2. **結構描述檔案位置**：`fpolicy-event-schema.json` 與 `handler.py` 放在同一目錄
3. **SCHEMA_PATH 環境變數**：以 Lambda 環境變數指定 `fpolicy-event-schema.json`（相對路徑）
4. **封裝腳本**：使用 `scripts/package_fpolicy_lambdas.sh` 執行可重現的建置
5. **Guard Hook**：`Resource: "*"` 違反 Guard 規則。請使用 `arn:aws:cloudwatch:${Region}:${AccountId}:*` 格式

### EventBridge Archive 的限制

EventBridge Archive 資源有時會在 CloudFormation 的 PropertyValidation 中失敗。
如果需要 Archive，請在主堆疊之外手動建立，或透過堆疊更新加入。

### FPolicy Server (ECS Fargate) 部署經驗

#### 經由 NLB 的 FPolicy 連線問題（重要）

**驗證結果：ONTAP FPolicy 經由 NLB TCP 透通時，交握未能完成。**

- NLB 能建立 TCP 連線，但 FPolicy 的 NEGO_REQ/RESP 交握無法完成
- 推測原因是 ONTAP FPolicy 的 external-engine 工作階段管理與 NLB/Fargate 目標路徑之間的交互作用（來源 IP 保留、健康檢查干擾、連線重用語意等）
- 這是在本驗證環境中的觀測結果，並非斷言這是 NLB 的通用限制
- 請為 ONTAP external-engine 指定 **Fargate 任務的直接 Private IP**
- NLB 僅用於健康檢查 + 服務探索

#### Fargate Direct IP 的維運前提

- 以 `DesiredCount=1` 為前提的設計（IP Updater Lambda 將單一任務的 IP 註冊到 ONTAP）
- 由於是 ONTAP 發起 TCP 連線，需要在 Security Group 中允許 **inbound TCP 9898**
- 設定 `is-mandatory: false` 時，伺服器中斷期間事件會被丟棄（檔案操作繼續）
- 如果需要零事件遺失，請考慮 ONTAP Persistent Store (9.14.1+)
- IP Updater Lambda 偵測 ECS Task State Change，並透過 ONTAP REST API 自動更新

#### 逾時設定

- 伺服器的 `conn.settimeout` 請設定為 **300 秒以上**
- ONTAP 的 `keep_alive_interval` 預設為 2 分鐘（120 秒）
- 如果逾時小於等於 keep_alive_interval，會在收到 KEEP_ALIVE 之前中斷連線

#### VPC Endpoints 需求

ECS Fargate (Private Subnet) 必須具備以下 VPC Endpoints：

| Endpoint | Type | 用途 |
|----------|------|------|
| `com.amazonaws.<region>.ecr.dkr` | Interface | 提取容器映像 |
| `com.amazonaws.<region>.ecr.api` | Interface | 取得 ECR 驗證權杖 |
| `com.amazonaws.<region>.s3` | Gateway | ECR 映像層（經由 S3） |
| `com.amazonaws.<region>.logs` | Interface | 輸出到 CloudWatch Logs |
| `com.amazonaws.<region>.sts` | Interface | IAM 角色驗證 |
| `com.amazonaws.<region>.sqs` | Interface | 傳送 SQS 訊息（realtime 模式） |

#### Security Group 設定

```
FPolicy Server SG:
  Inbound: TCP 9898 from 10.0.0.0/8 (VPC CIDR — NLB health check + ONTAP data LIF)
  Outbound: TCP 443 to 0.0.0.0/0 (經由 VPC Endpoints)

VPC Endpoint SG (default SG):
  Inbound: TCP 443 from 10.0.0.0/16 (整個 VPC CIDR)
```

#### NFSv3 事件設定

FPolicy 事件需要依協定分別建立：

```bash
# 用於 CIFS (SMB)
fpolicy policy event create \
  -vserver SVM_NAME -event-name fpolicy_cifs_events \
  -protocol cifs -file-operations create,write,delete,rename

# 用於 NFSv3（作為獨立的事件建立）
fpolicy policy event create \
  -vserver SVM_NAME -event-name fpolicy_nfs_events \
  -protocol nfsv3 -file-operations create,write,delete,rename

# 將兩個事件都關聯到政策
# REST API: {"events": [{"name": "fpolicy_cifs_events"}, {"name": "fpolicy_nfs_events"}]}
```

## SMB (CIFS) 測試步驟（必須有 Active Directory）

### 前提條件（SMB 補充）

- AWS Managed Microsoft AD（或 Self-Managed AD）
- FSx for ONTAP SVM 已加入 AD 網域（**建立 SVM 時必須包含 AD 設定**）
- 已建立 CIFS 共用

### SMB 環境建置步驟

```bash
# 1. 建立 AWS Managed Microsoft AD（20-30 分鐘）
aws ds create-microsoft-ad \
  --name fpolicy.local --short-name FPOLICY \
  --password '<AD_PASSWORD>' \
  --vpc-settings VpcId=<VPC>,SubnetIds=<SUBNET1>,<SUBNET2> \
  --edition Standard --region ap-northeast-1

# 2. 建立 FSx for ONTAP SVM（含加入 AD）
# 重要：無法事後向僅支援 NFS 的既有 SVM 新增 CIFS（FSx for ONTAP 的限制）
aws fsx create-storage-virtual-machine \
  --file-system-id <FS_ID> --name FPolicySMB \
  --active-directory-configuration \
    'NetBiosName=FPOLSMB,SelfManagedActiveDirectoryConfiguration={DomainName=fpolicy.local,UserName=Admin,Password=<AD_PASSWORD>,DnsIps=[<AD_DNS1>,<AD_DNS2>],OrganizationalUnitDistinguishedName="OU=Computers,OU=fpolicy,DC=fpolicy,DC=local"}' \
  --root-volume-security-style NTFS

# 3. 建立磁碟區（NTFS 安全樣式）
aws fsx create-volume --volume-type ONTAP --name smb_test_vol \
  --ontap-configuration '{
    "JunctionPath": "/smb_test",
    "StorageVirtualMachineId": "<SVM_ID>",
    "SizeInMegabytes": 1024,
    "SecurityStyle": "NTFS"
  }'

# 4. 建立 CIFS 共用（ONTAP REST API）
curl -sk -u fsxadmin:<PASS> -X POST \
  'https://<MGMT_IP>/api/protocols/cifs/shares' \
  -H 'Content-Type: application/json' \
  -d '{"svm":{"uuid":"<SVM_UUID>"},"name":"smb_test","path":"/smb_test"}'

# 5. FPolicy 設定（CIFS 事件）
# Engine: 使用相同的 fpolicy_aws_engine
# Event: protocol=cifs, file_operations=create,write,delete,rename
# Policy: 相同的組態

# 6. SMB 測試
smbclient //<SVM_IP>/smb_test -U 'FPOLICY\Admin%<AD_PASSWORD>' \
  --option='client min protocol=SMB2' \
  -c 'put /tmp/test.txt SMB-FPOLICY-TEST.txt'

# 7. 確認 SQS
aws sqs receive-message --queue-url <QUEUE_URL> --max-number-of-messages 5
```

### SMB 特有的注意事項

- **建立 SVM 時必須包含 AD 設定**：在 FSx for ONTAP 中，無法事後向僅支援 NFS 的既有 SVM 新增 CIFS 協定
- **指定 OU**：AWS Managed AD 中使用 `OU=Computers,OU=<domain>,DC=<domain>,DC=local`
- **SMB 連接埠 445**：僅當 SVM 包含 CIFS 協定時才會開放
- **驗證**：使用 AD 使用者（`DOMAIN\username`）驗證。`fsxadmin` 無法進行 SMB 驗證

---

## 相關文件

- [事件驅動 README（快速入門）](../event-driven/README.md)
- [事件驅動架構設計](../event-driven/architecture-design.md)
- [FPolicy 設定參考](../event-driven/fpolicy-configuration-reference.md)
- [FPolicy Server 部署架構](../event-driven/fpolicy-server-deployment-architecture.md)
- [遷移指南](../event-driven/migration-guide.md)
- [ONTAP FPolicy 文件](https://docs.netapp.com/us-en/ontap/nas-audit/fpolicy-config-types-concept.html)
- [FSx for ONTAP FPolicy](https://docs.aws.amazon.com/fsx/latest/ONTAPGuide/file-access-auditing.html)

---

## E2E 驗證步驟（需要 VPC 內存取）

以下步驟必須在 VPC 內的 EC2 執行個體上執行。

### 前提條件

- 可以 SSH 登入 VPC 內的 EC2
- 可以 SSH 連線到 FSx for ONTAP SVM 管理端點（<SVM_MGMT_IP>）
- 已知 fsxadmin 密碼

### Step 1: 確認 NLB Private IP

```bash
aws ec2 describe-network-interfaces \
  --filters "Name=description,Values=ELB net/fp-nlb-fsxn-fp-srv/*" \
  --query 'NetworkInterfaces[*].PrivateIpAddress' --output text
```

### Step 2: ONTAP FPolicy 設定（SVM 管理 CLI）

```bash
# 從 EC2 SSH 連線到 FSx for ONTAP SVM
ssh fsxadmin@<SVM_MGMT_IP>

# 建立外部引擎
fpolicy policy external-engine create \
  -vserver FSxN_OnPre \
  -engine-name fpolicy_aws_engine \
  -primary-servers <NLB_PRIVATE_IP> \
  -port 9898 \
  -extern-engine-type asynchronous

# 定義事件
fpolicy policy event create \
  -vserver FSxN_OnPre \
  -event-name fpolicy_file_events \
  -protocol cifs \
  -file-operations create,write,delete,rename

# 建立政策
fpolicy policy create \
  -vserver FSxN_OnPre \
  -policy-name fpolicy_aws \
  -events fpolicy_file_events \
  -engine fpolicy_aws_engine \
  -is-mandatory false

# 設定範圍
fpolicy policy scope create \
  -vserver FSxN_OnPre \
  -policy-name fpolicy_aws \
  -volumes-to-include "*"

# 啟用
fpolicy enable \
  -vserver FSxN_OnPre \
  -policy-name fpolicy_aws \
  -sequence-number 1

# 確認連線
fpolicy show-engine -vserver FSxN_OnPre
```

### Step 3: 建立測試檔案

```bash
# 使用 NFSv4.1 掛載（建議）
# 重要：vers=4 會協商為 NFSv4.2，而 FPolicy 不支援 NFSv4.2
sudo mount -t nfs -o vers=4.1 <SVM_IP>:/vol1 /mnt/fsxn

# 建立測試檔案
echo "fpolicy e2e test $(date)" > /mnt/fsxn/test-fpolicy-event.txt
```

### Step 4: 確認 FPolicy Server 日誌

```bash
aws logs filter-log-events \
  --log-group-name "/ecs/fsxn-fpolicy-server-fsxn-fp-srv" \
  --start-time $(python3 -c "import time; print(int((time.time()-60)*1000))") \
  --region ap-northeast-1 \
  --query 'events[*].message' --output text
```

預期的日誌：
```
[Handshake] Policy=fpolicy_aws | Session=...
[Event] /vol1/test-fpolicy-event.txt
[SQS] Sent: /vol1/test-fpolicy-event.txt (create)
```

### Step 5: 確認 SQS 訊息

```bash
aws sqs receive-message \
  --queue-url "https://sqs.${AWS_REGION}.amazonaws.com/${AWS_ACCOUNT_ID}/fsxn-fpolicy-ingestion-<STACK_NAME>" \
  --max-number-of-messages 5 \
  --region ${AWS_REGION}
```

### Step 6: 確認 EventBridge 事件

確認事件已抵達 EventBridge 自訂匯流排 `fsxn-fpolicy-events`。
建立測試用的 CloudWatch Logs 規則來確認。
