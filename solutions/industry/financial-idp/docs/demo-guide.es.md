# Procesamiento Automático de Contratos y Facturas — Demo Guide

🌐 **Language / 言語**: [日本語](demo-guide.md) | [English](demo-guide.en.md) | [한국어](demo-guide.ko.md) | [简体中文](demo-guide.zh-CN.md) | [繁體中文](demo-guide.zh-TW.md) | [Français](demo-guide.fr.md) | [Deutsch](demo-guide.de.md) | Español

> Nota: Esta traducción ha sido producida por Amazon Bedrock Claude. Las contribuciones para mejorar la calidad de la traducción son bienvenidas.

## Executive Summary

Esta demostración presenta un pipeline automatizado de procesamiento de contratos y facturas. Combina la extracción de texto mediante OCR y la extracción de entidades para generar automáticamente datos estructurados a partir de documentos no estructurados.

**Mensaje central de la demostración**: Digitalizar automáticamente contratos y facturas en papel, y extraer y estructurar instantáneamente información importante como montos, fechas y socios comerciales.

**Duración estimada**: 3–5 minutos

---

## Target Audience & Persona

| Elemento | Detalle |
|------|------|
| **Cargo** | Gerente del Departamento de Contabilidad / Responsable de Gestión de Contratos |
| **Tareas diarias** | Procesamiento de facturas, gestión de contratos, aprobación de pagos |
| **Desafío** | El ingreso manual de grandes volúmenes de documentos en papel consume mucho tiempo |
| **Resultado esperado** | Automatización del procesamiento de documentos y reducción de errores de entrada |

### Persona: Sr. Yamada (Líder del Departamento de Contabilidad)

- Procesa más de 200 facturas mensualmente
- Los errores y retrasos por entrada manual son un desafío
- "Quiero extraer automáticamente el monto y la fecha de vencimiento cuando llega una factura"

---

## Demo Scenario: Procesamiento por lotes de facturas

### Visión general del flujo de trabajo

```
Escaneo de          Procesamiento      Extracción de       Datos
documentos             OCR             entidades y      estructurados
(PDF/imagen)   →   Extracción de  →   clasificación  →  Salida (JSON)
                      texto            (Análisis AI)
```

---

## Storyboard (5 secciones / 3–5 minutos)

### Section 1: Problem Statement (0:00–0:45)

**Resumen de la narración**:
> Más de 200 facturas llegan mensualmente. Ingresar manualmente montos, fechas y socios comerciales consume tiempo y genera errores.

**Key Visual**: Lista de numerosos archivos PDF de facturas

### Section 2: Document Upload (0:45–1:30)

**Resumen de la narración**:
> Simplemente colocando los documentos escaneados en el servidor de archivos, el pipeline de procesamiento automático se activa.

**Key Visual**: Carga de archivos → Activación automática del flujo de trabajo

### Section 3: OCR & Extraction (1:30–2:30)

**Resumen de la narración**:
> El OCR extrae el texto y la AI determina el tipo de documento. Clasifica automáticamente facturas, contratos y recibos, y extrae campos importantes de cada documento.

**Key Visual**: Progreso del procesamiento OCR, resultados de clasificación de documentos

### Section 4: Structured Output (2:30–3:45)

**Resumen de la narración**:
> Los resultados de extracción se generan como datos estructurados. Montos, fechas de vencimiento, nombres de socios comerciales, números de factura, etc., están disponibles en formato JSON.

**Key Visual**: Tabla de resultados de extracción (número de factura, monto, fecha de vencimiento, socio comercial)

### Section 5: Validation & Report (3:45–5:00)

**Resumen de la narración**:
> La AI evalúa la confiabilidad de los resultados de extracción y marca elementos de baja confianza. El informe de resumen de procesamiento permite comprender el estado general del procesamiento.

**Key Visual**: Resultados con puntuación de confianza, informe de resumen de procesamiento

---

## Screen Capture Plan

| # | Pantalla | Sección |
|---|------|-----------|
| 1 | Lista de archivos PDF de facturas | Section 1 |
| 2 | Activación automática del flujo de trabajo | Section 2 |
| 3 | Procesamiento OCR y resultados de clasificación de documentos | Section 3 |
| 4 | Salida de datos estructurados (JSON/tabla) | Section 4 |
| 5 | Informe de resumen de procesamiento | Section 5 |

