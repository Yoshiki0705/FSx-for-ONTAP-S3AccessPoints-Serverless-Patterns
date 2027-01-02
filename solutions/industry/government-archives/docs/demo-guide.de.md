# Behörden und öffentliche Akten — FOIA-Bearbeitung und PII-Schwärzung Demo Guide

🌐 **Language / 言語**: [日本語](demo-guide.md) | [English](demo-guide.en.md) | [한국어](demo-guide.ko.md) | [简体中文](demo-guide.zh-CN.md) | [繁體中文](demo-guide.zh-TW.md) | [Français](demo-guide.fr.md) | Deutsch | [Español](demo-guide.es.md)

## Executive Summary

Mit der Digitalisierung der Aktenverwaltung in Kommunen und Behörden ist es zur großen Belastung geworden, PII-Erkennung und Schwärzung innerhalb der gesetzlichen FOIA-Frist (Informationsfreiheit) von 20 Arbeitstagen abzuschließen. Diese Demo nutzt eine serverlose Pipeline, die OCR mit Textract, PII-Erkennung mit Comprehend und Dokumentklassifizierung mit Bedrock kombiniert und so die früher stundenlange manuelle Schwärzung in Minuten automatisiert. Ein FSx-for-ONTAP-S3-AP ermöglicht Zero-Copy-Zugriff auf den vorhandenen Dateispeicher, und die Aufbewahrungsfristen nach NARA GRS werden automatisch verwaltet.

## Target Audience & Persona

| Punkt | Details |
|------|------|
| **Anwendungsfall-ID** | UC16 |
| **Branche** | Behörden und Verwaltung öffentlicher Akten |
| **Haupt-Persona** | FOIA-Sachbearbeiter einer Behörde / Verantwortliche für die Aktenverwaltung |
| **Rolle** | FOIA-Anfragen bearbeiten, öffentliche Akten klassifizieren, aufbewahren und schwärzen |
| **Herausforderung** | PII-Erkennung und Schwärzung erfolgen manuell, sodass die Bearbeitung innerhalb der gesetzlichen Frist schwierig ist |
| **Erwartetes Ergebnis** | Automatische PII-Erkennung und Schwärzung mit KI senken die Bearbeitungszeit von Stunden auf Minuten und halten die gesetzliche Frist ein |
| **Technisches Niveau** | Versiert im Umgang mit Dokumentenmanagementsystemen, Cloud-Kenntnisse auf Anfänger- bis mittlerem Niveau |

## Demo Scenario

```mermaid
graph LR
    A[Öffentliche Akten PDF/Bilder] --> B[FSx for ONTAP S3 AP]
    B --> C[Step-Functions-Workflow]
    C --> D[OCR<br/>Textract]
    D --> E[Classification<br/>Comprehend/Bedrock]
    E --> F[PII Detection<br/>Comprehend]
    F --> G[Redaction<br/>Schwärzung]
    G --> H[Index Generation<br/>OpenSearch]
    C --> I[FOIA Deadline<br/>DynamoDB + SNS]
    G --> J[S3-Ausgabe-Bucket]
    I --> K[Erinnerungsbenachrichtigung]
```

**Workflow-Überblick**:

1. Öffentliche Akten (PDF/Bilder) auf dem FSx-for-ONTAP-Volume ablegen (Zugriff über den S3 AP)
2. OCR-Text mit Textract extrahieren
3. Dokumente mit Comprehend / Bedrock klassifizieren (Vertraulichkeitsstufe bestimmen)
4. PII-Entitäten (personenbezogene Daten) mit Comprehend erkennen
5. Erkannte PII automatisch schwärzen (nur Hash und Offset speichern)
6. Index in OpenSearch erzeugen (optional)
7. FOIA-Fristverwaltung + SNS-Erinnerungsbenachrichtigung

## Schritt-für-Schritt-Bereitstellung und -Prüfung

### Step 1: Voraussetzungen prüfen

Stellen Sie sicher, dass die folgende Umgebung vorhanden ist:

- AWS-Konto, Region ap-northeast-1
- FSx for ONTAP + S3 Access Point bereits konfiguriert
- `government-archives/template-deploy.yaml` bereitstellen (Kosten mit `OpenSearchMode=none` begrenzen)
- AWS CLI v2 installiert
- Geeignete IAM-Berechtigungen (CloudFormation, Step Functions, S3, Lambda, Textract, Comprehend, Bedrock)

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
cd fsxn-s3ap-serverless-patterns/solutions/industry/government-archives
```

### Step 3: Beispieldaten für den Test ablegen

```bash
# Beispiel-PDF (mit vertraulichen Informationen) hochladen
aws s3 cp sample-foia-request.pdf \
  s3://<s3-ap-arn>/archives/2026/05/req-001.pdf
