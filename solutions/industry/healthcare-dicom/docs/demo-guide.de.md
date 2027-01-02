# DICOM-Anonymisierungsworkflow — Demo Guide

🌐 **Language / 言語**: [日本語](demo-guide.md) | [English](demo-guide.en.md) | [한국어](demo-guide.ko.md) | [简体中文](demo-guide.zh-CN.md) | [繁體中文](demo-guide.zh-TW.md) | [Français](demo-guide.fr.md) | Deutsch | [Español](demo-guide.es.md)

> Hinweis: Diese Übersetzung wurde von Amazon Bedrock Claude erstellt. Beiträge zur Verbesserung der Übersetzungsqualität sind willkommen.

## Executive Summary

Diese Demo zeigt einen Workflow zur Anonymisierung medizinischer Bilder (DICOM). Es wird der Prozess zur automatischen Entfernung persönlicher Patienteninformationen für die gemeinsame Nutzung von Forschungsdaten und zur Überprüfung der Anonymisierungsqualität demonstriert.

**Kernbotschaft der Demo**: Automatische Entfernung von Patientenidentifikationsinformationen aus DICOM-Dateien und sichere Generierung anonymisierter Datensätze für die Forschungsnutzung.

**Geschätzte Dauer**: 3–5 Minuten

---

## Target Audience & Persona

| Kategorie | Details |
|------|------|
| **Position** | Medizinischer Informationsmanager / Klinischer Forschungsdatenmanager |
| **Tägliche Aufgaben** | Verwaltung medizinischer Bilder, Bereitstellung von Forschungsdaten, Datenschutz |
| **Herausforderung** | Manuelle Anonymisierung großer Mengen von DICOM-Dateien ist zeitaufwändig und fehleranfällig |
| **Erwartete Ergebnisse** | Sichere und zuverlässige Anonymisierung mit automatisierter Audit-Trail |

### Persona: Herr Takahashi (Klinischer Forschungsdatenmanager)

- Benötigt Anonymisierung von 10.000+ DICOM-Dateien für multizentrische Forschung
- Zuverlässige Entfernung von Patientennamen, IDs, Geburtsdaten usw. erforderlich
- „Ich möchte null Anonymisierungslücken garantieren und gleichzeitig die Bildqualität beibehalten"

---

## Demo Scenario: DICOM-Anonymisierung für gemeinsame Forschungsdatennutzung

### Gesamtübersicht des Workflows

```
DICOM-Dateien     Tag-Analyse      Anonymisierungs-    Qualitäts-
(mit Patienten-  → Metadaten-   →  verarbeitung     →  überprüfung
informationen)     extraktion       Entfernung pers.    Anonymisierungs-
                                    Informationen       bestätigung
                                    Hashing             Berichtserstellung
```

---

## Storyboard (5 Abschnitte / 3–5 Minuten)

### Section 1: Problem Statement (0:00–0:45)

**Narration (Zusammenfassung)**:
> Für multizentrische Forschung müssen 10.000 DICOM-Dateien anonymisiert werden. Manuelle Verarbeitung birgt Fehlerrisiken, und Datenschutzverletzungen sind inakzeptabel.

**Key Visual**: DICOM-Dateiliste, Hervorhebung von Patienteninformations-Tags

### Section 2: Workflow Trigger (0:45–1:30)

**Narration (Zusammenfassung)**:
> Spezifizierung des zu anonymisierenden Datensatzes und Start des Anonymisierungs-Workflows. Konfiguration der Anonymisierungsregeln (Entfernung, Hashing, Generalisierung).

**Key Visual**: Workflow-Start, Bildschirm zur Konfiguration der Anonymisierungsregeln

### Section 3: De-identification (1:30–2:30)

**Narration (Zusammenfassung)**:
> Automatische Verarbeitung der persönlichen Informations-Tags jeder DICOM-Datei. Patientenname → Hash, Geburtsdatum → Altersbereich, Einrichtungsname → anonymer Code. Bildpixeldaten werden beibehalten.

**Key Visual**: Fortschritt der Anonymisierungsverarbeitung, Vorher/Nachher der Tag-Konvertierung

### Section 4: Quality Verification (2:30–3:45)

