# Verificación de calidad de renderizado VFX — Demo Guide

🌐 **Language / 言語**: [日本語](demo-guide.md) | [English](demo-guide.en.md) | [한국어](demo-guide.ko.md) | [简体中文](demo-guide.zh-CN.md) | [繁體中文](demo-guide.zh-TW.md) | [Français](demo-guide.fr.md) | [Deutsch](demo-guide.de.md) | Español

> Nota: Esta traducción ha sido producida por Amazon Bedrock Claude. Las contribuciones para mejorar la calidad de la traducción son bienvenidas.

## Resumen Ejecutivo

Esta demostración presenta un pipeline de verificación de calidad para salidas de renderizado VFX. Mediante la validación automática de frames de renderizado, se detectan tempranamente artefactos y frames con errores.

**Mensaje central de la demostración**: Validación automática de grandes volúmenes de frames de renderizado y detección instantánea de problemas de calidad. Acelera la toma de decisiones sobre re-renderizado.

**Tiempo estimado**: 3–5 minutos

---

## Target Audience & Persona

| Ítem | Detalle |
|------|------|
| **Cargo** | Supervisor VFX / TD de Renderizado |
| **Tareas diarias** | Gestión de trabajos de renderizado, verificación de calidad, aprobación de tomas |
| **Desafío** | La verificación visual de miles de frames requiere una cantidad enorme de tiempo |
| **Resultado esperado** | Detección automática de frames problemáticos y aceleración de decisiones de re-renderizado |

### Persona: Sr. Nakamura (Supervisor VFX)

- 1 proyecto con más de 50 tomas, cada toma con 100–500 frames
- La verificación de calidad después de completar el renderizado es un cuello de botella
- "Quiero detectar automáticamente frames negros, exceso de ruido y falta de texturas"

---

## Demo Scenario: Verificación de Calidad de Lote de Renderizado

### Visión General del Flujo de Trabajo

```
Salida de renderizado     Análisis de frames      Evaluación de calidad          Reporte QC
(EXR/PNG)            →   Extracción de       →   Detección de          →    Resumen por
                         metadatos               anomalías                  toma
                                                 (análisis estadístico)
```

---

## Storyboard (5 secciones / 3–5 minutos)

### Section 1: Problem Statement (0:00–0:45)

**Resumen de narración**:
> Miles de frames generados por la granja de renderizado. Es poco realista verificar visualmente problemas como frames negros, ruido y falta de texturas.

**Key Visual**: Carpeta de salida de renderizado (gran cantidad de archivos EXR)

### Section 2: Pipeline Trigger (0:45–1:30)

**Resumen de narración**:
> Después de completar el trabajo de renderizado, el pipeline de verificación de calidad se inicia automáticamente. Procesamiento paralelo por toma.

**Key Visual**: Inicio del flujo de trabajo, lista de tomas

### Section 3: Frame Analysis (1:30–2:30)

**Resumen de narración**:
> Se calculan estadísticas de píxeles de cada frame (luminancia promedio, varianza, histograma). También se verifica la consistencia entre frames.

**Key Visual**: Procesamiento de análisis de frames, gráficos de estadísticas de píxeles

### Section 4: Quality Assessment (2:30–3:45)

**Resumen de narración**:
> Se detectan valores atípicos estadísticos e identifican frames problemáticos. Se clasifican frames negros (luminancia cero), exceso de ruido (varianza anormal), etc.

**Key Visual**: Lista de frames problemáticos, clasificación por categoría

### Section 5: QC Report (3:45–5:00)

**Resumen de narración**:
> Se genera un reporte QC por toma. Se presentan los rangos de frames que requieren re-renderizado y las causas estimadas.

**Key Visual**: Reporte QC generado por IA (resumen por toma + acciones recomendadas)

---

## Screen Capture Plan

| # | Pantalla | Sección |
|---|------|-----------|
| 1 | Carpeta de salida de renderizado | Section 1 |
| 2 | Pantalla de inicio del pipeline | Section 2 |
| 3 | Progreso de análisis de frames | Section 3 |
| 4 | Resultados de detección de frames problemáticos | Section 4 |
| 5 | Reporte QC | Section 5 |

---

## Narration Outline

