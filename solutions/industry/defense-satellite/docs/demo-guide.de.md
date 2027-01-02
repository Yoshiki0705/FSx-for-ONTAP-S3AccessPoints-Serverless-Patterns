# Verteidigung und Raumfahrt — Analyse-Pipeline für Satellitenbilder Demo Guide

🌐 **Language / 言語**: [日本語](demo-guide.md) | [English](demo-guide.en.md) | [한국어](demo-guide.ko.md) | [简体中文](demo-guide.zh-CN.md) | [繁體中文](demo-guide.zh-TW.md) | [Français](demo-guide.fr.md) | Deutsch | [Español](demo-guide.es.md)

## Executive Summary

Die Menge an Satellitenbilddaten (Sentinel, Landsat, kommerzielles SAR) wächst, und die kopierbasierten Workflows klassischer NAS-Systeme machen Zeit und Kosten zum Problem. Diese Demo zeigt eine Zero-Copy-Architektur auf Basis eines FSx-for-ONTAP-S3-Access-Points sowie eine Step-Functions-Pipeline, die Kachelung von Satellitenbildern, Objekterkennung, Änderungserkennung und Geo Enrichment automatisiert. Durch die Anbindung an NTFS-ACLs bleibt die Sicherheit erhalten, während die Verarbeitung serverlos erfolgt.

## Target Audience & Persona

| Punkt | Details |
|------|------|
| **Anwendungsfall-ID** | UC15 |
| **Branche** | Verteidigung und Raumfahrt |
| **Haupt-Persona** | Bildaufklärungsanalyst des Verteidigungsministeriums / Verantwortliche für die Weltraumlageüberwachung |
| **Rolle** | Satellitenbilder beschaffen und analysieren, Berichte zur Änderungserkennung erstellen |
| **Herausforderung** | Große Mengen an Satellitenbildern werden manuell verarbeitet, was Aktualität und Vollständigkeit begrenzt |
| **Erwartetes Ergebnis** | Automatische Objekt- und Änderungserkennung mit KI/ML verkürzt den Analysezyklus von Stunden auf Minuten |
| **Technisches Niveau** | Versiert im Umgang mit GIS-Werkzeugen, Grundkenntnisse in Cloud-Infrastruktur |

## Demo Scenario

```mermaid
graph LR
    A[Satellitenbilder beschaffen] --> B[FSx for ONTAP S3 AP]
    B --> C[Step-Functions-Workflow]
    C --> D[Discovery]
    D --> E[Tiling]
    E --> F[Object Detection<br/>Rekognition/SageMaker]
    F --> G[Change Detection]
    G --> H[Geo Enrichment]
    H --> I[Alert Generation]
    I --> J[SNS-Benachrichtigung]
    F --> K[S3-Ausgabe-Bucket]
    G --> L[DynamoDB-Änderungshistorie]
```

**Workflow-Überblick**:

1. Satellitenbilder (GeoTIFF) auf dem FSx-for-ONTAP-Volume ablegen (über den S3 AP erreichbar)
2. Step Functions erkennt und kachelt die Bilder automatisch
3. Je nach Bildgröße Objekte mit Rekognition (< 5MB) oder SageMaker (≥ 5MB) erkennen
4. Mit früheren Bildern über eine geohash-basierte Änderungserkennung vergleichen
5. Angereicherte Erkennungsergebnisse mit Koordinateninformationen erzeugen
6. Bei Anomalien eine Warnung über SNS senden

## Schritt-für-Schritt-Bereitstellung und -Prüfung

### Step 1: Voraussetzungen prüfen

Stellen Sie sicher, dass die folgende Umgebung vorhanden ist:

- AWS-Konto, Region ap-northeast-1
- FSx for ONTAP + S3 Access Point bereits konfiguriert
- `defense-satellite/template-deploy.yaml` bereits bereitgestellt (`EnableSageMaker=false`)
- AWS CLI v2 installiert
- Geeignete IAM-Berechtigungen (CloudFormation, Step Functions, S3, Lambda, Rekognition)

```bash
# AWS CLI prüfen
aws --version
aws sts get-caller-identity

# Konnektivität zum S3 Access Point prüfen
aws s3 ls s3://<your-ap-ext-s3alias>/ --max-items 5
```

### Step 2: Repository klonen und Verzeichnis wechseln

```bash
git clone https://github.com/Yoshiki0705/FSx-for-ONTAP-S3AccessPoints-Serverless-Patterns.git fsxn-s3ap-serverless-patterns
cd fsxn-s3ap-serverless-patterns/solutions/industry/defense-satellite
```

### Step 3: Beispieldaten für den Test ablegen

