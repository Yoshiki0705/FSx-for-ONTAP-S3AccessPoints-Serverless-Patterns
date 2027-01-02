# 政府與公文檔案 — FOIA 因應與 PII 遮蔽工作流程 Demo Guide

🌐 **Language / 言語**: [日本語](demo-guide.md) | [English](demo-guide.en.md) | [한국어](demo-guide.ko.md) | [简体中文](demo-guide.zh-CN.md) | 繁體中文 | [Français](demo-guide.fr.md) | [Deutsch](demo-guide.de.md) | [Español](demo-guide.es.md)

## Executive Summary

隨著地方政府和行政機關的公文檔案管理數位化，在 FOIA（資訊公開）請求的法定期限（20 個工作日）內完成 PII 偵測和遮蔽的負擔成為難題。本示範用結合 Textract 的 OCR、Comprehend 的 PII 偵測和 Bedrock 的文件分類的無伺服器管線，把原本人工需要數小時的遮蔽處理自動化到數分鐘。透過 FSx for ONTAP S3 AP 以 zero-copy 方式存取現有檔案儲存，並自動管理 NARA GRS 保存期限。

## Target Audience & Persona

| 項目 | 內容 |
|------|------|
| **使用案例 ID** | UC16 |
| **產業** | 政府與公文檔案管理 |
| **主要角色** | 行政機關資訊公開負責人 / 公文檔案管理負責人 |
| **職責** | 因應 FOIA 請求，管理公文檔案的分類、保存和遮蔽 |
| **挑戰** | PII 偵測和遮蔽靠人工，難以在法定期限內處理 |
| **期望成果** | 透過 AI 的自動 PII 偵測和遮蔽，把處理時間從數小時縮短到數分鐘並遵守法定期限 |
| **技術水準** | 熟練操作文件管理系統，雲端技術為初級到中級 |

## Demo Scenario

```mermaid
graph LR
    A[公文檔案 PDF/影像] --> B[FSx for ONTAP S3 AP]
    B --> C[Step Functions 工作流程]
    C --> D[OCR<br/>Textract]
    D --> E[Classification<br/>Comprehend/Bedrock]
    E --> F[PII Detection<br/>Comprehend]
    F --> G[Redaction<br/>遮蔽]
    G --> H[Index Generation<br/>OpenSearch]
    C --> I[FOIA Deadline<br/>DynamoDB + SNS]
    G --> J[S3 輸出儲存貯體]
    I --> K[提醒通知]
```

**工作流程概覽**：

1. 把公文檔案（PDF/影像）放到 FSx for ONTAP 磁碟區上（透過 S3 AP 存取）
2. 用 Textract 擷取 OCR 文字
3. 用 Comprehend / Bedrock 進行文件分類（判定機密等級）
4. 用 Comprehend 偵測 PII（個人資料）實體
5. 自動遮蔽偵測到的 PII（僅儲存雜湊和位移量）
6. 在 OpenSearch 中產生索引（選用）
7. FOIA 期限管理 + SNS 提醒通知

## 逐步部署與驗證步驟

### Step 1: 確認前提條件

請確認已具備以下環境：

- AWS 帳戶、ap-northeast-1 區域
- 已設定 FSx for ONTAP + S3 Access Point
- 部署 `government-archives/template-deploy.yaml`（用 `OpenSearchMode=none` 控制成本）
- 已安裝 AWS CLI v2
- 適當的 IAM 權限（CloudFormation、Step Functions、S3、Lambda、Textract、Comprehend、Bedrock）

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
cd fsxn-s3ap-serverless-patterns/solutions/industry/government-archives
```

### Step 3: 放置測試用範例資料

```bash
# 上傳範例 PDF（含機密資訊）
aws s3 cp sample-foia-request.pdf \
  s3://<s3-ap-arn>/archives/2026/05/req-001.pdf
```

### Step 4: SAM 建置與部署

```bash
# 前提：需要 AWS SAM CLI。sam build 會自動封裝程式碼和共用層。
sam build

