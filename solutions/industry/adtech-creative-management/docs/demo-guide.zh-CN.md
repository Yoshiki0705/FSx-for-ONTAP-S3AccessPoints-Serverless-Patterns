# 创意素材管理 — 素材编目与品牌合规检查 Demo Guide

🌐 **Language / 言語**: [日本語](demo-guide.md) | [English](demo-guide.en.md) | [한국어](demo-guide.ko.md) | 简体中文 | [繁體中文](demo-guide.zh-TW.md) | [Français](demo-guide.fr.md) | [Deutsch](demo-guide.de.md) | [Español](demo-guide.es.md)

## Executive Summary

本演示展示广告创意素材的自动编目和品牌合规检查流水线。通过 Rekognition 做视觉分析，通过 Bedrock 检查是否符合品牌指南，实现广告制作品质管理的自动化。

**演示的核心信息**：AI 自动分析创意素材，验证是否符合品牌指南，并自动生成素材目录。

**预计时间**：3～5 分钟

---

## Target Audience & Persona

| 项目 | 详情 |
|------|------|
| **职位** | 创意运营经理 / 品牌经理 |
| **日常工作** | 素材管理、确认品牌指南合规、合规审查 |
| **挑战** | 希望高效确认大量创意素材的品牌合规性，并尽早发现问题内容 |
| **期望成果** | 减少素材目录的制作工作量，并尽早发现合规违规 |

### Persona: 佐藤先生/女士（创意运营经理）

- 每天管理数百件创意素材（横幅、视频、社交媒体图像）
- “希望提前自动检测违反品牌指南的素材，减轻审查负担”
- 希望自动化素材的元数据添加和编目，提高检索性

---

## Demo Scenario: 创意素材的编目与合规检查

### 工作流整体图

```
创意素材  →  自动检测  →  视觉分析 / 品牌检查  →  素材目录
 (FSx for ONTAP)              S3 AP        Rekognition / Textract / Bedrock     S3 + SNS 警报
```

---

## 分步部署与验证步骤

### Step 1: 确认前提条件

```bash
# 确认 AWS CLI 版本
aws --version   # 必须为 v2.x

# 确认 SAM CLI 版本
sam --version   # 1.x 以上

# 确认 Python 版本
python3 --version  # 3.9 以上

# 确认 AWS 凭证
aws sts get-caller-identity
```

### Step 2: 克隆仓库并切换目录

```bash
git clone https://github.com/Yoshiki0705/FSx-for-ONTAP-S3AccessPoints-Serverless-Patterns.git fsxn-s3ap-serverless-patterns
cd fsxn-s3ap-serverless-patterns/solutions/industry/adtech-creative-management
```

### Step 3: 放置测试用示例数据

在 FSx for ONTAP 卷上按以下结构放置示例数据：

```
/creative-assets/
  campaigns/
    summer-2026/
      banner-001.jpeg       # Web 横幅广告
      banner-002.png        # 社交媒体用图像
      video-001.mp4         # 视频广告（15 秒）
  brand/
    logo-usage-001.png      # 徽标使用示例
    product-shot-001.tiff   # 商品拍摄图像
```

**品牌指南 JSON（放置在 output 存储桶中）**：
```json
{
  "brand_name": "SampleBrand",
  "required_terms": ["SampleBrand", "官方"],
  "prohibited_terms": ["最低价", "No.1", "业界首个"],
  "required_disclaimers": ["※个人感受", "※效果因人而异"],
  "prohibited_moderation_categories": ["Explicit Nudity", "Violence", "Drugs"],
  "dimension_constraints": {
    "min_width": 300,
    "min_height": 250,
    "max_file_size_mb": 5000
  }
}
```


**NFS 挂载和文件放置示例：**

```bash
# FSx for ONTAP NFS 挂载
sudo mount -t nfs <FSx-ONTAP-DATA-LIF-IP>:/vol1 /mnt/fsxn

# 放置示例数据
cp -r sample-data/* /mnt/fsxn/<prefix>/
```

### Step 4: SAM 构建与部署

```bash
# SAM 构建
# 前提：需要 AWS SAM CLI。sam build 会自动打包代码和共享层。
sam build

# 部署（复制 samconfig.toml.example 并编辑）
cp samconfig.toml.example samconfig.toml
# 编辑 samconfig.toml 的 parameter_overrides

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

### Step 5: 确认部署

```bash
# 确认堆栈状态
aws cloudformation describe-stacks \
  --stack-name fsxn-adtech-demo \
  --query "Stacks[0].StackStatus" \
  --region ap-northeast-1

