# Gestion des ressources créatives — Catalogage des ressources et contrôle de conformité de marque Demo Guide

🌐 **Language / 言語**: [日本語](demo-guide.md) | [English](demo-guide.en.md) | [한국어](demo-guide.ko.md) | [简体中文](demo-guide.zh-CN.md) | [繁體中文](demo-guide.zh-TW.md) | Français | [Deutsch](demo-guide.de.md) | [Español](demo-guide.es.md)

## Executive Summary

Cette démo présente un pipeline de catalogage automatique des ressources créatives publicitaires et de contrôle de conformité de marque. L'analyse visuelle avec Rekognition et le contrôle du respect des chartes de marque avec Bedrock automatisent la gestion de la qualité de la production publicitaire.

**Message clé de la démo** : l'IA analyse automatiquement les ressources créatives, vérifie le respect de la charte de marque et génère automatiquement le catalogue de ressources.

**Durée estimée** : 3 à 5 minutes

---

## Target Audience & Persona

| Élément | Détails |
|------|------|
| **Poste** | Responsable des opérations créatives / responsable de marque |
| **Travail quotidien** | Gestion des ressources, vérification du respect de la charte de marque, revue de conformité |
| **Problème** | Vérifier efficacement la conformité de marque d'un grand nombre de ressources créatives et détecter tôt les contenus problématiques |
| **Résultat attendu** | Réduction de l'effort de création du catalogue de ressources et détection précoce des violations de conformité |

### Persona: M./Mme Sato (responsable des opérations créatives)

- Gère chaque jour des centaines de ressources créatives (bannières, vidéos, images pour les réseaux sociaux)
- « Je veux détecter automatiquement à l'avance les ressources contraires à la charte de marque et alléger la charge de relecture »
- Veut automatiser l'ajout de métadonnées aux ressources et leur catalogage pour améliorer la recherchabilité

---

## Demo Scenario: Catalogage des ressources créatives et contrôles de conformité

### Vue d'ensemble du workflow

```
Ressources créatives  →  détection automatique  →  analyse visuelle / contrôle de marque  →  catalogue de ressources
 (FSx for ONTAP)              S3 AP        Rekognition / Textract / Bedrock     S3 + alerte SNS
```

---

## Procédure pas à pas de déploiement et de vérification

### Step 1 : Vérifier les prérequis

```bash
# Vérifier la version de l'AWS CLI
aws --version   # v2.x obligatoire

# Vérifier la version de la SAM CLI
sam --version   # 1.x ou supérieure

# Vérifier la version de Python
python3 --version  # 3.9 ou supérieure

# Vérifier les identifiants AWS
aws sts get-caller-identity
```

### Step 2 : Cloner le dépôt et changer de répertoire

```bash
git clone https://github.com/Yoshiki0705/FSx-for-ONTAP-S3AccessPoints-Serverless-Patterns.git fsxn-s3ap-serverless-patterns
cd fsxn-s3ap-serverless-patterns/solutions/industry/adtech-creative-management
```

### Step 3 : Placer les données d'exemple pour le test

Placer les données d'exemple sur le volume FSx for ONTAP selon la structure suivante :

```
/creative-assets/
  campaigns/
    summer-2026/
      banner-001.jpeg       # Bannière publicitaire web
      banner-002.png        # Image pour les réseaux sociaux
      video-001.mp4         # Publicité vidéo (15 secondes)
  brand/
    logo-usage-001.png      # Exemple d'utilisation du logo
    product-shot-001.tiff   # Photo de produit
```

**JSON de la charte de marque (à placer dans le compartiment output)** :
```json
{
  "brand_name": "SampleBrand",
  "required_terms": ["SampleBrand", "officiel"],
  "prohibited_terms": ["prix le plus bas", "No.1", "une première dans le secteur"],
  "required_disclaimers": ["*Avis personnel", "*Les résultats varient selon les personnes"],
  "prohibited_moderation_categories": ["Explicit Nudity", "Violence", "Drugs"],
  "dimension_constraints": {
    "min_width": 300,
    "min_height": 250,
    "max_file_size_mb": 5000
  }
}
```


