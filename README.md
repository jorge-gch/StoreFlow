# StoreFlow — Sistema de Gestión Integral de Tienda

**StoreFlow** es una aplicación web administrativa moderna desarrollada en **Python + Django**, **SQLite**, **Bootstrap 5** y **Chart.js** para gestionar de forma centralizada inventario, ventas (POS), clientes, proveedores, compras, cuentas por cobrar/pagar, flujo financiero y reportes exportables a Excel y PDF.

---

## Características Principales

1. **Dashboard Ejecutivo en Tiempo Real (`core`)**:
   - KPIs dinámicos desde base de datos: ventas del día, ingresos, gastos, ganancia estimada, valorización de inventario (a costo y a precio de venta), alertas de bajo stock y cartera pendiente/vencida.
   - Gráfica financiera de últimos 6 meses (Ingresos, Egresos y Balance Neto) optimizada mediante agregación SQL (`TruncMonth`).
   - Últimas ventas, alertas de stock crítico, últimos movimientos de Kardex y feed de actividad reciente.
2. **Inventario y Kardex (`inventory`)**:
   - CRUD de productos y categorías con validación de SKU único, precios y existencias.
   - Búsqueda, filtros por categoría/disponibilidad, ordenamiento por columnas, paginación y valorización del conjunto filtrado.
   - Control atómico de entradas, salidas y ajustes físicos con historial completo en Kardex.
3. **Punto de Venta — POS (`sales`)**:
   - Catálogo interactivo con búsqueda instantánea, filtros por categoría, carrito en tiempo real y cálculo de cambio en efectivo.
   - Numeración correlativa automática (`FAC-000001`), soporte para efectivo, transferencia, crédito y pago parcial con fecha de vencimiento opcional.
   - Anulación controlada con reversión atómica de stock, deudas y movimientos financieros.
4. **Clientes y Cuentas por Cobrar (`customers`)**:
   - Directorio de clientes con ficha detallada, historial de compras y deuda acumulada (conteos y saldos optimizados mediante subconsultas anotadas, sin consultas N+1).
   - Control de créditos, progreso de pago, filtro de deudas vencidas, edición de fecha de vencimiento y registro atómico de abonos protegido con `@require_POST` y bloqueo de fila (`select_for_update`).
5. **Proveedores, Compras y Cuentas por Pagar (`suppliers`)**:
   - Directorio de proveedores (optimizado sin consultas N+1) y registro de órdenes de compra (`COM-000001`) con actualización opcional de costo unitario.
   - Anulación controlada de compras con validación agregada de stock, bloqueo de fila (`select_for_update`) y protección `@require_POST`.
   - Gestión de cuentas por pagar, vencimientos y registro de pagos a proveedores protegido con `@require_POST`.
6. **Finanzas — Ingresos y Egresos (`finance`)**:
   - Registro manual y automático sin doble contabilización (ventas/compras a crédito solo impactan caja al registrar abonos).
   - Filtros por período rápido (Hoy, 7 días, Mes actual), rango personalizado, tipo y categoría.
7. **Reportes y Analítica (`reports`)**:
   - Resúmenes por día, semana, mes o rango personalizado con gráficas de ventas, ingresos vs. egresos y evolución de inventario.
   - Exportación directa a **Excel (`.xlsx`)** con sanitización contra *formula injection* y a **PDF (`.pdf`)**.
8. **Seguridad, Accesibilidad y UX**:
   - Control de acceso basado en roles (`Administrador` y `Empleado`), protección contra Open Redirect, acciones mutables protegidas con `@require_POST` + CSRF y prevención de envíos duplicados.
   - Prevención de XSS mediante `json_script` y renderizado DOM seguro (`textContent`) en POS y Compras, sanitización de fórmulas en Excel, validación estricta de cargas y filtros GET y manejo seguro de errores sin exponer excepciones internas.
   - Mejoras de accesibilidad (WCAG): enlace de salto al contenido principal, `aria-current="page"` en el menú lateral, tarjetas del catálogo POS operables por teclado (`<button>`), etiquetas `for`/`id` en formularios y `aria-label` en botones solo-icono y paginación.
   - Notificaciones *toast* y modal de confirmación global.

---

## Tecnologías Utilizadas

- **Backend:** Python 3.12, Django 5.1
- **Base de Datos:** SQLite 3 (compatible con PostgreSQL en producción)
- **Frontend:** Django Templates, Bootstrap 5.3, Bootstrap Icons, Chart.js 4, CSS personalizado (diseño SaaS)
- **Exportación:** `openpyxl` (Excel), `reportlab` (PDF)

---

## Requisitos Previos

- Python **3.11** o superior
- `pip` y `venv`

---

## Instalación y Ejecución Local

### 1. Clonar el repositorio y crear el entorno virtual

```bash
git clone https://github.com/jorge-gch/StoreFlow.git
cd StoreFlow
python3 -m venv .venv
source .venv/bin/activate
```

### 2. Instalar dependencias

```bash
pip install -r requirements.txt
```

### 3. Configurar variables de entorno (opcional en desarrollo)

Consulta el archivo [`.env.example`](.env.example) para configurar las variables en producción:

| Variable | Descripción | Valor por defecto |
|---|---|---|
| `DJANGO_SECRET_KEY` | Clave secreta criptográfica de Django | Clave de desarrollo |
| `DJANGO_DEBUG` | Modo depuración (`True`/`False`) | `True` |
| `DJANGO_ALLOWED_HOSTS` | Hosts permitidos separados por coma | `127.0.0.1,localhost,testserver` |
| `DJANGO_CSRF_TRUSTED_ORIGINS` | Orígenes HTTPS confiables separados por coma | *(vacío)* |
| `DJANGO_SECURE_SSL_REDIRECT` | Forzar redirección HTTPS cuando `DEBUG=False` | `False` |

### 4. Configurar la base de datos y datos iniciales

```bash
python manage.py migrate
python manage.py setup_initial_data
```

El comando `setup_initial_data` crea las cuentas iniciales de demostración (visibles en el login únicamente cuando `DEBUG=True`):
- **Administrador:** `admin` / `admin1234`
- **Empleado:** `empleado` / `empleado1234`

### 5. Ejecutar el servidor de desarrollo

```bash
python manage.py runserver
```

Abre en tu navegador: `http://127.0.0.1:8000/`

---

## Estructura del Proyecto

```text
StoreFlow/
├── config/          # Configuración global de Django (settings, urls, wsgi/asgi)
├── core/            # Autenticación, perfiles, roles, dashboard principal y seed inicial
├── inventory/       # Productos, categorías y Kardex (movimientos de inventario)
├── sales/           # Punto de venta (POS), facturas y anulaciones
├── customers/       # Clientes, cuentas por cobrar y abonos
├── suppliers/       # Proveedores, compras de mercancía y cuentas por pagar
├── finance/         # Categorías y movimientos financieros (ingresos y egresos)
├── reports/         # Analítica, gráficas y exportadores Excel/PDF
├── static/          # Sistema de diseño CSS (styles.css) y utilidades JS (main.js)
├── templates/       # Plantillas HTML modulares (layout, sidebar, navbar y vistas)
├── .env.example     # Plantilla de variables de entorno
└── manage.py
```

---

## Pruebas Automatizadas

Ejecuta la verificación del sistema y toda la suite de **58 pruebas automatizadas** (modelos, permisos, seguridad XSS/`@require_POST`/Excel, validación de filtros GET, control de consultas N+1, POS, inventario, cartera, finanzas, reportes y consistencia E2E):

```bash
python manage.py check
python manage.py test
```