# 确认 Lambda 函数列表
aws lambda list-functions \
  --query "Functions[?contains(FunctionName, 'adtech')].FunctionName" \
  --region ap-northeast-1
```

### Step 6: 手动运行工作流

```bash
# 获取 Step Functions ARN
STATE_MACHINE_ARN=$(aws cloudformation describe-stacks \
  --stack-name fsxn-adtech-demo \
  --query "Stacks[0].Outputs[?OutputKey=='WorkflowStateMachineArn'].OutputValue" \
  --output text \
  --region ap-northeast-1)

# 手动运行工作流
EXECUTION_ARN=$(aws stepfunctions start-execution \
  --state-machine-arn $STATE_MACHINE_ARN \
  --region ap-northeast-1 \
  --query "executionArn" \
  --output text)

echo "Execution ARN: $EXECUTION_ARN"
```

### Step 7: 监控运行状态

```bash
# 确认运行状态
aws stepfunctions describe-execution \
  --execution-arn $EXECUTION_ARN \
  --query "status" \
  --region ap-northeast-1

# 按步骤确认运行历史
aws stepfunctions get-execution-history \
  --execution-arn $EXECUTION_ARN \
  --region ap-northeast-1 \
  --output table
```

### Step 8: 确认输出结果

```bash
# 获取输出存储桶名称
OUTPUT_BUCKET=$(aws cloudformation describe-stacks \
  --stack-name fsxn-adtech-demo \
  --query "Stacks[0].Outputs[?OutputKey=='OutputBucketName'].OutputValue" \
  --output text \
  --region ap-northeast-1)

# 用运行 ID 确认报告
EXECUTION_ID=$(echo $EXECUTION_ARN | rev | cut -d':' -f1 | rev)
aws s3 ls s3://${OUTPUT_BUCKET}/reports/${EXECUTION_ID}/ --region ap-northeast-1

# 确认素材目录（JSON）
aws s3 cp \
  s3://${OUTPUT_BUCKET}/reports/${EXECUTION_ID}/asset-catalog.json \
  - --region ap-northeast-1 | python3 -m json.tool

# 确认被标记的素材（审核违规）
aws s3 cp \
  s3://${OUTPUT_BUCKET}/reports/${EXECUTION_ID}/flagged-assets.json \
  - --region ap-northeast-1 | python3 -m json.tool
```

### Step 9: 确认 CloudWatch 指标

```bash
# 确认处理统计指标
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

## 验证检查清单

| 检查项目 | 确认方法 | 预期结果 |
|------------|---------|--------------|
| 媒体文件检测 | Step Functions 运行日志 | Discovery 步骤返回素材文件数 |
| 标签提取 | 确认 `asset-catalog.json` | 每个素材最多带有 50 个标签 |
| 内容审核检查 | 确认 `flagged-assets.json` | 问题内容带标记列出 |
| 文本提取 | 确认素材目录 | 已提取文字叠加内容 |
| 品牌合规检查 | 确认目录中的 compliance_status | compliant / non-compliant 判定正确 |
| SNS 警报 | 确认收到邮件 | 仅在存在审核违规时才会收到通知邮件 |

---

## 故障排查

| 症状 | 原因 | 解决方法 |
|------|------|--------|
| Discovery Lambda 超时 | 从 VPC 内访问 S3 AP 失败 | 确认 NetworkOrigin 设置。Internet Origin AP 需要在 VPC 外运行或经由 NAT Gateway |
| Rekognition 调用错误 | 区域不支持或未允许模型访问 | 确认该区域可使用 Rekognition |
| Textract 调用错误 | 跨区域设置不完整 | 确认 shared/cross_region_client.py 中的 us-east-1 设置 |
| Bedrock 调用失败 | 未允许模型访问 | 在 Bedrock 控制台启用模型访问 |
| S3 AP 返回 `AccessDenied` | IAM 策略的 ARN 格式错误 | 确认使用了 `arn:aws:s3:{region}:{account}:accesspoint/{name}` 格式 |
| 找不到品牌指南 | S3 键错误 | 确认 `BrandGuidelinesS3Key` 参数和 output 存储桶内的文件路径 |

