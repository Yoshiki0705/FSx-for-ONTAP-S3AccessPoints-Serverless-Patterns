# Comparatif d'intégration CDN / edge — Diffusion depuis FSx for ONTAP S3 Access Points

🌐 **Language / 言語**: [日本語](cdn-comparison.md) | [English](cdn-comparison.en.md) | [한국어](cdn-comparison.ko.md) | [简体中文](cdn-comparison.zh-CN.md) | [繁體中文](cdn-comparison.zh-TW.md) | Français | [Deutsch](cdn-comparison.de.md) | [Español](cdn-comparison.es.md)

## 0. Portée

Référence de faisabilité technique pour diffuser des données présentes sur les FSx for ONTAP
S3 Access Points (S3 AP) via un réseau CDN/edge. Ce document **ne** classe **pas** les fournisseurs, ne
compare ni prix ni performances et ne formule aucune affirmation marketing. Il traite uniquement de **ce
qui est techniquement réalisable, ce qui ne l'est pas et ce qui doit être vérifié** au regard des
contraintes du S3 AP FSx for ONTAP. Le choix du fournisseur dépend d'éléments hors périmètre (contrats, SLA,
exploitation, exigences régionales) et relève du client.

## 1. Contraintes du S3 AP qui déterminent la conception de la diffusion

| Contrainte | Détail | Impact sur la diffusion |
|------------|--------|-------------------------|
| Block Public Access imposé (non désactivable) | Activé par défaut, immuable | Pas d'origine publique non authentifiée ; auth d'origine requise |
| Auth d'origine en SigV4 (IAM) | Requêtes évaluées par IAM / politique AP | Le CDN doit signer les requêtes d'origine en AWS SigV4 |
| Autorisation à deux niveaux (AWS + ONTAP) | IAM puis identité de fichier ONTAP (UNIX UID / Windows AD) | Diffusion limitée à ce que l'identité ONTAP peut lire |
| URL présignées non prises en charge | Officiellement non supportées | L'auth par jeton spectateur ne peut pas utiliser les URL présignées S3 ; utiliser les jetons natifs du CDN |
| NetworkOrigin (Internet/VPC, immuable) | Le CDN accède depuis un réseau managé/externe | L'intégration CDN nécessite une **origine Internet** |
| PutObject max 5 Go | Limite d'un PUT unique | Les réécritures volumineuses nécessitent le multipart |

## 2. Mécanismes d'intégration (neutres vis-à-vis du fournisseur)
Les façons de relier un S3 AP à un réseau de diffusion se répartissent en quatre catégories techniques.

### M1 : Origin-pull SigV4 natif (le CDN récupère directement le S3 AP)
```
Spectateur → CDN Edge ──(signé SigV4)──> S3 AP (Internet origin) → FSx for ONTAP
```

