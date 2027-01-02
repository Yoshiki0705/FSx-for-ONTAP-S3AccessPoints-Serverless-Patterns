# Défense et espace — Pipeline d'analyse d'images satellites Demo Guide

🌐 **Language / 言語**: [日本語](demo-guide.md) | [English](demo-guide.en.md) | [한국어](demo-guide.ko.md) | [简体中文](demo-guide.zh-CN.md) | [繁體中文](demo-guide.zh-TW.md) | Français | [Deutsch](demo-guide.de.md) | [Español](demo-guide.es.md)

## Executive Summary

Les données d'imagerie satellite (Sentinel, Landsat, SAR commercial) ne cessent de croître, et les workflows par copie d'un NAS classique posent un problème de temps et de coût. Cette démo présente une architecture zero-copy fondée sur un FSx for ONTAP S3 Access Point, et un pipeline Step Functions qui automatise le découpage en tuiles des images satellite, la détection d'objets, la détection de changements et le Geo enrichment. L'intégration aux ACL NTFS maintient la sécurité tout en permettant un traitement sans serveur.

## Target Audience & Persona

| Élément | Détails |
|------|------|
| **ID du cas d'usage** | UC15 |
| **Secteur** | Défense et espace |
| **Persona principal** | Analyste d'imagerie du ministère de la Défense / responsable de la surveillance de l'espace |
| **Rôle** | Acquérir et analyser les images satellite, rédiger les rapports de détection de changements |
| **Problème** | De grandes quantités d'images satellite sont traitées à la main, ce qui limite la réactivité et l'exhaustivité |
| **Résultat attendu** | La détection automatique d'objets et de changements par IA/ML réduit le cycle d'analyse de plusieurs heures à quelques minutes |
| **Niveau technique** | Maîtrise des outils SIG, niveau de base en infrastructure cloud |

## Demo Scenario

```mermaid
graph LR
    A[Acquisition des images satellite] --> B[FSx for ONTAP S3 AP]
    B --> C[Workflow Step Functions]
    C --> D[Discovery]
    D --> E[Tiling]
    E --> F[Object Detection<br/>Rekognition/SageMaker]
    F --> G[Change Detection]
    G --> H[Geo Enrichment]
    H --> I[Alert Generation]
    I --> J[Notification SNS]
    F --> K[Compartiment S3 de sortie]
    G --> L[Historique des changements DynamoDB]
```

**Vue d'ensemble du workflow** :

1. Placer les images satellite (GeoTIFF) sur le volume FSx for ONTAP (accessibles via le S3 AP)
2. Step Functions découvre et découpe automatiquement les images en tuiles
3. Détecter les objets avec Rekognition (< 5MB) ou SageMaker (≥ 5MB) selon la taille de l'image
4. Comparer avec les images passées grâce à la détection de changements fondée sur geohash
5. Générer des résultats de détection enrichis avec les informations de coordonnées
6. Envoyer une alerte par SNS en cas d'anomalie

## Procédure pas à pas de déploiement et de vérification

### Step 1 : Vérifier les prérequis

Vérifiez que l'environnement suivant est en place :

- Compte AWS, région ap-northeast-1
- FSx for ONTAP + S3 Access Point déjà configurés
- `defense-satellite/template-deploy.yaml` déjà déployé (`EnableSageMaker=false`)
- AWS CLI v2 installé
- Autorisations IAM appropriées (CloudFormation, Step Functions, S3, Lambda, Rekognition)

```bash
# Vérifier l'AWS CLI
aws --version
aws sts get-caller-identity

# Vérifier la connectivité avec le S3 Access Point
aws s3 ls s3://<your-ap-ext-s3alias>/ --max-items 5
```

### Step 2 : Cloner le dépôt et changer de répertoire

```bash
git clone https://github.com/Yoshiki0705/FSx-for-ONTAP-S3AccessPoints-Serverless-Patterns.git fsxn-s3ap-serverless-patterns
cd fsxn-s3ap-serverless-patterns/solutions/industry/defense-satellite
```

### Step 3 : Placer les données d'exemple pour le test

```bash
# Téléverser un GeoTIFF d'exemple via le S3 Access Point
aws s3 cp sample-satellite.tif \
  s3://<s3-ap-arn>/satellite/2026/05/tokyo_bay.tif
```

### Step 4 : Build et déploiement SAM

```bash
# Prérequis : AWS SAM CLI est nécessaire. sam build empaquette automatiquement le code et la couche partagée.
sam build

sam deploy \
  --stack-name fsxn-uc15-demo \
  --parameter-overrides \
    S3AccessPointAlias=<your-ap-ext-s3alias> \
    VpcId=<vpc-id> \
    PrivateSubnetIds=<subnet-ids> \
    NotificationEmail=ops@example.com \
  --capabilities CAPABILITY_NAMED_IAM \
  --resolve-s3 \
  --region ap-northeast-1
```

Le déploiement prend environ 5 minutes. Vérifiez dans la console CloudFormation que l'état de la pile devient `CREATE_COMPLETE`.

