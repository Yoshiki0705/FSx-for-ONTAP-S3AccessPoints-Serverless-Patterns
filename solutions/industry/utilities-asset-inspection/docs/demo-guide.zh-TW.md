# 電力與公用事業 — 無人機影像檢查 / SCADA異常偵測 Demo Guide

🌐 **Language / 言語**: [日本語](demo-guide.md) | [English](demo-guide.en.md) | [한국어](demo-guide.ko.md) | [简体中文](demo-guide.zh-CN.md) | 繁體中文 | [Français](demo-guide.fr.md) | [Deutsch](demo-guide.de.md) | [Español](demo-guide.es.md)

## Executive Summary

本示範展示一條管線：AI/ML 服務透過 S3 Access Points 自動分析 FSx for ONTAP 上的檔案。

**預計時間**：3～5 分鐘

---

## Target Audience & Persona

| 項目 | 詳情 |
|------|------|
| **職位** | 電力公司設備管理部長 / 配電網維護負責人 |
| **日常工作** | 輸配電設備的無人機巡檢、SCADA 資料監控、維護計畫制定 |
| **挑戰** | 目視檢查無人機拍攝影像耗時龐大、判斷 SCADA 警報的優先順序 |
| **期望成果** | 無人機影像的自動異常偵測和 SCADA 日誌的整合分析 |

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
cd fsxn-s3ap-serverless-patterns/solutions/industry/utilities-asset-inspection
```

### Step 3: 放置測試用範例資料

請在 FSx for ONTAP 磁碟區上放置範例資料。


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
  --stack-name fsxn-utilities-inspection-demo \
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
  --stack-name fsxn-utilities-inspection-demo \
  --query "Stacks[0].Outputs[?OutputKey=='WorkflowStateMachineArn'].OutputValue" \
  --output text --region ap-northeast-1)

aws stepfunctions start-execution \
  --state-machine-arn $STATE_MACHINE_ARN \
  --region ap-northeast-1
```

### Step 6: 確認輸出結果

```bash
OUTPUT_BUCKET=$(aws cloudformation describe-stacks \
  --stack-name fsxn-utilities-inspection-demo \
  --query "Stacks[0].Outputs[?OutputKey=='OutputBucketName'].OutputValue" \
  --output text --region ap-northeast-1)

TODAY=$(date +%Y-%m-%d)
aws s3 ls s3://${OUTPUT_BUCKET}/reports/${TODAY}/ --region ap-northeast-1
```

---

## 疑難排解

| 症狀 | 原因 | 解決方法 |
|------|------|--------|
| Discovery Lambda 逾時 | S3 AP 存取失敗 | 確認 NetworkOrigin 設定 |
| `AccessDenied` | IAM 政策 ARN 格式錯誤 | 確認為 `arn:aws:s3:{region}:{account}:accesspoint/{name}` 格式 |
| AI/ML 服務錯誤 | 區域設定 | 確認 Cross-Region 設定 |

> 部署或執行遇到問題時，請參閱通用的[部署指南](../../../../docs/en/deployment-guide.md#troubleshooting)。
> 其中除了常見的部署錯誤，還依症狀整理了「執行成功但結果為空」一類的症狀。

---

## 清理

```bash
aws s3 rm s3://${OUTPUT_BUCKET} --recursive --region ap-northeast-1
aws cloudformation delete-stack --stack-name fsxn-utilities-inspection-demo --region ap-northeast-1
aws cloudformation wait stack-delete-complete --stack-name fsxn-utilities-inspection-demo --region ap-northeast-1
```

---

*本文件是用於技術簡報示範影片製作的指南。*
---

## 輸出位置：可透過 OutputDestination 選擇

本模式可透過 `OutputDestination` 參數選擇 AI 產出物的寫入位置。

| 模式 | 說明 |
|--------|------|
| `STANDARD_S3`（預設） | 寫入新的 S3 儲存貯體 |
| `FSXN_S3AP` | 透過 FSx for ONTAP S3 AP 寫回同一個磁碟區（NFS/SMB 使用者可直接檢視） |

```bash
# STANDARD_S3 模式（預設）
sam deploy --parameter-overrides OutputDestination=STANDARD_S3 ...

# FSXN_S3AP 模式（no data movement）
sam deploy --parameter-overrides OutputDestination=FSXN_S3AP OutputS3APPrefix=ai-outputs/ ...
```

詳情請參閱 [output-destination-patterns.md](../../../../docs/output-destination-patterns.md)。

---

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


![Step Functions Graph View (SUCCEEDED)](../../../../docs/screenshots/masked/uc25-demo/step-functions-graph-view.png)

## 截圖指南

### 事前準備

```bash
# 建立 Lambda 套件
cd solutions/industry/utilities-asset-inspection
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

