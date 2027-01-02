# Verwaltung kreativer Assets — Katalogisierung von Assets und Prüfung der Markenkonformität Demo Guide

🌐 **Language / 言語**: [日本語](demo-guide.md) | [English](demo-guide.en.md) | [한국어](demo-guide.ko.md) | [简体中文](demo-guide.zh-CN.md) | [繁體中文](demo-guide.zh-TW.md) | [Français](demo-guide.fr.md) | Deutsch | [Español](demo-guide.es.md)

## Executive Summary

Diese Demo zeigt eine Pipeline, die kreative Werbe-Assets automatisch katalogisiert und die Markenkonformität prüft. Visuelle Analyse mit Rekognition und Prüfung der Einhaltung von Markenrichtlinien mit Bedrock automatisieren die Qualitätssicherung in der Werbeproduktion.

**Kernbotschaft der Demo**: KI analysiert kreative Assets automatisch, prüft die Einhaltung der Markenrichtlinien und erzeugt den Asset-Katalog automatisch.

**Geschätzte Dauer**: 3–5 Minuten

---

## Target Audience & Persona

| Punkt | Details |
|------|------|
| **Position** | Creative-Operations-Manager / Markenverantwortliche |
| **Tägliche Arbeit** | Asset-Verwaltung, Prüfung der Markenrichtlinien, Compliance-Review |
| **Herausforderung** | Die Markenkonformität vieler kreativer Assets effizient prüfen und problematische Inhalte früh finden |
| **Erwartetes Ergebnis** | Weniger Aufwand für den Asset-Katalog und frühzeitige Erkennung von Compliance-Verstößen |

### Persona: Herr/Frau Sato (Creative-Operations-Manager)

- Verwaltet täglich Hunderte kreativer Assets (Banner, Videos, Bilder für soziale Medien)
- „Ich möchte Assets, die gegen die Markenrichtlinien verstoßen, vorab automatisch erkennen und den Review-Aufwand senken“
- Möchte das Hinzufügen von Metadaten zu Assets und die Katalogisierung automatisieren, um die Auffindbarkeit zu verbessern

---

## Demo Scenario: Katalogisierung kreativer Assets und Compliance-Prüfungen

### Gesamtablauf des Workflows

```
Kreative Assets  →  automatische Erkennung  →  visuelle Analyse / Markenprüfung  →  Asset-Katalog
 (FSx for ONTAP)              S3 AP        Rekognition / Textract / Bedrock     S3 + SNS-Warnung
```

---

## Schritt-für-Schritt-Bereitstellung und -Prüfung

### Step 1: Voraussetzungen prüfen

```bash
# AWS-CLI-Version prüfen
aws --version   # v2.x erforderlich

# SAM-CLI-Version prüfen
sam --version   # 1.x oder höher

# Python-Version prüfen
python3 --version  # 3.9 oder höher

# AWS-Anmeldedaten prüfen
aws sts get-caller-identity
```

### Step 2: Repository klonen und Verzeichnis wechseln

```bash
git clone https://github.com/Yoshiki0705/FSx-for-ONTAP-S3AccessPoints-Serverless-Patterns.git fsxn-s3ap-serverless-patterns
cd fsxn-s3ap-serverless-patterns/solutions/industry/adtech-creative-management
```

### Step 3: Beispieldaten für den Test ablegen

Beispieldaten mit der folgenden Struktur auf dem FSx-for-ONTAP-Volume ablegen:

```
/creative-assets/
  campaigns/
    summer-2026/
      banner-001.jpeg       # Web-Bannerwerbung
      banner-002.png        # Bild für soziale Medien
      video-001.mp4         # Videowerbung (15 Sekunden)
  brand/
    logo-usage-001.png      # Beispiel zur Logoverwendung
    product-shot-001.tiff   # Produktfoto
```

**JSON der Markenrichtlinien (im Output-Bucket ablegen)**:
```json
{
  "brand_name": "SampleBrand",
  "required_terms": ["SampleBrand", "offiziell"],
  "prohibited_terms": ["günstigster Preis", "No.1", "branchenweit erstmalig"],
  "required_disclaimers": ["*Persönliche Meinung", "*Ergebnisse können individuell variieren"],
  "prohibited_moderation_categories": ["Explicit Nudity", "Violence", "Drugs"],
  "dimension_constraints": {
    "min_width": 300,
    "min_height": 250,
    "max_file_size_mb": 5000
  }
}
```


**Beispiel für NFS-Mount und Dateiablage:**