```bash
# Beispiel-GeoTIFF über den S3 Access Point hochladen
aws s3 cp sample-satellite.tif \
  s3://<s3-ap-arn>/satellite/2026/05/tokyo_bay.tif
```

### Step 4: SAM-Build und Bereitstellung

```bash
# Voraussetzung: AWS SAM CLI ist erforderlich. sam build packt den Code und den gemeinsamen Layer automatisch.
sam build

sam deploy \
  --stack-name fsxn-uc15-demo \
  --parameter-overrides \
    S3AccessPointAlias=<your-ap-ext-s3alias> \
    VpcId=<vpc-id> \
    PrivateSubnetIds=<subnet-ids> \
    NotificationEmail=ops@example.com \
  --capabilities CAPABILITY_NAMED_IAM \
  --resolve-s3 \
  --region ap-northeast-1
```

Die Bereitstellung dauert etwa 5 Minuten. Prüfen Sie in der CloudFormation-Konsole, dass der Stack-Status `CREATE_COMPLETE` erreicht.

### Step 5: Workflow manuell ausführen

```bash
# Step Functions ausführen
aws stepfunctions start-execution \
  --state-machine-arn <uc15-StateMachineArn> \
  --input '{}'
```

- Den Step-Functions-Graphen in der AWS-Konsole prüfen (Discovery → Map → Tiling → ObjectDetection → ChangeDetection → GeoEnrichment → AlertGeneration)
- Die Laufzeit bis SUCCEEDED prüfen (in der Regel 2-3 Minuten)

### Step 6: Ausgabe prüfen

Hierarchie des S3-Ausgabe-Buckets prüfen:

```bash
# Ergebnisse der Kachelung
aws s3 ls s3://<output-bucket>/tiles/

# Ergebnisse der Objekterkennung
aws s3 ls s3://<output-bucket>/detections/

# Geo-enriched-Ergebnisse
aws s3 ls s3://<output-bucket>/enriched/
```

Ausgabestruktur:
- `tiles/YYYY/MM/DD/<basename>/metadata.json`
- `detections/<tile_key>_detections.json`
- `enriched/YYYY/MM/DD/<tile_id>.json`

Zusätzliche Prüfungen:
- EMF-Metriken in CloudWatch Logs prüfen
- Änderungshistorie in der DynamoDB-Tabelle `change-history` prüfen
- Empfang der SNS-Benachrichtigungs-E-Mail prüfen

## Prüfcheckliste

| # | Prüfpunkt | Erwartetes Ergebnis | Prüfmethode |
|---|----------|----------|----------|
| 1 | Erstellung des CloudFormation-Stacks | `CREATE_COMPLETE` | AWS-Konsole |
| 2 | Ausführung von Step Functions | `SUCCEEDED` | Ausführungsverlauf |
| 3 | Ausgabe der Kachelung | metadata.json unter `tiles/` | S3-Bucket |
| 4 | Ausgabe der Objekterkennung | JSON unter `detections/` | S3-Bucket |
| 5 | Ausgabe des Geo Enrichment | JSON unter `enriched/` | S3-Bucket |
| 6 | Historie der Änderungserkennung | Ein Datensatz wird in DynamoDB hinzugefügt | DynamoDB-Konsole |
| 7 | Warnmeldung | SNS-E-Mail empfangen | E-Mail prüfen |
| 8 | EMF-Metriken | Benutzerdefinierte Metriken in CloudWatch | CloudWatch-Konsole |

## Häufig gestellte Fragen

**F. Wie werden SAR-Daten (HDF5 von Sentinel-1) behandelt?**
A. Die Discovery-Lambda klassifiziert sie als `image_type=sar`; das Tiling lässt sich mit einem HDF5-Parser umsetzen (rasterio oder h5py). Für Object Detection ist ein dediziertes SAR-Analysemodell (SageMaker) erforderlich.

**F. Worauf beruht der Schwellenwert für die Bildgröße (5MB)?**
A. Es ist die Obergrenze des Bytes-Parameters der Rekognition-API DetectLabels. Über S3 sind bis zu 15MB möglich. Der Prototyp nutzt den Bytes-Weg.

**F. Wie genau ist die Änderungserkennung?**
A. Die aktuelle Implementierung ist ein einfacher Vergleich auf Basis der bbox-Fläche. Für den vollen Betrieb wird semantische Segmentierung auf SageMaker empfohlen.

**F. Ist ein Umzug nach GovCloud möglich?**
A. Ja, mit derselben Vorlage, indem `ap-northeast-1` in `us-gov-west-1` geändert wird. DoD CC SRG, CSfC und FedRAMP werden abgedeckt.

