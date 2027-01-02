# 智慧城市 — 地理空間資料分析管線 Demo Guide

🌐 **Language / 言語**: [日本語](demo-guide.md) | [English](demo-guide.en.md) | [한국어](demo-guide.ko.md) | [简体中文](demo-guide.zh-CN.md) | 繁體中文 | [Français](demo-guide.fr.md) | [Deutsch](demo-guide.de.md) | [Español](demo-guide.es.md)

## Executive Summary

地方政府在都市計畫、災害因應和基礎設施維護中越來越多地使用 GIS 資料，但分析以 ArcGIS / QGIS 等專業軟體為中心，難以自動化。本示範用 FSx for ONTAP S3 AP + 無伺服器，自動化 CRS 正規化、土地利用分類、災害風險評估，以及用 Bedrock 產生都市計畫報告。分析人員可以直接使用檔案伺服器上的 GIS 資料，並藉助 AI 實現進階地理空間分析。

## Target Audience & Persona

| 項目 | 內容 |
|------|------|
| **使用案例 ID** | UC17 |
| **產業** | 智慧城市 / 地方政府 |
| **主要角色** | 地方政府都市計畫負責人 / 智慧城市推動室 |
| **職責** | 制定都市計畫、評估災害風險、規劃基礎設施更新 |
| **挑戰** | GIS 分析專業性強，編製都市計畫報告耗時 |
| **期望成果** | 透過 AI 的自動風險評估和 Bedrock 報告產生，快速推動資料驅動的都市計畫 |
| **技術水準** | 具備 GIS 工具（QGIS 等）的基本操作能力，雲端為初級水準 |

## Demo Scenario

```mermaid
graph LR
    A[空拍照片/GIS 資料] --> B[FSx for ONTAP S3 AP]
    B --> C[Step Functions 工作流程]
    C --> D[Preprocessing<br/>CRS 正規化]
    D --> E[Land Use<br/>土地利用分類]
    E --> F[Infrastructure<br/>基礎設施評估]
    F --> G[Risk Map<br/>災害風險計算]
    G --> H[Report Generation<br/>Bedrock]
    H --> I[S3 輸出儲存貯體]
    E --> J[DynamoDB<br/>landuse-history]
    G --> K[SNS 通知]
```

**工作流程概覽**：

1. 把空拍照片（GeoTIFF）放到 FSx for ONTAP 磁碟區上（透過 S3 AP 存取）
2. 透過 CRS（座標參考系統）正規化統一混雜的資料來源
3. 土地利用分類（住宅、商業、農地、森林等）
4. 基礎設施狀態評估
5. 計算洪水、地震、土石流的災害風險評分
6. 用 Bedrock（Nova Lite）自動產生都市計畫報告（Markdown）
7. 把土地利用歷程依時間序列儲存到 DynamoDB

## 逐步部署與驗證步驟

### Step 1: 確認前提條件

請確認已具備以下環境：

- AWS 帳戶、ap-northeast-1 區域
- 已設定 FSx for ONTAP + S3 Access Point
- 啟用 Bedrock Nova Lite v1:0 模型（在 Bedrock 主控台啟用模型存取）
- 已安裝 AWS CLI v2
- 適當的 IAM 權限（CloudFormation、Step Functions、S3、Lambda、Bedrock）

```bash
# 確認 AWS CLI
aws --version
aws sts get-caller-identity

# 確認 Bedrock 模型存取
aws bedrock list-foundation-models \
  --query "modelSummaries[?modelId=='amazon.nova-lite-v1:0'].modelId" \
  --output text

# 確認 S3 Access Point 的連通性
aws s3 ls s3://<your-ap-ext-s3alias>/ --max-items 5
```

### Step 2: 複製儲存庫並切換目錄

```bash
git clone https://github.com/Yoshiki0705/FSx-for-ONTAP-S3AccessPoints-Serverless-Patterns.git fsxn-s3ap-serverless-patterns
cd fsxn-s3ap-serverless-patterns/solutions/industry/smart-city-geospatial
```

### Step 3: 放置測試用範例資料