```bash
# NFS-Mount von FSx for ONTAP
sudo mount -t nfs <FSx-ONTAP-DATA-LIF-IP>:/vol1 /mnt/fsxn

# Beispieldaten ablegen
cp -r sample-data/* /mnt/fsxn/<prefix>/
```

### Step 4: SAM-Build und Bereitstellung

```bash
# SAM-Build
# Voraussetzung: AWS SAM CLI ist erforderlich. sam build packt den Code und den gemeinsamen Layer automatisch.
sam build

# Bereitstellen (samconfig.toml.example kopieren und bearbeiten)
cp samconfig.toml.example samconfig.toml
# parameter_overrides in samconfig.toml bearbeiten

# Oder direkt bereitstellen
sam deploy \
  --stack-name fsxn-adtech-demo \
  --parameter-overrides \
    S3AccessPointAlias=<your-s3ap-alias> \
    S3AccessPointName=<your-s3ap-name> \
    VpcId=<your-vpc-id> \
    PrivateSubnetIds=<subnet-1>,<subnet-2> \
    NotificationEmail=<your-email@example.com> \
    BrandGuidelinesS3Key=brand-guidelines.json \
    ModerationConfidenceThreshold=80 \
    MaxTagsPerAsset=50 \
  --capabilities CAPABILITY_IAM CAPABILITY_AUTO_EXPAND \
  --region ap-northeast-1
```

### Step 5: Bereitstellung prüfen

```bash
# Stack-Status prüfen
aws cloudformation describe-stacks \
  --stack-name fsxn-adtech-demo \
  --query "Stacks[0].StackStatus" \
  --region ap-northeast-1

# Lambda-Funktionen auflisten
aws lambda list-functions \
  --query "Functions[?contains(FunctionName, 'adtech')].FunctionName" \
  --region ap-northeast-1
```

### Step 6: Workflow manuell ausführen

```bash
# ARN von Step Functions abrufen
STATE_MACHINE_ARN=$(aws cloudformation describe-stacks \
  --stack-name fsxn-adtech-demo \
  --query "Stacks[0].Outputs[?OutputKey=='WorkflowStateMachineArn'].OutputValue" \
  --output text \
  --region ap-northeast-1)

# Workflow manuell ausführen
EXECUTION_ARN=$(aws stepfunctions start-execution \
  --state-machine-arn $STATE_MACHINE_ARN \
  --region ap-northeast-1 \
  --query "executionArn" \
  --output text)

echo "Execution ARN: $EXECUTION_ARN"
```

### Step 7: Ausführungsstatus überwachen

```bash
# Ausführungsstatus prüfen
aws stepfunctions describe-execution \
  --execution-arn $EXECUTION_ARN \
  --query "status" \
  --region ap-northeast-1

# Ausführungsverlauf je Schritt prüfen
aws stepfunctions get-execution-history \
  --execution-arn $EXECUTION_ARN \
  --region ap-northeast-1 \
  --output table
```

### Step 8: Ausgabe prüfen

```bash
# Namen des Ausgabe-Buckets abrufen
OUTPUT_BUCKET=$(aws cloudformation describe-stacks \
  --stack-name fsxn-adtech-demo \
  --query "Stacks[0].Outputs[?OutputKey=='OutputBucketName'].OutputValue" \
  --output text \
  --region ap-northeast-1)

# Bericht anhand der Ausführungs-ID prüfen
EXECUTION_ID=$(echo $EXECUTION_ARN | rev | cut -d':' -f1 | rev)
aws s3 ls s3://${OUTPUT_BUCKET}/reports/${EXECUTION_ID}/ --region ap-northeast-1

# Asset-Katalog (JSON) prüfen
aws s3 cp \
  s3://${OUTPUT_BUCKET}/reports/${EXECUTION_ID}/asset-catalog.json \
  - --region ap-northeast-1 | python3 -m json.tool

# Markierte Assets (Moderationsverstöße) prüfen
aws s3 cp \
  s3://${OUTPUT_BUCKET}/reports/${EXECUTION_ID}/flagged-assets.json \
  - --region ap-northeast-1 | python3 -m json.tool
```

### Step 9: CloudWatch-Metriken prüfen

```bash
# Metriken zur Verarbeitungsstatistik prüfen
aws cloudwatch get-metric-statistics \
  --namespace FSxN-S3AP-Patterns \ # allow:naming
  --metric-name SuccessCount \
  --dimensions Name=UseCase,Value=adtech-creative-management \
  --start-time $(date -v-1H +%Y-%m-%dT%H:%M:%S) \
  --end-time $(date +%Y-%m-%dT%H:%M:%S) \
  --period 3600 \
  --statistics Sum \
  --region ap-northeast-1
```

