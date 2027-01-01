# CDN-/Edge-Auslieferungsintegration im Vergleich — Auslieferung aus FSx for ONTAP S3 Access Points

🌐 **Language / 言語**: [日本語](cdn-comparison.md) | [English](cdn-comparison.en.md) | [한국어](cdn-comparison.ko.md) | [简体中文](cdn-comparison.zh-CN.md) | [繁體中文](cdn-comparison.zh-TW.md) | [Français](cdn-comparison.fr.md) | Deutsch | [Español](cdn-comparison.es.md)

## 0. Geltungsbereich

Eine Referenz zur technischen Machbarkeit der Auslieferung von Daten auf FSx for ONTAP
S3 Access Points (S3 AP) über ein CDN/Edge-Netzwerk. Dieses Dokument **bewertet keine** Anbieter, vergleicht
weder Preis noch Leistung und macht keine Marketingaussagen. Es behandelt ausschließlich, **was technisch
machbar ist, was nicht und was verifiziert werden muss** angesichts der Einschränkungen des FSx for ONTAP S3 AP.
Die Anbieterauswahl hängt von Faktoren außerhalb dieses Dokuments ab (Verträge, SLAs, Betrieb, regionale
Anforderungen) und liegt beim Kunden.

## 1. S3-AP-Einschränkungen, die das Auslieferungsdesign bestimmen

| Einschränkung | Detail | Auswirkung auf die Auslieferung |
|---------------|--------|---------------------------------|
| Block Public Access erzwungen (nicht deaktivierbar) | Standardmäßig an, unveränderlich | Kein unauthentifizierter öffentlicher Origin; Origin-Auth erforderlich |
| Origin-Auth ist SigV4 (IAM) | Anfragen durch IAM / AP-Policy bewertet | CDN muss Origin-Anfragen mit AWS SigV4 signieren |
| Zweistufige Autorisierung (AWS + ONTAP) | IAM, dann ONTAP-Dateiidentität (UNIX UID / Windows AD) | Auslieferung auf das beschränkt, was die ONTAP-Identität lesen kann |
| Presigned URLs unterstützt (korrigiert 2026-09) | Durch die öffentliche Dokumentation gedeckt | Für Zuschauer dennoch CDN-native Tokens: eine Presigned URL adressiert den Access Point direkt und umgeht damit das CDN |
| NetworkOrigin (Internet/VPC, unveränderlich) | CDN greift aus managed/externem Netzwerk zu | CDN-Integration benötigt **Internet-Origin** |
| Objektgrößenlimit 50 GB | Einzelnes PUT auf 5 GB begrenzt | Rückschreibvorgänge über 5 GB benötigen Multipart |

## 2. Integrationsmechanismen (anbieterneutral)
Die Wege, einen S3 AP mit einem Auslieferungsnetzwerk zu verbinden, lassen sich technisch in vier Kategorien einteilen.

### M1: Natives SigV4-Origin-Pull (das CDN ruft den S3 AP direkt ab)
```
Betrachter → CDN Edge ──(SigV4-signiert)──> S3 AP (Internet origin) → FSx for ONTAP
```

- Gilt, wenn das CDN die Signierung von Origin-Anfragen mit AWS SigV4 bei einem Cache-Miss **integriert mitbringt**.
- **Machbar**: Artefakte auf FSx for ONTAP direkt ausliefern, ohne Daten zu verschieben.
- **Nicht machbar / zu prüfen**: Ein S3 AP verwendet eine **andere Adressierung (den Hostnamen `accesspoint alias`)**
  als ein Standard-S3-Bucket. Ob die SigV4-Implementierung des jeweiligen CDN für die Kombination aus
  AP-Alias-Host + Region + Dienstname `s3` korrekt signiert, **erfordert eine praktische Überprüfung**
  (Erfahrungen mit Standard-Buckets übertragen sich nicht automatisch auf einen AP).

### M2: SigV4-Signierung über Edge-Compute
```
Betrachter → CDN Edge (SigV4-Signierung in Worker/Compute) → S3 AP → FSx for ONTAP
```