**Exemple de montage NFS et de placement des fichiers :**

```bash
# Montage NFS de FSx for ONTAP
sudo mount -t nfs <FSx-ONTAP-DATA-LIF-IP>:/vol1 /mnt/fsxn

# Placer les données d'exemple
cp -r sample-data/* /mnt/fsxn/<prefix>/
```

### Step 4 : Build et déploiement SAM

```bash
# Build SAM
# Prérequis : AWS SAM CLI est nécessaire. sam build empaquette automatiquement le code et la couche partagée.
sam build

# Déployer (copier samconfig.toml.example et le modifier)
cp samconfig.toml.example samconfig.toml
# Modifier parameter_overrides dans samconfig.toml

# Ou déployer directement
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

### Step 5 : Vérifier le déploiement

```bash
# Vérifier l'état de la pile
aws cloudformation describe-stacks \
  --stack-name fsxn-adtech-demo \
  --query "Stacks[0].StackStatus" \
  --region ap-northeast-1

# Lister les fonctions Lambda
aws lambda list-functions \
  --query "Functions[?contains(FunctionName, 'adtech')].FunctionName" \
  --region ap-northeast-1
```

### Step 6 : Exécuter le workflow manuellement

```bash
# Obtenir l'ARN de Step Functions
STATE_MACHINE_ARN=$(aws cloudformation describe-stacks \
  --stack-name fsxn-adtech-demo \
  --query "Stacks[0].Outputs[?OutputKey=='WorkflowStateMachineArn'].OutputValue" \
  --output text \
  --region ap-northeast-1)

# Exécuter le workflow manuellement
EXECUTION_ARN=$(aws stepfunctions start-execution \
  --state-machine-arn $STATE_MACHINE_ARN \
  --region ap-northeast-1 \
  --query "executionArn" \
  --output text)

echo "Execution ARN: $EXECUTION_ARN"
```

### Step 7 : Surveiller l'état d'exécution

```bash
# Vérifier l'état d'exécution
aws stepfunctions describe-execution \
  --execution-arn $EXECUTION_ARN \
  --query "status" \
  --region ap-northeast-1

# Vérifier l'historique d'exécution par étape
aws stepfunctions get-execution-history \
  --execution-arn $EXECUTION_ARN \
  --region ap-northeast-1 \
  --output table
```

### Step 8 : Vérifier les résultats en sortie

```bash
# Obtenir le nom du compartiment de sortie
OUTPUT_BUCKET=$(aws cloudformation describe-stacks \
  --stack-name fsxn-adtech-demo \
  --query "Stacks[0].Outputs[?OutputKey=='OutputBucketName'].OutputValue" \
  --output text \
  --region ap-northeast-1)

# Vérifier le rapport avec l'ID d'exécution
EXECUTION_ID=$(echo $EXECUTION_ARN | rev | cut -d':' -f1 | rev)
aws s3 ls s3://${OUTPUT_BUCKET}/reports/${EXECUTION_ID}/ --region ap-northeast-1

# Vérifier le catalogue de ressources (JSON)
aws s3 cp \
  s3://${OUTPUT_BUCKET}/reports/${EXECUTION_ID}/asset-catalog.json \
  - --region ap-northeast-1 | python3 -m json.tool

# Vérifier les ressources signalées (violations de modération)
aws s3 cp \
  s3://${OUTPUT_BUCKET}/reports/${EXECUTION_ID}/flagged-assets.json \
  - --region ap-northeast-1 | python3 -m json.tool
```

### Step 9 : Vérifier les métriques CloudWatch

```bash
# Vérifier les métriques de statistiques de traitement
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

## Liste de contrôle de vérification