```bash
# 上傳範例空拍照片（仙台市的一角）
aws s3 cp sendai_district.tif \
  s3://<s3-ap-arn>/gis/2026/05/sendai.tif
```

### Step 4: SAM 建置與部署

```bash
# 前提：需要 AWS SAM CLI。sam build 會自動封裝程式碼和共用層。
sam build

sam deploy \
  --stack-name fsxn-uc17-demo \
  --parameter-overrides \
    S3AccessPointAlias=<your-ap-ext-s3alias> \
    VpcId=<vpc-id> \
    PrivateSubnetIds=<subnet-ids> \
    NotificationEmail=ops@example.com \
    BedrockModelId=amazon.nova-lite-v1:0 \
  --capabilities CAPABILITY_NAMED_IAM \
  --resolve-s3
```

部署大約需要 5 分鐘。請在 CloudFormation 主控台確認堆疊狀態變為 `CREATE_COMPLETE`。

### Step 5: 手動執行工作流程

```bash
# 執行 Step Functions
aws stepfunctions start-execution \
  --state-machine-arn <uc17-StateMachineArn> \
  --input '{}'
```

- 在 AWS 主控台確認 Step Functions 圖（Preprocessing → LandUse → Infrastructure → RiskMap → ReportGeneration）
- 確認到 SUCCEEDED 的執行時間（通常 3-5 分鐘，包含 Bedrock 報告產生）

### Step 6: 確認輸出結果

```bash
# CRS 正規化中繼資料
aws s3 ls s3://<output-bucket>/preprocessed/

# 土地利用分類結果
aws s3 ls s3://<output-bucket>/landuse/

# 災害風險圖
aws s3 ls s3://<output-bucket>/risk-maps/

# Bedrock 產生的報告
aws s3 ls s3://<output-bucket>/reports/
```

輸出結構：
- `preprocessed/gis/2026/05/sendai.tif.metadata.json`（CRS 資訊）
- `landuse/gis/2026/05/sendai.tif.json`（土地利用分布）
- `risk-maps/gis/2026/05/sendai.tif.json`（災害風險評分）
- `reports/2026/05/10/gis/2026/05/sendai.tif.md`（Bedrock 產生的報告）

補充確認：
- 在 DynamoDB `landuse-history` 資料表中確認時間序列變化
- 顯示 Bedrock 產生報告的 Markdown
- 視覺化洪水、地震、土石流的風險評分（CRITICAL/HIGH/MEDIUM/LOW）

## 驗證檢查清單

| # | 驗證項目 | 預期結果 | 確認方法 |
|---|----------|----------|----------|
| 1 | 建立 CloudFormation 堆疊 | `CREATE_COMPLETE` | AWS 主控台 |
| 2 | 執行 Step Functions | `SUCCEEDED` | 執行歷程 |
| 3 | CRS 正規化 | `preprocessed/` 下有 metadata.json | S3 儲存貯體 |
| 4 | 土地利用分類 | `landuse/` 下有 JSON | S3 儲存貯體 |
| 5 | 產生風險圖 | `risk-maps/` 下有 JSON（含評分） | S3 儲存貯體 |
| 6 | Bedrock 報告 | `reports/` 下有 .md 檔案 | S3 儲存貯體 |
| 7 | 土地利用歷程 | DynamoDB 中新增記錄 | DynamoDB 主控台 |
| 8 | 風險警示通知 | 收到 SNS 郵件（CRITICAL/HIGH 時） | 確認郵件 |

## 常見問題與解答

**Q. CRS 轉換會真正執行嗎？**
A. 只有部署了 rasterio / pyproj Layer 時才會執行。透過 `PYPROJ_AVAILABLE` 檢查進行回退。

**Q. 選擇 Bedrock 模型的標準是什麼？**
A. Nova Lite 在成本和精準度之間比較均衡。需要長文時建議使用 Claude Sonnet。
A. Nova Lite 產生日文報告的成本效率高。Claude 3 Haiku 是精準度優先時的替代方案。

**Q. 如何與 Amazon Location Service 連動？**
A. 計畫將來與 Location Service 的 Geofence / Tracker 整合，進行即時位置資訊分析。