- SigV4 selbst in der Edge-Laufzeitumgebung implementieren, wenn das CDN keine integrierte Origin-Signierung hat.
- **Machbar**: das Äquivalent zu M1 auch bei CDNs ohne native Origin-Signierung, mit voller Kontrolle über die Signierlogik.
- **Nicht machbar / zu prüfen**: Signierimplementierung, Schlüsselverwaltung und Cache-Key-Design müssen selbst gepflegt werden.
  Wie AWS-Anmeldedaten an den Edge gelangen (langlebige Schlüssel vermeiden, kurzlebige Anmeldedaten nutzen),
  ist eine Designfrage.

### M3: Veröffentlichung in einen CDN-nativen S3-kompatiblen Speicher (Push)
```
FSx for ONTAP ─(S3-AP-Lesen)→ Verarbeitung ─push→ S3-kompatibler Speicher auf CDN-Seite → CDN Edge → Betrachter
```

- FSx for ONTAP bleibt der Master; in den Objektspeicher des CDN werden **nur die freigegebenen, transkodierten Artefakte** geschrieben.
- **Machbar**: **umgeht** die Frage der Origin-Authentifizierung des S3 AP. CDN-unabhängig.
  Master und Auslieferungsebene können physisch getrennt werden.
- **Nicht machbar / zu prüfen**: Der Auslieferungsspeicher ist eine Kopie von FSx for ONTAP; Replikationsverzug,
  Konsistenz und doppelte Aufbewahrung müssen entworfen werden. Nicht geeignet für Auslieferung mit Echtzeitanforderungen.

### M4: Selbst verwalteter SigV4-Signierproxy als generischer HTTP-Origin
```
Betrachter → CDN Edge → Signierproxy (fügt SigV4 hinzu) → S3 AP → FSx for ONTAP
```

- Auch ein CDN ohne SigV4-Origin-Signierung und ohne Edge-Compute lässt sich integrieren, wenn eine signierende
  Zwischenschicht (Lambda + Function URL / ALB usw.) als Origin dient.
- **Machbar**: das Äquivalent zu M1 auf nahezu jedem CDN.
- **Nicht machbar / zu prüfen**: Die Zwischenschicht wird zum Single Point of Failure und zum Skalierungsziel.
  Der Proxy braucht ein eigenes Verfügbarkeitsdesign.

> **Gilt für jeden Mechanismus**: S3-Presigned-URLs nicht an Betrachter weitergeben. Sie werden seit der
> Dokumentationskorrektur von 2026-09 unterstützt, aber die URL adressiert den Access Point direkt; ein Betrachter,
> der sie verwendet, umgeht das CDN, dessen Cache und die Edge-Autorisierung. Die Betrachter-Authentifizierung
> mit dem nativen Token- / Signed-URL-Mechanismus des jeweiligen CDN umsetzen.
> Da die öffentliche Auslieferung nicht über ONTAP-NFS/SMB-ACLs läuft, **nur freigegebene Artefakte ausliefern** (siehe Abschnitt 4).

---

## 2.5 Überlegungen zu Leistung und Durchsatz (Speicherdesign)
Die CDN-Integration beeinflusst das Design des gemeinsam genutzten Durchsatzes von FSx for ONTAP. Die Leselastmerkmale jedes Auslieferungsmechanismus müssen bekannt sein.

| Aspekt | ORIGIN_PULL (M1/M2/M4) | PUBLISH_PUSH (M3) |
|--------|------------------------|-------------------|
| Leselast auf FSx for ONTAP | Bei jedem Cache-Miss (dauerhaft) | Nur bei der Erstreplikation (im Beharrungszustand null) |
| Cache Stampede | Gleichzeitige Origin-Abrufe können sich auf FSx for ONTAP konzentrieren | Vom Auslieferungsspeicher aufgefangen (unabhängig von FSx for ONTAP) |
| Bandbreitenkonkurrenz mit produktivem NFS/SMB | Ja (S3 AP/NFS/SMB teilen sich den Durchsatz) | Nur bei der Erstreplikation |
| Teilabruf großer Medien | Range GET wirksam (abhängig von der Range-Unterstützung CDN→S3 AP) | Abhängig von der Range-Auslieferung des Speichers |

