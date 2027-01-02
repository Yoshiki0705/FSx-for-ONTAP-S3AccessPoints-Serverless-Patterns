# 國防與航太 — 衛星影像分析管線 Demo Guide

🌐 **Language / 言語**: [日本語](demo-guide.md) | [English](demo-guide.en.md) | [한국어](demo-guide.ko.md) | [简体中文](demo-guide.zh-CN.md) | 繁體中文 | [Français](demo-guide.fr.md) | [Deutsch](demo-guide.de.md) | [Español](demo-guide.es.md)

## Executive Summary

衛星影像資料（Sentinel、Landsat、商用 SAR）不斷增加，傳統 NAS 以複製為基礎的工作流程在時間和成本上成為難題。本示範展示以 FSx for ONTAP S3 Access Point 為基礎的 zero-copy 架構，以及用 Step Functions 自動化衛星影像切塊、物件偵測、變化偵測和 Geo enrichment 的管線。透過與 NTFS ACL 連動，在維持安全性的同時實現無伺服器處理。

## Target Audience & Persona

| 項目 | 內容 |
|------|------|
| **使用案例 ID** | UC15 |
| **產業** | 國防與航太 |
| **主要角色** | 國防部影像情報分析官 / 太空情勢監視負責人 |
| **職責** | 取得和分析衛星影像，編製變化偵測報告 |
| **挑戰** | 大量衛星影像靠人工處理，時效性和涵蓋面都有侷限 |
| **期望成果** | 透過 AI/ML 的自動物件偵測和變化偵測，把分析週期從數小時縮短到數分鐘 |
| **技術水準** | 熟練使用 GIS 工具，雲端基礎設施為基礎水準 |

## Demo Scenario

```mermaid
graph LR
    A[取得衛星影像] --> B[FSx for ONTAP S3 AP]
    B --> C[Step Functions 工作流程]
    C --> D[Discovery]
    D --> E[Tiling]
    E --> F[Object Detection<br/>Rekognition/SageMaker]
    F --> G[Change Detection]
    G --> H[Geo Enrichment]
    H --> I[Alert Generation]
    I --> J[SNS 通知]
    F --> K[S3 輸出儲存貯體]
    G --> L[DynamoDB 變化歷程]
```

**工作流程概覽**：

1. 把衛星影像（GeoTIFF）放到 FSx for ONTAP 磁碟區上（可透過 S3 AP 存取）
2. Step Functions 自動探索並切塊影像
3. 依影像大小，用 Rekognition（< 5MB）或 SageMaker（≥ 5MB）偵測物件
4. 用以 geohash 為基礎的變化偵測與過去的影像比較
5. 產生帶座標資訊的 enriched 偵測結果
6. 偵測到異常時透過 SNS 發送警示通知

## 逐步部署與驗證步驟

### Step 1: 確認前提條件

請確認已具備以下環境：

- AWS 帳戶、ap-northeast-1 區域
- 已設定 FSx for ONTAP + S3 Access Point
- 已部署 `defense-satellite/template-deploy.yaml`（`EnableSageMaker=false`）
- 已安裝 AWS CLI v2
- 適當的 IAM 權限（CloudFormation、Step Functions、S3、Lambda、Rekognition）

```bash
# 確認 AWS CLI
aws --version
aws sts get-caller-identity

# 確認 S3 Access Point 的連通性
aws s3 ls s3://<your-ap-ext-s3alias>/ --max-items 5
```

### Step 2: 複製儲存庫並切換目錄

```bash
git clone https://github.com/Yoshiki0705/FSx-for-ONTAP-S3AccessPoints-Serverless-Patterns.git fsxn-s3ap-serverless-patterns
cd fsxn-s3ap-serverless-patterns/solutions/industry/defense-satellite
```

### Step 3: 放置測試用範例資料

```bash
# 透過 S3 Access Point 上傳範例 GeoTIFF
aws s3 cp sample-satellite.tif \
  s3://<s3-ap-arn>/satellite/2026/05/tokyo_bay.tif
```

### Step 4: SAM 建置與部署

```bash
# 前提：需要 AWS SAM CLI。sam build 會自動封裝程式碼和共用層。
sam build

sam deploy \
  --stack-name fsxn-uc15-demo \
  --parameter-overrides \
    S3AccessPointAlias=<your-ap-ext-s3alias> \
    VpcId=<vpc-id> \
    PrivateSubnetIds=<subnet-ids> \
    NotificationEmail=ops@example.com \
  --capabilities CAPABILITY_NAMED_IAM \
  --resolve-s3 \
  --region ap-northeast-1
```

部署大約需要 5 分鐘。請在 CloudFormation 主控台確認堆疊狀態變為 `CREATE_COMPLETE`。

