# UC26: 房地产 — 物业图像分析 / 合同提取架构

🌐 **Language / 言語**: [日本語](architecture.md) | [English](architecture.en.md) | [한국어](architecture.ko.md) | 简体中文 | [繁體中文](architecture.zh-TW.md) | [Français](architecture.fr.md) | [Deutsch](architecture.de.md) | [Español](architecture.es.md)

## End-to-End Architecture (Input → Output)

---

## Architecture Diagram

```mermaid
flowchart TB
    subgraph INPUT["📥 Input — FSx for ONTAP"]
        DATA["业务数据<br/>FSx for ONTAP 卷上的文件"]
    end

    subgraph S3AP["🔗 S3 Access Point"]
        ALIAS["S3 AP Alias<br/>ListObjectsV2 / GetObject"]
    end

    subgraph TRIGGER["⏰ Trigger"]
        EB["EventBridge Scheduler<br/>cron(0 0 * * ? *) — 每天 00:00 UTC"]
    end

    subgraph SFN["⚙️ Step Functions Workflow"]
        DISC["1⃣ Discovery Lambda<br/>• 在 VPC 内运行<br/>• 文件检测与分类<br/>• 生成 Manifest"]
        PROC["2⃣ Processing Lambda(s)<br/>• 调用 AI/ML 服务<br/>• 数据提取与分析<br/>• Rekognition, Textract, Comprehend, Bedrock"]
        RL["3⃣ Report Lambda<br/>• 生成报告<br/>• 发送 CloudWatch EMF Metrics<br/>• SNS 通知"]
    end

    subgraph OUTPUT["📤 Output — S3 Bucket"]
        REPORTS["reports/{date}/summary.json<br/>分析结果报告"]
        ERROUT["errors/{date}/{filename}.json<br/>错误记录"]
    end

    subgraph NOTIFY["📧 Notification"]
        SNS["Amazon SNS<br/>Email<br/>（警报通知）"]
    end

    DATA --> ALIAS
    ALIAS --> DISC
    EB --> SFN
    DISC --> PROC
    PROC --> RL
    RL --> REPORTS
    RL --> ERROUT
    RL --> SNS
```

---

## Key Design Decisions

1. **错误隔离** — 单个文件处理失败不会阻碍其他文件的处理
2. **Exponential Backoff** — 对 AI/ML 服务的重试统一由 shared/retry_handler.py 管理
3. **基于轮询** — S3 AP 没有事件通知，因此通过 EventBridge Scheduler 每日运行
4. **Cross-Region 支持** — Textract 在 us-east-1 调用
5. **Idempotency** — 设计为重复处理同一文件时不会产生重复记录

---

## AWS Services Used

| 服务 | 职责 |
|---------|------|
| FSx for ONTAP | 文件存储 |
| S3 Access Points | 对 ONTAP 卷的无服务器访问 |
| EventBridge Scheduler | 每日触发 |
| Step Functions | 工作流编排 |
| Lambda | 计算（Discovery, Property Analyzer, Contract Extractor, Report） |
| Amazon Rekognition | AI/ML 处理 |
| Amazon Textract | AI/ML 处理 |
| Amazon Comprehend | AI/ML 处理 |
| Amazon Bedrock | AI/ML 处理 |
| SNS | 警报通知 |
| Secrets Manager | ONTAP REST API 凭证管理 |
| CloudWatch + X-Ray | 可观测性 |
