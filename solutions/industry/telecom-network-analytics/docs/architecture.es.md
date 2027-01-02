# UC18: Telecomunicaciones / Análisis de red — Detección de anomalías en CDR y registros de red, informes de cumplimiento

🌐 **Language / 言語**: [日本語](architecture.md) | [English](architecture.en.md) | [한국어](architecture.ko.md) | [简体中文](architecture.zh-CN.md) | [繁體中文](architecture.zh-TW.md) | [Français](architecture.fr.md) | [Deutsch](architecture.de.md) | Español

## End-to-End Architecture (Input → Output)

---

## Architecture Diagram

```mermaid
flowchart TB
    subgraph INPUT["📥 Input — FSx for ONTAP"]
        DATA["Datos de telecomunicaciones<br/>.csv/.asn1/.parquet (archivos CDR)<br/>syslog / traps SNMP (registros de equipos de red)"]
    end

    subgraph S3AP["🔗 S3 Access Point"]
        ALIAS["S3 AP Alias<br/>ListObjectsV2 / GetObject"]
    end

    subgraph TRIGGER["⏰ Trigger"]
        EB["EventBridge Scheduler<br/>cron(0 0 * * ? *) — todos los días a las 00:00 UTC"]
    end

    subgraph SFN["⚙️ Step Functions Workflow"]
        DISC["1⃣ Lambda Discovery<br/>• Se ejecuta dentro de la VPC<br/>• Detección de archivos CDR/syslog<br/>• Aplicación de filtros de sufijo<br/>• Generación del Manifest"]
        CA["2⃣ Lambda CDR Analyzer<br/>• Obtención de CDR a través del S3 AP<br/>• Extracción de metadatos de llamadas<br/>(ID del llamante, ID del receptor, duración de la llamada, marca de tiempo, ID de la estación base)<br/>• Consultas de estadísticas de tráfico con Athena<br/>(volumen de llamadas por franja horaria, duración media de las llamadas, pico de conexiones simultáneas)"]
        LA["3⃣ Lambda Log Analyzer<br/>• Análisis de Syslog RFC 5424<br/>• Análisis de traps SNMP<br/>• Detección de fallos de equipos<br/>(link-down, errores de hardware, caídas de procesos)<br/>• Detección de superación del umbral de capacidad (80 % por defecto)"]
        AD["4⃣ Lambda Anomaly Detector<br/>• Bedrock InvokeModel<br/>• Comparación con una línea base móvil de 7 días<br/>• Marcado de anomalías superiores a 3σ<br/>• Puntuación de anomalías"]
        RL["5⃣ Lambda Report<br/>• Generación del resumen diario de estado de la red<br/>• Generación del informe de alertas de anomalías<br/>• Salida a S3 (reports/daily/{YYYY-MM-DD}/)<br/>• Notificación de SNS<br/>• Envío de CloudWatch EMF Metrics"]
    end

    subgraph OUTPUT["📤 Output — S3 Bucket"]
        CDROUT["reports/daily/{YYYY-MM-DD}/cdr-stats.json<br/>Estadísticas de tráfico de CDR"]
        LOGOUT["reports/daily/{YYYY-MM-DD}/log-analysis.json<br/>Resultado del análisis de fallos de equipos"]
        ANOMOUT["reports/daily/{YYYY-MM-DD}/anomalies.json<br/>Resultado de la detección de anomalías"]
        ERROUT["errors/cdr/{filename}.json<br/>Registro de errores de análisis de CDR"]
    end

    subgraph NOTIFY["📧 Notification"]
        SNS["Amazon SNS<br/>Email / Slack<br/>(alerta de anomalías graves y fallos de equipos)"]
    end

    DATA --> ALIAS
    ALIAS --> DISC
    EB --> SFN
    DISC --> CA
    DISC --> LA
    CA --> AD
    LA --> AD
    AD --> RL
    CA --> CDROUT
    LA --> LOGOUT
    AD --> ANOMOUT
    RL --> ERROUT
    RL --> SNS
```

---

## Data Flow Detail

