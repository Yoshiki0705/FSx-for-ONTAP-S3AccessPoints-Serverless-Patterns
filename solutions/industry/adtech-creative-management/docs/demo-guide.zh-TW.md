# 創意素材管理 — 素材編目與品牌合規檢查 Demo Guide

🌐 **Language / 言語**: [日本語](demo-guide.md) | [English](demo-guide.en.md) | [한국어](demo-guide.ko.md) | [简体中文](demo-guide.zh-CN.md) | 繁體中文 | [Français](demo-guide.fr.md) | [Deutsch](demo-guide.de.md) | [Español](demo-guide.es.md)

## Executive Summary

本示範展示廣告創意素材的自動編目和品牌合規檢查管線。透過 Rekognition 做視覺分析，透過 Bedrock 檢查是否符合品牌指南，實現廣告製作品質管理的自動化。

**示範的核心訊息**：AI 自動分析創意素材，驗證是否符合品牌指南，並自動產生素材目錄。

**預計時間**：3～5 分鐘

---

## Target Audience & Persona

| 項目 | 詳情 |
|------|------|
| **職位** | 創意營運經理 / 品牌經理 |
| **日常工作** | 素材管理、確認品牌指南合規、合規審查 |
| **挑戰** | 希望有效率地確認大量創意素材的品牌合規性，並及早發現問題內容 |
| **期望成果** | 減少素材目錄的製作工作量，並及早發現合規違規 |

### Persona: 佐藤先生/小姐（創意營運經理）

- 每天管理數百件創意素材（橫幅、影片、社群媒體影像）
- 「希望事先自動偵測違反品牌指南的素材，減輕審查負擔」
- 希望自動化素材的中繼資料附加和編目，提高搜尋性

---

## Demo Scenario: 創意素材的編目與合規檢查

### 工作流程整體圖

```
創意素材  →  自動偵測  →  視覺分析 / 品牌檢查  →  素材目錄
 (FSx for ONTAP)              S3 AP        Rekognition / Textract / Bedrock     S3 + SNS 警示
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
cd fsxn-s3ap-serverless-patterns/solutions/industry/adtech-creative-management
```

### Step 3: 放置測試用範例資料

在 FSx for ONTAP 磁碟區上依以下結構放置範例資料：

```
/creative-assets/
  campaigns/
    summer-2026/
      banner-001.jpeg       # Web 橫幅廣告
      banner-002.png        # 社群媒體用影像
      video-001.mp4         # 影片廣告（15 秒）
  brand/
    logo-usage-001.png      # 標誌使用範例
    product-shot-001.tiff   # 商品拍攝影像
```

**品牌指南 JSON（放置在 output 儲存貯體中）**：
```json
{
  "brand_name": "SampleBrand",
  "required_terms": ["SampleBrand", "官方"],
  "prohibited_terms": ["最低價", "No.1", "業界首創"],
  "required_disclaimers": ["※個人感受", "※效果因人而異"],
  "prohibited_moderation_categories": ["Explicit Nudity", "Violence", "Drugs"],
  "dimension_constraints": {
    "min_width": 300,
    "min_height": 250,
    "max_file_size_mb": 5000
  }
}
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
  --stack-name fsxn-adtech-demo \
  --parameter-overrides \
    S3AccessPointAlias=<your-s3ap-alias> \
    S3AccessPointName=<your-s3ap-name> \
    VpcId=<your-vpc-id> \
    PrivateSubnetIds=<subnet-1>,<subnet-2> \
    NotificationEmail=<your-email@example.com> \
    BrandGuidelinesS3Key=brand-guidelines.json \
    ModerationConfidenceThreshold=80 \
    MaxTagsPerAsset=50 \
  --capabilities CAPABILITY_IAM CAPABILITY_AUTO_EXPAND \
  --region ap-northeast-1
```

### Step 5: 確認部署

```bash
# 確認堆疊狀態
aws cloudformation describe-stacks \
  --stack-name fsxn-adtech-demo \
  --query "Stacks[0].StackStatus" \
  --region ap-northeast-1

# 確認 Lambda 函式清單
aws lambda list-functions \
  --query "Functions[?contains(FunctionName, 'adtech')].FunctionName" \
  --region ap-northeast-1
```

### Step 6: 手動執行工作流程

```bash
# 取得 Step Functions ARN
STATE_MACHINE_ARN=$(aws cloudformation describe-stacks \
  --stack-name fsxn-adtech-demo \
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
  --stack-name fsxn-adtech-demo \
  --query "Stacks[0].Outputs[?OutputKey=='OutputBucketName'].OutputValue" \
  --output text \
  --region ap-northeast-1)

# 用執行 ID 確認報告
EXECUTION_ID=$(echo $EXECUTION_ARN | rev | cut -d':' -f1 | rev)
aws s3 ls s3://${OUTPUT_BUCKET}/reports/${EXECUTION_ID}/ --region ap-northeast-1

# 確認素材目錄（JSON）
aws s3 cp \
  s3://${OUTPUT_BUCKET}/reports/${EXECUTION_ID}/asset-catalog.json \
  - --region ap-northeast-1 | python3 -m json.tool

# 確認被標記的素材（審核違規）
aws s3 cp \
  s3://${OUTPUT_BUCKET}/reports/${EXECUTION_ID}/flagged-assets.json \
  - --region ap-northeast-1 | python3 -m json.tool
```

### Step 9: 確認 CloudWatch 指標