```

### Step 4: SAM-Build und Bereitstellung

```bash
# Voraussetzung: AWS SAM CLI ist erforderlich. sam build packt den Code und den gemeinsamen Layer automatisch.
sam build

sam deploy \
  --stack-name fsxn-uc16-demo \
  --parameter-overrides \
    S3AccessPointAlias=<your-ap-ext-s3alias> \
    VpcId=<vpc-id> \
    PrivateSubnetIds=<subnet-ids> \
    NotificationEmail=ops@example.com \
    OpenSearchMode=none \
  --capabilities CAPABILITY_NAMED_IAM \
  --resolve-s3 \
  --region ap-northeast-1
```

Die Bereitstellung dauert etwa 5 Minuten. Prüfen Sie in der CloudFormation-Konsole, dass der Stack-Status `CREATE_COMPLETE` erreicht.

### Step 5: Workflow manuell ausführen

```bash
# Step Functions ausführen
aws stepfunctions start-execution \
  --state-machine-arn <uc16-StateMachineArn> \
  --input '{"opensearch_enabled": "none"}'
```

Test der FOIA-Fristverfolgung:

```bash
# FOIA-Anfrage registrieren
aws dynamodb put-item \
  --table-name <fsxn-uc16-demo>-foia-requests \
  --item '{
    "request_id": {"S": "REQ-001"},
    "status": {"S": "PENDING"},
    "deadline": {"S": "2026-05-25"},
    "requester": {"S": "jane@example.com"}
  }'

# FOIA-Deadline-Lambda manuell ausführen
aws lambda invoke \
  --function-name <fsxn-uc16-demo>-foia-deadline \
  --payload '{}' \
  response.json && cat response.json
```

SNS-Benachrichtigungs-E-Mail prüfen.

### Step 6: Ausgabe prüfen

```bash
# OCR-Textergebnis
aws s3 ls s3://<output-bucket>/ocr-results/

# Ergebnis der Dokumentklassifizierung
aws s3 ls s3://<output-bucket>/classifications/

# Ergebnis der PII-Erkennung
aws s3 ls s3://<output-bucket>/pii-entities/

# Geschwärzter Text
aws s3 ls s3://<output-bucket>/redacted/

