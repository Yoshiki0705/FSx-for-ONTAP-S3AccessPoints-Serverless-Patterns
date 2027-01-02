# 农业与食品 — 农田航拍图像分析 / 溯源文档管理 Demo Guide

🌐 **Language / 言語**: [日本語](demo-guide.md) | [English](demo-guide.en.md) | [한국어](demo-guide.ko.md) | 简体中文 | [繁體中文](demo-guide.zh-TW.md) | [Français](demo-guide.fr.md) | [Deutsch](demo-guide.de.md) | [Español](demo-guide.es.md)

## Executive Summary

本演示展示一条流水线：检测农田无人机图像中的作物异常，并自动分类溯源文档。通过 Rekognition/Bedrock 做植被分析，通过 Textract/Comprehend 提取批次信息，实现食品安全管理的自动化。

**演示的核心信息**：AI 自动检测无人机图像中的作物异常，并按批次对溯源文档自动分类、结构化。

**预计时间**：3～5 分钟

---

## Target Audience & Persona

| 项目 | 详情 |
|------|------|
| **职位** | 农业法人品质管理部长 / 食品制造商溯源负责人 |
| **日常工作** | 农田监测、产地证明管理、溯源文档管理 |
| **挑战** | 大量田块图像和出货文档的人工管理，以及产地造假风险的早期发现 |
| **期望成果** | 航拍图像的自动分析和溯源文档的数字化 |

---

## 分步部署与验证步骤

### Step 1: 确认前提条件

```bash
aws --version && sam --version && python3 --version
aws sts get-caller-identity
```

### Step 2: 克隆仓库并切换目录

```bash
git clone https://github.com/Yoshiki0705/FSx-for-ONTAP-S3AccessPoints-Serverless-Patterns.git fsxn-s3ap-serverless-patterns
cd fsxn-s3ap-serverless-patterns/solutions/industry/agri-food-traceability
```

### Step 3: 放置测试用示例数据

```
/aerial/
  field-A/2026-06-01/drone-001.tiff   # GeoTIFF（含 GPS 元数据）
  field-B/2026-06-01/drone-002.jpg    # JPEG with EXIF GPS
/traceability/
  harvest/lot-2026-001.pdf            # 收获记录
  shipping/manifest-2026-001.pdf      # 出货清单
  inspection/cert-2026-001.pdf        # 检验证书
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
sam deploy \
  --stack-name fsxn-agri-demo \
  --parameter-overrides \
    S3AccessPointAlias=<your-s3ap-alias> \
    S3AccessPointName=<your-s3ap-name> \
    VpcId=<your-vpc-id> \
    PrivateSubnetIds=<subnet-1>,<subnet-2> \
    NotificationEmail=<your-email@example.com> \
  --capabilities CAPABILITY_IAM CAPABILITY_AUTO_EXPAND \
  --region ap-northeast-1
```

### Step 5: 运行工作流并确认结果

```bash
STATE_MACHINE_ARN=$(aws cloudformation describe-stacks \
  --stack-name fsxn-agri-demo \
  --query "Stacks[0].Outputs[?OutputKey=='WorkflowStateMachineArn'].OutputValue" \
  --output text --region ap-northeast-1)

aws stepfunctions start-execution --state-machine-arn $STATE_MACHINE_ARN --region ap-northeast-1
```

---

## 验证检查清单

| 检查项目 | 预期结果 |
|------------|--------------|
| 图像检测 | 检测到 GeoTIFF/JPEG 文件 |
| 作物异常分析 | 置信度 ≥ 0.70 的异常被分类 |
| 位置信息未验证 | 缺少 GPS 的图像变为 "location-unverified" |
| 溯源提取 | 提取批次 ID、日期、产地 |
| 低置信度文档 | < 0.80 的文档变为 "review-required" |
| 报告生成 | 在 120 秒内完成 |

---

## 清理

```bash
aws cloudformation delete-stack --stack-name fsxn-agri-demo --region ap-northeast-1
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


![Step Functions Graph View (SUCCEEDED)](../../../../docs/screenshots/masked/uc21-demo/step-functions-graph-view.png)

## 截图指南

### 事前准备

```bash
# 创建 Lambda 包
cd solutions/industry/agri-food-traceability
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

---

## 相关文档

> 部署或运行遇到问题时，请参阅通用的[部署指南](../../../../docs/en/deployment-guide.md#troubleshooting)。
> 其中除了常见的部署错误，还按症状整理了“运行成功但结果为空”一类的症状。
