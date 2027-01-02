# UC26: 부동산 — 물건 이미지 분석 / 계약서 추출 아키텍처

🌐 **Language / 言語**: [日本語](architecture.md) | [English](architecture.en.md) | 한국어 | [简体中文](architecture.zh-CN.md) | [繁體中文](architecture.zh-TW.md) | [Français](architecture.fr.md) | [Deutsch](architecture.de.md) | [Español](architecture.es.md)

## End-to-End Architecture (Input → Output)

---

## Architecture Diagram

```mermaid
flowchart TB
    subgraph INPUT["📥 Input — FSx for ONTAP"]
        DATA["업무 데이터<br/>FSx for ONTAP 볼륨 상의 파일"]
    end

    subgraph S3AP["🔗 S3 Access Point"]
        ALIAS["S3 AP Alias<br/>ListObjectsV2 / GetObject"]
    end

    subgraph TRIGGER["⏰ Trigger"]
        EB["EventBridge Scheduler<br/>cron(0 0 * * ? *) — 매일 00:00 UTC"]
    end

    subgraph SFN["⚙️ Step Functions Workflow"]
        DISC["1⃣ Discovery Lambda<br/>• VPC 내 실행<br/>• 파일 탐지·분류<br/>• Manifest 생성"]
        PROC["2⃣ Processing Lambda(s)<br/>• AI/ML 서비스 호출<br/>• 데이터 추출·분석<br/>• Rekognition, Textract, Comprehend, Bedrock"]
        RL["3⃣ Report Lambda<br/>• 보고서 생성<br/>• CloudWatch EMF Metrics 전송<br/>• SNS 알림"]
    end

    subgraph OUTPUT["📤 Output — S3 Bucket"]
        REPORTS["reports/{date}/summary.json<br/>분석 결과 보고서"]
        ERROUT["errors/{date}/{filename}.json<br/>오류 기록"]
    end

    subgraph NOTIFY["📧 Notification"]
        SNS["Amazon SNS<br/>Email<br/>(알림 통지)"]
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

1. **오류 격리** — 파일 1개의 처리 실패가 다른 파일의 처리를 막지 않는다
2. **Exponential Backoff** — AI/ML 서비스에 대한 재시도는 shared/retry_handler.py에서 일괄 관리한다
3. **폴링 기반** — S3 AP에는 이벤트 알림이 없으므로 EventBridge Scheduler로 매일 실행한다
4. **Cross-Region 대응** — Textract는 us-east-1에서 호출한다
5. **Idempotency** — 같은 파일을 다시 처리해도 중복 레코드가 생기지 않도록 설계

---

## AWS Services Used

| 서비스 | 역할 |
|---------|------|
| FSx for ONTAP | 파일 스토리지 |
| S3 Access Points | ONTAP 볼륨에 대한 서버리스 접근 |
| EventBridge Scheduler | 일일 트리거 |
| Step Functions | 워크플로 오케스트레이션 |
| Lambda | 컴퓨트(Discovery, Property Analyzer, Contract Extractor, Report) |
| Amazon Rekognition | AI/ML 처리 |
| Amazon Textract | AI/ML 처리 |
| Amazon Comprehend | AI/ML 처리 |
| Amazon Bedrock | AI/ML 처리 |
| SNS | 알림 통지 |
| Secrets Manager | ONTAP REST API 자격 증명 관리 |
| CloudWatch + X-Ray | 관측성 |
