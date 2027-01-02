# Gestión de activos creativos — Catalogación de activos y verificación de cumplimiento de marca Demo Guide

🌐 **Language / 言語**: [日本語](demo-guide.md) | [English](demo-guide.en.md) | [한국어](demo-guide.ko.md) | [简体中文](demo-guide.zh-CN.md) | [繁體中文](demo-guide.zh-TW.md) | [Français](demo-guide.fr.md) | [Deutsch](demo-guide.de.md) | Español

## Executive Summary

Esta demo muestra una canalización que cataloga automáticamente los activos creativos publicitarios y comprueba el cumplimiento de marca. El análisis visual con Rekognition y la comprobación del cumplimiento de las directrices de marca con Bedrock automatizan el control de calidad en la producción publicitaria.

**Mensaje clave de la demo**: la IA analiza automáticamente los activos creativos, verifica el cumplimiento de las directrices de marca y genera automáticamente el catálogo de activos.

**Duración estimada**: 3 a 5 minutos

---

## Target Audience & Persona

| Elemento | Detalles |
|------|------|
| **Puesto** | Responsable de operaciones creativas / responsable de marca |
| **Trabajo diario** | Gestión de activos, comprobación del cumplimiento de las directrices de marca, revisión de cumplimiento |
| **Desafío** | Comprobar con eficiencia el cumplimiento de marca de un gran número de activos creativos y detectar pronto los contenidos problemáticos |
| **Resultado esperado** | Menor esfuerzo para crear el catálogo de activos y detección temprana de incumplimientos |

### Persona: Sr./Sra. Sato (responsable de operaciones creativas)

- Gestiona cada día cientos de activos creativos (banners, vídeos, imágenes para redes sociales)
- «Quiero detectar automáticamente de antemano los activos que incumplen las directrices de marca y reducir la carga de revisión»
- Quiere automatizar la asignación de metadatos a los activos y su catalogación para mejorar la capacidad de búsqueda

---

## Demo Scenario: Catalogación de activos creativos y comprobaciones de cumplimiento

### Visión general del flujo de trabajo

```
Activos creativos  →  detección automática  →  análisis visual / comprobación de marca  →  catálogo de activos
 (FSx for ONTAP)              S3 AP        Rekognition / Textract / Bedrock     S3 + alerta de SNS
```

---

## Procedimiento paso a paso de despliegue y verificación

### Step 1: Comprobar los requisitos previos

```bash
# Comprobar la versión de la AWS CLI
aws --version   # v2.x obligatoria

# Comprobar la versión de la SAM CLI
sam --version   # 1.x o superior

# Comprobar la versión de Python
python3 --version  # 3.9 o superior

# Comprobar las credenciales de AWS
aws sts get-caller-identity
```

### Step 2: Clonar el repositorio y cambiar de directorio

```bash
git clone https://github.com/Yoshiki0705/FSx-for-ONTAP-S3AccessPoints-Serverless-Patterns.git fsxn-s3ap-serverless-patterns
cd fsxn-s3ap-serverless-patterns/solutions/industry/adtech-creative-management
```

### Step 3: Colocar los datos de ejemplo para la prueba

Colocar los datos de ejemplo en el volumen de FSx for ONTAP con la siguiente estructura:

```
/creative-assets/
  campaigns/
    summer-2026/
      banner-001.jpeg       # Banner publicitario web
      banner-002.png        # Imagen para redes sociales
      video-001.mp4         # Anuncio en vídeo (15 segundos)
  brand/
    logo-usage-001.png      # Ejemplo de uso del logotipo
    product-shot-001.tiff   # Fotografía de producto
```

**JSON de directrices de marca (colocar en el bucket output)**:
```json
{
  "brand_name": "SampleBrand",
  "required_terms": ["SampleBrand", "oficial"],
  "prohibited_terms": ["precio más bajo", "No.1", "el primero del sector"],
  "required_disclaimers": ["*Opinión personal", "*Los resultados varían según la persona"],
  "prohibited_moderation_categories": ["Explicit Nudity", "Violence", "Drugs"],
  "dimension_constraints": {
    "min_width": 300,
    "min_height": 250,
    "max_file_size_mb": 5000
  }
}
```


**Ejemplo de montaje NFS y colocación de archivos:**

