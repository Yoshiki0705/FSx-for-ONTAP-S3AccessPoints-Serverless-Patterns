# 통신 네트워크 분석 — CDR/네트워크 로그 이상 탐지 Demo Guide

🌐 **Language / 言語**: [日本語](demo-guide.md) | [English](demo-guide.en.md) | 한국어 | [简体中文](demo-guide.zh-CN.md) | [繁體中文](demo-guide.zh-TW.md) | [Français](demo-guide.fr.md) | [Deutsch](demo-guide.de.md) | [Español](demo-guide.es.md)

## Executive Summary

이 데모에서는 CDR(통화 상세 기록)과 네트워크 장비 로그의 자동 분석 파이프라인을 시연한다. Athena를 통한 트래픽 통계와 Bedrock을 통한 이상 탐지로 네트워크 장애의 조기 발견과 컴플라이언스 보고서를 자동화한다.

**데모의 핵심 메시지**: CDR/네트워크 로그를 AI가 자동 분석하여 이상을 실시간으로 탐지하고 일일 보고서를 자동 생성한다.

**예상 소요 시간**: 3~5분

---

## Target Audience & Persona

| 항목 | 상세 |
|------|------|
| **직책** | 네트워크 운영 엔지니어 / NOC 오퍼레이터 |
| **일상 업무** | 네트워크 모니터링, 장애 대응, 트래픽 분석, 컴플라이언스 보고서 작성 |
| **과제** | 대량의 CDR/로그에서 이상을 조기에 발견하고 규제 당국에 대한 보고서를 자동화하고 싶다 |
| **기대하는 성과** | MTTR(평균 복구 시간) 단축과 보고서 작성 공수 절감 |

### Persona: 다나카 씨(네트워크 운영 엔지니어)

- 매일 수백만 건의 CDR과 대량의 syslog를 처리
- "이상을 시스템이 자동 탐지하여 중요한 알림만 확인하고 싶다"
- 매월 규제 당국에 제출하는 네트워크 품질 보고서를 자동화하고 싶다

---

## Demo Scenario: 통신 네트워크의 이상 탐지와 보고서 자동화

### 워크플로 전체 그림

```
CDR / 네트워크 로그  →  자동 탐지  →  통계 분석 / 이상 탐지  →  일일 보고서
 (FSx for ONTAP)              S3 AP        Athena / Bedrock        S3 + SNS 알림
```

---

## 단계별 배포 및 검증 절차

### Step 1: 사전 요구 사항 확인

```bash
# AWS CLI 버전 확인
aws --version   # v2.x 필수

# SAM CLI 버전 확인
sam --version   # 1.x 이상

# Python 버전 확인
python3 --version  # 3.9 이상

# AWS 자격 증명 확인
aws sts get-caller-identity
```

### Step 2: 리포지토리 복제와 디렉터리 이동

```bash
git clone https://github.com/Yoshiki0705/FSx-for-ONTAP-S3AccessPoints-Serverless-Patterns.git fsxn-s3ap-serverless-patterns
cd fsxn-s3ap-serverless-patterns/solutions/industry/telecom-network-analytics
```

### Step 3: 테스트용 샘플 데이터 배치

FSx for ONTAP 볼륨에 다음 구조로 샘플 데이터를 배치합니다:

```
/cdr/
  2026/06/02/morning.csv       # CDR 파일(CSV 형식)
  2026/06/02/afternoon.csv
  2026/06/02/evening.parquet   # CDR 파일(Parquet 형식)
/syslog/
  2026/06/02/router01.log      # Syslog RFC 5424 형식
  2026/06/02/switch01.log
```

**CDR 샘플 데이터(CSV 형식)**:
```csv
caller_id,callee_id,duration_sec,timestamp,cell_tower_id
09012345678,09098765432,120,2026-06-02T09:15:30Z,TOWER-001
09087654321,09011112222,45,2026-06-02T09:16:00Z,TOWER-002
```

**Syslog 샘플 데이터(RFC 5424 형식)**:
```
<34>1 2026-06-02T09:20:00Z router01 kernel - - link-down interface GigabitEthernet0/1
<165>1 2026-06-02T09:21:00Z switch01 system - - CPU utilization 85% exceeds threshold
```