### Step 5 : Exécuter le workflow manuellement

```bash
# Exécuter Step Functions
aws stepfunctions start-execution \
  --state-machine-arn <uc15-StateMachineArn> \
  --input '{}'
```

- Vérifier le graphe Step Functions dans la console AWS (Discovery → Map → Tiling → ObjectDetection → ChangeDetection → GeoEnrichment → AlertGeneration)
- Vérifier le temps d'exécution jusqu'à SUCCEEDED (en général 2 à 3 minutes)

### Step 6 : Vérifier les résultats en sortie

Vérifier la hiérarchie du compartiment S3 de sortie :

```bash
# Résultats du découpage en tuiles
aws s3 ls s3://<output-bucket>/tiles/

# Résultats de la détection d'objets
aws s3 ls s3://<output-bucket>/detections/

# Résultats Geo enriched
aws s3 ls s3://<output-bucket>/enriched/
```

Structure de sortie :
- `tiles/YYYY/MM/DD/<basename>/metadata.json`
- `detections/<tile_key>_detections.json`
- `enriched/YYYY/MM/DD/<tile_id>.json`

Vérifications supplémentaires :
- Vérifier les métriques EMF dans CloudWatch Logs
- Vérifier l'historique de détection de changements dans la table DynamoDB `change-history`
- Vérifier la réception de l'e-mail de notification SNS

## Liste de contrôle de vérification

| # | Élément vérifié | Résultat attendu | Méthode de vérification |
|---|----------|----------|----------|
| 1 | Création de la pile CloudFormation | `CREATE_COMPLETE` | Console AWS |
| 2 | Exécution de Step Functions | `SUCCEEDED` | Historique d'exécution |
| 3 | Sortie du découpage en tuiles | metadata.json sous `tiles/` | Compartiment S3 |
| 4 | Sortie de la détection d'objets | JSON sous `detections/` | Compartiment S3 |
| 5 | Sortie du Geo enrichment | JSON sous `enriched/` | Compartiment S3 |
| 6 | Historique de détection de changements | Un enregistrement est ajouté dans DynamoDB | Console DynamoDB |
| 7 | Notification d'alerte | E-mail SNS reçu | Vérifier l'e-mail |
| 8 | Métriques EMF | Métriques personnalisées dans CloudWatch | Console CloudWatch |

## Questions fréquentes

**Q. Comment sont traitées les données SAR (HDF5 de Sentinel-1) ?**
R. La Lambda Discovery les classe en `image_type=sar` ; le Tiling peut être implémenté avec un analyseur HDF5 (rasterio ou h5py). Object Detection nécessite un modèle d'analyse SAR dédié (SageMaker).

**Q. Quelle est la justification du seuil de taille d'image (5MB) ?**
R. C'est la limite supérieure du paramètre Bytes de l'API Rekognition DetectLabels. Via S3, on peut aller jusqu'à 15MB. Le prototype utilise la voie Bytes.

**Q. Quelle est la précision de la détection de changements ?**
R. L'implémentation actuelle est une comparaison simple fondée sur la surface des bbox. Pour une exploitation complète, la segmentation sémantique sur SageMaker est recommandée.

**Q. Peut-on migrer vers GovCloud ?**
R. Oui, avec le même modèle, en changeant `ap-northeast-1` en `us-gov-west-1`. Compatible DoD CC SRG, CSfC, FedRAMP.

**Q. Quels sont les points d'optimisation des coûts ?**
R. N'activez le SageMaker Endpoint qu'en exploitation réelle (`EnableSageMaker=true`). Pour le développement et les démos, Rekognition seul suffit.

## Dépannage

| Symptôme | Cause | Solution |
|------|------|--------|
| Step Functions est en `FAILED` | Délai dépassé de la Lambda | Augmenter la mémoire et le délai de la Lambda. Pour une Lambda en VPC, l'attente de création de l'ENI est possible |
| `AccessDenied` depuis le S3 AP | Format d'ARN Resource erroné dans la politique IAM | Utiliser le format `arn:aws:s3:{region}:{account}:accesspoint/{name}/object/*` |
| Rekognition renvoie `ImageTooLargeException` | L'image dépasse 5MB | Redéployer avec `EnableSageMaker=true`, ou utiliser DetectLabels via S3 |
| Aucun enregistrement de détection de changements dans DynamoDB | Rien à comparer lors de la première exécution | La détection de changements fonctionne à la deuxième exécution (la première crée la référence) |
| Aucune notification SNS n'arrive | L'abonnement par e-mail n'est pas confirmé | Approuver l'e-mail de confirmation de l'abonnement SNS |
| `ROLLBACK_COMPLETE` au déploiement | Paramètres ou autorisations manquants | Consulter le détail de l'erreur dans les événements CloudFormation |

> En cas de problème de déploiement ou d'exécution, consultez le [guide de déploiement](../../../../docs/en/deployment-guide.md#troubleshooting) commun.
> Il recense les erreurs de déploiement courantes, ainsi que le symptôme « l'exécution réussit mais le résultat est vide », classés par symptôme.

