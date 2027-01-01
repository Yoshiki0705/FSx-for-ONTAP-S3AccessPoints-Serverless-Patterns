# CDN / 엣지 배포 통합 비교 — FSx for ONTAP S3 Access Points에서의 배포

🌐 **Language / 言語**: [日本語](cdn-comparison.md) | [English](cdn-comparison.en.md) | 한국어 | [简体中文](cdn-comparison.zh-CN.md) | [繁體中文](cdn-comparison.zh-TW.md) | [Français](cdn-comparison.fr.md) | [Deutsch](cdn-comparison.de.md) | [Español](cdn-comparison.es.md)

## 0. 범위

FSx for ONTAP S3 Access Points(S3 AP) 상의 데이터를 CDN/엣지 네트워크를 통해 배포할 때의
**기술적 실현 가능성**을 정리한 참고 자료입니다. 본 문서는 벤더 간 우열 비교, 가격/성능 비교,
마케팅적 주장을 **다루지 않습니다**. 다루는 것은 FSx for ONTAP S3 AP의 제약에 대해 **무엇이 실현 가능하고,
무엇이 불가능하며, 무엇이 검증 필요인가**뿐입니다. 배포 벤더 선정은 본 문서 범위 밖의 요소(고객 계약·SLA·
운영 체계·리전 요건 등)를 포함하여 고객이 판단합니다.

## 1. 배포 설계를 좌우하는 S3 AP 제약

| 제약 | 내용 | 배포에 대한 영향 |
|------|------|----------------|
| Block Public Access 강제(비활성화 불가) | 기본 활성·변경 불가 | 인증 없는 퍼블릭 오리진 불가. 오리진 인증 필수 |
| 오리진 인증은 SigV4(IAM) | IAM / AP 정책으로 평가 | CDN은 오리진 요청에 AWS SigV4 서명 필요 |
| 2단계 인가(AWS + ONTAP) | IAM 후 ONTAP 파일 ID(UNIX UID / Windows AD) | 배포 대상은 ONTAP ID로 읽을 수 있는 범위로 한정 |
| Presigned URL 지원(2026-09 정정) | 공개 문서로 뒷받침됨 | 시청자용으로는 여전히 CDN 네이티브 토큰 사용. Presigned URL은 액세스 포인트 엔드포인트를 직접 가리키므로 CDN을 우회함 |
| NetworkOrigin(Internet/VPC, 변경 불가) | CDN은 관리형/외부망에서 접근 | CDN 연계에는 **Internet origin** 필요 |
| 객체 크기 상한 50 GB | 단일 PUT은 5 GB까지 | 5 GB 초과 쓰기는 멀티파트 |

## 2. 통합 메커니즘(벤더 비종속)
S3 AP를 배포 네트워크에 연결하는 방법은 기술적으로 다음 네 가지로 분류됩니다.

### M1: 네이티브 SigV4 오리진 풀(CDN이 S3 AP를 직접 가져옴)
```
시청자 → CDN Edge ──(SigV4 서명)──> S3 AP (Internet origin) → FSx for ONTAP
```

- CDN이 캐시 미스 시 AWS SigV4로 오리진 요청에 서명하는 기능을 **기본 탑재**한 경우에 해당합니다.
- **실현 가능한 것**: 데이터를 이동하지 않고 FSx for ONTAP 상의 산출물을 직접 배포.
- **실현 불가 / 검증 필요**: S3 AP는 표준 S3 버킷과 **주소 지정(`accesspoint alias` 호스트명)이 다릅니다**.
  각 CDN의 SigV4 구현이 AP alias 호스트 + 리전 + `s3` 서비스 이름의 조합으로 올바르게 서명하는지는
  **실기 검증이 필요**합니다(표준 버킷에서의 실적이 AP에 그대로 적용된다는 보장은 없음).

### M2: 엣지 컴퓨트를 통한 SigV4 서명
```
시청자 → CDN Edge (Worker/Compute에서 SigV4 서명) → S3 AP → FSx for ONTAP
```

