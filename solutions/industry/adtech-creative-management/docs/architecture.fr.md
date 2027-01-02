# UC19 : Publicité et marketing / Gestion des ressources créatives — Catalogage des ressources et contrôle de conformité de marque

🌐 **Language / 言語**: [日本語](architecture.md) | [English](architecture.en.md) | [한국어](architecture.ko.md) | [简体中文](architecture.zh-CN.md) | [繁體中文](architecture.zh-TW.md) | Français | [Deutsch](architecture.de.md) | [Español](architecture.es.md)

## End-to-End Architecture (Input → Output)

---

## Architecture Diagram

```mermaid
flowchart TB
    subgraph INPUT["📥 Input — FSx for ONTAP"]
        DATA["Ressources créatives<br/>.jpeg/.png/.tiff (images)<br/>.mp4/.mov (vidéos)<br/>.psd (fichiers de conception)"]
    end

    subgraph S3AP["🔗 S3 Access Point"]
        ALIAS["S3 AP Alias<br/>ListObjectsV2 / GetObject"]
    end

    subgraph TRIGGER["⏰ Trigger"]
        EB["EventBridge Scheduler<br/>cron(0 0 * * ? *) — tous les jours à 00:00 UTC"]
    end

    subgraph SFN["⚙️ Step Functions Workflow"]
        DISC["1⃣ Lambda Discovery<br/>• Exécution dans le VPC<br/>• Détection des fichiers multimédias<br/>• Filtre de format + taille (limite de 5 GB)<br/>• Génération du Manifest"]
        VA["2⃣ Lambda Visual Analyzer<br/>• Récupération des ressources via le S3 AP<br/>• Rekognition DetectLabels (seuil de confiance de 80 %)<br/>• Rekognition DetectModerationLabels<br/>• Rekognition DetectText<br/>• Génération de 50 étiquettes maximum par ressource"]
        TC["3⃣ Lambda Text Compliance<br/>• Extraction de texte Textract (inter-régions us-east-1)<br/>• Chargement du JSON des directives de terminologie de marque<br/>• Bedrock InvokeModel — contrôle de conformité de marque<br/>• Résultat : compliant / non-compliant + liste des termes correspondants"]
        RL["4⃣ Lambda Report<br/>• Génération du catalogue de ressources (JSON + CSV)<br/>• Marquage des violations de modération (requires-review)<br/>• Envoi de CloudWatch EMF Metrics<br/>• Notification SNS"]
    end

    subgraph OUTPUT["📤 Output — S3 Bucket"]
        CATALOG["reports/{execution-id}/asset-catalog.json<br/>Catalogue de ressources (un enregistrement par ressource)"]
        CSV["reports/{execution-id}/asset-catalog.csv<br/>Catalogue au format CSV"]
        FLAGGED["reports/{execution-id}/flagged-assets.json<br/>Liste des ressources en violation de modération"]
        ERROUT["errors/{execution-id}/{filename}.json<br/>Enregistrement d'erreur de traitement"]
    end

    subgraph NOTIFY["📧 Notification"]
        SNS["Amazon SNS<br/>Email<br/>(alerte de détection de violation de modération)"]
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
| Élément | Description |
|------|------|
| **Source** | Volume FSx for ONTAP |
| **Types de fichiers** | .jpeg / .png / .tiff (images), .mp4 / .mov (vidéos), .psd (fichiers de conception) |
| **Méthode d'accès** | S3 Access Point (ListObjectsV2 + GetObject) |
| **Stratégie de filtrage** | Filtre de format multimédia + limite de taille de 5 GB |

### Processing
| Étape | Service | Traitement |
|---------|---------|---------|
| Discovery | Lambda (VPC) | Détection des fichiers multimédias, filtres de format et de taille, génération du Manifest |
| Visual Analyzer | Lambda + Rekognition | DetectLabels (seuil de 80 %), DetectModerationLabels, DetectText, génération d'étiquettes (50 maximum) |
| Text Compliance | Lambda + Textract + Bedrock | Extraction des superpositions de texte, rapprochement avec les directives de terminologie de marque, verdict conforme / non conforme |
| Report | Lambda | Génération du catalogue de ressources (JSON + CSV), marquage des violations de modération, notification SNS |

### Output
| Livrable | Format | Description |
|--------------|---------|------|
| Catalogue de ressources (JSON) | `reports/{execution-id}/asset-catalog.json` | Libellés, état de conformité et étiquettes de toutes les ressources traitées |
| Catalogue de ressources (CSV) | `reports/{execution-id}/asset-catalog.csv` | Catalogue au format CSV (pour l'intégration aux outils BI) |
| Ressources signalées | `reports/{execution-id}/flagged-assets.json` | Liste des ressources en violation de modération (violation_category, confidence, path) |
| Erreurs de traitement | `errors/{execution-id}/{filename}.json` | Chemin du fichier, type d'erreur, horodatage |
| Notification SNS | Email | Alerte de détection de violation de modération |

---

## Key Design Decisions

1. **Traitement parallèle de Visual Analyzer et de Text Compliance** — l'analyse d'images et le contrôle de conformité du texte sont indépendants. Ils sont parallélisés avec un Map State de Step Functions pour réduire le temps de traitement
2. **Analyse hybride Rekognition + Bedrock** — Rekognition assure les jugements quantitatifs sur les libellés et la modération, Bedrock le jugement contextuel de conformité aux directives de marque
3. **Textract Cross-Region** — certaines fonctions de Textract ne sont disponibles que dans us-east-1 ; shared/cross_region_client.py rend l'appel inter-régions transparent
4. **Seuil de modération de 80 %** — un point d'équilibre qui réduit les faux positifs tout en minimisant le risque de laisser passer un contenu problématique
5. **Sortie à double format JSON + CSV** — JSON pour l'intégration d'API, CSV pour la relecture dans les outils BI / Excel
6. **Limite de taille de fichier de 5 GB** — une limite pratique qui tient compte de la limite de PutObject du S3 AP et de la mémoire de Lambda
7. **Fondé sur le polling** — un S3 AP n'offre pas de notifications d'événements ; l'exécution est donc quotidienne via EventBridge Scheduler

---

## AWS Services Used

| Service | Rôle |
|---------|------|
| FSx for ONTAP | Stockage des ressources créatives |
| S3 Access Points | Accès sans serveur aux volumes ONTAP |
| EventBridge Scheduler | Déclencheur quotidien (00:00 UTC) |
| Step Functions | Orchestration du workflow (Map State parallèle) |
| Lambda | Calcul (Discovery, Visual Analyzer, Text Compliance, Report) |
| Amazon Rekognition | Analyse visuelle (libellés, modération, détection de texte) |
| Amazon Textract | Extraction des superpositions de texte (inter-régions us-east-1) |
| Amazon Bedrock | Inférence du contrôle de conformité aux directives de marque (Claude / Nova) |
| SNS | Notification d'alerte de violation de modération |
| Secrets Manager | Gestion des identifiants de l'API REST ONTAP |
| CloudWatch + X-Ray | Observabilité (EMF Metrics, traçage) |
