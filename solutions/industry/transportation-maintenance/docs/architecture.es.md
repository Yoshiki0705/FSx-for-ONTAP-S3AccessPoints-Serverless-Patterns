# UC22: Transporte y ferrocarril — Análisis de imágenes de inspección de equipos / Gestión de informes de mantenimiento — Arquitectura

🌐 **Language / 言語**: [日本語](architecture.md) | [English](architecture.en.md) | [한국어](architecture.ko.md) | [简体中文](architecture.zh-CN.md) | [繁體中文](architecture.zh-TW.md) | [Français](architecture.fr.md) | [Deutsch](architecture.de.md) | Español

## Architecture Diagram

```mermaid
flowchart TB
    subgraph INPUT["📥 Input — FSx for ONTAP"]
        DATA["Datos de infraestructura ferroviaria<br/>JPEG/PNG/TIFF (imágenes de inspección: vía, puentes, equipos de señalización)<br/>PDF/Excel (informes de mantenimiento)<br/>Organizados por ruta de inspección y fecha"]
    end

    subgraph S3AP["🔗 S3 Access Point"]
        ALIAS["S3 AP Alias<br/>ListObjectsV2 / GetObject"]
    end

    subgraph SFN["⚙️ Step Functions Workflow"]
        DISC["1⃣ Lambda Discovery<br/>• Se ejecuta dentro de la VPC<br/>• Detección de imágenes de inspección (por ruta y fecha)<br/>• Detección de informes de mantenimiento (PDF/Excel)<br/>• Generación del Manifest (clave, tamaño, última modificación)"]
        DD["2⃣ Lambda Deterioration Detector<br/>• Rekognition DetectLabels<br/>  - Umbral estándar: 80 %<br/>  - ⚠ Umbral crítico para la seguridad: 60 %<br/>(puentes, señales, juntas de carril)<br/>• Detección de indicadores de deterioro (grietas, óxido, desplazamiento)<br/>• Clasificación de gravedad con Bedrock<br/>(critical/major/minor/observation)<br/>• < 90 % → human_review_required: true<br/>• < 1024×768 → requires-reinspection"]
        ME["3⃣ Lambda Maintenance Extractor<br/>• Textract AnalyzeDocument (Cross-Region us-east-1)<br/>• Extracción del historial de reparaciones<br/>(fecha de instalación, fecha de la última reparación, antigüedad del componente, calendario de sustitución)<br/>• Extracción de entidades con Comprehend"]
        RL["4⃣ Lambda Report<br/>• Análisis de la tendencia de deterioro de 12 meses<br/>• Clasificación por prioridad de mantenimiento<br/>(por nivel de gravedad × antigüedad del componente)<br/>• CloudWatch EMF Metrics"]
    end

    subgraph OUTPUT["📤 Output"]
        TREND["reports/{date}/deterioration-trend.json<br/>Tendencia de deterioro de 12 meses"]
        PRIOR["reports/{date}/maintenance-priority.json<br/>Clasificación por prioridad de mantenimiento"]
        REVIEW["reports/{date}/human-review-queue.json<br/>Cola pendiente de revisión humana"]
        ERR["errors/{date}/"]
    end

    DATA --> ALIAS --> DISC
    DISC --> DD
    DISC --> ME
    DD --> RL
    ME --> RL
    RL --> TREND
    RL --> PRIOR
    RL --> REVIEW
    RL --> ERR
```

---

## Safety-Critical Design

### Arquitectura de doble umbral

```mermaid
graph TD
    IMG[Imagen de inspección] --> CAT{Determinar la categoría de infraestructura}
    CAT -->|Estándar| STD[Rekognition ≥ 80 %]
    CAT -->|Crítica para la seguridad<br/>puentes/señales/juntas de carril| SAFE[Rekognition ≥ 60 %]
    STD --> CLASS[Clasificación de gravedad con Bedrock]
    SAFE --> CLASS
    CLASS --> CONF{¿Confianza < 90 %?}
    CONF -->|Yes| HR[human_review_required: true]
    CONF -->|No| AUTO[Registro automático]
```

### Tratamiento de imágenes de baja resolución

- Resolución < 1024×768 píxeles: marcar como `requires-reinspection`
- Métricas de calidad registradas: resolución real, tamaño del archivo, resolución mínima necesaria para el análisis

---

## Key Design Decisions

1. **Doble umbral** — separa la sensibilidad de detección entre la infraestructura crítica para la seguridad (60 %) y la infraestructura estándar (80 %)
2. **Revisión humana obligatoria** — todas las detecciones inferiores al 90 % las revisa un ingeniero. Minimiza el riesgo de falsos negativos
3. **Análisis de tendencia de 12 meses** — la visualización de los patrones de deterioro a lo largo del tiempo apoya la planificación del mantenimiento preventivo
4. **Gravedad × antigüedad del componente** — evaluación en dos ejes para la clasificación por prioridad
5. **Textract Cross-Region** — se usa us-east-1 para analizar con precisión los informes de mantenimiento
6. **Aislamiento de errores** — el fallo de procesamiento de una imagen no detiene todo el lote

---

## AWS Services Used

| Servicio | Función |
|---------|------|
| FSx for ONTAP | Almacenamiento de imágenes de inspección e informes de mantenimiento |
| S3 Access Points | Acceso sin servidor a los volúmenes de ONTAP |
| Amazon Rekognition | Detección de indicadores de deterioro (doble umbral) |
| Amazon Bedrock | Clasificación de gravedad (4 niveles) |
| Amazon Textract | Análisis de informes de mantenimiento (Cross-Region us-east-1) |
| Amazon Comprehend | Extracción de entidades |
| Step Functions | Orquestación del flujo de trabajo |
| EventBridge Scheduler | Desencadenador diario |
| SNS | Notificación de alertas Critical |
| CloudWatch + X-Ray | Observabilidad |
