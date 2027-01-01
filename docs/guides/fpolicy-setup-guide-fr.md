# Guide de configuration de FPolicy

🌐 **Language / 言語**: [日本語](fpolicy-setup-guide.md) | [English](fpolicy-setup-guide-en.md) | [한국어](fpolicy-setup-guide-ko.md) | [简体中文](fpolicy-setup-guide-zh-CN.md) | [繁體中文](fpolicy-setup-guide-zh-TW.md) | Français | [Deutsch](fpolicy-setup-guide-de.md) | [Español](fpolicy-setup-guide-es.md)

**Phase 10 — Intégration événementielle ONTAP FPolicy**

## Vue d'ensemble

Ce guide décrit la procédure de configuration permettant, grâce à la fonction FPolicy de FSx for ONTAP,
de transmettre les événements d'opérations sur fichiers
vers des services AWS (SQS → EventBridge → Step Functions).

## Prérequis

### Côté AWS
- La pile `shared/cfn/fpolicy-ingestion.yaml` est déployée
- La pile `shared/cfn/fpolicy-routing.yaml` est déployée
- L'URL de la file SQS Ingestion Queue a été obtenue
- L'ARN de la Lambda FPolicy Engine a été obtenu

### Côté ONTAP
- Le système de fichiers FSx for ONTAP est créé
- Le SVM (Storage Virtual Machine) est configuré
- L'accès avec des droits d'administrateur est possible

## Architecture

```
ONTAP SVM (opérations sur fichiers)
  → FPolicy Engine (serveur externe / Lambda)
    → SQS Ingestion Queue
      → SQS → EventBridge Bridge Lambda
        → EventBridge Custom Bus
          → EventBridge Rule propre à chaque UC
            → Step Functions
```

## Procédure de configuration d'ONTAP FPolicy

### Step 1 : Enregistrer le moteur externe FPolicy

```bash
# Enregistrer le moteur externe avec l'ONTAP CLI (format recommandé pour ONTAP 9.11+)
# Note : le préfixe `vserver` est déconseillé mais reste rétrocompatible
# Indiquer la Function URL de la Lambda FPolicy Engine ou le point de terminaison ALB

fpolicy policy external-engine create \
  -vserver <svm_name> \
  -engine-name fpolicy-aws-engine \
  -primary-servers <fpolicy_engine_endpoint_ip> \
  -port 9898 \
  -extern-engine-type asynchronous \
  -ssl-option no-auth
```

**Description des paramètres :**
- `-vserver` : nom du SVM
- `-engine-name` : nom d'identification du moteur (libre)
- `-primary-servers` : IP du point de terminaison du FPolicy Engine
- `-port` : port d'écoute du FPolicy Engine
- `-extern-engine-type` : `asynchronous` (mode asynchrone = notification seule, sans blocage)
- `-ssl-option` : paramètre SSL (`server-auth` recommandé en production)

### Step 2 : Définir les événements FPolicy

```bash
# Définir les opérations sur fichiers à surveiller
fpolicy policy event create \
  -vserver <svm_name> \
  -event-name fpolicy-file-events \
  -protocol cifs \
  -file-operations create,write,delete,rename \
  -filters first-write
```

**Description des paramètres :**
- `-event-name` : nom de la définition d'événement
- `-protocol` : protocole surveillé (`cifs` = SMB, `nfsv3`, `nfsv4`)
- `-file-operations` : opérations surveillées
- `-filters` : `first-write` = notifier uniquement la première écriture (réduit les doublons)

### Step 3 : Créer la politique FPolicy

```bash
# Créer la politique FPolicy
fpolicy policy create \
  -vserver <svm_name> \
  -policy-name fpolicy-aws-notify \
  -events fpolicy-file-events \
  -engine fpolicy-aws-engine \
  -is-mandatory false
```

**Description des paramètres :**
- `-policy-name` : nom de la politique
- `-events` : définition d'événement créée au Step 2
- `-engine` : moteur externe créé au Step 1
- `-is-mandatory` : `false` = autoriser les opérations sur fichiers même si la connexion au moteur échoue

### Step 4 : Activer la politique FPolicy