---

## Destination de sortie : sélectionnable avec OutputDestination (Pattern B)

UC15 defense-satellite prend en charge le paramètre `OutputDestination` depuis la mise à jour du 2026-05-11
(voir `docs/output-destination-patterns.md`).

**Charges de travail ciblées** : découpage en tuiles des images satellite / détection d'objets / Geo enrichment

**Deux modes** :

### STANDARD_S3 (par défaut, comme auparavant)
Crée un nouveau compartiment S3 (`${AWS::StackName}-output-${AWS::AccountId}`)
et y écrit les livrables d'IA. Seul le manifest de la Lambda Discovery est écrit dans le S3 Access Point
(comme auparavant).

```bash
# Prérequis : AWS SAM CLI est nécessaire. sam build empaquette automatiquement le code et la couche partagée.
sam build

sam deploy \
  --stack-name fsxn-defense-satellite-demo \
  --parameter-overrides \
    OutputDestination=STANDARD_S3 \
    ... (autres paramètres obligatoires)
```

### FSXN_S3AP (pattern « no data movement »)
Réécrit les métadonnées de tuiles, le JSON de détection d'objets et les résultats de détection Geo enriched via le FSx for ONTAP S3 Access Point
sur le **même volume FSx for ONTAP** que les images satellite d'origine.
Les analystes peuvent consulter directement les livrables d'IA dans leur structure de répertoires SMB/NFS existante.
Aucun compartiment S3 standard n'est créé.

```bash
sam deploy \
  --stack-name fsxn-defense-satellite-demo \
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
- La Lambda AlertGeneration n'utilise que SNS et n'est donc pas affectée par `OutputDestination`
- Pour les contraintes issues de la spécification AWS, voir
  [le README du projet](../README.fr.md)
  et [`docs/output-destination-patterns.md`](../../../../docs/output-destination-patterns.md)

---

## Nettoyage

Une fois la démo terminée, supprimez les ressources avec les étapes suivantes :

```bash
# Supprimer la pile CloudFormation
aws cloudformation delete-stack \
  --stack-name fsxn-uc15-demo \
  --region ap-northeast-1

# Attendre la fin de la suppression
aws cloudformation wait stack-delete-complete \
  --stack-name fsxn-uc15-demo \
  --region ap-northeast-1

# Supprimer manuellement le compartiment S3 de sortie (s'il n'est pas vide)
aws s3 rb s3://fsxn-uc15-demo-output-<account-id> --force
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

![Step Functions Graph view（SUCCEEDED）](../../../../docs/screenshots/masked/uc15-demo/step-functions-graph-succeeded.png)

![Compartiment S3 de sortie](../../../../docs/screenshots/masked/uc15-demo/s3-output-bucket.png)

![Sortie S3 enrichie](../../../../docs/screenshots/masked/uc15-demo/s3-enriched-output.png)

![Table d'historique des changements DynamoDB](../../../../docs/screenshots/masked/uc15-demo/dynamodb-change-history-table.png)

![Rubriques de notification SNS](../../../../docs/screenshots/masked/uc15-demo/sns-notification-topics.png)

### Écrans UI/UX cibles pour une nouvelle vérification (liste de captures recommandée)

- Compartiment S3 de sortie (detections/, geo-enriched/, alerts/)
- Aperçu JSON du résultat de détection d'objets Rekognition sur les images satellite
- Résultats de détection avec coordonnées de GeoEnrichment
- E-mail de notification d'alerte SNS
- Livrables d'IA sur le volume FSx for ONTAP (en mode FSXN_S3AP)

### Guide de capture

1. **Préparation** :
   - Vérifier les prérequis avec `bash scripts/verify_phase7_prerequisites.sh` (présence du VPC/S3 AP communs)
   - Empaqueter la Lambda avec `UC=defense-satellite bash scripts/package_generic_uc.sh`
   - Déployer avec `bash scripts/deploy_generic_ucs.sh UC15`

2. **Placer les données d'exemple** :
   - Téléverser un GeoTIFF d'exemple sous le préfixe `satellite-imagery/` via l'alias du S3 AP
   - Démarrer Step Functions `fsxn-defense-satellite-demo-workflow` (entrée `{}`)

3. **Capture** (fermer CloudShell et le terminal, masquer en noir le nom d'utilisateur en haut à droite du navigateur) :
   - Vue d'ensemble du compartiment S3 de sortie `fsxn-defense-satellite-demo-output-<account>`
   - Aperçu du JSON de sortie IA/ML (detections, geo-enriched)
   - E-mail de notification SNS (la notification de AlertGeneration)

4. **Masquage** :
   - Masquer automatiquement avec `python3 scripts/mask_uc_demos.py defense-satellite-demo`
   - Ajouter des masques si nécessaire en suivant `docs/screenshots/MASK_GUIDE.md`

5. **Nettoyage** :
   - Supprimer avec `bash scripts/cleanup_generic_ucs.sh UC15`
   - La libération des ENI de la Lambda en VPC prend 15 à 30 minutes (spécification AWS)
