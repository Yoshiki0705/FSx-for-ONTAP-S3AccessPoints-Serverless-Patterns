# Secuenciación QC・Agregación de variantes — Demo Guide

🌐 **Language / 言語**: [日本語](demo-guide.md) | [English](demo-guide.en.md) | [한국어](demo-guide.ko.md) | [简体中文](demo-guide.zh-CN.md) | [繁體中文](demo-guide.zh-TW.md) | [Français](demo-guide.fr.md) | [Deutsch](demo-guide.de.md) | Español

> Nota: Esta traducción ha sido producida por Amazon Bedrock Claude. Las contribuciones para mejorar la calidad de la traducción son bienvenidas.

## Executive Summary

Esta demostración ilustra un pipeline de control de calidad y agregación de variantes para datos de secuenciación de próxima generación (NGS). Valida automáticamente la calidad de la secuenciación y agrega y genera informes de los resultados de llamado de variantes.

**Mensaje central de la demostración**: Automatizar el QC de datos de secuenciación y generar instantáneamente informes de agregación de variantes. Garantizar la confiabilidad del análisis.

**Tiempo estimado**: 3–5 minutos

---

## Target Audience & Persona

| Ítem | Detalle |
|------|---------|
| **Cargo** | Bioinformático / Investigador de análisis genómico |
| **Tareas diarias** | QC de datos de secuenciación, llamado de variantes, interpretación de resultados |
| **Desafío** | Verificar manualmente el QC de grandes volúmenes de muestras consume mucho tiempo |
| **Resultado esperado** | Automatización del QC y eficiencia en la agregación de variantes |

### Persona: Kato-san (Bioinformático)

- Procesa datos de secuenciación de más de 100 muestras por semana
- Necesita detección temprana de muestras que no cumplen los criterios de QC
- "Quiero enviar automáticamente solo las muestras que pasan el QC al análisis downstream"

---

## Demo Scenario: QC de lote de secuenciación

### Visión general del flujo de trabajo

```
Archivos FASTQ/BAM    Análisis QC    Evaluación de calidad    Agregación de variantes
(100+ muestras)    →  Cálculo de   →  Filtro Pass/Fail    →   Generación de informes
                      métricas
```

---

## Storyboard (5 secciones / 3–5 minutos)

### Section 1: Problem Statement (0:00–0:45)

**Resumen de narración**:
> Más de 100 muestras de datos de secuenciación por semana. Si muestras de baja calidad se mezclan en el análisis downstream, la confiabilidad de los resultados completos disminuye.

**Key Visual**: Lista de archivos de datos de secuenciación

### Section 2: Pipeline Trigger (0:45–1:30)

**Resumen de narración**:
> Después de completar la ejecución de secuenciación, el pipeline de QC se inicia automáticamente. Todas las muestras se procesan en paralelo.

**Key Visual**: Inicio del flujo de trabajo, lista de muestras

### Section 3: QC Metrics (1:30–2:30)

**Resumen de narración**:
> Cálculo de métricas de QC para cada muestra: número de lecturas, tasa Q30, tasa de mapeo, profundidad de cobertura, tasa de duplicación.

**Key Visual**: Procesamiento de cálculo de métricas de QC, lista de métricas

### Section 4: Quality Filtering (2:30–3:45)

**Resumen de narración**:
> Evaluación Pass/Fail basada en criterios de QC. Clasificación de causas de muestras Fail (lecturas de baja calidad, baja cobertura, etc.).

**Key Visual**: Resultados de evaluación Pass/Fail, clasificación de causas Fail

### Section 5: Variant Summary (3:45–5:00)

**Resumen de narración**:
> Agregación de resultados de llamado de variantes de muestras que pasan el QC. Comparación entre muestras, distribución de variantes, generación de informe de resumen con IA.

**Key Visual**: Informe de agregación de variantes (resumen estadístico + interpretación con IA)

---

## Screen Capture Plan

| # | Pantalla | Sección |
|---|----------|---------|
| 1 | Lista de datos de secuenciación | Section 1 |
| 2 | Pantalla de inicio del pipeline | Section 2 |
| 3 | Resultados de métricas de QC | Section 3 |
| 4 | Resultados de evaluación Pass/Fail | Section 4 |
| 5 | Informe de agregación de variantes | Section 5 |

---

## Narration Outline