```bash
# Activer la politique (priorité 1 = priorité la plus élevée)
fpolicy enable \
  -vserver <svm_name> \
  -policy-name fpolicy-aws-notify \
  -sequence-number 1
```

### Step 5 : Définir le périmètre (facultatif)

```bash
# Pour ne surveiller que certains volumes/répertoires
fpolicy policy scope create \
  -vserver <svm_name> \
  -policy-name fpolicy-aws-notify \
  -volumes-to-include vol1,vol2 \
  -export-policies-to-include default
```

## Vérification du fonctionnement

### Vérifier l'état de la connexion FPolicy

```bash
# Vérifier l'état de la connexion du moteur FPolicy
fpolicy show-engine \
  -vserver <svm_name> \
  -engine-name fpolicy-aws-engine

# Vérifier l'état de la politique FPolicy
fpolicy show \
  -vserver <svm_name>
```

### Créer un fichier de test

```bash
# Créer un fichier de test via SMB/NFS
echo "test" > /mnt/fsxn/vol1/products/test-fpolicy.txt

# Vérifier qu'un message est arrivé dans la file SQS
aws sqs get-queue-attributes \
  --queue-url <ingestion_queue_url> \
  --attribute-names ApproximateNumberOfMessages
```

### Vérifier les événements EventBridge

```bash
# Consulter les journaux de la Lambda Bridge dans CloudWatch Logs
aws logs filter-log-events \
  --log-group-name /aws/lambda/fsxn-fpolicy-bridge-<stack_name> \
  --start-time $(date -d '5 minutes ago' +%s000)
```

## Dépannage

### Problème 1 : le moteur FPolicy ne se connecte pas

**Symptôme** : état `disconnected` dans `fpolicy show-engine`

**Causes et remèdes :**
1. Vérifier que le Security Group autorise le trafic entrant sur le port 9898
2. Vérifier que l'IP du point de terminaison du FPolicy Engine est correcte
3. Vérifier que la Lambda FPolicy Engine ou la tâche ECS est démarrée

### Problème 2 : les événements n'arrivent pas dans SQS

**Symptôme** : la file SQS reste vide après des opérations sur fichiers

**Causes et remèdes :**
1. Vérifier que la politique FPolicy est activée (`fpolicy show`)
2. Vérifier que le volume cible est inclus dans le périmètre
3. Rechercher des erreurs dans CloudWatch Logs de la Lambda FPolicy Engine
4. Vérifier que `-is-mandatory false` est défini (avec true, un échec de connexion bloque les opérations sur fichiers)

### Problème 3 : échec de validation du schéma

**Symptôme** : des messages s'accumulent dans la DLQ

**Causes et remèdes :**
1. Examiner le champ `validation_errors` des messages de la DLQ
2. Examiner la logique de conversion d'événements du FPolicy Engine
3. Vérifier la cohérence avec le JSON Schema (`shared/schemas/fpolicy-event-schema.json`)

### Problème 4 : la règle EventBridge ne correspond pas

**Symptôme** : SQS → EventBridge réussit, mais Step Functions ne démarre pas

**Causes et remèdes :**
1. Vérifier le motif de la règle EventBridge (préfixe de chemin de fichier, extension)
2. Vérifier dans CloudTrail l'état de livraison de l'événement EventBridge
3. Vérifier que le rôle d'exécution de Step Functions dispose de l'autorisation `states:StartExecution`

## Considérations de sécurité

### Paramètres recommandés en production

1. **SSL/TLS** : activer la communication chiffrée avec `-ssl-option server-auth`
2. **Isolation réseau** : placer le FPolicy Engine dans un Private Subnet
3. **Moindre privilège IAM** : n'autoriser la Lambda FPolicy Engine qu'à envoyer vers SQS
4. **Surveillance de la DLQ** : définir une alarme sur le nombre de messages de la DLQ
5. **Rétention des journaux** : définir la durée de rétention de CloudWatch Logs (30 jours recommandés)

### Précautions pour le packaging Lambda (enseignements du déploiement de la Phase 10)

