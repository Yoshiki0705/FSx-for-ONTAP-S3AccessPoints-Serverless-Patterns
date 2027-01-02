# UC20: 여행·환대 — 예약 문서 처리 / 시설 점검 이미지 분석 아키텍처

🌐 **Language / 言語**: [日本語](architecture.md) | [English](architecture.en.md) | 한국어 | [简体中文](architecture.zh-CN.md) | [繁體中文](architecture.zh-TW.md) | [Français](architecture.fr.md) | [Deutsch](architecture.de.md) | [Español](architecture.es.md)

## End-to-End Architecture (Input → Output)

---

## Architecture Diagram

```mermaid
flowchart TB
    subgraph INPUT["📥 Input — FSx for ONTAP"]
        DATA["여행·환대 데이터<br/>.pdf/.jpg/.png/.tiff (예약 문서 / 시설 점검 이미지)<br/>예약 확인서, 취소 통지, 투숙객 응대 문서<br/>시설 점검 사진(객실, 공용부, 외관)"]
    end

    subgraph S3AP["🔗 S3 Access Point"]
        ALIAS["S3 AP Alias<br/>ListObjectsV2 / GetObject"]
    end

    subgraph TRIGGER["⏰ Trigger"]
        EB["EventBridge Scheduler<br/>cron(0 0 * * ? *) — 매일 00:00 UTC"]
    end

    subgraph SFN["⚙️ Step Functions Workflow"]
        DISC["1⃣ Discovery Lambda<br/>• VPC 내 실행<br/>• 예약 문서 / 시설 점검 이미지 탐지<br/>• 경로 패턴 필터 적용<br/>• Manifest 생성"]
        RE["2⃣ Reservation Extractor Lambda<br/>• S3 AP를 통해 문서 가져오기<br/>• Textract AnalyzeDocument (Cross-Region us-east-1)<br/>• 언어 탐지 → Textract 힌트 설정<br/>• Comprehend 엔터티 추출<br/>(투숙객 이름, 날짜, 객실 유형, 금액)"]
        FI["3⃣ Facility Inspector Lambda<br/>• S3 AP를 통해 이미지 가져오기<br/>• Rekognition DetectLabels<br/>(손상 탐지, 청결도 점수화 0–100)<br/>• Bedrock InvokeModel<br/>(유지보수 권장 사항 생성)"]
        RL["4⃣ Report Lambda<br/>• 시설 상태 추세 보고서 생성<br/>• 예약 처리 요약 생성<br/>• JSON + 사람이 읽을 수 있는 형식으로 출력<br/>• CloudWatch EMF Metrics 전송"]
    end

    subgraph OUTPUT["📤 Output — S3 Bucket"]
        RESOUT["reports/{date}/reservation-summary.json<br/>예약 처리 요약"]
        FACOUT["reports/{date}/facility-condition.json<br/>시설 상태 분석 결과"]
        TRDOUT["reports/{date}/facility-trend.json<br/>시설 상태 추세 보고서"]
        ERROUT["errors/{date}/{filename}.json<br/>추출 오류 기록"]
    end

    subgraph NOTIFY["📧 Notification"]
        SNS["Amazon SNS<br/>Email<br/>(중대한 시설 손상 알림)"]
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
| 항목 | 설명 |
|------|------|
| **소스** | FSx for ONTAP 볼륨 |
| **파일 종류** | PDF, 스캔 이미지(예약 문서), JPEG/PNG/TIFF(시설 점검 이미지) |
| **접근 방법** | S3 Access Point(ListObjectsV2 + GetObject) |
| **읽기 전략** | 경로 패턴 + 확장자 필터 |

### Processing
| 단계 | 서비스 | 처리 내용 |
|---------|---------|---------|
| Discovery | Lambda (VPC) | 예약 문서·시설 점검 이미지 탐지, Manifest 생성 |
| Reservation Extractor | Lambda + Textract (Cross-Region) + Comprehend | 예약 데이터 구조화 추출(다국어 대응) |
| Facility Inspector | Lambda + Rekognition + Bedrock | 시설 상태 분석 + 유지보수 권장 사항 |
| Report | Lambda | 추세 보고서 + 요약 생성 |

### Output
| 산출물 | 형식 | 설명 |
|--------------|---------|------|
| 예약 처리 요약 | `reports/{date}/reservation-summary.json` | 투숙객 이름, 날짜, 객실 유형, 금액 |
| 시설 상태 분석 | `reports/{date}/facility-condition.json` | 손상 탐지 결과, 청결도 점수(0–100) |
| 시설 상태 추세 | `reports/{date}/facility-trend.json` | 시간 경과에 따른 변화 분석, 유지보수 권장 사항 |
| 추출 오류 | `errors/{date}/{filename}.json` | 파일 경로, 오류 분류, 상세 |

---

## Key Design Decisions

1. **예약 문서와 시설 이미지의 병렬 처리** — Reservation Extractor와 Facility Inspector는 독립 실행. Map State로 병렬화
2. **Cross-Region Textract** — ap-northeast-1에서는 Textract의 일부 기능이 제한되므로 us-east-1을 사용
3. **다국어 자동 탐지** — 문서 언어를 Comprehend로 탐지하고, Textract 힌트 + 적절한 Comprehend 모델을 자동 선택
4. **청결도 점수화** — Rekognition 레이블을 Bedrock으로 해석하여 0–100의 수치 점수로 변환
5. **오류 격리** — 문서 추출 실패는 개별 기록하고 배치 전체를 멈추지 않는다
6. **폴링 기반** — S3 AP에는 이벤트 알림이 없으므로 EventBridge Scheduler로 매일 실행한다

---

## AWS Services Used

| 서비스 | 역할 |
|---------|------|
| FSx for ONTAP | 예약 문서·점검 이미지의 스토리지 |
| S3 Access Points | ONTAP 볼륨에 대한 서버리스 접근 |
| EventBridge Scheduler | 일일 트리거 |
| Step Functions | 워크플로 오케스트레이션 |
| Lambda | 컴퓨트(Discovery, Reservation Extractor, Facility Inspector, Report) |
| Amazon Textract | 문서 분석·텍스트 추출(Cross-Region us-east-1) |
| Amazon Comprehend | 엔터티 추출·언어 탐지 |
| Amazon Rekognition | 시설 상태 이미지 분석 |
| Amazon Bedrock | 유지보수 권장 사항 생성 |
| SNS | 중대한 손상 알림 통지 |
| Secrets Manager | ONTAP REST API 자격 증명 관리 |
| CloudWatch + X-Ray | 관측성 |