**NFS 마운트와 파일 배치 예:**

```bash
# FSx for ONTAP NFS 마운트
sudo mount -t nfs <FSx-ONTAP-DATA-LIF-IP>:/vol1 /mnt/fsxn

# 샘플 데이터 배치
cp -r sample-data/* /mnt/fsxn/<prefix>/
```

### Step 4: SAM 빌드와 배포

```bash
# SAM 빌드
# 전제: AWS SAM CLI가 필요합니다. sam build가 코드와 공유 레이어를 자동으로 패키징합니다.
sam build

# 배포(samconfig.toml.example을 복사하여 편집)
cp samconfig.toml.example samconfig.toml
# samconfig.toml의 parameter_overrides 편집

# 또는 직접 배포
sam deploy \
  --stack-name fsxn-telecom-demo \
  --parameter-overrides \
    S3AccessPointAlias=<your-s3ap-alias> \
    S3AccessPointName=<your-s3ap-name> \
    VpcId=<your-vpc-id> \
    PrivateSubnetIds=<subnet-1>,<subnet-2> \
    NotificationEmail=<your-email@example.com> \
    CdrSuffixFilter=".csv,.asn1,.parquet" \
    AnomalyThresholdStdDev=3 \
    CapacityThresholdPercent=80 \
  --capabilities CAPABILITY_IAM CAPABILITY_AUTO_EXPAND \
  --region ap-northeast-1
```

### Step 5: 배포 확인

```bash
# 스택 상태 확인
aws cloudformation describe-stacks \
  --stack-name fsxn-telecom-demo \
  --query "Stacks[0].StackStatus" \
  --region ap-northeast-1

# Lambda 함수 목록 확인
aws lambda list-functions \
  --query "Functions[?contains(FunctionName, 'telecom')].FunctionName" \
  --region ap-northeast-1
```

### Step 6: 워크플로 수동 실행

```bash
# Step Functions ARN 가져오기
STATE_MACHINE_ARN=$(aws cloudformation describe-stacks \
  --stack-name fsxn-telecom-demo \
  --query "Stacks[0].Outputs[?OutputKey=='WorkflowStateMachineArn'].OutputValue" \
  --output text \
  --region ap-northeast-1)

# 워크플로 수동 실행
EXECUTION_ARN=$(aws stepfunctions start-execution \
  --state-machine-arn $STATE_MACHINE_ARN \
  --region ap-northeast-1 \
  --query "executionArn" \
  --output text)

echo "Execution ARN: $EXECUTION_ARN"
```

### Step 7: 실행 상태 모니터링

```bash
# 실행 상태 확인
aws stepfunctions describe-execution \
  --execution-arn $EXECUTION_ARN \
  --query "status" \
  --region ap-northeast-1

# 단계별 실행 이력 확인
aws stepfunctions get-execution-history \
  --execution-arn $EXECUTION_ARN \
  --region ap-northeast-1 \
  --output table
```

### Step 8: 출력 결과 확인

```bash
# 출력 버킷 이름 가져오기
OUTPUT_BUCKET=$(aws cloudformation describe-stacks \
  --stack-name fsxn-telecom-demo \
  --query "Stacks[0].Outputs[?OutputKey=='OutputBucketName'].OutputValue" \
  --output text \
  --region ap-northeast-1)

# 오늘 날짜로 보고서 확인
TODAY=$(date +%Y-%m-%d)
aws s3 ls s3://${OUTPUT_BUCKET}/reports/daily/${TODAY}/ --region ap-northeast-1

# CDR 트래픽 통계 확인
aws s3 cp \
  s3://${OUTPUT_BUCKET}/reports/daily/${TODAY}/cdr-stats.json \
  - --region ap-northeast-1 | python3 -m json.tool

# 이상 탐지 결과 확인
aws s3 cp \
  s3://${OUTPUT_BUCKET}/reports/daily/${TODAY}/anomalies.json \
  - --region ap-northeast-1 | python3 -m json.tool
```

### Step 9: CloudWatch 메트릭 확인

