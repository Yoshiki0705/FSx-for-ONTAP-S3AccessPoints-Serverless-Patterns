# DICOM 匿名化工作流程 — Demo Guide

🌐 **Language / 言語**: [日本語](demo-guide.md) | [English](demo-guide.en.md) | [한국어](demo-guide.ko.md) | 简体中文 | [繁體中文](demo-guide.zh-TW.md) | [Français](demo-guide.fr.md) | [Deutsch](demo-guide.de.md) | [Español](demo-guide.es.md)

> 注意：此翻译由 Amazon Bedrock Claude 生成。欢迎对翻译质量提出改进建议。

## Executive Summary

本演示展示了医疗影像（DICOM）的匿名化工作流程。演示了为研究数据共享自动删除患者个人信息并验证匿名化质量的过程。

**演示核心信息**：从 DICOM 文件中自动删除患者识别信息，安全生成可用于研究的匿名化数据集。

**预计时间**：3～5 分钟

---

## Target Audience & Persona

| 项目 | 详细 |
|------|------|
| **职位** | 医疗信息管理员 / 临床研究数据管理员 |
| **日常业务** | 医疗影像管理、研究数据提供、隐私保护 |
| **课题** | 大量 DICOM 文件的手动匿名化耗时且存在错误风险 |
| **期望成果** | 安全可靠的匿名化和审计追踪自动化 |

### Persona：高桥（临床研究数据管理员）

- 多中心合作研究需要匿名化 10,000+ DICOM 文件
- 要求确实删除患者姓名、ID、出生日期等
- "希望在保证零匿名化遗漏的同时，维持影像质量"

---

## Demo Scenario：研究数据共享的 DICOM 匿名化

### 工作流程全貌

```
DICOM 文件     标签解析        匿名化处理        质量验证
(含患者信息) →  元数据     →   个人信息删除  →   匿名化确认
                提取            哈希化          报告生成
```

---

## Storyboard（5 个部分 / 3～5 分钟）

### Section 1: Problem Statement（0:00–0:45）

**解说要点**:
> 为多中心合作研究需要匿名化 10,000 个 DICOM 文件。手动处理存在错误风险，不允许个人信息泄露。

**Key Visual**：DICOM 文件列表、患者信息标签高亮显示

### Section 2: Workflow Trigger（0:45–1:30）

**解说要点**:
> 指定匿名化对象数据集，启动匿名化工作流程。设置匿名化规则（删除、哈希化、泛化）。

**Key Visual**：工作流程启动、匿名化规则设置画面

### Section 3: De-identification（1:30–2:30）

**解说要点**:
> 自动处理每个 DICOM 文件的个人信息标签。患者姓名→哈希、出生日期→年龄范围、机构名称→匿名代码。保留影像像素数据。

**Key Visual**：匿名化处理进度、标签转换的 before/after

### Section 4: Quality Verification（2:30–3:45）

**解说要点**:
> 自动验证匿名化后的文件。扫描所有标签检查是否有残留的个人信息。同时确认影像的完整性。

**Key Visual**：验证结果 — 匿名化成功率、残留风险标签列表

### Section 5: Audit Report（3:45–5:00）

**解说要点**:
> 自动生成匿名化处理的审计报告。记录处理件数、删除标签数、验证结果。可作为研究伦理委员会的提交资料使用。

**Key Visual**：审计报告（处理摘要 + 合规追踪）

---

## Screen Capture Plan

| # | 画面 | 部分 |
|---|------|-----------|
| 1 | DICOM 文件列表（匿名化前） | Section 1 |
| 2 | 工作流程启动·规则设置 | Section 2 |
| 3 | 匿名化处理进度 | Section 3 |
| 4 | 质量验证结果 | Section 4 |
| 5 | 审计报告 | Section 5 |

---

## Narration Outline

| 部分 | 时间 | 关键信息 |
|-----------|------|--------------|
| Problem | 0:00–0:45 | "不允许大量 DICOM 的匿名化遗漏" |
| Trigger | 0:45–1:30 | "设置匿名化规则并启动工作流程" |
| Processing | 1:30–2:30 | "自动删除个人信息标签，维持影像质量" |
| Verification | 2:30–3:45 | "通过全标签扫描确认零匿名化遗漏" |
| Report | 3:45–5:00 | "自动生成审计追踪，可提交给伦理委员会" |

