# Ciudad inteligente — Canalización de análisis de datos geoespaciales Demo Guide

🌐 **Language / 言語**: [日本語](demo-guide.md) | [English](demo-guide.en.md) | [한국어](demo-guide.ko.md) | [简体中文](demo-guide.zh-CN.md) | [繁體中文](demo-guide.zh-TW.md) | [Français](demo-guide.fr.md) | [Deutsch](demo-guide.de.md) | Español

## Executive Summary

El uso de datos SIG crece en el urbanismo, la respuesta a desastres y el mantenimiento de infraestructuras de los ayuntamientos, pero el análisis, centrado en software especializado como ArcGIS / QGIS, era difícil de automatizar. Esta demo usa FSx for ONTAP S3 AP + sin servidor para automatizar la normalización del CRS, la clasificación del uso del suelo, la evaluación de riesgos de desastre y la generación de informes de urbanismo con Bedrock. Los analistas pueden seguir usando tal cual los datos SIG del servidor de archivos y obtener igualmente un análisis geoespacial avanzado con IA.

## Target Audience & Persona

| Elemento | Detalles |
|------|------|
| **ID del caso de uso** | UC17 |
| **Sector** | Ciudad inteligente / ayuntamientos |
| **Persona principal** | Urbanista de un ayuntamiento / oficina de promoción de la ciudad inteligente |
| **Función** | Elaboración de planes urbanísticos, evaluación de riesgos de desastre, planificación de la renovación de infraestructuras |
| **Desafío** | El análisis SIG es muy especializado y redactar los informes urbanísticos lleva tiempo |
| **Resultado esperado** | La evaluación automática de riesgos con IA y la generación de informes con Bedrock aceleran un urbanismo basado en datos |
| **Nivel técnico** | Manejo básico de herramientas SIG (como QGIS), nivel de principiante en la nube |

## Demo Scenario

```mermaid
graph LR
    A[Fotos aéreas/datos SIG] --> B[FSx for ONTAP S3 AP]
    B --> C[Flujo de trabajo de Step Functions]
    C --> D[Preprocessing<br/>normalización del CRS]
    D --> E[Land Use<br/>clasificación del uso del suelo]
    E --> F[Infrastructure<br/>evaluación de infraestructuras]
    F --> G[Risk Map<br/>cálculo del riesgo de desastre]
    G --> H[Report Generation<br/>Bedrock]
    H --> I[Bucket de S3 de salida]
    E --> J[DynamoDB<br/>landuse-history]
    G --> K[Notificación de SNS]
```

**Resumen del flujo de trabajo**:

1. Colocar las fotos aéreas (GeoTIFF) en el volumen de FSx for ONTAP (acceso a través del S3 AP)
2. Unificar las fuentes de datos mixtas normalizando el CRS (sistema de referencia de coordenadas)
3. Clasificación del uso del suelo (residencial, comercial, terreno agrícola, bosque, etc.)
4. Evaluación del estado de las infraestructuras
5. Calcular las puntuaciones de riesgo de desastre por inundación, terremoto y deslizamiento de tierra
6. Generar automáticamente un informe de urbanismo (Markdown) con Bedrock (Nova Lite)
7. Guardar el historial de uso del suelo en DynamoDB como serie temporal

## Procedimiento paso a paso de despliegue y verificación

### Step 1: Comprobar los requisitos previos

Confirme que dispone del siguiente entorno:

- Cuenta de AWS, región ap-northeast-1
- FSx for ONTAP + S3 Access Point ya configurados
- Habilitar el modelo Bedrock Nova Lite v1:0 (habilitar el acceso al modelo en la consola de Bedrock)
- AWS CLI v2 instalada
- Permisos de IAM adecuados (CloudFormation, Step Functions, S3, Lambda, Bedrock)

```bash
# Comprobar la AWS CLI
aws --version
aws sts get-caller-identity

# Comprobar el acceso al modelo de Bedrock
aws bedrock list-foundation-models \
  --query "modelSummaries[?modelId=='amazon.nova-lite-v1:0'].modelId" \
  --output text

# Comprobar la conectividad con el S3 Access Point
aws s3 ls s3://<your-ap-ext-s3alias>/ --max-items 5
```

