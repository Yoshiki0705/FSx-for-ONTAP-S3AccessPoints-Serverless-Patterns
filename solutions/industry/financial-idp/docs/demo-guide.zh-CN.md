# 合同和发票自动处理 — Demo Guide

🌐 **Language / 言語**: [日本語](demo-guide.md) | [English](demo-guide.en.md) | [한국어](demo-guide.ko.md) | 简体中文 | [繁體中文](demo-guide.zh-TW.md) | [Français](demo-guide.fr.md) | [Deutsch](demo-guide.de.md) | [Español](demo-guide.es.md)

> 注意：此翻译由 Amazon Bedrock Claude 生成。欢迎对翻译质量提出改进建议。

## Executive Summary

本演示展示了合同和发票的自动处理流水线。通过结合 OCR 文本提取和实体提取，从非结构化文档自动生成结构化数据。

**演示核心信息**：将纸质合同和发票自动数字化，即时提取并结构化金额、日期、交易方等重要信息。

**预计时间**：3～5 分钟

---

## Target Audience & Persona

| 项目 | 详细信息 |
|------|------|
| **职位** | 财务部门经理 / 合同管理负责人 |
| **日常业务** | 发票处理、合同管理、付款审批 |
| **课题** | 大量纸质文档的手动录入耗时 |
| **期待成果** | 文档处理自动化和减少录入错误 |

### Persona: 山田（财务部门负责人）

- 每月处理 200+ 张发票
- 手动录入导致的错误和延迟是主要问题
- "希望发票到达后自动提取金额和付款期限"

---

## Demo Scenario: 发票批量处理

### 工作流程全貌

```
文档扫描       OCR 处理        实体           结构化数据
(PDF/图像)   →   文本提取  →   提取·分类   →    输出 (JSON)
                                   (AI 分析)
```

---

## Storyboard（5 个部分 / 3～5 分钟）

### Section 1: Problem Statement（0:00–0:45）

**解说要点**:
> 每月收到 200 多张发票。手动录入金额、日期、交易方既耗时又容易出错。

**Key Visual**: 大量 PDF 发票文件列表

### Section 2: Document Upload（0:45–1:30）

**解说要点**:
> 只需将扫描文档放置到文件服务器，自动处理流水线即可启动。

**Key Visual**: 文件上传 → 工作流自动启动

### Section 3: OCR & Extraction（1:30–2:30）

**解说要点**:
> 通过 OCR 提取文本，AI 判定文档类型。自动分类发票、合同、收据，并从各文档中提取重要字段。

**Key Visual**: OCR 处理进度、文档分类结果

### Section 4: Structured Output（2:30–3:45）

**解说要点**:
> 将提取结果输出为结构化数据。金额、付款期限、交易方名称、发票编号等以 JSON 格式可用。

**Key Visual**: 提取结果表格（发票编号、金额、期限、交易方）

### Section 5: Validation & Report（3:45–5:00）

**解说要点**:
> AI 评估提取结果的可信度，标记低可信度项目。通过处理摘要报告掌握整体处理状况。

**Key Visual**: 带可信度评分的结果、处理摘要报告

---

## Screen Capture Plan

| # | 画面 | 部分 |
|---|------|-----------|
| 1 | 发票 PDF 文件列表 | Section 1 |
| 2 | 工作流自动启动 | Section 2 |
| 3 | OCR 处理·文档分类结果 | Section 3 |
| 4 | 结构化数据输出（JSON/表格） | Section 4 |
| 5 | 处理摘要报告 | Section 5 |

---

## Narration Outline

| 部分 | 时间 | 关键信息 |
|-----------|------|--------------|
| Problem | 0:00–0:45 | "每月手动处理 200 张发票已达极限" |
| Upload | 0:45–1:30 | "仅需放置文件即可开始自动处理" |
| OCR | 1:30–2:30 | "OCR + AI 实现文档分类和字段提取" |
| Output | 2:30–3:45 | "作为结构化数据即时可用" |
| Report | 3:45–5:00 | "通过可信度评估明确需要人工确认的部分" |

---

## Sample Data Requirements