---

## Sample Data Requirements

| # | 数据 | 用途 |
|---|--------|------|
| 1 | 测试 DICOM 文件（20 个） | 主要处理对象 |
| 2 | 复杂标签结构的 DICOM（5 个） | 边缘案例 |
| 3 | 含私有标签的 DICOM（3 个） | 高风险验证 |

---

## Timeline

### 1 周内可达成

| 任务 | 所需时间 |
|--------|---------|
| 测试 DICOM 数据准备 | 3 小时 |
| 管道执行确认 | 2 小时 |
| 画面截图获取 | 2 小时 |
| 解说稿创作 | 2 小时 |
| 视频编辑 | 4 小时 |

### Future Enhancements

- 影像内文本（烧入）的自动检测·删除
- 通过 FHIR 联动进行匿名化映射管理
- 差分匿名化（追加数据的增量处理）

---

## Technical Notes

| 组件 | 角色 |
|--------------|------|
| Step Functions | 工作流程编排 |
| Lambda (Tag Parser) | DICOM 标签解析·个人信息检测 |
| Lambda (De-identifier) | 标签匿名化处理 |
| Lambda (Verifier) | 匿名化质量验证 |
| Lambda (Report Generator) | 审计报告生成 |

### 回退方案

| 场景 | 对应 |
|---------|------|
| DICOM 解析失败 | 使用预处理数据 |
| 验证错误 | 切换到手动确认流程 |

---

*本文档是技术演示用演示视频的制作指南。*

---

## 关于输出目标：FSx for ONTAP S3 Access Point (Pattern A)

UC5 healthcare-dicom 归类为 **Pattern A: Native S3AP Output**
（参见 `docs/output-destination-patterns.md`）。

**设计**：DICOM 元数据、匿名化结果、PII 检测日志全部通过 FSx for ONTAP S3 Access Point
写回到与原始 DICOM 医用影像**相同的 FSx for ONTAP 卷**。不创建标准 S3 存储桶
（"no data movement" 模式）。

**CloudFormation 参数**:
- `S3AccessPointAlias`：用于读取输入数据的 S3 AP Alias
- `S3AccessPointOutputAlias`：用于写入输出的 S3 AP Alias（可与输入相同）

**部署示例**:
```bash
# 前提: AWS SAM CLI が必要です。sam build がコードと共有レイヤーを自動でパッケージングします。
sam build

sam deploy \
  --stack-name fsxn-healthcare-dicom-demo \
  --parameter-overrides \
    S3AccessPointAlias=eda-demo-s3ap-XYZ-ext-s3alias \
    S3AccessPointOutputAlias=eda-demo-s3ap-XYZ-ext-s3alias \
    ... (其他必需参数)
```

**从 SMB/NFS 用户的视角**:
```
/vol/dicom/
  ├── patient_001/study_A/image.dcm    # 原始 DICOM
  └── metadata/patient_001/             # AI 匿名化结果（同一卷内）
      └── study_A_anonymized.json
```