```bash
# Montaje NFS de FSx for ONTAP
sudo mount -t nfs <FSx-ONTAP-DATA-LIF-IP>:/vol1 /mnt/fsxn

# Colocar los datos de ejemplo
cp -r sample-data/* /mnt/fsxn/<prefix>/
```

### Step 4: Compilación y despliegue con SAM

```bash
# Compilación con SAM
# Requisito: se necesita AWS SAM CLI. sam build empaqueta automáticamente el código y la capa compartida.
sam build

# Desplegar (copiar samconfig.toml.example y editarlo)
cp samconfig.toml.example samconfig.toml
# Editar parameter_overrides en samconfig.toml

# O desplegar directamente
sam deploy \
  --stack-name fsxn-adtech-demo \
  --parameter-overrides \
    S3AccessPointAlias=<your-s3ap-alias> \
    S3AccessPointName=<your-s3ap-name> \
    VpcId=<your-vpc-id> \
    PrivateSubnetIds=<subnet-1>,<subnet-2> \
    NotificationEmail=<your-email@example.com> \
    BrandGuidelinesS3Key=brand-guidelines.json \
    ModerationConfidenceThreshold=80 \
    MaxTagsPerAsset=50 \
  --capabilities CAPABILITY_IAM CAPABILITY_AUTO_EXPAND \
  --region ap-northeast-1
```

### Step 5: Verificar el despliegue

```bash
# Comprobar el estado de la pila
aws cloudformation describe-stacks \
  --stack-name fsxn-adtech-demo \
  --query "Stacks[0].StackStatus" \
  --region ap-northeast-1

# Listar las funciones Lambda
aws lambda list-functions \
  --query "Functions[?contains(FunctionName, 'adtech')].FunctionName" \
  --region ap-northeast-1
```

### Step 6: Ejecutar el flujo de trabajo manualmente

```bash
# Obtener el ARN de Step Functions
STATE_MACHINE_ARN=$(aws cloudformation describe-stacks \
  --stack-name fsxn-adtech-demo \
  --query "Stacks[0].Outputs[?OutputKey=='WorkflowStateMachineArn'].OutputValue" \
  --output text \
  --region ap-northeast-1)

# Ejecutar el flujo de trabajo manualmente
EXECUTION_ARN=$(aws stepfunctions start-execution \
  --state-machine-arn $STATE_MACHINE_ARN \
  --region ap-northeast-1 \
  --query "executionArn" \
  --output text)

echo "Execution ARN: $EXECUTION_ARN"
```

### Step 7: Supervisar el estado de la ejecución

```bash
# Comprobar el estado de la ejecución
aws stepfunctions describe-execution \
  --execution-arn $EXECUTION_ARN \
  --query "status" \
  --region ap-northeast-1

# Comprobar el historial de ejecución por paso
aws stepfunctions get-execution-history \
  --execution-arn $EXECUTION_ARN \
  --region ap-northeast-1 \
  --output table
```

### Step 8: Comprobar los resultados de salida

```bash
# Obtener el nombre del bucket de salida
OUTPUT_BUCKET=$(aws cloudformation describe-stacks \
  --stack-name fsxn-adtech-demo \
  --query "Stacks[0].Outputs[?OutputKey=='OutputBucketName'].OutputValue" \
  --output text \
  --region ap-northeast-1)

# Comprobar el informe con el ID de ejecución
EXECUTION_ID=$(echo $EXECUTION_ARN | rev | cut -d':' -f1 | rev)
aws s3 ls s3://${OUTPUT_BUCKET}/reports/${EXECUTION_ID}/ --region ap-northeast-1

# Comprobar el catálogo de activos (JSON)
aws s3 cp \
  s3://${OUTPUT_BUCKET}/reports/${EXECUTION_ID}/asset-catalog.json \
  - --region ap-northeast-1 | python3 -m json.tool

# Comprobar los activos marcados (infracciones de moderación)
aws s3 cp \
  s3://${OUTPUT_BUCKET}/reports/${EXECUTION_ID}/flagged-assets.json \
  - --region ap-northeast-1 | python3 -m json.tool
```

### Step 9: Comprobar las métricas de CloudWatch