### Step 2: Clonar el repositorio y cambiar de directorio

```bash
git clone https://github.com/Yoshiki0705/FSx-for-ONTAP-S3AccessPoints-Serverless-Patterns.git fsxn-s3ap-serverless-patterns
cd fsxn-s3ap-serverless-patterns/solutions/industry/smart-city-geospatial
```

### Step 3: Colocar los datos de ejemplo para la prueba

```bash
# Cargar una foto aérea de ejemplo (un sector de la ciudad de Sendai)
aws s3 cp sendai_district.tif \
  s3://<s3-ap-arn>/gis/2026/05/sendai.tif
```

### Step 4: Compilación y despliegue con SAM

```bash
# Requisito: se necesita AWS SAM CLI. sam build empaqueta automáticamente el código y la capa compartida.
sam build

sam deploy \
  --stack-name fsxn-uc17-demo \
  --parameter-overrides \
    S3AccessPointAlias=<your-ap-ext-s3alias> \
    VpcId=<vpc-id> \
    PrivateSubnetIds=<subnet-ids> \
    NotificationEmail=ops@example.com \
    BedrockModelId=amazon.nova-lite-v1:0 \
  --capabilities CAPABILITY_NAMED_IAM \
  --resolve-s3
```

El despliegue tarda unos 5 minutos. Compruebe en la consola de CloudFormation que el estado de la pila pasa a `CREATE_COMPLETE`.

### Step 5: Ejecutar el flujo de trabajo manualmente

```bash
# Ejecutar Step Functions
aws stepfunctions start-execution \
  --state-machine-arn <uc17-StateMachineArn> \
  --input '{}'
```

- Comprobar el grafo de Step Functions en la consola de AWS (Preprocessing → LandUse → Infrastructure → RiskMap → ReportGeneration)
- Comprobar el tiempo de ejecución hasta SUCCEEDED (normalmente 3-5 minutos, incluida la generación del informe de Bedrock)

### Step 6: Comprobar los resultados de salida

```bash
# Metadatos de normalización del CRS
aws s3 ls s3://<output-bucket>/preprocessed/

# Resultado de la clasificación del uso del suelo
aws s3 ls s3://<output-bucket>/landuse/

# Mapa de riesgos de desastre
aws s3 ls s3://<output-bucket>/risk-maps/

# Informe generado por Bedrock
aws s3 ls s3://<output-bucket>/reports/
```

Estructura de salida:
- `preprocessed/gis/2026/05/sendai.tif.metadata.json` (información del CRS)
- `landuse/gis/2026/05/sendai.tif.json` (distribución del uso del suelo)
- `risk-maps/gis/2026/05/sendai.tif.json` (puntuaciones de riesgo de desastre)
- `reports/2026/05/10/gis/2026/05/sendai.tif.md` (informe generado por Bedrock)

Comprobaciones adicionales:
- Comprobar la evolución temporal en la tabla `landuse-history` de DynamoDB
- Mostrar el Markdown del informe generado por Bedrock
- Visualizar las puntuaciones de riesgo de inundación, terremoto y deslizamiento (CRITICAL/HIGH/MEDIUM/LOW)

## Lista de verificación

| # | Elemento verificado | Resultado esperado | Cómo comprobarlo |
|---|----------|----------|----------|
| 1 | Creación de la pila de CloudFormation | `CREATE_COMPLETE` | Consola de AWS |
| 2 | Ejecución de Step Functions | `SUCCEEDED` | Historial de ejecución |
| 3 | Normalización del CRS | metadata.json bajo `preprocessed/` | Bucket de S3 |
| 4 | Clasificación del uso del suelo | JSON bajo `landuse/` | Bucket de S3 |
| 5 | Generación del mapa de riesgos | JSON (con puntuaciones) bajo `risk-maps/` | Bucket de S3 |
| 6 | Informe de Bedrock | Archivo .md bajo `reports/` | Bucket de S3 |
| 7 | Historial de uso del suelo | Se añade un registro a DynamoDB | Consola de DynamoDB |
| 8 | Notificación de alerta de riesgo | Correo de SNS recibido (con CRITICAL/HIGH) | Comprobar el correo |