- CDN에 오리진 서명 기능이 기본 탑재되어 있지 않을 때, 엣지 실행 환경에서 SigV4를 직접 구현합니다.
- **실현 가능한 것**: 오리진 서명 기능이 없는 CDN에서도 M1에 상응하는 구성 실현. 서명 로직을 완전히 제어 가능.
- **실현 불가 / 검증 필요**: 서명 구현, 키 관리, 캐시 키 설계를 직접 유지 관리해야 합니다.
  엣지에 AWS 자격 증명을 어떻게 공급할 것인가(장기 키 회피, 단기 자격 증명)가 설계 과제입니다.

### M3: CDN 네이티브 S3 호환 스토어로 게시(Push)
```
FSx for ONTAP ─(S3 AP 읽기)→ 처리 ─push→ CDN 측 S3 호환 스토어 → CDN Edge → 시청자
```

- FSx for ONTAP을 마스터로 유지하고, **배포용으로 승인·변환된 산출물만** CDN 측 오브젝트 스토어에 기록합니다.
- **실현 가능한 것**: S3 AP의 오리진 인증 문제를 **회피**. CDN 비종속. 마스터와 배포 계층을 물리적으로 분리 가능.
- **실현 불가 / 검증 필요**: 배포 스토어는 FSx for ONTAP의 사본이므로 동기화 지연, 정합성, 이중 보관을 설계해야 합니다.
  실시간성이 필요한 배포에는 적합하지 않습니다.

### M4: 자체 관리 SigV4 서명 프록시를 통한 범용 HTTP 오리진화
```
시청자 → CDN Edge → 서명 프록시(SigV4 부여) → S3 AP → FSx for ONTAP
```

- SigV4 서명도 엣지 컴퓨트도 없는 CDN이라도, 서명을 수행하는 중간 계층(Lambda + Function URL / ALB 등)을
  오리진으로 두면 연계할 수 있습니다.
- **실현 가능한 것**: 거의 모든 CDN에서 M1에 상응하는 구성 실현.
- **실현 불가 / 검증 필요**: 중간 계층이 단일 장애 지점이자 스케일 대상이 됩니다. 프록시의 가용성 설계가 필요합니다.

> **모든 메커니즘에 공통**: 시청자에게 S3 Presigned URL을 전달하지 마십시오. 2026-09 문서 정정으로 지원되지만,
> URL이 액세스 포인트를 직접 가리키므로 시청자가 이를 사용하면 CDN, 캐시, 엣지 인가를 우회합니다.
> 시청자 인증은 각 CDN의 네이티브 토큰 / 서명 URL 메커니즘으로 구현하십시오.
> 또한 공개 배포는 ONTAP NFS/SMB ACL을 거치지 않으므로 **배포 대상은 승인된 산출물로 한정**합니다(4절 참조).

---

## 2.5 성능·처리량 관점(스토리지 설계)
CDN 연계는 FSx for ONTAP의 공유 처리량 설계에 영향을 줍니다. 배포 메커니즘별 읽기 부하 특성을 파악해 두어야 합니다.

| 관점 | ORIGIN_PULL (M1/M2/M4) | PUBLISH_PUSH (M3) |
|------|------------------------|-------------------|
| FSx for ONTAP 읽기 부하 | 캐시 미스 때마다 발생(지속적) | 최초 복제 시에만 발생(정상 상태에서는 0) |
| 캐시 스탬피드 | 동시 오리진 페치가 FSx for ONTAP에 집중될 수 있음 | 배포 스토어가 흡수(FSx for ONTAP과 무관) |
| 업무 NFS/SMB와의 대역폭 경합 | 있음(S3 AP/NFS/SMB는 처리량 공유) | 최초 복제 시에만 발생 |
| 대용량 미디어의 부분 가져오기 | Range GET이 유효(CDN→S3 AP의 Range 지원에 의존) | 배포 스토어의 Range 배포에 의존 |