sam deploy \
  --stack-name fsxn-uc16-demo \
  --parameter-overrides \
    S3AccessPointAlias=<your-ap-ext-s3alias> \
    VpcId=<vpc-id> \
    PrivateSubnetIds=<subnet-ids> \
    NotificationEmail=ops@example.com \
    OpenSearchMode=none \
  --capabilities CAPABILITY_NAMED_IAM \
  --resolve-s3 \
  --region ap-northeast-1
```

部署大約需要 5 分鐘。請在 CloudFormation 主控台確認堆疊狀態變為 `CREATE_COMPLETE`。

### Step 5: 手動執行工作流程

```bash
# 執行 Step Functions
aws stepfunctions start-execution \
  --state-machine-arn <uc16-StateMachineArn> \
  --input '{"opensearch_enabled": "none"}'
```

測試 FOIA 期限追蹤：

```bash
# 登錄 FOIA 請求
aws dynamodb put-item \
  --table-name <fsxn-uc16-demo>-foia-requests \
  --item '{
    "request_id": {"S": "REQ-001"},
    "status": {"S": "PENDING"},
    "deadline": {"S": "2026-05-25"},
    "requester": {"S": "jane@example.com"}
  }'

# 手動執行 FOIA Deadline Lambda
aws lambda invoke \
  --function-name <fsxn-uc16-demo>-foia-deadline \
  --payload '{}' \
  response.json && cat response.json
```

確認 SNS 通知郵件。

### Step 6: 確認輸出結果

```bash
# OCR 文字結果
aws s3 ls s3://<output-bucket>/ocr-results/

# 文件分類結果
aws s3 ls s3://<output-bucket>/classifications/

# PII 偵測結果
aws s3 ls s3://<output-bucket>/pii-entities/

# 遮蔽後的文字
aws s3 ls s3://<output-bucket>/redacted/

