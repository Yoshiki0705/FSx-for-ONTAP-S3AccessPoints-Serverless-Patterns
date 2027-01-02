# 通訊網路分析 — CDR/網路日誌異常偵測 Demo Guide

🌐 **Language / 言語**: [日本語](demo-guide.md) | [English](demo-guide.en.md) | [한국어](demo-guide.ko.md) | [简体中文](demo-guide.zh-CN.md) | 繁體中文 | [Français](demo-guide.fr.md) | [Deutsch](demo-guide.de.md) | [Español](demo-guide.es.md)

## Executive Summary

本示範展示 CDR（通話詳細記錄）和網路設備日誌的自動分析管線。透過 Athena 做流量統計，透過 Bedrock 做異常偵測，實現網路故障早期發現和合規報告的自動化。

**示範的核心訊息**：AI 自動分析 CDR/網路日誌，即時偵測異常，並自動產生每日報告。

**預計時間**：3～5 分鐘

---

## Target Audience & Persona

| 項目 | 詳情 |
|------|------|
| **職位** | 網路維運工程師 / NOC 操作員 |
| **日常工作** | 網路監控、故障處理、流量分析、編製合規報告 |
| **挑戰** | 希望從大量 CDR/日誌中及早發現異常，並自動化提交給主管機關的報告 |
| **期望成果** | 縮短 MTTR（平均修復時間），減少報告編製工作量 |

### Persona: 田中先生/小姐（網路維運工程師）

- 每天處理數百萬筆 CDR 和大量 syslog
- 「希望系統自動偵測異常，我只確認重要的警示」
- 希望自動化每月提交給主管機關的網路品質報告

---

## Demo Scenario: 通訊網路的異常偵測與報告自動化

### 工作流程整體圖

```
CDR / 網路日誌  →  自動偵測  →  統計分析 / 異常偵測  →  每日報告
 (FSx for ONTAP)              S3 AP        Athena / Bedrock        S3 + SNS 警示
```

---

## 逐步部署與驗證步驟

### Step 1: 確認前提條件

```bash
# 確認 AWS CLI 版本
aws --version   # 必須為 v2.x

# 確認 SAM CLI 版本
sam --version   # 1.x 以上

# 確認 Python 版本
python3 --version  # 3.9 以上

# 確認 AWS 憑證
aws sts get-caller-identity
```

### Step 2: 複製儲存庫並切換目錄

```bash
git clone https://github.com/Yoshiki0705/FSx-for-ONTAP-S3AccessPoints-Serverless-Patterns.git fsxn-s3ap-serverless-patterns
cd fsxn-s3ap-serverless-patterns/solutions/industry/telecom-network-analytics
```

### Step 3: 放置測試用範例資料

在 FSx for ONTAP 磁碟區上依以下結構放置範例資料：

```
/cdr/
  2026/06/02/morning.csv       # CDR 檔案（CSV 格式）
  2026/06/02/afternoon.csv
  2026/06/02/evening.parquet   # CDR 檔案（Parquet 格式）
/syslog/
  2026/06/02/router01.log      # Syslog RFC 5424 格式
  2026/06/02/switch01.log
```

**CDR 範例資料（CSV 格式）**：
```csv
caller_id,callee_id,duration_sec,timestamp,cell_tower_id
09012345678,09098765432,120,2026-06-02T09:15:30Z,TOWER-001
09087654321,09011112222,45,2026-06-02T09:16:00Z,TOWER-002
```

**Syslog 範例資料（RFC 5424 格式）**：
```
<34>1 2026-06-02T09:20:00Z router01 kernel - - link-down interface GigabitEthernet0/1
<165>1 2026-06-02T09:21:00Z switch01 system - - CPU utilization 85% exceeds threshold
```


**NFS 掛載和檔案放置範例：**

```bash
# FSx for ONTAP NFS 掛載
sudo mount -t nfs <FSx-ONTAP-DATA-LIF-IP>:/vol1 /mnt/fsxn

# 放置範例資料
cp -r sample-data/* /mnt/fsxn/<prefix>/
```

### Step 4: SAM 建置與部署

```bash
# SAM 建置
# 前提：需要 AWS SAM CLI。sam build 會自動封裝程式碼和共用層。
sam build

# 部署（複製 samconfig.toml.example 並編輯）
cp samconfig.toml.example samconfig.toml
# 編輯 samconfig.toml 的 parameter_overrides

# 或直接部署
sam deploy \
  --stack-name fsxn-telecom-demo \
  --parameter-overrides \
    S3AccessPointAlias=<your-s3ap-alias> \
    S3AccessPointName=<your-s3ap-name> \
    VpcId=<your-vpc-id> \
    PrivateSubnetIds=<subnet-1>,<subnet-2> \
    NotificationEmail=<your-email@example.com> \
    CdrSuffixFilter=".csv,.asn1,.parquet" \
    AnomalyThresholdStdDev=3 \
    CapacityThresholdPercent=80 \
  --capabilities CAPABILITY_IAM CAPABILITY_AUTO_EXPAND \
  --region ap-northeast-1
```

