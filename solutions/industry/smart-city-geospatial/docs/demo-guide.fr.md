# Ville intelligente — Pipeline d'analyse de données géospatiales Demo Guide

🌐 **Language / 言語**: [日本語](demo-guide.md) | [English](demo-guide.en.md) | [한국어](demo-guide.ko.md) | [简体中文](demo-guide.zh-CN.md) | [繁體中文](demo-guide.zh-TW.md) | Français | [Deutsch](demo-guide.de.md) | [Español](demo-guide.es.md)

## Executive Summary

L'usage des données SIG progresse dans l'urbanisme, la gestion des catastrophes et l'entretien des infrastructures des collectivités, mais l'analyse, centrée sur des logiciels spécialisés comme ArcGIS / QGIS, restait difficile à automatiser. Cette démo utilise FSx for ONTAP S3 AP + sans serveur pour automatiser la normalisation du CRS, la classification de l'occupation des sols, l'évaluation des risques de catastrophe et la génération de rapports d'urbanisme avec Bedrock. Les analystes peuvent continuer à utiliser telles quelles les données SIG du serveur de fichiers, tout en bénéficiant d'une analyse géospatiale avancée par IA.

## Target Audience & Persona

| Élément | Détails |
|------|------|
| **ID du cas d'usage** | UC17 |
| **Secteur** | Ville intelligente / collectivités |
| **Persona principal** | Urbaniste d'une collectivité / bureau de promotion de la ville intelligente |
| **Rôle** | Élaboration des plans d'urbanisme, évaluation des risques de catastrophe, planification du renouvellement des infrastructures |
| **Problème** | L'analyse SIG est très spécialisée et la rédaction des rapports d'urbanisme prend du temps |
| **Résultat attendu** | L'évaluation automatique des risques par IA et la génération de rapports avec Bedrock accélèrent un urbanisme fondé sur les données |
| **Niveau technique** | Utilisation de base des outils SIG (comme QGIS), niveau débutant en cloud |

## Demo Scenario

```mermaid
graph LR
    A[Photos aériennes/données SIG] --> B[FSx for ONTAP S3 AP]
    B --> C[Workflow Step Functions]
    C --> D[Preprocessing<br/>normalisation du CRS]
    D --> E[Land Use<br/>classification de l'occupation des sols]
    E --> F[Infrastructure<br/>évaluation des infrastructures]
    F --> G[Risk Map<br/>calcul du risque de catastrophe]
    G --> H[Report Generation<br/>Bedrock]
    H --> I[Compartiment S3 de sortie]
    E --> J[DynamoDB<br/>landuse-history]
    G --> K[Notification SNS]
```

**Vue d'ensemble du workflow** :

1. Placer les photos aériennes (GeoTIFF) sur le volume FSx for ONTAP (accès via le S3 AP)
2. Unifier les sources de données hétérogènes en normalisant le CRS (système de coordonnées de référence)
3. Classification de l'occupation des sols (habitat, commerce, terres agricoles, forêt, etc.)
4. Évaluation de l'état des infrastructures
5. Calculer les scores de risque de catastrophe pour les inondations, les séismes et les glissements de terrain
6. Générer automatiquement un rapport d'urbanisme (Markdown) avec Bedrock (Nova Lite)
7. Enregistrer l'historique d'occupation des sols dans DynamoDB sous forme de série temporelle

## Procédure pas à pas de déploiement et de vérification

### Step 1 : Vérifier les prérequis

Vérifiez que l'environnement suivant est en place :

