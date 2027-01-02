# 政府与公文档案 — FOIA 应对与 PII 涂黑工作流 Demo Guide

🌐 **Language / 言語**: [日本語](demo-guide.md) | [English](demo-guide.en.md) | [한국어](demo-guide.ko.md) | 简体中文 | [繁體中文](demo-guide.zh-TW.md) | [Français](demo-guide.fr.md) | [Deutsch](demo-guide.de.md) | [Español](demo-guide.es.md)

## Executive Summary

随着地方政府和行政机关的公文档案管理数字化，在 FOIA（信息公开）请求的法定期限（20 个工作日）内完成 PII 检测和涂黑的负担成为难题。本演示用结合 Textract 的 OCR、Comprehend 的 PII 检测和 Bedrock 的文档分类的无服务器流水线，把原本人工需要数小时的涂黑处理自动化到数分钟。通过 FSx for ONTAP S3 AP 以 zero-copy 方式访问现有文件存储，并自动管理 NARA GRS 保存期限。

## Target Audience & Persona

| 项目 | 内容 |
|------|------|
| **用例 ID** | UC16 |
| **行业** | 政府与公文档案管理 |
| **主要角色** | 行政机关信息公开负责人 / 公文档案管理负责人 |
| **职责** | 应对 FOIA 请求，管理公文档案的分类、保存和涂黑 |
| **挑战** | PII 检测和涂黑靠人工，难以在法定期限内处理 |
| **期望成果** | 通过 AI 的自动 PII 检测和涂黑，把处理时间从数小时缩短到数分钟并遵守法定期限 |
| **技术水平** | 熟练操作文档管理系统，云技术为初级到中级 |

## Demo Scenario

```mermaid
graph LR
    A[公文档案 PDF/图像] --> B[FSx for ONTAP S3 AP]
    B --> C[Step Functions 工作流]
    C --> D[OCR<br/>Textract]
    D --> E[Classification<br/>Comprehend/Bedrock]
    E --> F[PII Detection<br/>Comprehend]
    F --> G[Redaction<br/>涂黑]
    G --> H[Index Generation<br/>OpenSearch]
    C --> I[FOIA Deadline<br/>DynamoDB + SNS]
    G --> J[S3 输出存储桶]
    I --> K[提醒通知]
```

**工作流概览**：

1. 把公文档案（PDF/图像）放到 FSx for ONTAP 卷上（通过 S3 AP 访问）
2. 用 Textract 提取 OCR 文本
3. 用 Comprehend / Bedrock 进行文档分类（判定机密级别）
4. 用 Comprehend 检测 PII（个人信息）实体
5. 自动涂黑检测到的 PII（仅保存哈希和偏移量）
6. 在 OpenSearch 中生成索引（可选）
7. FOIA 期限管理 + SNS 提醒通知

## 分步部署与验证步骤

### Step 1: 确认前提条件

请确认已具备以下环境：

- AWS 账户、ap-northeast-1 区域
- 已配置 FSx for ONTAP + S3 Access Point
- 部署 `government-archives/template-deploy.yaml`（用 `OpenSearchMode=none` 控制成本）
- 已安装 AWS CLI v2
- 适当的 IAM 权限（CloudFormation、Step Functions、S3、Lambda、Textract、Comprehend、Bedrock）

```bash
# 确认 AWS CLI
aws --version
aws sts get-caller-identity

# 确认 S3 Access Point 的连通性
aws s3 ls s3://<your-ap-ext-s3alias>/ --max-items 5
```

### Step 2: 克隆仓库并切换目录

```bash
git clone https://github.com/Yoshiki0705/FSx-for-ONTAP-S3AccessPoints-Serverless-Patterns.git fsxn-s3ap-serverless-patterns
cd fsxn-s3ap-serverless-patterns/solutions/industry/government-archives
```

### Step 3: 放置测试用示例数据

```bash
# 上传示例 PDF（含机密信息）
aws s3 cp sample-foia-request.pdf \
  s3://<s3-ap-arn>/archives/2026/05/req-001.pdf
```