| # | 数据 | 用途 |
|---|--------|------|
| 1 | 发票 PDF（10 份） | 主要处理对象 |
| 2 | 合同 PDF（3 份） | 文档分类演示 |
| 3 | 收据图像（3 份） | 图像 OCR 演示 |
| 4 | 低质量扫描（2 份） | 可信度评估演示 |

---

## Timeline

### 1 周内可完成

| 任务 | 所需时间 |
|--------|---------|
| 准备样本文档 | 3 小时 |
| 确认流水线执行 | 2 小时 |
| 获取屏幕截图 | 2 小时 |
| 创建解说稿 | 2 小时 |
| 视频编辑 | 4 小时 |

### Future Enhancements

- 与会计系统自动集成
- 集成审批工作流
- 多语言文档支持（英语·中文）

---

## Technical Notes

| 组件 | 作用 |
|--------------|------|
| Step Functions | 工作流编排 |
| Lambda (OCR Processor) | 通过 Textract 提取文档文本 |
| Lambda (Entity Extractor) | 通过 Bedrock 提取实体 |
| Lambda (Classifier) | 文档类型分类 |
| Amazon Athena | 提取数据的汇总分析 |

### 回退方案

| 场景 | 对应 |
|---------|------|
| OCR 精度下降 | 使用预处理文本 |
| Bedrock 延迟 | 显示预生成结果 |

---

*本文档是技术演示视频的制作指南。*

---

## 关于输出目标：FSx for ONTAP S3 Access Point (Pattern A)

UC2 financial-idp 归类为 **Pattern A: Native S3AP Output**
（参见 `docs/output-destination-patterns.md`）。

**设计**：发票 OCR 结果、结构化元数据、BedRock 摘要全部通过 FSx for ONTAP S3 Access Point
写回到与原始发票 PDF **相同的 FSx for ONTAP 卷**。不创建标准 S3 存储桶
（"no data movement" 模式）。

**CloudFormation 参数**:
- `S3AccessPointAlias`: 用于读取输入数据的 S3 AP Alias
- `S3AccessPointOutputAlias`: 用于写入输出的 S3 AP Alias（可与输入相同）

**部署示例**:
```bash
# 前提: AWS SAM CLI が必要です。sam build がコードと共有レイヤーを自動でパッケージングします。
sam build

sam deploy \
  --stack-name fsxn-financial-idp-demo \
  --parameter-overrides \
    S3AccessPointAlias=eda-demo-s3ap-XYZ-ext-s3alias \
    S3AccessPointOutputAlias=eda-demo-s3ap-XYZ-ext-s3alias \
    ... (其他必需参数)
```

**SMB/NFS 用户视角**:
```
/vol/invoices/
  ├── 2026/05/invoice_001.pdf          # 原始发票
  └── summaries/2026/05/                # AI 生成摘要（同一卷内）
      └── invoice_001.json
```