### Step 5: 確認部署

```bash
# 確認堆疊狀態
aws cloudformation describe-stacks \
  --stack-name fsxn-telecom-demo \
  --query "Stacks[0].StackStatus" \
  --region ap-northeast-1

# 確認 Lambda 函式清單
aws lambda list-functions \
  --query "Functions[?contains(FunctionName, 'telecom')].FunctionName" \
  --region ap-northeast-1
```

### Step 6: 手動執行工作流程

```bash
# 取得 Step Functions ARN
STATE_MACHINE_ARN=$(aws cloudformation describe-stacks \
  --stack-name fsxn-telecom-demo \
  --query "Stacks[0].Outputs[?OutputKey=='WorkflowStateMachineArn'].OutputValue" \
  --output text \
  --region ap-northeast-1)

# 手動執行工作流程
EXECUTION_ARN=$(aws stepfunctions start-execution \
  --state-machine-arn $STATE_MACHINE_ARN \
  --region ap-northeast-1 \
  --query "executionArn" \
  --output text)

echo "Execution ARN: $EXECUTION_ARN"
```

### Step 7: 監控執行狀態

```bash
# 確認執行狀態
aws stepfunctions describe-execution \
  --execution-arn $EXECUTION_ARN \
  --query "status" \
  --region ap-northeast-1

# 依步驟確認執行歷程
aws stepfunctions get-execution-history \
  --execution-arn $EXECUTION_ARN \
  --region ap-northeast-1 \
  --output table
```

### Step 8: 確認輸出結果

```bash
# 取得輸出儲存貯體名稱
OUTPUT_BUCKET=$(aws cloudformation describe-stacks \
  --stack-name fsxn-telecom-demo \
  --query "Stacks[0].Outputs[?OutputKey=='OutputBucketName'].OutputValue" \
  --output text \
  --region ap-northeast-1)

# 用今天的日期確認報告
TODAY=$(date +%Y-%m-%d)
aws s3 ls s3://${OUTPUT_BUCKET}/reports/daily/${TODAY}/ --region ap-northeast-1

# 確認 CDR 流量統計
aws s3 cp \
  s3://${OUTPUT_BUCKET}/reports/daily/${TODAY}/cdr-stats.json \
  - --region ap-northeast-1 | python3 -m json.tool

# 確認異常偵測結果
aws s3 cp \
  s3://${OUTPUT_BUCKET}/reports/daily/${TODAY}/anomalies.json \
  - --region ap-northeast-1 | python3 -m json.tool
```

### Step 9: 確認 CloudWatch 指標

```bash
# 確認處理統計指標
aws cloudwatch get-metric-statistics \
  --namespace FSxN-S3AP-Patterns \ # allow:naming
  --metric-name SuccessCount \
  --dimensions Name=UseCase,Value=telecom-network-analytics \
  --start-time $(date -v-1H +%Y-%m-%dT%H:%M:%S) \
  --end-time $(date +%Y-%m-%dT%H:%M:%S) \
  --period 3600 \
  --statistics Sum \
  --region ap-northeast-1
```

---

## 驗證檢查清單

| 檢查項目 | 確認方法 | 預期結果 |
|------------|---------|--------------|
| CDR 檔案偵測 | Step Functions 執行日誌 | Discovery 步驟回傳 CDR 檔案數 |
| Athena 流量統計 | 確認 S3 輸出儲存貯體 | 已產生 `cdr-stats.json` |
| syslog 剖析 | Step Functions 執行日誌 | Log Analyzer 步驟完成 |
| 異常偵測 | 確認 `anomalies.json` | 包含帶異常標記的記錄（取決於測試資料） |
| 每日報告 | 確認 S3 儲存貯體 | `reports/daily/{today}/` 下存在 `network-health.json` |
| SNS 警示 | 確認收到郵件 | 僅在存在嚴重異常時才會收到通知郵件 |

---

## 疑難排解

| 症狀 | 原因 | 解決方法 |
|------|------|--------|
| Discovery Lambda 逾時 | 從 VPC 內存取 S3 AP 失敗 | 確認 NetworkOrigin 設定。Internet Origin AP 需要在 VPC 外執行或經由 NAT Gateway |
| CDR 剖析錯誤 | 檔案格式超出預期 | 確認 `CdrSuffixFilter` 參數。詳細錯誤記錄在 `errors/cdr/` 中 |
| Athena 查詢失敗 | 工作群組設定不完整 | 確認 Athena 工作群組和查詢結果儲存貯體的設定 |
| Bedrock 呼叫失敗 | 未允許模型存取 | 在 Bedrock 主控台啟用模型存取 |
| S3 AP 回傳 `AccessDenied` | IAM 政策的 ARN 格式錯誤 | 確認使用了 `arn:aws:s3:{region}:{account}:accesspoint/{name}` 格式 |

