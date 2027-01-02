# 農業與食品 — 農地空拍影像分析 / 溯源文件管理 Demo Guide

🌐 **Language / 言語**: [日本語](demo-guide.md) | [English](demo-guide.en.md) | [한국어](demo-guide.ko.md) | [简体中文](demo-guide.zh-CN.md) | 繁體中文 | [Français](demo-guide.fr.md) | [Deutsch](demo-guide.de.md) | [Español](demo-guide.es.md)

## Executive Summary

本示範展示一條管線：偵測農地無人機影像中的作物異常，並自動分類溯源文件。透過 Rekognition/Bedrock 做植被分析，透過 Textract/Comprehend 擷取批次資訊，實現食品安全管理的自動化。

**示範的核心訊息**：AI 自動偵測無人機影像中的作物異常，並依批次對溯源文件自動分類、結構化。

**預計時間**：3～5 分鐘

---

## Target Audience & Persona

| 項目 | 詳情 |
|------|------|
| **職位** | 農業法人品質管理部長 / 食品製造商溯源負責人 |
| **日常工作** | 農地監測、產地證明管理、溯源文件管理 |
| **挑戰** | 大量田區影像和出貨文件的人工管理，以及產地造假風險的早期發現 |
| **期望成果** | 空拍影像的自動分析和溯源文件的數位化 |

---

## 逐步部署與驗證步驟

### Step 1: 確認前提條件

```bash
aws --version && sam --version && python3 --version
aws sts get-caller-identity
```

### Step 2: 複製儲存庫並切換目錄

```bash
git clone https://github.com/Yoshiki0705/FSx-for-ONTAP-S3AccessPoints-Serverless-Patterns.git fsxn-s3ap-serverless-patterns
cd fsxn-s3ap-serverless-patterns/solutions/industry/agri-food-traceability
```

### Step 3: 放置測試用範例資料

```
/aerial/
  field-A/2026-06-01/drone-001.tiff   # GeoTIFF（含 GPS 中繼資料）
  field-B/2026-06-01/drone-002.jpg    # JPEG with EXIF GPS
/traceability/
  harvest/lot-2026-001.pdf            # 收穫記錄
  shipping/manifest-2026-001.pdf      # 出貨清單
  inspection/cert-2026-001.pdf        # 檢驗證書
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
sam deploy \
  --stack-name fsxn-agri-demo \
  --parameter-overrides \
    S3AccessPointAlias=<your-s3ap-alias> \
    S3AccessPointName=<your-s3ap-name> \
    VpcId=<your-vpc-id> \
    PrivateSubnetIds=<subnet-1>,<subnet-2> \
    NotificationEmail=<your-email@example.com> \
  --capabilities CAPABILITY_IAM CAPABILITY_AUTO_EXPAND \
  --region ap-northeast-1
```

### Step 5: 執行工作流程並確認結果

```bash
STATE_MACHINE_ARN=$(aws cloudformation describe-stacks \
  --stack-name fsxn-agri-demo \
  --query "Stacks[0].Outputs[?OutputKey=='WorkflowStateMachineArn'].OutputValue" \
  --output text --region ap-northeast-1)

aws stepfunctions start-execution --state-machine-arn $STATE_MACHINE_ARN --region ap-northeast-1
```

---

## 驗證檢查清單

| 檢查項目 | 預期結果 |
|------------|--------------|
| 影像偵測 | 偵測到 GeoTIFF/JPEG 檔案 |
| 作物異常分析 | 信賴度 ≥ 0.70 的異常被分類 |
| 位置資訊未驗證 | 缺少 GPS 的影像變為 "location-unverified" |
| 溯源擷取 | 擷取批次 ID、日期、產地 |
| 低信賴度文件 | < 0.80 的文件變為 "review-required" |
| 報告產生 | 在 120 秒內完成 |

---

## 清理

```bash
aws cloudformation delete-stack --stack-name fsxn-agri-demo --region ap-northeast-1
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


![Step Functions Graph View (SUCCEEDED)](../../../../docs/screenshots/masked/uc21-demo/step-functions-graph-view.png)

## 截圖指南

### 事前準備

```bash
# 建立 Lambda 套件
cd solutions/industry/agri-food-traceability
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

---

## 相關文件

> 部署或執行遇到問題時，請參閱通用的[部署指南](../../../../docs/en/deployment-guide.md#troubleshooting)。
> 其中除了常見的部署錯誤，還依症狀整理了「執行成功但結果為空」一類的症狀。
