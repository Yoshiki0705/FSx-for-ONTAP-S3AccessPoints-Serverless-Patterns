# Gobierno y archivos públicos — Flujo de respuesta a FOIA y tachado de PII Demo Guide

🌐 **Language / 言語**: [日本語](demo-guide.md) | [English](demo-guide.en.md) | [한국어](demo-guide.ko.md) | [简体中文](demo-guide.zh-CN.md) | [繁體中文](demo-guide.zh-TW.md) | [Français](demo-guide.fr.md) | [Deutsch](demo-guide.de.md) | Español

## Executive Summary

Con la digitalización de la gestión de archivos públicos de los ayuntamientos y las administraciones, completar la detección y el tachado de PII dentro del plazo legal de las solicitudes FOIA (acceso a la información), de 20 días hábiles, se ha convertido en una carga pesada. Esta demo usa una canalización sin servidor que combina el OCR de Textract, la detección de PII de Comprehend y la clasificación de documentos de Bedrock para automatizar en minutos un tachado que antes llevaba horas a mano. Un FSx for ONTAP S3 AP ofrece acceso zero-copy al almacenamiento de archivos existente, y los períodos de conservación NARA GRS se gestionan automáticamente.

## Target Audience & Persona

| Elemento | Detalles |
|------|------|
| **ID del caso de uso** | UC16 |
| **Sector** | Administración y gestión de archivos públicos |
| **Persona principal** | Responsable de FOIA de un organismo administrativo / responsable de la gestión de archivos públicos |
| **Función** | Atender solicitudes FOIA y gestionar la clasificación, conservación y tachado de archivos públicos |
| **Desafío** | La detección y el tachado de PII son manuales, por lo que resulta difícil cumplir el plazo legal |
| **Resultado esperado** | La detección y el tachado automáticos de PII con IA reducen el tiempo de procesamiento de horas a minutos y cumplen el plazo legal |
| **Nivel técnico** | Dominio de los sistemas de gestión documental, nivel de principiante a intermedio en tecnología en la nube |

## Demo Scenario

```mermaid
graph LR
    A[Archivos públicos PDF/imágenes] --> B[FSx for ONTAP S3 AP]
    B --> C[Flujo de trabajo de Step Functions]
    C --> D[OCR<br/>Textract]
    D --> E[Classification<br/>Comprehend/Bedrock]
    E --> F[PII Detection<br/>Comprehend]
    F --> G[Redaction<br/>tachado]
    G --> H[Index Generation<br/>OpenSearch]
    C --> I[FOIA Deadline<br/>DynamoDB + SNS]
    G --> J[Bucket de S3 de salida]
    I --> K[Notificación de recordatorio]
```

**Resumen del flujo de trabajo**:

1. Colocar los archivos públicos (PDF/imágenes) en el volumen de FSx for ONTAP (acceso a través del S3 AP)
2. Extraer el texto OCR con Textract
3. Clasificar los documentos con Comprehend / Bedrock (determinar el nivel de confidencialidad)
4. Detectar entidades PII (información personal) con Comprehend
5. Tachar automáticamente las PII detectadas (guardar solo el hash y el desplazamiento)
6. Generar el índice en OpenSearch (opcional)
7. Gestión de plazos FOIA + notificación de recordatorio de SNS

## Procedimiento paso a paso de despliegue y verificación

### Step 1: Comprobar los requisitos previos

Confirme que dispone del siguiente entorno:

- Cuenta de AWS, región ap-northeast-1
- FSx for ONTAP + S3 Access Point ya configurados
- Desplegar `government-archives/template-deploy.yaml` (contener el costo con `OpenSearchMode=none`)
- AWS CLI v2 instalada
- Permisos de IAM adecuados (CloudFormation, Step Functions, S3, Lambda, Textract, Comprehend, Bedrock)

```bash
# Comprobar la AWS CLI
aws --version
aws sts get-caller-identity

# Comprobar la conectividad con el S3 Access Point
aws s3 ls s3://<your-ap-ext-s3alias>/ --max-items 5
```

### Step 2: Clonar el repositorio y cambiar de directorio

```bash
git clone https://github.com/Yoshiki0705/FSx-for-ONTAP-S3AccessPoints-Serverless-Patterns.git fsxn-s3ap-serverless-patterns
cd fsxn-s3ap-serverless-patterns/solutions/industry/government-archives
```

### Step 3: Colocar los datos de ejemplo para la prueba

