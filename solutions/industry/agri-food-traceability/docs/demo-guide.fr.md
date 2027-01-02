# Agriculture et alimentation — Analyse d'images aériennes de parcelles / gestion des documents de traçabilité Demo Guide

🌐 **Language / 言語**: [日本語](demo-guide.md) | [English](demo-guide.en.md) | [한국어](demo-guide.ko.md) | [简体中文](demo-guide.zh-CN.md) | [繁體中文](demo-guide.zh-TW.md) | Français | [Deutsch](demo-guide.de.md) | [Español](demo-guide.es.md)

## Executive Summary

Cette démo présente un pipeline qui détecte les anomalies de cultures dans des images de drone de parcelles agricoles et classe automatiquement les documents de traçabilité. L'analyse de la végétation avec Rekognition/Bedrock et l'extraction des informations de lot avec Textract/Comprehend automatisent la gestion de la sécurité alimentaire.

**Message clé de la démo** : l'IA détecte automatiquement les anomalies de cultures dans les images de drone, puis classe et structure automatiquement les documents de traçabilité par lot.

**Durée estimée** : 3 à 5 minutes

---

## Target Audience & Persona

| Élément | Détails |
|------|------|
| **Poste** | Directeur qualité d'une exploitation agricole / responsable traçabilité d'un fabricant de produits alimentaires |
| **Travail quotidien** | Surveillance des parcelles, gestion des certificats d'origine, gestion des documents de traçabilité |
| **Problème** | Gestion manuelle d'un grand nombre d'images de parcelles et de documents d'expédition, détection précoce des risques de fausse origine |
| **Résultat attendu** | Analyse automatique des images aériennes et numérisation des documents de traçabilité |

---

## Procédure pas à pas de déploiement et de vérification

### Step 1 : Vérifier les prérequis

```bash
aws --version && sam --version && python3 --version
aws sts get-caller-identity
```

### Step 2 : Cloner le dépôt et changer de répertoire

```bash
git clone https://github.com/Yoshiki0705/FSx-for-ONTAP-S3AccessPoints-Serverless-Patterns.git fsxn-s3ap-serverless-patterns
cd fsxn-s3ap-serverless-patterns/solutions/industry/agri-food-traceability
```

### Step 3 : Placer les données d'exemple pour le test

```
/aerial/
  field-A/2026-06-01/drone-001.tiff   # GeoTIFF (avec métadonnées GPS)
  field-B/2026-06-01/drone-002.jpg    # JPEG with EXIF GPS
/traceability/
  harvest/lot-2026-001.pdf            # Enregistrement de récolte
  shipping/manifest-2026-001.pdf      # Manifeste d'expédition
  inspection/cert-2026-001.pdf        # Certificat d'inspection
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
# Prérequis : AWS SAM CLI est nécessaire. sam build empaquette automatiquement le code et la couche partagée.
sam build
sam deploy \
  --stack-name fsxn-agri-demo \
  --parameter-overrides \
    S3AccessPointAlias=<your-s3ap-alias> \
    S3AccessPointName=<your-s3ap-name> \
    VpcId=<your-vpc-id> \
    PrivateSubnetIds=<subnet-1>,<subnet-2> \
    NotificationEmail=<your-email@example.com> \
  --capabilities CAPABILITY_IAM CAPABILITY_AUTO_EXPAND \
  --region ap-northeast-1
```

### Step 5 : Exécuter le workflow et vérifier les résultats

```bash
STATE_MACHINE_ARN=$(aws cloudformation describe-stacks \
  --stack-name fsxn-agri-demo \
  --query "Stacks[0].Outputs[?OutputKey=='WorkflowStateMachineArn'].OutputValue" \
  --output text --region ap-northeast-1)

aws stepfunctions start-execution --state-machine-arn $STATE_MACHINE_ARN --region ap-northeast-1
```

---

## Liste de contrôle de vérification

| Élément vérifié | Résultat attendu |
|------------|--------------|
| Détection d'images | Les fichiers GeoTIFF/JPEG sont détectés |
| Analyse des anomalies de cultures | Les anomalies avec une confiance ≥ 0.70 sont classées |
| Position non vérifiée | Les images sans GPS deviennent "location-unverified" |
| Extraction de traçabilité | L'ID de lot, la date et l'origine sont extraits |
| Documents à faible confiance | Les documents < 0.80 deviennent "review-required" |
| Génération du rapport | Terminée en moins de 120 secondes |

---

## Nettoyage

```bash
aws cloudformation delete-stack --stack-name fsxn-agri-demo --region ap-northeast-1
```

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


![Step Functions Graph View (SUCCEEDED)](../../../../docs/screenshots/masked/uc21-demo/step-functions-graph-view.png)

## Guide de capture

### Préparation

```bash
# Créer le package Lambda
cd solutions/industry/agri-food-traceability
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

---

## Documentation associée

> En cas de problème de déploiement ou d'exécution, consultez le [guide de déploiement](../../../../docs/en/deployment-guide.md#troubleshooting) commun.
> Il recense les erreurs de déploiement courantes, ainsi que le symptôme « l'exécution réussit mais le résultat est vide », classés par symptôme.