**Q. 能處理點雲資料（LAS）嗎？**
A. 正式運作時部署 LAS Layer 即可。目前原型只支援 GeoTIFF。

**Q. 風險評分的計算公式是什麼？**
A. 由洪水（河川距離、海拔）、地震（活動斷層距離、地盤類型）和土石流（坡度、降雨量）組成的綜合評分。

## 疑難排解

| 症狀 | 原因 | 解決方法 |
|------|------|--------|
| Bedrock 回傳 `AccessDeniedException` | 未啟用模型存取 | 在 Bedrock 主控台啟用 `amazon.nova-lite-v1:0` 的模型存取 |
| CRS 正規化被略過 | 未部署 rasterio / pyproj Lambda Layer | 以 `PYPROJ_AVAILABLE=false` 的回退模式執行（CRS 保持原樣） |
| S3 AP 回傳 `AccessDenied` | IAM 政策的 ARN 格式不正確 | 使用 `arn:aws:s3:{region}:{account}:accesspoint/{name}/object/*` 格式 |
| Bedrock 報告為空 | 輸入權杖不足 | 確認 landuse / risk-maps 的輸出已正常產生 |
| DynamoDB 中沒有歷程記錄 | LandUse Lambda 發生錯誤 | 在 CloudWatch Logs 中確認 Lambda 執行日誌 |
| Step Functions 逾時 | Bedrock 回應慢 | 把 Lambda 逾時設定為 300 秒以上 |
| 部署時出現 `ROLLBACK_COMPLETE` | Bedrock 模型 ID 指定錯誤 | 正確指定 `BedrockModelId=amazon.nova-lite-v1:0` |

