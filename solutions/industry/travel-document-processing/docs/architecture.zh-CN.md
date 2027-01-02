# UC20: 旅游与酒店 — 预订文档处理 / 设施巡检图像分析架构

🌐 **Language / 言語**: [日本語](architecture.md) | [English](architecture.en.md) | [한국어](architecture.ko.md) | 简体中文 | [繁體中文](architecture.zh-TW.md) | [Français](architecture.fr.md) | [Deutsch](architecture.de.md) | [Español](architecture.es.md)

## End-to-End Architecture (Input → Output)

---

## Architecture Diagram

```mermaid
flowchart TB
    subgraph INPUT["📥 Input — FSx for ONTAP"]
        DATA["旅游与酒店数据<br/>.pdf/.jpg/.png/.tiff（预订文档 / 设施巡检图像）<br/>预订确认书、取消通知、客人往来文档<br/>设施巡检照片（客房、公共区域、外观）"]
    end

    subgraph S3AP["🔗 S3 Access Point"]
        ALIAS["S3 AP Alias<br/>ListObjectsV2 / GetObject"]
    end

    subgraph TRIGGER["⏰ Trigger"]
        EB["EventBridge Scheduler<br/>cron(0 0 * * ? *) — 每天 00:00 UTC"]
    end

    subgraph SFN["⚙️ Step Functions Workflow"]
        DISC["1⃣ Discovery Lambda<br/>• 在 VPC 内运行<br/>• 检测预订文档 / 设施巡检图像<br/>• 应用路径模式过滤<br/>• 生成 Manifest"]
        RE["2⃣ Reservation Extractor Lambda<br/>• 通过 S3 AP 获取文档<br/>• Textract AnalyzeDocument (Cross-Region us-east-1)<br/>• 语言检测 → 设置 Textract 提示<br/>• Comprehend 实体提取<br/>（住客姓名、日期、房型、金额）"]
        FI["3⃣ Facility Inspector Lambda<br/>• 通过 S3 AP 获取图像<br/>• Rekognition DetectLabels<br/>（损坏检测、清洁度评分 0–100）<br/>• Bedrock InvokeModel<br/>（生成维护建议）"]
        RL["4⃣ Report Lambda<br/>• 生成设施状态趋势报告<br/>• 生成预订处理摘要<br/>• 输出 JSON + 人类可读格式<br/>• 发送 CloudWatch EMF Metrics"]
    end

    subgraph OUTPUT["📤 Output — S3 Bucket"]
        RESOUT["reports/{date}/reservation-summary.json<br/>预订处理摘要"]
        FACOUT["reports/{date}/facility-condition.json<br/>设施状态分析结果"]
        TRDOUT["reports/{date}/facility-trend.json<br/>设施状态趋势报告"]
        ERROUT["errors/{date}/{filename}.json<br/>提取错误记录"]
    end

    subgraph NOTIFY["📧 Notification"]
        SNS["Amazon SNS<br/>Email<br/>（严重设施损坏警报）"]
    end

    DATA --> ALIAS
    ALIAS --> DISC
    EB --> SFN
    DISC --> RE
    DISC --> FI
    RE --> RL
    FI --> RL
    RL --> RESOUT
    RL --> FACOUT
    RL --> TRDOUT
    RL --> ERROUT
    RL --> SNS
```

---

## Data Flow Detail

### Input
| 项目 | 说明 |
|------|------|
| **来源** | FSx for ONTAP 卷 |
| **文件类型** | PDF、扫描图像（预订文档）、JPEG/PNG/TIFF（设施巡检图像） |
| **访问方式** | S3 Access Point（ListObjectsV2 + GetObject） |
| **读取策略** | 路径模式 + 扩展名过滤 |

### Processing
| 步骤 | 服务 | 处理内容 |
|---------|---------|---------|
| Discovery | Lambda (VPC) | 检测预订文档和设施巡检图像，生成 Manifest |
| Reservation Extractor | Lambda + Textract (Cross-Region) + Comprehend | 预订数据结构化提取（支持多语言） |
| Facility Inspector | Lambda + Rekognition + Bedrock | 设施状态分析 + 维护建议 |
| Report | Lambda | 趋势报告 + 摘要生成 |

### Output
| 产出物 | 格式 | 说明 |
|--------------|---------|------|
| 预订处理摘要 | `reports/{date}/reservation-summary.json` | 住客姓名、日期、房型、金额 |
| 设施状态分析 | `reports/{date}/facility-condition.json` | 损坏检测结果、清洁度评分（0–100） |
| 设施状态趋势 | `reports/{date}/facility-trend.json` | 随时间变化的分析、维护建议 |
| 提取错误 | `errors/{date}/{filename}.json` | 文件路径、错误类别、详情 |

---

## Key Design Decisions

1. **预订文档与设施图像的并行处理** — Reservation Extractor 和 Facility Inspector 独立运行。用 Map State 并行化
2. **Cross-Region Textract** — 在 ap-northeast-1 中 Textract 的部分功能受限，因此使用 us-east-1
3. **多语言自动检测** — 用 Comprehend 检测文档语言，自动选择 Textract 提示 + 合适的 Comprehend 模型
4. **清洁度评分** — 用 Bedrock 解释 Rekognition 标签，转换为 0–100 的数值评分
5. **错误隔离** — 文档提取失败单独记录，不会使整个批处理停止
6. **基于轮询** — S3 AP 没有事件通知，因此通过 EventBridge Scheduler 每日运行

---

## AWS Services Used

| 服务 | 职责 |
|---------|------|
| FSx for ONTAP | 预订文档和巡检图像的存储 |
| S3 Access Points | 对 ONTAP 卷的无服务器访问 |
| EventBridge Scheduler | 每日触发 |
| Step Functions | 工作流编排 |
| Lambda | 计算（Discovery, Reservation Extractor, Facility Inspector, Report） |
| Amazon Textract | 文档解析与文本提取（Cross-Region us-east-1） |
| Amazon Comprehend | 实体提取与语言检测 |
| Amazon Rekognition | 设施状态图像分析 |
| Amazon Bedrock | 生成维护建议 |
| SNS | 严重损坏警报通知 |
| Secrets Manager | ONTAP REST API 凭证管理 |
| CloudWatch + X-Ray | 可观测性 |