**Narration (Zusammenfassung)**:
> Automatische Überprüfung der anonymisierten Dateien. Scannen aller Tags auf verbleibende persönliche Informationen. Überprüfung der Bildintegrität.

**Key Visual**: Überprüfungsergebnisse — Anonymisierungserfolgsrate, Liste verbleibender Risiko-Tags

### Section 5: Audit Report (3:45–5:00)

**Narration (Zusammenfassung)**:
> Automatische Generierung eines Audit-Berichts für die Anonymisierungsverarbeitung. Aufzeichnung der Verarbeitungsanzahl, Anzahl entfernter Tags, Überprüfungsergebnisse. Verwendbar als Einreichungsmaterial für Forschungsethikkommissionen.

**Key Visual**: Audit-Bericht (Verarbeitungszusammenfassung + Compliance-Nachweis)

---

## Screen Capture Plan

| # | Bildschirm | Abschnitt |
|---|------|-----------|
| 1 | DICOM-Dateiliste (vor Anonymisierung) | Section 1 |
| 2 | Workflow-Start / Regelkonfiguration | Section 2 |
| 3 | Fortschritt der Anonymisierungsverarbeitung | Section 3 |
| 4 | Qualitätsüberprüfungsergebnisse | Section 4 |
| 5 | Audit-Bericht | Section 5 |

---

## Narration Outline

| Abschnitt | Zeit | Kernbotschaft |
|-----------|------|--------------|
| Problem | 0:00–0:45 | „Anonymisierungslücken bei großen DICOM-Mengen sind inakzeptabel" |
| Trigger | 0:45–1:30 | „Anonymisierungsregeln konfigurieren und Workflow starten" |
| Processing | 1:30–2:30 | „Automatische Entfernung persönlicher Informations-Tags, Bildqualität wird beibehalten" |
| Verification | 2:30–3:45 | „Vollständiger Tag-Scan bestätigt null Anonymisierungslücken" |
| Report | 3:45–5:00 | „Automatische Generierung von Audit-Trails, einreichbar bei Ethikkommissionen" |

---

## Sample Data Requirements

| # | Daten | Verwendungszweck |
|---|--------|------|
| 1 | Test-DICOM-Dateien (20 Stück) | Hauptverarbeitungsziel |
| 2 | DICOM mit komplexer Tag-Struktur (5 Stück) | Edge Cases |
| 3 | DICOM mit privaten Tags (3 Stück) | Hochrisiko-Überprüfung |

---

## Timeline

### Erreichbar innerhalb 1 Woche

| Aufgabe | Erforderliche Zeit |
|--------|---------|
| Vorbereitung von Test-DICOM-Daten | 3 Stunden |
| Bestätigung der Pipeline-Ausführung | 2 Stunden |
| Erfassung von Bildschirmaufnahmen | 2 Stunden |
| Erstellung des Narrationsskripts | 2 Stunden |
| Videobearbeitung | 4 Stunden |

### Future Enhancements

- Automatische Erkennung und Entfernung von Text in Bildern (Burn-in)
- FHIR-Integration für Anonymisierungs-Mapping-Verwaltung
- Differenzielle Anonymisierung (inkrementelle Verarbeitung zusätzlicher Daten)

---

## Technical Notes

| Komponente | Rolle |
|--------------|------|
| Step Functions | Workflow-Orchestrierung |
| Lambda (Tag Parser) | DICOM-Tag-Analyse / Erkennung persönlicher Informationen |
| Lambda (De-identifier) | Tag-Anonymisierungsverarbeitung |
| Lambda (Verifier) | Qualitätsüberprüfung der Anonymisierung |
| Lambda (Report Generator) | Audit-Berichtserstellung |

### Fallback

| Szenario | Maßnahme |
|---------|------|
| DICOM-Parsing-Fehler | Verwendung vorverarbeiteter Daten |
| Überprüfungsfehler | Wechsel zu manuellem Bestätigungsablauf |

---

*Dieses Dokument ist ein Produktionsleitfaden für Demo-Videos für technische Präsentationen.*

---

## Über das Ausgabeziel: FSx for ONTAP S3 Access Point (Pattern A)

UC5 healthcare-dicom ist als **Pattern A: Native S3AP Output** klassifiziert
(siehe `docs/output-destination-patterns.md`).