## Preguntas frecuentes

**P. ¿Se realiza realmente la conversión del CRS?**
R. Solo cuando la capa rasterio / pyproj está desplegada. El respaldo se activa mediante la comprobación `PYPROJ_AVAILABLE`.

**P. ¿Cuáles son los criterios para elegir un modelo de Bedrock?**
R. Nova Lite ofrece un buen equilibrio entre costo y precisión. Para textos más largos se recomienda Claude Sonnet.
R. Nova Lite es rentable para generar informes en japonés. Claude 3 Haiku es la alternativa cuando prima la precisión.

**P. ¿Cómo se integra con Amazon Location Service?**
R. Se prevé integrarlo en el futuro con Geofence / Tracker de Location Service para analizar la ubicación en tiempo real.

**P. ¿Se pueden procesar nubes de puntos (LAS)?**
R. Sí, si para la operación completa se despliega una capa LAS. El prototipo actual solo admite GeoTIFF.

**P. ¿Cuál es la fórmula de la puntuación de riesgo?**
R. Una puntuación compuesta de inundación (distancia a ríos, elevación), terremoto (distancia a fallas activas, tipo de suelo) y deslizamiento (pendiente, precipitación).

## Solución de problemas

| Síntoma | Causa | Solución |
|------|------|--------|
| Bedrock devuelve `AccessDeniedException` | El acceso al modelo no está habilitado | Habilitar el acceso al modelo `amazon.nova-lite-v1:0` en la consola de Bedrock |
| Se omite la normalización del CRS | La capa Lambda rasterio / pyproj no está desplegada | Funciona en modo de respaldo con `PYPROJ_AVAILABLE=false` (el CRS se conserva tal cual) |
| `AccessDenied` desde el S3 AP | Formato de ARN incorrecto en la política de IAM | Usar el formato `arn:aws:s3:{region}:{account}:accesspoint/{name}/object/*` |
| El informe de Bedrock está vacío | Tokens de entrada insuficientes | Comprobar que las salidas de landuse / risk-maps se generaron correctamente |
| No hay registro de historial en DynamoDB | La Lambda LandUse falló | Consultar el registro de ejecución de la Lambda en CloudWatch Logs |
| Tiempo de espera agotado de Step Functions | Bedrock responde despacio | Establecer el tiempo de espera de la Lambda en 300 segundos o más |
| `ROLLBACK_COMPLETE` al desplegar | ID de modelo de Bedrock erróneo | Indicar exactamente `BedrockModelId=amazon.nova-lite-v1:0` |

