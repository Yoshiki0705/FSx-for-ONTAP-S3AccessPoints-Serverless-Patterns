# 농업·식품 — 농지 항공 이미지 분석 / 이력 추적 문서 관리 Demo Guide

🌐 **Language / 言語**: [日本語](demo-guide.md) | [English](demo-guide.en.md) | 한국어 | [简体中文](demo-guide.zh-CN.md) | [繁體中文](demo-guide.zh-TW.md) | [Français](demo-guide.fr.md) | [Deutsch](demo-guide.de.md) | [Español](demo-guide.es.md)

## Executive Summary

이 데모에서는 농지 드론 이미지의 작물 이상 탐지와 이력 추적 문서의 자동 분류 파이프라인을 시연한다. Rekognition/Bedrock을 통한 식생 분석과 Textract/Comprehend를 통한 로트 정보 추출로 식품 안전 관리를 자동화한다.

**데모의 핵심 메시지**: 드론 이미지에서 작물의 이상을 AI가 자동 탐지하고, 이력 추적 문서를 로트별로 자동 분류·구조화한다.

**예상 소요 시간**: 3~5분

---

## Target Audience & Persona

| 항목 | 상세 |
|------|------|
| **직책** | 농업법인 품질관리부장 / 식품 제조사 이력 추적 담당 |
| **일상 업무** | 농지 모니터링, 산지 증명 관리, 이력 추적 문서 관리 |
| **과제** | 대량의 포장 이미지와 출하 문서의 수작업 관리, 산지 위장 위험의 조기 탐지 |
| **기대하는 성과** | 항공 이미지의 자동 분석과 이력 추적 문서의 디지털화 |

---

## 단계별 배포 및 검증 절차

### Step 1: 사전 요구 사항 확인

```bash
aws --version && sam --version && python3 --version
aws sts get-caller-identity
```

### Step 2: 리포지토리 복제와 디렉터리 이동

```bash
git clone https://github.com/Yoshiki0705/FSx-for-ONTAP-S3AccessPoints-Serverless-Patterns.git fsxn-s3ap-serverless-patterns
cd fsxn-s3ap-serverless-patterns/solutions/industry/agri-food-traceability
```

### Step 3: 테스트용 샘플 데이터 배치

```
/aerial/
  field-A/2026-06-01/drone-001.tiff   # GeoTIFF(GPS 메타데이터 포함)
  field-B/2026-06-01/drone-002.jpg    # JPEG with EXIF GPS
/traceability/
  harvest/lot-2026-001.pdf            # 수확 기록
  shipping/manifest-2026-001.pdf      # 출하 매니페스트
  inspection/cert-2026-001.pdf        # 검사 증명서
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

### Step 5: 워크플로 실행과 결과 확인

```bash
STATE_MACHINE_ARN=$(aws cloudformation describe-stacks \
  --stack-name fsxn-agri-demo \
  --query "Stacks[0].Outputs[?OutputKey=='WorkflowStateMachineArn'].OutputValue" \
  --output text --region ap-northeast-1)

aws stepfunctions start-execution --state-machine-arn $STATE_MACHINE_ARN --region ap-northeast-1
```

---

## 검증 체크리스트

| 확인 항목 | 기대 결과 |
|------------|--------------|
| 이미지 탐지 | GeoTIFF/JPEG 파일이 탐지된다 |
| 작물 이상 분석 | 신뢰도 ≥ 0.70인 이상이 분류된다 |
| 위치 정보 미검증 | GPS가 없는 이미지가 "location-unverified"가 된다 |
| 이력 추적 추출 | 로트 ID, 날짜, 산지가 추출된다 |
| 저신뢰도 문서 | < 0.80인 문서가 "review-required"가 된다 |
| 보고서 생성 | 120초 이내에 완료 |

---

## 정리

```bash
aws cloudformation delete-stack --stack-name fsxn-agri-demo --region ap-northeast-1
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


![Step Functions Graph View (SUCCEEDED)](../../../../docs/screenshots/masked/uc21-demo/step-functions-graph-view.png)

## 촬영 가이드

### 사전 준비

```bash
# Lambda 패키지 생성
cd solutions/industry/agri-food-traceability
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

---

## 관련 문서

> 배포나 실행에서 문제가 발생하면 공통 [배포 가이드](../../../../docs/en/deployment-guide.md#troubleshooting)를 참조하십시오.
> 일반적인 배포 오류와 함께 "실행은 성공했지만 결과가 비어 있는" 증상을 증상별로 정리해 두었습니다.