### Was machbar ist / Designüberlegungen (faktenbasiert)
- Der bereitgestellte Durchsatz von FSx for ONTAP wird von NFS/SMB/S3 AP gemeinsam genutzt. Origin-Abrufe bei ORIGIN_PULL
  teilen sich die Bandbreite mit produktiven Workloads; daher sind **Cache-Miss-Rate und gleichzeitige Verbindungen abzuschätzen**.
- **Origin Shield / hohe TTL / gestuftes Caching** auf CDN-Seite können die Zahl der Origin-Abrufe senken (Funktion des jeweiligen CDN).
- Eine Option ist **FlexCache**, um ein Cache-Volume für Auslieferungslesezugriffe von den Produktiv-Volumes zu trennen
  (ONTAP-nativ; Details im FlexCache-Muster-Set). Das ist eine Designentscheidung nach Anforderungen und Kosten.
- PUBLISH_PUSH erzeugt nach der Erstreplikation in der Auslieferung im Beharrungszustand keine Lesezugriffe auf FSx for ONTAP;
  die Auswirkung auf produktive Workloads ist daher gering.

> Alle quantitativen Werte hängen von der FSx-for-ONTAP-Konfiguration (Durchsatzkapazität), der Dateigröße und der Cache-Trefferquote ab;
> **Produktionsschätzungen müssen daher auf Messungen beruhen** (allgemeine Hinweise nicht als Zahlen für eine konkrete Umgebung darstellen).

## 2.6 Kostenüberlegungen (qualitativ)
| Mechanismus | Wesentliche Kostenfaktoren |
|-------------|---------------------------|
| ORIGIN_PULL | FSx-Lesezugriffe (Anteil der Cache-Misses) + AWS-Datenübertragung nach außen (S3 AP → CDN) + CDN-Auslieferung |
| PUBLISH_PUSH | Speicher des Auslieferungsspeichers (nur freigegebene Artefakte) + Übertragung der Erstreplikation + CDN-Auslieferung |

> Dies ist eine **qualitative Aufstellung der Kostenfaktoren**, keine Beträge. Die tatsächlichen Kosten hängen von Verkehrsvolumen,
> Objektgrößen, Cache-Trefferquoten und den aktuellen Preisen des jeweiligen Anbieters ab. Mit realen Verkehrsprognosen und aktuellen
> Preisen berechnen; Kosten eines Beispieldurchlaufs nicht auf die Produktion hochrechnen.

## 3. Mechanismus-Unterstützung je Auslieferungsnetzwerk (faktenbasiert)

○ = dokumentierte native Funktion / △ = bedingt oder selbst implementiert / − = keine solche Funktion / TBV = S3-AP-spezifische Verifizierung erforderlich.

| Netzwerk | M1 natives SigV4-Pull | M2 Edge-Signierung | M3 eigener S3-kompatibler Speicher | Zuschauer-Token | S3-AP-spezifisches TBV |
|----------|:---:|:---:|:---:|---|---|
| Amazon CloudFront | ○ OAC (SigV4) | △ Lambda@Edge / Functions | (zu Standard-S3) | CloudFront signierte URL/Cookie | **Erprobt** (offizielles AWS-Tutorial zeigt S3 AP + OAC) |
| Akamai | ○ Cloud Access Manager (AWS-Signierung) | △ EdgeWorkers | ○ NetStorage / Object Storage | Akamai Token Auth | Signierung auf AP-alias-Host TBV |
| Fastly | ○ SigV4 zu S3-kompatiblem privaten Origin | △ Compute | ○ Fastly Object Storage | Fastly signierte URL | SigV4 auf AP alias TBV |
| Cloudflare | − (kein natives SigV4 am Proxy) | ○ SigV4-Signierung via Workers | ○ R2 (S3-kompatibel) | Cloudflare signierte URL | Workers-Signierung + AP alias TBV |
| Bunny.net | △ S3-Origin-Pull (AWS-S3-Origin-Typ) | − | ○ Bunny Storage (S3-kompatible API, beta) | Pull-Zone-Token-Auth | Signierung auf AP alias TBV |
| Google Cloud CDN / Media CDN | ○ SigV4-Auth für privaten S3-kompatiblen Origin | △ Media-CDN-Routing | (GCS / beliebig S3-kompatibel) | Media CDN signierte URL/Cookie | Cross-Cloud-Egress + AP alias TBV |