```bash
# Cargar un PDF de ejemplo (con información confidencial)
aws s3 cp sample-foia-request.pdf \
  s3://<s3-ap-arn>/archives/2026/05/req-001.pdf
```

### Step 4: Compilación y despliegue con SAM

```bash
# Requisito: se necesita AWS SAM CLI. sam build empaqueta automáticamente el código y la capa compartida.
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

El despliegue tarda unos 5 minutos. Compruebe en la consola de CloudFormation que el estado de la pila pasa a `CREATE_COMPLETE`.

### Step 5: Ejecutar el flujo de trabajo manualmente

```bash
# Ejecutar Step Functions
aws stepfunctions start-execution \
  --state-machine-arn <uc16-StateMachineArn> \
  --input '{"opensearch_enabled": "none"}'
```

Probar el seguimiento de plazos FOIA:

```bash
# Registrar una solicitud FOIA
aws dynamodb put-item \
  --table-name <fsxn-uc16-demo>-foia-requests \
  --item '{
    "request_id": {"S": "REQ-001"},
    "status": {"S": "PENDING"},
    "deadline": {"S": "2026-05-25"},
    "requester": {"S": "jane@example.com"}
  }'

# Ejecutar manualmente la Lambda FOIA Deadline
aws lambda invoke \
  --function-name <fsxn-uc16-demo>-foia-deadline \
  --payload '{}' \
  response.json && cat response.json
```

Comprobar el correo de notificación de SNS.

### Step 6: Comprobar los resultados de salida

```bash
# Resultado del texto OCR
aws s3 ls s3://<output-bucket>/ocr-results/

# Resultado de la clasificación del documento
aws s3 ls s3://<output-bucket>/classifications/

# Resultado de la detección de PII
aws s3 ls s3://<output-bucket>/pii-entities/

# Texto tachado
aws s3 ls s3://<output-bucket>/redacted/