### Input
| Elemento | Descripción |
|------|------|
| **Origen** | Volumen de FSx for ONTAP |
| **Tipos de archivo** | .csv / .asn1 / .parquet (CDR), texto syslog (registros de equipos de red) |
| **Método de acceso** | S3 Access Point (ListObjectsV2 + GetObject) |
| **Estrategia de lectura** | Filtro de sufijo (hasta 20 patrones, por defecto: `.csv,.asn1,.parquet`) |

### Processing
| Paso | Servicio | Procesamiento |
|---------|---------|---------|
| Discovery | Lambda (VPC) | Detección de archivos CDR/syslog, generación del Manifest |
| CDR Analyzer | Lambda + Athena | Análisis de CDR, extracción de metadatos de llamadas, agregación de estadísticas de tráfico |
| Log Analyzer | Lambda | Análisis de Syslog RFC 5424, análisis de SNMP, detección de fallos de equipos |
| Anomaly Detector | Lambda + Bedrock | Comparación con la línea base de 7 días, detección de anomalías de 3σ |
| Report | Lambda | Generación del informe diario, alerta de SNS |

### Output
| Artefacto | Formato | Descripción |
|--------------|---------|------|
| Estadísticas de tráfico de CDR | `reports/daily/{YYYY-MM-DD}/cdr-stats.json` | Volumen de llamadas por franja horaria, duración media de las llamadas, pico de conexiones simultáneas |
| Análisis de fallos de equipos | `reports/daily/{YYYY-MM-DD}/log-analysis.json` | Lista de eventos de fallo (tipo, ID del equipo, marca de tiempo) |
| Resultado de la detección de anomalías | `reports/daily/{YYYY-MM-DD}/anomalies.json` | Lista de métricas anómalas (puntuación, umbral, acción recomendada) |
| Informe de estado de la red | `reports/daily/{YYYY-MM-DD}/network-health.json` | Resumen diario (número de éxitos, número de errores, distribución por gravedad) |
| Errores de análisis de CDR | `errors/cdr/{filename}.json` | Ruta del archivo, categoría del error, detalles del error |
| Notificación de SNS | Email | Alerta de anomalías graves y fallos de equipos |

---

## Key Design Decisions

1. **Procesamiento en paralelo de CDR y syslog** — el análisis de CDR y el análisis de registros pueden ejecutarse de forma independiente. Se paralelizan con un Map State de Step Functions para aumentar el rendimiento
2. **Agregación de CDR a gran escala con Athena** — agrega de forma eficiente un gran número de registros CDR con SQL sin servidor, evitando el procesamiento en memoria dentro de Lambda
3. **Línea base móvil de 7 días** — detección estadística de anomalías que tiene en cuenta las características del día de la semana. Distingue los picos de corta duración de las verdaderas anomalías
4. **Marcado de anomalías con un umbral de 3σ** — detecta solo anomalías estadísticamente significativas. Minimiza las falsas detecciones y reduce la carga de los operadores
5. **Aislamiento de errores** — los fallos de análisis de CDR se registran en `errors/cdr/` y no detienen todo el lote
6. **Basado en polling** — un S3 AP no ofrece notificaciones de eventos, por lo que se ejecuta a diario con EventBridge Scheduler

---

## AWS Services Used

| Servicio | Función |
|---------|------|
| FSx for ONTAP | Almacenamiento de CDR y registros de red |
| S3 Access Points | Acceso sin servidor a los volúmenes de ONTAP |
| EventBridge Scheduler | Desencadenador diario (00:00 UTC) |
| Step Functions | Orquestación del flujo de trabajo (Map State en paralelo) |
| Lambda | Cómputo (Discovery, CDR Analyzer, Log Analyzer, Anomaly Detector, Report) |
| Amazon Athena | Consultas SQL de estadísticas de tráfico de CDR |
| Amazon Bedrock | Inferencia de detección de anomalías (Claude / Nova) |
| SNS | Notificación de alertas de anomalías graves y fallos de equipos |
| Secrets Manager | Gestión de las credenciales de la API REST de ONTAP |
| CloudWatch + X-Ray | Observabilidad (EMF Metrics, trazado) |
