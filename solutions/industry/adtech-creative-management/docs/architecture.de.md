# UC19: Werbung und Marketing / Verwaltung kreativer Assets — Katalogisierung von Assets und Prüfung der Markenkonformität

🌐 **Language / 言語**: [日本語](architecture.md) | [English](architecture.en.md) | [한국어](architecture.ko.md) | [简体中文](architecture.zh-CN.md) | [繁體中文](architecture.zh-TW.md) | [Français](architecture.fr.md) | Deutsch | [Español](architecture.es.md)

## End-to-End Architecture (Input → Output)

---

## Architecture Diagram

```mermaid
flowchart TB
    subgraph INPUT["📥 Input — FSx for ONTAP"]
        DATA["Kreative Assets<br/>.jpeg/.png/.tiff (Bilder)<br/>.mp4/.mov (Videos)<br/>.psd (Designdateien)"]
    end

    subgraph S3AP["🔗 S3 Access Point"]
        ALIAS["S3 AP Alias<br/>ListObjectsV2 / GetObject"]
    end

    subgraph TRIGGER["⏰ Trigger"]
        EB["EventBridge Scheduler<br/>cron(0 0 * * ? *) — täglich um 00:00 UTC"]
    end

    subgraph SFN["⚙️ Step Functions Workflow"]
        DISC["1⃣ Discovery-Lambda<br/>• Läuft im VPC<br/>• Erkennung von Mediendateien<br/>• Format- + Größenfilter (Obergrenze 5 GB)<br/>• Manifest-Erzeugung"]
        VA["2⃣ Visual-Analyzer-Lambda<br/>• Assets über den S3 AP abrufen<br/>• Rekognition DetectLabels (80 % Konfidenzschwelle)<br/>• Rekognition DetectModerationLabels<br/>• Rekognition DetectText<br/>• Erzeugung von bis zu 50 Tags pro Asset"]
        TC["3⃣ Text-Compliance-Lambda<br/>• Textract-Textextraktion (us-east-1, regionsübergreifend)<br/>• Laden des JSON der Markenterminologie-Richtlinien<br/>• Bedrock InvokeModel — Prüfung der Markenkonformität<br/>• Ergebnis: compliant / non-compliant + Liste der übereinstimmenden Begriffe"]
        RL["4⃣ Report-Lambda<br/>• Erzeugung des Asset-Katalogs (JSON + CSV)<br/>• Markierung von Moderationsverstößen (requires-review)<br/>• Senden von CloudWatch EMF Metrics<br/>• SNS-Benachrichtigung"]
    end

    subgraph OUTPUT["📤 Output — S3 Bucket"]
        CATALOG["reports/{execution-id}/asset-catalog.json<br/>Asset-Katalog (ein Datensatz pro Asset)"]
        CSV["reports/{execution-id}/asset-catalog.csv<br/>Katalog im CSV-Format"]
        FLAGGED["reports/{execution-id}/flagged-assets.json<br/>Liste der Assets mit Moderationsverstößen"]
        ERROUT["errors/{execution-id}/{filename}.json<br/>Protokoll der Verarbeitungsfehler"]
    end

    subgraph NOTIFY["📧 Notification"]
        SNS["Amazon SNS<br/>Email<br/>(Warnung bei erkannten Moderationsverstößen)"]
    end

    DATA --> ALIAS
    ALIAS --> DISC
    EB --> SFN
    DISC --> VA
    DISC --> TC
    VA --> RL
    TC --> RL
    VA --> CATALOG
    TC --> CATALOG
    RL --> CSV
    RL --> FLAGGED
    RL --> ERROUT
    RL --> SNS
```

---

## Data Flow Detail

### Input
| Punkt | Beschreibung |
|------|------|
| **Quelle** | FSx-for-ONTAP-Volume |
| **Dateitypen** | .jpeg / .png / .tiff (Bilder), .mp4 / .mov (Videos), .psd (Designdateien) |
| **Zugriffsmethode** | S3 Access Point (ListObjectsV2 + GetObject) |
| **Filterstrategie** | Medienformatfilter + Größenobergrenze von 5 GB |

