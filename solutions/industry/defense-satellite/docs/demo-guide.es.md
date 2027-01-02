# Defensa y espacio — Canalización de análisis de imágenes satelitales Demo Guide

🌐 **Language / 言語**: [日本語](demo-guide.md) | [English](demo-guide.en.md) | [한국어](demo-guide.ko.md) | [简体中文](demo-guide.zh-CN.md) | [繁體中文](demo-guide.zh-TW.md) | [Français](demo-guide.fr.md) | [Deutsch](demo-guide.de.md) | Español

## Executive Summary

Los datos de imágenes satelitales (Sentinel, Landsat, SAR comercial) no dejan de crecer, y los flujos de trabajo basados en copia de un NAS convencional plantean un problema de tiempo y costo. Esta demo muestra una arquitectura zero-copy basada en un FSx for ONTAP S3 Access Point y una canalización de Step Functions que automatiza el teselado de imágenes satelitales, la detección de objetos, la detección de cambios y el Geo enrichment. La integración con las ACL de NTFS mantiene la seguridad mientras se procesa sin servidor.

## Target Audience & Persona

| Elemento | Detalles |
|------|------|
| **ID del caso de uso** | UC15 |
| **Sector** | Defensa y espacio |
| **Persona principal** | Analista de imágenes del Ministerio de Defensa / responsable de vigilancia espacial |
| **Función** | Obtener y analizar imágenes satelitales y elaborar informes de detección de cambios |
| **Desafío** | Se procesan a mano grandes volúmenes de imágenes satelitales, lo que limita la inmediatez y la exhaustividad |
| **Resultado esperado** | La detección automática de objetos y de cambios con IA/ML acorta el ciclo de análisis de horas a minutos |
| **Nivel técnico** | Dominio de herramientas SIG, nivel básico en infraestructura en la nube |

## Demo Scenario

```mermaid
graph LR
    A[Obtención de imágenes satelitales] --> B[FSx for ONTAP S3 AP]
    B --> C[Flujo de trabajo de Step Functions]
    C --> D[Discovery]
    D --> E[Tiling]
    E --> F[Object Detection<br/>Rekognition/SageMaker]
    F --> G[Change Detection]
    G --> H[Geo Enrichment]
    H --> I[Alert Generation]
    I --> J[Notificación de SNS]
    F --> K[Bucket de S3 de salida]
    G --> L[Historial de cambios de DynamoDB]
```

**Resumen del flujo de trabajo**:

1. Colocar las imágenes satelitales (GeoTIFF) en el volumen de FSx for ONTAP (accesibles a través del S3 AP)
2. Step Functions descubre y tesela las imágenes automáticamente
3. Detectar objetos con Rekognition (< 5MB) o SageMaker (≥ 5MB) según el tamaño de la imagen
4. Comparar con imágenes anteriores mediante detección de cambios basada en geohash
5. Generar resultados de detección enriquecidos con información de coordenadas
6. Enviar una alerta por SNS cuando se detecte una anomalía

## Procedimiento paso a paso de despliegue y verificación

### Step 1: Comprobar los requisitos previos

Confirme que dispone del siguiente entorno:

- Cuenta de AWS, región ap-northeast-1
- FSx for ONTAP + S3 Access Point ya configurados
- `defense-satellite/template-deploy.yaml` ya desplegado (`EnableSageMaker=false`)
- AWS CLI v2 instalada
- Permisos de IAM adecuados (CloudFormation, Step Functions, S3, Lambda, Rekognition)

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
cd fsxn-s3ap-serverless-patterns/solutions/industry/defense-satellite
```

### Step 3: Colocar los datos de ejemplo para la prueba

```bash
# Cargar un GeoTIFF de ejemplo a través del S3 Access Point
aws s3 cp sample-satellite.tif \
  s3://<s3-ap-arn>/satellite/2026/05/tokyo_bay.tif
```

### Step 4: Compilación y despliegue con SAM

```bash
# Requisito: se necesita AWS SAM CLI. sam build empaqueta automáticamente el código y la capa compartida.
sam build

sam deploy \
  --stack-name fsxn-uc15-demo \
  --parameter-overrides \
    S3AccessPointAlias=<your-ap-ext-s3alias> \
    VpcId=<vpc-id> \
    PrivateSubnetIds=<subnet-ids> \
    NotificationEmail=ops@example.com \
  --capabilities CAPABILITY_NAMED_IAM \
  --resolve-s3 \
  --region ap-northeast-1
```

El despliegue tarda unos 5 minutos. Compruebe en la consola de CloudFormation que el estado de la pila pasa a `CREATE_COMPLETE`.

### Step 5: Ejecutar el flujo de trabajo manualmente

```bash
# Ejecutar Step Functions
aws stepfunctions start-execution \
  --state-machine-arn <uc15-StateMachineArn> \
  --input '{}'
```

- Comprobar el grafo de Step Functions en la consola de AWS (Discovery → Map → Tiling → ObjectDetection → ChangeDetection → GeoEnrichment → AlertGeneration)
- Comprobar el tiempo de ejecución hasta SUCCEEDED (normalmente 2-3 minutos)

### Step 6: Comprobar los resultados de salida

Comprobar la jerarquía del bucket de S3 de salida:

```bash
# Resultados del teselado
aws s3 ls s3://<output-bucket>/tiles/

