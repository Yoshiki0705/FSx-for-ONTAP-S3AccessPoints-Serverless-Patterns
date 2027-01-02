# Administration et archives publiques — Workflow de réponse FOIA et de caviardage des PII Demo Guide

🌐 **Language / 言語**: [日本語](demo-guide.md) | [English](demo-guide.en.md) | [한국어](demo-guide.ko.md) | [简体中文](demo-guide.zh-CN.md) | [繁體中文](demo-guide.zh-TW.md) | Français | [Deutsch](demo-guide.de.md) | [Español](demo-guide.es.md)

## Executive Summary

Avec la numérisation de la gestion des archives publiques des collectivités et des administrations, terminer la détection et le caviardage des PII dans le délai légal des demandes FOIA (accès à l'information), soit 20 jours ouvrés, est devenu une lourde charge. Cette démo utilise un pipeline sans serveur qui combine l'OCR de Textract, la détection de PII de Comprehend et la classification de documents de Bedrock pour automatiser en quelques minutes un caviardage qui prenait des heures à la main. Un FSx for ONTAP S3 AP donne un accès zero-copy au stockage de fichiers existant, et les durées de conservation NARA GRS sont gérées automatiquement.

## Target Audience & Persona

| Élément | Détails |
|------|------|
| **ID du cas d'usage** | UC16 |
| **Secteur** | Administration et gestion des archives publiques |
| **Persona principal** | Responsable FOIA d'une administration / responsable de la gestion des archives publiques |
| **Rôle** | Répondre aux demandes FOIA, gérer la classification, la conservation et le caviardage des archives publiques |
| **Problème** | La détection et le caviardage des PII sont manuels, ce qui rend difficile le respect du délai légal |
| **Résultat attendu** | La détection et le caviardage automatiques des PII par IA ramènent le traitement de plusieurs heures à quelques minutes et respectent le délai légal |
| **Niveau technique** | Maîtrise des systèmes de gestion documentaire, niveau débutant à intermédiaire en technologies cloud |

## Demo Scenario

```mermaid
graph LR
    A[Archives publiques PDF/images] --> B[FSx for ONTAP S3 AP]
    B --> C[Workflow Step Functions]
    C --> D[OCR<br/>Textract]
    D --> E[Classification<br/>Comprehend/Bedrock]
    E --> F[PII Detection<br/>Comprehend]
    F --> G[Redaction<br/>caviardage]
    G --> H[Index Generation<br/>OpenSearch]
    C --> I[FOIA Deadline<br/>DynamoDB + SNS]
    G --> J[Compartiment S3 de sortie]
    I --> K[Notification de rappel]
```

**Vue d'ensemble du workflow** :

1. Placer les archives publiques (PDF/images) sur le volume FSx for ONTAP (accès via le S3 AP)
2. Extraire le texte par OCR avec Textract
3. Classer les documents avec Comprehend / Bedrock (détermination du niveau de confidentialité)
4. Détecter les entités PII (informations personnelles) avec Comprehend
5. Caviarder automatiquement les PII détectées (ne conserver que le hachage et le décalage)
6. Générer l'index dans OpenSearch (facultatif)
7. Gestion des délais FOIA + notification de rappel SNS

## Procédure pas à pas de déploiement et de vérification

### Step 1 : Vérifier les prérequis

Vérifiez que l'environnement suivant est en place :

- Compte AWS, région ap-northeast-1
- FSx for ONTAP + S3 Access Point déjà configurés
- Déployer `government-archives/template-deploy.yaml` (maîtriser les coûts avec `OpenSearchMode=none`)
- AWS CLI v2 installé
- Autorisations IAM appropriées (CloudFormation, Step Functions, S3, Lambda, Textract, Comprehend, Bedrock)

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
cd fsxn-s3ap-serverless-patterns/solutions/industry/government-archives
```

### Step 3 : Placer les données d'exemple pour le test

```bash
# Téléverser un PDF d'exemple (contenant des informations confidentielles)
aws s3 cp sample-foia-request.pdf \
  s3://<s3-ap-arn>/archives/2026/05/req-001.pdf
```

### Step 4 : Build et déploiement SAM

```bash
# Prérequis : AWS SAM CLI est nécessaire. sam build empaquette automatiquement le code et la couche partagée.
sam build

sam deploy \
  --stack-name fsxn-uc16-demo \
  --parameter-overrides \
    S3AccessPointAlias=<your-ap-ext-s3alias> \
    VpcId=<vpc-id> \
    PrivateSubnetIds=<subnet-ids> \
    NotificationEmail=ops@example.com \
    OpenSearchMode=none \
  --capabilities CAPABILITY_NAMED_IAM \
  --resolve-s3 \
  --region ap-northeast-1
```

Le déploiement prend environ 5 minutes. Vérifiez dans la console CloudFormation que l'état de la pile devient `CREATE_COMPLETE`.

### Step 5 : Exécuter le workflow manuellement

```bash
# Exécuter Step Functions
aws stepfunctions start-execution \
  --state-machine-arn <uc16-StateMachineArn> \
  --input '{"opensearch_enabled": "none"}'
```

Tester le suivi des délais FOIA :

```bash
# Enregistrer une demande FOIA
aws dynamodb put-item \
  --table-name <fsxn-uc16-demo>-foia-requests \
  --item '{
    "request_id": {"S": "REQ-001"},
    "status": {"S": "PENDING"},
    "deadline": {"S": "2026-05-25"},
    "requester": {"S": "jane@example.com"}
  }'