---

## Narration Outline

| Sección | Tiempo | Mensaje clave |
|-----------|------|--------------|
| Problem | 0:00–0:45 | "Procesar manualmente 200 facturas al mes es insostenible" |
| Upload | 0:45–1:30 | "El procesamiento automático comienza solo con colocar el archivo" |
| OCR | 1:30–2:30 | "OCR + AI para clasificación de documentos y extracción de campos" |
| Output | 2:30–3:45 | "Disponible inmediatamente como datos estructurados" |
| Report | 3:45–5:00 | "La evaluación de confianza identifica áreas que requieren verificación humana" |

---

## Sample Data Requirements

| # | Datos | Uso |
|---|--------|------|
| 1 | PDF de facturas (10 archivos) | Objetivo principal de procesamiento |
| 2 | PDF de contratos (3 archivos) | Demostración de clasificación de documentos |
| 3 | Imágenes de recibos (3 archivos) | Demostración de OCR de imágenes |
| 4 | Escaneos de baja calidad (2 archivos) | Demostración de evaluación de confianza |

---

## Timeline

### Alcanzable en 1 semana

| Tarea | Tiempo requerido |
|--------|---------|
| Preparación de documentos de muestra | 3 horas |
| Verificación de ejecución del pipeline | 2 horas |
| Captura de pantallas | 2 horas |
| Creación de guion de narración | 2 horas |
| Edición de video | 4 horas |

### Future Enhancements

- Integración automática con sistemas contables
- Integración de flujo de trabajo de aprobación
- Soporte de documentos multilingües (inglés, chino)

---

## Technical Notes

| Componente | Rol |
|--------------|------|
| Step Functions | Orquestación del flujo de trabajo |
| Lambda (OCR Processor) | Extracción de texto de documentos mediante Textract |
| Lambda (Entity Extractor) | Extracción de entidades mediante Bedrock |
| Lambda (Classifier) | Clasificación de tipo de documento |
| Amazon Athena | Análisis agregado de datos extraídos |

### Fallback

| Escenario | Respuesta |
|---------|------|
| Baja precisión de OCR | Usar texto preprocesado |
| Latencia de Bedrock | Mostrar resultados pregenerados |

---

*Este documento es una guía de producción de video de demostración para presentaciones técnicas.*

---

## Acerca del destino de salida: FSx for ONTAP S3 Access Point (Pattern A)

UC2 financial-idp está clasificado como **Pattern A: Native S3AP Output**
(consulte `docs/output-destination-patterns.md`).

**Diseño**: Los resultados de OCR de facturas, metadatos estructurados y resúmenes de BedRock se escriben todos a través del FSx for ONTAP S3 Access Point
en el **mismo volumen FSx for ONTAP** que los PDF de facturas originales. No se
crean buckets S3 estándar (patrón "no data movement").

**Parámetros de CloudFormation**:
- `S3AccessPointAlias`: S3 AP Alias para lectura de datos de entrada
- `S3AccessPointOutputAlias`: S3 AP Alias para escritura de salida (puede ser el mismo que el de entrada)

**Ejemplo de despliegue**:
```bash
# 前提: AWS SAM CLI が必要です。sam build がコードと共有レイヤーを自動でパッケージングします。
sam build

sam deploy \
  --stack-name fsxn-financial-idp-demo \
  --parameter-overrides \
    S3AccessPointAlias=eda-demo-s3ap-XYZ-ext-s3alias \
    S3AccessPointOutputAlias=eda-demo-s3ap-XYZ-ext-s3alias \
    ... (otros parámetros obligatorios)
```

**Vista desde usuarios SMB/NFS**:
```
/vol/invoices/
  ├── 2026/05/invoice_001.pdf          # Factura original
  └── summaries/2026/05/                # Resumen generado por AI (dentro del mismo volumen)
      └── invoice_001.json
```