关于 AWS 规格限制，请参见
[项目 README 的 "AWS 仕様上の制約と回避策" 部分](../README.md#aws-仕様上の制約と回避策)
以及 [`docs/output-destination-patterns.md`](../../../../docs/output-destination-patterns.md)。

---

## 已验证的 UI/UX 截图

与 Phase 7 UC15/16/17 和 UC6/11/14 的演示相同方针，以**最终用户在日常业务中实际
看到的 UI/UX 画面**为对象。技术人员视图（Step Functions 图、CloudFormation
堆栈事件等）汇总在 `docs/verification-results-*.md` 中。

### 本用例的验证状态

- ⚠️ **E2E 验证**：仅部分功能（生产环境建议追加验证）
- 📸 **UI/UX 拍摄**：✅ SFN Graph 完成（Phase 8 Theme D, commit c66084f）

### 2026-05-10 重新部署验证时拍摄（以 UI/UX 为中心）

#### UC5 Step Functions Graph view（SUCCEEDED）

![UC5 Step Functions Graph view（SUCCEEDED）](../../../../docs/screenshots/masked/uc5-demo/uc5-stepfunctions-graph.png)

Step Functions Graph view 通过颜色可视化各 Lambda / Parallel / Map 状态的执行状况，
是最终用户最重要的画面。

### 现有截图（来自 Phase 1-6 的相关部分）

![UC5 Step Functions Graph view（SUCCEEDED）](../../../../docs/screenshots/masked/uc5-demo/step-functions-graph-succeeded.png)

![UC5 Step Functions Graph（缩放显示 — 各步骤详细）](../../../../docs/screenshots/masked/uc5-demo/step-functions-graph-zoomed.png)

### 重新验证时的 UI/UX 目标画面（推荐拍摄列表）

- S3 输出存储桶（dicom-metadata/、deid-reports/、diagnoses/）
- Comprehend Medical 实体检测结果（跨区域）
- DICOM 匿名化元数据 JSON

### 拍摄指南

1. **事前准备**:
   - 使用 `bash scripts/verify_phase7_prerequisites.sh` 确认前提（共享 VPC/S3 AP 有无）
   - 使用 `UC=healthcare-dicom bash scripts/package_generic_uc.sh` 打包 Lambda
   - 使用 `bash scripts/deploy_generic_ucs.sh UC5` 部署

2. **样本数据配置**:
   - 通过 S3 AP Alias 将样本文件上传到 `dicom/` 前缀
   - 启动 Step Functions `fsxn-healthcare-dicom-demo-workflow`（输入 `{}`）

3. **拍摄**（关闭 CloudShell·终端，浏览器右上角的用户名涂黑）:
   - S3 输出存储桶 `fsxn-healthcare-dicom-demo-output-<account>` 的概览
   - AI/ML 输出 JSON 的预览（参考 `build/preview_*.html` 格式）
   - SNS 邮件通知（如适用）

4. **掩码处理**:
   - 使用 `python3 scripts/mask_uc_demos.py healthcare-dicom-demo` 自动掩码
   - 根据 `docs/screenshots/MASK_GUIDE.md` 进行追加掩码（如需要）

5. **清理**:
   - 使用 `bash scripts/cleanup_generic_ucs.sh UC5` 删除
   - VPC Lambda ENI 释放需要 15-30 分钟（AWS 规格）

---

## FlexClone 场景：临床研究用 DICOM 数据集 FlexClone

### 概述

用 FlexClone 把临床试验数据集按研究分开，为每个研究团队
提供独立的可写副本。通过 NFSv4.1 + Kerberos（sec=krb5p）
确保符合 HIPAA，同时通过 S3 AP 与无服务器匿名化流水线集成。

**FlexClone 的价值**：
- 立即按研究分离大规模 DICOM 数据集（数百 GB）
- 每个研究团队都可独立写入（例如保存匿名化结果）
- 通过 NFSv4.1 + Kerberos 实现符合 HIPAA 的访问控制
- 通过 S3 AP 与无服务器匿名化流水线集成

### 架构

```
Clinical Trial DICOM Dataset (Parent Volume)
    │
    ├── Snapshot: clinical_trial_2026_baseline
    │
    ├── FlexClone: study_cardiology → NFSv4.1 (sec=krb5p) → Cardiology Team
    ├── FlexClone: study_oncology   → NFSv4.1 (sec=krb5p) → Oncology Team
    └── FlexClone: study_neurology  → NFSv4.1 (sec=krb5p) → Neurology Team
                                              │
                                              └── S3AP → Lambda → Anonymization Pipeline
```

### 前提条件

```bash
# 设置环境变量
export STACK_NAME="fsxn-flexclone-pipeline"
export ONTAP_MGMT_IP="10.0.1.100"
export ONTAP_SECRET="fsxn/ontap-credentials"
export SVM_UUID="xxxxxxxx-xxxx-xxxx-xxxx-xxxxxxxxxxxx"
export DICOM_VOLUME_UUID="xxxxxxxx-xxxx-xxxx-xxxx-xxxxxxxxxxxx"
export S3AP_ALIAS="fsxn-dicom-s3ap-xxx-ext-s3alias"
export S3AP_NAME="fsxn-dicom-s3ap"
export SNS_TOPIC_ARN="arn:aws:sns:ap-northeast-1:123456789012:healthcare-notifications"
export VPC_ID="vpc-xxx"
export SUBNET_IDS="subnet-aaa,subnet-bbb"
export SG_ID="sg-xxx"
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

### Step 2: 为每项研究创建 FlexClone

```bash
# 研究列表
STUDIES=("cardiology" "oncology" "neurology")
SNAPSHOT_NAME="clinical_trial_2026_baseline"

# 为每项研究创建 FlexClone
for STUDY in "${STUDIES[@]}"; do
  aws stepfunctions start-execution \
    --state-machine-arn "arn:aws:states:ap-northeast-1:123456789012:stateMachine:fsxn-s3ap-flexclone-pipeline" \
    --input '{
      "volume_uuid": "'"${DICOM_VOLUME_UUID}"'",
      "snapshot_name": "'"${SNAPSHOT_NAME}"'",
      "clone_name": "study_'"${STUDY}"'",
      "junction_path": "/clinical/'"${STUDY}"'",
      "security_style": "unix",
      "s3ap_alias": "'"${S3AP_ALIAS}"'",
      "file_prefix": "clinical/'"${STUDY}"'/",
      "output_prefix": "clinical/'"${STUDY}"'/_anonymized/",
      "operation": "list_and_metadata",
      "process_files": true,
      "create_cifs_share": false
    }' &