# Exécuter manuellement la Lambda FOIA Deadline
aws lambda invoke \
  --function-name <fsxn-uc16-demo>-foia-deadline \
  --payload '{}' \
  response.json && cat response.json
```

Vérifier l'e-mail de notification SNS.

### Step 6 : Vérifier les résultats en sortie

```bash
# Résultat du texte OCR
aws s3 ls s3://<output-bucket>/ocr-results/

# Résultat de la classification du document
aws s3 ls s3://<output-bucket>/classifications/

# Résultat de la détection de PII
aws s3 ls s3://<output-bucket>/pii-entities/

# Texte caviardé
aws s3 ls s3://<output-bucket>/redacted/

# Métadonnées de caviardage (sidecar)
aws s3 ls s3://<output-bucket>/redaction-metadata/
```

Structure de sortie :
- `ocr-results/archives/2026/05/req-001.pdf.txt` (texte brut)
- `classifications/archives/2026/05/req-001.pdf.json` (résultat de classification)
- `pii-entities/archives/2026/05/req-001.pdf.json` (détection de PII)
- `redacted/archives/2026/05/req-001.pdf.txt` (version caviardée)
- `redaction-metadata/archives/2026/05/req-001.pdf.json`（sidecar）

## Liste de contrôle de vérification

| # | Élément vérifié | Résultat attendu | Méthode de vérification |
|---|----------|----------|----------|
| 1 | Création de la pile CloudFormation | `CREATE_COMPLETE` | Console AWS |
| 2 | Exécution de Step Functions | `SUCCEEDED` | Historique d'exécution |
| 3 | Extraction du texte OCR | .txt sous `ocr-results/` | Compartiment S3 |
| 4 | Classification des documents | JSON sous `classifications/` | Compartiment S3 |
| 5 | Détection de PII | JSON sous `pii-entities/` | Compartiment S3 |
| 6 | Caviardage | Texte caviardé sous `redacted/` | Compartiment S3 |
| 7 | Gestion des délais FOIA | Un enregistrement est ajouté dans DynamoDB | Console DynamoDB |
| 8 | Notification de rappel | E-mail SNS reçu | Vérifier l'e-mail |

## Questions fréquentes

**Q. Peut-on répondre à la loi japonaise sur l'accès à l'information (30 jours) ?**
R. Oui, en modifiant `REMINDER_DAYS_BEFORE` et les 20 jours ouvrés codés en dur (jours fériés fédéraux américains → jours fériés japonais).

**Q. Où est stockée la PII d'origine ?**
R. Nulle part. `pii-entities/*.json` ne contient que des hachages SHA-256, et `redaction-metadata/*.json` que des hachages et des décalages. La restauration exige de relancer le traitement à partir du texte d'origine.

**Q. Comment réduire le coût d'OpenSearch Serverless ?**
R. Le minimum de 2 OCU coûte environ 350 $ par mois. Il est recommandé de l'arrêter hors production.
R. Le désactiver avec `OpenSearchMode=none`, ou le limiter à environ 25 $ par mois avec `OpenSearchMode=managed` + `t3.small.search × 1`.

**Q. Quelle est la voie pour activer OpenSearch ?**
R. `OpenSearchMode=serverless` permet une recherche complète. Pour les exigences FedRAMP High, la migration vers GovCloud est recommandée.

**Q. Comment s'articule-t-il avec les agents Bedrock ?**
R. Étape suivante : la génération de réponses FOIA interactives avec un agent Bedrock est prévue.

## Dépannage

| Symptôme | Cause | Solution |
|------|------|--------|
| Textract renvoie `UnsupportedDocumentException` | Format de fichier non pris en charge | Seuls PDF, PNG, JPEG et TIFF sont pris en charge. Vérifier le format du fichier |
| Comprehend renvoie `TextSizeLimitExceededException` | Le texte dépasse 100KB | Découper le texte avant traitement, ou utiliser l'API par lots de Comprehend |
| `AccessDenied` depuis le S3 AP | Format d'ARN erroné dans la politique IAM | Utiliser le format `arn:aws:s3:{region}:{account}:accesspoint/{name}/object/*` |
| La Lambda FOIA Deadline échoue | Le nom de la table DynamoDB ne correspond pas | Utiliser le nom exact de la table indiqué dans les sorties de la pile |
| Erreur de connexion à OpenSearch | Exécution avec `OpenSearchMode=none` | Les étapes liées à OpenSearch sont ignorées par conception. Redéployer avec `serverless` |
| Aucune notification SNS n'arrive | L'abonnement par e-mail n'est pas confirmé | Approuver l'e-mail de confirmation de l'abonnement SNS |
| Erreur Textract Cross-Region | API absente de Textract dans ap-northeast-1 | Certaines API de Textract sont routées vers us-east-1 (comportement prévu) |

> En cas de problème de déploiement ou d'exécution, consultez le [guide de déploiement](../../../../docs/en/deployment-guide.md#troubleshooting) commun.
> Il recense les erreurs de déploiement courantes, ainsi que le symptôme « l'exécution réussit mais le résultat est vide », classés par symptôme.

---

## Destination de sortie : sélectionnable avec OutputDestination (Pattern B)

UC16 government-archives prend en charge le paramètre `OutputDestination` depuis la mise à jour du 2026-05-11
(voir `docs/output-destination-patterns.md`).

**Charges de travail ciblées** : texte OCR / classification de documents / détection de PII / caviardage / documents en amont d'OpenSearch

**Deux modes** :

### STANDARD_S3 (par défaut, comme auparavant)
Crée un nouveau compartiment S3 (`${AWS::StackName}-output-${AWS::AccountId}`)
et y écrit les livrables d'IA. Seul le manifest de la Lambda Discovery est écrit dans le S3 Access Point
(comme auparavant).

```bash
# Prérequis : AWS SAM CLI est nécessaire. sam build empaquette automatiquement le code et la couche partagée.
sam build

sam deploy \
  --stack-name fsxn-government-archives-demo \
  --parameter-overrides \
    OutputDestination=STANDARD_S3 \
    ... (autres paramètres obligatoires)
```

### FSXN_S3AP (pattern « no data movement »)
Réécrit le texte OCR, les résultats de classification, les résultats de détection de PII, les documents caviardés et les métadonnées de caviardage via le FSx for ONTAP S3 Access Point
sur le **même volume FSx for ONTAP** que les documents d'origine.
Les responsables des archives peuvent consulter directement les livrables d'IA dans leur structure de répertoires SMB/NFS existante.
Aucun compartiment S3 standard n'est créé.

```bash
sam deploy \
  --stack-name fsxn-government-archives-demo \
  --parameter-overrides \
    OutputDestination=FSXN_S3AP \
    OutputS3APPrefix=ai-outputs/ \
    S3AccessPointName=eda-demo-s3ap \
    ... (autres paramètres obligatoires)
```

**Relecture dans la chaîne** :

UC16 est une chaîne dans laquelle chaque Lambda suivante relit la sortie de l'étape précédente (OCR → Classification →
EntityExtraction → Redaction → IndexGeneration) ; elle relit donc depuis la même destination que celle d'écriture
avec `get_bytes/get_text/get_json` de `shared/output_writer.py`.
Ainsi, la relecture depuis le FSx for ONTAP S3 Access Point fonctionne aussi
avec `OutputDestination=FSXN_S3AP`, et toute la chaîne s'exécute sur une destination cohérente.

**Remarques** :

- Il est vivement recommandé de renseigner `S3AccessPointName` (IAM autorise à la fois la forme Alias et la forme ARN)
- La taille d'objet maximale est de 50 GB (spécification AWS). Un PutObject unique va jusqu'à 5 GB ; au-delà, un téléversement multipart est obligatoire
- La Lambda ComplianceCheck n'utilise que DynamoDB et n'est donc pas affectée par `OutputDestination`
- La Lambda FoiaDeadlineReminder n'utilise que DynamoDB + SNS et n'est donc pas affectée
- L'index OpenSearch est géré séparément par le paramètre `OpenSearchMode` (indépendant de `OutputDestination`)
- Pour les contraintes issues de la spécification AWS, voir
  [le README du projet](../README.fr.md)
  et [`docs/output-destination-patterns.md`](../../../../docs/output-destination-patterns.md)

---

## Nettoyage

Une fois la démo terminée, supprimez les ressources avec les étapes suivantes :

```bash
# Supprimer la pile CloudFormation
aws cloudformation delete-stack \
  --stack-name fsxn-uc16-demo \
  --region ap-northeast-1

# Attendre la fin de la suppression
aws cloudformation wait stack-delete-complete \
  --stack-name fsxn-uc16-demo \
  --region ap-northeast-1

# Supprimer manuellement le compartiment S3 de sortie (s'il n'est pas vide)
aws s3 rb s3://fsxn-uc16-demo-output-<account-id> --force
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

![Step Functions Graph view（SUCCEEDED）](../../../../docs/screenshots/masked/uc16-demo/step-functions-graph-succeeded.png)

![Compartiment S3 de sortie](../../../../docs/screenshots/masked/uc16-demo/s3-output-bucket.png)

![Table DynamoDB retention](../../../../docs/screenshots/masked/uc16-demo/dynamodb-retention-table.png)

### Écrans UI/UX cibles pour une nouvelle vérification (liste de captures recommandée)

- Compartiment S3 de sortie (ocr-results/, classified/, redacted/, compliance/)
- Aperçu JSON du résultat OCR de Textract (Cross-Region us-east-1)
- Aperçu d'un document caviardé (Redaction)
- Table DynamoDB retention (gestion des délais FOIA)
- E-mail de notification SNS de rappel FOIA
- Index OpenSearch (résultat d'IndexGeneration, lorsque OpenSearchMode est activé)
- Livrables d'IA sur le volume FSx for ONTAP (en mode FSXN_S3AP)

### Guide de capture

1. **Préparation** :
   - Vérifier les prérequis avec `bash scripts/verify_phase7_prerequisites.sh` (présence du VPC/S3 AP communs)
   - Empaqueter la Lambda avec `UC=government-archives bash scripts/package_generic_uc.sh`
   - Déployer avec `bash scripts/deploy_generic_ucs.sh UC16`

2. **Placer les données d'exemple** :
   - Téléverser des PDF/images d'exemple sous le préfixe `archives/` via l'alias du S3 AP
   - Démarrer Step Functions `fsxn-government-archives-demo-workflow` (entrée `{}`)

3. **Capture** (fermer CloudShell et le terminal, masquer en noir le nom d'utilisateur en haut à droite du navigateur) :
   - Vue d'ensemble du compartiment S3 de sortie `fsxn-government-archives-demo-output-<account>`
   - Aperçu du JSON de sortie de chaque étape OCR / Classification / Redaction
   - Liste des éléments de la table DynamoDB retention
   - E-mail SNS de rappel FOIA

4. **Masquage** :
   - Masquer automatiquement avec `python3 scripts/mask_uc_demos.py government-archives-demo`
   - Ajouter des masques si nécessaire en suivant `docs/screenshots/MASK_GUIDE.md`

5. **Nettoyage** :
   - Supprimer avec `bash scripts/cleanup_generic_ucs.sh UC16`
   - La libération des ENI de la Lambda en VPC prend 15 à 30 minutes (spécification AWS)