| Sección | Tiempo | Mensaje clave |
|---------|--------|---------------|
| Problem | 0:00–0:45 | "La mezcla de muestras de baja calidad compromete la confiabilidad del análisis completo" |
| Trigger | 0:45–1:30 | "El QC comienza automáticamente al completar la ejecución" |
| Metrics | 1:30–2:30 | "Cálculo de métricas de QC principales para todas las muestras" |
| Filtering | 2:30–3:45 | "Evaluación automática Pass/Fail basada en criterios" |
| Summary | 3:45–5:00 | "Generación instantánea de agregación de variantes y resumen con IA" |

---

## Sample Data Requirements

| # | Datos | Uso |
|---|-------|-----|
| 1 | Métricas FASTQ de alta calidad (20 muestras) | Línea base |
| 2 | Muestras de baja calidad (Q30 < 80%, 3 casos) | Demostración de detección Fail |
| 3 | Muestras de baja cobertura (2 casos) | Demostración de clasificación |
| 4 | Resultados de llamado de variantes (resumen VCF) | Demostración de agregación |

---

## Timeline

### Alcanzable en 1 semana

| Tarea | Tiempo requerido |
|-------|------------------|
| Preparación de datos de QC de muestras | 3 horas |
| Verificación de ejecución del pipeline | 2 horas |
| Captura de pantallas | 2 horas |
| Creación de guion de narración | 2 horas |
| Edición de video | 4 horas |

### Future Enhancements

- Monitoreo de secuenciación en tiempo real
- Generación automática de informes clínicos
- Análisis integrado multiómico

---

## Technical Notes

| Componente | Rol |
|------------|-----|
| Step Functions | Orquestación de flujo de trabajo |
| Lambda (QC Calculator) | Cálculo de métricas de QC de secuenciación |
| Lambda (Quality Filter) | Evaluación y clasificación Pass/Fail |
| Lambda (Variant Aggregator) | Agregación de variantes |
| Lambda (Report Generator) | Generación de informe de resumen mediante Bedrock |

### Fallback

| Escenario | Respuesta |
|-----------|-----------|
| Retraso en procesamiento de datos de gran volumen | Ejecutar con subconjunto |
| Retraso de Bedrock | Mostrar informe pregenerado |

---

*Este documento es una guía de producción de video de demostración para presentaciones técnicas.*

---

## Capturas de pantalla UI/UX verificadas

Siguiendo la misma política que las demostraciones de Phase 7 UC15/16/17 y UC6/11/14, se enfocan en **pantallas UI/UX que los usuarios finales ven realmente en sus tareas diarias**. Las vistas para técnicos (gráficos de Step Functions, eventos de stack de CloudFormation, etc.) se consolidan en `docs/verification-results-*.md`.

### Estado de verificación de este caso de uso

- ✅ **Ejecución E2E**: Confirmado en Phase 1-6 (ver README raíz)
- 📸 **Recaptura UI/UX**: ✅ Capturado en verificación de redespliegue 2026-05-10 (confirmado gráfico de Step Functions UC7, ejecución exitosa de Lambda)
- 📸 **Captura UI/UX (Phase 8 Theme D)**: ✅ Captura SUCCEEDED completada (commit 2b958db — redesplegado después de corrección IAM S3AP, todos los pasos exitosos en 3:03)
- 🔄 **Método de reproducción**: Consultar "Guía de captura" al final de este documento

### Capturado en verificación de redespliegue 2026-05-10 (centrado en UI/UX)

#### UC7 Step Functions Graph view (SUCCEEDED)

![UC7 Step Functions Graph view (SUCCEEDED)](../../../../docs/screenshots/masked/uc7-demo/uc7-stepfunctions-graph.png)

Step Functions Graph view es la pantalla más importante para el usuario final que visualiza el estado de ejecución de cada Lambda / Parallel / Map state mediante colores.

#### UC7 Step Functions Graph (SUCCEEDED — Recaptura Phase 8 Theme D)

![UC7 Step Functions Graph (SUCCEEDED)](../../../../docs/screenshots/masked/uc7-demo/step-functions-graph-succeeded.png)

Redesplegado después de corrección IAM S3AP. Todos los pasos SUCCEEDED (3:03).

#### UC7 Step Functions Graph (Vista ampliada — Detalle de cada paso)

![UC7 Step Functions Graph (Vista ampliada)](../../../../docs/screenshots/masked/uc7-demo/step-functions-graph-zoomed.png)

