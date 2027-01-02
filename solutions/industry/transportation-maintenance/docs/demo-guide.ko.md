# 운송·철도 — 설비 점검 이미지 분석 / 보수 보고서 관리 Demo Guide

🌐 **Language / 言語**: [日本語](demo-guide.md) | [English](demo-guide.en.md) | 한국어 | [简体中文](demo-guide.zh-CN.md) | [繁體中文](demo-guide.zh-TW.md) | [Français](demo-guide.fr.md) | [Deutsch](demo-guide.de.md) | [Español](demo-guide.es.md)

## Executive Summary

이 데모에서는 철도 설비의 점검 이미지에서 열화 지표를 자동으로 탐지하고, 안전 필수 인프라에 대한 낮은 임계값 탐지와 사람 검토 플래그 구조를 시연한다. 12개월 열화 추세에 기반한 보수 우선순위의 자동 랭킹도 소개한다.

**데모의 핵심 메시지**: AI가 점검 이미지에서 열화를 탐지하고 심각도를 분류한다. 안전 필수 인프라는 낮은 임계값 + 사람 검토 필수로 놓칠 위험을 최소화한다.

**예상 소요 시간**: 3~5분

---

## Target Audience & Persona

| 항목 | 상세 |
|------|------|
| **직책** | 철도회사 선로 보수 부문장 / 운송사업자 설비 관리 책임자 |
| **일상 업무** | 차량·선로의 정기 점검, 보수 보고서 관리, 장애 대응 |
| **과제** | 점검 이미지의 육안 확인에 시간이 걸린다, 보수 보고서 취합이 수작업이다 |
| **기대하는 성과** | 점검 이미지의 자동 이상 탐지와 보수 보고서의 구조화 |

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
cd fsxn-s3ap-serverless-patterns/solutions/industry/transportation-maintenance
```

### Step 3: 테스트용 샘플 데이터 배치

```
/inspections/
  route-A/2026-06-01/
    track-section-01.jpg         # 일반 선로(표준 임계값 80%)
    bridge-span-01.jpg           # 교량(안전 필수 임계값 60%)
    signal-unit-01.png           # 신호 설비(안전 필수 임계값 60%)
    rail-joint-01.tiff           # 레일 이음부(안전 필수 임계값 60%)
/maintenance-reports/
  2026/06/report-route-A.pdf     # 보수 보고서(PDF)
  2026/06/lifecycle-data.xlsx    # 수명 주기 데이터(Excel)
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

### Step 5: 워크플로 실행과 결과 확인

```bash
STATE_MACHINE_ARN=$(aws cloudformation describe-stacks \
  --stack-name fsxn-transport-demo \
  --query "Stacks[0].Outputs[?OutputKey=='WorkflowStateMachineArn'].OutputValue" \
  --output text --region ap-northeast-1)

aws stepfunctions start-execution --state-machine-arn $STATE_MACHINE_ARN --region ap-northeast-1
```

---

## 검증 체크리스트

| 확인 항목 | 기대 결과 |
|------------|--------------|
| 이미지 탐지 | 노선·날짜별로 이미지가 탐지된다 |
| 표준 임계값 탐지 | 일반 선로 이미지는 80% 임계값으로 탐지 |
| 안전 필수 임계값 탐지 | 교량/신호/레일 이음부는 60% 임계값으로 탐지 |
| 사람 검토 플래그 | < 90% 탐지에 `human_review_required: true` |
| 심각도 분류 | critical/major/minor/observation의 4단계 |
| 저해상도 표시 | < 1024×768 이미지에 `requires-reinspection` |
| 보수 보고서 추출 | 수리 이력·수명 주기 데이터가 구조화된다 |
| 우선순위 랭킹 | 심각도 × 부품 연식으로 정렬된 랭킹 |

---

## 문제 해결

| 증상 | 원인 | 해결책 |
|------|------|--------|
| Discovery 타임아웃 | S3 AP 접근 실패 | NetworkOrigin 설정 확인 |
| Rekognition 결과 없음 | 이미지 품질 불량 | 해상도·대비 확인 |
| Textract 실패 | Cross-Region 설정 미비 | us-east-1 연결 설정 확인 |
| `AccessDenied` | IAM ARN 형식 오류 | accesspoint ARN 형식 확인 |

> 배포나 실행에서 문제가 발생하면 공통 [배포 가이드](../../../../docs/en/deployment-guide.md#troubleshooting)를 참조하십시오.
> 일반적인 배포 오류와 함께 "실행은 성공했지만 결과가 비어 있는" 증상을 증상별로 정리해 두었습니다.

---

## 정리

```bash
aws cloudformation delete-stack --stack-name fsxn-transport-demo --region ap-northeast-1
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


![Step Functions Graph View (SUCCEEDED)](../../../../docs/screenshots/masked/uc22-demo/step-functions-graph-view.png)

## 촬영 가이드

### 사전 준비

```bash
# Lambda 패키지 생성
cd solutions/industry/transportation-maintenance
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

