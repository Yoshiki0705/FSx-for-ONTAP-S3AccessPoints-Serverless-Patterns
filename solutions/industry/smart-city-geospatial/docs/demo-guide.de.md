# Smart City — Analyse-Pipeline für Geodaten Demo Guide

🌐 **Language / 言語**: [日本語](demo-guide.md) | [English](demo-guide.en.md) | [한국어](demo-guide.ko.md) | [简体中文](demo-guide.zh-CN.md) | [繁體中文](demo-guide.zh-TW.md) | [Français](demo-guide.fr.md) | Deutsch | [Español](demo-guide.es.md)

## Executive Summary

Die Nutzung von GIS-Daten nimmt in Stadtplanung, Katastrophenschutz und Infrastrukturerhaltung der Kommunen zu, doch die Analyse, die sich auf Fachsoftware wie ArcGIS / QGIS stützt, ließ sich kaum automatisieren. Diese Demo automatisiert mit FSx for ONTAP S3 AP + serverlos die CRS-Normalisierung, die Landnutzungsklassifizierung, die Bewertung von Katastrophenrisiken und die Erzeugung von Stadtplanungsberichten mit Bedrock. Analysten können die GIS-Daten auf dem Dateiserver unverändert weiterverwenden und erhalten dennoch eine anspruchsvolle Geodatenanalyse mit KI.

## Target Audience & Persona

| Punkt | Details |
|------|------|
| **Anwendungsfall-ID** | UC17 |
| **Branche** | Smart City / Kommunen |
| **Haupt-Persona** | Stadtplaner einer Kommune / Smart-City-Stabsstelle |
| **Rolle** | Stadtplanung, Bewertung von Katastrophenrisiken, Planung der Infrastrukturerneuerung |
| **Herausforderung** | GIS-Analyse ist hoch spezialisiert, und die Erstellung von Stadtplanungsberichten dauert lange |
| **Erwartetes Ergebnis** | Automatische Risikobewertung mit KI und Berichterstellung mit Bedrock beschleunigen eine datengestützte Stadtplanung |
| **Technisches Niveau** | Grundlegende Bedienung von GIS-Werkzeugen (z. B. QGIS), Cloud auf Anfängerniveau |

## Demo Scenario

```mermaid
graph LR
    A[Luftbilder/GIS-Daten] --> B[FSx for ONTAP S3 AP]
    B --> C[Step-Functions-Workflow]
    C --> D[Preprocessing<br/>CRS-Normalisierung]
    D --> E[Land Use<br/>Landnutzungsklassifizierung]
    E --> F[Infrastructure<br/>Infrastrukturbewertung]
    F --> G[Risk Map<br/>Berechnung des Katastrophenrisikos]
    G --> H[Report Generation<br/>Bedrock]
    H --> I[S3-Ausgabe-Bucket]
    E --> J[DynamoDB<br/>landuse-history]
    G --> K[SNS-Benachrichtigung]
```

**Workflow-Überblick**:

1. Luftbilder (GeoTIFF) auf dem FSx-for-ONTAP-Volume ablegen (Zugriff über den S3 AP)
2. Gemischte Datenquellen durch Normalisierung des CRS (Koordinatenreferenzsystems) vereinheitlichen
3. Landnutzungsklassifizierung (Wohnen, Gewerbe, Ackerland, Wald usw.)
4. Bewertung des Infrastrukturzustands
5. Katastrophenrisiko-Scores für Überschwemmung, Erdbeben und Erdrutsch berechnen
6. Einen Stadtplanungsbericht (Markdown) automatisch mit Bedrock (Nova Lite) erzeugen
7. Die Landnutzungshistorie als Zeitreihe in DynamoDB speichern

## Schritt-für-Schritt-Bereitstellung und -Prüfung

### Step 1: Voraussetzungen prüfen

Stellen Sie sicher, dass die folgende Umgebung vorhanden ist:

- AWS-Konto, Region ap-northeast-1
- FSx for ONTAP + S3 Access Point bereits konfiguriert
- Das Bedrock-Modell Nova Lite v1:0 aktivieren (Modellzugriff in der Bedrock-Konsole aktivieren)
- AWS CLI v2 installiert
- Geeignete IAM-Berechtigungen (CloudFormation, Step Functions, S3, Lambda, Bedrock)