### Capturas de pantalla existentes (de Phase 1-6 aplicables)

#### UC7 Resultados de análisis genómico de Comprehend Medical (Cross-Region us-east-1)

![UC7 Resultados de análisis genómico de Comprehend Medical (Cross-Region us-east-1)](../../../../docs/screenshots/masked/phase2/phase2-comprehend-medical-genomics-analysis-fullpage.png)


### Pantallas UI/UX objetivo durante reverificación (lista de captura recomendada)

- Bucket de salida S3 (fastq-qc/, variant-summary/, entities/)
- Resultados de consulta Athena (agregación de frecuencia de variantes)
- Entidades médicas de Comprehend Medical (Genes, Diseases, Mutations)
- Informe de investigación generado por Bedrock

### Guía de captura

1. **Preparación previa**:
   - Verificar requisitos previos con `bash scripts/verify_phase7_prerequisites.sh` (existencia de VPC/S3 AP común)
   - Empaquetar Lambda con `UC=genomics-pipeline bash scripts/package_generic_uc.sh`
   - Desplegar con `bash scripts/deploy_generic_ucs.sh UC7`

2. **Colocación de datos de muestra**:
   - Subir archivos de muestra al prefijo `fastq/` a través de S3 AP Alias
   - Iniciar Step Functions `fsxn-genomics-pipeline-demo-workflow` (entrada `{}`)

3. **Captura** (cerrar CloudShell/terminal, enmascarar nombre de usuario en la parte superior derecha del navegador):
   - Vista general del bucket de salida S3 `fsxn-genomics-pipeline-demo-output-<account>`
   - Vista previa de JSON de salida AI/ML (referencia al formato `build/preview_*.html`)
   - Notificación por correo electrónico SNS (si aplica)

4. **Procesamiento de enmascaramiento**:
   - Enmascaramiento automático con `python3 scripts/mask_uc_demos.py genomics-pipeline-demo`
   - Enmascaramiento adicional según `docs/screenshots/MASK_GUIDE.md` (si es necesario)

5. **Limpieza**:
   - Eliminar con `bash scripts/cleanup_generic_ucs.sh UC7`
   - Liberación de ENI de Lambda VPC en 15-30 minutos (especificación de AWS)

---

## Escenario FlexClone: ramificación FlexClone por investigador de un conjunto de datos de referencia

### Descripción general

Un gran conjunto de datos de genoma de referencia (cientos de GB) se entrega a cada investigador como una copia independiente con permiso de escritura.
Con FlexClone solo se conserva físicamente una copia, y cada investigador puede ejecutar sus análisis en un entorno independiente.

**Valor de FlexClone**:
- Entregar al instante a cada investigador una copia de un conjunto de datos de referencia de cientos de GB
- Cada investigador puede escribir de forma independiente (sin conflictos entre resultados de análisis)
- Control de acceso seguro con NFSv4.1 (asignación de UID/GID por investigador)
- Reproducibilidad de la investigación mediante el seguimiento del linaje de datos

### Arquitectura

```
Reference Genome Dataset (Parent Volume, 500GB)
    │
    ├── Snapshot: reference_v3.2
    │
    ├── FlexClone: genomics_study_a → NFSv4.1 Mount → Researcher A
    ├── FlexClone: genomics_study_b → NFSv4.1 Mount → Researcher B
    └── FlexClone: genomics_study_c → NFSv4.1 Mount → Researcher C
                                              │
                                              └── S3AP → Lambda → Lineage Tracking
```

### Requisitos previos

```bash
# Configurar las variables de entorno
export STACK_NAME="fsxn-flexclone-pipeline"
export ONTAP_MGMT_IP="10.0.1.100"
export ONTAP_SECRET="fsxn/ontap-credentials"
export SVM_UUID="xxxxxxxx-xxxx-xxxx-xxxx-xxxxxxxxxxxx"
export REFERENCE_VOLUME_UUID="xxxxxxxx-xxxx-xxxx-xxxx-xxxxxxxxxxxx"
export S3AP_ALIAS="fsxn-genomics-s3ap-xxx-ext-s3alias"
export S3AP_NAME="fsxn-genomics-s3ap"
export SNS_TOPIC_ARN="arn:aws:sns:ap-northeast-1:123456789012:genomics-notifications"
export VPC_ID="vpc-xxx"
export SUBNET_IDS="subnet-aaa,subnet-bbb"
export SG_ID="sg-xxx"
```

