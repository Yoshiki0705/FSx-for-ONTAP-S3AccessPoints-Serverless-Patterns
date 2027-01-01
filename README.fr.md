# FSx for ONTAP S3 Access Points — Patterns Serverless

![tests](https://img.shields.io/badge/tests-2%2C162%2B%20passed-brightgreen) ![cfn-lint](https://img.shields.io/badge/cfn--lint-0%20errors-brightgreen) ![ruff](https://img.shields.io/badge/ruff-0%20errors-brightgreen) ![region](https://img.shields.io/badge/verified-ap--northeast--1-blue)

🌐 **Language / 言語**: [日本語](README.md) | [English](README.en.md) | [한국어](README.ko.md) | [简体中文](README.zh-CN.md) | [繁體中文](README.zh-TW.md) | Français | [Deutsch](README.de.md) | [Español](README.es.md)

---

> **patterns de référence** pour le traitement serverless des données NAS d'entreprise sur FSx for ONTAP via S3 Access Points — **aucune copie de données requise**.
>
> 28 cas d'usage sectoriels + 7 Operations (OPS) + 10 FlexCache/FlexClone/SnapMirror + GenAI + SAP + supervision HA + événementiel + distribution Edge + File Portal UI

| | |
|---|---|
| ![Portail Amplify Gen2](solutions/amplify-portal/docs/screenshots/portal-fr-allfiles.png) | ![Nextcloud External Storage](solutions/nextcloud-test/docs/screenshots/nextcloud-files-view.png) |
| *Amplify Gen2 : navigation fichiers, traitement IA, gestion stockage, protection données* | *Nextcloud : parcourir les fichiers NAS via S3 AP* |

---

## Démarrage rapide
Si vous débutez, commencez par **[Start here — de la vérification des prérequis au nettoyage](docs/en/start-here.md)**. Il présente cinq étapes (vérifier les prérequis → paramètres → déployer → vérifier le fonctionnement → nettoyer), en indiquant pour chacune uniquement ce qu'il faut lire et les commandes à saisir. Si votre objectif est déjà défini, passez directement par le tableau ci-dessous.

| Ce que vous voulez faire | Guide | Durée |
|---|---|---|
| Essayer la démo sans FSx | [Demo Mode Guide](docs/demo-mode-guide.en.md) | 5 min |
| Voir les schémas d'architecture (clair / sombre) | [Architecture Diagram Index](docs/architecture-diagrams.en.md) | 5 min |
| Comprendre la conception des répertoires et les caractéristiques de performance de S3 AP | [Design Considerations](docs/design-considerations-en.md) | 15 min |
| Comparer les approches de stockage (S3 AP / EFS / NFS / DataSync) | [Alternative Architecture Comparison](docs/comparison-alternatives.md) | 15 min |
| Déployer un pattern sur AWS | [Deployment Guide](docs/guides/deployment-guide.md) | 30 min |
| Trouver le pattern adapté à votre charge de travail | [Pattern Selection Guide](docs/pattern-selection-guide.en.md) | 15 min |
| Estimer les coûts | [Cost Calculator](docs/cost-calculator.md) | 5 min |
| Construire l'environnement du lab pratique | [Hands-on Lab IaC](infrastructure/handson-lab/) | 60 min |
| Faire la démo du portail sur un autre poste (remise de l'URL et des comptes) | [Portal Handover Guide](solutions/amplify-portal/docs/portal-handover-guide.en.md) | 15 min |

### Portail de fichiers — points d'entrée par rôle
Parcours à suivre pour parcourir et traiter des fichiers depuis une interface web. Choisissez d'abord l'approche dans les [options d'interface (Amplify Gen2 / Nextcloud / sur mesure)](docs/file-portal-amplify-gen2.en.md) ; si elle est déjà choisie, rejoignez ci-dessous le guide correspondant à votre rôle.

| Rôle | À lire en premier | Ensuite | Durée |
|---|---|---|---|
| **Utilisateur (invité)** | [Guide utilisateur](docs/fr/portal-user-guide.md) / [EN](docs/en/portal-user-guide.md) | [Smartphone](docs/en/portal-mobile-guide.md) / [Aide-mémoire](docs/fr/portal-quick-reference.md) / [Organisation des sections](solutions/amplify-portal/docs/portal-tabs-guide.en.md) / [Accessibilité](docs/en/portal-accessibility.md) | 10 min |
| **Responsable infrastructure (déploiement et exploitation)** | [Getting Started](solutions/amplify-portal/docs/GETTING-STARTED.en.md) | [Deployment Runbook](docs/en/portal-deployment-runbook.md) / [Connexion ONTAP](solutions/amplify-portal/docs/ONTAP-CONNECTION-GUIDE.en.md) / [Conception des autorisations](docs/en/portal-authorization-design.md) / [Remise](solutions/amplify-portal/docs/portal-handover-guide.en.md) / [Nettoyage](solutions/amplify-portal/docs/cleanup-guide.en.md) | 15 min |
| **Développeur Amplify (extension)** | [Étendre l'interface du portail](solutions/amplify-portal/docs/CONTRIBUTING-UI.en.md) | [Décisions de conception Gen2 + CDK](solutions/amplify-portal/docs/amplify-gen2-cdk-patterns.en.md) / [Guide d'implémentation](solutions/amplify-portal/docs/IMPLEMENTATION.en.md) / [Contrôles qualité CDK](docs/agent/portal-cdk-quality-gates.md) / [Interface en 8 langues](docs/agent/portal-i18n.md) | 20 min |
| **Évaluateur (voir d'abord le fonctionnement)** | [Portal Demo Guide](docs/en/portal-demo-guide.md) | [Résultats de vérification (jusqu'où c'est confirmé sur banc réel)](solutions/amplify-portal/docs/verification-results.en.md) / [Du PoC à la production](docs/en/portal-poc-to-production.md) | 5 min |

> La liste de tous les guides se trouve dans [File Portal UI Options](docs/file-portal-amplify-gen2.en.md#already-decided-on-amplify-gen2-guides-by-audience).

---

<details>
<summary><strong>📂 Tous les patterns (cliquer pour développer)</strong></summary>

### Cas d'usage sectoriels (UC1-UC28 + SAP)

| # | Répertoire | Secteur | Résumé |
|---|---|---|---|
| UC1 | [`legal-compliance/`](solutions/industry/legal-compliance/) | Juridique | Audit NTFS ACL et rapports de conformité |
| UC2 | [`financial-idp/`](solutions/industry/financial-idp/) | Finance | OCR de factures et extraction d'entités |
| UC3 | [`manufacturing-analytics/`](solutions/industry/manufacturing-analytics/) | Industrie | Capteurs IoT et inspection qualité |
| UC4 | [`media-vfx/`](solutions/industry/media-vfx/) | Médias | Contrôle qualité du rendu VFX |
| UC5 | [`healthcare-dicom/`](solutions/industry/healthcare-dicom/) | Santé | Anonymisation DICOM |
| UC6 | [`semiconductor-eda/`](solutions/industry/semiconductor-eda/) | Semi-conducteur | Validation GDS/OASIS |
| UC7 | [`genomics-pipeline/`](solutions/industry/genomics-pipeline/) | Génomique | Contrôle qualité FASTQ/VCF |
| UC8 | [`energy-seismic/`](solutions/industry/energy-seismic/) | Énergie | Analyse de données sismiques SEG-Y |
| UC9 | [`autonomous-driving/`](solutions/industry/autonomous-driving/) | Automobile | Prétraitement vidéo/LiDAR |
| UC10 | [`construction-bim/`](solutions/industry/construction-bim/) | Construction | Gestion de modèles BIM |
| UC11 | [`retail-catalog/`](solutions/industry/retail-catalog/) | Commerce | Étiquetage d'images produits |
| UC12 | [`logistics-ocr/`](solutions/industry/logistics-ocr/) | Logistique | OCR de documents d'expédition |
| UC13 | [`education-research/`](solutions/industry/education-research/) | Éducation | Classification d'articles |
| UC14 | [`insurance-claims/`](solutions/industry/insurance-claims/) | Assurance | Évaluation des dommages |
| UC15 | [`defense-satellite/`](solutions/industry/defense-satellite/) | Défense | Analyse d'images satellite |
| UC16 | [`government-archives/`](solutions/industry/government-archives/) | Gouvernement | Archives publiques et FOIA |
| UC17 | [`smart-city-geospatial/`](solutions/industry/smart-city-geospatial/) | Ville intelligente | Analyse géospatiale |
| UC18 | [`telecom-network-analytics/`](solutions/industry/telecom-network-analytics/) | Télécoms | Analyse CDR/journaux réseau |
| UC19 | [`adtech-creative-management/`](solutions/industry/adtech-creative-management/) | Publicité | Gestion des actifs créatifs |
| UC20 | [`travel-document-processing/`](solutions/industry/travel-document-processing/) | Voyage | Traitement des documents de réservation |
| UC21 | [`agri-food-traceability/`](solutions/industry/agri-food-traceability/) | Agriculture | Traçabilité |
| UC22 | [`transportation-maintenance/`](solutions/industry/transportation-maintenance/) | Transport | Inspection des équipements |
| UC23 | [`sustainability-esg-reporting/`](solutions/industry/sustainability-esg-reporting/) | ESG | Extraction de métriques |
| UC24 | [`nonprofit-grant-management/`](solutions/industry/nonprofit-grant-management/) | Associatif | Gestion des subventions |
| UC25 | [`utilities-asset-inspection/`](solutions/industry/utilities-asset-inspection/) | Services publics | Analyse drone/SCADA |
| UC26 | [`real-estate-portfolio/`](solutions/industry/real-estate-portfolio/) | Immobilier | Images de biens et contrats |
| UC27 | [`hr-document-screening/`](solutions/industry/hr-document-screening/) | RH | Présélection de CV |
| UC28 | [`chemical-sds-management/`](solutions/industry/chemical-sds-management/) | Chimie | FDS et notes de laboratoire |
| SAP | [`sap/erp-adjacent/`](solutions/sap/erp-adjacent/) | SAP/ERP | Traitement IDoc et EDI |

### FlexCache / FlexClone / SnapMirror (FC1-FC10)

| # | Répertoire | Pattern |
|---|---|---|
| FC1 | [`flexcache/anycast-dr/`](solutions/flexcache/anycast-dr/) | AnyCast / basculement DR |
| FC2 | [`flexcache/dynamic-render-workflow/`](solutions/flexcache/dynamic-render-workflow/) | FlexCache dynamique par tâche |
| FC3 | [`flexcache/rag-enterprise-files/`](solutions/flexcache/rag-enterprise-files/) | RAG avec gestion des permissions |
| FC4 | [`flexcache/automotive-cae/`](solutions/flexcache/automotive-cae/) | Analyse de simulation CAE |
| FC5 | [`flexcache/life-sciences-research/`](solutions/flexcache/life-sciences-research/) | Classification de données de recherche |
| FC6 | [`flexcache/gaming-build-pipeline/`](solutions/flexcache/gaming-build-pipeline/) | Contrôle qualité des assets de jeu |
| FC7 | [`flexcache/devops-cicd/`](solutions/flexcache/devops-cicd/) | FlexClone Dev/Test et CI/CD |
| FC8 | [`flexcache/same-region-s3ap/`](solutions/flexcache/same-region-s3ap/) | S3 AP + FlexCache : accélération de lecture dans la même région |
| FC9 | [`flexcache/cross-region-s3ap/`](solutions/flexcache/cross-region-s3ap/) | S3 AP + FlexCache : diffusion inter-régions (<3 s) |
| FC10 | [`flexcache/snapmirror-cross-region-dr/`](solutions/flexcache/snapmirror-cross-region-dr/) | S3 AP + SnapMirror : DR inter-régions (RTO d'environ 3 min) |

### GenAI / HA / Événementiel / Edge / File Portal

| Répertoire | Résumé |
|---|---|
| [`genai/kb-selfservice-curation/`](solutions/genai/kb-selfservice-curation/) | Opérations self-service Bedrock KB |
| [`genai/quick-agentic-workspace/`](solutions/genai/quick-agentic-workspace/) | Espace de travail agentique |
| [`ha/lifekeeper-monitoring/`](solutions/ha/lifekeeper-monitoring/) | Supervision HA LifeKeeper par IA |
| [`event-driven/fpolicy/`](solutions/event-driven/fpolicy/) | Pipeline événementiel FPolicy |
| [`edge/content-delivery/`](solutions/edge/content-delivery/) | Distribution CDN/edge (neutre fournisseur) |
| [`amplify-portal/`](solutions/amplify-portal/) | File Portal UI (Amplify Gen2) |
| [`nextcloud-test/`](solutions/nextcloud-test/) | File Portal UI (Nextcloud Docker) |

### Cycle de vie des données
| Répertoire | Résumé |
|---|---|
| [`data-lifecycle/archive-verify-delete/`](solutions/data-lifecycle/archive-verify-delete/) | Mise en œuvre de l'« archive-less » (idée selon laquelle l'utilisateur n'a plus à se soucier de l'emplacement ni des ressources des données archivées). Copie les fichiers peu consultés vers un compartiment de la famille S3 Glacier, puis les retire du volume après vérification d'intégrité et approbation. Un traitement distinct, inclus dans le même modèle AWS SAM, importe aussi des données S3 sous forme de fichiers dans un volume FSx for ONTAP, placés sous contrôle d'accès et journal d'audit. Un fichier retiré ne peut plus être ouvert par son chemin d'origine ; le restaurer demande d'attendre de quelques minutes à 48 heures |

### Infrastructure et modules partagés

| Répertoire | Résumé |
|---|---|
| [`shared/`](shared/) | Modules Python communs (S3ApHelper, OntapClient, Observability) |
| [`operations/`](operations/) | 7 patterns d'optimisation opérationnelle (capacité/efficacité/tiering/snapshots/coûts/QoS/catalogue ONTAP) |
| [`infrastructure/handson-lab/`](infrastructure/handson-lab/) | IaC Lab pratique (VPC/AD/FSx/EC2/S3AP) |
| [`infrastructure/s3ap-data-collection/`](infrastructure/s3ap-data-collection/) | Infrastructure de collecte de données S3 AP (modèle intégrant des conseils de conception) |
| [`docs/`](docs/) | Guides de conception et benchmarks (40+ docs) |
| [`scripts/`](scripts/) | Déploiement, benchmarks, utilitaires |
| [`.github/workflows/`](.github/workflows/) | CI (lint → test → security → report) et contrôles de garde-fous. Ne déploie pas |

</details>

---

## Architecture

```
EventBridge Scheduler (déclenchement périodique)
  └→ Step Functions State Machine
      ├→ Discovery Lambda : lister les fichiers via S3 AP
      ├→ Map State (parallèle) : traiter chaque fichier avec AI/ML
      └→ Report Lambda : générer les résultats → notification SNS
```

Ceci est le flux commun partagé par tous les patterns. Les services AI/ML (Bedrock, Textract, Comprehend, Rekognition) varient selon le cas d'usage.

<details>
<summary><strong>Diagramme Mermaid (cliquer pour développer)</strong></summary>

```mermaid
graph TB
    EBS[EventBridge Scheduler] --> SFN[Step Functions]
    SFN --> DL[Discovery Lambda<br/>S3 AP ListObjectsV2]
    SFN --> PL[Processing Lambda<br/>AI/ML processing]
    SFN --> RL[Report Lambda<br/>notification]
    DL --> S3AP[S3 Access Point]
    PL --> S3AP
    S3AP --> FSXN[FSx for ONTAP Volume]
    PL --> AI[Bedrock / Textract /<br/>Comprehend / Rekognition]
```

</details>

<details>
<summary><strong>Architectures par catégorie (FlexCache, GenAI, HA, événementiel, Edge)</strong></summary>

Diagrammes d'architecture détaillés par catégorie :
- [FlexCache / FlexClone](docs/industry-workload-mapping.md)
- [GenAI (Bedrock KB / Agentic)](solutions/genai/kb-selfservice-curation/docs/architecture.md)
- [HA LifeKeeper Monitoring](solutions/ha/lifekeeper-monitoring/README.md)
- [Event-Driven FPolicy](solutions/event-driven/fpolicy/README.md)
- [Edge / CDN](solutions/edge/content-delivery/docs/architecture.md)
- [File Portal (Amplify Gen2)](solutions/amplify-portal/README.md)

</details>

---

<details>
<summary><strong>📖 Guide de la documentation (sécurité, exploitation, conception)</strong></summary>

### Portail de fichiers
| Document | Contenu |
|---|---|
| **[User Guide](docs/fr/portal-user-guide.md) / [EN](docs/en/portal-user-guide.md)** | Pour les utilisateurs invités. Connexion, navigation, aperçu, téléchargement, **utilisation sur smartphone**. Existe aussi en ja / en / ko / zh-CN / zh-TW / de / es |
| [Portal Demo Guide](docs/en/portal-demo-guide.md) | Déroulé de démo avec captures d'écran (15 min) |
| [Deployment Runbook](docs/en/portal-deployment-runbook.md) | Procédures de déploiement et de suppression + dépannage |
| [Portal Authorization Design](docs/en/portal-authorization-design.md) | Conception RBAC (Viewer/Contributor/Storage Admin/Auditor) |
| [File Portal UI Options](docs/file-portal-amplify-gen2.en.md) | Comment choisir entre Amplify / Nextcloud / développement sur mesure |
| [Architecture Diagram Index](docs/architecture-diagrams.en.md) | Liste des 13 schémas (thème clair = par défaut / thème sombre) |
| [Portal README](solutions/amplify-portal/README.md) | Procédure de configuration complète + Known Pitfalls |

### Sécurité et protection des données
| Document | Contenu |
|---|---|
| [S3 AP Authorization Model](docs/s3ap-authorization-model.en.md) | Modèle d'autorisation double IAM + File System Identity |
| [SaaS Gap Analysis](docs/aws-feature-requests/file-portal-service-gap.en.md) | Comparaison fonctionnelle avec 15 SaaS + accessibilité des protocoles |
| [AD-Joined SVM Prerequisites](docs/en/ad-joined-svm-s3ap-prerequisites.md) | Prérequis et contraintes d'un S3 AP joint à AD |
| [Incident Response Playbook](docs/incident-response-playbook.md) | Procédures de réponse aux incidents de sécurité |

### Détails techniques de S3 AP
| Document | Contenu |
|---|---|
| [S3AP Compatibility Notes](docs/s3ap-compatibility-notes.en.md) | Compatibilité d'API, Presigned URL, contraintes |
| [S3AP Performance Considerations](docs/s3ap-performance-considerations.en.md) | Conception du débit, usage de FlexCache |
| [ONTAP Integration Notes](docs/ontap-integration-notes.en.md) | Coexistence multiprotocole, mappage des identités |

### Exploitation
| Document | Contenu |
|---|---|
| [Demo Mode Guide](docs/demo-mode-guide.en.md) | Comment valider sans FSx for ONTAP |
| [Cost Calculator](docs/cost-calculator.md) | Estimation mensuelle par pattern |
| [Local Testing Quick Start](docs/local-testing-quick-start.md) | pytest local + sam local |

</details>

---

## Contraintes clés des S3 Access Points

> Ce tableau liste les contraintes. **La façon de traduire chacune en décision de conception** se trouve dans le [FSx for ONTAP Adoption Playbook](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook).

| Contrainte | Solution de contournement |
|---|---|
| Pas de S3 Event Notifications | Polling EventBridge Scheduler (FPolicy ne détecte pas les écritures via l'access point ; mesuré le 2026-08-26, ONTAP 9.18.1P3D1) |
| URLs présignées non officielles | Fonctionnent en pratique mais non recommandées en production |
| Taille d'objet max. de 50 Go (PutObject unique 5 Go) | Multipart Upload au-delà de 5 Go |
| Impossible d'écrire les résultats Athena sur S3AP | Sortie vers un bucket S3 standard |
| SSE-FSX uniquement | Utiliser le chiffrement KMS au niveau du volume |

Détails : [S3AP Compatibility Notes](docs/s3ap-compatibility-notes.en.md) | [Compatibility Matrix (confirmée par AWS)](https://github.com/Yoshiki0705/FSx-for-ONTAP-Lakehouse-Integrations/blob/main/docs/en/compatibility-matrix.md)

---

<details>
<summary><strong>📚 Articles et dépôts associés</strong></summary>

### Série d'articles

Sur dev.to, **la série est scindée en deux**, car les lecteurs diffèrent (S3 AP pour ceux qui conçoivent des pipelines de traitement de données, portail de fichiers pour ceux qui offrent une interface web aux utilisateurs). Les conventions de nommage des séries et d'étiquetage figurent dans [Organisation des séries dev.to et conventions d'étiquetage](docs/devto-series-cleanup-guide.en.md).

#### Série 1 : FSx for ONTAP S3 Access Points (bibliothèque de patterns serverless)

| Sujet | Japonais | Anglais |
|---|---|---|
| Présentation des 42 patterns | [Hatena](https://hakobiya.hatenablog.com/entry/fsxn-s3ap-serverless-part1-introduction) | [dev.to](https://dev.to/aws-builders/industry-specific-serverless-automation-patterns-with-fsx-for-ontap-s3-access-points-3e0a) |
| Architecture de production | [Hatena](https://hakobiya.hatenablog.com/entry/fsxn-s3ap-serverless-part2-production-architecture) | — |
| Baseline opérationnelle | [Hatena](https://hakobiya.hatenablog.com/entry/fsxn-s3ap-serverless-part3-operational-baseline) | [dev.to](https://dev.to/aws-builders/production-rollout-vpc-endpoint-auto-detection-and-the-cdk-no-go-fsx-for-ontap-s3-access-3lni) |
| FPolicy événementiel | [Hatena](https://hakobiya.hatenablog.com/entry/fsxn-s3ap-serverless-part4-event-driven-fpolicy) | [dev.to](https://dev.to/aws-builders/fpolicy-event-driven-pipeline-multi-account-stacksets-and-cost-optimization-fsx-for-ontap-s3-5bd6) |
| 28 patterns sectoriels | [Hatena](https://hakobiya.hatenablog.com/entry/fsxn-s3ap-serverless-part5-field-ready-28-patterns) | [dev.to](https://dev.to/aws-builders/from-serverless-patterns-to-field-ready-reference-architecture-fsx-for-ontap-s3-access-points-dhj) |
| Intégration GenAI | [Hatena](https://hakobiya.hatenablog.com/entry/fsxn-s3ap-serverless-part6-genai-42-patterns) | — |

#### Série 2 : FSx for ONTAP File Portal (portail de fichiers)

Sept parties. La correspondance entre article et document source se trouve dans [Série d'articles portail de fichiers (EN)](docs/devto-file-portal-series.en.md) / [JA](docs/devto-file-portal-series.md).

| Sujet | Japonais | Anglais |
|---|---|---|
| Accès depuis le navigateur | [Hatena](https://hakobiya.hatenablog.com/entry/fsxn-file-portal-1-browser-access) | [dev.to](https://dev.to/aws-builders/adding-a-file-portal-to-fsx-for-ontap-s3-access-points-choosing-between-amplify-gen2-and-887) |
| Réponse aux rançongiciels et rétention WORM | [Hatena](https://hakobiya.hatenablog.com/entry/fsxn-file-portal-2-ransomware-worm) | [dev.to](https://dev.to/aws-builders/embedding-storage-operations-into-a-file-portal-from-arpai-incident-response-to-regulatory-1oih) |
| Intégration d'agents IA | [Hatena](https://hakobiya.hatenablog.com/entry/fsxn-file-portal-3-ai-agent-mcp) | [dev.to](https://dev.to/aws-builders/embedding-ai-agents-into-a-file-portal-from-agentcore-mcp-to-multi-agent-teams-part-3-19m1) |
| Délégation des opérations de stockage | [Hatena](https://hakobiya.hatenablog.com/entry/fsxn-file-portal-4-storage-operations) | [dev.to](https://dev.to/aws-builders/putting-fsx-for-ontap-operations-on-a-file-portal-on-aws-182-actions-and-the-design-of-425g) |
| Ce que le cluster a refusé | [Hatena](https://hakobiya.hatenablog.com/entry/fsxn-file-portal-5-what-only-the-cluster-tells-you) | [dev.to](https://dev.to/aws-builders/what-i-learned-driving-fsx-for-ontap-from-a-file-portal-on-aws-flexgroup-creation-capacity-3gkd) |
| Portée des fonctionnalités ONTAP | [Hatena](https://hakobiya.hatenablog.com/entry/fsxn-file-portal-6-outside-the-portal) | [dev.to](https://dev.to/aws-builders/what-i-left-off-the-file-portal-on-aws-how-far-fsx-for-ontap-features-reach-and-the-work-handed-hk8) |
| Comparaison des outils de génération de projet | [Hatena](https://hakobiya.hatenablog.com/entry/fsxn-file-portal-7-nx-blocks-amplify-gen2) | [dev.to](https://dev.to/aws-builders/what-a-stack-deletion-leaves-behind-nx-plugin-for-aws-10-aws-blocks-and-amplify-gen-2-compared-10fg) |


### Dépôts associés

| Dépôt | Résumé |
|---|---|
| [FSx-for-ONTAP-Adoption-Playbook](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook) | **Le lieu de la décision.** Arbres de décision pour le mode de stockage, le mode de migration et le chemin de supervision. Ce dépôt traite de « ce qui suit le choix de FSx for ONTAP » ; si ce choix n'est pas encore fait, commencez ici |
| [FSx-for-ONTAP-App-Modernization-Patterns](https://github.com/Yoshiki0705/FSx-for-ONTAP-App-Modernization-Patterns/blob/main/docs/ja/stage-3-s3-access-points.md) | À l'étape 3, déplace une partie du traitement de l'application vers AWS Lambda via FSx for ONTAP S3 Access Points (phase de planification, non mesuré). Les patterns de traitement qui suivent sont dans ce dépôt |
| [FSx-for-ONTAP-Observability-integrations](https://github.com/Yoshiki0705/FSx-for-ONTAP-Observability-integrations) | Intégrations d'observabilité (réponse automatique ARP/AI, métriques, alertes) |
| [FSx-for-ONTAP-Agentic-Access-Aware-RAG](https://github.com/Yoshiki0705/FSx-for-ONTAP-Agentic-Access-Aware-RAG) | RAG agentique avec contrôle d'accès (CDK + Amazon Bedrock) |
| [FSx-for-ONTAP-Lakehouse-Integrations](https://github.com/Yoshiki0705/FSx-for-ONTAP-Lakehouse-Integrations) | Intégration Lakehouse (Databricks, Snowflake, Athena, Glue, EMR) |
| [S3-Burst-on-ONTAP-Files](https://github.com/Yoshiki0705/S3-Burst-on-ONTAP-Files) | Données collectées via l'API S3 conservées comme référence sur FSx for ONTAP et servies aux sites NFS / SMB via FlexCache (source des mesures de débit) |
| [VMware-Migration-EC2-ONTAP](https://github.com/Yoshiki0705/VMware-Migration-EC2-ONTAP) | Migration VMware → EC2 + FSx for ONTAP |

### Ressources officielles AWS
| Ressource | Résumé |
|---|---|
| [AWS Workshop: Amazon Quick + FSx for ONTAP S3 AP](https://catalog.us-east-1.prod.workshops.aws/workshops/9cd82e0b-8348-456b-932a-818b9e5825a1/en-US/08-quicksuite/61-setup) | Lab pratique d'intégration de Quick Suite et de S3 AP |
| [AWS Storage Blog: AI-powered analytics on enterprise file data](https://aws.amazon.com/blogs/storage/enabling-ai-powered-analytics-on-enterprise-file-data-configuring-s3-access-points-for-amazon-fsx-for-netapp-ontap-with-active-directory/) | Procédure d'intégration d'un S3 AP configuré avec AD et d'Amazon Quick |
| [Guidance: Scaling EDA on AWS](https://aws.amazon.com/solutions/guidance/scaling-electronic-design-automation-on-aws/) | Mise à l'échelle dans le cloud des workflows EDA pour semi-conducteurs |
| [Semiconductor Design on AWS (Whitepaper)](https://docs.aws.amazon.com/whitepapers/latest/semiconductor-design-on-aws/semiconductor-design-on-aws.pdf) | Architecture de référence des workflows de conception de semi-conducteurs |

</details>

<details>
<summary><strong>🔧 Guide développeur (tests et contribution)</strong></summary>

### Installation
```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
```

### Tests
```bash
# Tests unitaires + tests basés sur les propriétés (1223 tests)
pytest shared/tests/ -v
# Harnais CDK du portail Amplify + composants (177 tests)
cd solutions/amplify-portal && npx vitest run
# Tests d'intégration S3 (floci, 9 tests / 0.26s)
docker run -d -p 4566:4566 floci/floci:latest
pytest shared/tests/integration/ -v
docker stop floci-test
# Linter Python
ruff check . && ruff format --check .
# Validation CloudFormation
cfn-lint solutions/industry/*/template.yaml
# Validation des politiques IAM (identifiants AWS requis)
python scripts/validate-iam-policies.py solutions/industry/*/template.yaml
```

### Contrôles qualité CDK / IaC (défense en 6 couches)
| Couche | Outil | Cible du contrôle |
|:---:|------|---------|
| 1 | cfn-lint | Syntaxe des modèles |
| 2 | cdk-nag (AwsSolutionsChecks) | Conformité AWS |
| 3 | gitleaks + zizmor | Secrets + sécurité d'Actions |
| 4 | IAM Access Analyzer | Détection des droits excessifs |
| 5 | Tests du harnais CDK | Régression structurelle |
| 6 | Tests d'intégration floci | Validation du comportement de l'API S3 |

Détails : [IaC Governance Patterns](solutions/amplify-portal/docs/iac-governance-patterns.en.md)

### Stack technique

Python 3.13 | CloudFormation + SAM | Lambda (ARM64) | Step Functions | EventBridge | Bedrock / Textract / Comprehend / Rekognition | Secrets Manager | Athena + Glue | Amplify Gen2 (React + AppSync + Cognito) | cdk-nag | floci

### Contribuer

Les Issues et Pull Requests sont les bienvenues. Voir [CONTRIBUTING.md](CONTRIBUTING.md).

</details>

---

## Licence

MIT — [LICENSE](LICENSE)

---

🌐 [日本語](README.md) | [English](README.en.md) | [한국어](README.ko.md) | [简体中文](README.zh-CN.md) | [繁體中文](README.zh-TW.md) | [Français](README.fr.md) | [Deutsch](README.de.md) | [Español](README.es.md)
