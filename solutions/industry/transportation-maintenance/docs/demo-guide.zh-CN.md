# 运输与铁路 — 设备巡检图像分析 / 维护报告管理 Demo Guide

🌐 **Language / 言語**: [日本語](demo-guide.md) | [English](demo-guide.en.md) | [한국어](demo-guide.ko.md) | 简体中文 | [繁體中文](demo-guide.zh-TW.md) | [Français](demo-guide.fr.md) | [Deutsch](demo-guide.de.md) | [Español](demo-guide.es.md)

## Executive Summary

本演示展示如何从铁路设备的巡检图像中自动检测劣化指标，以及针对安全关键基础设施的低阈值检测和人工复核标记机制。还介绍基于 12 个月劣化趋势的维护优先级自动排序。

**演示的核心信息**：AI 从巡检图像中检测劣化并分类严重程度。对安全关键基础设施，采用低阈值 + 必须人工复核，把漏检风险降到最低。

**预计时间**：3～5 分钟

---

## Target Audience & Persona

| 项目 | 详情 |
|------|------|
| **职位** | 铁路公司线路维护部门长 / 运输企业设备管理负责人 |
| **日常工作** | 车辆和线路的定期巡检、维护报告管理、故障处理 |
| **挑战** | 目视检查巡检图像耗时，维护报告的汇总靠人工 |
| **期望成果** | 巡检图像的自动异常检测和维护报告的结构化 |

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
cd fsxn-s3ap-serverless-patterns/solutions/industry/transportation-maintenance
```

### Step 3: 放置测试用示例数据

```
/inspections/
  route-A/2026-06-01/
    track-section-01.jpg         # 一般轨道（标准阈值 80%）
    bridge-span-01.jpg           # 桥梁（安全关键阈值 60%）
    signal-unit-01.png           # 信号设备（安全关键阈值 60%）
    rail-joint-01.tiff           # 钢轨接头（安全关键阈值 60%）
/maintenance-reports/
  2026/06/report-route-A.pdf     # 维护报告（PDF）
  2026/06/lifecycle-data.xlsx    # 生命周期数据（Excel）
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
  --stack-name fsxn-transport-demo \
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
  --stack-name fsxn-transport-demo \
  --query "Stacks[0].Outputs[?OutputKey=='WorkflowStateMachineArn'].OutputValue" \
  --output text --region ap-northeast-1)

aws stepfunctions start-execution --state-machine-arn $STATE_MACHINE_ARN --region ap-northeast-1
```

---

## 验证检查清单

| 检查项目 | 预期结果 |
|------------|--------------|
| 图像检测 | 按线路和日期检测到图像 |
| 标准阈值检测 | 一般轨道图像按 80% 阈值检测 |
| 安全关键阈值检测 | 桥梁/信号/钢轨接头按 60% 阈值检测 |
| 人工复核标记 | < 90% 的检测带有 `human_review_required: true` |
| 严重程度分类 | critical/major/minor/observation 四级 |
| 低分辨率标记 | < 1024×768 的图像带有 `requires-reinspection` |
| 维护报告提取 | 维修历史和生命周期数据被结构化 |
| 优先级排序 | 按严重程度 × 部件使用年限排序的排名 |

---

## 故障排查

| 症状 | 原因 | 解决方法 |
|------|------|--------|
| Discovery 超时 | S3 AP 访问失败 | 确认 NetworkOrigin 设置 |
| 没有 Rekognition 结果 | 图像质量差 | 确认分辨率和对比度 |
| Textract 失败 | Cross-Region 设置不完整 | 确认 us-east-1 连接设置 |
| `AccessDenied` | IAM ARN 格式错误 | 确认 accesspoint ARN 格式 |

> 部署或运行遇到问题时，请参阅通用的[部署指南](../../../../docs/en/deployment-guide.md#troubleshooting)。
> 其中除了常见的部署错误，还按症状整理了“运行成功但结果为空”一类的症状。

---

## 清理

```bash
aws cloudformation delete-stack --stack-name fsxn-transport-demo --region ap-northeast-1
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


![Step Functions Graph View (SUCCEEDED)](../../../../docs/screenshots/masked/uc22-demo/step-functions-graph-view.png)

## 截图指南

### 事前准备

```bash
# 创建 Lambda 包
cd solutions/industry/transportation-maintenance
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