### Step 1: Desplegar la canalización

```bash
# Requisito: se necesita AWS SAM CLI. sam build empaqueta automáticamente el código y la capa compartida.
sam build

sam deploy \
  --stack-name "${STACK_NAME}" \
  --parameter-overrides \
    SvmUuid="${SVM_UUID}" \
    S3AccessPointAlias="${S3AP_ALIAS}" \
    S3AccessPointName="${S3AP_NAME}" \
    VpcId="${VPC_ID}" \
  --capabilities CAPABILITY_NAMED_IAM \
  --resolve-s3
```

### Step 2: Crear un FlexClone por investigador

```bash
# Lista de investigadores
RESEARCHERS=("researcher_a" "researcher_b" "researcher_c")
SNAPSHOT_NAME="reference_v3.2_$(date +%Y%m%d)"

# Crear un FlexClone para cada investigador
for RESEARCHER in "${RESEARCHERS[@]}"; do
  aws stepfunctions start-execution \
    --state-machine-arn "arn:aws:states:ap-northeast-1:123456789012:stateMachine:fsxn-s3ap-flexclone-pipeline" \
    --input '{
      "volume_uuid": "'"${REFERENCE_VOLUME_UUID}"'",
      "snapshot_name": "'"${SNAPSHOT_NAME}"'",
      "clone_name": "genomics_'"${RESEARCHER}"'",
      "junction_path": "/genomics/'"${RESEARCHER}"'",
      "security_style": "unix",
      "s3ap_alias": "'"${S3AP_ALIAS}"'",
      "file_prefix": "genomics/'"${RESEARCHER}"'/",
      "output_prefix": "genomics/'"${RESEARCHER}"'/_lineage/",
      "operation": "list_and_metadata",
      "process_files": true,
      "create_cifs_share": false
    }' &
done
wait
echo "All researcher FlexClones created"
```

### Step 3: Montaje NFSv4.1 por los investigadores

```bash
# Montaje NFSv4.1 (desde la estación de trabajo de un investigador)
sudo mount -t nfs -o vers=4.1,hard,timeo=600,retrans=2 \
  "${ONTAP_MGMT_IP}:/genomics/researcher_a" /mnt/genomics_data

# Comprobar los datos de referencia
ls /mnt/genomics_data/
# → hg38.fa  hg38.fa.fai  dbsnp_146.vcf  ...

# Escribir resultados de análisis propios del investigador (el volumen padre no se ve afectado)
mkdir -p /mnt/genomics_data/results/
# bwa mem hg38.fa sample.fastq > /mnt/genomics_data/results/aligned.sam
```

### Step 4: Comprobar el linaje de datos

```bash
# Comprobar los metadatos de linaje a través del S3 AP
aws s3 cp "s3://${S3AP_ALIAS}/genomics/researcher_a/_lineage/manifest.json" - | python3 -m json.tool
```

### Salida esperada

```json
{
  "clone_result": {
    "clone_name": "genomics_researcher_a",
    "clone_uuid": "abc12345-...",
    "junction_path": "/genomics/researcher_a",
    "status": "created"
  },
  "process_result": {
    "file_count": 47,
    "processed": 47,
    "output_key": "genomics/researcher_a/_lineage/manifest.json"
  }
}
```

### Limpieza

```bash
# Eliminar los FlexClone al terminar la investigación
for RESEARCHER in "${RESEARCHERS[@]}"; do
  echo "Deleting FlexClone: genomics_${RESEARCHER}"
done

# Eliminar la pila
aws cloudformation delete-stack --stack-name "${STACK_NAME}"
aws cloudformation wait stack-delete-complete --stack-name "${STACK_NAME}"
```

### Referencias

- [Guía FlexClone Serverless Patterns](../../../../docs/guides/flexclone-serverless-patterns-en.md)
- [AWS Docs: Process files serverlessly using Lambda](https://docs.aws.amazon.com/fsx/latest/ONTAPGuide/tutorial-process-files-with-lambda.html)

---

## Documentación relacionada

> Si el despliegue o la ejecución fallan, consulte la [guía de despliegue](../../../../docs/en/deployment-guide.md#troubleshooting) común.
> Recoge los errores de despliegue habituales y los síntomas de «ejecución correcta pero sin resultados».