> 部署或运行遇到问题时，请参阅通用的[部署指南](../../../../docs/en/deployment-guide.md#troubleshooting)。
> 其中除了常见的部署错误，还按症状整理了“运行成功但结果为空”一类的症状。

---

## Storyboard（5 个部分 / 3～5 分钟）

### Section 1: Problem Statement（0:00–0:45）

**旁白要点**：
> 每天都会制作数百件创意素材。靠人工确认品牌指南合规既费工，又有漏掉问题内容的风险。

**Key Visual**: 创意素材列表、品牌指南 PDF

### Section 2: Data Discovery（0:45–1:30）

**旁白要点**：
> EventBridge Scheduler 每天 00:00 UTC 启动工作流。Discovery Lambda 通过 S3 AP 自动检测创意素材，并过滤 5 GB 以下的媒体文件。

**Key Visual**: Step Functions 图、Discovery 步骤的运行日志

### Section 3: Visual Analysis（1:30–2:30）

**旁白要点**：
> Visual Analyzer 用 Rekognition 分析每个素材，执行标签提取（最多 50 个标签）、文字检测和内容审核检查。问题内容会被自动标记。

**Key Visual**: Rekognition 标签结果、内容审核检测结果

### Section 4: Brand Compliance（2:30–3:45）

**旁白要点**：
> Textract 提取文字叠加内容。Bedrock 对照品牌术语指南，判定合规或不合规，并检查是否存在禁用词和必需的免责声明。

**Key Visual**: 文本提取结果、品牌合规检查结果（compliant / non-compliant）

### Section 5: Asset Catalog（3:45–5:00）

**旁白要点**：
> Report Lambda 自动以 JSON + CSV 生成素材目录。存在审核违规的素材会被标记为 "requires-review"，并通过 SNS 发出警报。审查人员只需确认问题素材。

**Key Visual**: 素材目录 JSON、CSV 文件、SNS 通知邮件

---

## 清理

```bash
# 删除输出存储桶中的数据
aws s3 rm s3://${OUTPUT_BUCKET} --recursive --region ap-northeast-1

# 删除堆栈
aws cloudformation delete-stack \
  --stack-name fsxn-adtech-demo \
  --region ap-northeast-1

# 等待删除完成
aws cloudformation wait stack-delete-complete \
  --stack-name fsxn-adtech-demo \
  --region ap-northeast-1

echo "清理完成"
```

---

## Technical Notes

| 组件 | 职责 |
|--------------|------|
| Step Functions | 工作流编排（并行 Map State） |
| Lambda (Discovery) | 从 S3 AP 检测媒体文件 |
| Lambda (Visual Analyzer) | Rekognition 标签 + 内容审核 + 文字检测 |
| Lambda (Text Compliance) | Textract 文本提取 + Bedrock 品牌检查 |
| Lambda (Report) | 生成素材目录 + SNS 警报 |

### 回退

| 场景 | 应对 |
|---------|------|
| Rekognition 调用失败 | 以指数退避重试 3 次后记录错误 |
| Textract 提取失败 | 以指数退避重试 3 次后记录错误 |
| Bedrock 推理失败 | 以指数退避重试 3 次后通过 SNS 通知 |
| 文件损坏或格式不支持 | 记录错误，并继续处理其余文件 |

---

*本文档是用于技术演示视频制作的指南。*
## 已验证的 UI/UX 截图

### 验证状态

- ⏳ **E2E 验证**：尚未进行（计划部署并运行）
- 📸 **UI/UX 截图**：尚未进行（验证后拍摄）

### 推荐截图清单

计划在验证时拍摄以下画面：

- Step Functions 工作流执行成功画面
- S3 输出存储桶的目录结构
- AI/ML 处理结果的 JSON 预览
- SNS 通知邮件
- CloudWatch 指标仪表板

---


![Step Functions Graph View (SUCCEEDED)](../../../../docs/screenshots/masked/uc19-demo/step-functions-graph-view.png)

## 截图指南

### 事前准备

```bash
# 创建 Lambda 包
cd solutions/industry/adtech-creative-management
# 前提：需要 AWS SAM CLI。sam build 会自动打包代码和共享层。
sam build

# 部署
sam deploy --guided
```

### 截图步骤

1. **放置示例数据**：通过 S3 AP 上传测试文件
2. **运行工作流**：手动运行 Step Functions
3. **截图**：
   - Step Functions 执行图（SUCCEEDED 状态）
   - S3 输出存储桶总览
   - AI 处理结果 JSON 预览
   - SNS 通知邮件（确认收到）
4. **打码处理**：用 `python3 scripts/mask_uc_demos.py <stack-name>` 自动打码

### 打码对象

- AWS 账户 ID（12 位）
- 资源 ID（vpc-xxx、subnet-xxx 等）
- IP 地址
- 电子邮件地址
- 浏览器中显示的用户名

> 详情请参阅 [`docs/screenshots/MASK_GUIDE.md`](../../../../docs/screenshots/MASK_GUIDE.md)。

