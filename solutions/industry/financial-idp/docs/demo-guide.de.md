# Automatische Verarbeitung von Verträgen und Rechnungen — Demo Guide

🌐 **Language / 言語**: [日本語](demo-guide.md) | [English](demo-guide.en.md) | [한국어](demo-guide.ko.md) | [简体中文](demo-guide.zh-CN.md) | [繁體中文](demo-guide.zh-TW.md) | [Français](demo-guide.fr.md) | Deutsch | [Español](demo-guide.es.md)

> Hinweis: Diese Übersetzung wurde von Amazon Bedrock Claude erstellt. Beiträge zur Verbesserung der Übersetzungsqualität sind willkommen.

## Executive Summary

Diese Demo zeigt eine automatisierte Verarbeitungspipeline für Verträge und Rechnungen. Durch die Kombination von OCR-basierter Textextraktion und Entity-Extraktion werden strukturierte Daten automatisch aus unstrukturierten Dokumenten generiert.

**Kernbotschaft der Demo**: Papierbasierte Verträge und Rechnungen werden automatisch digitalisiert, und wichtige Informationen wie Beträge, Daten und Geschäftspartner werden sofort extrahiert und strukturiert.

**Geschätzte Dauer**: 3–5 Minuten

---

## Target Audience & Persona

| Kategorie | Details |
|------|------|
| **Position** | Manager Buchhaltungsabteilung / Vertragsmanagement-Verantwortlicher |
| **Tägliche Aufgaben** | Rechnungsverarbeitung, Vertragsverwaltung, Zahlungsfreigabe |
| **Herausforderung** | Manuelle Eingabe großer Mengen an Papierdokumenten ist zeitaufwändig |
| **Erwartete Ergebnisse** | Automatisierung der Dokumentenverarbeitung und Reduzierung von Eingabefehlern |

### Persona: Herr Yamada (Leiter Buchhaltungsabteilung)

- Verarbeitet monatlich 200+ Rechnungen
- Fehler und Verzögerungen durch manuelle Eingabe sind problematisch
- „Ich möchte, dass Beträge und Zahlungsfristen automatisch extrahiert werden, sobald eine Rechnung eintrifft"

---

## Demo Scenario: Rechnungs-Batch-Verarbeitung

### Gesamtworkflow-Übersicht

```
Dokumentenscan      OCR-Verarbeitung    Entity-           Strukturierte Daten
(PDF/Bild)      →   Textextraktion  →   Extraktion/   →   Ausgabe (JSON)
                                        Klassifizierung
                                        (KI-Analyse)
```

---

## Storyboard (5 Abschnitte / 3–5 Minuten)

### Section 1: Problem Statement (0:00–0:45)

**Narration (Zusammenfassung)**:
> Monatlich treffen über 200 Rechnungen ein. Die manuelle Eingabe von Beträgen, Daten und Geschäftspartnern ist zeitaufwändig und fehleranfällig.

**Key Visual**: Liste zahlreicher PDF-Rechnungsdateien

### Section 2: Document Upload (0:45–1:30)

**Narration (Zusammenfassung)**:
> Durch einfaches Ablegen gescannter Dokumente auf dem Dateiserver wird die automatische Verarbeitungspipeline gestartet.

**Key Visual**: Datei-Upload → Automatischer Workflow-Start

### Section 3: OCR & Extraction (1:30–2:30)

**Narration (Zusammenfassung)**:
> OCR extrahiert Text, und KI bestimmt den Dokumenttyp. Rechnungen, Verträge und Quittungen werden automatisch klassifiziert, und wichtige Felder werden aus jedem Dokument extrahiert.

**Key Visual**: OCR-Verarbeitungsfortschritt, Dokumentklassifizierungsergebnisse

### Section 4: Structured Output (2:30–3:45)

**Narration (Zusammenfassung)**:
> Extraktionsergebnisse werden als strukturierte Daten ausgegeben. Beträge, Zahlungsfristen, Geschäftspartnernamen, Rechnungsnummern usw. sind im JSON-Format verfügbar.

