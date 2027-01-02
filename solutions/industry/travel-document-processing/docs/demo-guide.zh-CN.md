# 旅游与酒店 — 预订文档处理 / 设施巡检图像分析 Demo Guide

🌐 **Language / 言語**: [日本語](demo-guide.md) | [English](demo-guide.en.md) | [한국어](demo-guide.ko.md) | 简体中文 | [繁體中文](demo-guide.zh-TW.md) | [Français](demo-guide.fr.md) | [Deutsch](demo-guide.de.md) | [Español](demo-guide.es.md)

## Executive Summary

本演示展示酒店和日式旅馆的预订文档与设施巡检图像的自动分析流水线。通过 Textract/Comprehend 提取预订数据，通过 Rekognition/Bedrock 分析设施状态，实现运营提效和设施品质维护的自动化。

**演示的核心信息**：AI 自动解析预订文档并提取结构化数据，并从设施巡检图像自动生成状态评分和维护建议。

**预计时间**：3～5 分钟

---

## Target Audience & Persona

| 项目 | 详情 |
|------|------|
| **职位** | 连锁酒店运营经理 / 设施管理负责人 |
| **日常工作** | 预订管理、设施巡检、维护计划、品质管理 |
| **挑战** | 大量预订文档的人工处理，以及对设施状态的定量把握 |
| **期望成果** | 缩短文档处理时间，并让设施品质可视化 |

---

## Demo Scenario: 预订文档处理与设施状态分析的自动化

### 工作流整体图

```
预订文档 / 设施图像  →  自动检测  →  数据提取 / 状态分析  →  生成报告
 (FSx for ONTAP)           S3 AP      Textract / Rekognition    S3 + SNS
```

---

## 分步部署与验证步骤

### Step 1: 确认前提条件

```bash
aws --version          # AWS CLI v2
sam --version          # SAM CLI
python3 --version      # Python 3.9+
aws sts get-caller-identity
```

### Step 2: 克隆仓库并切换目录

```bash
git clone https://github.com/Yoshiki0705/FSx-for-ONTAP-S3AccessPoints-Serverless-Patterns.git fsxn-s3ap-serverless-patterns
cd fsxn-s3ap-serverless-patterns/solutions/industry/travel-document-processing
```

### Step 3: 放置测试用示例数据

在 FSx for ONTAP 卷上按以下结构放置示例数据：

```
/reservations/
  2026/06/booking-confirmation-001.pdf    # 预订确认书
  2026/06/cancellation-notice-002.pdf     # 取消通知
  2026/06/guest-correspondence-003.pdf    # 客人往来文档
/inspections/
  2026/06/room-101-bathroom.jpg           # 客房巡检图像
  2026/06/lobby-entrance.png              # 公共区域巡检图像
  2026/06/exterior-wall-north.tiff        # 外墙巡检图像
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
# 前提：需要 AWS SAM CLI。sam build 会自动打包代码和共享层。
sam build

cp samconfig.toml.example samconfig.toml
# 编辑 samconfig.toml

sam deploy \
  --stack-name fsxn-travel-demo \
  --parameter-overrides \
    S3AccessPointAlias=<your-s3ap-alias> \
    S3AccessPointName=<your-s3ap-name> \
    VpcId=<your-vpc-id> \
    PrivateSubnetIds=<subnet-1>,<subnet-2> \
    NotificationEmail=<your-email@example.com> \
  --capabilities CAPABILITY_IAM CAPABILITY_AUTO_EXPAND \
  --region ap-northeast-1
```

### Step 5: 手动运行工作流

```bash
STATE_MACHINE_ARN=$(aws cloudformation describe-stacks \
  --stack-name fsxn-travel-demo \
  --query "Stacks[0].Outputs[?OutputKey=='WorkflowStateMachineArn'].OutputValue" \
  --output text --region ap-northeast-1)

EXECUTION_ARN=$(aws stepfunctions start-execution \
  --state-machine-arn $STATE_MACHINE_ARN \
  --region ap-northeast-1 --query "executionArn" --output text)
```

### Step 6: 确认输出结果

```bash
OUTPUT_BUCKET=$(aws cloudformation describe-stacks \
  --stack-name fsxn-travel-demo \
  --query "Stacks[0].Outputs[?OutputKey=='OutputBucketName'].OutputValue" \
  --output text --region ap-northeast-1)

TODAY=$(date +%Y-%m-%d)
aws s3 ls s3://${OUTPUT_BUCKET}/reports/${TODAY}/ --region ap-northeast-1

# 确认预订处理摘要
aws s3 cp s3://${OUTPUT_BUCKET}/reports/${TODAY}/reservation-summary.json \
  - --region ap-northeast-1 | python3 -m json.tool

# 确认设施状态报告
aws s3 cp s3://${OUTPUT_BUCKET}/reports/${TODAY}/facility-condition.json \
  - --region ap-northeast-1 | python3 -m json.tool
```

---

## 验证检查清单

| 检查项目 | 确认方法 | 预期结果 |
|------------|---------|--------------|
| 预订文档检测 | Step Functions 日志 | Discovery 返回文档文件数 |
| 数据提取 | reservation-summary.json | 包含住客姓名、日期、房型、金额 |
| 多语言支持 | 用英文文档测试 | 语言检测 + 选择合适的模型 |
| 设施状态分析 | facility-condition.json | 包含清洁度评分（0–100） |
| 维护建议 | facility-condition.json | 包含 Bedrock 生成的建议 |
| 错误处理 | errors/ 目录 | 提取失败文档的错误记录 |

---

## 故障排查

| 症状 | 原因 | 解决方法 |
|------|------|--------|
| Discovery Lambda 超时 | S3 AP 访问失败 | 确认 NetworkOrigin 设置 |
| Textract 错误 | Cross-Region 设置不完整 | 确认到 us-east-1 的连接设置 |
| 语言检测失败 | 扫描质量差 | 建议使用高分辨率扫描 |
| `AccessDenied` | IAM 策略 ARN 格式错误 | 确认 `arn:aws:s3:{region}:{account}:accesspoint/{name}` 格式 |

> 部署或运行遇到问题时，请参阅通用的[部署指南](../../../../docs/en/deployment-guide.md#troubleshooting)。
> 其中除了常见的部署错误，还按症状整理了“运行成功但结果为空”一类的症状。

---

## 清理

```bash
aws s3 rm s3://${OUTPUT_BUCKET} --recursive --region ap-northeast-1
aws cloudformation delete-stack --stack-name fsxn-travel-demo --region ap-northeast-1
aws cloudformation wait stack-delete-complete --stack-name fsxn-travel-demo --region ap-northeast-1
```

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


![Step Functions Graph View (SUCCEEDED)](../../../../docs/screenshots/masked/uc20-demo/step-functions-graph-view.png)

## 截图指南

### 事前准备

```bash
# 创建 Lambda 包
cd solutions/industry/travel-document-processing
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