Para las limitaciones de las especificaciones de AWS, consulte
[la sección "Limitaciones de las especificaciones de AWS y soluciones alternativas" del README del proyecto](../README.md#aws-仕様上の制約と回避策)
y [`docs/output-destination-patterns.md`](../../../../docs/output-destination-patterns.md).

---

## Capturas de pantalla de UI/UX verificadas

Siguiendo la misma política que las demostraciones de Phase 7 UC15/16/17 y UC6/11/14, se enfocan en **pantallas de UI/UX que los usuarios finales ven realmente en sus tareas diarias**. Las vistas para técnicos (gráfico de Step Functions, eventos de stack de CloudFormation, etc.) se consolidan en `docs/verification-results-*.md`.

### Estado de verificación de este caso de uso

- ⚠️ **Verificación E2E**: Solo funciones parciales (se recomienda verificación adicional en entorno de producción)
- 📸 **Captura de UI/UX**: ✅ SFN Graph completado (Phase 8 Theme D, commit 081cc66)

### Capturado en la verificación de redespliegue del 2026-05-10 (centrado en UI/UX)

#### Vista de gráfico de Step Functions de UC2 (SUCCEEDED)

![Vista de gráfico de Step Functions de UC2 (SUCCEEDED)](../../../../docs/screenshots/masked/uc2-demo/uc2-stepfunctions-graph.png)

La vista de gráfico de Step Functions es la pantalla más importante para el usuario final, que visualiza con colores el estado de ejecución de cada estado Lambda / Parallel / Map.

### Capturas de pantalla existentes (de Phase 1-6 aplicables)

![Vista de gráfico de Step Functions de UC2 (SUCCEEDED)](../../../../docs/screenshots/masked/uc2-demo/step-functions-graph-succeeded.png)

### Pantallas de UI/UX objetivo durante la reverificación (lista de capturas recomendadas)

- Bucket de salida S3 (textract-results/, comprehend-entities/, reports/)
- JSON de resultados de OCR de Textract (campos extraídos de contratos y facturas)
- Resultados de detección de entidades de Comprehend (nombres de organizaciones, fechas, montos)
- Informe de resumen generado por Bedrock

### Guía de captura

1. **Preparación previa**:
   - Verificar requisitos previos con `bash scripts/verify_phase7_prerequisites.sh` (presencia de VPC/S3 AP común)
   - Empaquetar Lambda con `UC=financial-idp bash scripts/package_generic_uc.sh`
   - Desplegar con `bash scripts/deploy_generic_ucs.sh UC2`

2. **Colocación de datos de muestra**:
   - Cargar archivos de muestra al prefijo `invoices/` a través del S3 AP Alias
   - Iniciar Step Functions `fsxn-financial-idp-demo-workflow` (entrada `{}`)

3. **Captura** (cerrar CloudShell/terminal, enmascarar nombre de usuario en la parte superior derecha del navegador):
   - Vista general del bucket de salida S3 `fsxn-financial-idp-demo-output-<account>`
   - Vista previa de JSON de salida de AI/ML (referencia al formato `build/preview_*.html`)
   - Notificación por correo electrónico de SNS (si aplica)

4. **Procesamiento de enmascaramiento**:
   - Enmascaramiento automático con `python3 scripts/mask_uc_demos.py financial-idp-demo`
   - Enmascaramiento adicional según `docs/screenshots/MASK_GUIDE.md` (si es necesario)

5. **Limpieza**:
   - Eliminar con `bash scripts/cleanup_generic_ucs.sh UC2`
   - Liberación de ENI de Lambda en VPC toma 15-30 minutos (especificación de AWS)

---

## Escenario FlexClone: FlexClone en un instante dado para auditorías trimestrales

### Descripción general

Activada por un evento de cumplimiento trimestral, se crea con FlexClone una copia en un instante dado del volumen de documentos financieros.
El equipo de auditoría obtiene un recurso compartido
SMB/NTFS de solo lectura, y los registros de linaje de datos proporcionan un rastro a prueba de manipulaciones.

**Valor de FlexClone**:
- Crear al instante la copia en un instante dado que exige la normativa
- Control de acceso de solo lectura para el equipo de auditoría mediante ACL de NTFS
- Detección de manipulación de datos mediante input_checksum (tamper evidence)
- Sin impacto en el volumen de producción (sin contención de E/S)

### Arquitectura

```
Compliance Event (Quarterly)
    │
    └── Step Functions Pipeline
            ├── Lambda: Create Snapshot (audit_Q2_2026)
            ├── Lambda: Create FlexClone (Read-Only Junction)
            ├── Lambda: Create CIFS Share (NTFS ACL)
            ├── Lambda: Record Lineage (input_checksum + timestamp)
            └── SNS: Notify Audit Team
```

### Requisitos previos

```bash
# Configurar las variables de entorno
export STACK_NAME="fsxn-flexclone-pipeline"
export ONTAP_MGMT_IP="10.0.1.100"
export ONTAP_SECRET="fsxn/ontap-credentials"
export SVM_UUID="xxxxxxxx-xxxx-xxxx-xxxx-xxxxxxxxxxxx"
export SVM_NAME="svm-finance"
export FINANCIAL_VOLUME_UUID="xxxxxxxx-xxxx-xxxx-xxxx-xxxxxxxxxxxx"
export S3AP_ALIAS="fsxn-finance-s3ap-xxx-ext-s3alias"
export S3AP_NAME="fsxn-finance-s3ap"
export SNS_TOPIC_ARN="arn:aws:sns:ap-northeast-1:123456789012:audit-notifications"
export VPC_ID="vpc-xxx"
export SUBNET_IDS="subnet-aaa,subnet-bbb"
export SG_ID="sg-xxx"
export QUARTER="Q2_2026"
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

### Step 2: Crear el FlexClone para la auditoría trimestral

```bash
# Ejecutar la canalización de auditoría
aws stepfunctions start-execution \
  --state-machine-arn "arn:aws:states:ap-northeast-1:123456789012:stateMachine:fsxn-s3ap-flexclone-pipeline" \
  --input '{
    "volume_uuid": "'"${FINANCIAL_VOLUME_UUID}"'",
    "snapshot_name": "audit_'"${QUARTER}"'_'"$(date +%Y%m%d_%H%M%S)"'",
    "clone_name": "audit_'"${QUARTER}"'",
    "junction_path": "/audit/'"${QUARTER}"'",
    "security_style": "ntfs",
    "s3ap_alias": "'"${S3AP_ALIAS}"'",
    "file_prefix": "audit/'"${QUARTER}"'/",
    "output_prefix": "audit/'"${QUARTER}"'/_lineage/",
    "operation": "list_and_metadata",
    "process_files": true,
    "create_cifs_share": true,
    "svm_name": "'"${SVM_NAME}"'",
    "share_name": "audit_'"${QUARTER}"'",
    "share_comment": "'"${QUARTER}"' Quarterly Audit - Read Only"
  }'