```bash
# 처리 통계 메트릭 확인
aws cloudwatch get-metric-statistics \
  --namespace FSxN-S3AP-Patterns \ # allow:naming
  --metric-name SuccessCount \
  --dimensions Name=UseCase,Value=telecom-network-analytics \
  --start-time $(date -v-1H +%Y-%m-%dT%H:%M:%S) \
  --end-time $(date +%Y-%m-%dT%H:%M:%S) \
  --period 3600 \
  --statistics Sum \
  --region ap-northeast-1
```

---

## 검증 체크리스트

| 확인 항목 | 확인 방법 | 기대 결과 |
|------------|---------|--------------|
| CDR 파일 탐지 | Step Functions 실행 로그 | Discovery 단계가 CDR 파일 수를 반환 |
| Athena 트래픽 통계 | S3 출력 버킷 확인 | `cdr-stats.json`이 생성되어 있다 |
| syslog 파싱 | Step Functions 실행 로그 | Log Analyzer 단계가 완료된다 |
| 이상 탐지 | `anomalies.json` 확인 | 이상 플래그가 붙은 레코드가 포함된다(테스트 데이터에 따라 다름) |
| 일일 보고서 | S3 버킷 확인 | `network-health.json`이 `reports/daily/{today}/`에 존재한다 |
| SNS 알림 | 메일 수신 확인 | 중대한 이상이 있을 때만 알림 메일이 도착한다 |

---

## 문제 해결

| 증상 | 원인 | 해결책 |
|------|------|--------|
| Discovery Lambda 타임아웃 | VPC 내에서 S3 AP로의 접근 실패 | NetworkOrigin 설정을 확인. Internet Origin AP인 경우 VPC 밖에서 실행하거나 NAT Gateway 경유가 필요 |
| CDR 파싱 오류 | 파일 형식이 예상과 다름 | `CdrSuffixFilter` 파라미터를 확인. `errors/cdr/`에 상세 오류가 기록된다 |
| Athena 쿼리 실패 | 워크그룹 설정 미비 | Athena 워크그룹과 쿼리 결과 버킷 설정을 확인 |
| Bedrock 호출 실패 | 모델 액세스 미허용 | Bedrock 콘솔에서 모델 액세스를 활성화 |
| S3 AP에서 `AccessDenied` | IAM 정책의 ARN 형식이 잘못됨 | `arn:aws:s3:{region}:{account}:accesspoint/{name}` 형식을 사용하는지 확인 |