### 실현 가능한 것 / 설계상 유의점(사실 기반)
- FSx for ONTAP의 프로비저닝된 처리량은 NFS/SMB/S3 AP가 공유합니다. ORIGIN_PULL의 오리진 페치는
  업무 워크로드와 대역폭을 나눠 쓰므로 **캐시 미스율과 동시 접속 수를 추정**해야 합니다.
- CDN 측 **Origin Shield / 높은 TTL / 계층형 캐시**로 오리진 페치 횟수를 줄일 수 있습니다(각 CDN의 기능).
- **FlexCache**로 배포 읽기용 캐시 볼륨을 업무 볼륨과 분리하는 선택지가 있습니다
  (ONTAP 네이티브. 자세한 내용은 FlexCache 패턴 모음 참조). 요건과 비용에 따른 설계 판단입니다.
- PUBLISH_PUSH는 최초 복제 후 정상 배포 중에 FSx for ONTAP 읽기가 발생하지 않으므로 업무 워크로드에 대한 영향이 작습니다.

> 정량값은 모두 FSx for ONTAP 구성(처리량 용량), 파일 크기, 캐시 적중률에 따라 달라지므로
> **운영 환경 견적은 실측에 기반해야 합니다**(일반론을 특정 환경의 수치로 제시하지 않음).

## 2.6 비용 관점(정성)
| 메커니즘 | 주요 비용 요소 |
|----------|--------------|
| ORIGIN_PULL | FSx 읽기(캐시 미스분) + AWS 데이터 전송 아웃(S3 AP → CDN) + CDN 배포 요금 |
| PUBLISH_PUSH | 배포 스토어 보관료(승인된 산출물분) + 최초 복제 전송 + CDN 배포 요금 |

> 위는 **비용 요소의 정성적 정리**이며 금액이 아닙니다. 실제 비용은 트래픽량, 오브젝트 크기, 캐시 적중률,
> 각 벤더의 최신 요금에 따라 달라집니다. 실제 트래픽 예측과 최신 요금으로 산출하고,
> 샘플 실행 비용을 운영 환경으로 외삽하지 마십시오.

## 3. 배포 네트워크별 메커니즘 대응(사실 기반)

○ = 공식 기능 있음 / △ = 조건부·자체 구현 / − = 해당 기능 없음 / TBV = S3 AP 고유의 검증 필요.

| 배포망 | M1 네이티브 SigV4 풀 | M2 엣지 서명 | M3 자사 S3 호환 스토어 | 시청자 토큰 | S3 AP 고유 TBV |
|--------|:---:|:---:|:---:|---|---|
| Amazon CloudFront | ○ OAC (SigV4) | △ Lambda@Edge / Functions | (표준 S3로) | CloudFront 서명 URL/Cookie | **실적 있음**(AWS 공식 튜토리얼이 S3 AP + OAC 제시) |
| Akamai | ○ Cloud Access Manager(AWS 서명) | △ EdgeWorkers | ○ NetStorage / Object Storage | Akamai Token Auth | AP alias 호스트에서의 서명 TBV |
| Fastly | ○ S3 호환 프라이빗 오리진에 SigV4 | △ Compute | ○ Fastly Object Storage | Fastly 서명 URL | AP alias에서의 SigV4 TBV |
| Cloudflare | −(프록시 자체는 SigV4 미탑재) | ○ Workers로 SigV4 서명 | ○ R2(S3 호환) | Cloudflare 서명 URL | Workers 서명 + AP alias TBV |
| Bunny.net | △ S3 오리진 풀(AWS S3 오리진 유형) | − | ○ Bunny Storage(S3 호환 API, beta) | Pull Zone 토큰 인증 | AP alias에서의 서명 TBV |
| Google Cloud CDN / Media CDN | ○ private S3 호환 오리진 SigV4 인증 | △ Media CDN 라우팅 | (GCS / 임의 S3 호환) | Media CDN 서명 URL/Cookie | 크로스클라우드 egress + AP alias TBV |