> Si tiene problemas con el despliegue o la ejecución, consulte la [guía de despliegue](../../../../docs/en/deployment-guide.md#troubleshooting) común.
> Recoge los errores de despliegue habituales y, además, el síntoma «la ejecución termina bien pero el resultado está vacío», clasificados por síntoma.

---

## Destino de salida: seleccionable con OutputDestination (Pattern B)

UC17 smart-city-geospatial admite el parámetro `OutputDestination` desde la actualización del 2026-05-11
(consulte `docs/output-destination-patterns.md`).

**Cargas de trabajo objetivo**: metadatos de normalización del CRS / clasificación del uso del suelo / evaluación de infraestructuras / mapa de riesgos / informe generado por Bedrock

**Dos modos**:

### STANDARD_S3 (predeterminado, como hasta ahora)
Crea un nuevo bucket de S3 (`${AWS::StackName}-output-${AWS::AccountId}`)
y escribe allí los resultados de IA. Solo el manifest de la Lambda Discovery se escribe en el S3 Access Point
(como hasta ahora).

```bash
sam deploy \
  --stack-name fsxn-smart-city-demo \
  --parameter-overrides \
    OutputDestination=STANDARD_S3 \
    ... (otros parámetros obligatorios)
```

### FSXN_S3AP (patrón «no data movement»)
Vuelve a escribir los metadatos de normalización del CRS, los resultados de clasificación del uso del suelo, la evaluación de infraestructuras, el mapa de riesgos y el informe
de urbanismo (Markdown) generado por Bedrock a través del FSx for ONTAP S3 Access Point en el
**mismo volumen de FSx for ONTAP** que los datos SIG originales.
Los urbanistas pueden consultar directamente los resultados de IA en su estructura de directorios SMB/NFS existente.
No se crea ningún bucket de S3 estándar.

```bash
sam deploy \
  --stack-name fsxn-smart-city-demo \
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
- El informe de Bedrock se escribe como Markdown (`text/markdown; charset=utf-8`), por lo que puede leerse directamente en el editor de texto de un
  cliente SMB/NFS
- Para las restricciones derivadas de la especificación de AWS, consulte
  [el README del proyecto](../README.es.md)
  y [`docs/output-destination-patterns.md`](../../../../docs/output-destination-patterns.md)

---

## Limpieza

Cuando termine la demo, elimine los recursos con los siguientes pasos:

```bash
# Eliminar la pila de CloudFormation
aws cloudformation delete-stack \
  --stack-name fsxn-uc17-demo \
  --region ap-northeast-1

# Esperar a que termine la eliminación
aws cloudformation wait stack-delete-complete \
  --stack-name fsxn-uc17-demo \
  --region ap-northeast-1

# Eliminar manualmente el bucket de S3 de salida (si el bucket no está vacío)
aws s3 rb s3://fsxn-uc17-demo-output-<account-id> --force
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

![Step Functions Graph view（SUCCEEDED）](../../../../docs/screenshots/masked/uc17-demo/step-functions-graph-succeeded.png)

![Bucket de S3 de salida](../../../../docs/screenshots/masked/uc17-demo/s3-output-bucket.png)

![Tabla landuse_history de DynamoDB](../../../../docs/screenshots/masked/uc17-demo/dynamodb-landuse-history-table.png)

### Pantallas de UI/UX objetivo para la reverificación (lista de capturas recomendada)

- Bucket de S3 de salida (tiles/, land-use/, change-detection/, risk-maps/, reports/)
- Informe de urbanismo generado por Bedrock (vista previa en Markdown)
- Tabla landuse_history de DynamoDB (historial de clasificación del uso del suelo)
- Vista previa JSON del mapa de riesgos (clasificación CRITICAL/HIGH/MEDIUM/LOW)
- Resultados de IA en el volumen de FSx for ONTAP (en modo FSXN_S3AP — informe en Markdown consultable por SMB/NFS)

### Guía de captura

1. **Preparación**:
   - Comprobar los requisitos con `bash scripts/verify_phase7_prerequisites.sh` (si existen la VPC/S3 AP comunes)
   - Empaquetar la Lambda con `UC=smart-city-geospatial bash scripts/package_generic_uc.sh`
   - Desplegar con `bash scripts/deploy_generic_ucs.sh UC17`

2. **Colocar los datos de ejemplo**:
   - Cargar un GeoTIFF de ejemplo bajo el prefijo `gis/` a través del alias del S3 AP
   - Iniciar Step Functions `fsxn-smart-city-geospatial-demo-workflow` (entrada `{}`)

3. **Captura** (cerrar CloudShell y el terminal, ocultar en negro el nombre de usuario de la esquina superior derecha del navegador):
   - Vista general del bucket de S3 de salida `fsxn-smart-city-geospatial-demo-output-<account>`
   - Vista previa en el navegador del Markdown del informe de Bedrock
   - Lista de elementos de la tabla landuse_history de DynamoDB
   - Comprobar la estructura del JSON del mapa de riesgos

4. **Enmascarado**:
   - Enmascarar automáticamente con `python3 scripts/mask_uc_demos.py smart-city-geospatial-demo`
   - Añadir máscaras si hace falta siguiendo `docs/screenshots/MASK_GUIDE.md`

5. **Limpieza**:
   - Eliminar con `bash scripts/cleanup_generic_ucs.sh UC17`
   - La liberación de las ENI de la Lambda de VPC tarda 15-30 minutos (especificación de AWS)