1. **Version de jsonschema** : utiliser `4.17.x`. La version `4.18+` dépend de `rpds-py` et pose des problèmes de compatibilité des binaires natifs dans un environnement Lambda ARM64
2. **Emplacement du fichier de schéma** : placer `fpolicy-event-schema.json` dans le même répertoire que `handler.py`
3. **Variable d'environnement SCHEMA_PATH** : indiquer `fpolicy-event-schema.json` (chemin relatif) dans les variables d'environnement de la Lambda
4. **Script de packaging** : utiliser `scripts/package_fpolicy_lambdas.sh` pour obtenir un build reproductible
5. **Guard Hook** : `Resource: "*"` enfreint les règles Guard. Utiliser le format `arn:aws:cloudwatch:${Region}:${AccountId}:*`

### Limites d'EventBridge Archive

Une ressource EventBridge Archive peut échouer à la PropertyValidation de CloudFormation.
Si une Archive est nécessaire, la créer manuellement en dehors de la pile principale ou l'ajouter par une mise à jour de pile.

### Enseignements du déploiement du FPolicy Server (ECS Fargate)

#### Problème de connexion FPolicy via NLB (important)

**Résultat de la vérification : avec ONTAP FPolicy, la poignée de main n'a pas abouti via le relais TCP d'un NLB.**

- Le NLB établit la connexion TCP, mais la poignée de main FPolicy NEGO_REQ/RESP n'aboutit pas
- La cause présumée est l'interaction entre la gestion de session external-engine d'ONTAP FPolicy et le chemin cible NLB/Fargate (conservation de l'IP source, interférence des contrôles d'état, sémantique de réutilisation des connexions, etc.)
- Il s'agit d'une observation faite dans cet environnement de vérification, et non d'une limite générale du NLB
- Indiquer à l'external-engine d'ONTAP **l'IP privée directe de la tâche Fargate**
- Le NLB ne sert qu'aux contrôles d'état et à la découverte de services

#### Conditions d'exploitation de Fargate Direct IP

- Conception reposant sur `DesiredCount=1` (la Lambda IP Updater enregistre dans ONTAP l'IP d'une seule tâche)
- ONTAP initie la connexion TCP ; il faut donc autoriser **inbound TCP 9898** dans le Security Group
- Avec `is-mandatory: false`, les événements sont abandonnés pendant que le serveur est déconnecté (les opérations sur fichiers continuent)
- Si aucune perte d'événement n'est acceptable, envisager ONTAP Persistent Store (9.14.1+)
- La Lambda IP Updater détecte les ECS Task State Change et met à jour automatiquement via l'API REST ONTAP

#### Paramètres de délai d'attente

- Définir `conn.settimeout` du serveur à **300 secondes ou plus**
- La valeur par défaut de `keep_alive_interval` d'ONTAP est de 2 minutes (120 secondes)
- Si le délai est inférieur ou égal à keep_alive_interval, la connexion est coupée avant la réception de KEEP_ALIVE

#### Exigences en matière de VPC Endpoints

ECS Fargate (Private Subnet) requiert obligatoirement les VPC Endpoints suivants :

| Endpoint | Type | Usage |
|----------|------|------|
| `com.amazonaws.<region>.ecr.dkr` | Interface | Récupération des images de conteneur |
| `com.amazonaws.<region>.ecr.api` | Interface | Obtention du jeton d'authentification ECR |
| `com.amazonaws.<region>.s3` | Gateway | Couches d'image ECR (via S3) |
| `com.amazonaws.<region>.logs` | Interface | Sortie vers CloudWatch Logs |
| `com.amazonaws.<region>.sts` | Interface | Authentification du rôle IAM |
| `com.amazonaws.<region>.sqs` | Interface | Envoi de messages SQS (mode realtime) |

#### Configuration du Security Group

```
FPolicy Server SG:
  Inbound: TCP 9898 from 10.0.0.0/8 (VPC CIDR — NLB health check + ONTAP data LIF)
  Outbound: TCP 443 to 0.0.0.0/0 (via VPC Endpoints)

VPC Endpoint SG (default SG):
  Inbound: TCP 443 from 10.0.0.0/16 (l'ensemble du CIDR du VPC)
```

#### Configuration des événements NFSv3

Les événements FPolicy doivent être créés par protocole :

