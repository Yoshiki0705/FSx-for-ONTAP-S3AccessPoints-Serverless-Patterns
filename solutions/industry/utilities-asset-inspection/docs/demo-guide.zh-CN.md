# 电力与公用事业 — 无人机图像检查 / SCADA异常检测 Demo Guide

🌐 **Language / 言語**: [日本語](demo-guide.md) | [English](demo-guide.en.md) | [한국어](demo-guide.ko.md) | 简体中文 | [繁體中文](demo-guide.zh-TW.md) | [Français](demo-guide.fr.md) | [Deutsch](demo-guide.de.md) | [Español](demo-guide.es.md)

## Executive Summary

本演示展示一条流水线：AI/ML 服务通过 S3 Access Points 自动分析 FSx for ONTAP 上的文件。

**预计时间**：3～5 分钟

---

## Target Audience & Persona

| 项目 | 详情 |
|------|------|
| **职位** | 电力公司设备管理部长 / 配电网维护负责人 |
| **日常工作** | 输配电设备的无人机巡检、SCADA 数据监控、维护计划制定 |
| **挑战** | 目视检查无人机拍摄图像耗时巨大、判断 SCADA 告警的优先级 |
| **期望成果** | 无人机图像的自动异常检测和 SCADA 日志的综合分析 |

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
cd fsxn-s3ap-serverless-patterns/solutions/industry/utilities-asset-inspection
```

### Step 3: 放置测试用示例数据

请在 FSx for ONTAP 卷上放置示例数据。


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
  --stack-name fsxn-utilities-inspection-demo \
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
  --stack-name fsxn-utilities-inspection-demo \
  --query "Stacks[0].Outputs[?OutputKey=='WorkflowStateMachineArn'].OutputValue" \
  --output text --region ap-northeast-1)

aws stepfunctions start-execution \
  --state-machine-arn $STATE_MACHINE_ARN \
  --region ap-northeast-1
```

### Step 6: 确认输出结果

```bash
OUTPUT_BUCKET=$(aws cloudformation describe-stacks \
  --stack-name fsxn-utilities-inspection-demo \
  --query "Stacks[0].Outputs[?OutputKey=='OutputBucketName'].OutputValue" \
  --output text --region ap-northeast-1)

TODAY=$(date +%Y-%m-%d)
aws s3 ls s3://${OUTPUT_BUCKET}/reports/${TODAY}/ --region ap-northeast-1
```

---

## 故障排查

| 症状 | 原因 | 解决方法 |
|------|------|--------|
| Discovery Lambda 超时 | S3 AP 访问失败 | 确认 NetworkOrigin 设置 |
| `AccessDenied` | IAM 策略 ARN 格式错误 | 确认为 `arn:aws:s3:{region}:{account}:accesspoint/{name}` 格式 |
| AI/ML 服务错误 | 区域设置 | 确认 Cross-Region 设置 |

> 部署或运行遇到问题时，请参阅通用的[部署指南](../../../../docs/en/deployment-guide.md#troubleshooting)。
> 其中除了常见的部署错误，还按症状整理了“运行成功但结果为空”一类的症状。

---

## 清理

```bash
aws s3 rm s3://${OUTPUT_BUCKET} --recursive --region ap-northeast-1
aws cloudformation delete-stack --stack-name fsxn-utilities-inspection-demo --region ap-northeast-1
aws cloudformation wait stack-delete-complete --stack-name fsxn-utilities-inspection-demo --region ap-northeast-1
```

---

*本文档是用于技术演示视频制作的指南。*
---

## 输出位置：可通过 OutputDestination 选择

本模式可通过 `OutputDestination` 参数选择 AI 产出物的写入位置。

| 模式 | 说明 |
|--------|------|
| `STANDARD_S3`（默认） | 写入新的 S3 存储桶 |
| `FSXN_S3AP` | 通过 FSx for ONTAP S3 AP 写回同一个卷（NFS/SMB 用户可直接查看） |

```bash
# STANDARD_S3 模式（默认）
sam deploy --parameter-overrides OutputDestination=STANDARD_S3 ...

# FSXN_S3AP 模式（no data movement）
sam deploy --parameter-overrides OutputDestination=FSXN_S3AP OutputS3APPrefix=ai-outputs/ ...
```

详情请参阅 [output-destination-patterns.md](../../../../docs/output-destination-patterns.md)。

---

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


![Step Functions Graph View (SUCCEEDED)](../../../../docs/screenshots/masked/uc25-demo/step-functions-graph-view.png)

## 截图指南

### 事前准备

```bash
# 创建 Lambda 包
cd solutions/industry/utilities-asset-inspection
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