| Sección | Tiempo | Mensaje Clave |
|-----------|------|--------------|
| Problem | 0:00–0:45 | "La verificación visual de miles de frames es poco realista" |
| Trigger | 0:45–1:30 | "QC inicia automáticamente al completar el renderizado" |
| Analysis | 1:30–2:30 | "Evaluación cuantitativa de calidad de frames mediante estadísticas de píxeles" |
| Assessment | 2:30–3:45 | "Clasificación e identificación automática de frames problemáticos" |
| Report | 3:45–5:00 | "Soporte inmediato para decisiones de re-renderizado" |

---

## Sample Data Requirements

| # | Datos | Uso |
|---|--------|------|
| 1 | Frames normales (100 unidades) | Línea base |
| 2 | Frames negros (3 unidades) | Demo de detección de anomalías |
| 3 | Frames con exceso de ruido (5 unidades) | Demo de evaluación de calidad |
| 4 | Frames con falta de texturas (2 unidades) | Demo de clasificación |

---

## Timeline

### Alcanzable en 1 semana

| Tarea | Tiempo requerido |
|--------|---------|
| Preparación de datos de frames de muestra | 3 horas |
| Verificación de ejecución del pipeline | 2 horas |
| Captura de pantallas | 2 horas |
| Creación de guion de narración | 2 horas |
| Edición de video | 4 horas |

### Future Enhancements

- Detección de artefactos mediante deep learning
- Integración con granja de renderizado (re-renderizado automático)
- Integración con sistema de seguimiento de tomas

---

## Technical Notes

| Componente | Rol |
|--------------|------|
| Step Functions | Orquestación de flujo de trabajo |
| Lambda (Frame Analyzer) | Extracción de metadatos de frames y estadísticas de píxeles |
| Lambda (Quality Checker) | Evaluación estadística de calidad |
| Lambda (Report Generator) | Generación de reporte QC mediante Bedrock |
| Amazon Athena | Análisis agregado de estadísticas de frames |

### Fallback

| Escenario | Respuesta |
|---------|------|
| Retraso en procesamiento de frames de gran capacidad | Cambiar a análisis de miniaturas |
| Retraso de Bedrock | Mostrar reporte pregenerado |

---

*Este documento es una guía de producción de video de demostración para presentaciones técnicas.*

---

## Acerca del Destino de Salida: FSx for ONTAP S3 Access Point (Pattern A)

UC4 media-vfx está clasificado como **Pattern A: Native S3AP Output**
(consulte `docs/output-destination-patterns.md`).

**Diseño**: Los metadatos de renderizado y la evaluación de calidad de frames se escriben completamente a través de FSx for ONTAP S3 Access Point
en el **mismo volumen FSx for ONTAP** que los activos de renderizado originales. No se crean
buckets S3 estándar (patrón "no data movement").

**Parámetros de CloudFormation**:
- `S3AccessPointAlias`: S3 AP Alias para lectura de datos de entrada
- `S3AccessPointOutputAlias`: S3 AP Alias para escritura de salida (puede ser el mismo que el de entrada)

**Ejemplo de despliegue**:
```bash
# 前提: AWS SAM CLI が必要です。sam build がコードと共有レイヤーを自動でパッケージングします。
sam build

sam deploy \
  --stack-name fsxn-media-vfx-demo \
  --parameter-overrides \
    S3AccessPointAlias=eda-demo-s3ap-XYZ-ext-s3alias \
    S3AccessPointOutputAlias=eda-demo-s3ap-XYZ-ext-s3alias \
    ... (otros parámetros obligatorios)
```

**Visibilidad desde usuarios SMB/NFS**:
```
/vol/renders/
  ├── shot_001/frame_0001.exr         # Frame de renderizado original
  └── qc/shot_001/                     # Evaluación de calidad de frames (dentro del mismo volumen)
      └── frame_0001_qc.json
```