### Step 5: 手動執行工作流程

```bash
# 執行 Step Functions
aws stepfunctions start-execution \
  --state-machine-arn <uc15-StateMachineArn> \
  --input '{}'
```

- 在 AWS 主控台確認 Step Functions 圖（Discovery → Map → Tiling → ObjectDetection → ChangeDetection → GeoEnrichment → AlertGeneration）
- 確認到 SUCCEEDED 的執行時間（通常 2-3 分鐘）

### Step 6: 確認輸出結果

確認 S3 輸出儲存貯體的階層：

```bash
# 切塊結果
aws s3 ls s3://<output-bucket>/tiles/

# 物件偵測結果
aws s3 ls s3://<output-bucket>/detections/

# Geo enriched 結果
aws s3 ls s3://<output-bucket>/enriched/
```

輸出結構：
- `tiles/YYYY/MM/DD/<basename>/metadata.json`
- `detections/<tile_key>_detections.json`
- `enriched/YYYY/MM/DD/<tile_id>.json`

補充確認：
- 在 CloudWatch Logs 中確認 EMF 指標
- 在 DynamoDB `change-history` 資料表中確認變化偵測歷程
- 確認收到 SNS 通知郵件

## 驗證檢查清單

| # | 驗證項目 | 預期結果 | 確認方法 |
|---|----------|----------|----------|
| 1 | 建立 CloudFormation 堆疊 | `CREATE_COMPLETE` | AWS 主控台 |
| 2 | 執行 Step Functions | `SUCCEEDED` | 執行歷程 |
| 3 | 切塊輸出 | `tiles/` 下有 metadata.json | S3 儲存貯體 |
| 4 | 物件偵測輸出 | `detections/` 下有 JSON | S3 儲存貯體 |
| 5 | Geo enrichment 輸出 | `enriched/` 下有 JSON | S3 儲存貯體 |
| 6 | 變化偵測歷程 | DynamoDB 中新增記錄 | DynamoDB 主控台 |
| 7 | 警示通知 | 收到 SNS 郵件 | 確認郵件 |
| 8 | EMF 指標 | CloudWatch 中有自訂指標 | CloudWatch 主控台 |

## 常見問題與解答

**Q. SAR 資料（Sentinel-1 的 HDF5）如何處理？**
A. 在 Discovery Lambda 中歸類為 `image_type=sar`，Tiling 可用 HDF5 剖析器實作（rasterio 或 h5py）。Object Detection 需要專用的 SAR 分析模型（SageMaker）。

**Q. 影像大小閾值（5MB）的依據是什麼？**
A. 這是 Rekognition DetectLabels API 的 Bytes 參數上限。透過 S3 可到 15MB。原型採用了 Bytes 路徑。

**Q. 變化偵測的精準度如何？**
A. 目前的實作是以 bbox 面積為基礎的簡易比較。正式運作時建議使用 SageMaker 的語意分割。

**Q. 可以遷移到 GovCloud 嗎？**
A. 同一範本把 `ap-northeast-1` 改為 `us-gov-west-1` 即可。支援 DoD CC SRG、CSfC、FedRAMP。

**Q. 成本最佳化的重點是什麼？**
A. SageMaker Endpoint 只在實際運作時啟用（`EnableSageMaker=true`）。開發和示範時只用 Rekognition 就足夠。

## 疑難排解

| 症狀 | 原因 | 解決方法 |
|------|------|--------|
| Step Functions 為 `FAILED` | Lambda 逾時 | 增加 Lambda 記憶體和逾時值。VPC Lambda 可能在等待建立 ENI |
| S3 AP 回傳 `AccessDenied` | IAM 政策的 Resource ARN 格式不正確 | 使用 `arn:aws:s3:{region}:{account}:accesspoint/{name}/object/*` 格式 |
| Rekognition 回傳 `ImageTooLargeException` | 影像超過 5MB | 用 `EnableSageMaker=true` 重新部署，或透過 S3 使用 DetectLabels |
| DynamoDB 中沒有變化偵測記錄 | 首次執行沒有可比較的對象 | 第二次執行時變化偵測才會生效（首次建立基準線） |
| 收不到 SNS 通知 | 郵件訂閱尚未確認 | 核准 SNS 訂閱的確認郵件 |
| 部署時出現 `ROLLBACK_COMPLETE` | 參數不足或權限不足 | 在 CloudFormation 事件中確認錯誤詳情 |