### Processing
| Schritt | Dienst | Verarbeitung |
|---------|---------|---------|
| Discovery | Lambda (VPC) | Erkennung von Mediendateien, Format- und Größenfilter, Manifest-Erzeugung |
| Visual Analyzer | Lambda + Rekognition | DetectLabels (80 % Schwelle), DetectModerationLabels, DetectText, Tag-Erzeugung (bis zu 50) |
| Text Compliance | Lambda + Textract + Bedrock | Extraktion von Text-Overlays, Abgleich mit den Markenterminologie-Richtlinien, Urteil konform / nicht konform |
| Report | Lambda | Erzeugung des Asset-Katalogs (JSON + CSV), Markierung von Moderationsverstößen, SNS-Benachrichtigung |

### Output
| Artefakt | Format | Beschreibung |
|--------------|---------|------|
| Asset-Katalog (JSON) | `reports/{execution-id}/asset-catalog.json` | Labels, Compliance-Status und Tags aller verarbeiteten Assets |
| Asset-Katalog (CSV) | `reports/{execution-id}/asset-catalog.csv` | Katalog im CSV-Format (für die Anbindung von BI-Werkzeugen) |
| Markierte Assets | `reports/{execution-id}/flagged-assets.json` | Liste der Assets mit Moderationsverstößen (violation_category, confidence, path) |
| Verarbeitungsfehler | `errors/{execution-id}/{filename}.json` | Dateipfad, Fehlertyp, Zeitstempel |
| SNS-Benachrichtigung | Email | Warnung bei erkannten Moderationsverstößen |

---

## Key Design Decisions

1. **Parallele Verarbeitung von Visual Analyzer und Text Compliance** — Bildanalyse und Text-Compliance-Prüfung sind unabhängig. Sie werden mit einem Map State von Step Functions parallelisiert, um die Verarbeitungszeit zu verkürzen
2. **Hybride Analyse mit Rekognition + Bedrock** — Rekognition übernimmt die quantitativen Label- und Moderationsurteile, Bedrock das kontextbezogene Urteil zur Einhaltung der Markenrichtlinien
3. **Cross-Region-Textract** — einige Textract-Funktionen sind nur in us-east-1 verfügbar, daher macht shared/cross_region_client.py den regionsübergreifenden Aufruf transparent
4. **Moderationsschwelle von 80 %** — ein Gleichgewichtspunkt, der Falsch-Positive verringert und zugleich das Risiko minimiert, problematische Inhalte zu übersehen
5. **Ausgabe in den zwei Formaten JSON + CSV** — JSON für die API-Anbindung, CSV für die Prüfung in BI-Werkzeugen / Excel
6. **Dateigrößenobergrenze von 5 GB** — eine praktische Obergrenze, die die PutObject-Grenze des S3 AP und den Lambda-Speicher berücksichtigt
7. **Polling-basiert** — ein S3 AP bietet keine Ereignisbenachrichtigungen, daher läuft die Verarbeitung täglich über EventBridge Scheduler

---

## AWS Services Used

| Dienst | Rolle |
|---------|------|
| FSx for ONTAP | Speicher für kreative Assets |
| S3 Access Points | Serverloser Zugriff auf ONTAP-Volumes |
| EventBridge Scheduler | Täglicher Auslöser (00:00 UTC) |
| Step Functions | Workflow-Orchestrierung (paralleler Map State) |
| Lambda | Compute (Discovery, Visual Analyzer, Text Compliance, Report) |
| Amazon Rekognition | Visuelle Analyse (Labels, Moderation, Texterkennung) |
| Amazon Textract | Extraktion von Text-Overlays (us-east-1, regionsübergreifend) |
| Amazon Bedrock | Inferenz für die Prüfung der Markenrichtlinien (Claude / Nova) |
| SNS | Warnbenachrichtigung bei Moderationsverstößen |
| Secrets Manager | Verwaltung der Zugangsdaten für die ONTAP-REST-API |
| CloudWatch + X-Ray | Observability (EMF Metrics, Tracing) |