> 部署或執行遇到問題時，請參閱通用的[部署指南](../../../../docs/en/deployment-guide.md#troubleshooting)。
> 其中除了常見的部署錯誤，還依症狀整理了「執行成功但結果為空」一類的症狀。

---

## Storyboard（5 個部分 / 3～5 分鐘）

### Section 1: Problem Statement（0:00–0:45）

**旁白要點**：
> 每天累積數百萬筆 CDR 和網路日誌。人工分析發現異常耗時，編製提交給主管機關的報告也費工。

**Key Visual**: CDR 檔案清單、syslog 檔案的累積情況

### Section 2: Data Discovery（0:45–1:30）

**旁白要點**：
> EventBridge Scheduler 每天 00:00 UTC 啟動工作流程。Discovery Lambda 透過 S3 AP 自動偵測 CDR 和 syslog 檔案。

**Key Visual**: Step Functions 圖、Discovery 步驟的執行日誌

### Section 3: Traffic Analysis（1:30–2:30）

**旁白要點**：
> CDR Analyzer 用 Athena 彙總通話統計，算出各時段通話量、平均通話時長和尖峰同時連線數。

**Key Visual**: Athena 查詢結果、流量統計圖

### Section 4: Anomaly Detection（2:30–3:45）

**旁白要點**：
> Bedrock 與 7 天基準線比較，偵測超過 3σ 的異常。同時從 syslog 自動偵測 link-down 和設備故障事件。

**Key Visual**: 異常偵測結果 JSON、設備故障事件清單

### Section 5: Daily Report（3:45–5:00）

**旁白要點**：
> Report Lambda 自動產生每日網路健康報告。儲存到 S3，有嚴重異常時透過 SNS 發出警示。維運人員只需確認和處理。

**Key Visual**: 網路健康報告 JSON、SNS 通知郵件

---

## 清理

```bash
# 刪除輸出儲存貯體中的資料
aws s3 rm s3://${OUTPUT_BUCKET} --recursive --region ap-northeast-1

# 刪除堆疊
aws cloudformation delete-stack \
  --stack-name fsxn-telecom-demo \
  --region ap-northeast-1

# 等待刪除完成
aws cloudformation wait stack-delete-complete \
  --stack-name fsxn-telecom-demo \
  --region ap-northeast-1

echo "清理完成"
```

---

## Technical Notes

| 元件 | 職責 |
|--------------|------|
| Step Functions | 工作流程編排（平行 Map State） |
| Lambda (Discovery) | 從 S3 AP 偵測 CDR/syslog 檔案 |
| Lambda (CDR Analyzer) | CDR 剖析 + Athena 流量統計 |
| Lambda (Log Analyzer) | Syslog RFC 5424 剖析 + 設備故障偵測 |
| Lambda (Anomaly Detector) | 透過 Bedrock 做 3σ 異常偵測 |
| Lambda (Report) | 產生每日報告 + SNS 警示 |

### 回退

| 情境 | 因應 |
|---------|------|
| Athena 查詢失敗 | 以指數退避重試 3 次後記錄錯誤 |
| Bedrock 推論失敗 | 以指數退避重試 3 次後透過 SNS 通知 |
| CDR 剖析失敗 | 在 `errors/cdr/` 中記錄錯誤，並繼續處理其餘檔案 |

---

*本文件是用於技術簡報示範影片製作的指南。*
## 已驗證的 UI/UX 截圖

### 驗證狀態

- ⏳ **E2E 驗證**：尚未進行（計畫部署並執行）
- 📸 **UI/UX 截圖**：尚未進行（驗證後拍攝）

### 建議截圖清單

計畫在驗證時拍攝以下畫面：

- Step Functions 工作流程執行成功畫面
- S3 輸出儲存貯體的目錄結構
- AI/ML 處理結果的 JSON 預覽
- SNS 通知郵件
- CloudWatch 指標儀表板

---


![Step Functions Graph View (SUCCEEDED)](../../../../docs/screenshots/masked/uc18-demo/step-functions-execution-succeeded.png)

## 截圖指南

### 事前準備

```bash
# 建立 Lambda 套件
cd solutions/industry/telecom-network-analytics
# 前提：需要 AWS SAM CLI。sam build 會自動封裝程式碼和共用層。
sam build

# 部署
sam deploy --guided
```

### 截圖步驟

1. **放置範例資料**：透過 S3 AP 上傳測試檔案
2. **執行工作流程**：手動執行 Step Functions
3. **截圖**：
   - Step Functions 執行圖（SUCCEEDED 狀態）
   - S3 輸出儲存貯體總覽
   - AI 處理結果 JSON 預覽
   - SNS 通知郵件（確認收到）
4. **遮蔽處理**：用 `python3 scripts/mask_uc_demos.py <stack-name>` 自動遮蔽

### 遮蔽對象

- AWS 帳戶 ID（12 位數）
- 資源 ID（vpc-xxx、subnet-xxx 等）
- IP 位址
- 電子郵件地址
- 瀏覽器中顯示的使用者名稱

> 詳情請參閱 [`docs/screenshots/MASK_GUIDE.md`](../../../../docs/screenshots/MASK_GUIDE.md)。