**F. Was sind die Punkte zur Kostenoptimierung?**
A. Den SageMaker Endpoint nur im realen Betrieb aktivieren (`EnableSageMaker=true`). Für Entwicklung und Demos genügt Rekognition allein.

## Fehlerbehebung

| Symptom | Ursache | Lösung |
|------|------|--------|
| Step Functions steht auf `FAILED` | Lambda-Timeout | Lambda-Speicher und Timeout erhöhen. Bei einer VPC-Lambda kann auf die ENI-Erstellung gewartet werden |
| `AccessDenied` vom S3 AP | Falsches Resource-ARN-Format in der IAM-Richtlinie | Das Format `arn:aws:s3:{region}:{account}:accesspoint/{name}/object/*` verwenden |
| Rekognition meldet `ImageTooLargeException` | Das Bild ist größer als 5MB | Mit `EnableSageMaker=true` neu bereitstellen oder DetectLabels über S3 verwenden |
| Kein Datensatz zur Änderungserkennung in DynamoDB | Beim ersten Lauf gibt es nichts zum Vergleichen | Die Änderungserkennung funktioniert ab dem zweiten Lauf (der erste legt die Baseline an) |
| Keine SNS-Benachrichtigung kommt an | Das E-Mail-Abonnement ist nicht bestätigt | Die Bestätigungs-E-Mail des SNS-Abonnements annehmen |
| `ROLLBACK_COMPLETE` bei der Bereitstellung | Fehlende Parameter oder Berechtigungen | Fehlerdetails in den CloudFormation-Ereignissen prüfen |