**Key Visual**: Extraktionsergebnistabelle (Rechnungsnummer, Betrag, Frist, Geschäftspartner)

### Section 5: Validation & Report (3:45–5:00)

**Narration (Zusammenfassung)**:
> KI bewertet die Zuverlässigkeit der Extraktionsergebnisse und markiert Elemente mit niedriger Zuverlässigkeit. Der Verarbeitungszusammenfassungsbericht bietet einen Überblick über den gesamten Verarbeitungsstatus.

**Key Visual**: Ergebnisse mit Zuverlässigkeitsscore, Verarbeitungszusammenfassungsbericht

---

## Screen Capture Plan

| # | Bildschirm | Abschnitt |
|---|------|-----------|
| 1 | Liste der Rechnungs-PDF-Dateien | Section 1 |
| 2 | Automatischer Workflow-Start | Section 2 |
| 3 | OCR-Verarbeitung/Dokumentklassifizierungsergebnisse | Section 3 |
| 4 | Strukturierte Datenausgabe (JSON/Tabelle) | Section 4 |
| 5 | Verarbeitungszusammenfassungsbericht | Section 5 |

---

## Narration Outline

| Abschnitt | Zeit | Kernbotschaft |
|-----------|------|--------------|
| Problem | 0:00–0:45 | „Die manuelle Verarbeitung von 200 Rechnungen pro Monat ist nicht mehr tragbar" |
| Upload | 0:45–1:30 | „Automatische Verarbeitung startet allein durch Dateiablage" |
| OCR | 1:30–2:30 | „OCR + KI für Dokumentklassifizierung und Feldextraktion" |
| Output | 2:30–3:45 | „Sofort als strukturierte Daten nutzbar" |
| Report | 3:45–5:00 | „Zuverlässigkeitsbewertung zeigt Stellen an, die menschliche Überprüfung erfordern" |

---

## Sample Data Requirements

| # | Daten | Verwendungszweck |
|---|--------|------|
| 1 | Rechnungs-PDFs (10 Stück) | Hauptverarbeitungsobjekt |
| 2 | Vertrags-PDFs (3 Stück) | Dokumentklassifizierungs-Demo |
| 3 | Quittungsbilder (3 Stück) | Bild-OCR-Demo |
| 4 | Scans niedriger Qualität (2 Stück) | Zuverlässigkeitsbewertungs-Demo |

---

## Timeline

### Innerhalb 1 Woche erreichbar

| Aufgabe | Erforderliche Zeit |
|--------|---------|
| Vorbereitung von Beispieldokumenten | 3 Stunden |
| Pipeline-Ausführungsbestätigung | 2 Stunden |
| Bildschirmaufnahmen | 2 Stunden |
| Erstellung des Narrationsskripts | 2 Stunden |
| Videobearbeitung | 4 Stunden |

### Future Enhancements

- Automatische Integration in Buchhaltungssysteme
- Integration von Genehmigungsworkflows
- Unterstützung mehrsprachiger Dokumente (Englisch, Chinesisch)

---

## Technical Notes

| Komponente | Rolle |
|--------------|------|
| Step Functions | Workflow-Orchestrierung |
| Lambda (OCR Processor) | Dokumenttextextraktion mit Textract |
| Lambda (Entity Extractor) | Entity-Extraktion mit Bedrock |
| Lambda (Classifier) | Dokumenttypklassifizierung |
| Amazon Athena | Aggregationsanalyse extrahierter Daten |

### Fallback

| Szenario | Maßnahme |
|---------|------|
| OCR-Genauigkeitsverlust | Vorverarbeiteten Text verwenden |
| Bedrock-Verzögerung | Vorab generierte Ergebnisse anzeigen |

---

*Dieses Dokument ist ein Produktionsleitfaden für Demo-Videos für technische Präsentationen.*

---

## Über das Ausgabeziel: FSx for ONTAP S3 Access Point (Pattern A)

UC2 financial-idp ist als **Pattern A: Native S3AP Output** klassifiziert
(siehe `docs/output-destination-patterns.md`).