```bash
# AWS CLI prüfen
aws --version
aws sts get-caller-identity

# Bedrock-Modellzugriff prüfen
aws bedrock list-foundation-models \
  --query "modelSummaries[?modelId=='amazon.nova-lite-v1:0'].modelId" \
  --output text

# Konnektivität zum S3 Access Point prüfen
aws s3 ls s3://<your-ap-ext-s3alias>/ --max-items 5
```

### Step 2: Repository klonen und Verzeichnis wechseln

```bash
git clone https://github.com/Yoshiki0705/FSx-for-ONTAP-S3AccessPoints-Serverless-Patterns.git fsxn-s3ap-serverless-patterns
cd fsxn-s3ap-serverless-patterns/solutions/industry/smart-city-geospatial
```

### Step 3: Beispieldaten für den Test ablegen

```bash
# Beispiel-Luftbild hochladen (ein Ausschnitt der Stadt Sendai)
aws s3 cp sendai_district.tif \
  s3://<s3-ap-arn>/gis/2026/05/sendai.tif
```

### Step 4: SAM-Build und Bereitstellung

```bash
# Voraussetzung: AWS SAM CLI ist erforderlich. sam build packt den Code und den gemeinsamen Layer automatisch.
sam build

sam deploy \
  --stack-name fsxn-uc17-demo \
  --parameter-overrides \
    S3AccessPointAlias=<your-ap-ext-s3alias> \
    VpcId=<vpc-id> \
    PrivateSubnetIds=<subnet-ids> \
    NotificationEmail=ops@example.com \
    BedrockModelId=amazon.nova-lite-v1:0 \
  --capabilities CAPABILITY_NAMED_IAM \
  --resolve-s3
```

Die Bereitstellung dauert etwa 5 Minuten. Prüfen Sie in der CloudFormation-Konsole, dass der Stack-Status `CREATE_COMPLETE` erreicht.

### Step 5: Workflow manuell ausführen

```bash
# Step Functions ausführen
aws stepfunctions start-execution \
  --state-machine-arn <uc17-StateMachineArn> \
  --input '{}'
```

- Den Step-Functions-Graphen in der AWS-Konsole prüfen (Preprocessing → LandUse → Infrastructure → RiskMap → ReportGeneration)
- Die Laufzeit bis SUCCEEDED prüfen (in der Regel 3-5 Minuten, einschließlich der Bedrock-Berichterstellung)

### Step 6: Ausgabe prüfen

```bash
# CRS-Normalisierungs-Metadaten
aws s3 ls s3://<output-bucket>/preprocessed/

# Ergebnis der Landnutzungsklassifizierung
aws s3 ls s3://<output-bucket>/landuse/

# Katastrophenrisikokarte
aws s3 ls s3://<output-bucket>/risk-maps/

# Von Bedrock erzeugter Bericht
aws s3 ls s3://<output-bucket>/reports/
```

Ausgabestruktur:
- `preprocessed/gis/2026/05/sendai.tif.metadata.json` (CRS-Informationen)
- `landuse/gis/2026/05/sendai.tif.json` (Landnutzungsverteilung)
- `risk-maps/gis/2026/05/sendai.tif.json` (Katastrophenrisiko-Scores)
- `reports/2026/05/10/gis/2026/05/sendai.tif.md` (von Bedrock erzeugter Bericht)

Zusätzliche Prüfungen:
- Zeitliche Veränderung in der DynamoDB-Tabelle `landuse-history` prüfen
- Das Markdown des von Bedrock erzeugten Berichts anzeigen
- Risiko-Scores für Überschwemmung, Erdbeben und Erdrutsch visualisieren (CRITICAL/HIGH/MEDIUM/LOW)

## Prüfcheckliste

| # | Prüfpunkt | Erwartetes Ergebnis | Prüfmethode |
|---|----------|----------|----------|
| 1 | Erstellung des CloudFormation-Stacks | `CREATE_COMPLETE` | AWS-Konsole |
| 2 | Ausführung von Step Functions | `SUCCEEDED` | Ausführungsverlauf |
| 3 | CRS-Normalisierung | metadata.json unter `preprocessed/` | S3-Bucket |
| 4 | Landnutzungsklassifizierung | JSON unter `landuse/` | S3-Bucket |
| 5 | Erzeugung der Risikokarte | JSON (mit Scores) unter `risk-maps/` | S3-Bucket |
| 6 | Bedrock-Bericht | .md-Datei unter `reports/` | S3-Bucket |
| 7 | Landnutzungshistorie | Ein Datensatz wird in DynamoDB hinzugefügt | DynamoDB-Konsole |
| 8 | Risikowarnung | SNS-E-Mail empfangen (bei CRITICAL/HIGH) | E-Mail prüfen |