### Step 4: SAM 构建与部署

```bash
# 前提：需要 AWS SAM CLI。sam build 会自动打包代码和共享层。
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

部署大约需要 5 分钟。请在 CloudFormation 控制台确认堆栈状态变为 `CREATE_COMPLETE`。

### Step 5: 手动运行工作流

```bash
# 运行 Step Functions
aws stepfunctions start-execution \
  --state-machine-arn <uc16-StateMachineArn> \
  --input '{"opensearch_enabled": "none"}'
```

测试 FOIA 期限跟踪：

```bash
# 登记 FOIA 请求
aws dynamodb put-item \
  --table-name <fsxn-uc16-demo>-foia-requests \
  --item '{
    "request_id": {"S": "REQ-001"},
    "status": {"S": "PENDING"},
    "deadline": {"S": "2026-05-25"},
    "requester": {"S": "jane@example.com"}
  }'

# 手动运行 FOIA Deadline Lambda
aws lambda invoke \
  --function-name <fsxn-uc16-demo>-foia-deadline \
  --payload '{}' \
  response.json && cat response.json
```

确认 SNS 通知邮件。

### Step 6: 确认输出结果

```bash
# OCR 文本结果
aws s3 ls s3://<output-bucket>/ocr-results/

# 文档分类结果
aws s3 ls s3://<output-bucket>/classifications/

# PII 检测结果
aws s3 ls s3://<output-bucket>/pii-entities/

# 涂黑后的文本
aws s3 ls s3://<output-bucket>/redacted/