> 部署或執行遇到問題時，請參閱通用的[部署指南](../../../../docs/en/deployment-guide.md#troubleshooting)。
> 其中除了常見的部署錯誤，還依症狀整理了「執行成功但結果為空」一類的症狀。

---

## 輸出位置：可透過 OutputDestination 選擇 (Pattern B)

UC15 defense-satellite 自 2026-05-11 的更新起支援 `OutputDestination` 參數
（參見 `docs/output-destination-patterns.md`）。

**目標工作負載**：衛星影像切塊 / 物件偵測 / Geo enrichment

**兩種模式**：

### STANDARD_S3（預設，與以往相同）
建立新的 S3 儲存貯體（`${AWS::StackName}-output-${AWS::AccountId}`），
把 AI 產出物寫入其中。只有 Discovery Lambda 的 manifest 會寫入 S3 Access Point
（與以往相同）。

```bash
# 前提：需要 AWS SAM CLI。sam build 會自動封裝程式碼和共用層。
sam build

sam deploy \
  --stack-name fsxn-defense-satellite-demo \
  --parameter-overrides \
    OutputDestination=STANDARD_S3 \
    ... （其他必要參數）
```

### FSXN_S3AP（"no data movement" 模式）
把切塊 metadata、物件偵測 JSON 和 Geo enrichment 後的偵測結果，透過 FSx for ONTAP S3 Access Point
寫回與原始衛星影像**同一個 FSx for ONTAP 磁碟區**。
分析人員可以在 SMB/NFS 的現有目錄結構中直接檢視 AI 產出物。
不會建立標準 S3 儲存貯體。

```bash
sam deploy \
  --stack-name fsxn-defense-satellite-demo \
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
- AlertGeneration Lambda 只使用 SNS，因此不受 `OutputDestination` 影響
- 由 AWS 規格帶來的限制，請參閱
  [專案 README](../README.zh-TW.md)
  和 [`docs/output-destination-patterns.md`](../../../../docs/output-destination-patterns.md)

---

## 清理

示範結束後，請依以下步驟刪除資源：

```bash
# 刪除 CloudFormation 堆疊
aws cloudformation delete-stack \
  --stack-name fsxn-uc15-demo \
  --region ap-northeast-1

# 等待刪除完成
aws cloudformation wait stack-delete-complete \
  --stack-name fsxn-uc15-demo \
  --region ap-northeast-1

# 手動刪除 S3 輸出儲存貯體（儲存貯體不為空時）
aws s3 rb s3://fsxn-uc15-demo-output-<account-id> --force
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

![Step Functions Graph view（SUCCEEDED）](../../../../docs/screenshots/masked/uc15-demo/step-functions-graph-succeeded.png)

![S3 輸出儲存貯體](../../../../docs/screenshots/masked/uc15-demo/s3-output-bucket.png)

![S3 Enriched 輸出](../../../../docs/screenshots/masked/uc15-demo/s3-enriched-output.png)

![DynamoDB 變更歷程資料表](../../../../docs/screenshots/masked/uc15-demo/dynamodb-change-history-table.png)

![SNS 通知主題](../../../../docs/screenshots/masked/uc15-demo/sns-notification-topics.png)

### 重新驗證時的 UI/UX 目標畫面（建議截圖清單）

- S3 輸出儲存貯體（detections/、geo-enriched/、alerts/）
- Rekognition 衛星影像物件偵測結果的 JSON 預覽
- GeoEnrichment 帶座標的偵測結果
- SNS 警示通知郵件
- FSx for ONTAP 磁碟區上的 AI 產出物（FSXN_S3AP 模式時）

### 截圖指南

1. **事前準備**：
   - 用 `bash scripts/verify_phase7_prerequisites.sh` 確認前提（是否有共用 VPC/S3 AP）
   - 用 `UC=defense-satellite bash scripts/package_generic_uc.sh` 封裝 Lambda
   - 用 `bash scripts/deploy_generic_ucs.sh UC15` 部署

2. **放置範例資料**：
   - 透過 S3 AP Alias 在 `satellite-imagery/` 前綴下上傳範例 GeoTIFF
   - 啟動 Step Functions `fsxn-defense-satellite-demo-workflow`（輸入 `{}`）

3. **截圖**（關閉 CloudShell 和終端機，瀏覽器右上角的使用者名稱塗黑）：
   - S3 輸出儲存貯體 `fsxn-defense-satellite-demo-output-<account>` 總覽
   - AI/ML 輸出 JSON 的預覽（detections、geo-enriched）
   - SNS 郵件通知（來自 AlertGeneration 的通知）

4. **遮蔽處理**：
   - 用 `python3 scripts/mask_uc_demos.py defense-satellite-demo` 自動遮蔽
   - 依 `docs/screenshots/MASK_GUIDE.md` 視需要追加遮蔽

5. **清理**：
   - 用 `bash scripts/cleanup_generic_ucs.sh UC15` 刪除
   - VPC Lambda ENI 釋放需要 15-30 分鐘（AWS 規格）
