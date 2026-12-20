# Comercial Andina — Controles de seguridad y funcionamiento (Tarea 4)

**Objetivo:** detectar con comprobaciones automatizadas que una aplicación puede estar *disponible* y aun así tener una **configuración incorrecta** o **componentes vulnerables**, y decidir la entrega con evidencias.

Todas las comprobaciones usan **la misma imagen**, la v2.0 publicada en la Tarea 3, que nunca se reconstruye:

```
ghcr.io/dasanchez1992/sanchez_danilo_tarea3@sha256:2b7e45ba50fd43258bb2310ccba812f410526ede42626917f7a092287af3b181
```

## 1. Control operativo: resultados de los tres escenarios

Criterios de aceptación: `/salud` con HTTP 200, `/pedidos/limite` igual a **5**, tasa de errores ≤ 1 % y latencia p90 ≤ 500 ms. Cada escenario hace 20 solicitudes (10 a `/salud` y 10 a `/pedidos/limite`). Cuenta como error cualquier respuesta HTTP incorrecta o resultado funcional distinto del esperado.

| Escenario | `LIMITE_PEDIDOS` configurado | /salud | Límite observado | Errores | Tasa de errores | Latencia p90 (real) | Decisión | Ejecución |
|---|---|---|---|---|---|---|---|---|
| Inicial | 5 | 10/10 HTTP 200 ✅ | 5 ✅ | 0/20 | 0,0 % ✅ | 0,62 ms ✅ | ✅ ACEPTADA | [Run 50570452203](https://github.com/Dasanchez1992/Sanchez_Danilo_Tarea4/actions/runs/50570452203) · commit [`a743648`](https://github.com/Dasanchez1992/Sanchez_Danilo_Tarea4/commit/a743648e7d57c9d20feb785dea8c9c62a14f02ad) |
| Problemático | 20 | 10/10 HTTP 200 ✅ | 20 ❌ | 10/20 | **50,0 %** ❌ | 0,77 ms ✅ | ❌ RECHAZADA (ejecución fallida) | [Run 50570835883](https://github.com/Dasanchez1992/Sanchez_Danilo_Tarea4/actions/runs/50570835883) · commit [`f915220`](https://github.com/Dasanchez1992/Sanchez_Danilo_Tarea4/commit/f915220) |
| Recuperado | 5 | 10/10 HTTP 200 ✅ | 5 ✅ | 0/20 | 0,0 % ✅ | 0,58 ms ✅ | ✅ ACEPTADA | [Run 50570967245](https://github.com/Dasanchez1992/Sanchez_Danilo_Tarea4/actions/runs/50570967245) · commit [`a92fbb4`](https://github.com/Dasanchez1992/Sanchez_Danilo_Tarea4/commit/a92fbb4) |

- **Problemático:** la aplicación estaba **disponible**, porque `/salud` respondió siempre HTTP 200, pero **funcionalmente incorrecta**. Las 10 respuestas de `/pedidos/limite` devolvieron 20 pedidos en lugar de 5, y la tasa de errores subió al 50 %. El workflow terminó con `Entrega RECHAZADA: funcionalidad_limite: límites observados: 20 (criterio límite = 5); tasa_errores: 50.0 % (10/20) (criterio <= 1 %)`. Un control basado solo en `/salud` no habría detectado el problema.
- **Recuperado:** solo se corrigió la configuración en [`despliegue/control.env`](despliegue/control.env) (`LIMITE_PEDIDOS=20` → `5`). La imagen sigue siendo la misma (mismo digest) y no se reconstruyó.
- **Latencias:** las métricas reales se registran siempre, incluso cuando la entrega se rechaza. Los valores son muy bajos porque la medición se hace dentro del mismo runner (`127.0.0.1`). El JSON completo y el reporte de cada escenario están en el artefacto `control-operativo-*` de su ejecución.

## 2. Análisis de vulnerabilidades (Trivy)

[Run 50570664271 — Análisis de vulnerabilidades (Trivy)](https://github.com/Dasanchez1992/Sanchez_Danilo_Tarea4/actions/runs/50570664271). Trivy v0.77.0 analizó la imagen v2.0 por digest (base `python:3.12-slim`, Debian 13.8). Las evidencias están en el artefacto `evidencias-trivy` (JSON, SBOM CycloneDX y listados).

| Severidad | Cantidad | Con corrección disponible |
|---|---|---|
| CRITICAL | 0 | — |
| HIGH | 51 (15 CVE únicos, todos en paquetes de Debian) | 0 |
| MEDIUM | 77 (5 en `pip`) | 5, todas en `pip` |
| LOW | 69 (1 en `pip`) | 1, en `pip` |
| UNKNOWN | 11 | 0 |

El control de seguridad, que bloquea si hay **CRITICAL con corrección disponible** (`--severity CRITICAL --ignore-unfixed --exit-code 1`, como en clase), **pasa**.

### Hallazgo relevante

**CVE-2026-6357 — `pip` 25.0.1 (MEDIUM, corregido en pip 26.1):** permite ejecución arbitraria de código o divulgación de información al instalar un *wheel* malicioso. Es relevante porque **tiene corrección disponible** y porque `pip` **no es necesario en tiempo de ejecución**: la aplicación solo usa la biblioteca estándar de Python. Es superficie de ataque innecesaria dentro de la imagen. En el mismo `pip` aparecen otros 5 CVE con corrección: CVE-2026-8643, CVE-2026-3219, CVE-2026-13346, CVE-2025-8869 y CVE-2026-1703.

**Acción recomendada:** en la próxima versión de la imagen, eliminar `pip` de la imagen final o actualizarlo a ≥ 26.2. Por ejemplo, en el `Dockerfile`, antes de `USER`:

```dockerfile
RUN python -m pip uninstall -y pip
```

Después hay que reconstruir, volver a pasar el pipeline de comprobación y volver a analizar con Trivy. El hallazgo debería desaparecer y el control operativo debería seguir aceptando la entrega.

**Sobre los 51 HIGH sin corrección** (por ejemplo, `libsqlite3-0` CVE-2026-119586 y CVE-2026-154739, `ncurses` CVE-2025-69720, `util-linux` CVE-2026-76642): por ahora Debian no publica una versión corregida, y la aplicación no usa sqlite, ncurses ni util-linux. **Medida preventiva:** mantener el control que bloquea CRITICAL corregibles y programar un análisis periódico (por ejemplo, semanal con `schedule`) para reconstruir la imagen sobre la base `python:3.12-slim` actualizada en cuanto haya parches. También se puede evaluar una base más mínima (por ejemplo, *distroless*), que reduce el número de paquetes del sistema. Que estén excluidos del bloqueo no significa que sean seguros: se revisan y se aceptan como riesgo residual mientras no haya corrección.

## Scripts y workflows

| Archivo | Función |
|---|---|
| [`scripts/medir_portal.py`](scripts/medir_portal.py) | Adaptado del script de clase. Hace 20 o más solicitudes alternando `/salud` y `/pedidos/limite` y evalúa disponibilidad, funcionalidad (límite esperado), tasa de errores y p90 (método de rango más próximo). Guarda JSON y Markdown y devuelve código 1 si la entrega se rechaza. |
| [`despliegue/control.env`](despliegue/control.env) | Imagen por digest y configuración aplicada (`LIMITE_PEDIDOS`) para el escenario. |
| [`.github/workflows/control-operativo.yml`](.github/workflows/control-operativo.yml) | Descarga la imagen publicada y la ejecuta con la configuración del escenario. Mide, registra las métricas reales (resumen, anotación y artefacto) y **falla** si algún indicador no cumple. Se ejecuta al cambiar `despliegue/control.env`, o manualmente. |
| [`.github/workflows/seguridad.yml`](.github/workflows/seguridad.yml) | Trivy (acción fijada por SHA, como en clase): inventario JSON, SBOM CycloneDX, resumen de hallazgos y control que bloquea CRITICAL con corrección. |
| `ci.yml` y `entornos.yml` | Heredados de la Tarea 3 (pruebas y comprobación de la imagen, y entornos dev/test). En esta tarea la publicación en GHCR solo se hace bajo demanda, porque se reutiliza la imagen de la Tarea 3. |

Ejecución local del control (con la imagen v2.0 en `localhost:8080` y `APP_ENV=test`):

```bash
python scripts/medir_portal.py --url http://localhost:8080 --version 2.0 --limite-esperado 5
```

> La primera ejecución de `ci.yml` en este repositorio ([run 50570452154](https://github.com/Dasanchez1992/Sanchez_Danilo_Tarea4/actions/runs/50570452154)) intentó publicar una imagen nueva en GHCR y el registro la rechazó (`denied`). Como la Tarea 4 debe usar la imagen ya publicada en la Tarea 3, la publicación quedó desactivada salvo ejecución manual. Las ejecuciones siguientes de `ci.yml` son satisfactorias.