> 部署或執行遇到問題時，請參閱通用的[部署指南](../../../../docs/en/deployment-guide.md#troubleshooting)。
> 其中除了常見的部署錯誤，還依症狀整理了「執行成功但結果為空」一類的症狀。

---

## 輸出位置：可透過 OutputDestination 選擇 (Pattern B)

UC17 smart-city-geospatial 自 2026-05-11 的更新起支援 `OutputDestination` 參數
（參見 `docs/output-destination-patterns.md`）。

**目標工作負載**：CRS 正規化中繼資料 / 土地利用分類 / 基礎設施評估 / 風險圖 / Bedrock 產生的報告

**兩種模式**：

### STANDARD_S3（預設，與以往相同）
建立新的 S3 儲存貯體（`${AWS::StackName}-output-${AWS::AccountId}`），
把 AI 產出物寫入其中。只有 Discovery Lambda 的 manifest 會寫入 S3 Access Point
（與以往相同）。

```bash
sam deploy \
  --stack-name fsxn-smart-city-demo \
  --parameter-overrides \
    OutputDestination=STANDARD_S3 \
    ... （其他必要參數）
```

### FSXN_S3AP（"no data movement" 模式）
把 CRS 正規化中繼資料、土地利用分類結果、基礎設施評估、風險圖以及 Bedrock 產生的
都市計畫報告（Markdown），透過 FSx for ONTAP S3 Access Point 寫回與原始 GIS 資料
**同一個 FSx for ONTAP 磁碟區**。
都市計畫負責人可以在 SMB/NFS 的現有目錄結構中直接檢視 AI 產出物。
不會建立標準 S3 儲存貯體。

```bash
sam deploy \
  --stack-name fsxn-smart-city-demo \
  --parameter-overrides \
    OutputDestination=FSXN_S3AP \
    OutputS3APPrefix=ai-outputs/ \
    S3AccessPointName=eda-demo-s3ap \
    ... （其他必要參數）
```

**注意事項**：

- 強烈建議指定 `S3AccessPointName`（Alias 形式和 ARN 形式都要在 IAM 中允許）
- 物件大小上限為 50 GB（AWS 規格）。單次 PutObject 最大 5 GB，因此超過 5 GB 必須使用分段上傳
- ChangeDetection Lambda 只使用 DynamoDB，因此不受 `OutputDestination` 影響
- Bedrock 報告以 Markdown（`text/markdown; charset=utf-8`）寫出，因此可在 SMB/NFS
  用戶端的文字編輯器中直接檢視
- 由 AWS 規格帶來的限制，請參閱
  [專案 README](../README.zh-TW.md)
  和 [`docs/output-destination-patterns.md`](../../../../docs/output-destination-patterns.md)

---

## 清理

示範結束後，請依以下步驟刪除資源：

```bash
# 刪除 CloudFormation 堆疊
aws cloudformation delete-stack \
  --stack-name fsxn-uc17-demo \
  --region ap-northeast-1

# 等待刪除完成
aws cloudformation wait stack-delete-complete \
  --stack-name fsxn-uc17-demo \
  --region ap-northeast-1

# 手動刪除 S3 輸出儲存貯體（儲存貯體不為空時）
aws s3 rb s3://fsxn-uc17-demo-output-<account-id> --force
```

> **注意**：VPC Lambda 的 ENI 釋放可能需要 15-30 分鐘（AWS 規格）。如果出現 `DELETE_FAILED`，請幾分鐘後重試。

---

## 已驗證的 UI/UX 截圖

與 Phase 7 UC15/16/17 及 UC6/11/14 的示範採用相同方針，以**終端使用者在日常工作中實際
看到的 UI/UX 畫面**為對象。面向技術人員的檢視（Step Functions 圖、CloudFormation
堆疊事件等）彙整在 `docs/verification-results-*.md` 中。

### 本使用案例的驗證狀態

- ✅ **E2E 驗證**：SUCCEEDED（Phase 7 Extended Round，commit b77fc3b）
- 📸 **UI/UX 截圖**：✅ 已完成（Phase 8 Theme D，commit d7ebabd）

### 現有截圖（Phase 7 驗證時）

![Step Functions Graph view（SUCCEEDED）](../../../../docs/screenshots/masked/uc17-demo/step-functions-graph-succeeded.png)

![S3 輸出儲存貯體](../../../../docs/screenshots/masked/uc17-demo/s3-output-bucket.png)

![DynamoDB landuse_history 資料表](../../../../docs/screenshots/masked/uc17-demo/dynamodb-landuse-history-table.png)

### 重新驗證時的 UI/UX 目標畫面（建議截圖清單）

- S3 輸出儲存貯體（tiles/、land-use/、change-detection/、risk-maps/、reports/）
- Bedrock 產生的都市計畫報告（Markdown 預覽）
- DynamoDB landuse_history 資料表（土地利用分類歷程）
- 風險圖 JSON 預覽（CRITICAL/HIGH/MEDIUM/LOW 分類）
- FSx for ONTAP 磁碟區上的 AI 產出物（FSXN_S3AP 模式時 — 可透過 SMB/NFS 檢視的 Markdown 報告）

### 截圖指南

1. **事前準備**：
   - 用 `bash scripts/verify_phase7_prerequisites.sh` 確認前提（是否有共用 VPC/S3 AP）
   - 用 `UC=smart-city-geospatial bash scripts/package_generic_uc.sh` 封裝 Lambda
   - 用 `bash scripts/deploy_generic_ucs.sh UC17` 部署

2. **放置範例資料**：
   - 透過 S3 AP Alias 在 `gis/` 前綴下上傳範例 GeoTIFF
   - 啟動 Step Functions `fsxn-smart-city-geospatial-demo-workflow`（輸入 `{}`）

3. **截圖**（關閉 CloudShell 和終端機，瀏覽器右上角的使用者名稱塗黑）：
   - S3 輸出儲存貯體 `fsxn-smart-city-geospatial-demo-output-<account>` 總覽
   - 在瀏覽器中預覽 Bedrock 報告的 Markdown
   - DynamoDB landuse_history 資料表的項目清單
   - 確認風險圖 JSON 的結構

4. **遮蔽處理**：
   - 用 `python3 scripts/mask_uc_demos.py smart-city-geospatial-demo` 自動遮蔽
   - 依 `docs/screenshots/MASK_GUIDE.md` 視需要追加遮蔽

5. **清理**：
   - 用 `bash scripts/cleanup_generic_ucs.sh UC17` 刪除
   - VPC Lambda ENI 釋放需要 15-30 分鐘（AWS 規格）