# Resultados de la detección de objetos
aws s3 ls s3://<output-bucket>/detections/

# Resultados Geo enriched
aws s3 ls s3://<output-bucket>/enriched/
```

Estructura de salida:
- `tiles/YYYY/MM/DD/<basename>/metadata.json`
- `detections/<tile_key>_detections.json`
- `enriched/YYYY/MM/DD/<tile_id>.json`

Comprobaciones adicionales:
- Comprobar las métricas EMF en CloudWatch Logs
- Comprobar el historial de detección de cambios en la tabla `change-history` de DynamoDB
- Confirmar la recepción del correo de notificación de SNS

## Lista de verificación

| # | Elemento verificado | Resultado esperado | Cómo comprobarlo |
|---|----------|----------|----------|
| 1 | Creación de la pila de CloudFormation | `CREATE_COMPLETE` | Consola de AWS |
| 2 | Ejecución de Step Functions | `SUCCEEDED` | Historial de ejecución |
| 3 | Salida del teselado | metadata.json bajo `tiles/` | Bucket de S3 |
| 4 | Salida de la detección de objetos | JSON bajo `detections/` | Bucket de S3 |
| 5 | Salida del Geo enrichment | JSON bajo `enriched/` | Bucket de S3 |
| 6 | Historial de detección de cambios | Se añade un registro a DynamoDB | Consola de DynamoDB |
| 7 | Notificación de alerta | Correo de SNS recibido | Comprobar el correo |
| 8 | Métricas EMF | Métricas personalizadas en CloudWatch | Consola de CloudWatch |

## Preguntas frecuentes

**P. ¿Cómo se tratan los datos SAR (HDF5 de Sentinel-1)?**
R. La Lambda Discovery los clasifica como `image_type=sar`, y el Tiling puede implementarse con un analizador de HDF5 (rasterio o h5py). Object Detection requiere un modelo de análisis SAR específico (SageMaker).

**P. ¿Cuál es el fundamento del umbral de tamaño de imagen (5MB)?**
R. Es el límite superior del parámetro Bytes de la API DetectLabels de Rekognition. Por S3 se puede llegar a 15MB. El prototipo usa la vía Bytes.

**P. ¿Qué precisión tiene la detección de cambios?**
R. La implementación actual es una comparación sencilla basada en el área de bbox. Para una operación completa se recomienda la segmentación semántica en SageMaker.

**P. ¿Se puede migrar a GovCloud?**
R. Sí, con la misma plantilla, cambiando `ap-northeast-1` por `us-gov-west-1`. Cubre DoD CC SRG, CSfC y FedRAMP.

**P. ¿Cuáles son los puntos de optimización de costos?**
R. Active el SageMaker Endpoint solo en operación real (`EnableSageMaker=true`). Para desarrollo y demos basta con Rekognition.

## Solución de problemas

| Síntoma | Causa | Solución |
|------|------|--------|
| Step Functions en `FAILED` | Tiempo de espera agotado de la Lambda | Aumentar la memoria y el tiempo de espera de la Lambda. En una Lambda de VPC puede estar esperando la creación de la ENI |
| `AccessDenied` desde el S3 AP | Formato de ARN de Resource incorrecto en la política de IAM | Usar el formato `arn:aws:s3:{region}:{account}:accesspoint/{name}/object/*` |
| Rekognition devuelve `ImageTooLargeException` | La imagen supera los 5MB | Volver a desplegar con `EnableSageMaker=true` o usar DetectLabels a través de S3 |
| No hay registro de detección de cambios en DynamoDB | En la primera ejecución no hay nada con qué comparar | La detección de cambios funciona en la segunda ejecución (la primera crea la línea base) |
| No llega la notificación de SNS | La suscripción por correo no está confirmada | Aprobar el correo de confirmación de la suscripción de SNS |
| `ROLLBACK_COMPLETE` al desplegar | Faltan parámetros o permisos | Consultar el detalle del error en los eventos de CloudFormation |

> Si tiene problemas con el despliegue o la ejecución, consulte la [guía de despliegue](../../../../docs/en/deployment-guide.md#troubleshooting) común.
> Recoge los errores de despliegue habituales y, además, el síntoma «la ejecución termina bien pero el resultado está vacío», clasificados por síntoma.

---

## Destino de salida: seleccionable con OutputDestination (Pattern B)

UC15 defense-satellite admite el parámetro `OutputDestination` desde la actualización del 2026-05-11
(consulte `docs/output-destination-patterns.md`).

**Cargas de trabajo objetivo**: teselado de imágenes satelitales / detección de objetos / Geo enrichment

**Dos modos**:

### STANDARD_S3 (predeterminado, como hasta ahora)
Crea un nuevo bucket de S3 (`${AWS::StackName}-output-${AWS::AccountId}`)
y escribe allí los resultados de IA. Solo el manifest de la Lambda Discovery se escribe en el S3 Access Point
(como hasta ahora).

```bash
# Requisito: se necesita AWS SAM CLI. sam build empaqueta automáticamente el código y la capa compartida.
sam build

sam deploy \
  --stack-name fsxn-defense-satellite-demo \
  --parameter-overrides \
    OutputDestination=STANDARD_S3 \
    ... (otros parámetros obligatorios)
```

### FSXN_S3AP (patrón «no data movement»)
Vuelve a escribir los metadatos del teselado, el JSON de detección de objetos y los resultados de detección Geo enriched a través del FSx for ONTAP S3 Access Point
en el **mismo volumen de FSx for ONTAP** que las imágenes satelitales originales.
Los analistas pueden consultar directamente los resultados de IA en su estructura de directorios SMB/NFS existente.
No se crea ningún bucket de S3 estándar.

```bash
sam deploy \
  --stack-name fsxn-defense-satellite-demo \
  --parameter-overrides \
    OutputDestination=FSXN_S3AP \
    OutputS3APPrefix=ai-outputs/ \
    S3AccessPointName=eda-demo-s3ap \
    ... (otros parámetros obligatorios)
```

**Observaciones**:

- Se recomienda encarecidamente indicar `S3AccessPointName` (IAM permite tanto la forma Alias como la forma ARN)
- El límite de tamaño de objeto es de 50 GB (especificación de AWS). Un PutObject único llega hasta 5 GB, por lo que por encima de 5 GB es obligatoria la carga multiparte
- La Lambda ChangeDetection solo usa DynamoDB, por lo que `OutputDestination` no le afecta
- La Lambda AlertGeneration solo usa SNS, por lo que `OutputDestination` no le afecta
- Para las restricciones derivadas de la especificación de AWS, consulte
  [el README del proyecto](../README.es.md)
  y [`docs/output-destination-patterns.md`](../../../../docs/output-destination-patterns.md)

---

## Limpieza

Cuando termine la demo, elimine los recursos con los siguientes pasos:

```bash
# Eliminar la pila de CloudFormation
aws cloudformation delete-stack \
  --stack-name fsxn-uc15-demo \
  --region ap-northeast-1

# Esperar a que termine la eliminación
aws cloudformation wait stack-delete-complete \
  --stack-name fsxn-uc15-demo \
  --region ap-northeast-1

# Eliminar manualmente el bucket de S3 de salida (si el bucket no está vacío)
aws s3 rb s3://fsxn-uc15-demo-output-<account-id> --force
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

![Step Functions Graph view（SUCCEEDED）](../../../../docs/screenshots/masked/uc15-demo/step-functions-graph-succeeded.png)

![Bucket de S3 de salida](../../../../docs/screenshots/masked/uc15-demo/s3-output-bucket.png)

![Salida enriquecida de S3](../../../../docs/screenshots/masked/uc15-demo/s3-enriched-output.png)

![Tabla de historial de cambios de DynamoDB](../../../../docs/screenshots/masked/uc15-demo/dynamodb-change-history-table.png)

![Temas de notificación de SNS](../../../../docs/screenshots/masked/uc15-demo/sns-notification-topics.png)

### Pantallas de UI/UX objetivo para la reverificación (lista de capturas recomendada)

- Bucket de S3 de salida (detections/, geo-enriched/, alerts/)
- Vista previa JSON del resultado de detección de objetos de Rekognition en imágenes satelitales
- Resultados de detección con coordenadas de GeoEnrichment
- Correo de notificación de alerta de SNS
- Resultados de IA en el volumen de FSx for ONTAP (en modo FSXN_S3AP)

### Guía de captura

1. **Preparación**:
   - Comprobar los requisitos con `bash scripts/verify_phase7_prerequisites.sh` (si existen la VPC/S3 AP comunes)
   - Empaquetar la Lambda con `UC=defense-satellite bash scripts/package_generic_uc.sh`
   - Desplegar con `bash scripts/deploy_generic_ucs.sh UC15`

2. **Colocar los datos de ejemplo**:
   - Cargar un GeoTIFF de ejemplo bajo el prefijo `satellite-imagery/` a través del alias del S3 AP
   - Iniciar Step Functions `fsxn-defense-satellite-demo-workflow` (entrada `{}`)

3. **Captura** (cerrar CloudShell y el terminal, ocultar en negro el nombre de usuario de la esquina superior derecha del navegador):
   - Vista general del bucket de S3 de salida `fsxn-defense-satellite-demo-output-<account>`
   - Vista previa del JSON de salida de IA/ML (detections, geo-enriched)
   - Correo de notificación de SNS (la notificación de AlertGeneration)

4. **Enmascarado**:
   - Enmascarar automáticamente con `python3 scripts/mask_uc_demos.py defense-satellite-demo`
   - Añadir máscaras si hace falta siguiendo `docs/screenshots/MASK_GUIDE.md`

5. **Limpieza**:
   - Eliminar con `bash scripts/cleanup_generic_ucs.sh UC15`
   - La liberación de las ENI de la Lambda de VPC tarda 15-30 minutos (especificación de AWS)