```bash
# 確認處理統計指標
aws cloudwatch get-metric-statistics \
  --namespace FSxN-S3AP-Patterns \ # allow:naming
  --metric-name SuccessCount \
  --dimensions Name=UseCase,Value=adtech-creative-management \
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
| 媒體檔案偵測 | Step Functions 執行日誌 | Discovery 步驟回傳素材檔案數 |
| 標籤擷取 | 確認 `asset-catalog.json` | 每個素材最多帶有 50 個標籤 |
| 內容審核檢查 | 確認 `flagged-assets.json` | 問題內容帶標記列出 |
| 文字擷取 | 確認素材目錄 | 已擷取文字疊加內容 |
| 品牌合規檢查 | 確認目錄中的 compliance_status | compliant / non-compliant 判定正確 |
| SNS 警示 | 確認收到郵件 | 僅在存在審核違規時才會收到通知郵件 |

---

## 疑難排解

| 症狀 | 原因 | 解決方法 |
|------|------|--------|
| Discovery Lambda 逾時 | 從 VPC 內存取 S3 AP 失敗 | 確認 NetworkOrigin 設定。Internet Origin AP 需要在 VPC 外執行或經由 NAT Gateway |
| Rekognition 呼叫錯誤 | 區域不支援或未允許模型存取 | 確認該區域可使用 Rekognition |
| Textract 呼叫錯誤 | 跨區域設定不完整 | 確認 shared/cross_region_client.py 中的 us-east-1 設定 |
| Bedrock 呼叫失敗 | 未允許模型存取 | 在 Bedrock 主控台啟用模型存取 |
| S3 AP 回傳 `AccessDenied` | IAM 政策的 ARN 格式錯誤 | 確認使用了 `arn:aws:s3:{region}:{account}:accesspoint/{name}` 格式 |
| 找不到品牌指南 | S3 金鑰錯誤 | 確認 `BrandGuidelinesS3Key` 參數和 output 儲存貯體內的檔案路徑 |

> 部署或執行遇到問題時，請參閱通用的[部署指南](../../../../docs/en/deployment-guide.md#troubleshooting)。
> 其中除了常見的部署錯誤，還依症狀整理了「執行成功但結果為空」一類的症狀。

---

## Storyboard（5 個部分 / 3～5 分鐘）

### Section 1: Problem Statement（0:00–0:45）

**旁白要點**：
> 每天都會製作數百件創意素材。靠人工確認品牌指南合規既費工，又有漏掉問題內容的風險。

**Key Visual**: 創意素材清單、品牌指南 PDF

### Section 2: Data Discovery（0:45–1:30）

**旁白要點**：
> EventBridge Scheduler 每天 00:00 UTC 啟動工作流程。Discovery Lambda 透過 S3 AP 自動偵測創意素材，並篩選 5 GB 以下的媒體檔案。

**Key Visual**: Step Functions 圖、Discovery 步驟的執行日誌

### Section 3: Visual Analysis（1:30–2:30）

**旁白要點**：
> Visual Analyzer 用 Rekognition 分析每個素材，執行標籤擷取（最多 50 個標籤）、文字偵測和內容審核檢查。問題內容會被自動標記。

**Key Visual**: Rekognition 標籤結果、內容審核偵測結果

### Section 4: Brand Compliance（2:30–3:45）

**旁白要點**：
> Textract 擷取文字疊加內容。Bedrock 對照品牌術語指南，判定合規或不合規，並檢查是否存在禁用詞和必要的免責聲明。

**Key Visual**: 文字擷取結果、品牌合規檢查結果（compliant / non-compliant）

### Section 5: Asset Catalog（3:45–5:00）

**旁白要點**：
> Report Lambda 自動以 JSON + CSV 產生素材目錄。存在審核違規的素材會被標記為 "requires-review"，並透過 SNS 發出警示。審查人員只需確認問題素材。

**Key Visual**: 素材目錄 JSON、CSV 檔案、SNS 通知郵件

---

## 清理

```bash
# 刪除輸出儲存貯體中的資料
aws s3 rm s3://${OUTPUT_BUCKET} --recursive --region ap-northeast-1

# 刪除堆疊
aws cloudformation delete-stack \
  --stack-name fsxn-adtech-demo \
  --region ap-northeast-1

# 等待刪除完成
aws cloudformation wait stack-delete-complete \
  --stack-name fsxn-adtech-demo \
  --region ap-northeast-1

echo "清理完成"
```

---

## Technical Notes

| 元件 | 職責 |
|--------------|------|
| Step Functions | 工作流程編排（平行 Map State） |
| Lambda (Discovery) | 從 S3 AP 偵測媒體檔案 |
| Lambda (Visual Analyzer) | Rekognition 標籤 + 內容審核 + 文字偵測 |
| Lambda (Text Compliance) | Textract 文字擷取 + Bedrock 品牌檢查 |
| Lambda (Report) | 產生素材目錄 + SNS 警示 |

### 回退

| 情境 | 因應 |
|---------|------|
| Rekognition 呼叫失敗 | 以指數退避重試 3 次後記錄錯誤 |
| Textract 擷取失敗 | 以指數退避重試 3 次後記錄錯誤 |
| Bedrock 推論失敗 | 以指數退避重試 3 次後透過 SNS 通知 |
| 檔案損毀或格式不支援 | 記錄錯誤，並繼續處理其餘檔案 |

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


![Step Functions Graph View (SUCCEEDED)](../../../../docs/screenshots/masked/uc19-demo/step-functions-graph-view.png)

## 截圖指南

### 事前準備

```bash
# 建立 Lambda 套件
cd solutions/industry/adtech-creative-management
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