---

## Prüfcheckliste

| Prüfpunkt | Prüfmethode | Erwartetes Ergebnis |
|------------|---------|--------------|
| Erkennung von Mediendateien | Step-Functions-Ausführungslog | Der Discovery-Schritt liefert die Anzahl der Asset-Dateien |
| Label-Extraktion | `asset-catalog.json` prüfen | Jedes Asset trägt bis zu 50 Tags |
| Moderationsprüfung | `flagged-assets.json` prüfen | Problematische Inhalte sind mit Markierung aufgelistet |
| Textextraktion | Asset-Katalog prüfen | Text-Overlays sind extrahiert |
| Prüfung der Markenkonformität | compliance_status im Katalog prüfen | compliant / non-compliant werden korrekt beurteilt |
| SNS-Warnung | Eingang der E-Mail prüfen | Eine Benachrichtigungs-E-Mail kommt nur bei Moderationsverstößen |

---

## Fehlerbehebung

| Symptom | Ursache | Lösung |
|------|------|--------|
| Timeout der Discovery-Lambda | Zugriff aus dem VPC auf den S3 AP schlägt fehl | NetworkOrigin-Einstellung prüfen. Bei einem Internet-Origin-AP außerhalb des VPC ausführen oder über ein NAT Gateway gehen |
| Fehler beim Rekognition-Aufruf | Region nicht unterstützt oder Modellzugriff nicht erlaubt | Prüfen, ob Rekognition in der Region verfügbar ist |
| Fehler beim Textract-Aufruf | Regionsübergreifende Einstellungen unvollständig | Die Einstellung us-east-1 in shared/cross_region_client.py prüfen |
| Bedrock-Aufruf schlägt fehl | Modellzugriff nicht erlaubt | Modellzugriff in der Bedrock-Konsole aktivieren |
| `AccessDenied` beim S3 AP | Falsches ARN-Format in der IAM-Richtlinie | Prüfen, ob das Format `arn:aws:s3:{region}:{account}:accesspoint/{name}` verwendet wird |
| Markenrichtlinien nicht gefunden | Falscher S3-Schlüssel | Parameter `BrandGuidelinesS3Key` und Dateipfad im Output-Bucket prüfen |

