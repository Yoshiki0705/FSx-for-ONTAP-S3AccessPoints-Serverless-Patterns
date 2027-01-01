# Comparativa de integración CDN / edge — Distribución desde FSx for ONTAP S3 Access Points

🌐 **Language / 言語**: [日本語](cdn-comparison.md) | [English](cdn-comparison.en.md) | [한국어](cdn-comparison.ko.md) | [简体中文](cdn-comparison.zh-CN.md) | [繁體中文](cdn-comparison.zh-TW.md) | [Français](cdn-comparison.fr.md) | [Deutsch](cdn-comparison.de.md) | Español

## 0. Alcance

Referencia de viabilidad técnica para distribuir datos en los FSx for ONTAP S3 Access Points (S3 AP) a
través de una red CDN/edge. Este documento **no** clasifica proveedores, no compara precio/rendimiento ni
hace afirmaciones de marketing. Solo aborda **qué es técnicamente alcanzable, qué no lo es y qué requiere
verificación** frente a las restricciones del S3 AP de FSx for ONTAP. La selección del proveedor depende de
factores fuera de este alcance (contratos, SLA, operación, requisitos regionales) y es responsabilidad del cliente.

## 1. Restricciones del S3 AP que determinan el diseño de distribución

| Restricción | Detalle | Impacto en la distribución |
|-------------|---------|----------------------------|
| Block Public Access forzado (no desactivable) | Activado por defecto, inmutable | Sin origen público sin autenticación; se requiere auth de origen |
| Auth de origen es SigV4 (IAM) | Solicitudes evaluadas por IAM / política AP | El CDN debe firmar las solicitudes de origen con AWS SigV4 |
| Autorización en dos capas (AWS + ONTAP) | IAM y luego identidad de archivo ONTAP (UNIX UID / Windows AD) | Distribución limitada a lo que la identidad ONTAP puede leer |
| URL prefirmadas no admitidas | Oficialmente no soportadas | La auth por token de espectador no puede usar URL prefirmadas S3; usar tokens nativos del CDN |
| NetworkOrigin (Internet/VPC, inmutable) | El CDN accede desde red gestionada/externa | La integración CDN necesita **origen Internet** |
| Límite de tamaño de objeto 50 GB | Un único PUT limitado a 5 GB | Las reescrituras de más de 5 GB requieren multipart |

## 2. Mecanismos de integración (neutrales respecto al proveedor)
Las formas de conectar un S3 AP con una red de distribución se agrupan técnicamente en cuatro categorías.

### M1: Origin-pull SigV4 nativo (la CDN obtiene el S3 AP directamente)
```
Espectador → CDN Edge ──(firmado SigV4)──> S3 AP (Internet origin) → FSx for ONTAP
```

- Se aplica cuando la CDN **incorpora de serie** la firma de las solicitudes de origen con AWS SigV4 ante un fallo de caché.
- **Lo que es viable**: distribuir directamente los artefactos alojados en FSx for ONTAP, sin mover datos.
- **Lo que no es viable / requiere verificación**: un S3 AP usa un **direccionamiento distinto (el nombre de host `accesspoint alias`)**
  al de un bucket de S3 estándar. Si la implementación SigV4 de cada CDN firma correctamente la combinación de
  host de alias de AP + región + nombre de servicio `s3` **requiere verificación práctica**
  (la experiencia con buckets estándar no se traslada automáticamente a un AP).

### M2: Firma SigV4 mediante cómputo en el borde
```
Espectador → CDN Edge (firma SigV4 en Worker/Compute) → S3 AP → FSx for ONTAP
```

- Implementar SigV4 por cuenta propia en el entorno de ejecución del borde cuando la CDN no incluye firma de origen.
- **Lo que es viable**: el equivalente de M1 incluso en CDN sin firma de origen nativa, con control total de la lógica de firma.
- **Lo que no es viable / requiere verificación**: hay que mantener por cuenta propia la implementación de la firma, la gestión de claves
  y el diseño de la clave de caché. Cómo hacer llegar las credenciales de AWS al borde
  (evitar claves de larga duración, usar credenciales de corta duración) es un problema de diseño.

### M3: Publicación en un almacén compatible con S3 nativo de la CDN (push)
```
FSx for ONTAP ─(lectura S3 AP)→ procesamiento ─push→ almacén compatible con S3 del lado de la CDN → CDN Edge → Espectador
```

- Mantener FSx for ONTAP como maestro y escribir en el almacén de objetos de la CDN **solo los artefactos aprobados y transcodificados**.
- **Lo que es viable**: **evita** la cuestión de la autenticación de origen del S3 AP. Independiente de la CDN.
  El maestro y la capa de distribución pueden separarse físicamente.
- **Lo que no es viable / requiere verificación**: el almacén de distribución es una copia de FSx for ONTAP, por lo que hay que diseñar
  el retraso de replicación, la coherencia y la doble custodia. No es adecuado para una distribución con requisitos de tiempo real.

