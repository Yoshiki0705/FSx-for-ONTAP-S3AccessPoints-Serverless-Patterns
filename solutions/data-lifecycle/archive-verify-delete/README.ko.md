# archive-verify-delete: S3 API만으로 복사하고, 대조하고, 승인 후에 삭제하는 아카이브
🌐 **Language / 言語**: [日本語](README.md) | [English](README.en.md) | 한국어 | [简体中文](README.zh-CN.md) | [繁體中文](README.zh-TW.md) | [Français](README.fr.md) | [Deutsch](README.de.md) | [Español](README.es.md)
📚 **문서**: [Architecture (EN)](docs/architecture.en.md) | [アーキテクチャ (JA)](docs/architecture.md)
## 개요

![2단 구성도. 아카이브 방향: Amazon FSx for NetApp ONTAP 볼륨의 파일을 S3 Access Points를 거쳐 S3 버킷으로 복사하고 무결성 검사와 승인 후 원본을 삭제한다. 가져오기 방향: S3 버킷의 객체를 S3 Access Points를 거쳐 볼륨으로 복사하며 아무것도 삭제하지 않는다.](https://raw.githubusercontent.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/f33cd7bcc1e8579e376de6ff3fd0d7ea045e1050/docs/_assets/images/png/archive-ingest-overview-en@2x.png)

[어두운 배경 버전](https://raw.githubusercontent.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/f33cd7bcc1e8579e376de6ff3fd0d7ea045e1050/docs/_assets/images/png/archive-ingest-overview-en-dark@2x.png)

Amazon FSx for NetApp ONTAP(이하 FSx for ONTAP) 볼륨에 있는, 거의 읽지 않는 파일을 S3 Glacier 계열 스토리지 클래스로 옮기는 패턴입니다. 파일의 읽기, 쓰기, 삭제에는 S3 Access Points의 S3 API를 사용하며 NFS 마운트는 사용하지 않습니다. 다만 두 가지에는 추가 요소가 필요합니다. 마지막 액세스 시각으로 선택하는 것(`selection=ATIME`)과 속성의 취득에는 ONTAP REST API(VPC 내부의 Lambda 함수, ONTAP 자격 증명, 관리 엔드포인트)를 사용하고, 복원 후에 소유자, 모드, 수정 시각을 되돌리려면 NFS로 볼륨을 마운트한 호스트가 필요합니다.
파일 하나는 다음 순서로 진행되며, 도중에 조건이 어긋난 파일은 삭제 대상에서 제외됩니다.
1. 원장(DynamoDB 테이블)에 크기, ETag, SHA-256, CRC64NVME를 기록한다
2. 스토리지 클래스를 지정하여 `CopyObject`로 아카이브용 버킷에 복사한다(키는 `<prefix><runId>/<원래 키>`)
3. 버킷이 반환하는 체크섬을 원장의 값과 비교한다
4. 일치한 파일의 목록을 사람이 승인한다. 승인은 원장에 `APPROVED`로 기록되며, 승인자가 실행을 시작한 주체와 같으면 거부된다(기본값. 신고된 값의 비교이며 주체의 증명이 아님)
5. 원장에서 `APPROVED`인 파일만, Access Point의 ETag와 크기가 원장과 같은지 확인한 뒤 삭제한다

복원할 때는 원장에서 파일을 찾아 버킷에서 복원을 요청하고, 완료를 기다린 뒤 Access Point로 `CopyObject` 하여 되돌립니다. 그 후 복원된 파일을 다시 읽어 원장의 SHA-256 및 CRC64NVME와 비교합니다.
이 패턴은 S3 Object Lock, S3 Glacier Vault Lock, AWS Backup Vault Lock, SnapLock, 스냅샷 잠금을 사용하지 않습니다. 템플릿에도 기재하지 않았습니다. 보존 기간은 설정하지 않으므로, 아카이브용 버킷의 오브젝트는 권한이 있으면 누구나 삭제할 수 있습니다.
이 패턴의 전제와 다른 방식과의 비교는 [Comparing 9 kinds of mechanisms for moving files to archive classes](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/blob/main/docs/en/reference/comparison/archive-tiering-library-options.md)(영어)에 있습니다.
## 측정한 것과 측정하지 않은 것
| 구분 | 내용 |
|---|---|
| 구성 요소를 실제 환경에서 1회씩 확인함(위 비교 자료에 기록, 2026-11-24 및 2026-11-26, ap-northeast-1, 1세대 `SINGLE_AZ_1`, ONTAP 9.19.1P4D1, UNIX 스타일 볼륨, Access Point 사용자는 UNIX root) | `CopyObject`에 `ChecksumAlgorithm=SHA256`을 지정하면 버킷의 `ChecksumSHA256`이 `FULL_OBJECT`로 파일의 SHA-256과 일치했다(8 MiB까지). 5.5 GiB 멀티파트는 SHA-256이 `COMPOSITE`가 되었고, CRC64NVME는 `FULL_OBJECT`로 일치했다. 오래된 ETag의 `--copy-source-if-match`는 `PreconditionFailed`. Access Point의 `DeleteObject`는 `If-Match`를 지원하지 않는다. Step Functions SDK 통합에서 Access Point 별칭을 `Bucket`에 전달할 수 있었다 |
| 이 저장소에서 확인한 것 | moto를 사용한 단위 테스트와 스테이트 머신 및 IAM 구조의 테스트. AWS에는 연결하지 않았습니다. 아래 「배포와 운영의 전제 조건」에 있는 권한과 설정은 테스트로 확인합니다 |
| 5.5 GiB를 포함한 7개 파일 실행에서 1회씩 확인했다(2026-11-26, 위와 같은 환경, `selection=ATIME`, `GLACIER`, 파일 7개) | ONTAP REST API에 의한 `accessed_time` 선택과 uid, gid, mode, mtime, atime 취득(루트는 볼륨의 루트이며 경로 앞에 슬래시가 없음. `unix_permissions`는 정수 `640`으로 반환됨). Distributed Map의 `ItemReader`와 `ResultWriter`. Fargate에 의한 5.5 GiB 멀티파트 복사(`CopySourceIfMatch` 지정, CRC64NVME가 원장과 일치). Lambda에서의 5.3 GB(약 4.94 GiB) 해시 계산(69.8초, 메모리 2048 MB 설정, 사용 152 MB). 두 번째 복사. 승인 후의 삭제. 승인 대기 중에 NFS에서 덮어쓴 파일은 `CHANGED`가 되어 삭제되지 않았다. 승인을 거부하자 아무것도 삭제되지 않았다. `Expedited`에 의한 복원(5.5 GiB 포함)과 복원한 6개 파일의 SHA-256 일치(7개 중 남은 1개는 덮어쓴 파일로, 삭제도 복원도 되지 않았다). `reapply.sh`에 의한 uid, gid, mode, mtime의 복원 |
| 제외와 승인을 확인한 실행에서 1회씩 확인함(2026-11-26, 같은 환경, `GLACIER`, 두 번째 복사 있음. `selection=ATIME`으로 dry run, `selection=MTIME`과 ONTAP REST에서 가져온 속성으로 실제 실행. 64 B에서 1 MiB까지의 파일과 51 GiB 스파스 파일 1개) | 5.5 GiB를 포함한 7개 파일 실행에 없던 항목의 확인. `maxFiles=50`일 때 64 B 파일 3개와 131,071 B 파일 1개는 최소 크기 미만이어서 제외되었고, 131,073 B 파일은 남았다. `*.vmdk`와 법적 보존용 prefix는 제외되었다. 51 GiB 스파스 파일은 `SKIPPED_TOO_LARGE`로 기록되고 복사되지 않았다. 이미 사용한 `runId`와 `requestedBy`가 없는 실제 실행 입력은 입력 오류로 멈췄다. 시작한 주체와 같은 ARN의 승인은 `APPROVAL_REFUSED`로 끝났고 아무것도 삭제되지 않았다. 승인 없이 `delete` 함수를 직접 호출하면 `NOT_APPROVED`를 반환하고 아무것도 삭제하지 않았다. 다른 승인자로 파일 3개가 삭제되었고, 승인 대기 중에 덮어쓴 1개는 `CHANGED`로 남았다. 복원 후 3개 파일이 `RESTORE_VERIFIED`가 되었다. 알람이 KMS로 암호화된 토픽에 게시되었다 |
| 직접 호출을 확인한 점검에서 1회씩 확인함(2026-11-26, 같은 계정과 Access Point, `selection=MTIME`, `GLACIER`, Fargate 없음, 256 KiB 파일 8개, `MapConcurrency=1`) | 승인 직후에 실행을 중지하자 `APPROVED` 항목이 남았다. 이 항목에 `delete` 함수를 직접 호출하면, 다른 실행의 `claim`(`approval not current`)을 지정해도 중지된 실행 자신의 ARN을 `claim`으로 지정해도(`claiming execution is not running`) `NOT_APPROVED`가 반환되었고 아무것도 삭제되지 않았다. `reconcile`이 남은 항목을 `VERIFIED`로 되돌렸다. 실행 중인 실행에서의 일반 삭제는 승인된 항목 모두를 `DELETED`로 만들었다. 승인 후와 거부 후에 태스크 토큰 파라미터가 삭제되어 있었다. 토큰은 스택의 KMS 키로 암호화되어 있었다 |
| 승인과 복원 경로를 확인한 점검에서 1회씩 확인함(2026-11-28, 같은 환경, `GLACIER`, 두 번째 복사 있음, Fargate 있음, `ApprovalTimeoutHours=1`, `ApprovalValidityHours=1`, `ApprovalAlarmHours=1`) | 승인 전용 임시 IAM 역할로 승인하자 3개 파일(5.5 GiB 포함)이 `DELETED`가 되었다. 시작한 주체와 같은 주체의 승인은 `APPROVAL_REFUSED`였다. CloudTrail에서 `SendTaskSuccess`(관리 이벤트)의 `userIdentity`는 수락된 승인에서는 승인용 역할, 거부된 승인에서는 시작한 주체였다. `DeleteObject`(`resources.type`이 `AWS::S3::AccessPoint`인 데이터 이벤트 트레일) 11건은 모두 `delete` 함수의 역할에서 발생했고, `resources`에 `AWS::FSx::Volume`, `AWS::S3::AccessPoint`, `AWS::S3::Object`가 들어 있었다. 5.5 GiB 파일의 복원은 Fargate 태스크가 복사와 복원 후 검증을 수행하여 `RESTORE_VERIFIED`가 되었다(SHA-256은 사전에 NFS에서 기록한 값과 일치). 실행 중인 실행의 `claim`으로 삭제를 재시도하자 이미 없어진 파일이 `DELETED`(`already gone on retry`)가 되었다. `COMPLETED_WITH_ERRORS`로 끝난 실행을 `"resume": true`로 시작하자 `reconcile`이 없어진 항목을 `DELETED`, 남아 있던 항목을 `VERIFIED`로 만들었고, 그 항목은 승인 후에 삭제되었다. 승인 후 1시간이 지난 `APPROVED` 항목은 실행 중인 실행의 `claim`으로도 `NOT_APPROVED`(`approval not current`)였고, 승인 시각을 직전으로 한 대조는 `DELETED`였다. 승인 대기가 약 69분 이어지자 `ApprovalPendingAlarm`이 `ALARM`이 되었고 알림이 도착했다. 삭제된 경로에 NFS로 다른 파일을 둔 뒤 복원하면 `EXISTS`였고, NFS 파일의 SHA-256은 변하지 않았다. 아카이브 버킷의 복사본을 내용이 다른 버전으로 교체한 뒤 복원하면 `RESTORE_MISMATCH`가 되었고 `RestoreMismatchAlarm`이 `ALARM`이 되었다. 원래 버전을 다시 최신으로 되돌리고 `"retryMismatched": true`로 복원하자 `RESTORE_VERIFIED`가 되었다. `touch -d`로 atime을 2020년으로 만든 12초 뒤와 약 5분 뒤의 `selection=ATIME` dry run은 모두 2개 파일을 선택했다 |
| 승인 서명을 확인한 점검에서 1회씩 확인함(2026-11-29, 같은 환경, `selection=MTIME`, `GLACIER`, 두 번째 복사 없음, Fargate 없음, 256 KiB 파일, `ApprovalSigning=true`) | 서명한 승인 기록, 삭제 전 검증, 감사 도구, CloudTrail과의 대조. 자세한 내용은 「[AWS에서의 확인 결과](#aws에서의-확인-결과)」 |
| 추가 점검에서 1회씩 확인함(2026-11-29~2026-11-30 UTC, 별도 표기가 없으면 같은 환경, `GLACIER`, `ApprovalSigning=true`, `ApprovalTimeoutHours=1`, 별도 표기가 없으면 `MapConcurrency=1`) | 승인 대기가 `States.Timeout`으로 끝나는 것과, 워치독이 남은 태스크 토큰을 삭제하는 것. `Standard`와 `Bulk` 복원. 256 KiB 파일 1,000개를 `MapConcurrency` 1과 10으로. 볼륨 스냅샷에서 삭제된 파일을 읽는 것과 삭제 후 돌아오는 용량. `touch -a` 약 10초 뒤의 `selection=ATIME` 10회. 서명한 기록과 원장 체인 선두 항목의 교체, 복원, 삭제. 2세대 Multi-AZ, root 이외의 UNIX 사용자, 로컬 Windows 사용자를 쓰는 NTFS 스타일 볼륨. Access Point에서 버킷으로 51 GiB 복사. 자세한 내용은 아래 각 절과 「[AWS에서의 확인 결과](#aws에서의-확인-결과)」 |
| 구성 변경 점검에서 1회씩 확인함(2026-12-06 UTC, ap-northeast-1, 같은 1세대 `SINGLE_AZ_1` 파일 시스템, 128 MBps, ONTAP 9.19.1P4D1, UNIX 스타일 볼륨, 별도 표기가 없으면 Access Point 사용자는 UNIX root, `ApprovalSigning=true`) | Access Point 정책이 없는 상태의 통합 실행(같은 계정, 256 KiB 파일 2개, `DEEP_ARCHIVE`). S3 Glacier Deep Archive에 둔 256 KiB 파일 2개를 `Standard`, `MapConcurrency` 4로 패턴을 거쳐 복원(1회): 둘 다 `RESTORE_VERIFIED`(NFS로 읽은 SHA-256이 원장과 일치), 소유자 0:1, 모드 644, 결과 `COMPLETED`. 2 GiB 파일 4개의 dry run(`GLACIER`)을 `MapConcurrency` 4와 1로 실행하고, 같은 볼륨의 NFSv3 프로브로 지연을 측정. SnapMirror 대상(같은 SVM 안, `MirrorAllSnapshots`)에서의 복원과, 삭제한 파일이 대상에 남는 기간. Active Directory에 가입한 SVM(AWS Managed Microsoft AD, NTFS 스타일 볼륨)에서의 통합 실행과, 도메인 컨트롤러에 도달할 수 없을 때의 오류. `allowOversize: true`로 51 GiB 파일의 선택, 해시 계산, 복사, 승인 후 삭제. 2026-11-30 UTC의 1,000개 파일 실행 2회의 청구(Cost Explorer). 자세한 내용은 아래 각 절 |
| 가져오기 방향 확인에서 각각 1회 확인(2026-12-07 UTC, ap-northeast-1, 같은 1세대 `SINGLE_AZ_1` 파일 시스템, 128 MBps, ONTAP 9.19.1P4D1, 새 UNIX 스타일 볼륨, Access Point 사용자는 UNIX root, `ApprovalSigning=true`, `RestorePollMinutes=1`) | S3 Standard의 64 B와 1 MiB 객체를 승인 없이, 그리고 승인 후 가져오기. 승인 거부, 시작한 주체 본인의 승인, 승인 시간 초과에서 아무것도 복사되지 않음. S3 Glacier Flexible Retrieval의 256 KiB를 `Expedited`로. Access Point에 같은 키가 있을 때의 `EXISTS`. POSIX 메타데이터가 붙은 객체와 NFS에서의 `reapply.sh` 실행. 멀티파트 SHA-256(전체 값으로 쓸 수 없음)의 10 MiB. 50 GiB 초과(약 50.8 GiB)와 Fargate를 쓰는 5 GiB 초과(약 5.08 GiB). 자세한 내용은 "[가져오기 확인 결과](#가져오기-확인-결과)" |
### 환경과 단계별 결과
환경은 ap-northeast-1, FSx for ONTAP 1세대 `SINGLE_AZ_1`, ONTAP 9.19.1P4D1, UNIX 보안 스타일 볼륨이며, Access Point의 파일 시스템 사용자는 UNIX root입니다. 실행일은 2026-11-26(시각은 일본 표준시)이고 각 단계는 1회만 실행했습니다. 구성은 `selection=ATIME`, `GLACIER`, 두 번째 복사 있음, Fargate는 arm64의 2 vCPU와 8 GiB입니다. 데이터는 작은 파일 6개(64 B 3개, 8 MiB 3개. 소유자 1234:5678, 모드 640, mtime과 atime은 2020-01-02)와 5,905,580,032 B 파일 1개입니다.
| 단계 | 결과 | 소요 시간 |
|---|---|---|
| 1. 배포 | 성공 | |
| 2. dry run(`dryRun=true`) | 성공. 7개 파일 모두 `VERIFIED`(SHA-256 일치 6, CRC64NVME 일치 1), 두 번째 복사도 `VERIFIED`. 삭제 0바이트이며 NFS에서는 7개 파일이 모두 남았다 | 244초(승인 대기 약 70초 포함) |
| 3. 승인 대기 중의 덮어쓰기 | NFS에서 파일 1개를 같은 크기로 4 KiB 덮어씀(mtime은 갱신). 승인 후 `CHANGED`(ETag 또는 크기 불일치)가 되어 삭제되지 않았다 | |
| 4. 실제 실행(`dryRun=false`)과 승인 | 6개 `DELETED`, 1개 `CHANGED`. `bytesDeleted`는 5,922,357,440. NFS에서는 6개가 사라지고 덮어쓴 1개만 남았다 | 310초(승인 요청까지 172초, 승인부터 완료까지 약 6초) |
| 5. 복원(`tier=Expedited`, `days=1`) | 6개 `RESTORED`(5.5 GiB 포함). SHA-256은 6개 모두 1단계 전에 NFS에서 기록한 값과 일치. `CHANGED`인 1개는 대상 외 | 287초(작은 파일 5개는 약 2.5분, 5.5 GiB의 Fargate 복사는 2분 38초) |
| 6. 승인 거부(`send-task-failure`) | 실행은 `REJECTED_OR_TIMED_OUT`으로 끝나고 3개 파일은 `VERIFIED` 그대로. `deletedBy`는 비어 있고 NFS에는 3개 모두 남았다 | 16초 |
| 추가: Lambda에서 5.3 GB(약 4.94 GiB) 해시 | `VERIFIED`(SHA-256이 NFS 값과 일치), 두 번째 복사도 `VERIFIED` | `record` 함수 69.8초(메모리 2048 MB 설정, 사용 152 MB) |
| 추가: 복원 요청의 중복 투입 | 두 번째는 HTTP 409 `RestoreAlreadyInProgress`. Step Functions의 SDK 통합은 `S3.S3Exception`으로 반환한다 | |
정리 시에는 모든 리소스를 삭제하고 다시 읽어 확인했습니다.
### 사용량(각 1회 실행, 청구액 아님)
| 실행 | 파일 수 | 소요 시간 | 상태 전이(부모 + 자식 Map 실행) | Fargate 태스크 |
|---|---|---|---|---|
| dry run | 7 | 244초 | 12 + 107 = 119 | 2회(해시와 복사 96초, 두 번째 복사 35초) |
| 실제 실행 | 7 | 310초 | 13 + 114 = 127 | 2회(94초, 35초) |
| 복원 | 6 | 287초 | 4 + 103 = 107 | 1회(156초) |
| 거부 | 3 | 16초 | 10 + 45 = 55 | 0회 |
- Lambda 실행 시간의 합계(CloudWatch. 실패한 실행을 포함하고 4.94 GiB 실행은 제외): `select` 13회 5.9초, `ontap_rest` 11회 13.4초(실패 2회), `record` 17회 11.7초, `ledger` 34회 9.1초, `approval` 6회 4.3초, `delete` 7회 5.6초, `summarize` 5회 5.1초, `restore` 26회 9.2초
- Fargate는 5개 태스크, 합계 약 416초(2 vCPU, 8 GiB, arm64). DynamoDB(온디맨드)는 읽기 68.5 RCU, 쓰기 74 WCU(전체 실행 합계). 이 표의 복원 Fargate 초(156초)와 단계 표의 5.5 GiB 복사 소요 시간(2분 38초)은 2초 차이가 납니다. 각 값을 어떻게 얻었는지 기록하지 않았으므로 어느 쪽이 맞는지 정할 수 없습니다
- S3 요청 수는 아래의 1,000개 파일 2회 실행에서만 측정했습니다. 그 밖의 실행은 측정하지 않았습니다(요청 메트릭을 활성화하지 않았습니다)
제외와 승인을 확인한 실행(2026-11-26, 작은 파일, 두 번째 복사 있음, `MapConcurrency=2`)의 상태 전이입니다. 각 1회 실행이며 파일 크기와 경로에 따라 달라집니다.

| 실행 | 파일 수 | 소요 시간 | 상태 전이(부모 + 자식 Map 실행) | 파일당 |
|---|---|---|---|---|
| dry run | 4 | 66초(승인 대기 약 20초 포함) | 12 + 60 = 72 | 18 |
| 실제 실행(3개 삭제, 1개 `CHANGED`) | 4 | 45초(승인 대기 포함) | 14 + 64 = 78 | 19.5 |
| 복원(Expedited, 검증 포함, 1개 `EXISTS`) | 4 | 192초 | 4 + 52 = 56 | 14 |

256 KiB 파일 1,000개, 승인을 포함한 실제 실행(2026-11-29~2026-11-30 UTC, `selection=MTIME`, `GLACIER`). 설정마다 1회입니다.

| `MapConcurrency` | 시작부터 승인 요청까지 | 전체 소요 |
|---|---|---|
| 1 | 36분 | 69분 10초 |
| 10 | 3분 37초 | 7분 7초 |

1회 실행당 Lambda 호출은 `record`, `ledger`, `delete`가 각각 1,000회였습니다. Access Point의 CloudTrail 데이터 이벤트는 `GetObject` 2,000, `HeadObject` 3,000(`MapConcurrency` 10 실행은 2,997. 집계 시점에 전달되지 않은 로그 파일이 있었습니다), `DeleteObject` 1,000, `CopyObject` 1,000(복사 원본으로), `ListObjects` 2였습니다. 아카이브용 버킷의 요청 메트릭은 PUT 약 1,012, HEAD 1,010~1,142, GET 1,007이었습니다. 청구 금액은 「비용 추정」에 있습니다. `MapConcurrency` 10은 256 KiB 파일로 측정했습니다. 큰 파일을 높은 병렬도로 읽은 결과는 「Performance Considerations」에 있습니다.
### 배포와 운영의 전제 조건
템플릿과 정책을 만드는 스크립트는 이 조건을 만족하도록 작성되어 있습니다. 템플릿을 변경하거나 설계를 다른 방식으로 옮길 때 확인하세요.
| # | 조건 | 충족되지 않을 때의 증상 | 이 패턴의 대응 |
|---|---|---|---|
| 1 | `selection=ATIME`일 때 아카이브 스테이트 머신의 역할이 ONTAP REST 함수를 호출할 수 있다 | 선택 단계에서 실패한다 | 역할에 `lambda:InvokeFunction`이 있다 |
| 2 | ONTAP REST 함수가, 공인 CA의 서명이 아닌 FSx for ONTAP 관리 엔드포인트의 인증서를 처리할 수 있다 | 항상 TLS를 검증하면 `CERTIFICATE_VERIFY_FAILED`로 실패한다 | 파라미터 `OntapVerifySsl`(기본값 `false`). `false`인 동안 ONTAP 자격 증명은 상대를 인증하지 않는 연결로 전송된다(경로는 VPC 안에 머문다) |
| 3 | 복원 요청의 중복 투입을 진행 중인 복원으로 취급한다. HTTP 409 `RestoreAlreadyInProgress`가 반환되고, Step Functions의 SDK 통합이 이를 `S3.S3Exception`으로 반환한다 | `S3.RestoreAlreadyInProgressException`의 `Catch`와 일치하지 않아 파일이 실패한다 | `S3.S3Exception`을 잡아 완료 대기 루프로 보낸다 |
| 4 | 스테이트 머신의 역할이 로그 대상을 구성할 수 있다 | 배포가 `The state machine IAM Role is not authorized to access the Log Destination`로 실패한다 | 역할에 `logs:CreateLogDelivery`와 관련 권한이 있다 |
| 5 | `delete`와 `restore` 함수에 `s3:ListBucket`이 있다. 이 권한이 없는 호출자는 존재하지 않는 키에 대한 `HeadObject`에서 404가 아니라 403을 받는다 | 삭제 후의 재시도와 `reconcile`이 403으로 실패한다 | `s3:ListBucket`을 IAM과 Access Point 정책 양쪽에서 허용한다 |
| 6 | CloudWatch 알람이 KMS로 암호화된 토픽에 게시할 수 있다. 키 정책과 토픽 정책 모두 `cloudwatch.amazonaws.com`을 허용해야 한다 | 알람 알림이 `CloudWatch Alarms is not authorized to perform: SNS:Publish`로 실패한다 | 두 정책 모두 해당 스테이트먼트를 갖는다 |
| 7 | 스테이트 머신의 역할이 `ecs:runTask.sync` 상태에 필요한 `events:PutRule` 등의 권한을 갖는다. Fargate 없이(`FargateImageUri`가 비어 있음)도 정의에는 이 상태가 있으므로 생성 시에 검사된다 | 배포가 `is not authorized to create managed-rule`로 실패한다 | 권한이 `UseFargate` 조건 밖에 있다 |
| 8 | Active Directory에 가입한 SVM의 Access Point는 데이터 작업을 위해 AD 도메인 컨트롤러에 도달할 수 있어야 한다 | 도메인 컨트롤러에 도달할 수 없으면 약 3~5분 뒤부터 Access Point에 대한 `ListObjectsV2`, `GetObject`, `PutObject`가 `AccessDenied`가 아니라 `InvalidBucketState`("The request is not valid for the current state of the bucket")로 실패하고, `HeadBucket`은 성공과 `409 Conflict`를 번갈아 반환한다(ONTAP 9.19.1P4D1, 2회 관측). 규칙을 되돌리자 5분 이내에 복구되었다 | 이 패턴에는 전용 처리가 없다. 도메인 컨트롤러로 가는 경로(보안 그룹)를 열어 둔다. `HeadBucket`의 성공은 도달 가능하다는 증거가 되지 않는다 |
### 실기 통합 실행에서 확인한 동작
이 패턴의 설계는 다음 동작을 전제로 합니다.
- `selection=ATIME`에서는 이 패턴 자신의 읽기가 `accessed_time`을 갱신합니다. `dryRun=true`로 한 번 돌리면 해시 계산을 위한 읽기로 파일의 atime이 실행 시각이 되어, 같은 입력으로 `dryRun=false`를 돌려도 아무것도 선택되지 않을 수 있습니다. 0건으로 종료된 것은 한 번입니다. 다른 7개 파일 실행에서는 dry run과 실제 실행 사이에 atime을 되돌린 기록이 없는데도 dry run 직후의 실제 실행이 7개 파일을 선택했습니다. 원인은 특정하지 못했습니다. dry run 직후에 같은 후보로 실제 실행을 하려면 `selection=MTIME`을 사용하세요(`LastModified`는 읽기로 바뀌지 않습니다). `touch -a` 약 10초 뒤에 `selection=ATIME`을 실행하는 점검은 10회 중 10회 모두 두 파일을 선택했습니다(후보가 0건이던 1회는 재현되지 않았습니다). dry run의 복사도 파일을 읽으므로 atime은 복사 시각이 됩니다
- ETag에 대해, 공식 기재와 이 환경에서의 측정은 다음과 같습니다. 공식 페이지([Access point compatibility](https://docs.aws.amazon.com/fsx/latest/ONTAPGuide/access-points-for-fsxn-object-api-support.html), 2026-11-26 열람)에는 "The ETag reflects changes only to the contents of an object, not its metadata"라고 되어 있습니다. 이 환경에서의 1회 측정에서는 크기와 mtime이 같고 내용이 다른 파일 3개가 같은 ETag를 반환했습니다. 따라서 이 패턴은 삭제 전의 ETag와 크기 확인으로는, 크기와 mtime을 바꾸지 않는 내용 변경을 검출할 수 없는 것으로 취급합니다. 크기는 같지만 mtime이 갱신된 덮어쓰기는 승인 대기 중에 검출되었습니다(5.5 GiB를 포함한 7개 파일 실행의 3단계와, 제외와 승인을 확인한 실행의 실제 실행) [E-023]
- Access Point를 통해 디렉터리의 마지막 파일을 삭제하면 비게 된 상위 디렉터리도 함께 사라집니다(제외와 승인을 확인한 실행에서 확인). 복원의 `CopyObject`가 상위 디렉터리를 다시 만듭니다
- 복원된 파일의 소유자는 0:1, 모드는 644, 수정 시각은 복원한 시각이었습니다. NFS로 볼륨을 마운트한 호스트에서 생성된 `reapply.sh`를 root로 실행하면 원래의 uid, gid, mode, mtime(1234:5678, 640, 2020-01-02 03:04:05)으로 돌아왔고 내용의 SHA-256은 바뀌지 않았습니다
- 복원 스테이트 머신은, 아카이브용 버킷에 사본이 있으면 `CHANGED`로 남은 파일도 선택합니다. Access Point에 같은 키가 이미 있으면 `EXISTS`로 남기고 덮어쓰지 않습니다(제외와 승인을 확인한 실행의 복원에서 1회 확인)
- 5.5 GiB 파일의 `Expedited` 복원 요청이 접수되었고 약 4분 이내에 완료되었습니다
- 승인되지 않은 실행은 `ApprovalTimeoutHours=1`에서 승인 대기가 1시간 0분 11초 뒤에 `States.Timeout`으로 끝나고, 거부 쪽 `summarize`로 가서 `SUCCEEDED`로 끝났습니다. 항목은 `VERIFIED` 그대로, 파일은 볼륨에 남았고, 태스크 토큰 파라미터는 `summarize`가 삭제했습니다
- 승인 대기 중에 멈춘 실행은 태스크 토큰을 남겼습니다. `watchdog` 함수는 저장된 지 2시간 14분 뒤(승인 타임아웃 1시간에 1시간을 더한 시간, 스케줄은 15분마다)에 그것을 삭제했습니다. CloudTrail의 `DeleteParameter` 이벤트(`watchdog` 함수의 역할이 수행)로 확인했습니다
- 삭제 전에 볼륨 스냅샷을 만들어 두면, 삭제한 파일은 NFS에서는 `.snapshot/<name>/<path>`, Access Point에서는 키 `.snapshot/<name>/<path>`로 읽을 수 있었습니다. NFS에서 `cp -p`로 되돌리면 소유자, 모드, mtime이 유지되었습니다. Access Point를 통해 `.snapshot/...` 키에서 `CopyObject`로 되돌리면 소유자는 Access Point 사용자(0:1, 644), mtime은 복사 시각이 되었습니다. SHA-256은 두 경우 모두 일치했습니다.
- 파일을 쓴 뒤에 만든 스냅샷이 없으면 1 GiB 파일을 삭제했을 때 용량이 10초 안에 돌아왔습니다. 그 스냅샷이 있으면 스냅샷 사용량은 1,253 MiB로 스냅샷 예약 1,024 MiB를 넘었고, 약 229 MiB가 볼륨의 사용량으로 넘어갔습니다. 사용량이 약 240 MiB 남은 것과 일치합니다
- Access Point의 파일 시스템 사용자가 root 이외의 UNIX 사용자(`pcuser`, uid 65534)인 경우, 그 사용자가 소유한 디렉터리의 파일은 삭제되었습니다. root가 소유한 755 디렉터리에서는 복사는 되었지만 `DeleteObject`가 `AccessDenied`가 되어 항목은 `DELETING`으로 남고, 실행은 `SUCCEEDED`로 끝났으며 `summarize`의 결과는 `COMPLETED_WITH_ERRORS`, 파일은 남았습니다
- 2세대 Multi-AZ(`MULTI_AZ_2`, HA 쌍 1개, 384 MBps, ONTAP 9.19.1P4D1)에서는 3개 파일의 아카이브, 승인, 삭제, `Expedited` 복원이 통과해 `RESTORE_VERIFIED`가 되었습니다. NTFS 스타일 볼륨(Active Directory에 가입하지 않은 워크그룹 CIFS 서버의 로컬 Windows 사용자를 쓰는 Access Point)에서는 3개 파일의 아카이브, 삭제, `Expedited` 복원이 통과했고 SHA-256은 원본과 일치했습니다.
- 51 GiB(54,760,833,024 B) 파일을 Access Point에서 범용 버킷으로 `aws s3 cp`로 복사했습니다(8 MiB `UploadPartCopy` 6,528개 파트의 멀티파트 복사). 3분 9초가 걸렸고 클라이언트의 NIC를 지난 것은 25 MB, 복사본의 SHA-256은 일치했습니다. 패턴 자체를 거친 확인은 아닙니다. 패턴은 `allowOversize`가 없으면 50 GiB를 넘는 파일을 제외합니다
- Access Point 정책이 없어도(`NoSuchAccessPointPolicy`) 같은 계정에서는 스택의 IAM 역할만으로 승인, 선택, 복사, `HeadObject`, 삭제가 통과했습니다(256 KiB 파일 2개, `DEEP_ARCHIVE`, 2026-12-06 UTC, 1회). 따라서 `tools/render_access_point_policy.py`가 만드는 정책은 같은 계정 안에서는 필수가 아니라 권한을 더 좁히는 추가 제한입니다
- SnapMirror 대상(같은 SVM 안, 정책 `MirrorAllSnapshots`, DP 볼륨). 패턴이 3개 파일을 삭제한 뒤에도 다음 업데이트까지는 대상에 그 파일이 남아 있었습니다. NFS에서 `cp -p`로 되돌리자 소유자, 모드, mtime이 유지되었고 SHA-256은 일치했습니다. 1회 업데이트한 뒤에는 삭제한 파일이 대상의 활성 파일 시스템에 없었습니다. 직전 SnapMirror 스냅샷에는 있었고 새 스냅샷에는 없었습니다. 따라서 `MirrorAllSnapshots`에서는 삭제한 파일이 대상에 남는 것은 다다음 업데이트까지이며, 그 파일을 포함한 스냅샷을 남기는 방법(볼트 또는 소스에 남기는 스냅샷)이 없으면 사라집니다. 보존 정책은 시도하지 않았습니다(1회)
- Active Directory에 가입한 SVM(AWS Managed Microsoft AD, `FileSystemAdministratorsGroup`은 "Domain Admins", 중간 OU 포함, NTFS 스타일 볼륨, Access Point 사용자는 도메인 사용자)에서 3개 파일의 아카이브, 승인, 삭제, `Expedited` 복원이 통과해 `RESTORE_VERIFIED`가 되었고 SHA-256은 일치했습니다. 디렉터리 컨트롤러의 보안 그룹의 인바운드 규칙을 모두 취소해 도메인 컨트롤러에 도달할 수 없게 하자, 약 3~5분은 작업이 계속 통과했고 그 뒤에는 해당 Access Point에 대한 `ListObjectsV2`, `GetObject`, `PutObject`가 `AccessDenied`가 아니라 `InvalidBucketState`("The request is not valid for the current state of the bucket")로 실패했으며, `HeadBucket`은 성공과 `409 Conflict`를 번갈아 반환했습니다. 같은 파일 시스템에서 AD에 가입하지 않은 SVM의 Access Point는 계속 동작했습니다(대조). 규칙을 되돌리자 5분 이내에 복구되었습니다. 하나의 세션에서 2회 관측했습니다(ONTAP 9.19.1P4D1)
- `allowOversize: true`로 51 GiB(54,760,833,024 B) 파일을 패턴에 통과시켰습니다(Fargate arm64, 2 vCPU, 8 GiB, `GLACIER`). 선택, 해시 계산, 복사는 Fargate에서 수행되었고 시작부터 승인 요청까지 13분이었습니다. 원장의 SHA-256은 NFS에서 계산한 값과 일치했고, 아카이브용 버킷의 오브젝트는 길이가 같고 CRC64NVME가 있었으며, 승인 뒤 `DELETED`가 되었습니다(1회). 이 파일을 `Standard`(`GLACIER`)로 복원하니 요청부터 복원 완료까지 약 3시간 5분이 걸렸습니다(1회)
### 확인하지 않은 것
- S3의 HTTP 503 `SlowDown`을 받았을 때의 재시도(실행 중에는 발생하지 않았습니다). S3 서비스 모델에 `SlowDown` 오류 형식은 없으며, 실제 실행에서 본 모델에 없는 오류 2개(복원 요청 중복의 409, 전제 조건 불일치의 412)는 모두 `S3.S3Exception`으로 반환되었습니다. 그래서 S3 SDK 통합 태스크는 `S3.SlowDownException`과 함께 `S3.S3Exception`도 재시도합니다(412도 최대 3회 재시도한 뒤 파일이 `CHANGED`가 됩니다). 사유 구분: 기술적으로 어려움(의도적으로 일으킬 수 없음)
- `kms:Verify`의 스로틀링. 사유 구분: 기술적으로 어려움(KMS 할당량을 넘는 요청 속도가 필요함)
- Windows 클라이언트의 SMB. 사유 구분: 범위 외(이 패턴은 SMB를 사용하지 않음)
- SNS와 Parameter Store 이외의 승인 경로. 사유 구분: 범위 외(패턴이 구현하지 않음)
### 삭제 전 확인에 남는 쓰기 구간
삭제 전 확인에는 쓰기 구간이 하나 남습니다. Access Point의 `DeleteObject`는 조건부 삭제를 지원하지 않으므로, `HeadObject`로 확인한 뒤 삭제하기까지 사이에 덮어써도 검출되지 않습니다. 이 구간은 API 호출 1회 왕복 분량입니다.
## 처리 흐름
### 아카이브

![구성도. AWS Step Functions가 AWS Lambda, AWS Fargate, Amazon DynamoDB를 호출하고 승인을 요청한다. 파일은 볼륨에서 S3 Access Points를 거쳐 S3 Glacier 버킷으로 복사되며 두 번째 버킷은 선택 사항이다.](https://raw.githubusercontent.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/f33cd7bcc1e8579e376de6ff3fd0d7ea045e1050/docs/_assets/images/png/archive-direction-flow-en@2x.png)

[어두운 배경 버전](https://raw.githubusercontent.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/f33cd7bcc1e8579e376de6ff3fd0d7ea045e1050/docs/_assets/images/png/archive-direction-flow-en-dark@2x.png)

입력에서 `olderThanDays`는 필수이며, `dryRun`의 기본값은 `true`입니다. `RequireSeparateApprover=true`(기본값)일 때 `dryRun=false` 실행에는 `requestedBy`에 시작한 주체의 ARN이 필요합니다.
| 단계 | 처리 | 구현 |
|---|---|---|
| 1. 선택 | `MTIME`: Access Point `ListObjectsV2`의 `LastModified`. `ATIME`: ONTAP REST API의 `accessed_time`(VPC 내부 Lambda). 제외 조건을 적용한다(아래 표) | `select`, `ontap_rest` |
| 2. 기록 | 크기, ETag, SHA-256, CRC64NVME, 가져올 수 있으면 uid, gid, mode, mtime, atime을 원장에 기록. 5 GiB 이하는 Lambda, 초과분은 Fargate | `record`, Fargate 태스크 |
| 3. 복사 | 5 GiB 이하는 SDK 통합 `copyObject`(`SHA256`, 원장의 ETag를 `CopySourceIfMatch`에 지정). 초과분은 Fargate 멀티파트 복사(`CRC64NVME`) | Step Functions, Fargate |
| 4. 대조 | 버킷 `HeadObject`(`ChecksumMode=ENABLED`)의 크기와 체크섬을 원장과 비교한다. 일치하지 않으면 `MISMATCH`로 남기고 삭제 대상에서 제외한다 | `ledger` |
| 5. 두 번째 복사(선택) | Access Point에서 같은 리전의 다른 버킷으로 복사하고 같은 대조를 한다. 불일치하면 삭제 대상에서 제외한다 | Step Functions, `ledger` |
| 6. 승인 요청 | 일치한 목록을 `manifests/<runId>.json`에 쓰고, SNS로 알리고, `waitForTaskToken`으로 기다린다. 사본이 하나뿐인 경우와 복원할 수 없는 파일이 있는 경우에는 알림에 그 내용이 기재된다 | `approval` |
| 7. 승인 기록 | `dryRun=false`일 때만. 승인자가 시작한 주체와 같으면 거부한다. 그렇지 않으면 목록의 각 파일을 원장에서 `VERIFIED`에서 `APPROVED`로 옮기고 `manifests/<runId>-approval.json`을 쓴다 | `approval` |
| 8. 삭제 | 원장에서 `APPROVED`인 파일만. 파일마다 ETag와 크기를 확인하고, 같으면 `DeleteObject`. 다르면 `CHANGED`로 남긴다 | `delete` |
| 9. 기록 | `manifests/<runId>-result.json`과 EMF 메트릭(건수, 바이트 수, 제외 건수). `DELETING` 또는 `APPROVED` 항목이 남아 있으면 `COMPLETED_WITH_ERRORS` | `summarize` |
`dryRun=true`여도 6단계까지는 진행됩니다. 즉 복사는 수행되며, 아카이브용 클래스의 보관 요금(최소 보관 기간이 있습니다)이 발생합니다. 시험할 때는 `maxFiles`를 작게 하세요. 삭제는 수행되지 않습니다.
원장의 상태는 `SELECTED`, `RECORDED`, `COPIED`, `VERIFIED`, `APPROVED`, `DELETING`, `DELETED`, `RESTORED`, `RESTORE_VERIFIED` 순으로 진행되며, 중간 출구가 `CHANGED`, `MISMATCH`, `FAILED`, `SKIPPED_TOO_LARGE`, `RESTORE_MISMATCH`, `RESTORED_IN_BUCKET`입니다. 삭제할 수 있는 것은 `APPROVED`인 파일(두 번째 복사를 필수로 한 경우에는 그 대조도 끝난 것)뿐입니다.

이미 사용한 `runId`는 입력 오류입니다. 중단된 실행을 이어서 하려면 같은 `runId`와 `"resume": true`를 지정합니다(아래의 "중단된 삭제로부터의 복구" 참조). 아카이브 키에 `runId`가 들어 있으므로, dry run과 실제 실행, 또는 덮어쓴 뒤의 재아카이브가 서로의 오브젝트를 덮어쓰지 않습니다. 버저닝이 없으면 덮어쓰기는 이전 오브젝트를 삭제하며, 최소 보관 기간이 있는 클래스에서는 조기 삭제 요금이 될 수 있습니다.

선택에서 제외되는 것:

| 조건 | 기본값 | 이유 |
|---|---|---|
| 50 GiB 초과 | 제외하고 원장에 `SKIPPED_TOO_LARGE`로 기록한다. `allowOversize: true`로 포함할 수 있다 | 공식 페이지([Access point compatibility](https://docs.aws.amazon.com/fsx/latest/ONTAPGuide/access-points-for-fsxn-object-api-support.html), 2026-11-26 열람)에는 "Maximum object size is 50 GiB for uploads, but you can download objects larger than that"라고 되어 있다. 복원은 Access Point를 통해 쓰기 때문에, 그보다 큰 파일은 Access Point로 복사하지 않는다. S3 Glacier 복원은 요청하고, 원장에 `RESTORED_IN_BUCKET`을 기록하며, 운영자가 버킷의 키에서 직접 다운로드한다 [E-021] |
| `MinFileSizeBytes` 미만 | 131,072 바이트(128 KiB). 입력의 `minSizeBytes`로 바꿀 수 있다 | [Comparing the Amazon S3 storage classes](https://docs.aws.amazon.com/AmazonS3/latest/userguide/storage-class-intro.html#sc-compare)(2026-11-26 열람)에 따르면 Standard-IA와 Glacier Instant Retrieval은 오브젝트당 최소 128 KB로 청구되고, Glacier Flexible Retrieval과 Deep Archive는 오브젝트당 40 KB의 메타데이터가 더해진다(32 KB는 해당 클래스의 요율, 8 KB는 Standard의 요율). 작은 파일에서는 데이터 자체보다 커진다 |
| `ExcludePatterns`(glob), `ExcludePrefixes` | `ExcludePatterns`는 아래 목록, `ExcludePrefixes`는 비어 있음 | 스택의 값은 항상 적용되며, 입력의 `excludePatterns`와 `excludePrefixes`는 추가만 할 수 있다. 법적 보존 대상의 prefix는 여기에 넣는다 |

Iceberg, Delta, Hive 테이블의 데이터 파일, 가동 중인 데이터베이스의 파일, VM 디스크 이미지(`*.vmdk`, `*.vhd`, `*.qcow2` 등)는 항상 제외하세요. 이 패턴은 파일을 하나씩 옮기며, 테이블 메타데이터나 파일을 열어 둔 프로세스에 대해서는 아무것도 알지 못합니다. 테이블은 테이블 자체의 기능(파티션 분리, 스냅샷 만료)으로 정리하고, 그 후에 남은 경로만 대상으로 하세요. 법적 보존 대상인지는 법무 담당 부서가 판단할 일이며, 이 패턴은 판단하지 않습니다.
`ExcludePatterns`의 기본값은 완전한 목록이 아니라 출발점이며, 실제 사고가 나기 쉬운 파일 유형을 나열한 것입니다. VM 디스크 이미지(`*.vmdk`, `*.vhd`, `*.vhdx`, `*.vdi`, `*.qcow2`)는 VM이 열려 있는 동안 계속 기록되므로 파일 단위로 옮기면 손상된 사본이 됩니다. 데이터베이스의 데이터·로그 파일(SQL Server의 `*.mdf`, `*.ndf`, `*.ldf`, MySQL InnoDB의 `*.ibd`, Oracle의 `*.dbf`)은 데이터베이스가 열어 두고 기록합니다. 테이블 형식의 메타데이터 디렉터리(Delta의 `_delta_log/`, Hudi의 `.hoodie/`, Iceberg의 `metadata/`)는 데이터 파일의 목록을 가지므로, 데이터 파일만 옮기면 테이블이 깨집니다. 일치 판정은 대소문자를 구분합니다(`*.VMDK`는 일치하지 않음). Iceberg가 아니더라도 이름이 `metadata/`인 디렉터리는 제외됩니다. `*.parquet` 같은 테이블 데이터 파일은 기본값에 넣지 않았습니다. 환경에 맞는 패턴을 추가하세요. 볼륨에 이런 파일이 전혀 없는 경우에만 비워 두세요.
### 복원
입력은 `runId`와 `keys` 또는 `prefix` 중 정확히 하나입니다. `tier`(기본값 `Bulk`)와 `days`(기본값 7)를 지정할 수 있습니다.
1. 원장에서 `DELETED`인 파일을 선택한다. 아카이브용 버킷에 사본이 있으면 `DELETING`과 `CHANGED`인 파일도 선택한다(중단된 삭제로 남은 항목을 복원할 수 있도록)
2. Access Point에 같은 키가 이미 있으면 `EXISTS`로 남기고 덮어쓰지 않는다
3. S3 Glacier Flexible Retrieval과 S3 Glacier Deep Archive의 오브젝트에는 `RestoreObject`를 요청한다(S3 Glacier Instant Retrieval은 불필요)
4. 완료 대기는 폴링입니다(`RestorePollMinutes`마다 `HeadObject`의 `Restore` 헤더를 읽고, `RestoreMaxWaitHours`에서 중단). EventBridge의 `Object Restore Completed`는 사용하지 않습니다. 버킷의 EventBridge 알림은 활성화되어 있으므로 나중에 전환할 수 있습니다
5. 버킷에서 Access Point로 `CopyObject`(5 GiB 초과는 Fargate). 원장을 `RESTORED`로 한다
6. 복원된 파일을 Access Point를 통해 다시 읽어 해시를 계산하고, 원장의 SHA-256, CRC64NVME, 크기와 비교한다(5 GiB 초과는 Fargate). 일치하면 `RESTORE_VERIFIED`, 다르면 `RESTORE_MISMATCH`
7. `RESTORE_VERIFIED`인 파일만을 대상으로, 속성 재설정용 스크립트 `manifests/<runId>-reapply.sh`를 쓴다

50 GiB(Access Point의 업로드 상한)를 넘는 파일은 S3 Glacier 복원을 요청하고, 복원이 끝난 뒤 Access Point로는 복사하지 않습니다. 원장은 `RESTORED_IN_BUCKET`이 되고 이유가 `restoreNote`에 남습니다. 복원된 파일은 아카이브용 버킷의 `archiveKey`에 있으므로 `aws s3 cp s3://<아카이브용 버킷>/<archiveKey> <저장 위치>`로 다운로드합니다(임시 사본은 `days`에 지정한 일수가 지나면 사라집니다). 마지막 단계(`reapply`)의 결과는 `RESTORE_MISMATCH` 파일, `RESTORED`인 채 대조되지 않은 파일, 실패했거나 대기 한도를 넘은 파일(`failed`), 버킷에만 복원한 파일(`restoredInBucketOnly`: 버킷, `archiveKey`, `s3Uri`) 중 하나라도 있으면 `outcome`이 `COMPLETED_WITH_ERRORS`가 되고, 없으면 `COMPLETED`입니다.AWS에서 1회 확인했습니다(2026-12-06, ap-northeast-1, 51 GiB 파일, `Standard`). 이미 복원된 오브젝트에 대한 복원은 1분 이내에 `RESTORED_IN_BUCKET`으로 끝났고, 결과는 `COMPLETED_WITH_ERRORS`와 `restoredInBucketOnly`의 S3 URI였습니다. 그 오브젝트를 `aws s3 cp`로 NFS 볼륨에 복사하는 데 420초가 걸렸고, SHA-256은 원본 파일과 일치했습니다.

복원된 파일의 소유자는 0:1, 모드는 644, 수정 시각은 복원한 시각이었습니다(위 환경에서 확인). 원래 값은 `CopyObject`로는 복원되지 않습니다.
`RESTORE_MISMATCH` 파일은 기본적으로 복원 대상으로 선택하지 않습니다. Access Point에 있는 사본이 원장과 일치하지 않은 항목이며, 그대로 선택하면 `EXISTS`로 남기 때문입니다. 다시 하려면 복원 입력에 `"retryMismatched": true`(JSON 불리언)를 지정합니다. 이 경우에만 해당 `runId`의 원장이 지금 `RESTORE_MISMATCH`인 항목만 대상이 되며, Access Point에 있는 불일치 사본을 버킷의 사본으로 덮어씁니다. 다른 상태의 항목은 이 지정을 해도 기존 파일을 덮어쓰지 않습니다. 덮어쓴 뒤에는 기존과 같은 다시 읽기로 `RESTORE_VERIFIED` 또는 `RESTORE_MISMATCH`가 됩니다.

티어별 복원 대기(S3 Glacier Flexible Retrieval, 1회에 256 KiB 파일 2개, `MapConcurrency=1`): `Standard`는 첫 번째 파일이 요청 3시간 10분 뒤, 두 번째 파일이 6시간 17분 뒤에 복원되었습니다. `Bulk`는 첫 번째 파일이 요청 5시간 28분 뒤에 복원되었고, 두 번째 파일은 10시간 54분 뒤에 복원되었습니다. 복원 스테이트 머신은 Map 안에서 `MaxConcurrency` = `MapConcurrency`로 파일마다 복원 요청과 완료 대기를 합니다. 기본값 1에서는 두 번째 파일의 복원 요청이 첫 번째 파일이 복원된 뒤에 전송되므로, N개 파일의 실행은 복원 시간의 약 N배가 걸립니다. 이 동작이 바뀔 때까지는 대기가 긴 티어로 복원할 때 `MapConcurrency`를 올리세요. 이 값은 아카이브할 때의 복사 병렬도도 정합니다. 51 GiB(54,760,833,024 B) 파일 1개의 `Standard` 복원(`GLACIER`)은 요청 약 3시간 5분 뒤에 완료되었습니다(1회). S3 Glacier Deep Archive의 256 KiB 파일 2개를 `Standard`, `MapConcurrency=4`로 복원했더니(1회), 첫 번째 파일은 요청 약 8시간 21분 뒤, 두 번째 파일은 그 5분 뒤(`RestorePollMinutes=5` 폴링 간격)에 복원되었고 둘 다 `RESTORE_VERIFIED`였습니다. `MapConcurrency`가 4이므로 두 복원 요청은 시작 시점에 함께 전송되어 파일끼리 기다리지 않았습니다.
### 가져오기

![구성도. AWS Step Functions가 승인을 요청하고, 가져올 S3 버킷의 객체는 S3 Glacier이면 복원한 뒤 S3 Access Points를 거쳐 볼륨으로 복사하고 다시 읽는다. 이미 있는 키는 덮어쓰지 않는다.](https://raw.githubusercontent.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/f33cd7bcc1e8579e376de6ff3fd0d7ea045e1050/docs/_assets/images/png/ingest-from-bucket-en@2x.png)

[어두운 배경 버전](https://raw.githubusercontent.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/f33cd7bcc1e8579e376de6ff3fd0d7ea045e1050/docs/_assets/images/png/ingest-from-bucket-en-dark@2x.png)

버킷에 있는 객체를 Access Point를 통해 FSx for ONTAP 볼륨으로 복사하는 방향입니다. 아카이브와 반대 방향이며, 원본 버킷의 객체도 Access Point의 파일도 삭제하지 않습니다. 복사할 대상은 원장이 아니라 원본 버킷의 목록(`prefix`) 또는 지정한 키(`keys`)에서 고릅니다. 아카이브, 복원과는 별도의 스테이트 머신(스택 출력 `IngestStateMachineArn`)이며, 배포 시 파라미터 `IngestSourceBucketName`에 원본 버킷 이름을 넣었을 때만 만들어집니다. 입력의 `sourceBucket`은 이 버킷 하나와 같아야 하고, IAM도 이 버킷의 읽기로 한정합니다. 아카이브용 버킷은 원본이 될 수 없습니다.

| 입력 | 필수 | 기본값 | 내용 |
|---|---|---|---|
| `runId` | 필수 | | 원장의 분류 키. 이미 사용한 `runId`는 입력 오류 |
| `sourceBucket` | 필수 | | `IngestSourceBucketName`과 같은 버킷 |
| `prefix` 또는 `keys` | 둘 중 하나 | | 원본 버킷 목록에 쓰는 접두사 또는 키의 배열. 끝이 `/`인 키(폴더 마커)는 제외 |
| `targetPrefix` | 선택 | 비어 있음 | Access Point 위의 위치. 키는 `<targetPrefix><원본 키>`(`prefix`는 자르지 않음) |
| `tier`, `days` | 선택 | `Bulk`, 7 | S3 Glacier Flexible Retrieval과 S3 Glacier Deep Archive의 복원. 복원과 같음 |
| `requireApproval` | 선택 | `true` | JSON 불리언. 문자열 `"false"`는 입력 오류 |
| `requestedBy` | 승인이 있고 `RequireSeparateApprover=true`일 때 필수 | | 실행을 시작하는 주체의 ARN(자기 신고) |
| `maxFiles` | 선택 | 100 | 1회 실행의 상한. 최대 1,000 |

`requireApproval`의 기본값은 `true`입니다. 생략하면 목록을 `manifests/<runId>.json`에 쓰고 사람의 승인을 기다리며, 승인 전에는 아무것도 복사하지 않습니다. 승인을 생략하려면 `"requireApproval": false`를 JSON 불리언으로 전달합니다.

1. 원본 버킷의 목록을 가져오고(`keys`는 `HeadObject`), 객체마다 크기, ETag, 스토리지 클래스, 전체 체크섬, `file-owner`, `file-group`, `file-permissions`, `file-mtime` 메타데이터를 원장에 `INGEST_LISTED`로 기록합니다. 항목에는 `direction: INGEST`가 붙습니다
2. `requireApproval: true`이면 아카이브와 같은 `approval` 함수, 작업 토큰, SNS 알림, `ApprovalValidityHours`, `ApprovalSigning`으로 승인을 요청합니다. 시작한 주체와 같은 주체의 승인은 `APPROVAL_REFUSED`입니다. 승인된 항목은 `INGEST_APPROVED`가 되고, 거부와 시간 초과는 `REJECTED_OR_TIMED_OUT`으로 끝나며, 어느 쪽도 아무것도 복사하지 않습니다. `false`이면 기다리지 않고 3으로 진행합니다
3. 객체마다, 승인이 있으면 현재 실행이 `INGEST_APPROVED`로 만든 항목이고 유효 기간 안인지 확인합니다. Access Point에 같은 키가 있으면 `EXISTS`를 기록하고 덮어쓰지 않습니다
4. S3 Glacier Flexible Retrieval과 S3 Glacier Deep Archive의 객체는 `RestoreObject`를 요청하고 `RestorePollMinutes`마다 완료를 확인합니다(복원과 같음)
5. 50 GiB를 넘는 객체는 Access Point로 복사하지 않고 `RESTORED_IN_BUCKET`을 기록합니다(`restoreNote`와 `s3Uri`가 남음). 버킷에서 `aws s3 cp s3://<원본 버킷>/<키> <NFS 마운트 경로>`로 복사합니다
6. 원본 객체가 전체 체크섬(CRC64NVME 또는 단일 파트 업로드의 SHA-256)을 가지면 그 값을 기대값으로 씁니다. 없으면(멀티파트 SHA-256은 파트 값의 합성이라 파일 전체의 값과 비교할 수 없음) `ingest` 함수가 복사 전에 원본을 읽어 SHA-256과 CRC64NVME를 계산합니다
7. `CopyObject`로 Access Point에 복사합니다. 목록 시점의 ETag를 `CopySourceIfMatch`에 지정하므로, 목록 이후 원본이 바뀌면 실패합니다. 5 GiB를 넘는 것은 Fargate 멀티파트 복사입니다. 원장은 `INGESTED`가 됩니다
8. Access Point에서 다시 읽어 SHA-256과 CRC64NVME를 계산하고, 기대값 및 크기와 비교합니다. 일치하면 `INGEST_VERIFIED`, 다르면 `INGEST_MISMATCH`입니다. 5 GiB를 넘는 것은 Fargate로 다시 읽습니다

실행의 마지막에 `manifests/<runId>-result.json`을 쓰고, EMF 메트릭(`IngestVerified`, `IngestMismatch`, `IngestExists`, `IngestBytesCopied`)을 내고, 알림을 보내고, 남은 작업 토큰을 삭제합니다. `outcome`은 모든 객체가 `INGEST_VERIFIED` 또는 `EXISTS`이면 `COMPLETED`, 그 외가 남으면 `COMPLETED_WITH_ERRORS`입니다. `INGEST_MISMATCH` 파일은 Access Point에 남습니다. 이 방향은 아무것도 삭제하지 않으므로 제거할지는 결과를 보고 판단하십시오.

가져오기 항목은 아카이브 항목과 섞이지 않습니다. 항목에 `direction: INGEST`가 붙고, 상태 이름(`INGEST_LISTED`, `INGEST_APPROVED`, `INGESTED`, `INGEST_VERIFIED`, `INGEST_MISMATCH`, `EXISTS`)이 겹치지 않으며 `APPROVED`가 되지도 않으므로 `delete` 함수가 선택할 수 없습니다. 만일을 위해 `delete` 함수는 `direction`이 `INGEST`인 항목을 `NOT_APPROVED`로 거부하고, 복원의 선택도 이를 제외합니다.

원본 객체에 POSIX 메타데이터(`file-owner`, `file-group`, `file-permissions`, `file-mtime`. [Amazon S3 Files](https://docs.aws.amazon.com/AmazonS3/latest/userguide/s3-files-posix-permissions.html)와 [FSx for Lustre](https://docs.aws.amazon.com/fsx/latest/LustreGuide/posix-metadata-support.html) 가이드의 형식)가 있으면, `INGEST_VERIFIED` 파일에 대해 복원과 같은 형태의 `manifests/<runId>-reapply.sh`를 씁니다. 사용법은 "속성 재설정"과 같습니다. 모드는 하위 9비트만 쓰며 setuid 등은 이어받지 않습니다. 메타데이터가 없으면 소유자는 Access Point의 파일 시스템 사용자(이 환경에서는 0:1, 모드 644, 수정 시각은 복사 시각)가 됩니다.

```bash
aws stepfunctions start-execution --state-machine-arn <IngestStateMachineArn> \
  --input '{"runId": "ingest-001", "sourceBucket": "<IngestSourceBucketName>", "prefix": "incoming/", "targetPrefix": "imported/", "requestedBy": "<your IAM principal ARN>"}'
```
### 가져오기 확인 결과
환경은 2026-12-07(UTC), ap-northeast-1, 1세대 `SINGLE_AZ_1`(128 MBps), ONTAP 9.19.1P4D1, 이 확인을 위해 만든 UNIX 스타일 볼륨(Access Point 사용자는 UNIX root), `ApprovalSigning=true`, `ApprovalTimeoutHours=1`, `RestorePollMinutes=1`, `MapConcurrency=1`입니다. Fargate는 arm64의 2 vCPU와 8 GiB입니다. 각 케이스는 1회만 실행했습니다. 소요 시간은 Step Functions 실행 이력의 시각입니다.

| 케이스 | 결과 | 소요 |
|---|---|---|
| `requireApproval: false`, S3 Standard의 64 B와 1 MiB | 2건 모두 `INGEST_VERIFIED`. 기대값은 원본의 CRC64NVME. NFS로 읽은 SHA-256은 원본 파일과 일치 | 실행 전체 9.3초(파일별 1.9초와 2.4초) |
| 같은 2건을 `requireApproval` 생략(기본값 `true`)으로 | 승인 대기 중 Access Point의 대상은 0건, 원장은 `INGEST_LISTED`. 시작 27초 뒤 승인했고 2건 모두 `INGEST_VERIFIED` | 실행 전체 38.1초(승인 기록 2.2초, 복사와 확인 7.4초) |
| 승인 거부(`send-task-failure`) | `REJECTED_OR_TIMED_OUT`. Access Point는 0건, 원장은 `INGEST_LISTED` 그대로 | 거부부터 종료까지 0.7초 |
| 시작한 주체로 신고한 주체와 같은 주체의 승인 | `APPROVAL_REFUSED`. Access Point는 0건, 원장은 `INGEST_LISTED` 그대로 | 승인부터 종료까지 1.7초 |
| 승인 시간 초과(`ApprovalTimeoutHours=1`) | 승인 대기가 요청 1시간 0분 0초 뒤 `States.Timeout`으로 끝나고 `REJECTED_OR_TIMED_OUT`. Access Point는 0건, 원장은 `INGEST_LISTED` 그대로. 작업 토큰 파라미터는 삭제되어 있었음 | 시간 초과부터 종료까지 1.6초(실행 전체 3,602.5초) |
| S3 Glacier Flexible Retrieval의 256 KiB, `tier: Expedited` | `Expedited`가 수락되어 `Standard`로 바꿀 필요가 없었음. 복원 요청은 실행 0.8초 뒤. 1분 간격의 1회째 확인(61초 뒤)은 미완료, 2회째(122초 뒤)에 완료되어 `INGEST_VERIFIED` | 실행 전체 128.2초 |
| Access Point에 같은 키가 있음(Access Point 64 B, 원본 128 B) | `EXISTS`. Access Point의 파일은 64 B 그대로. 결과는 `COMPLETED` | 실행 전체 5.0초 |
| POSIX 메타데이터 포함(`file-owner` 1234, `file-group` 5678, `file-permissions` 0100640, `file-mtime` 2020-01-02 03:04:05 UTC) | `INGEST_VERIFIED`와 `reapply.sh`. 복사 직후 NFS에서는 0:1, 모드 644. `reapply.sh`를 root로 실행한 뒤에는 1234:5678, 모드 640, 수정 시각 2020-01-02 03:04:05 UTC. SHA-256은 그대로 | 실행 전체 5.9초 |
| 멀티파트 SHA-256으로 저장한 10 MiB(전체 값으로 쓸 수 없음) | 복사 전에 `ingest` 함수가 원본을 읽어 SHA-256과 CRC64NVME를 계산(0.6초). `INGEST_VERIFIED`. NFS의 SHA-256은 원본과 일치 | 실행 전체 6.3초 |
| 54,525,952,000 B(약 50.8 GiB, S3 Standard) | `RESTORED_IN_BUCKET`. Access Point는 0건. `s3Uri`가 결과에 남고 `outcome`은 `COMPLETED_WITH_ERRORS` | 실행 전체 5.1초 |
| 5,452,595,200 B(약 5.08 GiB, S3 Standard, Fargate) | 복사도 다시 읽기도 Fargate. `INGEST_VERIFIED`. NFS의 SHA-256은 원본과 일치. 소유자 0:1, 모드 644 | 실행 전체 257.8초(복사 태스크 150초, 다시 읽기 태스크 102초) |

이 확인에서는 `PutObject`로 S3에 둔 새 객체가 체크섬을 지정하지 않아도 CRC64NVME를 가지고 있었습니다(`HeadObject`의 `ChecksumType`은 `FULL_OBJECT`). 그래서 복사 전에 원본을 읽어 계산하는 경로가 동작한 것은 멀티파트 SHA-256의 1건뿐입니다.
### 중단된 삭제로부터의 복구
삭제 도중에 Lambda가 멈추거나 재시도를 다 써 버리면, 원장에 `DELETING` 또는 `APPROVED` 항목이 남을 수 있습니다. 결과에는 `COMPLETED_WITH_ERRORS`, `stuckDeleting`, `notDeleted`로 표시되고 `FilesStuckDeletingAlarm`이 울립니다. 같은 `runId`와 `"resume": true`로 아카이브 스테이트 머신을 시작하면 `reconcile`이 실행되어 아래와 같이 항목을 정리하고, 남은 파일에 대해 새로운 승인을 요청합니다.
| 원장 | Access Point | 결과 |
|---|---|---|
| `DELETING` | 파일 없음 | `DELETED`(삭제는 이루어졌다. `reconciled: true`) |
| `DELETING`, `APPROVED` | 파일 있음, ETag와 크기가 원장과 같음 | `VERIFIED`로 되돌림. 삭제하려면 새로운 승인이 필요 |
| `DELETING`, `APPROVED` | 파일 있음, 원장과 다름 | `CHANGED` |
| 둘 중 하나 | 그 항목을 쥐고 있는 실행이 아직 실행 중 | 손대지 않음 |
```bash
aws stepfunctions start-execution --state-machine-arn <ArchiveStateMachineArn> \
  --input '{"runId": "<runId>", "olderThanDays": 0, "resume": true, "dryRun": false, "requestedBy": "<your IAM principal ARN>"}'
```
`DELETING`으로 남은 항목을 되돌려야 할 때는, 복원 스테이트 머신이 아카이브용 버킷의 사본에서 복원합니다.
## 승인 조작
승인 알림에는 태스크 토큰을 포함하지 않습니다. 토큰은 AWS Systems Manager Parameter Store의 SecureString(`/<stack>/approvals/<runId>`)에 있습니다. 승인하는 사람은 그 파라미터를 읽을 권한과 `states:SendTaskSuccess` 권한을 가진 사람입니다.
```bash
TOKEN=$(aws ssm get-parameter --name /<stack>/approvals/<runId> --with-decryption --query Parameter.Value --output text)
aws stepfunctions send-task-success --task-token "$TOKEN" \
  --task-output "{\"approved\": true, \"approver\": \"$(aws sts get-caller-identity --query Arn --output text)\"}"
# 거부:
aws stepfunctions send-task-failure --task-token "$TOKEN" --error Rejected --cause "<reason>"
```
승인 후에 `approval` 함수가 `approver`와 시작 입력의 `requestedBy`를 비교합니다(`RequireSeparateApprover=true`, 기본값). 같은 주체이면 아무것도 `APPROVED`로 하지 않고 `APPROVAL_REFUSED`로 실행을 끝냅니다. 역할의 ARN과 그 역할의 세션 ARN은 같은 주체로 취급합니다. 그렇지 않으면 목록의 각 파일이 원장에서 `approvedBy`, `approvedAt`, 실행 ARN과 함께 `APPROVED`가 됩니다. `delete` 함수는 이 기록이 있는 파일만 삭제하며, 직접 호출해도 기록이 없는 파일은 삭제하지 않습니다.

`approver`와 `requestedBy`는 모두 호출자가 신고하는 값입니다. 원장의 `deletedBy`는 `approvedBy`에서 가져옵니다. 실제로 시작하고 승인한 주체는 CloudTrail의 `StartExecution`과 `SendTaskSuccess` 이벤트에 남습니다. 주체 단위로 직무 분리를 보장하려면 IAM에서 시작하는 역할과 승인하는 역할을 분리하세요. 시작한 주체와 승인자의 비교는 신고된 두 값의 비교입니다. 다른 주체가 승인했음을 강제하는 장치가 아니며, 강제한다고 주장하지 않습니다. 사후 통제는 CloudTrail의 `userIdentity`로, `StartExecution`과 `SendTaskSuccess`를 실행한 주체를 대조해 확인합니다.
### 승인의 유효 범위와 토큰의 취급
`delete` 함수가 삭제하는 것은 원장이 `APPROVED`이고, `approvalExecutionArn`이 현재 실행과 같고, `approvedAt`이 `ApprovalValidityHours`(기본값 24시간) 이내인 항목뿐입니다. 승인 후에 실행을 중지하면 `APPROVED` 항목이 남지만 다른 실행의 `claim`과 일치하지 않으므로, `delete` 함수를 직접 호출해도 `NOT_APPROVED`가 됩니다. 기간이 지난 승인도 같습니다. 남은 항목은 `reconcile`이 `VERIFIED`로 되돌립니다. `claim`에 중지된 실행 자신의 ARN(원장에 기록되어 있음)을 넘겨도, 그 실행이 `RUNNING`이 아니면 거부합니다. 실행의 상태를 읽을 수 없을 때도 거부합니다.

태스크 토큰은 승인이 성립했을 때(`approval` 함수), 시작한 주체와 같은 주체의 승인을 거부했을 때, 승인의 거부·타임아웃·실행 실패 후(`summarize`)에 삭제합니다. `summarize`에 도달하지 못하고 남은 토큰은 `watchdog`이 승인 타임아웃에 1시간을 더한 시간이 지난 것을 삭제합니다. 토큰은 스택의 고객 관리형 KMS 키(출력 `ApprovalTokenKeyArn`)로 암호화되어 있으므로, 읽으려면 `ssm:GetParameter`에 더해 그 키의 `kms:Decrypt`가 필요합니다.

승인자 역할의 IAM 정책 예시입니다. `states:SendTaskSuccess`와 `states:SendTaskFailure`는 IAM에서 리소스를 지정할 수 없어([Step Functions 인증 레퍼런스](https://docs.aws.amazon.com/service-authorization/latest/reference/list_awsstepfunctions.html), 2026-11-26 열람) [E-024] 이 스테이트 머신의 실행으로만 좁힐 수 없습니다. 토큰을 가진 사람이 그 실행에 응답할 수 있으므로, 좁힐 수 있는 것은 토큰을 읽는 경로입니다. 이 역할에 `StartExecution`을 부여하지 마세요.
```json
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Sid": "ReadApprovalToken",
      "Effect": "Allow",
      "Action": "ssm:GetParameter",
      "Resource": "arn:aws:ssm:<region>:<account>:parameter/<stack>/approvals/*"
    },
    {
      "Sid": "DecryptApprovalToken",
      "Effect": "Allow",
      "Action": "kms:Decrypt",
      "Resource": "<ApprovalTokenKeyArn>",
      "Condition": {"StringEquals": {"kms:ViaService": "ssm.<region>.amazonaws.com"}}
    },
    {
      "Sid": "ReportApproval",
      "Effect": "Allow",
      "Action": ["states:SendTaskSuccess", "states:SendTaskFailure"],
      "Resource": "*"
    }
  ]
}
```
## 승인 기록의 변조 탐지
원장(ledger)과 매니페스트는 평범한 데이터입니다. 테이블이나 버킷에 쓸 수 있는 주체는 누가 실행을 승인했는지, 파일의 체크섬이 무엇인지를 바꿀 수 있고, `delete` 함수는 그 변경을 그대로 따릅니다. `ApprovalSigning=true`(기본값)이면 수락한 승인마다 AWS KMS 비대칭 키로 서명하고 직전 서명에 연결하며, `delete` 함수는 삭제 전에 서명을 검증합니다. 이 설계는 공개된 두 가지 방식을 확장한 것입니다. [CloudTrail 로그 파일 무결성 검증](https://docs.aws.amazon.com/awscloudtrail/latest/userguide/cloudtrail-log-file-validation-intro.html)은 매시간 다이제스트 파일에 서명하고 그 서명이 직전 다이제스트의 서명을 포함합니다([사용자 지정 검증](https://docs.aws.amazon.com/awscloudtrail/latest/userguide/cloudtrail-log-file-custom-validation.html)). [AWS KMS 비대칭 서명](https://aws.amazon.com/blogs/security/digital-signing-asymmetric-keys-aws-kms/)은 키 정책이 서명할 수 있는 주체를 정하고, [Verify](https://docs.aws.amazon.com/kms/latest/APIReference/API_Verify.html) 호출은 CloudTrail에 기록됩니다. 변경을 탐지할 뿐 막지는 않으며, 이 패턴은 S3 Object Lock 같은 보존 설정을 사용하지 않습니다.
### 서명 대상, 서명하는 주체, 검증하는 주체
`approval` 함수는 승인을 수락하면(승인자 확인 후, 어떤 항목도 `APPROVED`로 바꾸기 전) 정규화한 JSON 페이로드(키 오름차순, 공백 없음, UTF-8, 부동소수점 없음)를 만들고 그 SHA-256을 스택의 키(`ECC_NIST_P256`, `ECDSA_SHA_256`)로 서명합니다. 페이로드에는 `version`, `runId`, `executionArn`, `approver`, `requestedBy`, `approvedAt`(원장에 쓰는 값과 같음), `manifestKey`, `manifestSha256`(저장된 매니페스트 객체의 SHA-256), `items`(원장에 있는 그대로의 key, size, ETag, sha256, crc64nvme를 key 순으로 정렬), `prevSignature`가 들어 있습니다. 기록 `manifests/<runId>-approval-signed.json`에는 페이로드, `payloadSha256`, base64 `signature`, `keyId`, `signingAlgorithm`이 들어 있습니다. 승인된 원장 항목에는 `approvalSigKey`와 `approvalPayloadSha256`이 붙습니다.
`prevSignature`는 체인의 선두, 즉 원장 항목 `#CHAIN`/`head`의 서명입니다. 선두는 직전 서명을 조건으로 하는 조건부 쓰기로 이동하므로, 동시에 일어난 두 승인이 같은 직전 서명을 이을 수 없습니다. 진 쪽은 새 선두를 읽고 다시 서명하며 최대 10번까지 시도하고, 그래도 안 되면 승인이 실패하여 아무것도 `APPROVED`가 되지 않습니다. 같은 승인의 재시도(Step Functions가 작업을 재시도합니다)는 첫 시도가 쓴 기록을 재사용합니다. 다른 실행이나 다른 승인자의 기록이 이미 있는 `runId`는 거부합니다.
| 작업 | 주체 | 강제 방법 |
|---|---|---|
| `kms:Sign` | `approval` 함수의 역할만 | 키 정책. 계정 루트 문장은 관리 작업만 나열하고 `kms:Sign`을 포함하지 않으므로 IAM 정책으로 다른 주체에게 서명을 허용할 수 없습니다 |
| `kms:Verify`, `kms:GetPublicKey` | `delete` 함수의 역할, 설정한 경우 `AuditPrincipalArn` | 키 정책, 그리고 역할의 IAM 정책에 있는 같은 권한 |
| 키 관리 | 계정 루트(키 정책 변경, 삭제 예약) | CloudTrail이 `PutKeyPolicy`와 `ScheduleKeyDeletion`을 기록합니다 |
`delete` 함수는 `DeleteObject` 전에(claim과 유효 기간 확인 후) 항목이 가리키는 기록을 읽고, `payload`에서 다이제스트를 다시 계산하고, 스택의 키 ID로 `kms:Verify`를 호출하며(파일 안의 `keyId`는 수정할 수 있으므로 쓰지 않습니다), 원장 항목과 서명된 항목을 비교합니다. 비교 대상은 `approvedBy`, `approvedAt`, 실행 ARN, `requestedBy`, 크기, ETag, 체크섬입니다. 기록이 없거나, `kms:Verify`가 실패하거나(또는 닿지 않거나), 하나라도 다르면 `NOT_APPROVED`(status는 `approval signature invalid`)를 반환하고 아무것도 삭제하지 않습니다. `ApprovalSigning=false`이면 키를 만들지 않으며 두 함수는 이전과 같게 동작합니다.
비용: 비대칭 KMS 키 1개, 승인 1회당 `Sign` 요청 1회, `delete` 함수가 삭제하도록 요청받은 파일 1개당 `Verify` 요청 1회입니다(검증한 기록은 한 번의 호출 안에서 캐시하며, 한 번의 호출은 파일 1개를 처리합니다). 단가는 여기에 적지 않습니다. 리전과 날짜를 확인하여 [AWS KMS 요금](https://aws.amazon.com/kms/pricing/)에서 가져오십시오. AWS에서 확인한 내용은 「[AWS에서의 확인 결과](#aws에서의-확인-결과)」에 있습니다.
### 감사 도구 실행
`tools/verify_approval_chain.py`는 `*-approval-signed.json`을 모두 나열해 `approvedAt` 순으로 정렬하고, 각 서명을 검증하며, 각 `prevSignature`가 직전 기록의 서명과 같은지, 마지막 서명이 원장의 체인 선두와 같은지 확인하고, 현재 저장된 매니페스트에서 `manifestSha256`을 다시 계산합니다. 기록마다 `OK` 또는 `BREAK` 한 줄을 출력하고, 하나라도 끊어져 있으면 종료 코드 1로 끝납니다. 아카이브 버킷의 `s3:GetObject`와 `s3:ListBucket`, 원장의 `dynamodb:GetItem`, `kms:Verify`가 필요합니다(`--offline-public-key`를 쓰면 `kms:Verify`는 필요 없습니다).
```bash
python3 tools/verify_approval_chain.py \
  --bucket <ArchiveBucketName> --table <LedgerTableName> --key-id alias/<stack>-approval-signing
# without a kms:Verify call, from the public key:
aws kms get-public-key --key-id alias/<stack>-approval-signing --query PublicKey --output text > approval-key.b64
python3 tools/verify_approval_chain.py \
  --bucket <ArchiveBucketName> --table <LedgerTableName> --offline-public-key approval-key.b64
```
### CloudTrail과의 대조
서명이 지키는 것은 원장과 매니페스트이지 사람이 아닙니다. 다음 대조로 기록과 CloudTrail이 본 내용을 연결합니다.
1. `SendTaskSuccess` 관리 이벤트와 Access Point의 S3 데이터 이벤트를 기록하는 트레일을 사용하고, 로그 파일 무결성 검증을 켭니다.
2. `aws cloudtrail validate-logs --trail-arn <trail> --start-time <t>`를 정기적으로 실행합니다.
3. 원장의 `approvedBy`를 같은 실행의 `SendTaskSuccess` 이벤트의 `userIdentity`와 비교합니다.
4. `DELETED` 항목 수를 `delete` 함수 역할의 `DeleteObject` 이벤트 수와, `approval` 함수 역할의 `kms:Sign` 이벤트 수를 서명된 기록의 수와 각각 비교합니다.
### 탐지할 수 없는 것
- `approval` 함수의 역할로 동작할 수 있는 주체는 `kms:Sign`을 호출해 새로운 유효한 기록에 서명할 수 있습니다.
- 계정 전체가 삭제되면 기록, 원장, 키가 함께 사라집니다.
- 변경은 그 파일에 대한 다음 `delete` 호출이나 다음 감사 때 발견되며, 변경 시점에는 발견되지 않습니다.
- `approver`와 `requestedBy`는 호출하는 쪽이 신고한 값입니다. 서명은 그 값을 고정하지만 올바르다는 것을 증명하지는 않습니다.
- 원장의 체인 선두 항목이 삭제되면 다음 승인은 수리되고 그 파일은 삭제됩니다. `delete` 함수가 체인이 이어져 있는지 확인하지 않기 때문입니다. 그 기록의 `prevSignature`는 비어 있고, `BREAK`를 보고하는 것은 감사 도구뿐입니다
### AWS에서의 확인 결과
환경: ap-northeast-1, 2026-11-29, `ApprovalSigning=true`인 스택 1개, 실행 1회당 256 KiB 파일 2개 또는 3개, 아카이브 스토리지 클래스는 S3 Glacier Flexible Retrieval, NFS 볼륨의 FSx for ONTAP S3 Access Points. 거부를 확인한 경우에는 승인한 실행이 아직 동작하는 동안 `delete` 함수를 직접 호출했습니다.
| 확인한 내용 | 결과 |
|---|---|
| 일반 실행 | 서명한 기록이 기록되었습니다. 그 `payloadSha256`에 대한 `aws kms verify --message-type DIGEST`는 `SignatureValid: true`를 반환했고, 모두 0인 다이제스트에서는 `KMSInvalidSignatureException`을 반환했습니다 |
| 승인 후 원장의 `approvedBy`를 변경한 경우 | `NOT_APPROVED`(`approval signature invalid`). 파일은 볼륨에 남았습니다 |
| 서명한 기록에서 항목 1개의 size를 1 늘린 경우 | 같은 거부. 파일은 남았습니다 |
| 서명한 기록을 삭제한 경우 | 같은 거부. 기록을 되돌린 뒤에는 같은 파일이 삭제되었습니다 |
| 감사 도구(`--key-id`와 `--offline-public-key` 모두) | 기록 6개의 체인에서 `OK`. 가운데 기록을 변경하면 `BREAK`(`payloadSha256 does not match the payload`)를 출력하고 종료 코드 1. 앞뒤 기록은 `OK` |
| CloudTrail | `SendTaskSuccess` 이벤트 6건은 모두 승인자에 의한 것으로 `approvedBy`와 일치했습니다. `approval` 함수 역할의 `kms:Sign` 이벤트 6건은 서명한 기록 6개에 대응했습니다. `delete` 함수 역할의 `DeleteObject` 데이터 이벤트 8건은 `DELETED` 항목 8개에 대응했고, 거부한 파일에 대한 이벤트는 없었습니다. `validate-logs`는 데이터 이벤트 추적의 다이제스트 파일과 로그 파일을 유효하다고 보고했습니다 |
| 한 실행의 서명한 기록을 다른 실행의 유효한 기록의 복사본으로 바꾼 경우 | 감사 도구가 `BREAK`(`prevSignature`가 직전 기록의 서명이 아님. 체인 선두가 다름)를 보고하고 종료 코드 1. 이전 버전의 객체로 되돌리자 `OK`로 돌아왔습니다 |
| 원장의 체인 선두 항목을 삭제한 경우 | 감사 도구가 `BREAK`(체인 선두 항목 없음)를 보고하고 종료 코드 1 |
| 그 삭제 뒤의 다음 승인 | 수리되었고 그 파일은 삭제되었습니다(`delete` 함수는 체인의 연속성을 확인하지 않습니다). 그 기록의 `prevSignature`는 비어 있었고, 감사 도구는 그 기록에 `BREAK`를 보고했습니다 |
`kms:Sign`과 `SendTaskSuccess` 이벤트는 CloudTrail 이벤트 기록에서 읽었습니다. 해당 계정에서 관리 이벤트를 기록하는 추적은 로그 파일 무결성 검증이 꺼져 있었기 때문입니다. 대조의 1단계에는 이 검증의 활성화가 필요합니다.
단위 테스트(moto)로만 확인한 내용: 원장의 `approvedAt`, size, ETag, 체크섬 변경, 다른 키로 만든 서명, `kms:Verify`의 실패와 도달 불가, `ApprovalSigning=false`, 동시 승인, 가운데 또는 마지막 기록의 삭제. 확인하지 않은 내용: `kms:Verify`의 스로틀링, 파일 4개 이상의 실행. 위 표의 마지막 3행은 2026-11-29~2026-11-30(UTC)에 같은 환경에서 확인했습니다.
## 속성 재설정
복원의 마지막에 `manifests/<runId>-reapply.sh`가 작성됩니다. NFS로 볼륨을 마운트한 호스트에서 root로 실행합니다.
```bash
MOUNT_ROOT=/mnt/<volume> sh reapply.sh
```
스크립트에는 `chown`, `chmod`, `touch -d`만 포함되며, 원장의 값은 엄격한 형식으로 검사하고, 키는 셸 인용으로 한 단어로 만듭니다. 형식에 맞지 않는 값은 주석이 되어 실행되지 않습니다. ONTAP REST API로 소유자, 그룹, 모드, 수정 시각을 설정할 수 있는지는 확인하지 않았으므로 이 경로는 구현하지 않았습니다.
## 배포
### 전제
- Access Point의 별칭과 ARN 모두(IAM에 두 형식이 모두 필요합니다. 별칭만 있는 정책은 배포할 수 있어도 실행 시 거부됩니다)
- Access Point 정책. 이 스택은 Access Point를 만들지 않고(기존 Access Point를 파라미터로 받음) 그 정책도 관리하지 않으므로, 배포 후 아래 절차로 붙입니다. 붙이지 않아도 같은 계정에서는 스택의 IAM 역할만으로 통과했습니다(「실기 통합 실행에서 확인한 동작」 참조). 이 정책은 권한을 더 좁히는 추가 제한이므로 최소 권한을 위해 붙이세요
- 아카이브용 버킷의 이름(스택이 생성합니다. `DeletionPolicy: Retain`, Block Public Access, 기본 SSE-S3, KMS는 선택, EventBridge 알림 활성화, TLS 필수)
- `selection=ATIME`과 속성 기록을 사용할 때만: VPC, 서브넷, ONTAP 자격 증명을 담은 시크릿, 관리 엔드포인트, 볼륨 UUID, `OntapVerifySsl`. FSx for ONTAP 관리 엔드포인트의 인증서는 공인 CA의 서명이 아니므로 기본값은 `false`(검증하지 않음)이며, 이 경우 ONTAP 자격 증명은 상대를 인증하지 않는 연결로 전송됩니다(경로는 VPC 내부). `true`로 하면 검증에 실패하여 선택 단계에서 멈췄습니다(실기에서 관측). VPC 내 Lambda에서 Secrets Manager와 S3로 가는 경로(VPC 엔드포인트 또는 NAT)가 필요합니다
- 5 GiB를 초과하는 파일을 다룰 때만: ECR에 둔 이미지. Access Point가 인터넷 기점이므로 Fargate의 서브넷에는 NAT 게이트웨이 또는 공인 IP가 필요합니다
- 확인이 끝난 알림 구독. SNS 이메일 구독은 수신자가 확인 링크를 클릭하기 전에는 아무것도 하지 않으며, 확인하지 않으면 아무도 승인 요청을 볼 수 없습니다
- 가져오기를 쓸 때만: 원본 범용 버킷의 이름(파라미터 `IngestSourceBucketName`). 스택의 IAM은 이 버킷의 읽기와 복원 요청으로 한정합니다. SSE-KMS 원본 버킷은 가져오기 역할에 `kms:Decrypt`를 추가해야 하며, 이 템플릿은 추가하지 않습니다
### 절차
```bash
cd solutions/data-lifecycle/archive-verify-delete
cp samconfig.toml.example samconfig.toml   # 모든 <PLACEHOLDER>를 바꾼다
sam build && sam deploy
```
배포 후에 Access Point 정책을 붙입니다. 스크립트가 스택 출력의 역할 ARN으로, `delete` 함수의 역할에만 `s3:DeleteObject`를, 복원 역할에만 `s3:PutObject`를 허용하는 정책을 생성합니다. 가져오기를 배포한 경우 출력에 있는 가져오기 역할 2개도 포함됩니다(함수는 읽기와 목록, 스테이트 머신은 쓰기).
```bash
aws cloudformation describe-stacks --stack-name <stack> --query 'Stacks[0].Outputs' > outputs.json
python3 tools/render_access_point_policy.py --outputs outputs.json \
  --access-point-arn arn:aws:s3:<region>:<account>:accesspoint/<name> > ap-policy.json
aws s3control put-access-point-policy --account-id <account> --name <name> --policy file://ap-policy.json
aws sns list-subscriptions-by-topic --topic-arn <NotificationTopicArn> \
  --query 'Subscriptions[].SubscriptionArn'   # PendingConfirmation이 남아 있지 않을 것
```
Access Point에 이미 정책이 있으면 이것으로 대체되므로, 기존 스테이트먼트를 먼저 병합하세요.
Fargate를 사용하는 경우, 리포지토리 루트에서 이미지를 만들어 자신의 ECR 리포지토리에 push하고 `FargateImageUri`에 지정합니다.
```bash
docker build --platform linux/arm64 \
  -f solutions/data-lifecycle/archive-verify-delete/fargate/Dockerfile -t <ecr-repo>:<tag> .
```
실행은 먼저 `dryRun`을 생략한(즉 `true`인) 입력으로 합니다.
```bash
aws stepfunctions start-execution --state-machine-arn <ArchiveStateMachineArn> \
  --input '{"olderThanDays": 365, "prefix": "projects/", "maxFiles": 20, "excludePatterns": ["*.vmdk"]}'
```
삭제까지 하려면 `"dryRun": false`를 JSON 불리언으로 전달하고, `requestedBy`에 시작하는 주체를 넣습니다. 문자열 `"false"`는 입력 오류이며 삭제되지 않습니다.
## 디렉터리 구성
```
archive-verify-delete/
├── template.yaml                # SAM: 버킷, 원장, Lambda 9개, 스테이트 머신 2개, Fargate(선택), 알람
├── functions/{select,ontap_rest,record,ledger,approval,delete,summarize,restore,watchdog,ingest}/handler.py
├── statemachine/{archive,restore,ingest}.asl.json
├── fargate/{Dockerfile,entrypoint.py,requirements.txt}
├── tools/{render_access_point_policy,verify_approval_chain}.py
├── tests/
├── docs/architecture.md, architecture.en.md
└── samconfig.toml.example
```
도메인 로직(체크섬, 입력 검사, 원장, 복원 후 검증)은 [`shared/archive_verify/`](../../../shared/archive_verify/)에 있으며 `shared/tests/`에서 테스트합니다. Access Point에 대한 읽기와 쓰기는 `shared/s3ap_helper.py`를 거칩니다.
## 로컬 테스트
```bash
python3 -m pytest solutions/data-lifecycle/archive-verify-delete/tests/ -v
python3 -m pytest shared/tests/test_archive_verify_*.py shared/tests/test_s3ap_helper_copy.py -v
```
삭제 판정이 깨지면 감지되는지 확인하기 위해, ETag 비교를 제거한 스텁으로 `test_does_not_delete_when_etag_changed`와 `test_does_not_delete_when_size_differs_but_etag_equal`을 1회 실행했고, 2건 모두 `assert 'DELETED' == 'CHANGED'`로 실패했습니다. 승인 기록의 확인과 50 GiB 제외는 테스트를 먼저 작성하고, 구현하기 전의 코드에 대해 1회 실행하여 각각 `assert 'DELETED' != 'DELETED'`와 `KeyError: 'skippedTooLarge'`로 실패하는 것을 확인했습니다.
## Success Metrics
### Outcome
거의 읽지 않는 파일을 대조와 사람의 승인을 거쳐 S3 Glacier 계열 클래스로 옮겨 볼륨 사용량을 낮춘다. 옮긴 파일은 원장에서 찾아 복원할 수 있다.
### Metrics
목표값은 이용자가 정합니다. 여기에는 수치를 두지 않습니다.
| 구분 | 지표 | 정의 |
|---|---|---|
| Business Outcome | 확보한 용량 | 실행 전후의 볼륨 사용 용량의 차이(스냅샷을 정리한 뒤). `bytesDeleted`(`-result.json`)는 삭제한 파일의 크기 합계이며 확보한 용량이 아니다. 스냅샷이 남아 있는 동안은 볼륨 사용량이 줄지 않고, 압축이나 중복 제거가 적용된 데이터는 논리 크기보다 적게 확보된다 |
| Business Outcome | 월간 보관 비용의 절감 예상 | (용량 풀에서 옮긴 GB × 단가 차이) − (아카이브용 클래스의 보관 요금, 오브젝트당 오버헤드, 복원 요금). 단가는 아래의 "비용 추정" 참조 |
| Technical KPI | 대조 일치율 | `VERIFIED` ÷ (`VERIFIED` + `MISMATCH`) |
| Technical KPI | 삭제하지 않은 건수 | `CHANGED`, `MISMATCH`, `FAILED`의 합계 |
| Technical KPI | 복원 검증 일치율 | `RESTORE_VERIFIED` ÷ (`RESTORE_VERIFIED` + `RESTORE_MISMATCH`) |
| Quality KPI | 승인 없이 삭제된 건수 | 0이어야 한다. `approvedBy` 또는 `approvedAt`이 비어 있는 `DELETED` 항목을 센다 |
| Cost KPI | 실행당 Lambda, Fargate, DynamoDB, S3 요청, 상태 전이, 아카이브용 클래스의 보관 요금 | `dryRun=true`와 작은 `maxFiles`로 측정한 실행에서 "비용 추정"의 식으로 견적한다 |
| Go / No-Go | 기술: 실제 환경의 실행에서, 복사한 모든 파일이 `VERIFIED`가 되고, 의도적으로 만든 `CHANGED` 파일이 삭제되지 않으며, 시작한 주체의 자기 승인이 거부되고, 복원한 파일이 `RESTORE_VERIFIED`가 될 것. 업무: 예상 절감액이 운영 비용(승인 작업, 복원 요청 대응)을 웃돌 것. 복원 요청의 접수 창구와 목표 응답 시간(클래스의 복원 시간 포함)이 정해져 있을 것. 이용자에게 안내가 끝나 있을 것 | 모두 충족하기 전에는 운영 볼륨에 `dryRun=false`를 사용하지 않는다. 먼저 각 항목을 누가 판단할지(데이터 소유자, 승인자, 운영 책임자)를 정한다 |

PoC의 계획과 운영 전 확인은 FSx for ONTAP Adoption Playbook의 [pre-production review checklist](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/blob/main/docs/ja/playbooks/04-build/checklists/pre-production-review.md)와 [pre-migration inventory](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/blob/main/docs/ja/playbooks/01-assess/checklists/inventory.md)(모두 일본어)에 있습니다. 이 패턴의 PoC에서는 `maxFiles`를 20, 200, 2,000으로 올리면서 부모 실행의 소요 시간, 상태 전이, Fargate 초를 기록하면 파일당 값을 얻을 수 있습니다. PoC 계획표는 Playbook의 [자신의 환경에서 시작하기](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/blob/main/docs/ja/domains/data-utilization/notes/archive-use-cases-and-integrations.md#自環境での始め方)(일본어)에 있습니다.
### Measurement Method
Step Functions 실행 이력과 로그(`/aws/vendedlogs/states/<stack>-archive`와 `-restore`, 실행 데이터는 포함하지 않음), `manifests/<runId>-result.json`, `manifests/<runId>-approval.json`, CloudWatch EMF 메트릭(`FilesVerified`, `FilesDeleted`, `FilesMismatch`, `FilesChanged`, `FilesFailed`, `FilesStuckDeleting`, `BytesVerified`, `BytesDeleted`, `RestoreVerified`, `RestoreMismatch`, `ApprovalPendingHours`), 원장.

알람(모두 알림 토픽으로 전송):

| 알람 | 조건 |
|---|---|
| `ArchiveExecutionsFailedAlarm`, `RestoreExecutionsFailedAlarm` | 5분 사이에 실패, 타임아웃, 중단된 실행이 1건 이상 |
| `ApprovalPendingAlarm` | 승인 요청이 `ApprovalAlarmHours`(기본값 24)를 넘어 대기 중 |
| `FilesStuckDeletingAlarm` | `DELETING` 또는 `APPROVED` 항목이 남은 채 실행이 끝남 |
| `FilesMismatchAlarm` | 아카이브한 사본이 일치하지 않음(`MISMATCH`) |
| `RestoreMismatchAlarm` | 복원한 파일이 원장과 일치하지 않음 |
알림 토픽은 고객 관리형 KMS 키로 암호화되어 있습니다. AWS 관리형 키(`alias/aws/sns`)의 키 정책은 편집할 수 없으며, EventBridge와 CloudWatch 알람이 암호화된 토픽에 게시하려면 서비스 주체에 `kms:GenerateDataKey*`와 `kms:Decrypt`를 허용하는 고객 관리형 키가 필요합니다([Amazon SNS key management](https://docs.aws.amazon.com/sns/latest/dg/sns-key-management.html), 2026-11-26 열람). 두 번째 실행에서 EventBridge의 실패 알림과 알람 알림이 도착하는 것을 확인했습니다. [E-022]
## Performance Considerations
기본 병렬도는 아래의 1회 측정에 근거합니다. 나머지는 설계상의 요인이며 측정하지 않았습니다.
- 원본 파일은 2회 읽힙니다. 1회째는 해시 계산을 위해 Access Point에서 읽고, 2회째는 `CopyObject`가 서버 측에서 읽습니다. 읽기 요청 요금이 발생하며, 용량 풀에 있는 데이터에는 용량 풀의 읽기 요금도 발생합니다
- 병렬도는 `MapConcurrency`입니다(기본값 1, 아카이브와 복원 공통). 1회 측정에서 Lambda 함수가 Access Point를 통해 5.3 GB(약 4.94 GiB)를 69.8초에 읽었으며, 스트림 하나에서 약 76 MB/s입니다. 이는 이 환경의 처리량 용량 128 MBps의 약 60%에 해당합니다. 스트림이 2개이면 약 152 MB/s로 용량을 넘습니다. 각 파일은 2회 읽히고 같은 볼륨을 이용자도 사용하므로 기본값을 1로 했습니다. 큰 파일을 높은 병렬도로 읽은 결과는 다음 항목입니다. 256 KiB 파일 1,000개에서 `MapConcurrency` 10의 전체 소요는 7분 7초로, 1의 69분 10초보다 짧았습니다. 올리기 전에 실행 중의 파일 시스템 `DataReadBytes`와 클라이언트 지연을 확인하세요
- 2 GiB 파일 4개(`GLACIER`, 해시 계산과 복사까지 하는 dry run)를, 같은 볼륨의 NFSv3 프로브(0.5초마다 4 KiB를 `O_DIRECT`로 읽고 4 KiB를 `O_DSYNC`로 쓰는 작업)와 함께 측정했습니다(2026-12-06 UTC, 1세대 `SINGLE_AZ_1`, 128 MBps, 설정마다 1회). 두 실행 모두 16 GiB를 읽었습니다. 각 파일이 2회 읽히기 때문입니다. `MapConcurrency` 4에서는 해시 계산과 복사가 1분 19초에 끝났고, 파일 시스템의 읽기는 가장 바쁜 1분에 약 286 MB/s, `NetworkThroughputUtilization`은 최대 113 %, CPU는 최대 43 %였습니다. 프로브의 읽기 지연은 p90 6.0 ms, p99 554 ms, 최대 575 ms로 올랐습니다(대기 중 p50은 0.9 ms). 쓰기는 p99 8.3 ms였습니다. `MapConcurrency` 1에서는 4분 30초였고, 읽기는 약 72 MB/s, 사용률은 최대 58 %, CPU는 최대 18 %, 프로브의 읽기는 p99 2.7 ms, 최대 4.3 ms였습니다. 128 MBps 파일 시스템에서 큰 파일을 읽을 때 `MapConcurrency`를 1보다 올리면, 다른 클라이언트의 읽기 지연이 수백 ms가 될 수 있습니다. 실행 중에는 `DataReadBytes`, `NetworkThroughputUtilization`, 클라이언트의 지연을 확인하세요
- `LargeFileThresholdBytes`의 기본값 5 GiB는 `CopyObject`를 1회 요청으로 처리할 수 있는 상한에서 나온 값입니다. 위의 속도라면 Lambda의 15분으로 약 63 GiB를 처리할 수 있지만, 이는 데이터 1점에 근거한 값입니다
- 목록은 `ListObjectsV2`의 전체 결과를 Lambda 하나의 메모리에 올립니다. 수백만 건을 넘으면 `prefix`로 나누세요
- `selection=ATIME`은 디렉터리를 깊이 우선으로 탐색합니다. 탐색 상한은 200,000 엔트리(`ONTAP_SCAN_LIMIT`)이며, 넘으면 도중까지의 결과를 반환합니다
- 복원 대기 시간은 클래스와 `tier`로 정해집니다. S3 Glacier Deep Archive는 Standard에서 12시간 이내, Bulk에서 48시간 이내라고 AWS가 기재하고 있습니다. `RestoreMaxWaitHours`의 기본값은 72입니다. 대기 시간이 긴 클래스에서는 `RestorePollMinutes`를 크게 하면 폴링에 따른 상태 전이가 줄어듭니다. 실측한 `Standard`와 `Bulk` 복원에서는 첫 번째 파일이 3시간 10분과 5시간 28분이 걸렸고, 기본값 `MapConcurrency` 1에서는 파일마다의 대기가 누적됩니다(복원 절). 패턴을 거친 `Standard` 복원에서 S3 Glacier Deep Archive의 첫 번째 파일은 약 8시간 21분이 걸렸습니다(`MapConcurrency` 4, 복원 절 참조)
- Fargate 태스크는 `FargateTimeoutSeconds`(기본값 7200초)로 제한됩니다. 모든 Task에 `TimeoutSeconds`가 있으며, 타임아웃은 재시도됩니다
## 비용 추정
청구 금액은 256 KiB 파일 1,000개의 실행 2회에 대해 읽었습니다(아래 표). 아래는 견적에 사용할 수 있는 측정된 사용량과, 공개된 오브젝트당 조건입니다.
두 번의 실행에서의 파일당 상태 전이(각 1회 실행):

| 실행 | 파일당 상태 전이 | 출처 |
|---|---|---|
| 아카이브 dry run | 17(119 ÷ 7), 18(72 ÷ 4) | 5.5 GiB를 포함한 7개 파일 실행, 제외와 승인을 확인한 실행 |
| 아카이브 실제 실행(삭제 포함) | 18(127 ÷ 7), 19.5(78 ÷ 4) | 같음 |
| 복원(`Expedited`. 제외와 승인을 확인한 실행은 검증 포함) | 18(107 ÷ 6), 14(56 ÷ 4) | 같음 |
대기 시간이 긴 클래스에서는 폴링할 때마다 전이가 더해집니다.
1,000개 파일 실행의 요청 수는 위의 사용량 절에 있습니다.

1,000개 파일 실행의 청구입니다(2026-11-30 UTC의 하루 전체, ap-northeast-1, Cost Explorer의 계정 단위 값). S3, Lambda, Step Functions는 리소스 단위 데이터가 없어서 2회 실행에 연결한 값이 아닙니다. 같은 날의 다른 S3 요청에는 다른 작업의 몫이 들어 있어 싣지 않았습니다.

| 사용량 유형 | 수량 | 청구액 |
|---|---|---|
| Step Functions 상태 전환 | 32,975 | $0.82 |
| S3 Glacier Flexible Retrieval로의 PUT 요청 | 2,031 | $0.07 |
| Lambda | 사용량 유형별 $0.001 미만 | $0.001 미만 |

1,000개 파일당으로는 상태 전환이 약 $0.41(파일당 약 16.5회), Glacier로의 PUT이 약 $0.035입니다. 보관 요금과 최소 보관 기간은 포함하지 않습니다. 직접 견적을 낼 때는 요금 페이지에서 리전과 날짜에 맞는 단가를 가져오세요.
오브젝트당 보관 조건([Comparing the Amazon S3 storage classes](https://docs.aws.amazon.com/AmazonS3/latest/userguide/storage-class-intro.html#sc-compare), 2026-11-26 열람):

| 클래스 | 최소 보관 기간 | 오브젝트당 오버헤드, 최소 청구 크기 |
|---|---|---|
| S3 Glacier Instant Retrieval | 90일 | 최소 청구 오브젝트 크기 128 KB |
| S3 Glacier Flexible Retrieval | 90일 | 40 KB의 메타데이터(32 KB는 이 클래스의 요율, 8 KB는 S3 Standard의 요율) |
| S3 Glacier Deep Archive | 180일 | 40 KB의 메타데이터(구분은 같음) |
식: 월 비용 ≈ 파일 수 × 파일당 상태 전이 × 전이당 단가 + Lambda와 Fargate의 실행 시간 × 단가 + 파일 수 × (`CopyObject`, `HeadObject`, `DeleteObject` 등의 요청 단가) + (데이터 + 파일 수 × 오버헤드) × 클래스 단가 + 복원할 때의 복원 요금. 단가는 [Amazon S3 pricing](https://aws.amazon.com/s3/pricing/)과 [AWS Step Functions pricing](https://aws.amazon.com/step-functions/pricing/)에서 리전과 날짜를 지정하여 가져오세요. 여기에는 기재하지 않습니다.
## Governance Note
> 본 패턴은 기술 아키텍처 가이던스를 제공합니다. 법률, 컴플라이언스, 규제에 관한 조언이 아닙니다. 조직은 적격한 전문가와 상담하십시오.
- 대조 결과와 승인은 사람이 최종 판단을 하기 위한 보조 신호입니다. AI는 사용하지 않습니다
- 보존 기간과 불변성을 충족해야 하는 경우 이 패턴은 대응하지 않습니다. Object Lock 등을 사용하지 않으므로 권한이 있으면 누구나 삭제할 수 있습니다
- 출력 분류: 원장과 매니페스트에는 파일 경로, 크기, 해시, 속성이 들어갑니다. 경로에는 개인 이름이나 환자, 사건의 식별자가 포함될 수 있으므로, 출력에는 기본적으로 `data_classification`으로 `RESTRICTED`(`shared/data_classification.py`의 "Restricted — Limited access")를 붙입니다. 데이터 자체의 분류가 더 엄격하면 `DataClassification` 파라미터에 그 분류를 지정하세요. 분류는 이용자가 판단합니다. 파일 내용은 아카이브용 버킷에 들어가므로 원본 데이터와 같은 분류로 취급하세요
- Human Review: 승인은 모든 실행에 필수입니다. 신뢰도에 의한 자동 승인은 없습니다. 기본 설정에서는 시작한 주체와 승인자가 같은 주체이면 아무것도 삭제되지 않습니다. 이 비교는 신고된 값의 비교이며 주체의 증명이 아닙니다. 사후 통제는 CloudTrail의 `userIdentity`입니다
- IAM: Access Point에 대한 `s3:DeleteObject`를 가진 것은 `delete` 함수의 역할뿐이며, `s3:PutObject`를 가진 것은 복원 스테이트 머신과 복원용 Fargate 태스크 역할뿐입니다. 아카이브용 Fargate 태스크는 복사만 하며 원본 파일을 삭제하거나 덮어쓸 수 없습니다. 원장 항목을 삭제할 수 있는 주체는 없습니다 가져오기를 배포한 경우 Access Point에 대한 `s3:PutObject`를 가진 주체에 가져오기 스테이트 머신의 역할이 추가됩니다. 가져오기는 아무것도 삭제하지 않습니다.
- 감사: 승인과 삭제는 원장(`approvedBy`, `approvedAt`, `requestedBy`, `deletedBy`, `deletedAt`), `manifests/<runId>-approval.json`, Step Functions 실행 이력과 로그에 남습니다. CloudTrail에 삭제가 기록되는 것은 트레일에서 S3 데이터 이벤트를 활성화한 경우뿐입니다. 승인·복원 경로 확인(2026-11-28)에서는 `resources.type`에 `AWS::S3::AccessPoint`를 선택한 트레일에 `DeleteObject`가 11건 기록되었고, 모두 `delete` 함수의 역할이었습니다
- 사본의 수: 두 번째 복사가 없으면 삭제 후에는 아카이브용 버킷의 오브젝트가 유일한 사본입니다. 승인 알림에 그 내용이 기재됩니다
## 제약과 미확인 사항
- Access Point에서 다른 리전의 버킷으로의 직접 복사는 `AccessDenied`였습니다(Access Point 1개, 1회). 두 번째 복사는 같은 리전의 버킷만 대상으로 합니다
- UNIX 스타일 볼륨에서의 확인입니다. 크기와 mtime을 바꾸지 않는 내용 변경은 ETag와 크기 확인으로 검출되지 않습니다(위의 "실기 통합 실행에서 확인한 동작"). `chown`이 ETag를 바꾸는지는 확인하지 않았습니다
- 속성은 디렉터리 목록으로 가져옵니다. 파일 하나를 위해 부모 디렉터리 전체를 읽으므로, 큰 디렉터리에서는 느려집니다
- 아카이브용 버킷의 버저닝은 Object Lock이 아닙니다. 버전은 남지만 권한이 있으면 버전도 삭제할 수 있습니다
- 50 GiB를 초과하는 파일은 기본적으로 선택되지 않습니다. `allowOversize: true`로 포함하면 복원 시 S3 Glacier 복원은 요청하지만 Access Point로는 복사하지 않고 원장은 `RESTORED_IN_BUCKET`이 됩니다. 버킷의 키에서 직접 다운로드하세요
- `requestedBy`와 `approver`는 신고된 값입니다. 주체 단위의 분리는 IAM과 CloudTrail로 확인하세요
- 가져오기는 스택 하나당 원본 버킷 하나만 대상으로 합니다(`IngestSourceBucketName`). 1회 실행은 최대 1,000건이고, 목록의 `HeadObject`는 Lambda 하나가 호출합니다. 중단된 실행을 이어 가는 방법은 없으며, 같은 내용을 다시 가져오려면 새 `runId`를 사용하십시오. 이미 복사된 키는 `EXISTS`가 됩니다
- 가져오기에서 측정하지 않은 것(이유: 기술적으로 어려움, 또는 이번 확인의 범위 밖): 복사본이 원본과 다를 때의 `INGEST_MISMATCH`(단위 테스트만. 의도적으로 복사본을 깨뜨릴 방법이 없음), SSE-KMS 원본 버킷, S3 Glacier Deep Archive와 `Standard`, `Bulk` 계층, 1,000건 실행과 `MapConcurrency` 변경, 가져오기 승인 기록에 대한 `tools/verify_approval_chain.py`의 서명 검증(사용한 주체가 `AuditPrincipalArn`이 아니었음. 체인 선두의 일치는 확인함), `ApprovalSigning=false`에서의 가져오기
## 관련 문서
- [Architecture (EN)](docs/architecture.en.md)
- [S3 Access Points 호환성 메모](../../../docs/s3ap-compatibility-notes.md)
- [아카이브용 클래스로 옮기는 9가지 방식의 비교](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/blob/main/docs/ja/reference/comparison/archive-tiering-library-options.md)(일본어)

---

<!-- playbook-reading:start -->
## 프로덕션 적용 전에 읽을 것

배포 후에 부딪히는 제약을 설계 판단으로 어떻게 옮기는지는 [FSx for ONTAP Adoption Playbook](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook)에 정리되어 있습니다. 같은 내용을 두 곳에 두면 갱신이 멈춘 쪽이 더 오래 남기 때문입니다.

- [데이터 활용](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/tree/main/docs/en/domains/data-utilization) — 액세스 포인트 경유의 제약 (모든 패턴 공통)
- [데이터 보호](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/tree/main/docs/en/domains/data-protection) — 이 패턴에서 판단이 집중되는 곳
- [구축](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/tree/main/docs/en/playbooks/04-build) — 프로덕션 전에 확인 (모든 패턴 공통)
<!-- playbook-reading:end -->
