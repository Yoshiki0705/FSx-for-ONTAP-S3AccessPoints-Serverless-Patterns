# 旅遊與飯店 — 訂房文件處理 / 設施巡檢影像分析 Demo Guide

🌐 **Language / 言語**: [日本語](demo-guide.md) | [English](demo-guide.en.md) | [한국어](demo-guide.ko.md) | [简体中文](demo-guide.zh-CN.md) | 繁體中文 | [Français](demo-guide.fr.md) | [Deutsch](demo-guide.de.md) | [Español](demo-guide.es.md)

## Executive Summary

本示範展示飯店和日式旅館的訂房文件與設施巡檢影像的自動分析管線。透過 Textract/Comprehend 擷取訂房資料，透過 Rekognition/Bedrock 分析設施狀態，實現營運提效和設施品質維護的自動化。

**示範的核心訊息**：AI 自動解析訂房文件並擷取結構化資料，並從設施巡檢影像自動產生狀態評分和維護建議。

**預計時間**：3～5 分鐘

---

## Target Audience & Persona

| 項目 | 詳情 |
|------|------|
| **職位** | 連鎖飯店營運經理 / 設施管理負責人 |
| **日常工作** | 訂房管理、設施巡檢、維護計畫、品質管理 |
| **挑戰** | 大量訂房文件的人工處理，以及對設施狀態的定量掌握 |
| **期望成果** | 縮短文件處理時間，並讓設施品質可視化 |

---

## Demo Scenario: 訂房文件處理與設施狀態分析的自動化

### 工作流程整體圖

```
訂房文件 / 設施影像  →  自動偵測  →  資料擷取 / 狀態分析  →  產生報告
 (FSx for ONTAP)           S3 AP      Textract / Rekognition    S3 + SNS
```

---

## 逐步部署與驗證步驟

### Step 1: 確認前提條件

```bash
aws --version          # AWS CLI v2
sam --version          # SAM CLI
python3 --version      # Python 3.9+
aws sts get-caller-identity
```

### Step 2: 複製儲存庫並切換目錄

```bash
git clone https://github.com/Yoshiki0705/FSx-for-ONTAP-S3AccessPoints-Serverless-Patterns.git fsxn-s3ap-serverless-patterns
cd fsxn-s3ap-serverless-patterns/solutions/industry/travel-document-processing
```

### Step 3: 放置測試用範例資料

在 FSx for ONTAP 磁碟區上依以下結構放置範例資料：

```
/reservations/
  2026/06/booking-confirmation-001.pdf    # 訂房確認書
  2026/06/cancellation-notice-002.pdf     # 取消通知
  2026/06/guest-correspondence-003.pdf    # 旅客往來文件
/inspections/
  2026/06/room-101-bathroom.jpg           # 客房巡檢影像
  2026/06/lobby-entrance.png              # 公共區域巡檢影像
  2026/06/exterior-wall-north.tiff        # 外牆巡檢影像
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
# 前提：需要 AWS SAM CLI。sam build 會自動封裝程式碼和共用層。
sam build

cp samconfig.toml.example samconfig.toml
# 編輯 samconfig.toml

sam deploy \
  --stack-name fsxn-travel-demo \
  --parameter-overrides \
    S3AccessPointAlias=<your-s3ap-alias> \
    S3AccessPointName=<your-s3ap-name> \
    VpcId=<your-vpc-id> \
    PrivateSubnetIds=<subnet-1>,<subnet-2> \
    NotificationEmail=<your-email@example.com> \
  --capabilities CAPABILITY_IAM CAPABILITY_AUTO_EXPAND \
  --region ap-northeast-1
```

### Step 5: 手動執行工作流程

```bash
STATE_MACHINE_ARN=$(aws cloudformation describe-stacks \
  --stack-name fsxn-travel-demo \
  --query "Stacks[0].Outputs[?OutputKey=='WorkflowStateMachineArn'].OutputValue" \
  --output text --region ap-northeast-1)

EXECUTION_ARN=$(aws stepfunctions start-execution \
  --state-machine-arn $STATE_MACHINE_ARN \
  --region ap-northeast-1 --query "executionArn" --output text)
```

### Step 6: 確認輸出結果

```bash
OUTPUT_BUCKET=$(aws cloudformation describe-stacks \
  --stack-name fsxn-travel-demo \
  --query "Stacks[0].Outputs[?OutputKey=='OutputBucketName'].OutputValue" \
  --output text --region ap-northeast-1)

TODAY=$(date +%Y-%m-%d)
aws s3 ls s3://${OUTPUT_BUCKET}/reports/${TODAY}/ --region ap-northeast-1

# 確認訂房處理摘要
aws s3 cp s3://${OUTPUT_BUCKET}/reports/${TODAY}/reservation-summary.json \
  - --region ap-northeast-1 | python3 -m json.tool

# 確認設施狀態報告
aws s3 cp s3://${OUTPUT_BUCKET}/reports/${TODAY}/facility-condition.json \
  - --region ap-northeast-1 | python3 -m json.tool
```

---

## 驗證檢查清單

| 檢查項目 | 確認方法 | 預期結果 |
|------------|---------|--------------|
| 訂房文件偵測 | Step Functions 日誌 | Discovery 回傳文件檔案數 |
| 資料擷取 | reservation-summary.json | 包含旅客姓名、日期、房型、金額 |
| 多語言支援 | 用英文文件測試 | 語言偵測 + 選擇合適的模型 |
| 設施狀態分析 | facility-condition.json | 包含清潔度評分（0–100） |
| 維護建議 | facility-condition.json | 包含 Bedrock 產生的建議 |
| 錯誤處理 | errors/ 目錄 | 擷取失敗文件的錯誤記錄 |

---

## 疑難排解

| 症狀 | 原因 | 解決方法 |
|------|------|--------|
| Discovery Lambda 逾時 | S3 AP 存取失敗 | 確認 NetworkOrigin 設定 |
| Textract 錯誤 | Cross-Region 設定不完整 | 確認到 us-east-1 的連線設定 |
| 語言偵測失敗 | 掃描品質不佳 | 建議使用高解析度掃描 |
| `AccessDenied` | IAM 政策 ARN 格式錯誤 | 確認 `arn:aws:s3:{region}:{account}:accesspoint/{name}` 格式 |

> 部署或執行遇到問題時，請參閱通用的[部署指南](../../../../docs/en/deployment-guide.md#troubleshooting)。
> 其中除了常見的部署錯誤，還依症狀整理了「執行成功但結果為空」一類的症狀。

---

## 清理

```bash
aws s3 rm s3://${OUTPUT_BUCKET} --recursive --region ap-northeast-1
aws cloudformation delete-stack --stack-name fsxn-travel-demo --region ap-northeast-1
aws cloudformation wait stack-delete-complete --stack-name fsxn-travel-demo --region ap-northeast-1
```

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


![Step Functions Graph View (SUCCEEDED)](../../../../docs/screenshots/masked/uc20-demo/step-functions-graph-view.png)

## 截圖指南

### 事前準備

```bash
# 建立 Lambda 套件
cd solutions/industry/travel-document-processing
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