| Élément vérifié | Méthode de vérification | Résultat attendu |
|------------|---------|--------------|
| Détection des fichiers multimédias | Journal d'exécution de Step Functions | L'étape Discovery renvoie le nombre de fichiers de ressources |
| Extraction des libellés | Vérifier `asset-catalog.json` | Chaque ressource porte jusqu'à 50 étiquettes |
| Contrôle de modération | Vérifier `flagged-assets.json` | Les contenus problématiques sont listés avec un marqueur |
| Extraction du texte | Vérifier le catalogue de ressources | Les superpositions de texte sont extraites |
| Contrôle de conformité de marque | Vérifier compliance_status dans le catalogue | compliant / non-compliant sont jugés correctement |
| Alerte SNS | Vérifier la réception de l'e-mail | Un e-mail de notification n'arrive qu'en cas de violation de modération |

---

## Dépannage

| Symptôme | Cause | Solution |
|------|------|--------|
| Délai dépassé de la Lambda Discovery | L'accès depuis le VPC vers le S3 AP échoue | Vérifier le paramètre NetworkOrigin. Pour un AP Internet Origin, exécuter hors du VPC ou passer par une NAT Gateway |
| Erreur d'appel à Rekognition | Région non prise en charge, ou accès au modèle non autorisé | Vérifier que Rekognition est disponible dans la région |
| Erreur d'appel à Textract | Paramétrage inter-régions incomplet | Vérifier le paramètre us-east-1 dans shared/cross_region_client.py |
| Échec de l'appel à Bedrock | Accès au modèle non autorisé | Activer l'accès au modèle dans la console Bedrock |
| `AccessDenied` sur le S3 AP | Format d'ARN erroné dans la politique IAM | Vérifier que le format `arn:aws:s3:{region}:{account}:accesspoint/{name}` est utilisé |
| Charte de marque introuvable | Clé S3 erronée | Vérifier le paramètre `BrandGuidelinesS3Key` et le chemin du fichier dans le compartiment output |

> En cas de problème de déploiement ou d'exécution, consultez le [guide de déploiement](../../../../docs/en/deployment-guide.md#troubleshooting) commun.
> Il recense les erreurs de déploiement courantes, ainsi que le symptôme « l'exécution réussit mais le résultat est vide », classés par symptôme.

---

## Storyboard (5 sections / 3 à 5 minutes)

### Section 1: Problem Statement（0:00–0:45）

**Résumé de la narration** :
> Des centaines de ressources créatives sont produites chaque jour. Vérifier à la main le respect de la charte de marque demande du travail, et des contenus problématiques risquent d'être manqués.

**Key Visual** : liste des ressources créatives, PDF de la charte de marque

### Section 2: Data Discovery（0:45–1:30）

**Résumé de la narration** :
> EventBridge Scheduler démarre le workflow chaque jour à 00:00 UTC. La Lambda Discovery détecte automatiquement les ressources créatives via le S3 AP et filtre les fichiers multimédias de 5 GB ou moins.

**Key Visual** : graphe Step Functions, journal d'exécution de l'étape Discovery

### Section 3: Visual Analysis（1:30–2:30）