关于 AWS 规范限制，请参考
[项目 README 的 "AWS 仕様上の制約と回避策" 部分](../README.md#aws-仕様上の制約と回避策)
以及 [`docs/output-destination-patterns.md`](../../../../docs/output-destination-patterns.md)。

---

## 已验证的 UI/UX 截图

与 Phase 7 UC15/16/17 和 UC6/11/14 演示相同方针，以**最终用户在日常业务中实际
看到的 UI/UX 画面**为对象。面向技术人员的视图（Step Functions 图、CloudFormation
堆栈事件等）汇总在 `docs/verification-results-*.md` 中。

### 本用例的验证状态

- ⚠️ **E2E 验证**: 仅部分功能（生产环境建议追加验证）
- 📸 **UI/UX 拍摄**: ✅ SFN Graph 完成（Phase 8 Theme D, commit 081cc66）

### 2026-05-10 重新部署验证时拍摄（以 UI/UX 为中心）

#### UC2 Step Functions Graph view（SUCCEEDED）

![UC2 Step Functions Graph view（SUCCEEDED）](../../../../docs/screenshots/masked/uc2-demo/uc2-stepfunctions-graph.png)

Step Functions Graph view 通过颜色可视化各 Lambda / Parallel / Map 状态的执行状况，
是最终用户最重要的画面。

### 现有截图（来自 Phase 1-6 的相关部分）

![UC2 Step Functions Graph view（SUCCEEDED）](../../../../docs/screenshots/masked/uc2-demo/step-functions-graph-succeeded.png)

### 重新验证时的 UI/UX 目标画面（推荐拍摄列表）

- S3 输出存储桶（textract-results/、comprehend-entities/、reports/）
- Textract OCR 结果 JSON（从合同·发票中提取的字段）
- Comprehend 实体检测结果（组织名、日期、金额）
- Bedrock 生成的摘要报告

### 拍摄指南

1. **事前准备**:
   - 通过 `bash scripts/verify_phase7_prerequisites.sh` 确认前提（共享 VPC/S3 AP 存在）
   - 通过 `UC=financial-idp bash scripts/package_generic_uc.sh` 打包 Lambda
   - 通过 `bash scripts/deploy_generic_ucs.sh UC2` 部署

2. **放置样本数据**:
   - 通过 S3 AP Alias 将样本文件上传到 `invoices/` 前缀
   - 启动 Step Functions `fsxn-financial-idp-demo-workflow`（输入 `{}`）

3. **拍摄**（关闭 CloudShell·终端，浏览器右上角用户名涂黑）:
   - S3 输出存储桶 `fsxn-financial-idp-demo-output-<account>` 的概览
   - AI/ML 输出 JSON 的预览（参考 `build/preview_*.html` 格式）
   - SNS 邮件通知（如适用）

4. **掩码处理**:
   - 通过 `python3 scripts/mask_uc_demos.py financial-idp-demo` 自动掩码
   - 根据 `docs/screenshots/MASK_GUIDE.md` 追加掩码（如需要）

5. **清理**:
   - 通过 `bash scripts/cleanup_generic_ucs.sh UC2` 删除
   - VPC Lambda ENI 释放需 15-30 分钟（AWS 规范）

---

## FlexClone 场景：用于季度审计的时间点 FlexClone

### 概述

以季度合规事件为触发条件，用 FlexClone 创建金融文档卷的
时间点副本。为审计团队提供只读的
SMB/NTFS 共享，并通过数据血缘记录确保防篡改的留痕。

**FlexClone 的价值**：
- 立即创建满足监管要求的时间点副本
- 通过 NTFS ACL 为审计团队提供只读访问控制
- 通过 input_checksum 检测数据篡改（tamper evidence）
- 对生产卷零影响（无 I/O 争用）

### 架构

```
Compliance Event (Quarterly)
    │
    └── Step Functions Pipeline
            ├── Lambda: Create Snapshot (audit_Q2_2026)
            ├── Lambda: Create FlexClone (Read-Only Junction)
            ├── Lambda: Create CIFS Share (NTFS ACL)
            ├── Lambda: Record Lineage (input_checksum + timestamp)
            └── SNS: Notify Audit Team
```

### 前提条件

```bash
# 设置环境变量
export STACK_NAME="fsxn-flexclone-pipeline"
export ONTAP_MGMT_IP="10.0.1.100"
export ONTAP_SECRET="fsxn/ontap-credentials"
export SVM_UUID="xxxxxxxx-xxxx-xxxx-xxxx-xxxxxxxxxxxx"
export SVM_NAME="svm-finance"
export FINANCIAL_VOLUME_UUID="xxxxxxxx-xxxx-xxxx-xxxx-xxxxxxxxxxxx"
export S3AP_ALIAS="fsxn-finance-s3ap-xxx-ext-s3alias"
export S3AP_NAME="fsxn-finance-s3ap"
export SNS_TOPIC_ARN="arn:aws:sns:ap-northeast-1:123456789012:audit-notifications"
export VPC_ID="vpc-xxx"
export SUBNET_IDS="subnet-aaa,subnet-bbb"
export SG_ID="sg-xxx"
export QUARTER="Q2_2026"
```

### Step 1: 部署流水线

```bash
sam deploy \
  --stack-name "${STACK_NAME}" \
  --parameter-overrides \
    S3AccessPointAlias="${S3AP_ALIAS}" \
    S3AccessPointName="${S3AP_NAME}" \
    VpcId="${VPC_ID}" \
  --capabilities CAPABILITY_NAMED_IAM \
  --resolve-s3
```

### Step 2: 创建季度审计用的 FlexClone

```bash
# 运行审计流水线
aws stepfunctions start-execution \
  --state-machine-arn "arn:aws:states:ap-northeast-1:123456789012:stateMachine:fsxn-s3ap-flexclone-pipeline" \
  --input '{
    "volume_uuid": "'"${FINANCIAL_VOLUME_UUID}"'",
    "snapshot_name": "audit_'"${QUARTER}"'_'"$(date +%Y%m%d_%H%M%S)"'",
    "clone_name": "audit_'"${QUARTER}"'",
    "junction_path": "/audit/'"${QUARTER}"'",
    "security_style": "ntfs",
    "s3ap_alias": "'"${S3AP_ALIAS}"'",
    "file_prefix": "audit/'"${QUARTER}"'/",
    "output_prefix": "audit/'"${QUARTER}"'/_lineage/",
    "operation": "list_and_metadata",
    "process_files": true,
    "create_cifs_share": true,
    "svm_name": "'"${SVM_NAME}"'",
    "share_name": "audit_'"${QUARTER}"'",
    "share_comment": "'"${QUARTER}"' Quarterly Audit - Read Only"
  }'
```

### Step 3: 审计团队的 SMB 访问

```powershell
# 从 Windows 客户端挂载 SMB（审计团队）
net use A: \\svm-finance.corp.local\audit_Q2_2026 /user:CORP\audit_team /persistent:yes

# 确认只读访问
dir A:\
# → contracts\  invoices\  statements\  ...

# 篡改检测：拒绝对文件的写入
echo test > A:\test.txt
# → Access is denied.
```

### Step 4: 确认血缘记录

```bash
# 通过 S3 AP 确认血缘元数据
aws s3 cp "s3://${S3AP_ALIAS}/audit/${QUARTER}/_lineage/manifest.json" - | python3 -m json.tool

# 预期输出：文件列表 + 校验和 + 时间戳
```

### 预期输出

```json
{
  "snapshot_result": {
    "snapshot_name": "audit_Q2_2026_20260630_235959",
    "snapshot_uuid": "abc12345-...",
    "status": "created"
  },
  "clone_result": {
    "clone_name": "audit_Q2_2026",
    "clone_uuid": "def67890-...",
    "junction_path": "/audit/Q2_2026",
    "status": "created"
  },
  "process_result": {
    "file_count": 3847,
    "processed": 3847,
    "output_key": "audit/Q2_2026/_lineage/manifest.json"
  },
  "cifs_result": {
    "share_name": "audit_Q2_2026",
    "status": "created"
  }
}
```

### 清理

```bash
# 审计期结束后的清理
# ※ 请先确认监管要求的保留期限，再进行删除

# 删除 CIFS 共享
# curl -X DELETE "https://${ONTAP_MGMT_IP}/api/protocols/cifs/shares/${SVM_UUID}/audit_${QUARTER}"

# 删除 FlexClone
# curl -X DELETE "https://${ONTAP_MGMT_IP}/api/storage/volumes/<clone_uuid>"

# 删除堆栈
aws cloudformation delete-stack --stack-name "${STACK_NAME}"
aws cloudformation wait stack-delete-complete --stack-name "${STACK_NAME}"
```

### 参考

- [FlexClone Serverless Patterns 指南](../../../../docs/guides/flexclone-serverless-patterns-en.md)
- [AWS Blog: Accelerate development refresh cycles with FSx for ONTAP cloning](https://aws.amazon.com/blogs/storage/accelerate-development-refresh-cycles-and-optimize-cost-with-amazon-fsx-for-netapp-ontap-cloning/)

---

## 相关文档

> 部署或运行出现问题时，请参阅通用[部署指南](../../../../docs/en/deployment-guide.md#troubleshooting)。
> 其中按症状归纳了常见部署错误，以及“执行成功但结果为空”的情况。