> 배포나 실행에서 문제가 발생하면 공통 [배포 가이드](../../../../docs/en/deployment-guide.md#troubleshooting)를 참조하십시오.
> 일반적인 배포 오류와 함께 "실행은 성공했지만 결과가 비어 있는" 증상을 증상별로 정리해 두었습니다.

---

## Storyboard(5개 섹션 / 3~5분)

### Section 1: Problem Statement（0:00–0:45）

**내레이션 요지**:
> 매일 수백만 건의 CDR과 네트워크 로그가 쌓인다. 수작업 분석으로는 이상 탐지에 시간이 걸리고, 규제 당국에 제출하는 보고서 작성에도 공수가 든다.

**Key Visual**: CDR 파일 목록, syslog 파일 누적 현황

### Section 2: Data Discovery（0:45–1:30）

**내레이션 요지**:
> EventBridge Scheduler가 매일 00:00 UTC에 워크플로를 시작한다. Discovery Lambda가 S3 AP를 통해 CDR과 syslog 파일을 자동 탐지한다.

**Key Visual**: Step Functions 그래프, Discovery 단계의 실행 로그

### Section 3: Traffic Analysis（1:30–2:30）

**내레이션 요지**:
> CDR Analyzer가 Athena로 통화 통계를 집계한다. 시간대별 통화량, 평균 통화 시간, 피크 동시 접속 수를 산출한다.

**Key Visual**: Athena 쿼리 결과, 트래픽 통계 그래프

### Section 4: Anomaly Detection（2:30–3:45）

**내레이션 요지**:
> Bedrock이 7일간의 기준선과 비교하여 3σ를 초과하는 이상을 탐지한다. syslog에서 link-down이나 장비 장애 이벤트도 자동으로 탐지한다.

**Key Visual**: 이상 탐지 결과 JSON, 장비 장애 이벤트 목록

### Section 5: Daily Report（3:45–5:00）

**내레이션 요지**:
> Report Lambda가 일일 네트워크 상태 보고서를 자동 생성한다. S3에 저장하고, 중대한 이상이 있으면 SNS로 알림을 보낸다. 오퍼레이터는 확인하고 대응하기만 하면 된다.

**Key Visual**: 네트워크 상태 보고서 JSON, SNS 알림 메일

---

## 정리

```bash
# 출력 버킷의 데이터 삭제
aws s3 rm s3://${OUTPUT_BUCKET} --recursive --region ap-northeast-1

# 스택 삭제
aws cloudformation delete-stack \
  --stack-name fsxn-telecom-demo \
  --region ap-northeast-1

# 삭제 완료까지 대기
aws cloudformation wait stack-delete-complete \
  --stack-name fsxn-telecom-demo \
  --region ap-northeast-1

echo "정리 완료"
```

---

## Technical Notes

| 구성 요소 | 역할 |
|--------------|------|
| Step Functions | 워크플로 오케스트레이션(병렬 Map State) |
| Lambda (Discovery) | S3 AP에서 CDR/syslog 파일 탐지 |
| Lambda (CDR Analyzer) | CDR 파싱 + Athena 트래픽 통계 |
| Lambda (Log Analyzer) | Syslog RFC 5424 파싱 + 장비 장애 탐지 |
| Lambda (Anomaly Detector) | Bedrock을 통한 3σ 이상 탐지 |
| Lambda (Report) | 일일 보고서 생성 + SNS 알림 |

### 폴백

| 시나리오 | 대응 |
|---------|------|
| Athena 쿼리 실패 | exponential backoff로 3회 재시도 후 오류 기록 |
| Bedrock 추론 실패 | exponential backoff로 3회 재시도 후 SNS 알림 |
| CDR 파싱 실패 | `errors/cdr/`에 오류를 기록하고 나머지 파일을 계속 처리 |

---

*이 문서는 기술 프레젠테이션용 데모 영상 제작 가이드입니다.*
## 검증된 UI/UX 스크린샷

### 검증 상태

- ⏳ **E2E 검증**: 미실시(배포·실행 예정)
- 📸 **UI/UX 촬영**: 미실시(검증 후 촬영 예정)

### 권장 촬영 목록

다음 화면을 검증 시에 촬영할 예정입니다:

- Step Functions 워크플로 실행 성공 화면
- S3 출력 버킷의 디렉터리 구조
- AI/ML 처리 결과의 JSON 미리보기
- SNS 알림 메일
- CloudWatch 메트릭 대시보드

---


![Step Functions Graph View (SUCCEEDED)](../../../../docs/screenshots/masked/uc18-demo/step-functions-execution-succeeded.png)

## 촬영 가이드

### 사전 준비

```bash
# Lambda 패키지 생성
cd solutions/industry/telecom-network-analytics
# 전제: AWS SAM CLI가 필요합니다. sam build가 코드와 공유 레이어를 자동으로 패키징합니다.
sam build

# 배포
sam deploy --guided
```

### 촬영 절차

1. **샘플 데이터 배치**: S3 AP를 통해 테스트 파일을 업로드
2. **워크플로 실행**: Step Functions를 수동 실행
3. **화면 촬영**:
   - Step Functions 실행 그래프(SUCCEEDED 상태)
   - S3 출력 버킷 전체 보기
   - AI 처리 결과 JSON 미리보기
   - SNS 알림 메일(수신 확인)
4. **마스킹 처리**: `python3 scripts/mask_uc_demos.py <stack-name>`로 자동 마스킹

### 마스킹 대상

- AWS 계정 ID(12자리)
- 리소스 ID(vpc-xxx, subnet-xxx 등)
- IP 주소
- 이메일 주소
- 브라우저의 사용자 이름 표시

> 자세한 내용은 [`docs/screenshots/MASK_GUIDE.md`](../../../../docs/screenshots/MASK_GUIDE.md)를 참조하십시오.