**Design**: DICOM-Metadaten, Anonymisierungsergebnisse, PII-Erkennungslogs werden alle über FSx for ONTAP S3 Access Point
in **dasselbe FSx for ONTAP-Volume** wie die ursprünglichen medizinischen DICOM-Bilder zurückgeschrieben. Standard-S3-Buckets werden
nicht erstellt („no data movement"-Muster).

**CloudFormation-Parameter**:
- `S3AccessPointAlias`: S3 AP Alias zum Lesen von Eingabedaten
- `S3AccessPointOutputAlias`: S3 AP Alias zum Schreiben von Ausgaben (kann mit Eingabe identisch sein)

**Deployment-Beispiel**:
```bash
# 前提: AWS SAM CLI が必要です。sam build がコードと共有レイヤーを自動でパッケージングします。
sam build

sam deploy \
  --stack-name fsxn-healthcare-dicom-demo \
  --parameter-overrides \
    S3AccessPointAlias=eda-demo-s3ap-XYZ-ext-s3alias \
    S3AccessPointOutputAlias=eda-demo-s3ap-XYZ-ext-s3alias \
    ... (andere erforderliche Parameter)
```

**Sichtbarkeit für SMB/NFS-Benutzer**:
```
/vol/dicom/
  ├── patient_001/study_A/image.dcm    # Original-DICOM
  └── metadata/patient_001/             # AI-Anonymisierungsergebnisse (im selben Volume)
      └── study_A_anonymized.json
```

Für AWS-Spezifikationsbeschränkungen siehe
[Abschnitt „AWS-Spezifikationsbeschränkungen und Workarounds" in der Projekt-README](../README.md#aws-仕様上の制約と回避策)
sowie [`docs/output-destination-patterns.md`](../../../../docs/output-destination-patterns.md).

---

## Verifizierte UI/UX-Screenshots

Gemäß der gleichen Richtlinie wie bei den Demos für Phase 7 UC15/16/17 und UC6/11/14 werden **UI/UX-Bildschirme, die Endbenutzer in ihrer täglichen Arbeit tatsächlich
sehen**, als Ziel betrachtet. Technische Ansichten (Step Functions-Graph, CloudFormation-
Stack-Ereignisse usw.) werden in `docs/verification-results-*.md` konsolidiert.

### Verifizierungsstatus für diesen Use Case

- ⚠️ **E2E-Verifizierung**: Nur teilweise Funktionen (zusätzliche Verifizierung in Produktionsumgebung empfohlen)
- 📸 **UI/UX-Aufnahme**: ✅ SFN Graph abgeschlossen (Phase 8 Theme D, Commit c66084f)

### Aufnahmen bei Re-Deployment-Verifizierung am 2026-05-10 (UI/UX-fokussiert)

#### UC5 Step Functions Graph view (SUCCEEDED)

![UC5 Step Functions Graph view (SUCCEEDED)](../../../../docs/screenshots/masked/uc5-demo/uc5-stepfunctions-graph.png)

Step Functions Graph view ist der wichtigste Endbenutzer-Bildschirm, der den Ausführungsstatus jedes Lambda / Parallel / Map-States
farblich visualisiert.

### Vorhandene Screenshots (relevante aus Phase 1-6)

![UC5 Step Functions Graph view (SUCCEEDED)](../../../../docs/screenshots/masked/uc5-demo/step-functions-graph-succeeded.png)

![UC5 Step Functions Graph (Zoom-Ansicht — Details zu jedem Schritt)](../../../../docs/screenshots/masked/uc5-demo/step-functions-graph-zoomed.png)

### UI/UX-Zielbildschirme bei erneuter Verifizierung (empfohlene Aufnahmeliste)

- S3-Ausgabe-Bucket (dicom-metadata/, deid-reports/, diagnoses/)
- Comprehend Medical Entity-Erkennungsergebnisse (Cross-Region)
- Anonymisierte DICOM-Metadaten-JSON

### Aufnahmeleitfaden

1. **Vorbereitung**:
   - `bash scripts/verify_phase7_prerequisites.sh` zur Überprüfung der Voraussetzungen (gemeinsame VPC/S3 AP-Verfügbarkeit)
   - `UC=healthcare-dicom bash scripts/package_generic_uc.sh` für Lambda-Paketierung
   - `bash scripts/deploy_generic_ucs.sh UC5` für Deployment

2. **Beispieldatenplatzierung**:
   - Hochladen von Beispieldateien über S3 AP Alias zum `dicom/`-Präfix
   - Start von Step Functions `fsxn-healthcare-dicom-demo-workflow` (Eingabe `{}`)

3. **Aufnahme** (CloudShell/Terminal schließen, Benutzername oben rechts im Browser schwärzen):
   - Überblick über S3-Ausgabe-Bucket `fsxn-healthcare-dicom-demo-output-<account>`
   - Vorschau der AI/ML-Ausgabe-JSON (unter Bezugnahme auf das Format `build/preview_*.html`)
   - SNS-E-Mail-Benachrichtigung (falls zutreffend)

4. **Maskierungsverarbeitung**:
   - `python3 scripts/mask_uc_demos.py healthcare-dicom-demo` für automatische Maskierung
   - Zusätzliche Maskierung gemäß `docs/screenshots/MASK_GUIDE.md` (bei Bedarf)

5. **Bereinigung**:
   - `bash scripts/cleanup_generic_ucs.sh UC5` zum Löschen
   - VPC Lambda ENI-Freigabe dauert 15-30 Minuten (AWS-Spezifikation)

---

## FlexClone-Szenario: FlexClone von DICOM-Datensätzen für die klinische Forschung

### Überblick

Ein Datensatz einer klinischen Studie wird mit FlexClone pro Forschungsstudie getrennt, und jedes Forschungsteam
erhält eine unabhängige, beschreibbare Kopie. NFSv4.1 + Kerberos (sec=krb5p)
stellt die HIPAA-Konformität sicher, und die Lösung wird über den S3 AP in die serverlose Anonymisierungs-Pipeline integriert.

**Nutzen von FlexClone**:
- Einen großen DICOM-Datensatz (mehrere Hundert GB) sofort pro Forschungsstudie trennen
- Jedes Forschungsteam kann unabhängig schreiben (z. B. Anonymisierungsergebnisse speichern)
- HIPAA-konforme Zugriffskontrolle mit NFSv4.1 + Kerberos
- Integration in die serverlose Anonymisierungs-Pipeline über den S3 AP

### Architektur

```
Clinical Trial DICOM Dataset (Parent Volume)
    │
    ├── Snapshot: clinical_trial_2026_baseline
    │
    ├── FlexClone: study_cardiology → NFSv4.1 (sec=krb5p) → Cardiology Team
    ├── FlexClone: study_oncology   → NFSv4.1 (sec=krb5p) → Oncology Team
    └── FlexClone: study_neurology  → NFSv4.1 (sec=krb5p) → Neurology Team
                                              │
                                              └── S3AP → Lambda → Anonymization Pipeline
```

### Voraussetzungen

```bash
# Umgebungsvariablen setzen
export STACK_NAME="fsxn-flexclone-pipeline"
export ONTAP_MGMT_IP="10.0.1.100"
export ONTAP_SECRET="fsxn/ontap-credentials"
export SVM_UUID="xxxxxxxx-xxxx-xxxx-xxxx-xxxxxxxxxxxx"
export DICOM_VOLUME_UUID="xxxxxxxx-xxxx-xxxx-xxxx-xxxxxxxxxxxx"
export S3AP_ALIAS="fsxn-dicom-s3ap-xxx-ext-s3alias"
export S3AP_NAME="fsxn-dicom-s3ap"
export SNS_TOPIC_ARN="arn:aws:sns:ap-northeast-1:123456789012:healthcare-notifications"
export VPC_ID="vpc-xxx"
export SUBNET_IDS="subnet-aaa,subnet-bbb"
export SG_ID="sg-xxx"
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

### Step 2: FlexClone pro Forschungsstudie erstellen

```bash
# Liste der Forschungsstudien
STUDIES=("cardiology" "oncology" "neurology")
SNAPSHOT_NAME="clinical_trial_2026_baseline"

# FlexClone für jede Studie erstellen
for STUDY in "${STUDIES[@]}"; do
  aws stepfunctions start-execution \
    --state-machine-arn "arn:aws:states:ap-northeast-1:123456789012:stateMachine:fsxn-s3ap-flexclone-pipeline" \
    --input '{
      "volume_uuid": "'"${DICOM_VOLUME_UUID}"'",
      "snapshot_name": "'"${SNAPSHOT_NAME}"'",
      "clone_name": "study_'"${STUDY}"'",
      "junction_path": "/clinical/'"${STUDY}"'",
      "security_style": "unix",
      "s3ap_alias": "'"${S3AP_ALIAS}"'",
      "file_prefix": "clinical/'"${STUDY}"'/",
      "output_prefix": "clinical/'"${STUDY}"'/_anonymized/",
      "operation": "list_and_metadata",
      "process_files": true,
      "create_cifs_share": false
    }' &
done
wait
echo "All study FlexClones created"
```

### Step 3: NFSv4.1-+-Kerberos-Mount durch die Forschungsteams

```bash
# NFSv4.1-+-Kerberos-Mount (HIPAA-konform)
# sec=krb5p: Authentifizierung + Verschlüsselung + Integritätsschutz
sudo mount -t nfs -o vers=4.1,hard,timeo=600,retrans=2,sec=krb5p \
  "${ONTAP_MGMT_IP}:/clinical/cardiology" /mnt/dicom_study

# DICOM-Daten prüfen
ls /mnt/dicom_study/
# → patient_001/  patient_002/  ...  (vor der Anonymisierung)

# Forschungsteamspezifische Analyseergebnisse schreiben
mkdir -p /mnt/dicom_study/analysis_results/
# dcm2niix -o /mnt/dicom_study/analysis_results/ /mnt/dicom_study/patient_001/
```

### Step 4: Anonymisierungs-Pipeline über den S3 AP prüfen

```bash
# Anonymisierungs-Metadaten über den S3 AP prüfen
aws s3 ls "s3://${S3AP_ALIAS}/clinical/cardiology/_anonymized/"
aws s3 cp "s3://${S3AP_ALIAS}/clinical/cardiology/_anonymized/manifest.json" - | python3 -m json.tool
```

### Erwartete Ausgabe

```json
{
  "clone_result": {
    "clone_name": "study_cardiology",
    "clone_uuid": "abc12345-...",
    "junction_path": "/clinical/cardiology",
    "status": "created"
  },
  "process_result": {
    "file_count": 12847,
    "processed": 12847,
    "output_key": "clinical/cardiology/_anonymized/manifest.json"
  }
}
```

### Sicherheitsüberlegungen

| Punkt | Maßnahme |
|------|------|
| Zugriffskontrolle | NFSv4.1 + Kerberos (sec=krb5p) |
| Verschlüsselung (bei der Übertragung) | Verschlüsselung durch Kerberos |
| Verschlüsselung (im Ruhezustand) | Verschlüsselung des FSx-for-ONTAP-Volumes |
| Audit-Trail | S3-AP-Lineage-Metadaten + CloudTrail |
| Datenisolierung | Physische Isolierung durch FlexClone |
| Compliance | HIPAA, japanisches Gesetz zum Schutz personenbezogener Daten |

### Aufräumen

```bash
# FlexClones nach Abschluss der Forschung löschen
# Hinweis: Vor dem Löschen die Genehmigung der IRB (Ethikkommission) und die Datenaufbewahrungsrichtlinie prüfen

for STUDY in "${STUDIES[@]}"; do
  echo "Deleting FlexClone: study_${STUDY}"
done

# Stack löschen
aws cloudformation delete-stack --stack-name "${STACK_NAME}"
aws cloudformation wait stack-delete-complete --stack-name "${STACK_NAME}"
```

### Referenzen

- [FlexClone Serverless Patterns Leitfaden](../../../../docs/guides/flexclone-serverless-patterns-en.md)
- [AWS Docs: Process files serverlessly using Lambda](https://docs.aws.amazon.com/fsx/latest/ONTAPGuide/tutorial-process-files-with-lambda.html)
- [HIPAA on AWS](https://aws.amazon.com/compliance/hipaa-compliance/)

---

## Weiterführende Dokumentation

> Bei Problemen beim Deployment oder beim Lauf siehe den gemeinsamen [Deployment-Leitfaden](../../../../docs/en/deployment-guide.md#troubleshooting).
> Dort stehen die häufigen Deployment-Fehler sowie die Symptome „Lauf erfolgreich, Ergebnis leer“.