```bash
# Pour CIFS (SMB)
fpolicy policy event create \
  -vserver SVM_NAME -event-name fpolicy_cifs_events \
  -protocol cifs -file-operations create,write,delete,rename

# Pour NFSv3 (créé comme un événement distinct)
fpolicy policy event create \
  -vserver SVM_NAME -event-name fpolicy_nfs_events \
  -protocol nfsv3 -file-operations create,write,delete,rename

# Associer les deux événements à la politique
# REST API: {"events": [{"name": "fpolicy_cifs_events"}, {"name": "fpolicy_nfs_events"}]}
```

## Procédure de test SMB (CIFS) (Active Directory requis)

### Prérequis (compléments pour SMB)

- AWS Managed Microsoft AD (ou Self-Managed AD)
- Le SVM FSx for ONTAP a rejoint le domaine AD (**la configuration AD doit être incluse à la création du SVM**)
- Un partage CIFS est créé

### Procédure de construction de l'environnement SMB

```bash
# 1. Créer AWS Managed Microsoft AD (20 à 30 min)
aws ds create-microsoft-ad \
  --name fpolicy.local --short-name FPOLICY \
  --password '<AD_PASSWORD>' \
  --vpc-settings VpcId=<VPC>,SubnetIds=<SUBNET1>,<SUBNET2> \
  --edition Standard --region ap-northeast-1

# 2. Créer le SVM FSx for ONTAP (avec jonction AD)
# Important : on ne peut pas ajouter CIFS après coup à un SVM existant réservé à NFS (contrainte de FSx for ONTAP)
aws fsx create-storage-virtual-machine \
  --file-system-id <FS_ID> --name FPolicySMB \
  --active-directory-configuration \
    'NetBiosName=FPOLSMB,SelfManagedActiveDirectoryConfiguration={DomainName=fpolicy.local,UserName=Admin,Password=<AD_PASSWORD>,DnsIps=[<AD_DNS1>,<AD_DNS2>],OrganizationalUnitDistinguishedName="OU=Computers,OU=fpolicy,DC=fpolicy,DC=local"}' \
  --root-volume-security-style NTFS

# 3. Créer le volume (style de sécurité NTFS)
aws fsx create-volume --volume-type ONTAP --name smb_test_vol \
  --ontap-configuration '{
    "JunctionPath": "/smb_test",
    "StorageVirtualMachineId": "<SVM_ID>",
    "SizeInMegabytes": 1024,
    "SecurityStyle": "NTFS"
  }'

# 4. Créer le partage CIFS (API REST ONTAP)
curl -sk -u fsxadmin:<PASS> -X POST \
  'https://<MGMT_IP>/api/protocols/cifs/shares' \
  -H 'Content-Type: application/json' \
  -d '{"svm":{"uuid":"<SVM_UUID>"},"name":"smb_test","path":"/smb_test"}'

# 5. Configuration FPolicy (événements CIFS)
# Engine : utiliser le même fpolicy_aws_engine
# Event: protocol=cifs, file_operations=create,write,delete,rename
# Policy : même configuration

# 6. Test SMB
smbclient //<SVM_IP>/smb_test -U 'FPOLICY\Admin%<AD_PASSWORD>' \
  --option='client min protocol=SMB2' \
  -c 'put /tmp/test.txt SMB-FPOLICY-TEST.txt'

# 7. Vérification de SQS
aws sqs receive-message --queue-url <QUEUE_URL> --max-number-of-messages 5
```

### Précautions propres à SMB

- **La configuration AD est obligatoire à la création du SVM** : avec FSx for ONTAP, on ne peut pas ajouter le protocole CIFS après coup à un SVM existant réservé à NFS
- **Spécification de l'OU** : avec AWS Managed AD, utiliser `OU=Computers,OU=<domain>,DC=<domain>,DC=local`
- **Port SMB 445** : ouvert uniquement si le SVM inclut le protocole CIFS
- **Authentification** : s'authentifier avec un utilisateur AD (`DOMAIN\username`). L'authentification SMB n'est pas possible avec `fsxadmin`

---

## Documents associés