done
wait
echo "All study FlexClones created"
```

### Step 3: 研究团队的 NFSv4.1 + Kerberos 挂载

```bash
# NFSv4.1 + Kerberos 挂载（符合 HIPAA）
# sec=krb5p：认证 + 加密 + 完整性保护
sudo mount -t nfs -o vers=4.1,hard,timeo=600,retrans=2,sec=krb5p \
  "${ONTAP_MGMT_IP}:/clinical/cardiology" /mnt/dicom_study

# 确认 DICOM 数据
ls /mnt/dicom_study/
# → patient_001/  patient_002/  ...  (匿名化前)

# 写入研究团队专属的分析结果
mkdir -p /mnt/dicom_study/analysis_results/
# dcm2niix -o /mnt/dicom_study/analysis_results/ /mnt/dicom_study/patient_001/
```

### Step 4: 通过 S3 AP 确认匿名化流水线

```bash
# 通过 S3 AP 确认匿名化元数据
aws s3 ls "s3://${S3AP_ALIAS}/clinical/cardiology/_anonymized/"
aws s3 cp "s3://${S3AP_ALIAS}/clinical/cardiology/_anonymized/manifest.json" - | python3 -m json.tool
```

### 预期输出

```json
{
  "clone_result": {
    "clone_name": "study_cardiology",
    "clone_uuid": "abc12345-...",
    "junction_path": "/clinical/cardiology",
    "status": "created"
  },
  "process_result": {
    "file_count": 12847,
    "processed": 12847,
    "output_key": "clinical/cardiology/_anonymized/manifest.json"
  }
}
```

### 安全注意事项

| 项目 | 对策 |
|------|------|
| 访问控制 | NFSv4.1 + Kerberos (sec=krb5p) |
| 加密（传输中） | 通过 Kerberos 加密 |
| 加密（静态） | FSx for ONTAP 卷加密 |
| 审计留痕 | S3 AP 血缘元数据 + CloudTrail |
| 数据隔离 | 通过 FlexClone 实现物理隔离 |
| 合规 | HIPAA、日本《个人信息保护法》 |

### 清理

```bash
# 研究完成后删除 FlexClone
# ※ 请先确认 IRB（伦理审查委员会）的批准和数据保留策略，再进行删除

for STUDY in "${STUDIES[@]}"; do
  echo "Deleting FlexClone: study_${STUDY}"
done

# 删除堆栈
aws cloudformation delete-stack --stack-name "${STACK_NAME}"
aws cloudformation wait stack-delete-complete --stack-name "${STACK_NAME}"
```

### 参考

- [FlexClone Serverless Patterns 指南](../../../../docs/guides/flexclone-serverless-patterns-en.md)
- [AWS Docs: Process files serverlessly using Lambda](https://docs.aws.amazon.com/fsx/latest/ONTAPGuide/tutorial-process-files-with-lambda.html)
- [HIPAA on AWS](https://aws.amazon.com/compliance/hipaa-compliance/)

---

## 相关文档

> 部署或运行出现问题时，请参阅通用[部署指南](../../../../docs/en/deployment-guide.md#troubleshooting)。
> 其中按症状归纳了常见部署错误，以及“执行成功但结果为空”的情况。