# 涂黑元数据（sidecar）
aws s3 ls s3://<output-bucket>/redaction-metadata/
```

输出结构：
- `ocr-results/archives/2026/05/req-001.pdf.txt`（原始文本）
- `classifications/archives/2026/05/req-001.pdf.json`（分类结果）
- `pii-entities/archives/2026/05/req-001.pdf.json`（PII 检测）
- `redacted/archives/2026/05/req-001.pdf.txt`（涂黑版）
- `redaction-metadata/archives/2026/05/req-001.pdf.json`（sidecar）

## 验证检查清单

| # | 验证项目 | 预期结果 | 确认方法 |
|---|----------|----------|----------|
| 1 | 创建 CloudFormation 堆栈 | `CREATE_COMPLETE` | AWS 控制台 |
| 2 | 运行 Step Functions | `SUCCEEDED` | 运行历史 |
| 3 | OCR 文本提取 | `ocr-results/` 下有 .txt | S3 存储桶 |
| 4 | 文档分类 | `classifications/` 下有 JSON | S3 存储桶 |
| 5 | PII 检测 | `pii-entities/` 下有 JSON | S3 存储桶 |
| 6 | 涂黑处理 | `redacted/` 下有涂黑后的文本 | S3 存储桶 |
| 7 | FOIA 期限管理 | 在 DynamoDB 中登记记录 | DynamoDB 控制台 |
| 8 | 提醒通知 | 收到 SNS 邮件 | 确认邮件 |

## 常见问题与解答

**Q. 能对应日本的信息公开法（30 天）吗？**
A. 修改 `REMINDER_DAYS_BEFORE` 和写死的 20 个工作日即可对应（把美国联邦假日换成日本假日）。

**Q. 原文 PII 保存在哪里？**
A. 哪里都不保存。`pii-entities/*.json` 只有 SHA-256 哈希，`redaction-metadata/*.json` 也只有哈希和偏移量。要还原必须从原文重新运行。

**Q. 如何降低 OpenSearch Serverless 的成本？**
A. 最少 2 OCU，每月约 $350。生产以外建议停用。
A. 用 `OpenSearchMode=none` 跳过，或用 `OpenSearchMode=managed` + `t3.small.search × 1` 把成本控制在每月约 $25。

**Q. 启用 OpenSearch 的途径是什么？**
A. 用 `OpenSearchMode=serverless` 可进行正式搜索。满足 FedRAMP High 要求时建议迁移到 GovCloud。

**Q. 如何与 Bedrock 智能体联动？**
A. 下一步计划用 Bedrock 智能体生成交互式 FOIA 回答。

## 故障排查

| 症状 | 原因 | 解决方法 |
|------|------|--------|
| Textract 返回 `UnsupportedDocumentException` | 不支持的文件格式 | 仅支持 PDF、PNG、JPEG、TIFF。请确认文件格式 |
| Comprehend 返回 `TextSizeLimitExceededException` | 文本超过 100KB | 分割文本后处理，或使用 Comprehend 的批处理 API |
| S3 AP 返回 `AccessDenied` | IAM 策略的 ARN 格式不正确 | 使用 `arn:aws:s3:{region}:{account}:accesspoint/{name}/object/*` 格式 |
| FOIA Deadline Lambda 报错 | DynamoDB 表名不一致 | 使用堆栈输出中的准确表名 |
| OpenSearch 连接错误 | 以 `OpenSearchMode=none` 运行 | 与 OpenSearch 相关的步骤按设计会被跳过。请改为 `serverless` 后重新部署 |
| 收不到 SNS 通知 | 邮件订阅尚未确认 | 批准 SNS 订阅的确认邮件 |
| Textract Cross-Region 错误 | ap-northeast-1 中 Textract 没有的 API | Textract 的部分 API 会被路由到 us-east-1（符合设计） |

> 部署或运行遇到问题时，请参阅通用的[部署指南](../../../../docs/en/deployment-guide.md#troubleshooting)。
> 其中除了常见的部署错误，还按症状整理了“运行成功但结果为空”一类的症状。

---

## 输出位置：可通过 OutputDestination 选择 (Pattern B)

UC16 government-archives 自 2026-05-11 的更新起支持 `OutputDestination` 参数
（参见 `docs/output-destination-patterns.md`）。

**目标工作负载**：OCR 文本 / 文档分类 / PII 检测 / 涂黑 / OpenSearch 前置文档

**两种模式**：

### STANDARD_S3（默认，与以往相同）
创建新的 S3 存储桶（`${AWS::StackName}-output-${AWS::AccountId}`），
把 AI 产出物写入其中。只有 Discovery Lambda 的 manifest 会写入 S3 Access Point
（与以往相同）。

```bash
# 前提：需要 AWS SAM CLI。sam build 会自动打包代码和共享层。
sam build

sam deploy \
  --stack-name fsxn-government-archives-demo \
  --parameter-overrides \
    OutputDestination=STANDARD_S3 \
    ... （其他必需参数）
```

### FSXN_S3AP（"no data movement" 模式）
把 OCR 文本、分类结果、PII 检测结果、涂黑后的文档和涂黑元数据，通过 FSx for ONTAP S3 Access Point
写回与原始文档**同一个 FSx for ONTAP 卷**。
公文档案负责人可以在 SMB/NFS 的现有目录结构中直接查看 AI 产出物。
不会创建标准 S3 存储桶。

```bash
sam deploy \
  --stack-name fsxn-government-archives-demo \
  --parameter-overrides \
    OutputDestination=FSXN_S3AP \
    OutputS3APPrefix=ai-outputs/ \
    S3AccessPointName=eda-demo-s3ap \
    ... （其他必需参数）
```

**链式结构的回读**：

UC16 是后一级 Lambda 回读前一级产出物的链式结构（OCR → Classification →
EntityExtraction → Redaction → IndexGeneration），因此通过 `shared/output_writer.py` 的
`get_bytes/get_text/get_json` 从写入时相同的 destination 回读。
这样在 `OutputDestination=FSXN_S3AP` 时，
也能从 FSx for ONTAP S3 Access Point 回读，整条链都在一致的 destination 上运行。

**注意事项**：

- 强烈建议指定 `S3AccessPointName`（Alias 形式和 ARN 形式都要在 IAM 中允许）
- 对象大小上限为 50 GB（AWS 规格）。单次 PutObject 最大 5 GB，因此超过 5 GB 必须使用分段上传
- ComplianceCheck Lambda 只使用 DynamoDB，因此不受 `OutputDestination` 影响
- FoiaDeadlineReminder Lambda 只使用 DynamoDB + SNS，因此不受影响
- OpenSearch 索引由 `OpenSearchMode` 参数单独管理（与 `OutputDestination` 无关）
- 由 AWS 规格带来的限制，请参阅
  [项目 README](../README.zh-CN.md)
  和 [`docs/output-destination-patterns.md`](../../../../docs/output-destination-patterns.md)

---

## 清理

演示结束后，请按以下步骤删除资源：

```bash
# 删除 CloudFormation 堆栈
aws cloudformation delete-stack \
  --stack-name fsxn-uc16-demo \
  --region ap-northeast-1

# 等待删除完成
aws cloudformation wait stack-delete-complete \
  --stack-name fsxn-uc16-demo \
  --region ap-northeast-1

# 手动删除 S3 输出存储桶（存储桶不为空时）
aws s3 rb s3://fsxn-uc16-demo-output-<account-id> --force
```

> **注意**：VPC Lambda 的 ENI 释放可能需要 15-30 分钟（AWS 规格）。如果出现 `DELETE_FAILED`，请几分钟后重试。

---

## 已验证的 UI/UX 截图

与 Phase 7 UC15/16/17 及 UC6/11/14 的演示采用相同方针，以**最终用户在日常工作中实际
看到的 UI/UX 画面**为对象。面向技术人员的视图（Step Functions 图、CloudFormation
堆栈事件等）汇总在 `docs/verification-results-*.md` 中。

### 本用例的验证状态

- ✅ **E2E 验证**：SUCCEEDED（Phase 7 Extended Round，commit b77fc3b）
- 📸 **UI/UX 截图**：✅ 已完成（Phase 8 Theme D，commit d7ebabd）

### 现有截图（Phase 7 验证时）

![Step Functions Graph view（SUCCEEDED）](../../../../docs/screenshots/masked/uc16-demo/step-functions-graph-succeeded.png)

![S3 输出存储桶](../../../../docs/screenshots/masked/uc16-demo/s3-output-bucket.png)

![DynamoDB retention 表](../../../../docs/screenshots/masked/uc16-demo/dynamodb-retention-table.png)

### 重新验证时的 UI/UX 目标画面（推荐截图清单）

- S3 输出存储桶（ocr-results/、classified/、redacted/、compliance/）
- Textract OCR 结果的 JSON 预览（Cross-Region us-east-1）
- 涂黑（Redaction）后的文档预览
- DynamoDB retention 表（FOIA 期限管理）
- FOIA 提醒 SNS 邮件通知
- OpenSearch 索引（IndexGeneration 结果，OpenSearchMode 启用时）
- FSx for ONTAP 卷上的 AI 产出物（FSXN_S3AP 模式时）

### 截图指南

1. **事前准备**：
   - 用 `bash scripts/verify_phase7_prerequisites.sh` 确认前提（是否有共用 VPC/S3 AP）
   - 用 `UC=government-archives bash scripts/package_generic_uc.sh` 打包 Lambda
   - 用 `bash scripts/deploy_generic_ucs.sh UC16` 部署

2. **放置示例数据**：
   - 通过 S3 AP Alias 在 `archives/` 前缀下上传示例 PDF/图像
   - 启动 Step Functions `fsxn-government-archives-demo-workflow`（输入 `{}`）

3. **截图**（关闭 CloudShell 和终端，浏览器右上角的用户名涂黑）：
   - S3 输出存储桶 `fsxn-government-archives-demo-output-<account>` 总览
   - OCR / Classification / Redaction 各阶段输出 JSON 的预览
   - DynamoDB retention 表的项目列表
   - SNS FOIA 提醒邮件

4. **打码处理**：
   - 用 `python3 scripts/mask_uc_demos.py government-archives-demo` 自动打码
   - 按 `docs/screenshots/MASK_GUIDE.md` 视需要追加打码

5. **清理**：
   - 用 `bash scripts/cleanup_generic_ucs.sh UC16` 删除
   - VPC Lambda ENI 释放需要 15-30 分钟（AWS 规格）