> Bei Problemen mit Bereitstellung oder Ausführung siehe den gemeinsamen [Bereitstellungsleitfaden](../../../../docs/en/deployment-guide.md#troubleshooting).
> Er enthält neben den häufigen Bereitstellungsfehlern auch das Symptom „Ausführung erfolgreich, Ergebnis aber leer“, nach Symptomen geordnet.

---

## Storyboard (5 Abschnitte / 3–5 Minuten)

### Section 1: Problem Statement（0:00–0:45）

**Kurzfassung des Sprechertexts**:
> Jeden Tag entstehen Hunderte kreativer Assets. Die manuelle Prüfung der Markenrichtlinien ist aufwendig, und problematische Inhalte können übersehen werden.

**Key Visual**: Liste der kreativen Assets, PDF der Markenrichtlinien

### Section 2: Data Discovery（0:45–1:30）

**Kurzfassung des Sprechertexts**:
> EventBridge Scheduler startet den Workflow täglich um 00:00 UTC. Die Discovery-Lambda erkennt kreative Assets automatisch über den S3 AP und filtert Mediendateien bis 5 GB.

**Key Visual**: Step-Functions-Graph, Ausführungslog des Discovery-Schritts

### Section 3: Visual Analysis（1:30–2:30）

**Kurzfassung des Sprechertexts**:
> Der Visual Analyzer analysiert jedes Asset mit Rekognition: Label-Extraktion (bis zu 50 Tags), Texterkennung und Moderationsprüfungen. Problematische Inhalte werden automatisch markiert.

**Key Visual**: Rekognition-Label-Ergebnisse, Ergebnisse der Moderationserkennung

### Section 4: Brand Compliance（2:30–3:45）

**Kurzfassung des Sprechertexts**:
> Textract extrahiert die Text-Overlays. Bedrock gleicht sie mit den Terminologie-Richtlinien der Marke ab und beurteilt konform oder nicht konform, einschließlich des Vorhandenseins verbotener Begriffe oder erforderlicher Haftungsausschlüsse.

**Key Visual**: Ergebnisse der Textextraktion, Ergebnisse der Markenkonformitätsprüfung (compliant / non-compliant)

### Section 5: Asset Catalog（3:45–5:00）

**Kurzfassung des Sprechertexts**:
> Die Report-Lambda erzeugt den Asset-Katalog automatisch als JSON + CSV. Assets mit Moderationsverstößen werden mit "requires-review" markiert und lösen eine SNS-Warnung aus. Prüfer müssen nur die problematischen Assets kontrollieren.

**Key Visual**: JSON des Asset-Katalogs, CSV-Datei, SNS-Benachrichtigungs-E-Mail

---

## Aufräumen

```bash
# Daten im Ausgabe-Bucket löschen
aws s3 rm s3://${OUTPUT_BUCKET} --recursive --region ap-northeast-1

# Stack löschen
aws cloudformation delete-stack \
  --stack-name fsxn-adtech-demo \
  --region ap-northeast-1

# Auf den Abschluss der Löschung warten
aws cloudformation wait stack-delete-complete \
  --stack-name fsxn-adtech-demo \
  --region ap-northeast-1

echo "Aufräumen abgeschlossen"
```

---

## Technical Notes

| Komponente | Aufgabe |
|--------------|------|
| Step Functions | Workflow-Orchestrierung (paralleler Map State) |
| Lambda (Discovery) | Erkennung von Mediendateien im S3 AP |
| Lambda (Visual Analyzer) | Rekognition-Labels + Moderation + Texterkennung |
| Lambda (Text Compliance) | Textract-Textextraktion + Bedrock-Markenprüfung |
| Lambda (Report) | Erzeugung des Asset-Katalogs + SNS-Warnung |

### Fallback

| Szenario | Reaktion |
|---------|------|
| Rekognition-Aufruf schlägt fehl | Fehler nach 3 Wiederholungen mit Exponential Backoff aufzeichnen |
| Textract-Extraktion schlägt fehl | Fehler nach 3 Wiederholungen mit Exponential Backoff aufzeichnen |
| Bedrock-Inferenz schlägt fehl | Nach 3 Wiederholungen mit Exponential Backoff per SNS benachrichtigen |
| Beschädigte Datei oder nicht unterstütztes Format | Fehler aufzeichnen und die übrigen Dateien weiterverarbeiten |

---

*Dieses Dokument ist ein Produktionsleitfaden für Demovideos zu technischen Präsentationen.*
## Geprüfte UI/UX-Screenshots

### Prüfstatus

- ⏳ **E2E-Prüfung**: noch nicht durchgeführt (Bereitstellung und Ausführung geplant)
- 📸 **UI/UX-Aufnahmen**: noch nicht durchgeführt (nach der Prüfung geplant)

### Empfohlene Aufnahmeliste

Die folgenden Bildschirme sollen bei der Prüfung aufgenommen werden:

- Bildschirm mit erfolgreicher Ausführung des Step-Functions-Workflows
- Verzeichnisstruktur des S3-Ausgabe-Buckets
- JSON-Vorschau des KI/ML-Verarbeitungsergebnisses
- SNS-Benachrichtigungs-E-Mail
- CloudWatch-Metrik-Dashboard

---


![Step Functions Graph View (SUCCEEDED)](../../../../docs/screenshots/masked/uc19-demo/step-functions-graph-view.png)

## Aufnahmeleitfaden

### Vorbereitung

```bash
# Lambda-Paket erstellen
cd solutions/industry/adtech-creative-management
# Voraussetzung: AWS SAM CLI ist erforderlich. sam build packt den Code und den gemeinsamen Layer automatisch.
sam build

# Bereitstellen
sam deploy --guided
```

### Aufnahmeablauf

1. **Beispieldaten ablegen**: Testdateien über den S3 AP hochladen
2. **Workflow ausführen**: Step Functions manuell ausführen
3. **Bildschirme aufnehmen**:
   - Ausführungsgraph von Step Functions (Status SUCCEEDED)
   - Gesamtansicht des S3-Ausgabe-Buckets
   - Vorschau des JSON-Ergebnisses der KI-Verarbeitung
   - SNS-Benachrichtigungs-E-Mail (Empfang bestätigen)
4. **Maskierung**: automatisch mit `python3 scripts/mask_uc_demos.py <stack-name>` maskieren

### Zu maskierende Elemente

- AWS-Konto-ID (12 Stellen)
- Ressourcen-IDs (vpc-xxx, subnet-xxx usw.)
- IP-Adressen
- E-Mail-Adressen
- Im Browser angezeigter Benutzername

> Details siehe [`docs/screenshots/MASK_GUIDE.md`](../../../../docs/screenshots/MASK_GUIDE.md).

