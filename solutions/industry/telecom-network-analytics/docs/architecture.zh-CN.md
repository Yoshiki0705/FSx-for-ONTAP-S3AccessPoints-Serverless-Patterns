# UC18: 通信 / 网络分析 — CDR/网络日志异常检测与合规报告

🌐 **Language / 言語**: [日本語](architecture.md) | [English](architecture.en.md) | [한국어](architecture.ko.md) | 简体中文 | [繁體中文](architecture.zh-TW.md) | [Français](architecture.fr.md) | [Deutsch](architecture.de.md) | [Español](architecture.es.md)

## End-to-End Architecture (Input → Output)

---

## Architecture Diagram

```mermaid
flowchart TB
    subgraph INPUT["📥 Input — FSx for ONTAP"]
        DATA["通信数据<br/>.csv/.asn1/.parquet（CDR 文件）<br/>syslog / SNMP trap（网络设备日志）"]
    end

    subgraph S3AP["🔗 S3 Access Point"]
        ALIAS["S3 AP Alias<br/>ListObjectsV2 / GetObject"]
    end

    subgraph TRIGGER["⏰ Trigger"]
        EB["EventBridge Scheduler<br/>cron(0 0 * * ? *) — 每天 00:00 UTC"]
    end

    subgraph SFN["⚙️ Step Functions Workflow"]
        DISC["1⃣ Discovery Lambda<br/>• 在 VPC 内运行<br/>• 检测 CDR/syslog 文件<br/>• 应用后缀过滤<br/>• 生成 Manifest"]
        CA["2⃣ CDR Analyzer Lambda<br/>• 通过 S3 AP 获取 CDR<br/>• 提取通话元数据<br/>（主叫 ID、被叫 ID、通话时长、时间戳、基站 ID）<br/>• Athena 流量统计查询<br/>（各时段通话量、平均通话时长、峰值并发连接数）"]
        LA["3⃣ Log Analyzer Lambda<br/>• Syslog RFC 5424 解析<br/>• SNMP trap 分析<br/>• 设备故障检测<br/>（link-down、硬件错误、进程崩溃）<br/>• 容量阈值超限检测（默认 80%）"]
        AD["4⃣ Anomaly Detector Lambda<br/>• Bedrock InvokeModel<br/>• 与 7 天滚动基线比较<br/>• 标记超过 3σ 的异常<br/>• 异常评分"]
        RL["5⃣ Report Lambda<br/>• 生成每日网络健康摘要<br/>• 生成异常警报报告<br/>• S3 输出（reports/daily/{YYYY-MM-DD}/）<br/>• SNS 通知<br/>• 发送 CloudWatch EMF Metrics"]
    end

    subgraph OUTPUT["📤 Output — S3 Bucket"]
        CDROUT["reports/daily/{YYYY-MM-DD}/cdr-stats.json<br/>CDR 流量统计"]
        LOGOUT["reports/daily/{YYYY-MM-DD}/log-analysis.json<br/>设备故障分析结果"]
        ANOMOUT["reports/daily/{YYYY-MM-DD}/anomalies.json<br/>异常检测结果"]
        ERROUT["errors/cdr/{filename}.json<br/>CDR 解析错误记录"]
    end

    subgraph NOTIFY["📧 Notification"]
        SNS["Amazon SNS<br/>Email / Slack<br/>（严重异常与设备故障警报）"]
    end

    DATA --> ALIAS
    ALIAS --> DISC
    EB --> SFN
    DISC --> CA
    DISC --> LA
    CA --> AD
    LA --> AD
    AD --> RL
    CA --> CDROUT
    LA --> LOGOUT
    AD --> ANOMOUT
    RL --> ERROUT
    RL --> SNS
```

---

## Data Flow Detail

### Input
| 项目 | 说明 |
|------|------|
| **来源** | FSx for ONTAP 卷 |
| **文件类型** | .csv / .asn1 / .parquet（CDR）、syslog 文本（网络设备日志） |
| **访问方式** | S3 Access Point（ListObjectsV2 + GetObject） |
| **读取策略** | 后缀过滤（最多 20 个模式，默认：`.csv,.asn1,.parquet`） |

### Processing
| 步骤 | 服务 | 处理内容 |
|---------|---------|---------|
| Discovery | Lambda (VPC) | 检测 CDR/syslog 文件、生成 Manifest |
| CDR Analyzer | Lambda + Athena | CDR 解析、通话元数据提取、流量统计汇总 |
| Log Analyzer | Lambda | Syslog RFC 5424 解析、SNMP 分析、设备故障检测 |
| Anomaly Detector | Lambda + Bedrock | 7 天基线比较、3σ 异常检测 |
| Report | Lambda | 生成每日报告、SNS 警报 |

### Output
| 产出物 | 格式 | 说明 |
|--------------|---------|------|
| CDR 流量统计 | `reports/daily/{YYYY-MM-DD}/cdr-stats.json` | 各时段通话量、平均通话时长、峰值并发连接数 |
| 设备故障分析 | `reports/daily/{YYYY-MM-DD}/log-analysis.json` | 故障事件列表（类型、设备 ID、时间戳） |
| 异常检测结果 | `reports/daily/{YYYY-MM-DD}/anomalies.json` | 异常指标列表（评分、阈值、建议处理） |
| 网络健康报告 | `reports/daily/{YYYY-MM-DD}/network-health.json` | 每日摘要（成功数、错误数、严重程度分布） |
| CDR 解析错误 | `errors/cdr/{filename}.json` | 文件路径、错误类别、错误详情 |
| SNS 通知 | Email | 严重异常与设备故障警报 |

---

## Key Design Decisions

1. **CDR 与 syslog 的并行处理** — CDR 分析和日志分析可以独立运行。用 Step Functions 的 Map State 并行化以提升吞吐量
2. **用 Athena 做大规模 CDR 汇总** — 用无服务器 SQL 高效汇总大量 CDR 记录，无需在 Lambda 内做内存处理
3. **7 天滚动基线** — 考虑星期特性的统计异常检测。区分短期尖峰和真正的异常
4. **以 3σ 阈值标记异常** — 只检测统计上显著的异常。把误检降到最低，减轻运维人员负担
5. **错误隔离** — CDR 解析失败记录到 `errors/cdr/`，不会使整个批处理停止
6. **基于轮询** — S3 AP 没有事件通知，因此通过 EventBridge Scheduler 每日运行

---

## AWS Services Used

| 服务 | 职责 |
|---------|------|
| FSx for ONTAP | CDR/网络日志的存储 |
| S3 Access Points | 对 ONTAP 卷的无服务器访问 |
| EventBridge Scheduler | 每日触发（00:00 UTC） |
| Step Functions | 工作流编排（并行 Map State） |
| Lambda | 计算（Discovery, CDR Analyzer, Log Analyzer, Anomaly Detector, Report） |
| Amazon Athena | CDR 流量统计 SQL 查询 |
| Amazon Bedrock | 异常检测推理（Claude / Nova） |
| SNS | 严重异常与设备故障警报通知 |
| Secrets Manager | ONTAP REST API 凭证管理 |
| CloudWatch + X-Ray | 可观测性（EMF Metrics、追踪） |