### M4: Proxy de firma SigV4 autogestionado como origen HTTP genérico
```
Espectador → CDN Edge → proxy de firma (añade SigV4) → S3 AP → FSx for ONTAP
```

- Incluso una CDN sin firma de origen SigV4 ni cómputo en el borde puede integrarse si se sitúa como origen
  un intermediario que firme (Lambda + Function URL / ALB, etc.).
- **Lo que es viable**: el equivalente de M1 en prácticamente cualquier CDN.
- **Lo que no es viable / requiere verificación**: el intermediario se convierte en un punto único de fallo y en un objetivo de escalado.
  El proxy necesita su propio diseño de disponibilidad.

> **Vale para todos los mecanismos**: no entregue URL prefirmadas de S3 a los espectadores. Se admiten desde la corrección de
> la documentación de 2026-09, pero la URL apunta directamente al punto de acceso; un espectador que la use
> elude la CDN, su caché y su autorización en el borde. Implemente la autenticación del espectador con el mecanismo
> nativo de tokens / URL firmadas de cada CDN.
> Además, como la distribución pública no pasa por las ACL NFS/SMB de ONTAP, **limite lo que distribuye a los artefactos aprobados** (véase la sección 4).

---

## 2.5 Consideraciones de rendimiento y caudal (diseño del almacenamiento)
La integración con una CDN afecta al diseño del caudal compartido de FSx for ONTAP. Hay que conocer las características de carga de lectura de cada mecanismo de distribución.

| Aspecto | ORIGIN_PULL (M1/M2/M4) | PUBLISH_PUSH (M3) |
|---------|------------------------|-------------------|
| Carga de lectura en FSx for ONTAP | En cada fallo de caché (continua) | Solo en la replicación inicial (nula en régimen estable) |
| Cache stampede | Las obtenciones simultáneas de origen pueden concentrarse en FSx for ONTAP | Absorbido por el almacén de distribución (independiente de FSx for ONTAP) |
| Competencia de ancho de banda con NFS/SMB de producción | Sí (S3 AP/NFS/SMB comparten caudal) | Solo durante la replicación inicial |
| Obtención parcial de medios grandes | Range GET eficaz (depende de la compatibilidad con Range de CDN→S3 AP) | Depende de la distribución Range del almacén |

### Lo que es viable / consideraciones de diseño (basado en hechos)
- El caudal aprovisionado de FSx for ONTAP se comparte entre NFS/SMB/S3 AP. Las obtenciones de origen de ORIGIN_PULL
  comparten ancho de banda con las cargas de producción, por lo que hay que **estimar la tasa de fallos de caché y las conexiones simultáneas**.
- **Origin Shield / TTL alto / caché por niveles** en la CDN pueden reducir el número de obtenciones de origen (función propia de cada CDN).
- Una opción es usar **FlexCache** para separar un volumen de caché de lectura de distribución de los volúmenes de producción
  (nativo de ONTAP; véase el conjunto de patrones de FlexCache). Es una decisión de diseño según requisitos y coste.
- PUBLISH_PUSH no genera lecturas en FSx for ONTAP durante la distribución en régimen estable tras la replicación inicial,
  por lo que el impacto en las cargas de producción es pequeño.

> Todos los valores cuantitativos dependen de la configuración de FSx for ONTAP (capacidad de caudal), del tamaño de los archivos y de la tasa de aciertos de caché;
> por ello, **las estimaciones de producción deben basarse en mediciones** (no presente orientaciones generales como cifras de un entorno concreto).

## 2.6 Consideraciones de coste (cualitativas)
| Mecanismo | Principales componentes de coste |
|-----------|---------------------------------|
| ORIGIN_PULL | Lecturas de FSx (parte de fallos de caché) + transferencia de datos saliente de AWS (S3 AP → CDN) + distribución por CDN |
| PUBLISH_PUSH | Almacenamiento del almacén de distribución (solo artefactos aprobados) + transferencia de la replicación inicial + distribución por CDN |

> Esto es una **relación cualitativa de componentes de coste**, no importes. Los costes reales dependen del volumen de tráfico,
> del tamaño de los objetos, de la tasa de aciertos de caché y de los precios vigentes de cada proveedor. Calcúlelos con previsiones
> de tráfico reales y los precios más recientes; no extrapole el coste de una ejecución de ejemplo a producción.

## 3. Soporte de mecanismos por red de distribución (basado en hechos)

○ = función nativa documentada / △ = condicional o autoimplementado / − = sin esa función / TBV = se requiere verificación específica del S3 AP.