**Résumé de la narration** :
> Le Visual Analyzer analyse chaque ressource avec Rekognition : extraction de libellés (jusqu'à 50 étiquettes), détection de texte et contrôles de modération. Les contenus problématiques sont signalés automatiquement.

**Key Visual** : résultats de libellés Rekognition, résultats de détection de modération

### Section 4: Brand Compliance（2:30–3:45）

**Résumé de la narration** :
> Textract extrait les superpositions de texte. Bedrock les confronte aux directives de terminologie de la marque et juge conforme ou non conforme, en vérifiant la présence de termes interdits ou de mentions obligatoires.

**Key Visual** : résultats d'extraction de texte, résultats du contrôle de conformité de marque (compliant / non-compliant)

### Section 5: Asset Catalog（3:45–5:00）

**Résumé de la narration** :
> La Lambda Report génère automatiquement le catalogue de ressources en JSON + CSV. Les ressources en violation de modération sont marquées "requires-review" et déclenchent une alerte SNS. Les relecteurs n'ont qu'à vérifier les ressources problématiques.

**Key Visual** : JSON du catalogue de ressources, fichier CSV, e-mail de notification SNS

---

## Nettoyage

```bash
# Supprimer les données du compartiment de sortie
aws s3 rm s3://${OUTPUT_BUCKET} --recursive --region ap-northeast-1

# Supprimer la pile
aws cloudformation delete-stack \
  --stack-name fsxn-adtech-demo \
  --region ap-northeast-1

# Attendre la fin de la suppression
aws cloudformation wait stack-delete-complete \
  --stack-name fsxn-adtech-demo \
  --region ap-northeast-1

echo "Nettoyage terminé"
```

---

## Technical Notes

| Composant | Rôle |
|--------------|------|
| Step Functions | Orchestration du workflow (Map State parallèle) |
| Lambda (Discovery) | Détection des fichiers multimédias depuis le S3 AP |
| Lambda (Visual Analyzer) | Libellés Rekognition + modération + détection de texte |
| Lambda (Text Compliance) | Extraction de texte Textract + contrôle de marque Bedrock |
| Lambda (Report) | Génération du catalogue de ressources + alerte SNS |

### Repli

| Scénario | Réponse |
|---------|------|
| Échec de l'appel à Rekognition | Enregistrer l'erreur après 3 tentatives avec exponential backoff |
| Échec de l'extraction Textract | Enregistrer l'erreur après 3 tentatives avec exponential backoff |
| Échec de l'inférence Bedrock | Notifier via SNS après 3 tentatives avec exponential backoff |
| Fichier corrompu ou format non pris en charge | Enregistrer l'erreur et continuer le traitement des autres fichiers |

---

*Ce document est un guide de production de vidéos de démonstration pour des présentations techniques.*
## Captures d'écran UI/UX vérifiées

### Statut de vérification

- ⏳ **Vérification E2E** : non réalisée (déploiement et exécution prévus)
- 📸 **Captures UI/UX** : non réalisées (à prendre après la vérification)

### Liste de captures recommandée

Les écrans suivants seront capturés lors de la vérification :

- Écran de réussite de l'exécution du workflow Step Functions
- Structure des répertoires du compartiment S3 de sortie
- Aperçu JSON du résultat de traitement IA/ML
- E-mail de notification SNS
- Tableau de bord des métriques CloudWatch

---


![Step Functions Graph View (SUCCEEDED)](../../../../docs/screenshots/masked/uc19-demo/step-functions-graph-view.png)

## Guide de capture

### Préparation

```bash
# Créer le package Lambda
cd solutions/industry/adtech-creative-management
# Prérequis : AWS SAM CLI est nécessaire. sam build empaquette automatiquement le code et la couche partagée.
sam build

# Déployer
sam deploy --guided
```

### Procédure de capture

1. **Placer les données d'exemple** : téléverser des fichiers de test via le S3 AP
2. **Exécuter le workflow** : exécuter Step Functions manuellement
3. **Capturer les écrans** :
   - Graphe d'exécution de Step Functions (état SUCCEEDED)
   - Vue d'ensemble du compartiment S3 de sortie
   - Aperçu JSON du résultat du traitement IA
   - E-mail de notification SNS (confirmation de réception)
4. **Masquage** : masquer automatiquement avec `python3 scripts/mask_uc_demos.py <stack-name>`

### Éléments à masquer

- ID de compte AWS (12 chiffres)
- ID de ressources (vpc-xxx, subnet-xxx, etc.)
- Adresses IP
- Adresses e-mail
- Nom d'utilisateur affiché dans le navigateur

> Voir [`docs/screenshots/MASK_GUIDE.md`](../../../../docs/screenshots/MASK_GUIDE.md) pour les détails.