- S'applique lorsque le CDN **intègre nativement** la signature des requêtes d'origine avec AWS SigV4 lors d'un échec de cache.
- **Réalisable** : diffuser directement les livrables hébergés sur FSx for ONTAP, sans déplacer les données.
- **Non réalisable / à vérifier** : un S3 AP utilise un **adressage différent (nom d'hôte `accesspoint alias`)**
  de celui d'un compartiment S3 standard. Savoir si l'implémentation SigV4 de chaque CDN signe correctement
  la combinaison hôte d'alias AP + région + nom de service `s3` **exige une vérification sur banc réel**
  (les résultats obtenus avec des compartiments standard ne se transposent pas automatiquement à un AP).

### M2 : Signature SigV4 via le calcul en périphérie
```
Spectateur → CDN Edge (signature SigV4 dans un Worker/Compute) → S3 AP → FSx for ONTAP
```

- Implémenter soi-même SigV4 dans l'environnement d'exécution en périphérie lorsque le CDN n'a pas de signature d'origine native.
- **Réalisable** : l'équivalent de M1 même sur des CDN sans signature d'origine native, avec un contrôle total de la logique de signature.
- **Non réalisable / à vérifier** : il faut maintenir soi-même l'implémentation de la signature, la gestion des clés
  et la conception de la clé de cache. La manière de fournir les identifiants AWS à la périphérie
  (éviter les clés à long terme, utiliser des identifiants de courte durée) est un problème de conception.

### M3 : Publication vers un stockage compatible S3 natif du CDN (push)
```
FSx for ONTAP ─(lecture S3 AP)→ traitement ─push→ stockage compatible S3 côté CDN → CDN Edge → Spectateur
```

- Conserver FSx for ONTAP comme référence et n'écrire dans le stockage d'objets du CDN **que les livrables approuvés et transcodés**.
- **Réalisable** : **évite** la question de l'authentification d'origine du S3 AP. Indépendant du CDN.
  La référence et la couche de diffusion peuvent être séparées physiquement.
- **Non réalisable / à vérifier** : le stockage de diffusion est une copie de FSx for ONTAP ; le délai de réplication,
  la cohérence et la double conservation doivent être conçus. Ne convient pas à une diffusion soumise à des exigences de temps réel.

### M4 : Proxy de signature SigV4 autogéré servant d'origine HTTP générique
```
Spectateur → CDN Edge → proxy de signature (ajoute SigV4) → S3 AP → FSx for ONTAP
```

- Même un CDN dépourvu de signature d'origine SigV4 et de calcul en périphérie peut s'intégrer si l'on place
  en origine un intermédiaire qui signe (Lambda + Function URL / ALB, etc.).
- **Réalisable** : l'équivalent de M1 sur presque tous les CDN.
- **Non réalisable / à vérifier** : l'intermédiaire devient un point de défaillance unique et une cible de mise à l'échelle.
  Le proxy nécessite sa propre conception de disponibilité.

> **Valable pour tous les mécanismes** : ne remettez pas d'URL présignées S3 aux spectateurs. Elles sont prises en charge
> depuis la correction de documentation de 2026-09, mais l'URL cible directement le point d'accès ; un spectateur qui
> l'utilise contourne le CDN, son cache et son autorisation en périphérie. Mettez en œuvre l'authentification des spectateurs
> avec le mécanisme de jetons / URL signées natif de chaque CDN.
> De plus, la diffusion publique ne passe pas par les ACL NFS/SMB d'ONTAP : **limitez ce que vous diffusez aux livrables approuvés** (voir section 4).

---

## 2.5 Considérations de performance et de débit (conception du stockage)
L'intégration d'un CDN influe sur la conception du débit partagé de FSx for ONTAP. Il faut comprendre les caractéristiques de charge en lecture de chaque mécanisme de diffusion.

| Aspect | ORIGIN_PULL (M1/M2/M4) | PUBLISH_PUSH (M3) |
|--------|------------------------|-------------------|
| Charge en lecture sur FSx for ONTAP | À chaque échec de cache (continue) | Uniquement lors de la réplication initiale (nulle en régime établi) |
| Cache stampede | Des récupérations d'origine simultanées peuvent se concentrer sur FSx for ONTAP | Absorbé par le stockage de diffusion (indépendant de FSx for ONTAP) |
| Contention de bande passante avec le NFS/SMB de production | Oui (S3 AP/NFS/SMB partagent le débit) | Uniquement pendant la réplication initiale |
| Récupération partielle de médias volumineux | Range GET efficace (dépend de la prise en charge de Range du CDN vers le S3 AP) | Dépend de la diffusion Range du stockage |

### Ce qui est réalisable / considérations de conception (factuel)
- Le débit provisionné de FSx for ONTAP est partagé entre NFS/SMB/S3 AP. Les récupérations d'origine d'ORIGIN_PULL
  se partagent la bande passante avec les charges de production : il faut donc **estimer le taux d'échec de cache et le nombre de connexions simultanées**.
- **Origin Shield / TTL élevé / cache hiérarchique** côté CDN peuvent réduire le nombre de récupérations d'origine (fonctions propres à chaque CDN).
- Une option consiste à utiliser **FlexCache** pour séparer un volume de cache dédié à la lecture de diffusion des volumes de production
  (natif ONTAP ; voir l'ensemble de patterns FlexCache). C'est une décision de conception fondée sur les exigences et le coût.
- PUBLISH_PUSH ne génère aucune lecture sur FSx for ONTAP pendant la diffusion en régime établi après la réplication initiale ;
  l'impact sur les charges de production est donc faible.

> Toutes les valeurs quantitatives dépendent de la configuration de FSx for ONTAP (capacité de débit), de la taille des fichiers et du taux de réussite du cache ;
> **les estimations de production doivent donc reposer sur des mesures** (ne présentez pas des généralités comme des chiffres propres à un environnement).

## 2.6 Considérations de coût (qualitatif)
| Mécanisme | Principaux éléments de coût |
|-----------|----------------------------|
| ORIGIN_PULL | Lectures FSx (part des échecs de cache) + transfert de données sortant AWS (S3 AP → CDN) + diffusion CDN |
| PUBLISH_PUSH | Stockage du magasin de diffusion (livrables approuvés uniquement) + transfert de la réplication initiale + diffusion CDN |

> Il s'agit d'une **présentation qualitative des éléments de coût**, pas de montants. Les coûts réels dépendent du volume de trafic,
> de la taille des objets, du taux de réussite du cache et des tarifs en vigueur de chaque fournisseur. Calculez-les avec des prévisions
> de trafic réelles et les derniers tarifs ; n'extrapolez pas le coût d'une exécution d'exemple à la production.

## 3. Prise en charge des mécanismes par réseau de diffusion (factuel)

○ = fonctionnalité native documentée / △ = conditionnel ou auto-implémenté / − = pas de telle fonctionnalité / TBV = vérification propre au S3 AP nécessaire.

| Réseau | M1 pull SigV4 natif | M2 signature edge | M3 stockage S3-compatible propre | Jeton spectateur | TBV propre au S3 AP |
|--------|:---:|:---:|:---:|---|---|
| Amazon CloudFront | ○ OAC (SigV4) | △ Lambda@Edge / Functions | (vers S3 standard) | URL/Cookie signés CloudFront | **Avéré** (le tutoriel officiel AWS montre S3 AP + OAC) |
| Akamai | ○ Cloud Access Manager (signature AWS) | △ EdgeWorkers | ○ NetStorage / Object Storage | Akamai Token Auth | Signature sur l'hôte AP alias TBV |
| Fastly | ○ SigV4 vers origine privée S3-compatible | △ Compute | ○ Fastly Object Storage | URL signée Fastly | SigV4 sur AP alias TBV |
| Cloudflare | − (pas de SigV4 natif au proxy) | ○ Signature SigV4 via Workers | ○ R2 (S3-compatible) | URL signée Cloudflare | Signature Workers + AP alias TBV |
| Bunny.net | △ Origin-pull S3 (type d'origine AWS S3) | − | ○ Bunny Storage (API S3-compatible, beta) | Auth par jeton Pull Zone | Signature sur AP alias TBV |
| Google Cloud CDN / Media CDN | ○ Auth SigV4 d'origine S3-compatible privée | △ Routage Media CDN | (GCS / tout S3-compatible) | URL/Cookie signés Media CDN | Egress cross-cloud + AP alias TBV |

### Mentionnés mais non classés dans le tableau
- **Azure Front Door / Azure CDN** : le même mécanisme (M1/M4) peut s'appliquer ; hors périmètre principal ; TBV.
- **Gcore** : stockage objet S3-compatible + stockage-comme-origine (M3) ; hors périmètre principal.
- **Edgio (ex-Limelight / Edgecast)** : **service CDN arrêté le 2025-01-15** ; la plupart des actifs acquis
  par Akamai. **Pas une option active** — exclu.

> Les sources sont les docs publiques des fournisseurs (CloudFront OAC, Akamai Cloud Access Manager,
> origines privées S3-compatibles Fastly, Cloudflare Workers/R2, Bunny Storage, Google Media CDN). Toutes
> décrivent des **buckets S3-compatibles standard** ; le comportement sur l'accesspoint alias du S3 AP
> FSx for ONTAP est TBV.

## 4. Exigences de sécurité fixes (indépendantes du mécanisme)

1. La diffusion publique contourne les ACL NFS/SMB — ne diffuser **que les rendus approuvés** ; ne jamais
   router des données master contrôlées par ACL directement vers la couche de diffusion.
2. Séparer le master (contrôlé par ACL, sensible) des artefacts de diffusion (public/semi-public). M3 rend
   cette séparation naturelle.
3. Auth spectateur via les jetons natifs du CDN (pas d'URL présignées S3).
4. Identifiants d'origine à moindre privilège ; éviter les clés longue durée à l'edge ; préférer des
   identifiants éphémères.
5. Logs de diffusion : traiter les PII spectateur lors de la réécriture des logs vers FSx.
6. **Traçabilité d'approbation** : enregistrer quel objet a été approuvé pour la diffusion publique, par qui
   et quand. Les objets sans approbateur enregistré sont **rendus visibles** (`unrecorded`), non bloqués
   silencieusement.
7. **Résidence des données / restriction géographique** : les CDN diffusent mondialement. Exclure les données
   qui ne peuvent pas quitter une région, ou imposer le geo-blocking ; inclure des contrôles de résidence
   dans le processus d'approbation.

### 4.1 Classification des preuves
- **Preuve publique** : capacités des fournisseurs de la section 3 — basées sur des docs publiques,
  **dépendantes du moment**, à revérifier avant adoption.
- **À vérifier (ce projet)** : comportement de la signature d'origine SigV4 sur l'accesspoint alias du
  S3 AP FSx for ONTAP.

## 5. Synthèse de faisabilité

| Question | Réponse |
|----------|---------|
| Exposer le S3 AP comme origine CDN non authentifiée ? | **Non** (BPA imposé) |
| Diffuser directement depuis le S3 AP via un CDN ? | **Oui, sous conditions** — M1/M2 avec SigV4 ; la signature AP-alias est TBV |
| Diffuser via un CDN sans SigV4 ? | **Oui** — M3 (push) ou M4 (proxy de signature) |
| Utiliser des URL présignées S3 pour les spectateurs ? | **Non** — utiliser les jetons natifs du CDN |
| Imposer les ACL ONTAP au moment de la diffusion ? | **Non** — assuré via « rendus approuvés uniquement » + traçabilité |
| Première étape au risque de vérification le plus faible ? | **M3 (push)** — évite l'auth d'origine, neutre, compatible DemoMode |

> **Governance Caveat** : informations techniques de référence. Les fonctionnalités des fournisseurs
> évoluent ; revérifier avec les docs officielles les plus récentes avant adoption. La signature d'origine
> SigV4 sur l'accesspoint alias du S3 AP est un point de vérification du projet (TBV). Le choix du
> fournisseur relève du client.