## Häufig gestellte Fragen

**F. Wird die CRS-Umrechnung tatsächlich ausgeführt?**
A. Nur wenn der rasterio-/pyproj-Layer bereitgestellt ist. Der Fallback erfolgt über die Prüfung `PYPROJ_AVAILABLE`.

**F. Nach welchen Kriterien wird ein Bedrock-Modell gewählt?**
A. Nova Lite bietet ein gutes Verhältnis von Kosten und Genauigkeit. Für längere Texte wird Claude Sonnet empfohlen.
A. Nova Lite ist bei der Erzeugung japanischer Berichte kosteneffizient. Claude 3 Haiku ist die Alternative, wenn die Genauigkeit Vorrang hat.

**F. Wie wirkt es mit Amazon Location Service zusammen?**
A. Künftig ist die Integration mit Geofence / Tracker von Location Service geplant, um Standortinformationen in Echtzeit zu analysieren.

**F. Können Punktwolkendaten (LAS) verarbeitet werden?**
A. Ja, wenn für den vollen Betrieb ein LAS-Layer bereitgestellt wird. Der aktuelle Prototyp unterstützt nur GeoTIFF.

**F. Wie lautet die Formel für den Risiko-Score?**
A. Ein zusammengesetzter Score aus Überschwemmung (Entfernung zu Flüssen, Höhe), Erdbeben (Entfernung zu aktiven Verwerfungen, Bodentyp) und Erdrutsch (Hangneigung, Niederschlag).

## Fehlerbehebung

| Symptom | Ursache | Lösung |
|------|------|--------|
| Bedrock meldet `AccessDeniedException` | Der Modellzugriff ist nicht aktiviert | Den Modellzugriff für `amazon.nova-lite-v1:0` in der Bedrock-Konsole aktivieren |
| Die CRS-Normalisierung wird übersprungen | Der rasterio-/pyproj-Lambda-Layer ist nicht bereitgestellt | Läuft im Fallback-Modus mit `PYPROJ_AVAILABLE=false` (das CRS bleibt unverändert) |
| `AccessDenied` vom S3 AP | Falsches ARN-Format in der IAM-Richtlinie | Das Format `arn:aws:s3:{region}:{account}:accesspoint/{name}/object/*` verwenden |
| Der Bedrock-Bericht ist leer | Zu wenige Eingabe-Token | Prüfen, ob die Ausgaben von landuse / risk-maps korrekt erzeugt wurden |
| Kein Historiendatensatz in DynamoDB | Die LandUse-Lambda ist fehlerhaft | Das Ausführungsprotokoll der Lambda in CloudWatch Logs prüfen |
| Step Functions läuft in ein Timeout | Bedrock antwortet langsam | Das Lambda-Timeout auf 300 Sekunden oder mehr setzen |
| `ROLLBACK_COMPLETE` bei der Bereitstellung | Falsche Bedrock-Modell-ID | `BedrockModelId=amazon.nova-lite-v1:0` exakt angeben |