# 遮蔽中繼資料（sidecar）
aws s3 ls s3://<output-bucket>/redaction-metadata/
```

輸出結構：
- `ocr-results/archives/2026/05/req-001.pdf.txt`（原始文字）
- `classifications/archives/2026/05/req-001.pdf.json`（分類結果）
- `pii-entities/archives/2026/05/req-001.pdf.json`（PII 偵測）
- `redacted/archives/2026/05/req-001.pdf.txt`（遮蔽版）
- `redaction-metadata/archives/2026/05/req-001.pdf.json`（sidecar）

## 驗證檢查清單

| # | 驗證項目 | 預期結果 | 確認方法 |
|---|----------|----------|----------|
| 1 | 建立 CloudFormation 堆疊 | `CREATE_COMPLETE` | AWS 主控台 |
| 2 | 執行 Step Functions | `SUCCEEDED` | 執行歷程 |
| 3 | OCR 文字擷取 | `ocr-results/` 下有 .txt | S3 儲存貯體 |
| 4 | 文件分類 | `classifications/` 下有 JSON | S3 儲存貯體 |
| 5 | PII 偵測 | `pii-entities/` 下有 JSON | S3 儲存貯體 |
| 6 | 遮蔽處理 | `redacted/` 下有遮蔽後的文字 | S3 儲存貯體 |
| 7 | FOIA 期限管理 | 在 DynamoDB 中登錄記錄 | DynamoDB 主控台 |
| 8 | 提醒通知 | 收到 SNS 郵件 | 確認郵件 |

## 常見問題與解答

**Q. 能因應日本的資訊公開法（30 天）嗎？**
A. 修改 `REMINDER_DAYS_BEFORE` 和寫死的 20 個工作日即可因應（把美國聯邦假日換成日本假日）。

**Q. 原文 PII 儲存在哪裡？**
A. 哪裡都不儲存。`pii-entities/*.json` 只有 SHA-256 雜湊，`redaction-metadata/*.json` 也只有雜湊和位移量。要還原必須從原文重新執行。

**Q. 如何降低 OpenSearch Serverless 的成本？**
A. 最少 2 OCU，每月約 $350。正式環境以外建議停用。
A. 用 `OpenSearchMode=none` 略過，或用 `OpenSearchMode=managed` + `t3.small.search × 1` 把成本控制在每月約 $25。

**Q. 啟用 OpenSearch 的途徑是什麼？**
A. 用 `OpenSearchMode=serverless` 可進行正式搜尋。滿足 FedRAMP High 要求時建議遷移到 GovCloud。

**Q. 如何與 Bedrock 代理程式連動？**
A. 下一步計畫用 Bedrock 代理程式產生互動式 FOIA 回答。

## 疑難排解

| 症狀 | 原因 | 解決方法 |
|------|------|--------|
| Textract 回傳 `UnsupportedDocumentException` | 不支援的檔案格式 | 僅支援 PDF、PNG、JPEG、TIFF。請確認檔案格式 |
| Comprehend 回傳 `TextSizeLimitExceededException` | 文字超過 100KB | 分割文字後處理，或使用 Comprehend 的批次 API |
| S3 AP 回傳 `AccessDenied` | IAM 政策的 ARN 格式不正確 | 使用 `arn:aws:s3:{region}:{account}:accesspoint/{name}/object/*` 格式 |
| FOIA Deadline Lambda 發生錯誤 | DynamoDB 資料表名稱不一致 | 使用堆疊輸出中的正確資料表名稱 |
| OpenSearch 連線錯誤 | 以 `OpenSearchMode=none` 執行 | 與 OpenSearch 相關的步驟依設計會被略過。請改為 `serverless` 後重新部署 |
| 收不到 SNS 通知 | 郵件訂閱尚未確認 | 核准 SNS 訂閱的確認郵件 |
| Textract Cross-Region 錯誤 | ap-northeast-1 中 Textract 沒有的 API | Textract 的部分 API 會被路由到 us-east-1（符合設計） |

> 部署或執行遇到問題時，請參閱通用的[部署指南](../../../../docs/en/deployment-guide.md#troubleshooting)。
> 其中除了常見的部署錯誤，還依症狀整理了「執行成功但結果為空」一類的症狀。

---

## 輸出位置：可透過 OutputDestination 選擇 (Pattern B)

UC16 government-archives 自 2026-05-11 的更新起支援 `OutputDestination` 參數
（參見 `docs/output-destination-patterns.md`）。

**目標工作負載**：OCR 文字 / 文件分類 / PII 偵測 / 遮蔽 / OpenSearch 前置文件

**兩種模式**：

### STANDARD_S3（預設，與以往相同）
建立新的 S3 儲存貯體（`${AWS::StackName}-output-${AWS::AccountId}`），
把 AI 產出物寫入其中。只有 Discovery Lambda 的 manifest 會寫入 S3 Access Point
（與以往相同）。

```bash
# 前提：需要 AWS SAM CLI。sam build 會自動封裝程式碼和共用層。
sam build

sam deploy \
  --stack-name fsxn-government-archives-demo \
  --parameter-overrides \
    OutputDestination=STANDARD_S3 \
    ... （其他必要參數）
```

### FSXN_S3AP（"no data movement" 模式）
把 OCR 文字、分類結果、PII 偵測結果、遮蔽後的文件和遮蔽中繼資料，透過 FSx for ONTAP S3 Access Point
寫回與原始文件**同一個 FSx for ONTAP 磁碟區**。
公文檔案負責人可以在 SMB/NFS 的現有目錄結構中直接檢視 AI 產出物。
不會建立標準 S3 儲存貯體。

```bash
sam deploy \
  --stack-name fsxn-government-archives-demo \
  --parameter-overrides \
    OutputDestination=FSXN_S3AP \
    OutputS3APPrefix=ai-outputs/ \
    S3AccessPointName=eda-demo-s3ap \
    ... （其他必要參數）
```

**鏈式結構的回讀**：

UC16 是後一級 Lambda 回讀前一級產出物的鏈式結構（OCR → Classification →
EntityExtraction → Redaction → IndexGeneration），因此透過 `shared/output_writer.py` 的
`get_bytes/get_text/get_json` 從寫入時相同的 destination 回讀。
這樣在 `OutputDestination=FSXN_S3AP` 時，
也能從 FSx for ONTAP S3 Access Point 回讀，整條鏈都在一致的 destination 上運作。

**注意事項**：

- 強烈建議指定 `S3AccessPointName`（Alias 形式和 ARN 形式都要在 IAM 中允許）
- 物件大小上限為 50 GB（AWS 規格）。單次 PutObject 最大 5 GB，因此超過 5 GB 必須使用分段上傳
- ComplianceCheck Lambda 只使用 DynamoDB，因此不受 `OutputDestination` 影響
- FoiaDeadlineReminder Lambda 只使用 DynamoDB + SNS，因此不受影響
- OpenSearch 索引由 `OpenSearchMode` 參數單獨管理（與 `OutputDestination` 無關）
- 由 AWS 規格帶來的限制，請參閱
  [專案 README](../README.zh-TW.md)
  和 [`docs/output-destination-patterns.md`](../../../../docs/output-destination-patterns.md)

---

## 清理

示範結束後，請依以下步驟刪除資源：

```bash
# 刪除 CloudFormation 堆疊
aws cloudformation delete-stack \
  --stack-name fsxn-uc16-demo \
  --region ap-northeast-1

# 等待刪除完成
aws cloudformation wait stack-delete-complete \
  --stack-name fsxn-uc16-demo \
  --region ap-northeast-1

# 手動刪除 S3 輸出儲存貯體（儲存貯體不為空時）
aws s3 rb s3://fsxn-uc16-demo-output-<account-id> --force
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

![Step Functions Graph view（SUCCEEDED）](../../../../docs/screenshots/masked/uc16-demo/step-functions-graph-succeeded.png)

![S3 輸出儲存貯體](../../../../docs/screenshots/masked/uc16-demo/s3-output-bucket.png)

![DynamoDB retention 資料表](../../../../docs/screenshots/masked/uc16-demo/dynamodb-retention-table.png)

### 重新驗證時的 UI/UX 目標畫面（建議截圖清單）

- S3 輸出儲存貯體（ocr-results/、classified/、redacted/、compliance/）
- Textract OCR 結果的 JSON 預覽（Cross-Region us-east-1）
- 遮蔽（Redaction）後的文件預覽
- DynamoDB retention 資料表（FOIA 期限管理）
- FOIA 提醒 SNS 郵件通知
- OpenSearch 索引（IndexGeneration 結果，OpenSearchMode 啟用時）
- FSx for ONTAP 磁碟區上的 AI 產出物（FSXN_S3AP 模式時）

### 截圖指南

1. **事前準備**：
   - 用 `bash scripts/verify_phase7_prerequisites.sh` 確認前提（是否有共用 VPC/S3 AP）
   - 用 `UC=government-archives bash scripts/package_generic_uc.sh` 封裝 Lambda
   - 用 `bash scripts/deploy_generic_ucs.sh UC16` 部署

2. **放置範例資料**：
   - 透過 S3 AP Alias 在 `archives/` 前綴下上傳範例 PDF/影像
   - 啟動 Step Functions `fsxn-government-archives-demo-workflow`（輸入 `{}`）

3. **截圖**（關閉 CloudShell 和終端機，瀏覽器右上角的使用者名稱塗黑）：
   - S3 輸出儲存貯體 `fsxn-government-archives-demo-output-<account>` 總覽
   - OCR / Classification / Redaction 各階段輸出 JSON 的預覽
   - DynamoDB retention 資料表的項目清單
   - SNS FOIA 提醒郵件

4. **遮蔽處理**：
   - 用 `python3 scripts/mask_uc_demos.py government-archives-demo` 自動遮蔽
   - 依 `docs/screenshots/MASK_GUIDE.md` 視需要追加遮蔽

5. **清理**：
   - 用 `bash scripts/cleanup_generic_ucs.sh UC16` 刪除
   - VPC Lambda ENI 釋放需要 15-30 分鐘（AWS 規格）
