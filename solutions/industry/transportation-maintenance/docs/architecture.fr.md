# UC22 : Transport et ferroviaire — Analyse d'images d'inspection des équipements / Gestion des rapports de maintenance — Architecture

🌐 **Language / 言語**: [日本語](architecture.md) | [English](architecture.en.md) | [한국어](architecture.ko.md) | [简体中文](architecture.zh-CN.md) | [繁體中文](architecture.zh-TW.md) | Français | [Deutsch](architecture.de.md) | [Español](architecture.es.md)

## Architecture Diagram

```mermaid
flowchart TB
    subgraph INPUT["📥 Input — FSx for ONTAP"]
        DATA["Données d'infrastructure ferroviaire<br/>JPEG/PNG/TIFF (images d'inspection : voies, ponts, équipements de signalisation)<br/>PDF/Excel (rapports de maintenance)<br/>Organisées par itinéraire d'inspection et par date"]
    end

    subgraph S3AP["🔗 S3 Access Point"]
        ALIAS["S3 AP Alias<br/>ListObjectsV2 / GetObject"]
    end

    subgraph SFN["⚙️ Step Functions Workflow"]
        DISC["1⃣ Lambda Discovery<br/>• Exécution dans le VPC<br/>• Détection des images d'inspection (par itinéraire et par date)<br/>• Détection des rapports de maintenance (PDF/Excel)<br/>• Génération du Manifest (clé, taille, dernière modification)"]
        DD["2⃣ Lambda Deterioration Detector<br/>• Rekognition DetectLabels<br/>  - Seuil standard : 80 %<br/>  - ⚠ Seuil critique pour la sécurité : 60 %<br/>(ponts, signaux, joints de rail)<br/>• Détection des indicateurs de dégradation (fissures, rouille, déplacement)<br/>• Classification de gravité par Bedrock<br/>(critical/major/minor/observation)<br/>• < 90 % → human_review_required: true<br/>• < 1024×768 → requires-reinspection"]
        ME["3⃣ Lambda Maintenance Extractor<br/>• Textract AnalyzeDocument (Cross-Region us-east-1)<br/>• Extraction de l'historique des réparations<br/>(date d'installation, date de dernière réparation, âge du composant, calendrier de remplacement)<br/>• Extraction d'entités avec Comprehend"]
        RL["4⃣ Lambda Report<br/>• Analyse de la tendance de dégradation sur 12 mois<br/>• Classement des priorités de maintenance<br/>(par niveau de gravité × âge du composant)<br/>• CloudWatch EMF Metrics"]
    end

    subgraph OUTPUT["📤 Output"]
        TREND["reports/{date}/deterioration-trend.json<br/>Tendance de dégradation sur 12 mois"]
        PRIOR["reports/{date}/maintenance-priority.json<br/>Classement des priorités de maintenance"]
        REVIEW["reports/{date}/human-review-queue.json<br/>File d'attente de relecture humaine"]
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

### Architecture à double seuil

```mermaid
graph TD
    IMG[Image d'inspection] --> CAT{Déterminer la catégorie d'infrastructure}
    CAT -->|Standard| STD[Rekognition ≥ 80 %]
    CAT -->|Critique pour la sécurité<br/>ponts/signaux/joints de rail| SAFE[Rekognition ≥ 60 %]
    STD --> CLASS[Classification de gravité par Bedrock]
    SAFE --> CLASS
    CLASS --> CONF{Confiance < 90 % ?}
    CONF -->|Yes| HR[human_review_required: true]
    CONF -->|No| AUTO[Enregistrement automatique]
```

### Gestion des images à basse résolution

- Résolution < 1024×768 pixels : marquage `requires-reinspection`
- Métriques de qualité enregistrées : résolution réelle, taille du fichier, résolution minimale requise pour l'analyse

---

## Key Design Decisions

1. **Double seuil** — sépare la sensibilité de détection pour l'infrastructure critique pour la sécurité (60 %) et l'infrastructure standard (80 %)
2. **Relecture humaine obligatoire** — toute détection inférieure à 90 % est relue par un ingénieur. Minimise le risque de faux négatifs
3. **Analyse de tendance sur 12 mois** — la visualisation des schémas de dégradation dans le temps soutient la planification de la maintenance préventive
4. **Gravité × âge du composant** — évaluation sur deux axes pour le classement des priorités
5. **Textract Cross-Region** — us-east-1 est utilisé pour une analyse précise des rapports de maintenance
6. **Isolation des erreurs** — l'échec du traitement d'une image n'arrête pas tout le lot

---

## AWS Services Used

| Service | Rôle |
|---------|------|
| FSx for ONTAP | Stockage des images d'inspection et des rapports de maintenance |
| S3 Access Points | Accès sans serveur aux volumes ONTAP |
| Amazon Rekognition | Détection des indicateurs de dégradation (double seuil) |
| Amazon Bedrock | Classification de gravité (4 niveaux) |
| Amazon Textract | Analyse des rapports de maintenance (Cross-Region us-east-1) |
| Amazon Comprehend | Extraction d'entités |
| Step Functions | Orchestration du workflow |
| EventBridge Scheduler | Déclencheur quotidien |
| SNS | Notification d'alerte Critical |
| CloudWatch + X-Ray | Observabilité |