# Metadatos de tachado (sidecar)
aws s3 ls s3://<output-bucket>/redaction-metadata/
```

Estructura de salida:
- `ocr-results/archives/2026/05/req-001.pdf.txt` (texto sin procesar)
- `classifications/archives/2026/05/req-001.pdf.json` (resultado de la clasificación)
- `pii-entities/archives/2026/05/req-001.pdf.json` (detección de PII)
- `redacted/archives/2026/05/req-001.pdf.txt` (versión tachada)
- `redaction-metadata/archives/2026/05/req-001.pdf.json`（sidecar）

## Lista de verificación

| # | Elemento verificado | Resultado esperado | Cómo comprobarlo |
|---|----------|----------|----------|
| 1 | Creación de la pila de CloudFormation | `CREATE_COMPLETE` | Consola de AWS |
| 2 | Ejecución de Step Functions | `SUCCEEDED` | Historial de ejecución |
| 3 | Extracción del texto OCR | .txt bajo `ocr-results/` | Bucket de S3 |
| 4 | Clasificación de documentos | JSON bajo `classifications/` | Bucket de S3 |
| 5 | Detección de PII | JSON bajo `pii-entities/` | Bucket de S3 |
| 6 | Tachado | Texto tachado bajo `redacted/` | Bucket de S3 |
| 7 | Gestión de plazos FOIA | Se registra un registro en DynamoDB | Consola de DynamoDB |
| 8 | Notificación de recordatorio | Correo de SNS recibido | Comprobar el correo |

## Preguntas frecuentes

**P. ¿Se puede atender la ley japonesa de acceso a la información (30 días)?**
R. Sí, modificando `REMINDER_DAYS_BEFORE` y los 20 días hábiles codificados (de festivos federales de EE. UU. a festivos de Japón).

**P. ¿Dónde se guarda la PII original?**
R. En ningún sitio. `pii-entities/*.json` contiene solo hashes SHA-256, y `redaction-metadata/*.json` solo hashes y desplazamientos. Para restaurarla hay que volver a ejecutar desde el texto original.

**P. ¿Cómo reducir el costo de OpenSearch Serverless?**
R. El mínimo de 2 OCU cuesta unos 350 USD al mes. Se recomienda detenerlo fuera de producción.
R. Omitirlo con `OpenSearchMode=none`, o contenerlo en unos 25 USD al mes con `OpenSearchMode=managed` + `t3.small.search × 1`.

**P. ¿Cuál es la vía para habilitar OpenSearch?**
R. `OpenSearchMode=serverless` permite una búsqueda completa. Para los requisitos de FedRAMP High se recomienda migrar a GovCloud.

**P. ¿Cómo se integra con los agentes de Bedrock?**
R. Como siguiente paso, está prevista la generación de respuestas FOIA interactivas con un agente de Bedrock.

## Solución de problemas

| Síntoma | Causa | Solución |
|------|------|--------|
| Textract devuelve `UnsupportedDocumentException` | Formato de archivo no admitido | Solo se admiten PDF, PNG, JPEG y TIFF. Comprobar el formato del archivo |
| Comprehend devuelve `TextSizeLimitExceededException` | El texto supera los 100KB | Dividir el texto antes de procesarlo o usar la API por lotes de Comprehend |
| `AccessDenied` desde el S3 AP | Formato de ARN incorrecto en la política de IAM | Usar el formato `arn:aws:s3:{region}:{account}:accesspoint/{name}/object/*` |
| La Lambda FOIA Deadline falla | El nombre de la tabla de DynamoDB no coincide | Usar el nombre exacto de la tabla que figura en las salidas de la pila |
| Error de conexión con OpenSearch | Se ejecuta con `OpenSearchMode=none` | Los pasos relacionados con OpenSearch se omiten por diseño. Volver a desplegar con `serverless` |
| No llega la notificación de SNS | La suscripción por correo no está confirmada | Aprobar el correo de confirmación de la suscripción de SNS |
| Error Textract Cross-Region | API que Textract no tiene en ap-northeast-1 | Algunas API de Textract se enrutan a us-east-1 (según lo previsto) |

> Si tiene problemas con el despliegue o la ejecución, consulte la [guía de despliegue](../../../../docs/en/deployment-guide.md#troubleshooting) común.
> Recoge los errores de despliegue habituales y, además, el síntoma «la ejecución termina bien pero el resultado está vacío», clasificados por síntoma.

---

## Destino de salida: seleccionable con OutputDestination (Pattern B)

UC16 government-archives admite el parámetro `OutputDestination` desde la actualización del 2026-05-11
(consulte `docs/output-destination-patterns.md`).

**Cargas de trabajo objetivo**: texto OCR / clasificación de documentos / detección de PII / tachado / documentos previos a OpenSearch

**Dos modos**:

### STANDARD_S3 (predeterminado, como hasta ahora)
Crea un nuevo bucket de S3 (`${AWS::StackName}-output-${AWS::AccountId}`)
y escribe allí los resultados de IA. Solo el manifest de la Lambda Discovery se escribe en el S3 Access Point
(como hasta ahora).

```bash
# Requisito: se necesita AWS SAM CLI. sam build empaqueta automáticamente el código y la capa compartida.
sam build

sam deploy \
  --stack-name fsxn-government-archives-demo \
  --parameter-overrides \
    OutputDestination=STANDARD_S3 \
    ... (otros parámetros obligatorios)
```

### FSXN_S3AP (patrón «no data movement»)
Vuelve a escribir el texto OCR, los resultados de clasificación, los resultados de detección de PII, los documentos tachados y los metadatos de tachado a través del FSx for ONTAP S3 Access Point
en el **mismo volumen de FSx for ONTAP** que los documentos originales.
Los responsables de archivos pueden consultar directamente los resultados de IA en su estructura de directorios SMB/NFS existente.
No se crea ningún bucket de S3 estándar.

```bash
sam deploy \
  --stack-name fsxn-government-archives-demo \
  --parameter-overrides \
    OutputDestination=FSXN_S3AP \
    OutputS3APPrefix=ai-outputs/ \
    S3AccessPointName=eda-demo-s3ap \
    ... (otros parámetros obligatorios)
```

**Relectura en la cadena**:

UC16 es una cadena en la que cada Lambda posterior vuelve a leer la salida de la etapa anterior (OCR → Classification →
EntityExtraction → Redaction → IndexGeneration), por lo que lee del mismo destino en el que se escribió
con `get_bytes/get_text/get_json` de `shared/output_writer.py`.
De este modo, la relectura desde el FSx for ONTAP S3 Access Point también funciona
con `OutputDestination=FSXN_S3AP`, y toda la cadena opera sobre un destino coherente.

**Observaciones**:

- Se recomienda encarecidamente indicar `S3AccessPointName` (IAM permite tanto la forma Alias como la forma ARN)
- El límite de tamaño de objeto es de 50 GB (especificación de AWS). Un PutObject único llega hasta 5 GB, por lo que por encima de 5 GB es obligatoria la carga multiparte
- La Lambda ComplianceCheck solo usa DynamoDB, por lo que `OutputDestination` no le afecta
- La Lambda FoiaDeadlineReminder solo usa DynamoDB + SNS, por lo que no le afecta
- El índice de OpenSearch se gestiona por separado con el parámetro `OpenSearchMode` (independiente de `OutputDestination`)
- Para las restricciones derivadas de la especificación de AWS, consulte
  [el README del proyecto](../README.es.md)
  y [`docs/output-destination-patterns.md`](../../../../docs/output-destination-patterns.md)

---

## Limpieza

Cuando termine la demo, elimine los recursos con los siguientes pasos:

```bash
# Eliminar la pila de CloudFormation
aws cloudformation delete-stack \
  --stack-name fsxn-uc16-demo \
  --region ap-northeast-1

# Esperar a que termine la eliminación
aws cloudformation wait stack-delete-complete \
  --stack-name fsxn-uc16-demo \
  --region ap-northeast-1

# Eliminar manualmente el bucket de S3 de salida (si el bucket no está vacío)
aws s3 rb s3://fsxn-uc16-demo-output-<account-id> --force
```

> **Nota**: la liberación de las ENI de una Lambda de VPC puede tardar 15-30 minutos (especificación de AWS). Si la pila acaba en `DELETE_FAILED`, vuelva a intentarlo pasados unos minutos.

---

## Capturas de pantalla de UI/UX verificadas

Con la misma política que las demos de Phase 7 UC15/16/17 y UC6/11/14, el objetivo son **las pantallas de UI/UX que el usuario final
ve realmente en su trabajo diario**. Las vistas técnicas (grafo de Step Functions, eventos de la pila de
CloudFormation, etc.) se reúnen en `docs/verification-results-*.md`.

### Estado de verificación de este caso de uso

- ✅ **Verificación E2E**: SUCCEEDED (Phase 7 Extended Round, commit b77fc3b)
- 📸 **Capturas de UI/UX**: ✅ completadas (Phase 8 Theme D, commit d7ebabd)

### Capturas de pantalla existentes (verificación de la Phase 7)

![Step Functions Graph view（SUCCEEDED）](../../../../docs/screenshots/masked/uc16-demo/step-functions-graph-succeeded.png)

![Bucket de S3 de salida](../../../../docs/screenshots/masked/uc16-demo/s3-output-bucket.png)

![Tabla retention de DynamoDB](../../../../docs/screenshots/masked/uc16-demo/dynamodb-retention-table.png)

### Pantallas de UI/UX objetivo para la reverificación (lista de capturas recomendada)

- Bucket de S3 de salida (ocr-results/, classified/, redacted/, compliance/)
- Vista previa JSON del resultado OCR de Textract (Cross-Region us-east-1)
- Vista previa de un documento tachado (Redaction)
- Tabla retention de DynamoDB (gestión de plazos FOIA)
- Correo de notificación de SNS con el recordatorio FOIA
- Índice de OpenSearch (resultado de IndexGeneration, cuando OpenSearchMode está habilitado)
- Resultados de IA en el volumen de FSx for ONTAP (en modo FSXN_S3AP)

### Guía de captura

1. **Preparación**:
   - Comprobar los requisitos con `bash scripts/verify_phase7_prerequisites.sh` (si existen la VPC/S3 AP comunes)
   - Empaquetar la Lambda con `UC=government-archives bash scripts/package_generic_uc.sh`
   - Desplegar con `bash scripts/deploy_generic_ucs.sh UC16`

2. **Colocar los datos de ejemplo**:
   - Cargar PDF/imágenes de ejemplo bajo el prefijo `archives/` a través del alias del S3 AP
   - Iniciar Step Functions `fsxn-government-archives-demo-workflow` (entrada `{}`)

3. **Captura** (cerrar CloudShell y el terminal, ocultar en negro el nombre de usuario de la esquina superior derecha del navegador):
   - Vista general del bucket de S3 de salida `fsxn-government-archives-demo-output-<account>`
   - Vista previa del JSON de salida de cada etapa OCR / Classification / Redaction
   - Lista de elementos de la tabla retention de DynamoDB
   - Correo de SNS con el recordatorio FOIA

4. **Enmascarado**:
   - Enmascarar automáticamente con `python3 scripts/mask_uc_demos.py government-archives-demo`
   - Añadir máscaras si hace falta siguiendo `docs/screenshots/MASK_GUIDE.md`

5. **Limpieza**:
   - Eliminar con `bash scripts/cleanup_generic_ucs.sh UC16`
   - La liberación de las ENI de la Lambda de VPC tarda 15-30 minutos (especificación de AWS)
