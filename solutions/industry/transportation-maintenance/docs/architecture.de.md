# UC22: Verkehr und Bahn — Analyse von Inspektionsbildern von Anlagen / Verwaltung von Wartungsberichten — Architektur

🌐 **Language / 言語**: [日本語](architecture.md) | [English](architecture.en.md) | [한국어](architecture.ko.md) | [简体中文](architecture.zh-CN.md) | [繁體中文](architecture.zh-TW.md) | [Français](architecture.fr.md) | Deutsch | [Español](architecture.es.md)

## Architecture Diagram

```mermaid
flowchart TB
    subgraph INPUT["📥 Input — FSx for ONTAP"]
        DATA["Bahninfrastrukturdaten<br/>JPEG/PNG/TIFF (Inspektionsbilder: Gleis, Brücken, Signaltechnik)<br/>PDF/Excel (Wartungsberichte)<br/>Geordnet nach Inspektionsstrecke und Datum"]
    end

    subgraph S3AP["🔗 S3 Access Point"]
        ALIAS["S3 AP Alias<br/>ListObjectsV2 / GetObject"]
    end

    subgraph SFN["⚙️ Step Functions Workflow"]
        DISC["1⃣ Discovery-Lambda<br/>• Läuft im VPC<br/>• Erkennung von Inspektionsbildern (nach Strecke und Datum)<br/>• Erkennung von Wartungsberichten (PDF/Excel)<br/>• Manifest-Erzeugung (Schlüssel, Größe, letzte Änderung)"]
        DD["2⃣ Deterioration-Detector-Lambda<br/>• Rekognition DetectLabels<br/>  - Standardschwellenwert: 80 %<br/>  - ⚠ Sicherheitskritischer Schwellenwert: 60 %<br/>(Brücken, Signale, Schienenstöße)<br/>• Erkennung von Verschleißindikatoren (Risse, Rost, Verschiebung)<br/>• Schweregradklassifizierung mit Bedrock<br/>(critical/major/minor/observation)<br/>• < 90 % → human_review_required: true<br/>• < 1024×768 → requires-reinspection"]
        ME["3⃣ Maintenance-Extractor-Lambda<br/>• Textract AnalyzeDocument (Cross-Region us-east-1)<br/>• Extraktion der Reparaturhistorie<br/>(Installationsdatum, Datum der letzten Reparatur, Bauteilalter, Austauschplan)<br/>• Comprehend-Entitätsextraktion"]
        RL["4⃣ Report-Lambda<br/>• Analyse des 12-Monats-Verschleißtrends<br/>• Rangfolge der Wartungsprioritäten<br/>(nach Schweregradstufe × Bauteilalter)<br/>• CloudWatch EMF Metrics"]
    end

    subgraph OUTPUT["📤 Output"]
        TREND["reports/{date}/deterioration-trend.json<br/>12-Monats-Verschleißtrend"]
        PRIOR["reports/{date}/maintenance-priority.json<br/>Rangfolge der Wartungsprioritäten"]
        REVIEW["reports/{date}/human-review-queue.json<br/>Warteschlange für die menschliche Prüfung"]
        ERR["errors/{date}/"]
    end

    DATA --> ALIAS --> DISC
    DISC --> DD
    DISC --> ME
    DD --> RL
    ME --> RL
    RL --> TREND
    RL --> PRIOR
    RL --> REVIEW
    RL --> ERR
```

---

## Safety-Critical Design

### Architektur mit zwei Schwellenwerten

```mermaid
graph TD
    IMG[Inspektionsbild] --> CAT{Infrastrukturkategorie bestimmen}
    CAT -->|Standard| STD[Rekognition ≥ 80 %]
    CAT -->|Sicherheitskritisch<br/>Brücken/Signale/Schienenstöße| SAFE[Rekognition ≥ 60 %]
    STD --> CLASS[Schweregradklassifizierung mit Bedrock]
    SAFE --> CLASS
    CLASS --> CONF{Konfidenz < 90 %?}
    CONF -->|Yes| HR[human_review_required: true]
    CONF -->|No| AUTO[Automatische Aufzeichnung]
```

### Umgang mit Bildern niedriger Auflösung

- Auflösung < 1024×768 Pixel: Markierung `requires-reinspection`
- Aufgezeichnete Qualitätsmetriken: tatsächliche Auflösung, Dateigröße, für die Analyse erforderliche Mindestauflösung

---

## Key Design Decisions

1. **Zwei Schwellenwerte** — trennt die Erkennungsempfindlichkeit für sicherheitskritische Infrastruktur (60 %) und Standardinfrastruktur (80 %)
2. **Verpflichtende menschliche Prüfung** — jede Erkennung unter 90 % wird von einem Ingenieur geprüft. Minimiert das Risiko falsch negativer Ergebnisse
3. **12-Monats-Trendanalyse** — die Visualisierung von Verschleißmustern im Zeitverlauf unterstützt die vorbeugende Wartungsplanung
4. **Schweregrad × Bauteilalter** — zweiachsige Bewertung für die Prioritäten-Rangfolge
5. **Cross-Region-Textract** — us-east-1 wird für die genaue Analyse von Wartungsberichten verwendet
6. **Fehlerisolierung** — der Verarbeitungsfehler eines einzelnen Bildes stoppt nicht den gesamten Batch

---

## AWS Services Used

| Dienst | Rolle |
|---------|------|
| FSx for ONTAP | Speicher für Inspektionsbilder und Wartungsberichte |
| S3 Access Points | Serverloser Zugriff auf ONTAP-Volumes |
| Amazon Rekognition | Erkennung von Verschleißindikatoren (zwei Schwellenwerte) |
| Amazon Bedrock | Schweregradklassifizierung (4 Stufen) |
| Amazon Textract | Analyse von Wartungsberichten (Cross-Region us-east-1) |
| Amazon Comprehend | Entitätsextraktion |
| Step Functions | Workflow-Orchestrierung |
| EventBridge Scheduler | Täglicher Auslöser |
| SNS | Critical-Warnbenachrichtigung |
| CloudWatch + X-Ray | Observability |