# Schwärzungs-Metadaten (Sidecar)
aws s3 ls s3://<output-bucket>/redaction-metadata/
```

Ausgabestruktur:
- `ocr-results/archives/2026/05/req-001.pdf.txt` (Rohtext)
- `classifications/archives/2026/05/req-001.pdf.json` (Klassifizierungsergebnis)
- `pii-entities/archives/2026/05/req-001.pdf.json` (PII-Erkennung)
- `redacted/archives/2026/05/req-001.pdf.txt` (geschwärzte Fassung)
- `redaction-metadata/archives/2026/05/req-001.pdf.json`（sidecar）

## Prüfcheckliste

| # | Prüfpunkt | Erwartetes Ergebnis | Prüfmethode |
|---|----------|----------|----------|
| 1 | Erstellung des CloudFormation-Stacks | `CREATE_COMPLETE` | AWS-Konsole |
| 2 | Ausführung von Step Functions | `SUCCEEDED` | Ausführungsverlauf |
| 3 | OCR-Textextraktion | .txt unter `ocr-results/` | S3-Bucket |
| 4 | Dokumentklassifizierung | JSON unter `classifications/` | S3-Bucket |
| 5 | PII-Erkennung | JSON unter `pii-entities/` | S3-Bucket |
| 6 | Schwärzung | Geschwärzter Text unter `redacted/` | S3-Bucket |
| 7 | FOIA-Fristverwaltung | Ein Datensatz wird in DynamoDB registriert | DynamoDB-Konsole |
| 8 | Erinnerungsbenachrichtigung | SNS-E-Mail empfangen | E-Mail prüfen |

## Häufig gestellte Fragen

**F. Lässt sich das japanische Informationsfreiheitsgesetz (30 Tage) abbilden?**
A. Ja, indem `REMINDER_DAYS_BEFORE` und die fest codierten 20 Arbeitstage angepasst werden (von US-Bundesfeiertagen zu japanischen Feiertagen).

**F. Wo wird die ursprüngliche PII gespeichert?**
A. Nirgends. `pii-entities/*.json` enthält nur SHA-256-Hashes, und `redaction-metadata/*.json` nur Hashes und Offsets. Zur Wiederherstellung muss vom Originaltext aus neu gelaufen werden.

**F. Wie lassen sich die Kosten von OpenSearch Serverless senken?**
A. Das Minimum von 2 OCUs kostet etwa 350 $ pro Monat. Außerhalb der Produktion wird das Anhalten empfohlen.
A. Mit `OpenSearchMode=none` überspringen oder mit `OpenSearchMode=managed` + `t3.small.search × 1` auf etwa 25 $ pro Monat begrenzen.

**F. Wie aktiviert man OpenSearch?**
A. `OpenSearchMode=serverless` ermöglicht eine vollwertige Suche. Für FedRAMP-High-Anforderungen wird der Umzug nach GovCloud empfohlen.

**F. Wie wirkt es mit Bedrock-Agenten zusammen?**
A. Als nächster Schritt ist die Erzeugung interaktiver FOIA-Antworten mit einem Bedrock-Agenten geplant.

## Fehlerbehebung

| Symptom | Ursache | Lösung |
|------|------|--------|
| Textract meldet `UnsupportedDocumentException` | Nicht unterstütztes Dateiformat | Nur PDF, PNG, JPEG und TIFF werden unterstützt. Dateiformat prüfen |
| Comprehend meldet `TextSizeLimitExceededException` | Der Text ist größer als 100KB | Text aufteilen und verarbeiten oder die Batch-API von Comprehend verwenden |
| `AccessDenied` vom S3 AP | Falsches ARN-Format in der IAM-Richtlinie | Das Format `arn:aws:s3:{region}:{account}:accesspoint/{name}/object/*` verwenden |
| Die FOIA-Deadline-Lambda schlägt fehl | Der DynamoDB-Tabellenname stimmt nicht überein | Den exakten Tabellennamen aus den Stack-Ausgaben verwenden |
| OpenSearch-Verbindungsfehler | Läuft mit `OpenSearchMode=none` | Die OpenSearch-bezogenen Schritte werden gemäß Entwurf übersprungen. Mit `serverless` neu bereitstellen |
| Keine SNS-Benachrichtigung kommt an | Das E-Mail-Abonnement ist nicht bestätigt | Die Bestätigungs-E-Mail des SNS-Abonnements annehmen |
| Textract-Cross-Region-Fehler | API, die Textract in ap-northeast-1 fehlt | Einige Textract-APIs werden nach us-east-1 geleitet (wie vorgesehen) |

> Bei Problemen mit Bereitstellung oder Ausführung siehe den gemeinsamen [Bereitstellungsleitfaden](../../../../docs/en/deployment-guide.md#troubleshooting).
> Er enthält neben den häufigen Bereitstellungsfehlern auch das Symptom „Ausführung erfolgreich, Ergebnis aber leer“, nach Symptomen geordnet.

---

## Ausgabeziel: mit OutputDestination wählbar (Pattern B)

UC16 government-archives unterstützt seit dem Update vom 2026-05-11 den Parameter `OutputDestination`
(siehe `docs/output-destination-patterns.md`).

**Zielworkloads**: OCR-Text / Dokumentklassifizierung / PII-Erkennung / Schwärzung / Dokumente vor OpenSearch

**Zwei Modi**:

### STANDARD_S3 (Standard, wie bisher)
Erstellt einen neuen S3-Bucket (`${AWS::StackName}-output-${AWS::AccountId}`)
und schreibt die KI-Ergebnisse dorthin. Nur das Manifest der Discovery-Lambda wird in den S3 Access Point geschrieben
(wie bisher).

```bash
# Voraussetzung: AWS SAM CLI ist erforderlich. sam build packt den Code und den gemeinsamen Layer automatisch.
sam build

sam deploy \
  --stack-name fsxn-government-archives-demo \
  --parameter-overrides \
    OutputDestination=STANDARD_S3 \
    ... (weitere Pflichtparameter)
```

### FSXN_S3AP (Muster „no data movement“)
Schreibt OCR-Text, Klassifizierungsergebnisse, PII-Erkennungsergebnisse, geschwärzte Dokumente und Schwärzungs-Metadaten über den FSx-for-ONTAP-S3-Access-Point
auf dasselbe **FSx-for-ONTAP-Volume** wie die Originaldokumente zurück.
Aktenverantwortliche können die KI-Ergebnisse direkt in ihrer bestehenden SMB/NFS-Verzeichnisstruktur einsehen.
Es wird kein Standard-S3-Bucket erstellt.

```bash
sam deploy \
  --stack-name fsxn-government-archives-demo \
  --parameter-overrides \
    OutputDestination=FSXN_S3AP \
    OutputS3APPrefix=ai-outputs/ \
    S3AccessPointName=eda-demo-s3ap \
    ... (weitere Pflichtparameter)
```

**Zurücklesen in der Kette**:

UC16 ist eine Kette, in der jede nachfolgende Lambda die Ausgabe der vorherigen Stufe zurückliest (OCR → Classification →
EntityExtraction → Redaction → IndexGeneration); daher liest sie mit `get_bytes/get_text/get_json` von `shared/output_writer.py`
vom selben Ziel zurück, in das geschrieben wurde.
Dadurch funktioniert das Zurücklesen vom FSx-for-ONTAP-S3-Access-Point auch
bei `OutputDestination=FSXN_S3AP`, und die gesamte Kette arbeitet mit einem einheitlichen Ziel.

**Hinweise**:

- Die Angabe von `S3AccessPointName` wird dringend empfohlen (IAM erlaubt sowohl die Alias- als auch die ARN-Form)
- Die Objektgrößengrenze beträgt 50 GB (AWS-Spezifikation). Ein einzelnes PutObject reicht bis 5 GB; darüber ist ein Multipart-Upload zwingend
- Die ComplianceCheck-Lambda nutzt nur DynamoDB und ist daher von `OutputDestination` nicht betroffen
- Die FoiaDeadlineReminder-Lambda nutzt nur DynamoDB + SNS und ist daher nicht betroffen
- Der OpenSearch-Index wird separat über den Parameter `OpenSearchMode` verwaltet (unabhängig von `OutputDestination`)
- Zu den Einschränkungen aus der AWS-Spezifikation siehe
  [das Projekt-README](../README.de.md)
  und [`docs/output-destination-patterns.md`](../../../../docs/output-destination-patterns.md)

---

## Aufräumen

Löschen Sie die Ressourcen nach der Demo mit den folgenden Schritten:

```bash
# CloudFormation-Stack löschen
aws cloudformation delete-stack \
  --stack-name fsxn-uc16-demo \
  --region ap-northeast-1

# Auf den Abschluss der Löschung warten
aws cloudformation wait stack-delete-complete \
  --stack-name fsxn-uc16-demo \
  --region ap-northeast-1

# S3-Ausgabe-Bucket manuell löschen (wenn der Bucket nicht leer ist)
aws s3 rb s3://fsxn-uc16-demo-output-<account-id> --force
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

![Step Functions Graph view（SUCCEEDED）](../../../../docs/screenshots/masked/uc16-demo/step-functions-graph-succeeded.png)

![S3-Ausgabe-Bucket](../../../../docs/screenshots/masked/uc16-demo/s3-output-bucket.png)

![DynamoDB-Retention-Tabelle](../../../../docs/screenshots/masked/uc16-demo/dynamodb-retention-table.png)

### Ziel-Bildschirme für die erneute Prüfung (empfohlene Aufnahmeliste)

- S3-Ausgabe-Bucket (ocr-results/, classified/, redacted/, compliance/)
- JSON-Vorschau des Textract-OCR-Ergebnisses (Cross-Region us-east-1)
- Vorschau eines geschwärzten Dokuments (Redaction)
- DynamoDB-Retention-Tabelle (FOIA-Fristverwaltung)
- SNS-E-Mail-Benachrichtigung mit FOIA-Erinnerung
- OpenSearch-Index (Ergebnis von IndexGeneration, wenn OpenSearchMode aktiviert ist)
- KI-Ergebnisse auf dem FSx-for-ONTAP-Volume (im Modus FSXN_S3AP)

### Aufnahmeleitfaden

1. **Vorbereitung**:
   - Voraussetzungen mit `bash scripts/verify_phase7_prerequisites.sh` prüfen (ob das gemeinsame VPC/der S3 AP vorhanden sind)
   - Lambda mit `UC=government-archives bash scripts/package_generic_uc.sh` paketieren
   - Mit `bash scripts/deploy_generic_ucs.sh UC16` bereitstellen

2. **Beispieldaten ablegen**:
   - Beispiel-PDFs/-Bilder über den S3-AP-Alias unter dem Präfix `archives/` hochladen
   - Step Functions `fsxn-government-archives-demo-workflow` starten (Eingabe `{}`)

3. **Aufnahme** (CloudShell und Terminal schließen, den Benutzernamen oben rechts im Browser schwärzen):
   - Gesamtansicht des S3-Ausgabe-Buckets `fsxn-government-archives-demo-output-<account>`
   - Vorschau des Ausgabe-JSON jeder Stufe OCR / Classification / Redaction
   - Elementliste der DynamoDB-Retention-Tabelle
   - SNS-FOIA-Erinnerungs-E-Mail

4. **Maskierung**:
   - Automatisch mit `python3 scripts/mask_uc_demos.py government-archives-demo` maskieren
   - Bei Bedarf zusätzlich nach `docs/screenshots/MASK_GUIDE.md` maskieren

5. **Aufräumen**:
   - Mit `bash scripts/cleanup_generic_ucs.sh UC16` löschen
   - Die Freigabe der VPC-Lambda-ENIs dauert 15-30 Minuten (AWS-Spezifikation)
