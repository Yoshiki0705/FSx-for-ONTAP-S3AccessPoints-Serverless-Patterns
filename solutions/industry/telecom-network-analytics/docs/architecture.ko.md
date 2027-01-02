# UC18: 통신 / 네트워크 분석 — CDR/네트워크 로그 이상 탐지·컴플라이언스 보고서

🌐 **Language / 言語**: [日本語](architecture.md) | [English](architecture.en.md) | 한국어 | [简体中文](architecture.zh-CN.md) | [繁體中文](architecture.zh-TW.md) | [Français](architecture.fr.md) | [Deutsch](architecture.de.md) | [Español](architecture.es.md)

## End-to-End Architecture (Input → Output)

---

## Architecture Diagram

```mermaid
flowchart TB
    subgraph INPUT["📥 Input — FSx for ONTAP"]
        DATA["통신 데이터<br/>.csv/.asn1/.parquet (CDR 파일)<br/>syslog / SNMP 트랩 (네트워크 장비 로그)"]
    end

    subgraph S3AP["🔗 S3 Access Point"]
        ALIAS["S3 AP Alias<br/>ListObjectsV2 / GetObject"]
    end

    subgraph TRIGGER["⏰ Trigger"]
        EB["EventBridge Scheduler<br/>cron(0 0 * * ? *) — 매일 00:00 UTC"]
    end

    subgraph SFN["⚙️ Step Functions Workflow"]
        DISC["1⃣ Discovery Lambda<br/>• VPC 내 실행<br/>• CDR/syslog 파일 탐지<br/>• 접미사 필터 적용<br/>• Manifest 생성"]
        CA["2⃣ CDR Analyzer Lambda<br/>• S3 AP를 통해 CDR 가져오기<br/>• 통화 메타데이터 추출<br/>(발신자 ID, 수신자 ID, 통화 시간, 타임스탬프, 기지국 ID)<br/>• Athena 트래픽 통계 쿼리<br/>(시간대별 통화량, 평균 통화 시간, 피크 동시 접속 수)"]
        LA["3⃣ Log Analyzer Lambda<br/>• Syslog RFC 5424 파싱<br/>• SNMP 트랩 분석<br/>• 장비 장애 탐지<br/>(link-down, 하드웨어 오류, 프로세스 크래시)<br/>• 용량 임계값 초과 탐지(기본값 80%)"]
        AD["4⃣ Anomaly Detector Lambda<br/>• Bedrock InvokeModel<br/>• 7일 롤링 기준선과 비교<br/>• 3σ 초과 이상에 플래그 부여<br/>• 이상 점수화"]
        RL["5⃣ Report Lambda<br/>• 일일 네트워크 상태 요약 생성<br/>• 이상 알림 보고서 생성<br/>• S3 출력(reports/daily/{YYYY-MM-DD}/)<br/>• SNS 알림<br/>• CloudWatch EMF Metrics 전송"]
    end

    subgraph OUTPUT["📤 Output — S3 Bucket"]
        CDROUT["reports/daily/{YYYY-MM-DD}/cdr-stats.json<br/>CDR 트래픽 통계"]
        LOGOUT["reports/daily/{YYYY-MM-DD}/log-analysis.json<br/>장비 장애 분석 결과"]
        ANOMOUT["reports/daily/{YYYY-MM-DD}/anomalies.json<br/>이상 탐지 결과"]
        ERROUT["errors/cdr/{filename}.json<br/>CDR 파싱 오류 기록"]
    end

    subgraph NOTIFY["📧 Notification"]
        SNS["Amazon SNS<br/>Email / Slack<br/>(중대한 이상·장비 장애 알림)"]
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
| 항목 | 설명 |
|------|------|
| **소스** | FSx for ONTAP 볼륨 |
| **파일 종류** | .csv / .asn1 / .parquet (CDR), syslog 텍스트 (네트워크 장비 로그) |
| **접근 방법** | S3 Access Point(ListObjectsV2 + GetObject) |
| **읽기 전략** | 접미사 필터(최대 20개 패턴, 기본값: `.csv,.asn1,.parquet`) |

### Processing
| 단계 | 서비스 | 처리 내용 |
|---------|---------|---------|
| Discovery | Lambda (VPC) | CDR/syslog 파일 탐지, Manifest 생성 |
| CDR Analyzer | Lambda + Athena | CDR 파싱, 통화 메타데이터 추출, 트래픽 통계 집계 |
| Log Analyzer | Lambda | Syslog RFC 5424 파싱, SNMP 분석, 장비 장애 탐지 |
| Anomaly Detector | Lambda + Bedrock | 7일 기준선 비교, 3σ 이상 탐지 |
| Report | Lambda | 일일 보고서 생성, SNS 알림 |

### Output
| 산출물 | 형식 | 설명 |
|--------------|---------|------|
| CDR 트래픽 통계 | `reports/daily/{YYYY-MM-DD}/cdr-stats.json` | 시간대별 통화량, 평균 통화 시간, 피크 동시 접속 수 |
| 장비 장애 분석 | `reports/daily/{YYYY-MM-DD}/log-analysis.json` | 장애 이벤트 목록(유형, 장비 ID, 타임스탬프) |
| 이상 탐지 결과 | `reports/daily/{YYYY-MM-DD}/anomalies.json` | 이상 메트릭 목록(점수, 임계값, 권장 대응) |
| 네트워크 상태 보고서 | `reports/daily/{YYYY-MM-DD}/network-health.json` | 일일 요약(성공 건수, 오류 건수, 심각도 분포) |
| CDR 파싱 오류 | `errors/cdr/{filename}.json` | 파일 경로, 오류 분류, 오류 상세 |
| SNS 알림 | Email | 중대한 이상·장비 장애 알림 |

---

## Key Design Decisions

1. **CDR과 syslog의 병렬 처리** — CDR 분석과 로그 분석은 독립적으로 실행할 수 있다. Step Functions의 Map State로 병렬화하여 처리량 향상
2. **Athena를 통한 대규모 CDR 집계** — 대량의 CDR 레코드를 서버리스 SQL로 효율적으로 집계. Lambda 안에서의 인메모리 처리가 필요 없어진다
3. **7일 롤링 기준선** — 요일 특성을 고려한 통계적 이상 탐지. 단기 스파이크와 진짜 이상을 구별
4. **3σ 임계값에 의한 이상 플래그** — 통계적으로 유의한 이상만 탐지. 오탐을 최소화하고 오퍼레이터 부담을 줄인다
5. **오류 격리** — CDR 파싱 실패는 `errors/cdr/`에 기록하고 배치 전체를 멈추지 않는다
6. **폴링 기반** — S3 AP에는 이벤트 알림이 없으므로 EventBridge Scheduler로 매일 실행한다

---

## AWS Services Used

| 서비스 | 역할 |
|---------|------|
| FSx for ONTAP | CDR/네트워크 로그의 스토리지 |
| S3 Access Points | ONTAP 볼륨에 대한 서버리스 접근 |
| EventBridge Scheduler | 일일 트리거(00:00 UTC) |
| Step Functions | 워크플로 오케스트레이션(병렬 Map State) |
| Lambda | 컴퓨트(Discovery, CDR Analyzer, Log Analyzer, Anomaly Detector, Report) |
| Amazon Athena | CDR 트래픽 통계 SQL 쿼리 |
| Amazon Bedrock | 이상 탐지 추론(Claude / Nova) |
| SNS | 중대한 이상·장비 장애 알림 통지 |
| Secrets Manager | ONTAP REST API 자격 증명 관리 |
| CloudWatch + X-Ray | 관측성(EMF Metrics, 트레이싱) |