- Compte AWS, région ap-northeast-1
- FSx for ONTAP + S3 Access Point déjà configurés
- Activer le modèle Bedrock Nova Lite v1:0 (activer l'accès au modèle dans la console Bedrock)
- AWS CLI v2 installé
- Autorisations IAM appropriées (CloudFormation, Step Functions, S3, Lambda, Bedrock)

```bash
# Vérifier l'AWS CLI
aws --version
aws sts get-caller-identity

# Vérifier l'accès au modèle Bedrock
aws bedrock list-foundation-models \
  --query "modelSummaries[?modelId=='amazon.nova-lite-v1:0'].modelId" \
  --output text

# Vérifier la connectivité avec le S3 Access Point
aws s3 ls s3://<your-ap-ext-s3alias>/ --max-items 5
```

### Step 2 : Cloner le dépôt et changer de répertoire

```bash
git clone https://github.com/Yoshiki0705/FSx-for-ONTAP-S3AccessPoints-Serverless-Patterns.git fsxn-s3ap-serverless-patterns
cd fsxn-s3ap-serverless-patterns/solutions/industry/smart-city-geospatial
```

### Step 3 : Placer les données d'exemple pour le test

```bash
# Téléverser une photo aérienne d'exemple (un quartier de Sendai)
aws s3 cp sendai_district.tif \
  s3://<s3-ap-arn>/gis/2026/05/sendai.tif
```

### Step 4 : Build et déploiement SAM

```bash
# Prérequis : AWS SAM CLI est nécessaire. sam build empaquette automatiquement le code et la couche partagée.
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

Le déploiement prend environ 5 minutes. Vérifiez dans la console CloudFormation que l'état de la pile devient `CREATE_COMPLETE`.

### Step 5 : Exécuter le workflow manuellement

```bash
# Exécuter Step Functions
aws stepfunctions start-execution \
  --state-machine-arn <uc17-StateMachineArn> \
  --input '{}'
```

- Vérifier le graphe Step Functions dans la console AWS (Preprocessing → LandUse → Infrastructure → RiskMap → ReportGeneration)
- Vérifier le temps d'exécution jusqu'à SUCCEEDED (en général 3 à 5 minutes, génération du rapport Bedrock comprise)

### Step 6 : Vérifier les résultats en sortie

```bash
# Métadonnées de normalisation du CRS
aws s3 ls s3://<output-bucket>/preprocessed/

# Résultat de la classification de l'occupation des sols
aws s3 ls s3://<output-bucket>/landuse/

# Carte des risques de catastrophe
aws s3 ls s3://<output-bucket>/risk-maps/

# Rapport généré par Bedrock
aws s3 ls s3://<output-bucket>/reports/
```

Structure de sortie :
- `preprocessed/gis/2026/05/sendai.tif.metadata.json` (informations CRS)
- `landuse/gis/2026/05/sendai.tif.json` (répartition de l'occupation des sols)
- `risk-maps/gis/2026/05/sendai.tif.json` (scores de risque de catastrophe)
- `reports/2026/05/10/gis/2026/05/sendai.tif.md` (rapport généré par Bedrock)

Vérifications supplémentaires :
- Vérifier l'évolution dans le temps dans la table DynamoDB `landuse-history`
- Afficher le Markdown du rapport généré par Bedrock
- Visualiser les scores de risque d'inondation, de séisme et de glissement de terrain (CRITICAL/HIGH/MEDIUM/LOW)

## Liste de contrôle de vérification

| # | Élément vérifié | Résultat attendu | Méthode de vérification |
|---|----------|----------|----------|
| 1 | Création de la pile CloudFormation | `CREATE_COMPLETE` | Console AWS |
| 2 | Exécution de Step Functions | `SUCCEEDED` | Historique d'exécution |
| 3 | Normalisation du CRS | metadata.json sous `preprocessed/` | Compartiment S3 |
| 4 | Classification de l'occupation des sols | JSON sous `landuse/` | Compartiment S3 |
| 5 | Génération de la carte des risques | JSON (avec scores) sous `risk-maps/` | Compartiment S3 |
| 6 | Rapport Bedrock | Fichier .md sous `reports/` | Compartiment S3 |
| 7 | Historique d'occupation des sols | Un enregistrement est ajouté dans DynamoDB | Console DynamoDB |
| 8 | Notification d'alerte de risque | E-mail SNS reçu (pour CRITICAL/HIGH) | Vérifier l'e-mail |

## Questions fréquentes

**Q. La conversion du CRS est-elle réellement effectuée ?**
R. Seulement lorsque la couche rasterio / pyproj est déployée. Le repli se fait via la vérification `PYPROJ_AVAILABLE`.

**Q. Quels sont les critères de choix d'un modèle Bedrock ?**
R. Nova Lite offre un bon équilibre coût/précision. Pour des textes plus longs, Claude Sonnet est recommandé.
R. Nova Lite est économique pour générer des rapports en japonais. Claude 3 Haiku est l'alternative lorsque la précision prime.

**Q. Comment s'articule-t-il avec Amazon Location Service ?**
R. Une intégration avec les Geofence / Tracker de Location Service est prévue à l'avenir, pour une analyse de position en temps réel.

**Q. Peut-on traiter des nuages de points (LAS) ?**
R. Oui, en déployant une couche LAS pour une exploitation complète. Le prototype actuel ne prend en charge que GeoTIFF.

**Q. Quelle est la formule du score de risque ?**
R. Un score composite d'inondation (distance aux cours d'eau, altitude), de séisme (distance aux failles actives, type de sol) et de glissement de terrain (pente, précipitations).

## Dépannage

| Symptôme | Cause | Solution |
|------|------|--------|
| Bedrock renvoie `AccessDeniedException` | L'accès au modèle n'est pas activé | Activer l'accès au modèle `amazon.nova-lite-v1:0` dans la console Bedrock |
| La normalisation du CRS est ignorée | La couche Lambda rasterio / pyproj n'est pas déployée | Fonctionne en mode de repli avec `PYPROJ_AVAILABLE=false` (le CRS est conservé tel quel) |
| `AccessDenied` depuis le S3 AP | Format d'ARN erroné dans la politique IAM | Utiliser le format `arn:aws:s3:{region}:{account}:accesspoint/{name}/object/*` |
| Le rapport Bedrock est vide | Jetons d'entrée insuffisants | Vérifier que les sorties landuse / risk-maps ont été générées correctement |
| Aucun enregistrement d'historique dans DynamoDB | La Lambda LandUse est en erreur | Consulter le journal d'exécution de la Lambda dans CloudWatch Logs |
| Délai dépassé de Step Functions | Bedrock répond lentement | Fixer le délai de la Lambda à 300 secondes ou plus |
| `ROLLBACK_COMPLETE` au déploiement | ID de modèle Bedrock erroné | Indiquer exactement `BedrockModelId=amazon.nova-lite-v1:0` |

> En cas de problème de déploiement ou d'exécution, consultez le [guide de déploiement](../../../../docs/en/deployment-guide.md#troubleshooting) commun.
> Il recense les erreurs de déploiement courantes, ainsi que le symptôme « l'exécution réussit mais le résultat est vide », classés par symptôme.

---

## Destination de sortie : sélectionnable avec OutputDestination (Pattern B)

UC17 smart-city-geospatial prend en charge le paramètre `OutputDestination` depuis la mise à jour du 2026-05-11
(voir `docs/output-destination-patterns.md`).

**Charges de travail ciblées** : métadonnées de normalisation du CRS / classification de l'occupation des sols / évaluation des infrastructures / carte des risques / rapport généré par Bedrock

**Deux modes** :

### STANDARD_S3 (par défaut, comme auparavant)
Crée un nouveau compartiment S3 (`${AWS::StackName}-output-${AWS::AccountId}`)
et y écrit les livrables d'IA. Seul le manifest de la Lambda Discovery est écrit dans le S3 Access Point
(comme auparavant).

```bash
sam deploy \
  --stack-name fsxn-smart-city-demo \
  --parameter-overrides \
    OutputDestination=STANDARD_S3 \
    ... (autres paramètres obligatoires)
```

### FSXN_S3AP (pattern « no data movement »)
Réécrit les métadonnées de normalisation du CRS, les résultats de classification de l'occupation des sols, l'évaluation des infrastructures, la carte des risques et le rapport
d'urbanisme (Markdown) généré par Bedrock via le FSx for ONTAP S3 Access Point sur le
**même volume FSx for ONTAP** que les données SIG d'origine.
Les urbanistes peuvent consulter directement les livrables d'IA dans leur structure de répertoires SMB/NFS existante.
Aucun compartiment S3 standard n'est créé.

```bash
sam deploy \
  --stack-name fsxn-smart-city-demo \
  --parameter-overrides \
    OutputDestination=FSXN_S3AP \
    OutputS3APPrefix=ai-outputs/ \
    S3AccessPointName=eda-demo-s3ap \
    ... (autres paramètres obligatoires)
```

**Remarques** :

- Il est vivement recommandé de renseigner `S3AccessPointName` (IAM autorise à la fois la forme Alias et la forme ARN)
- La taille d'objet maximale est de 50 GB (spécification AWS). Un PutObject unique va jusqu'à 5 GB ; au-delà, un téléversement multipart est obligatoire
- La Lambda ChangeDetection n'utilise que DynamoDB et n'est donc pas affectée par `OutputDestination`
- Le rapport Bedrock est écrit en Markdown (`text/markdown; charset=utf-8`) ; il peut donc être lu directement dans l'éditeur de texte d'un
  client SMB/NFS
- Pour les contraintes issues de la spécification AWS, voir
  [le README du projet](../README.fr.md)
  et [`docs/output-destination-patterns.md`](../../../../docs/output-destination-patterns.md)

---

## Nettoyage

Une fois la démo terminée, supprimez les ressources avec les étapes suivantes :

```bash
# Supprimer la pile CloudFormation
aws cloudformation delete-stack \
  --stack-name fsxn-uc17-demo \
  --region ap-northeast-1

# Attendre la fin de la suppression
aws cloudformation wait stack-delete-complete \
  --stack-name fsxn-uc17-demo \
  --region ap-northeast-1

# Supprimer manuellement le compartiment S3 de sortie (s'il n'est pas vide)
aws s3 rb s3://fsxn-uc17-demo-output-<account-id> --force
```

> **Remarque** : la libération des ENI d'une Lambda en VPC peut prendre 15 à 30 minutes (spécification AWS). Si la pile passe en `DELETE_FAILED`, réessayez au bout de quelques minutes.

---

## Captures d'écran UI/UX vérifiées

Selon la même politique que les démos Phase 7 UC15/16/17 et UC6/11/14, la cible est **les écrans UI/UX que l'utilisateur final
voit réellement dans son travail quotidien**. Les vues techniques (graphe Step Functions, événements de pile
CloudFormation, etc.) sont regroupées dans `docs/verification-results-*.md`.

### Statut de vérification de ce cas d'usage

- ✅ **Vérification E2E** : SUCCEEDED (Phase 7 Extended Round, commit b77fc3b)
- 📸 **Captures UI/UX** : ✅ terminées (Phase 8 Theme D, commit d7ebabd)

### Captures d'écran existantes (vérification de la Phase 7)

![Step Functions Graph view（SUCCEEDED）](../../../../docs/screenshots/masked/uc17-demo/step-functions-graph-succeeded.png)

![Compartiment S3 de sortie](../../../../docs/screenshots/masked/uc17-demo/s3-output-bucket.png)

![Table DynamoDB landuse_history](../../../../docs/screenshots/masked/uc17-demo/dynamodb-landuse-history-table.png)

### Écrans UI/UX cibles pour une nouvelle vérification (liste de captures recommandée)

- Compartiment S3 de sortie (tiles/, land-use/, change-detection/, risk-maps/, reports/)
- Rapport d'urbanisme généré par Bedrock (aperçu Markdown)
- Table DynamoDB landuse_history (historique de classification de l'occupation des sols)
- Aperçu JSON de la carte des risques (classification CRITICAL/HIGH/MEDIUM/LOW)
- Livrables d'IA sur le volume FSx for ONTAP (en mode FSXN_S3AP — rapport Markdown consultable en SMB/NFS)

### Guide de capture

1. **Préparation** :
   - Vérifier les prérequis avec `bash scripts/verify_phase7_prerequisites.sh` (présence du VPC/S3 AP communs)
   - Empaqueter la Lambda avec `UC=smart-city-geospatial bash scripts/package_generic_uc.sh`
   - Déployer avec `bash scripts/deploy_generic_ucs.sh UC17`

2. **Placer les données d'exemple** :
   - Téléverser un GeoTIFF d'exemple sous le préfixe `gis/` via l'alias du S3 AP
   - Démarrer Step Functions `fsxn-smart-city-geospatial-demo-workflow` (entrée `{}`)

3. **Capture** (fermer CloudShell et le terminal, masquer en noir le nom d'utilisateur en haut à droite du navigateur) :
   - Vue d'ensemble du compartiment S3 de sortie `fsxn-smart-city-geospatial-demo-output-<account>`
   - Aperçu dans le navigateur du Markdown du rapport Bedrock
   - Liste des éléments de la table DynamoDB landuse_history
   - Vérifier la structure du JSON de la carte des risques

4. **Masquage** :
   - Masquer automatiquement avec `python3 scripts/mask_uc_demos.py smart-city-geospatial-demo`
   - Ajouter des masques si nécessaire en suivant `docs/screenshots/MASK_GUIDE.md`

5. **Nettoyage** :
   - Supprimer avec `bash scripts/cleanup_generic_ucs.sh UC17`
   - La libération des ENI de la Lambda en VPC prend 15 à 30 minutes (spécification AWS)