### 표에 싣지 않은/주석 처리
- **Azure Front Door / Azure CDN**: 동일 메커니즘(M1/M4) 적용 가능·TBV. 주 대상 외.
- **Gcore**: S3 호환 오브젝트 스토리지 + 스토리지를 오리진으로(M3). 주 대상 외.
- **Edgio(구 Limelight / Edgecast)**: **2025-01-15에 CDN 사업 정지**. 자산 대부분을 Akamai가 취득.
  **가동 중인 선택지가 아님** — 제외.

> 출처는 각 사의 공개 문서(CloudFront OAC, Akamai Cloud Access Manager, Fastly S3 호환 프라이빗 오리진,
> Cloudflare Workers/R2, Bunny Storage, Google Media CDN). 모두 **표준 S3 호환 버킷**에 대한 기술이며,
> FSx for ONTAP S3 AP accesspoint alias에서의 동작은 TBV.

## 4. 보안 고정 요건(메커니즘 공통)

1. 퍼블릭 배포는 NFS/SMB ACL을 우회 — **승인된 렌디션만 배포**. ACL 제어 마스터를 배포 레이어로 직접 흘리지 않음.
2. 마스터(ACL 제어·기밀)와 배포 성과물(퍼블릭/준퍼블릭)을 분리. M3는 이 분리가 구조적으로 자연스러움.
3. 시청자 인증은 CDN 네이티브 토큰 메커니즘(시청자에게 S3 Presigned URL 전달 금지: CDN 우회).
4. 최소 권한 오리진 자격 증명. 엣지에 장기 키를 두지 않고 단기 자격 증명 우선.
5. 배포 로그: FSx로 로그를 기록할 때 시청자 PII 취급을 설계에 포함.
6. **배포 승인 추적**: 어떤 오브젝트를 누가 언제 퍼블릭 배포로 승인했는지 기록. 승인자가 미기록인 오브젝트는
   차단이 아니라 `unrecorded`로 **가시화**.
7. **데이터 소재지 / 지역 제한**: CDN은 글로벌 배포. 리전 외로 나갈 수 없는 데이터는 배포 대상에서 제외하거나
   geo-blocking으로 제어. 승인 프로세스에 소재지 판정을 포함.

### 4.1 에비던스 분류
- **공개 에비던스**: 3절의 각 배포망 기능 — 공개 문서 기반, **시점 의존**, 채택 전 최신 정보로 재확인.
- **검증 필요(본 프로젝트)**: FSx for ONTAP S3 AP accesspoint alias에 대한 각 CDN의 SigV4 오리진 서명 실동작.

## 5. 실현 가능성 요약

| 질문 | 답변 |
|------|------|
| S3 AP를 인증 없는 CDN 오리진으로 공개할 수 있는가 | **불가**(BPA 강제) |
| S3 AP에서 CDN으로 직접 배포할 수 있는가 | **조건부 가능** — SigV4 지원/구현 시 M1/M2. AP alias 서명은 TBV |
| SigV4가 없는 CDN으로도 배포할 수 있는가 | **가능** — M3(푸시) 또는 M4(서명 프록시) |
| 시청자용으로 S3 Presigned URL을 쓸 수 있는가 | **권장하지 않음** — CDN을 우회함. CDN 네이티브 토큰 사용 |
| 배포 시 ONTAP ACL을 강제할 수 있는가 | **불가** — "승인된 렌디션만 배포" + 추적으로 담보 |
| 검증 리스크가 가장 낮은 첫 단계 | **M3(푸시)** — 오리진 인증 회피, CDN 비종속, DemoMode 친화 |

> **Governance Caveat**: 본 자료는 기술적 참고 정보입니다. 각 사 기능은 갱신되므로 채택 전 최신 공식
> 문서로 재확인하세요. S3 AP accesspoint alias에 대한 SigV4 오리진 서명은 본 프로젝트의 검증 항목(TBV)입니다.
> 배포 벤더 선정은 고객이 판단합니다.