```bash
# Comprobar las métricas de estadísticas de procesamiento
aws cloudwatch get-metric-statistics \
  --namespace FSxN-S3AP-Patterns \ # allow:naming
  --metric-name SuccessCount \
  --dimensions Name=UseCase,Value=adtech-creative-management \
  --start-time $(date -v-1H +%Y-%m-%dT%H:%M:%S) \
  --end-time $(date +%Y-%m-%dT%H:%M:%S) \
  --period 3600 \
  --statistics Sum \
  --region ap-northeast-1
```

---

## Lista de verificación

| Elemento verificado | Cómo comprobarlo | Resultado esperado |
|------------|---------|--------------|
| Detección de archivos multimedia | Registro de ejecución de Step Functions | El paso Discovery devuelve el número de archivos de activos |
| Extracción de etiquetas | Comprobar `asset-catalog.json` | Cada activo tiene hasta 50 etiquetas |
| Comprobación de moderación | Comprobar `flagged-assets.json` | Los contenidos problemáticos aparecen listados con marca |
| Extracción de texto | Comprobar el catálogo de activos | Se han extraído las superposiciones de texto |
| Comprobación de cumplimiento de marca | Comprobar compliance_status en el catálogo | compliant / non-compliant se juzgan correctamente |
| Alerta de SNS | Comprobar la recepción del correo | Solo llega un correo de notificación si hay infracciones de moderación |

---

## Solución de problemas

| Síntoma | Causa | Solución |
|------|------|--------|
| Tiempo de espera agotado de la Lambda Discovery | Falla el acceso desde la VPC al S3 AP | Comprobar la configuración de NetworkOrigin. Con un AP Internet Origin, ejecutar fuera de la VPC o pasar por una NAT Gateway |
| Error de llamada a Rekognition | Región no admitida o acceso al modelo no permitido | Comprobar que Rekognition está disponible en la región |
| Error de llamada a Textract | Configuración entre regiones incompleta | Comprobar la configuración de us-east-1 en shared/cross_region_client.py |
| Falla la llamada a Bedrock | Acceso al modelo no permitido | Habilitar el acceso al modelo en la consola de Bedrock |
| `AccessDenied` en el S3 AP | Formato de ARN erróneo en la política de IAM | Comprobar que se usa el formato `arn:aws:s3:{region}:{account}:accesspoint/{name}` |
| No se encuentran las directrices de marca | Clave de S3 errónea | Comprobar el parámetro `BrandGuidelinesS3Key` y la ruta del archivo en el bucket output |