```

### Step 3: Acceso SMB del equipo de auditoría

```powershell
# Montar por SMB desde un cliente Windows (equipo de auditoría)
net use A: \\svm-finance.corp.local\audit_Q2_2026 /user:CORP\audit_team /persistent:yes

# Comprobar el acceso de solo lectura
dir A:\
# → contracts\  invoices\  statements\  ...

# Detección de manipulación: se rechazan las escrituras en archivos
echo test > A:\test.txt
# → Access is denied.
```

### Step 4: Comprobar los registros de linaje

```bash
# Comprobar los metadatos de linaje a través del S3 AP
aws s3 cp "s3://${S3AP_ALIAS}/audit/${QUARTER}/_lineage/manifest.json" - | python3 -m json.tool

# Salida esperada: lista de archivos + sumas de comprobación + marcas de tiempo
```

### Salida esperada

```json
{
  "snapshot_result": {
    "snapshot_name": "audit_Q2_2026_20260630_235959",
    "snapshot_uuid": "abc12345-...",
    "status": "created"
  },
  "clone_result": {
    "clone_name": "audit_Q2_2026",
    "clone_uuid": "def67890-...",
    "junction_path": "/audit/Q2_2026",
    "status": "created"
  },
  "process_result": {
    "file_count": 3847,
    "processed": 3847,
    "output_key": "audit/Q2_2026/_lineage/manifest.json"
  },
  "cifs_result": {
    "share_name": "audit_Q2_2026",
    "status": "created"
  }
}
```

### Limpieza

```bash
# Limpieza tras finalizar el período de auditoría
# Nota: comprobar el período de conservación exigido por la normativa antes de eliminar

# Eliminar el recurso compartido CIFS
# curl -X DELETE "https://${ONTAP_MGMT_IP}/api/protocols/cifs/shares/${SVM_UUID}/audit_${QUARTER}"

# Eliminar el FlexClone
# curl -X DELETE "https://${ONTAP_MGMT_IP}/api/storage/volumes/<clone_uuid>"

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