> Bei Problemen mit Bereitstellung oder Ausführung siehe den gemeinsamen [Bereitstellungsleitfaden](../../../../docs/en/deployment-guide.md#troubleshooting).
> Er enthält neben den häufigen Bereitstellungsfehlern auch das Symptom „Ausführung erfolgreich, Ergebnis aber leer“, nach Symptomen geordnet.

---

## Ausgabeziel: mit OutputDestination wählbar (Pattern B)

UC17 smart-city-geospatial unterstützt seit dem Update vom 2026-05-11 den Parameter `OutputDestination`
(siehe `docs/output-destination-patterns.md`).

**Zielworkloads**: CRS-Normalisierungs-Metadaten / Landnutzungsklassifizierung / Infrastrukturbewertung / Risikokarte / von Bedrock erzeugter Bericht

**Zwei Modi**:

### STANDARD_S3 (Standard, wie bisher)
Erstellt einen neuen S3-Bucket (`${AWS::StackName}-output-${AWS::AccountId}`)
und schreibt die KI-Ergebnisse dorthin. Nur das Manifest der Discovery-Lambda wird in den S3 Access Point geschrieben
(wie bisher).

```bash
sam deploy \
  --stack-name fsxn-smart-city-demo \
  --parameter-overrides \
    OutputDestination=STANDARD_S3 \
    ... (weitere Pflichtparameter)
```

### FSXN_S3AP (Muster „no data movement“)
Schreibt die CRS-Normalisierungs-Metadaten, die Landnutzungsklassifizierung, die Infrastrukturbewertung, die Risikokarte und den von Bedrock erzeugten
Stadtplanungsbericht (Markdown) über den FSx-for-ONTAP-S3-Access-Point auf dasselbe
**FSx-for-ONTAP-Volume** wie die ursprünglichen GIS-Daten zurück.
Stadtplaner können die KI-Ergebnisse direkt in ihrer bestehenden SMB/NFS-Verzeichnisstruktur einsehen.
Es wird kein Standard-S3-Bucket erstellt.

```bash
sam deploy \
  --stack-name fsxn-smart-city-demo \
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
- Der Bedrock-Bericht wird als Markdown (`text/markdown; charset=utf-8`) geschrieben und lässt sich daher direkt im Texteditor eines SMB/NFS-
  Clients lesen
- Zu den Einschränkungen aus der AWS-Spezifikation siehe
  [das Projekt-README](../README.de.md)
  und [`docs/output-destination-patterns.md`](../../../../docs/output-destination-patterns.md)

---

## Aufräumen

Löschen Sie die Ressourcen nach der Demo mit den folgenden Schritten:

```bash
# CloudFormation-Stack löschen
aws cloudformation delete-stack \
  --stack-name fsxn-uc17-demo \
  --region ap-northeast-1

# Auf den Abschluss der Löschung warten
aws cloudformation wait stack-delete-complete \
  --stack-name fsxn-uc17-demo \
  --region ap-northeast-1

# S3-Ausgabe-Bucket manuell löschen (wenn der Bucket nicht leer ist)
aws s3 rb s3://fsxn-uc17-demo-output-<account-id> --force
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

![Step Functions Graph view（SUCCEEDED）](../../../../docs/screenshots/masked/uc17-demo/step-functions-graph-succeeded.png)

![S3-Ausgabe-Bucket](../../../../docs/screenshots/masked/uc17-demo/s3-output-bucket.png)

![DynamoDB-Tabelle landuse_history](../../../../docs/screenshots/masked/uc17-demo/dynamodb-landuse-history-table.png)

### Ziel-Bildschirme für die erneute Prüfung (empfohlene Aufnahmeliste)

- S3-Ausgabe-Bucket (tiles/, land-use/, change-detection/, risk-maps/, reports/)
- Von Bedrock erzeugter Stadtplanungsbericht (Markdown-Vorschau)
- DynamoDB-Tabelle landuse_history (Historie der Landnutzungsklassifizierung)
- JSON-Vorschau der Risikokarte (Klassifizierung CRITICAL/HIGH/MEDIUM/LOW)
- KI-Ergebnisse auf dem FSx-for-ONTAP-Volume (im Modus FSXN_S3AP — Markdown-Bericht, über SMB/NFS lesbar)

### Aufnahmeleitfaden

1. **Vorbereitung**:
   - Voraussetzungen mit `bash scripts/verify_phase7_prerequisites.sh` prüfen (ob das gemeinsame VPC/der S3 AP vorhanden sind)
   - Lambda mit `UC=smart-city-geospatial bash scripts/package_generic_uc.sh` paketieren
   - Mit `bash scripts/deploy_generic_ucs.sh UC17` bereitstellen

2. **Beispieldaten ablegen**:
   - Ein Beispiel-GeoTIFF über den S3-AP-Alias unter dem Präfix `gis/` hochladen
   - Step Functions `fsxn-smart-city-geospatial-demo-workflow` starten (Eingabe `{}`)

3. **Aufnahme** (CloudShell und Terminal schließen, den Benutzernamen oben rechts im Browser schwärzen):
   - Gesamtansicht des S3-Ausgabe-Buckets `fsxn-smart-city-geospatial-demo-output-<account>`
   - Browser-Vorschau des Markdown des Bedrock-Berichts
   - Elementliste der DynamoDB-Tabelle landuse_history
   - Struktur des Risikokarten-JSON prüfen

4. **Maskierung**:
   - Automatisch mit `python3 scripts/mask_uc_demos.py smart-city-geospatial-demo` maskieren
   - Bei Bedarf zusätzlich nach `docs/screenshots/MASK_GUIDE.md` maskieren

5. **Aufräumen**:
   - Mit `bash scripts/cleanup_generic_ucs.sh UC17` löschen
   - Die Freigabe der VPC-Lambda-ENIs dauert 15-30 Minuten (AWS-Spezifikation)
