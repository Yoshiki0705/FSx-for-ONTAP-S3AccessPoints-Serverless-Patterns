# 여행·환대 — 예약 문서 처리 / 시설 점검 이미지 분석 Demo Guide

🌐 **Language / 言語**: [日本語](demo-guide.md) | [English](demo-guide.en.md) | 한국어 | [简体中文](demo-guide.zh-CN.md) | [繁體中文](demo-guide.zh-TW.md) | [Français](demo-guide.fr.md) | [Deutsch](demo-guide.de.md) | [Español](demo-guide.es.md)

## Executive Summary

이 데모에서는 호텔·료칸의 예약 문서와 시설 점검 이미지의 자동 분석 파이프라인을 시연한다. Textract/Comprehend를 통한 예약 데이터 추출과 Rekognition/Bedrock을 통한 시설 상태 분석으로 운영 효율화와 시설 품질 유지를 자동화한다.

**데모의 핵심 메시지**: 예약 문서를 AI가 자동으로 분석하여 구조화 데이터를 추출하고, 시설 점검 이미지에서 상태 점수화와 유지보수 권장 사항을 자동 생성한다.

**예상 소요 시간**: 3~5분

---

## Target Audience & Persona

| 항목 | 상세 |
|------|------|
| **직책** | 호텔 체인 운영 매니저 / 시설 관리 책임자 |
| **일상 업무** | 예약 관리, 시설 점검, 유지보수 계획, 품질 관리 |
| **과제** | 대량의 예약 문서의 수작업 처리와 시설 상태의 정량적 파악 |
| **기대하는 성과** | 문서 처리 시간 단축과 시설 품질의 가시화 |

---

## Demo Scenario: 예약 문서 처리와 시설 상태 분석의 자동화

### 워크플로 전체 그림

```
예약 문서 / 시설 이미지  →  자동 탐지  →  데이터 추출 / 상태 분석  →  보고서 생성
 (FSx for ONTAP)           S3 AP      Textract / Rekognition    S3 + SNS
```

---

## 단계별 배포 및 검증 절차

### Step 1: 사전 요구 사항 확인

```bash
aws --version          # AWS CLI v2
sam --version          # SAM CLI
python3 --version      # Python 3.9+
aws sts get-caller-identity
```

### Step 2: 리포지토리 복제와 디렉터리 이동

```bash
git clone https://github.com/Yoshiki0705/FSx-for-ONTAP-S3AccessPoints-Serverless-Patterns.git fsxn-s3ap-serverless-patterns
cd fsxn-s3ap-serverless-patterns/solutions/industry/travel-document-processing
```

### Step 3: 테스트용 샘플 데이터 배치

FSx for ONTAP 볼륨에 다음 구조로 샘플 데이터를 배치:

```
/reservations/
  2026/06/booking-confirmation-001.pdf    # 예약 확인서
  2026/06/cancellation-notice-002.pdf     # 취소 통지
  2026/06/guest-correspondence-003.pdf    # 투숙객 응대 문서
/inspections/
  2026/06/room-101-bathroom.jpg           # 객실 점검 이미지
  2026/06/lobby-entrance.png              # 공용부 점검 이미지
  2026/06/exterior-wall-north.tiff        # 외관 점검 이미지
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
# 전제: AWS SAM CLI가 필요합니다. sam build가 코드와 공유 레이어를 자동으로 패키징합니다.
sam build

cp samconfig.toml.example samconfig.toml
# samconfig.toml 편집

sam deploy \
  --stack-name fsxn-travel-demo \
  --parameter-overrides \
    S3AccessPointAlias=<your-s3ap-alias> \
    S3AccessPointName=<your-s3ap-name> \
    VpcId=<your-vpc-id> \
    PrivateSubnetIds=<subnet-1>,<subnet-2> \
    NotificationEmail=<your-email@example.com> \
  --capabilities CAPABILITY_IAM CAPABILITY_AUTO_EXPAND \
  --region ap-northeast-1
```

### Step 5: 워크플로 수동 실행

```bash
STATE_MACHINE_ARN=$(aws cloudformation describe-stacks \
  --stack-name fsxn-travel-demo \
  --query "Stacks[0].Outputs[?OutputKey=='WorkflowStateMachineArn'].OutputValue" \
  --output text --region ap-northeast-1)

EXECUTION_ARN=$(aws stepfunctions start-execution \
  --state-machine-arn $STATE_MACHINE_ARN \
  --region ap-northeast-1 --query "executionArn" --output text)
```

### Step 6: 출력 결과 확인

```bash
OUTPUT_BUCKET=$(aws cloudformation describe-stacks \
  --stack-name fsxn-travel-demo \
  --query "Stacks[0].Outputs[?OutputKey=='OutputBucketName'].OutputValue" \
  --output text --region ap-northeast-1)

TODAY=$(date +%Y-%m-%d)
aws s3 ls s3://${OUTPUT_BUCKET}/reports/${TODAY}/ --region ap-northeast-1

# 예약 처리 요약 확인
aws s3 cp s3://${OUTPUT_BUCKET}/reports/${TODAY}/reservation-summary.json \
  - --region ap-northeast-1 | python3 -m json.tool

# 시설 상태 보고서 확인
aws s3 cp s3://${OUTPUT_BUCKET}/reports/${TODAY}/facility-condition.json \
  - --region ap-northeast-1 | python3 -m json.tool
```

---

## 검증 체크리스트

| 확인 항목 | 확인 방법 | 기대 결과 |
|------------|---------|--------------|
| 예약 문서 탐지 | Step Functions 로그 | Discovery가 문서 파일 수를 반환 |
| 데이터 추출 | reservation-summary.json | 투숙객 이름, 날짜, 객실 유형, 금액이 포함된다 |
| 다국어 대응 | 영어 문서로 테스트 | 언어 탐지 + 적절한 모델 선택 |
| 시설 상태 분석 | facility-condition.json | 청결도 점수(0–100)가 포함된다 |
| 유지보수 권장 | facility-condition.json | Bedrock이 생성한 권장 사항이 포함된다 |
| 오류 처리 | errors/ 디렉터리 | 추출에 실패한 문서의 오류 기록 |

---

## 문제 해결

| 증상 | 원인 | 해결책 |
|------|------|--------|
| Discovery Lambda 타임아웃 | S3 AP 접근 실패 | NetworkOrigin 설정 확인 |
| Textract 오류 | Cross-Region 설정 미비 | us-east-1 연결 설정 확인 |
| 언어 탐지 실패 | 스캔 품질 불량 | 고해상도 스캔 권장 |
| `AccessDenied` | IAM 정책 ARN 형식 오류 | `arn:aws:s3:{region}:{account}:accesspoint/{name}` 형식 확인 |

> 배포나 실행에서 문제가 발생하면 공통 [배포 가이드](../../../../docs/en/deployment-guide.md#troubleshooting)를 참조하십시오.
> 일반적인 배포 오류와 함께 "실행은 성공했지만 결과가 비어 있는" 증상을 증상별로 정리해 두었습니다.

---

## 정리

```bash
aws s3 rm s3://${OUTPUT_BUCKET} --recursive --region ap-northeast-1
aws cloudformation delete-stack --stack-name fsxn-travel-demo --region ap-northeast-1
aws cloudformation wait stack-delete-complete --stack-name fsxn-travel-demo --region ap-northeast-1
```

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


![Step Functions Graph View (SUCCEEDED)](../../../../docs/screenshots/masked/uc20-demo/step-functions-graph-view.png)

## 촬영 가이드

### 사전 준비

```bash
# Lambda 패키지 생성
cd solutions/industry/travel-document-processing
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