- [README événementiel (démarrage rapide)](../event-driven/README.md)
- [Conception de l'architecture événementielle](../event-driven/architecture-design.md)
- [Référence de configuration de FPolicy](../event-driven/fpolicy-configuration-reference.md)
- [Architecture de déploiement du FPolicy Server](../event-driven/fpolicy-server-deployment-architecture.md)
- [Guide de migration](../event-driven/migration-guide.md)
- [Documentation ONTAP FPolicy](https://docs.netapp.com/us-en/ontap/nas-audit/fpolicy-config-types-concept.html)
- [FSx for ONTAP FPolicy](https://docs.aws.amazon.com/fsx/latest/ONTAPGuide/file-access-auditing.html)

---

## Procédure de vérification E2E (accès depuis le VPC requis)

Les étapes suivantes doivent être exécutées depuis une instance EC2 située dans le VPC.

### Prérequis

- Accès SSH possible à une instance EC2 dans le VPC
- Accès SSH possible au point de terminaison de gestion du SVM FSx for ONTAP (<SVM_MGMT_IP>)
- Mot de passe de fsxadmin connu

### Step 1 : Vérifier l'IP privée du NLB

```bash
aws ec2 describe-network-interfaces \
  --filters "Name=description,Values=ELB net/fp-nlb-fsxn-fp-srv/*" \
  --query 'NetworkInterfaces[*].PrivateIpAddress' --output text
```

### Step 2 : Configuration d'ONTAP FPolicy (CLI de gestion du SVM)

```bash
# Connexion SSH du EC2 au SVM FSx for ONTAP
ssh fsxadmin@<SVM_MGMT_IP>

# Créer le moteur externe
fpolicy policy external-engine create \
  -vserver FSxN_OnPre \
  -engine-name fpolicy_aws_engine \
  -primary-servers <NLB_PRIVATE_IP> \
  -port 9898 \
  -extern-engine-type asynchronous

# Définir l'événement
fpolicy policy event create \
  -vserver FSxN_OnPre \
  -event-name fpolicy_file_events \
  -protocol cifs \
  -file-operations create,write,delete,rename

# Créer la politique
fpolicy policy create \
  -vserver FSxN_OnPre \
  -policy-name fpolicy_aws \
  -events fpolicy_file_events \
  -engine fpolicy_aws_engine \
  -is-mandatory false

# Définir le périmètre
fpolicy policy scope create \
  -vserver FSxN_OnPre \
  -policy-name fpolicy_aws \
  -volumes-to-include "*"

# Activer
fpolicy enable \
  -vserver FSxN_OnPre \
  -policy-name fpolicy_aws \
  -sequence-number 1

# Vérifier la connexion
fpolicy show-engine -vserver FSxN_OnPre
```

### Step 3 : Créer un fichier de test

```bash
# Monter en NFSv4.1 (recommandé)
# Important : vers=4 négocie NFSv4.2, que FPolicy ne prend pas en charge
sudo mount -t nfs -o vers=4.1 <SVM_IP>:/vol1 /mnt/fsxn

# Créer le fichier de test
echo "fpolicy e2e test $(date)" > /mnt/fsxn/test-fpolicy-event.txt
```

### Step 4 : Vérifier les journaux du FPolicy Server

```bash
aws logs filter-log-events \
  --log-group-name "/ecs/fsxn-fpolicy-server-fsxn-fp-srv" \
  --start-time $(python3 -c "import time; print(int((time.time()-60)*1000))") \
  --region ap-northeast-1 \
  --query 'events[*].message' --output text
```

Journaux attendus :
```
[Handshake] Policy=fpolicy_aws | Session=...
[Event] /vol1/test-fpolicy-event.txt
[SQS] Sent: /vol1/test-fpolicy-event.txt (create)
```

### Step 5 : Vérifier les messages SQS

```bash
aws sqs receive-message \
  --queue-url "https://sqs.${AWS_REGION}.amazonaws.com/${AWS_ACCOUNT_ID}/fsxn-fpolicy-ingestion-<STACK_NAME>" \
  --max-number-of-messages 5 \
  --region ${AWS_REGION}
```

### Step 6 : Vérifier les événements EventBridge

Vérifier que les événements arrivent sur le bus personnalisé EventBridge `fsxn-fpolicy-events`.
Pour cela, créer une règle CloudWatch Logs de test.