| Red | M1 pull SigV4 nativo | M2 firma edge | M3 almacén S3-compatible propio | Token de espectador | TBV específico del S3 AP |
|-----|:---:|:---:|:---:|---|---|
| Amazon CloudFront | ○ OAC (SigV4) | △ Lambda@Edge / Functions | (a S3 estándar) | URL/Cookie firmadas de CloudFront | **Probado** (el tutorial oficial de AWS muestra S3 AP + OAC) |
| Akamai | ○ Cloud Access Manager (firma AWS) | △ EdgeWorkers | ○ NetStorage / Object Storage | Akamai Token Auth | Firma en host AP alias TBV |
| Fastly | ○ SigV4 a origen privado S3-compatible | △ Compute | ○ Fastly Object Storage | URL firmada de Fastly | SigV4 en AP alias TBV |
| Cloudflare | − (sin SigV4 nativo en el proxy) | ○ Firma SigV4 vía Workers | ○ R2 (S3-compatible) | URL firmada de Cloudflare | Firma con Workers + AP alias TBV |
| Bunny.net | △ Origin-pull S3 (tipo de origen AWS S3) | − | ○ Bunny Storage (API S3-compatible, beta) | Auth por token de Pull Zone | Firma en AP alias TBV |
| Google Cloud CDN / Media CDN | ○ Auth SigV4 de origen privado S3-compatible | △ Enrutamiento Media CDN | (GCS / cualquier S3-compatible) | URL/Cookie firmadas de Media CDN | Egress entre nubes + AP alias TBV |

### Mencionados pero no clasificados en la tabla
- **Azure Front Door / Azure CDN**: el mismo mecanismo (M1/M4) puede aplicarse; fuera del alcance principal; TBV.
- **Gcore**: almacenamiento de objetos S3-compatible + almacenamiento-como-origen (M3); fuera del alcance principal.
- **Edgio (antes Limelight / Edgecast)**: **servicio CDN cesado el 2025-01-15**; la mayoría de los activos
  adquiridos por Akamai. **No es una opción activa** — excluido.

> Las fuentes son docs públicas de proveedores (CloudFront OAC, Akamai Cloud Access Manager, orígenes
> privados S3-compatibles de Fastly, Cloudflare Workers/R2, Bunny Storage, Google Media CDN). Todas describen
> **buckets S3-compatibles estándar**; el comportamiento en el accesspoint alias del S3 AP de FSx for ONTAP es TBV.

## 4. Requisitos de seguridad fijos (independientes del mecanismo)

1. La distribución pública omite las ACL NFS/SMB — distribuir **solo renditions aprobadas**; nunca enrutar
   datos master controlados por ACL directamente a la capa de distribución.
2. Separar el master (controlado por ACL, sensible) de los artefactos de distribución (público/semipúblico).
   M3 hace natural esta separación.
3. Auth de espectador mediante tokens nativos del CDN (sin URL prefirmadas S3).
4. Credenciales de origen con mínimo privilegio; evitar claves de larga duración en el edge; preferir
   credenciales efímeras.
5. Logs de distribución: tratar la PII del espectador al reescribir los logs hacia FSx.
6. **Trazabilidad de aprobación**: registrar qué objeto se aprobó para distribución pública, por quién y
   cuándo. Los objetos sin aprobador registrado se **visibilizan** (`unrecorded`), no se bloquean en silencio.
7. **Residencia de datos / restricción geográfica**: los CDN distribuyen globalmente. Excluir los datos que
   no pueden salir de una región, o imponer geo-blocking; incluir comprobaciones de residencia en el proceso
   de aprobación.

### 4.1 Clasificación de evidencia
- **Evidencia pública**: capacidades de proveedores de la sección 3 — basadas en docs públicas,
  **dependientes del momento**, reverificar antes de adoptar.
- **Por verificar (este proyecto)**: comportamiento de la firma de origen SigV4 frente al accesspoint alias
  del S3 AP de FSx for ONTAP.

## 5. Resumen de viabilidad

| Pregunta | Respuesta |
|----------|-----------|
| ¿Exponer el S3 AP como origen CDN sin autenticación? | **No** (BPA forzado) |
| ¿Distribuir directamente desde el S3 AP vía CDN? | **Sí, condicionalmente** — M1/M2 con SigV4; la firma AP-alias es TBV |
| ¿Distribuir vía un CDN sin SigV4? | **Sí** — M3 (push) o M4 (proxy de firma) |
| ¿Usar URL prefirmadas S3 para los espectadores? | **No** — usar tokens nativos del CDN |
| ¿Imponer las ACL de ONTAP en el momento de la distribución? | **No** — garantizado vía "solo renditions aprobadas" + trazabilidad |
| ¿Primer paso de menor riesgo de verificación? | **M3 (push)** — evita la auth de origen, neutral, compatible con DemoMode |

> **Governance Caveat**: esta es información técnica de referencia. Las funciones de los proveedores cambian;
> reverifique con la documentación oficial más reciente antes de adoptar. La firma de origen SigV4 frente al
> accesspoint alias del S3 AP es un punto de verificación del proyecto (TBV). La selección del proveedor es
> decisión del cliente.