> Bei Problemen mit Bereitstellung oder Ausführung siehe den gemeinsamen [Bereitstellungsleitfaden](../../../../docs/en/deployment-guide.md#troubleshooting).
> Er enthält neben den häufigen Bereitstellungsfehlern auch das Symptom „Ausführung erfolgreich, Ergebnis aber leer“, nach Symptomen geordnet.

---

## Ausgabeziel: mit OutputDestination wählbar (Pattern B)

UC15 defense-satellite unterstützt seit dem Update vom 2026-05-11 den Parameter `OutputDestination`
(siehe `docs/output-destination-patterns.md`).

**Zielworkloads**: Kachelung von Satellitenbildern / Objekterkennung / Geo Enrichment

**Zwei Modi**:

### STANDARD_S3 (Standard, wie bisher)
Erstellt einen neuen S3-Bucket (`${AWS::StackName}-output-${AWS::AccountId}`)
und schreibt die KI-Ergebnisse dorthin. Nur das Manifest der Discovery-Lambda wird in den S3 Access Point geschrieben
(wie bisher).

```bash
# Voraussetzung: AWS SAM CLI ist erforderlich. sam build packt den Code und den gemeinsamen Layer automatisch.
sam build

sam deploy \
  --stack-name fsxn-defense-satellite-demo \
  --parameter-overrides \
    OutputDestination=STANDARD_S3 \
    ... (weitere Pflichtparameter)
```

### FSXN_S3AP (Muster „no data movement“)
Schreibt die Kachel-Metadaten, das JSON der Objekterkennung und die Geo-enriched-Erkennungsergebnisse über den FSx-for-ONTAP-S3-Access-Point
auf dasselbe **FSx-for-ONTAP-Volume** wie die ursprünglichen Satellitenbilder zurück.
Analysten können die KI-Ergebnisse direkt in ihrer bestehenden SMB/NFS-Verzeichnisstruktur einsehen.
Es wird kein Standard-S3-Bucket erstellt.

```bash
sam deploy \
  --stack-name fsxn-defense-satellite-demo \
  --parameter-overrides \
    OutputDestination=FSXN_S3AP \
    OutputS3APPrefix=ai-outputs/ \
    S3AccessPointName=eda-demo-s3ap \
    ... (weitere Pflichtparameter)
```

**Hinweise**:

- Die Angabe von `S3AccessPointName` wird dringend empfohlen (IAM erlaubt sowohl die Alias- als auch die ARN-Form)
- Die Objektgrößengrenze beträgt 50 GB (AWS-Spezifikation). Ein einzelnes PutObject reicht bis 5 GB; darüber ist ein Multipart-Upload zwingend
- Die ChangeDetection-Lambda nutzt nur DynamoDB und ist daher von `OutputDestination` nicht betroffen
- Die AlertGeneration-Lambda nutzt nur SNS und ist daher von `OutputDestination` nicht betroffen
- Zu den Einschränkungen aus der AWS-Spezifikation siehe
  [das Projekt-README](../README.de.md)
  und [`docs/output-destination-patterns.md`](../../../../docs/output-destination-patterns.md)

---

## Aufräumen

Löschen Sie die Ressourcen nach der Demo mit den folgenden Schritten:

```bash
# CloudFormation-Stack löschen
aws cloudformation delete-stack \
  --stack-name fsxn-uc15-demo \
  --region ap-northeast-1

# Auf den Abschluss der Löschung warten
aws cloudformation wait stack-delete-complete \
  --stack-name fsxn-uc15-demo \
  --region ap-northeast-1

# S3-Ausgabe-Bucket manuell löschen (wenn der Bucket nicht leer ist)
aws s3 rb s3://fsxn-uc15-demo-output-<account-id> --force
```

> **Hinweis**: Das Freigeben der ENIs einer VPC-Lambda kann 15-30 Minuten dauern (AWS-Spezifikation). Endet der Stack in `DELETE_FAILED`, versuchen Sie es nach einigen Minuten erneut.

---

## Geprüfte UI/UX-Screenshots

Nach derselben Richtlinie wie bei den Demos Phase 7 UC15/16/17 und UC6/11/14 sind **die UI/UX-Bildschirme Ziel, die Endbenutzer im
Arbeitsalltag tatsächlich sehen**. Technische Ansichten (Step-Functions-Graph, CloudFormation-
Stack-Ereignisse usw.) sind in `docs/verification-results-*.md` gesammelt.

### Prüfstatus dieses Anwendungsfalls

- ✅ **E2E-Prüfung**: SUCCEEDED (Phase 7 Extended Round, commit b77fc3b)
- 📸 **UI/UX-Aufnahmen**: ✅ abgeschlossen (Phase 8 Theme D, commit d7ebabd)

### Vorhandene Screenshots (aus der Prüfung in Phase 7)

![Step Functions Graph view（SUCCEEDED）](../../../../docs/screenshots/masked/uc15-demo/step-functions-graph-succeeded.png)

![S3-Ausgabe-Bucket](../../../../docs/screenshots/masked/uc15-demo/s3-output-bucket.png)

![S3-Enriched-Ausgabe](../../../../docs/screenshots/masked/uc15-demo/s3-enriched-output.png)

![DynamoDB-Änderungshistorie-Tabelle](../../../../docs/screenshots/masked/uc15-demo/dynamodb-change-history-table.png)

![SNS-Benachrichtigungs-Topics](../../../../docs/screenshots/masked/uc15-demo/sns-notification-topics.png)

### Ziel-Bildschirme für die erneute Prüfung (empfohlene Aufnahmeliste)

- S3-Ausgabe-Bucket (detections/, geo-enriched/, alerts/)
- JSON-Vorschau des Rekognition-Ergebnisses der Objekterkennung in Satellitenbildern
- Erkennungsergebnisse mit Koordinaten aus GeoEnrichment
- SNS-Warn-E-Mail
- KI-Ergebnisse auf dem FSx-for-ONTAP-Volume (im Modus FSXN_S3AP)

### Aufnahmeleitfaden

1. **Vorbereitung**:
   - Voraussetzungen mit `bash scripts/verify_phase7_prerequisites.sh` prüfen (ob das gemeinsame VPC/der S3 AP vorhanden sind)
   - Lambda mit `UC=defense-satellite bash scripts/package_generic_uc.sh` paketieren
   - Mit `bash scripts/deploy_generic_ucs.sh UC15` bereitstellen

2. **Beispieldaten ablegen**:
   - Ein Beispiel-GeoTIFF über den S3-AP-Alias unter dem Präfix `satellite-imagery/` hochladen
   - Step Functions `fsxn-defense-satellite-demo-workflow` starten (Eingabe `{}`)

3. **Aufnahme** (CloudShell und Terminal schließen, den Benutzernamen oben rechts im Browser schwärzen):
   - Gesamtansicht des S3-Ausgabe-Buckets `fsxn-defense-satellite-demo-output-<account>`
   - Vorschau des KI/ML-Ausgabe-JSON (detections, geo-enriched)
   - SNS-E-Mail-Benachrichtigung (die Benachrichtigung von AlertGeneration)

4. **Maskierung**:
   - Automatisch mit `python3 scripts/mask_uc_demos.py defense-satellite-demo` maskieren
   - Bei Bedarf zusätzlich nach `docs/screenshots/MASK_GUIDE.md` maskieren

5. **Aufräumen**:
   - Mit `bash scripts/cleanup_generic_ucs.sh UC15` löschen
   - Die Freigabe der VPC-Lambda-ENIs dauert 15-30 Minuten (AWS-Spezifikation)