**Design**: OCR-Ergebnisse von Rechnungen, strukturierte Metadaten und BedRock-Zusammenfassungen werden alle über den FSx for ONTAP S3 Access Point
auf **dasselbe FSx for ONTAP Volume** wie die Original-Rechnungs-PDFs zurückgeschrieben. Standard-S3-Buckets werden
nicht erstellt („no data movement"-Pattern).

**CloudFormation-Parameter**:
- `S3AccessPointAlias`: S3 AP Alias zum Lesen von Eingabedaten
- `S3AccessPointOutputAlias`: S3 AP Alias zum Schreiben von Ausgaben (kann mit Eingabe identisch sein)

**Deployment-Beispiel**:
```bash
# 前提: AWS SAM CLI が必要です。sam build がコードと共有レイヤーを自動でパッケージングします。
sam build

sam deploy \
  --stack-name fsxn-financial-idp-demo \
  --parameter-overrides \
    S3AccessPointAlias=eda-demo-s3ap-XYZ-ext-s3alias \
    S3AccessPointOutputAlias=eda-demo-s3ap-XYZ-ext-s3alias \
    ... (andere erforderliche Parameter)
```

**Sichtbarkeit für SMB/NFS-Benutzer**:
```
/vol/invoices/
  ├── 2026/05/invoice_001.pdf          # Original-Rechnung
  └── summaries/2026/05/                # KI-generierte Zusammenfassung (im selben Volume)
      └── invoice_001.json
```

Für AWS-Spezifikationsbeschränkungen siehe
[Abschnitt „AWS-Spezifikationsbeschränkungen und Workarounds" im Projekt-README](../README.md#aws-仕様上の制約と回避策)
sowie [`docs/output-destination-patterns.md`](../../../../docs/output-destination-patterns.md).

---

## Verifizierte UI/UX-Screenshots

Gemäß der gleichen Richtlinie wie bei den Demos von Phase 7 UC15/16/17 und UC6/11/14 werden **UI/UX-Bildschirme, die Endbenutzer in ihrer täglichen Arbeit tatsächlich
sehen**, als Ziel betrachtet. Technische Ansichten (Step Functions Graph, CloudFormation
Stack-Events usw.) werden in `docs/verification-results-*.md` konsolidiert.

### Verifizierungsstatus für diesen Use Case

- ⚠️ **E2E-Verifizierung**: Nur teilweise Funktionen (zusätzliche Verifizierung in Produktionsumgebung empfohlen)
- 📸 **UI/UX-Aufnahme**: ✅ SFN Graph abgeschlossen (Phase 8 Theme D, Commit 081cc66)

### Aufnahmen bei Re-Deployment-Verifizierung am 2026-05-10 (UI/UX-fokussiert)

#### UC2 Step Functions Graph view (SUCCEEDED)

![UC2 Step Functions Graph view (SUCCEEDED)](../../../../docs/screenshots/masked/uc2-demo/uc2-stepfunctions-graph.png)

Die Step Functions Graph View ist der wichtigste Endbenutzer-Bildschirm, der den Ausführungsstatus jedes Lambda / Parallel / Map State
farblich visualisiert.

### Vorhandene Screenshots (relevante aus Phase 1-6)

![UC2 Step Functions Graph view (SUCCEEDED)](../../../../docs/screenshots/masked/uc2-demo/step-functions-graph-succeeded.png)

### UI/UX-Zielbildschirme bei Re-Verifizierung (empfohlene Aufnahmeliste)

- S3-Ausgabe-Bucket (textract-results/, comprehend-entities/, reports/)
- Textract OCR-Ergebnis-JSON (aus Verträgen und Rechnungen extrahierte Felder)
- Comprehend Entity-Erkennungsergebnisse (Organisationsnamen, Daten, Beträge)
- Von Bedrock generierte Zusammenfassungsberichte

### Aufnahmeleitfaden

1. **Vorbereitung**:
   - Voraussetzungen mit `bash scripts/verify_phase7_prerequisites.sh` prüfen (gemeinsame VPC/S3 AP vorhanden)
   - Lambda-Paket mit `UC=financial-idp bash scripts/package_generic_uc.sh`
   - Deployment mit `bash scripts/deploy_generic_ucs.sh UC2`

2. **Beispieldaten platzieren**:
   - Beispieldateien über S3 AP Alias mit Präfix `invoices/` hochladen
   - Step Functions `fsxn-financial-idp-demo-workflow` starten (Eingabe `{}`)

3. **Aufnahme** (CloudShell/Terminal schließen, Benutzername oben rechts im Browser schwärzen):
   - Überblick über S3-Ausgabe-Bucket `fsxn-financial-idp-demo-output-<account>`
   - Vorschau der AI/ML-Ausgabe-JSONs (Format aus `build/preview_*.html` als Referenz)
   - SNS-E-Mail-Benachrichtigung (falls zutreffend)

4. **Maskierung**:
   - Automatische Maskierung mit `python3 scripts/mask_uc_demos.py financial-idp-demo`
   - Zusätzliche Maskierung nach `docs/screenshots/MASK_GUIDE.md` (bei Bedarf)

5. **Bereinigung**:
   - Löschen mit `bash scripts/cleanup_generic_ucs.sh UC2`
   - VPC Lambda ENI-Freigabe dauert 15-30 Minuten (AWS-Spezifikation)

---

## FlexClone-Szenario: Point-in-Time-FlexClone für vierteljährliche Audits

### Überblick

Ausgelöst durch ein vierteljährliches Compliance-Ereignis, wird mit FlexClone eine Point-in-Time-Kopie des Volumes mit Finanzdokumenten
erstellt. Das Audit-Team erhält eine schreibgeschützte
SMB/NTFS-Freigabe, und Data-Lineage-Aufzeichnungen liefern einen manipulationssicheren Nachweis.

**Nutzen von FlexClone**:
- Die aufgrund regulatorischer Vorgaben erforderliche Point-in-Time-Kopie sofort erstellen
- Schreibgeschützte Zugriffskontrolle für das Audit-Team über NTFS-ACLs
- Erkennung von Datenmanipulation über input_checksum (tamper evidence)
- Keine Auswirkung auf das Produktiv-Volume (keine I/O-Konkurrenz)

### Architektur

```
Compliance Event (Quarterly)
    │
    └── Step Functions Pipeline
            ├── Lambda: Create Snapshot (audit_Q2_2026)
            ├── Lambda: Create FlexClone (Read-Only Junction)
            ├── Lambda: Create CIFS Share (NTFS ACL)
            ├── Lambda: Record Lineage (input_checksum + timestamp)
            └── SNS: Notify Audit Team
```

### Voraussetzungen

```bash
# Umgebungsvariablen setzen
export STACK_NAME="fsxn-flexclone-pipeline"
export ONTAP_MGMT_IP="10.0.1.100"
export ONTAP_SECRET="fsxn/ontap-credentials"
export SVM_UUID="xxxxxxxx-xxxx-xxxx-xxxx-xxxxxxxxxxxx"
export SVM_NAME="svm-finance"
export FINANCIAL_VOLUME_UUID="xxxxxxxx-xxxx-xxxx-xxxx-xxxxxxxxxxxx"
export S3AP_ALIAS="fsxn-finance-s3ap-xxx-ext-s3alias"
export S3AP_NAME="fsxn-finance-s3ap"
export SNS_TOPIC_ARN="arn:aws:sns:ap-northeast-1:123456789012:audit-notifications"
export VPC_ID="vpc-xxx"
export SUBNET_IDS="subnet-aaa,subnet-bbb"
export SG_ID="sg-xxx"
export QUARTER="Q2_2026"
```

### Step 1: Pipeline bereitstellen

```bash
sam deploy \
  --stack-name "${STACK_NAME}" \
  --parameter-overrides \
    S3AccessPointAlias="${S3AP_ALIAS}" \
    S3AccessPointName="${S3AP_NAME}" \
    VpcId="${VPC_ID}" \
  --capabilities CAPABILITY_NAMED_IAM \
  --resolve-s3
```

### Step 2: FlexClone für das vierteljährliche Audit erstellen

```bash
# Audit-Pipeline ausführen
aws stepfunctions start-execution \
  --state-machine-arn "arn:aws:states:ap-northeast-1:123456789012:stateMachine:fsxn-s3ap-flexclone-pipeline" \
  --input '{
    "volume_uuid": "'"${FINANCIAL_VOLUME_UUID}"'",
    "snapshot_name": "audit_'"${QUARTER}"'_'"$(date +%Y%m%d_%H%M%S)"'",
    "clone_name": "audit_'"${QUARTER}"'",
    "junction_path": "/audit/'"${QUARTER}"'",
    "security_style": "ntfs",
    "s3ap_alias": "'"${S3AP_ALIAS}"'",
    "file_prefix": "audit/'"${QUARTER}"'/",
    "output_prefix": "audit/'"${QUARTER}"'/_lineage/",
    "operation": "list_and_metadata",
    "process_files": true,
    "create_cifs_share": true,
    "svm_name": "'"${SVM_NAME}"'",
    "share_name": "audit_'"${QUARTER}"'",
    "share_comment": "'"${QUARTER}"' Quarterly Audit - Read Only"
  }'
```

### Step 3: SMB-Zugriff des Audit-Teams

```powershell
# SMB-Mount von einem Windows-Client (Audit-Team)
net use A: \\svm-finance.corp.local\audit_Q2_2026 /user:CORP\audit_team /persistent:yes

# Schreibgeschützten Zugriff prüfen
dir A:\
# → contracts\  invoices\  statements\  ...

# Manipulationserkennung: Schreibzugriffe auf Dateien werden abgelehnt
echo test > A:\test.txt
# → Access is denied.
```

### Step 4: Lineage-Aufzeichnungen prüfen

```bash
# Lineage-Metadaten über den S3 AP prüfen
aws s3 cp "s3://${S3AP_ALIAS}/audit/${QUARTER}/_lineage/manifest.json" - | python3 -m json.tool

# Erwartete Ausgabe: Dateiliste + Prüfsummen + Zeitstempel
```

### Erwartete Ausgabe

```json
{
  "snapshot_result": {
    "snapshot_name": "audit_Q2_2026_20260630_235959",
    "snapshot_uuid": "abc12345-...",
    "status": "created"
  },
  "clone_result": {
    "clone_name": "audit_Q2_2026",
    "clone_uuid": "def67890-...",
    "junction_path": "/audit/Q2_2026",
    "status": "created"
  },
  "process_result": {
    "file_count": 3847,
    "processed": 3847,
    "output_key": "audit/Q2_2026/_lineage/manifest.json"
  },
  "cifs_result": {
    "share_name": "audit_Q2_2026",
    "status": "created"
  }
}
```

### Aufräumen

```bash
# Aufräumen nach Ende des Audit-Zeitraums
# Hinweis: Vor dem Löschen die regulatorisch vorgeschriebene Aufbewahrungsfrist prüfen

# CIFS-Freigabe löschen
# curl -X DELETE "https://${ONTAP_MGMT_IP}/api/protocols/cifs/shares/${SVM_UUID}/audit_${QUARTER}"

# FlexClone löschen
# curl -X DELETE "https://${ONTAP_MGMT_IP}/api/storage/volumes/<clone_uuid>"

# Stack löschen
aws cloudformation delete-stack --stack-name "${STACK_NAME}"
aws cloudformation wait stack-delete-complete --stack-name "${STACK_NAME}"
```

### Referenzen

- [FlexClone Serverless Patterns Leitfaden](../../../../docs/guides/flexclone-serverless-patterns-en.md)
- [AWS Blog: Accelerate development refresh cycles with FSx for ONTAP cloning](https://aws.amazon.com/blogs/storage/accelerate-development-refresh-cycles-and-optimize-cost-with-amazon-fsx-for-netapp-ontap-cloning/)

---

## Weiterführende Dokumentation

> Bei Problemen beim Deployment oder beim Lauf siehe den gemeinsamen [Deployment-Leitfaden](../../../../docs/en/deployment-guide.md#troubleshooting).
> Dort stehen die häufigen Deployment-Fehler sowie die Symptome „Lauf erfolgreich, Ergebnis leer“.