Para restricciones de especificaciones de AWS, consulte
[la sección "Restricciones de especificaciones de AWS y soluciones alternativas" del README del proyecto](../README.md#aws-仕様上の制約と回避策)
y [`docs/output-destination-patterns.md`](../../../../docs/output-destination-patterns.md).

---

## Capturas de Pantalla UI/UX Verificadas

Siguiendo la misma política que las demostraciones de Phase 7 UC15/16/17 y UC6/11/14, se enfocan en **pantallas UI/UX que los usuarios finales ven realmente en sus tareas diarias**. Las vistas para técnicos (gráficos de Step Functions, eventos de stack de CloudFormation, etc.) se consolidan en `docs/verification-results-*.md`.

### Estado de Verificación de Este Caso de Uso

- ⚠️ **Verificación E2E**: Solo funcionalidad parcial (se recomienda verificación adicional en entorno de producción)
- 📸 **Captura UI/UX**: ✅ SFN Graph completado (Phase 8 Theme D, commit 3c90042)

### Capturas de Pantalla Existentes (de Phase 1-6 aplicables)

![Vista de gráfico de Step Functions UC4 (SUCCEEDED)](../../../../docs/screenshots/masked/uc4-demo/step-functions-graph-succeeded.png)

![Gráfico de Step Functions UC4 (vista ampliada — detalle de cada paso)](../../../../docs/screenshots/masked/uc4-demo/step-functions-graph-zoomed.png)

### Pantallas UI/UX Objetivo para Re-verificación (lista de captura recomendada)

- (A definir durante re-verificación)

### Guía de Captura

1. **Preparación previa**:
   - Verificar requisitos previos con `bash scripts/verify_phase7_prerequisites.sh` (existencia de VPC/S3 AP común)
   - Empaquetar Lambda con `UC=media-vfx bash scripts/package_generic_uc.sh`
   - Desplegar con `bash scripts/deploy_generic_ucs.sh UC4`

2. **Colocación de datos de muestra**:
   - Subir archivos de muestra al prefijo `renders/` a través de S3 AP Alias
   - Iniciar Step Functions `fsxn-media-vfx-demo-workflow` (entrada `{}`)

3. **Captura** (cerrar CloudShell/terminal, enmascarar nombre de usuario en la parte superior derecha del navegador):
   - Vista general del bucket de salida S3 `fsxn-media-vfx-demo-output-<account>`
   - Vista previa de JSON de salida AI/ML (referencia al formato `build/preview_*.html`)
   - Notificación por correo SNS (si aplica)

4. **Procesamiento de enmascaramiento**:
   - Enmascaramiento automático con `python3 scripts/mask_uc_demos.py media-vfx-demo`
   - Enmascaramiento adicional según `docs/screenshots/MASK_GUIDE.md` (si es necesario)

5. **Limpieza**:
   - Eliminar con `bash scripts/cleanup_generic_ucs.sh UC4`
   - Liberación de ENI de Lambda VPC en 15-30 minutos (especificación de AWS)

---

## Escenario FlexClone: FlexClone de secuencias de fotogramas renderizados + control de calidad sin servidor

### Descripción general

Para las secuencias de fotogramas EXR que una granja de renderizado escribe en un volumen NFS,
FlexClone permite ejecutar el control de calidad (QC) sin contención de E/S con el renderizado.
FPolicy detecta el marcador de fin de renderizado e inicia automáticamente la canalización de Step Functions.

**Valor de FlexClone**:
- Ejecutar el procesamiento de QC sin afectar al volumen en el que se está renderizando
- Copiar al instante miles de fotogramas (varios TB) (< 1 segundo, solo metadatos)
- Proporcionar de inmediato un entorno de revisión independiente por artista

### Arquitectura

```
Render Farm (NFS) → FSx for ONTAP Volume → FPolicy → SQS → Step Functions
                                                            ├── Lambda: Snapshot
                                                            ├── Lambda: FlexClone
                                                            ├── Lambda: Process Frames (S3AP)
                                                            └── SNS → Artist Notification
```

### Requisitos previos

```bash
# Configurar las variables de entorno
export STACK_NAME="fsxn-flexclone-pipeline"
export ONTAP_MGMT_IP="10.0.1.100"
export ONTAP_SECRET="fsxn/ontap-credentials"
export SVM_UUID="xxxxxxxx-xxxx-xxxx-xxxx-xxxxxxxxxxxx"
export PARENT_VOLUME_UUID="xxxxxxxx-xxxx-xxxx-xxxx-xxxxxxxxxxxx"
export S3AP_ALIAS="fsxn-render-s3ap-xxx-ext-s3alias"
export S3AP_NAME="fsxn-render-s3ap"
export SNS_TOPIC_ARN="arn:aws:sns:ap-northeast-1:123456789012:render-notifications"
export VPC_ID="vpc-xxx"
export SUBNET_IDS="subnet-aaa,subnet-bbb"
export SG_ID="sg-xxx"
```

### Step 1: Desplegar la canalización

```bash
sam deploy \
  --stack-name "${STACK_NAME}" \
  --parameter-overrides \
    S3AccessPointAlias="${S3AP_ALIAS}" \
    S3AccessPointName="${S3AP_NAME}" \
    VpcId="${VPC_ID}" \
  --capabilities CAPABILITY_NAMED_IAM \
  --resolve-s3
```

### Step 2: Ejecutar Step Functions manualmente (para la demo)

```bash
# Ejecutar la canalización cuando termina el renderizado
aws stepfunctions start-execution \
  --state-machine-arn "arn:aws:states:ap-northeast-1:123456789012:stateMachine:fsxn-s3ap-flexclone-pipeline" \
  --input '{
    "volume_uuid": "'"${PARENT_VOLUME_UUID}"'",
    "snapshot_name": "render_complete_shot001_'"$(date +%Y%m%d_%H%M%S)"'",
    "clone_name": "render_qc_shot001",
    "junction_path": "/render_qc/shot001",
    "security_style": "unix",
    "s3ap_alias": "'"${S3AP_ALIAS}"'",
    "file_prefix": "shots/shot_001/",
    "output_prefix": "shots/shot_001/_qc/",
    "operation": "thumbnail",
    "process_files": true,
    "create_cifs_share": false
  }'
```

### Step 3: Comprobar los resultados de la ejecución

```bash
# Comprobar el estado de ejecución de Step Functions
aws stepfunctions describe-execution \
  --execution-arn "arn:aws:states:ap-northeast-1:123456789012:execution:fsxn-s3ap-flexclone-pipeline:xxxxx"

# Comprobar el volumen FlexClone (montaje NFS)
sudo mount -t nfs -o vers=3,hard,rsize=1048576,wsize=1048576,nconnect=16 \
  "${ONTAP_MGMT_IP}:/render_qc/shot001" /mnt/render_qc

ls /mnt/render_qc/
# → shot_001.0001.exr ... shot_001.2400.exr

# Comprobar los metadatos de QC a través del S3 AP
aws s3 ls "s3://${S3AP_ALIAS}/shots/shot_001/_qc/"
```

### Salida esperada

```json
{
  "snapshot_result": {
    "snapshot_name": "render_complete_shot001_20260518_143022",
    "snapshot_uuid": "abc12345-...",
    "status": "created"
  },
  "clone_result": {
    "clone_name": "render_qc_shot001",
    "clone_uuid": "def67890-...",
    "junction_path": "/render_qc/shot001",
    "status": "created"
  },
  "process_result": {
    "file_count": 2400,
    "processed": 2400,
    "output_key": "shots/shot_001/_qc/"
  }
}
```

### Limpieza

```bash
# Eliminar el volumen FlexClone (ONTAP CLI o API REST)
# Nota: un FlexClone no contiene datos copiados, por lo que eliminarlo también es instantáneo

# Eliminar la pila
aws cloudformation delete-stack --stack-name "${STACK_NAME}"
aws cloudformation wait stack-delete-complete --stack-name "${STACK_NAME}"
```

### Referencias

- [Guía FlexClone Serverless Patterns](../../../../docs/guides/flexclone-serverless-patterns-en.md)
- [AWS Blog: Accelerate development refresh cycles with FSx for ONTAP cloning](https://aws.amazon.com/blogs/storage/accelerate-development-refresh-cycles-and-optimize-cost-with-amazon-fsx-for-netapp-ontap-cloning/)

---

## Documentación relacionada

> Si el despliegue o la ejecución fallan, consulte la [guía de despliegue](../../../../docs/en/deployment-guide.md#troubleshooting) común.
> Recoge los errores de despliegue habituales y los síntomas de «ejecución correcta pero sin resultados».