### Erwähnt, aber nicht in der Tabelle eingestuft
- **Azure Front Door / Azure CDN**: derselbe Mechanismus (M1/M4) kann zutreffen; außerhalb des
  Hauptbereichs; TBV.
- **Gcore**: S3-kompatibler Objektspeicher + Speicher-als-Origin (M3); außerhalb des Hauptbereichs.
- **Edgio (ehemals Limelight / Edgecast)**: **CDN-Dienst zum 2025-01-15 eingestellt**; die meisten Assets von
  Akamai übernommen. **Keine aktive Option** — ausgeschlossen.

> Quellen sind öffentliche Anbieterdokumente (CloudFront OAC, Akamai Cloud Access Manager, Fastly
> S3-kompatible private Origins, Cloudflare Workers/R2, Bunny Storage, Google Media CDN). Alle beschreiben
> **Standard-S3-kompatible Buckets**; das Verhalten am accesspoint alias des FSx for ONTAP S3 AP ist TBV.

## 4. Feste Sicherheitsanforderungen (mechanismusunabhängig)

1. Öffentliche Auslieferung umgeht NFS/SMB-ACLs — **nur freigegebene Renditions** ausliefern;
   ACL-kontrollierte Masterdaten niemals direkt in die Auslieferungsschicht leiten.
2. Master (ACL-kontrolliert, sensibel) von Auslieferungsartefakten (öffentlich/halböffentlich) trennen.
   M3 macht diese Trennung natürlich.
3. Zuschauer-Auth über CDN-native Token-Mechanismen (keine S3-Presigned-URLs an Zuschauer: sie umgehen das CDN).
4. Origin-Anmeldedaten mit minimalen Rechten; keine Langzeitschlüssel an der Edge; kurzlebige Anmeldedaten bevorzugen.
5. Auslieferungslogs: Zuschauer-PII beim Zurückschreiben der Logs nach FSx berücksichtigen.
6. **Freigabe-Nachvollziehbarkeit**: erfassen, welches Objekt von wem und wann für die öffentliche
   Auslieferung freigegeben wurde. Objekte ohne erfassten Freigeber werden **sichtbar gemacht**
   (`unrecorded`), nicht stillschweigend blockiert.
7. **Datenresidenz / Geo-Beschränkung**: CDNs liefern global aus. Daten, die eine Region nicht verlassen
   dürfen, ausschließen oder Geo-Blocking erzwingen; Residenzprüfungen in den Freigabeprozess aufnehmen.

### 4.1 Evidenzklassifizierung
- **Öffentliche Evidenz**: Anbieterfähigkeiten in Abschnitt 3 — basierend auf öffentlichen Dokumenten,
  **zeitabhängig**, vor Einführung erneut prüfen.
- **Zu verifizieren (dieses Projekt)**: Verhalten der SigV4-Origin-Signierung am accesspoint alias des
  FSx for ONTAP S3 AP.

## 5. Machbarkeitszusammenfassung

| Frage | Antwort |
|-------|---------|
| S3 AP als unauthentifizierten CDN-Origin freigeben? | **Nein** (BPA erzwungen) |
| Direkt vom S3 AP über ein CDN ausliefern? | **Ja, bedingt** — M1/M2 mit SigV4; AP-alias-Signierung ist TBV |
| Über ein CDN ohne SigV4 ausliefern? | **Ja** — M3 (Push) oder M4 (Signierungsproxy) |
| S3-Presigned-URLs für Zuschauer nutzen? | **Nein** — sie umgehen das CDN. CDN-native Tokens verwenden |
| ONTAP-ACLs zur Auslieferungszeit erzwingen? | **Nein** — über „nur freigegebene Renditions" + Nachvollziehbarkeit sichergestellt |
| Erster Schritt mit geringstem Verifizierungsrisiko? | **M3 (Push)** — vermeidet Origin-Auth, anbieterneutral, DemoMode-freundlich |

> **Governance Caveat**: Dies sind technische Referenzinformationen. Anbieterfunktionen ändern sich; vor der
> Einführung mit den aktuellsten offiziellen Dokumenten erneut prüfen. Die SigV4-Origin-Signierung am
> accesspoint alias des S3 AP ist ein Projektverifizierungspunkt (TBV). Die Anbieterauswahl liegt beim Kunden.