> Si tiene problemas con el despliegue o la ejecución, consulte la [guía de despliegue](../../../../docs/en/deployment-guide.md#troubleshooting) común.
> Recoge los errores de despliegue habituales y, además, el síntoma «la ejecución termina bien pero el resultado está vacío», clasificados por síntoma.

---

## Storyboard (5 secciones / 3 a 5 minutos)

### Section 1: Problem Statement（0:00–0:45）

**Resumen de la narración**:
> Cada día se producen cientos de activos creativos. Comprobar a mano el cumplimiento de las directrices de marca requiere esfuerzo y hay riesgo de pasar por alto contenidos problemáticos.

**Key Visual**: lista de activos creativos, PDF de las directrices de marca

### Section 2: Data Discovery（0:45–1:30）

**Resumen de la narración**:
> EventBridge Scheduler inicia el flujo de trabajo cada día a las 00:00 UTC. La Lambda Discovery detecta automáticamente los activos creativos a través del S3 AP y filtra los archivos multimedia de 5 GB o menos.

**Key Visual**: grafo de Step Functions, registro de ejecución del paso Discovery

### Section 3: Visual Analysis（1:30–2:30）

**Resumen de la narración**:
> El Visual Analyzer analiza cada activo con Rekognition: extracción de etiquetas (hasta 50), detección de texto y comprobaciones de moderación. Los contenidos problemáticos se marcan automáticamente.

**Key Visual**: resultados de etiquetas de Rekognition, resultados de detección de moderación

### Section 4: Brand Compliance（2:30–3:45）

**Resumen de la narración**:
> Textract extrae las superposiciones de texto. Bedrock las contrasta con las directrices de terminología de marca y juzga conforme o no conforme, comprobando la presencia de términos prohibidos o de descargos de responsabilidad obligatorios.

**Key Visual**: resultados de extracción de texto, resultados de la comprobación de cumplimiento de marca (compliant / non-compliant)

### Section 5: Asset Catalog（3:45–5:00）

**Resumen de la narración**:
> La Lambda Report genera automáticamente el catálogo de activos en JSON + CSV. Los activos con infracciones de moderación se marcan "requires-review" y lanzan una alerta de SNS. Los revisores solo tienen que comprobar los activos problemáticos.

**Key Visual**: JSON del catálogo de activos, archivo CSV, correo de notificación de SNS

---

## Limpieza

```bash
# Eliminar los datos del bucket de salida
aws s3 rm s3://${OUTPUT_BUCKET} --recursive --region ap-northeast-1

# Eliminar la pila
aws cloudformation delete-stack \
  --stack-name fsxn-adtech-demo \
  --region ap-northeast-1

# Esperar a que termine la eliminación
aws cloudformation wait stack-delete-complete \
  --stack-name fsxn-adtech-demo \
  --region ap-northeast-1

echo "Limpieza completada"
```

---

## Technical Notes

| Componente | Función |
|--------------|------|
| Step Functions | Orquestación del flujo de trabajo (Map State en paralelo) |
| Lambda (Discovery) | Detección de archivos multimedia desde el S3 AP |
| Lambda (Visual Analyzer) | Etiquetas de Rekognition + moderación + detección de texto |
| Lambda (Text Compliance) | Extracción de texto con Textract + comprobación de marca con Bedrock |
| Lambda (Report) | Generación del catálogo de activos + alerta de SNS |

### Respaldo

| Escenario | Respuesta |
|---------|------|
| Falla la llamada a Rekognition | Registrar el error tras 3 reintentos con exponential backoff |
| Falla la extracción de Textract | Registrar el error tras 3 reintentos con exponential backoff |
| Falla la inferencia de Bedrock | Notificar por SNS tras 3 reintentos con exponential backoff |
| Archivo dañado o formato no admitido | Registrar el error y seguir procesando los demás archivos |

---

*Este documento es una guía de producción de vídeos de demostración para presentaciones técnicas.*
## Capturas de pantalla de UI/UX verificadas

### Estado de la verificación

- ⏳ **Verificación E2E**: no realizada (despliegue y ejecución previstos)
- 📸 **Capturas de UI/UX**: no realizadas (se tomarán tras la verificación)

### Lista de capturas recomendada

Se prevé capturar las siguientes pantallas durante la verificación:

- Pantalla de ejecución correcta del flujo de trabajo de Step Functions
- Estructura de directorios del bucket de S3 de salida
- Vista previa JSON del resultado del procesamiento de IA/ML
- Correo de notificación de SNS
- Panel de métricas de CloudWatch

---


![Step Functions Graph View (SUCCEEDED)](../../../../docs/screenshots/masked/uc19-demo/step-functions-graph-view.png)

## Guía de captura

### Preparación

```bash
# Crear el paquete de Lambda
cd solutions/industry/adtech-creative-management
# Requisito: se necesita AWS SAM CLI. sam build empaqueta automáticamente el código y la capa compartida.
sam build

# Desplegar
sam deploy --guided
```

### Procedimiento de captura

1. **Colocar los datos de ejemplo**: cargar archivos de prueba a través del S3 AP
2. **Ejecutar el flujo de trabajo**: ejecutar Step Functions manualmente
3. **Capturar las pantallas**:
   - Gráfico de ejecución de Step Functions (estado SUCCEEDED)
   - Vista general del bucket de S3 de salida
   - Vista previa del JSON del resultado del procesamiento de IA
   - Correo de notificación de SNS (confirmar recepción)
4. **Enmascarado**: enmascarar automáticamente con `python3 scripts/mask_uc_demos.py <stack-name>`

### Elementos que enmascarar

- ID de cuenta de AWS (12 dígitos)
- ID de recursos (vpc-xxx, subnet-xxx, etc.)
- Direcciones IP
- Direcciones de correo electrónico
- Nombre de usuario que muestra el navegador

> Consulte [`docs/screenshots/MASK_GUIDE.md`](../../../../docs/screenshots/MASK_GUIDE.md) para más detalles.

