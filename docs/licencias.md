# Licencias y atribuciones

## Decisión de publicación

Este repositorio carece de licencia propia explícita. La visibilidad pública permite
consultar el trabajo en GitHub. Para autorizar la reutilización del código, el
titular debe elegir los términos y verificar que puede conceder esos derechos.
Esta revisión no otorga una licencia. Consulta la [guía de GitHub](https://docs.github.com/en/repositories/managing-your-repositorys-settings-and-features/customizing-your-repository/licensing-a-repository).

Para una distribución abierta de la aplicación completa con la edición instalada
de PyQt6, la opción a evaluar primero es GPL-3.0-only. Antes de una distribución
con términos incompatibles, revisa la licencia comercial de Riverbank u otra
interfaz. Hay que evaluar por separado Qt y los componentes que se redistribuyan.
No se ha verificado la existencia de contratos comerciales ni la titularidad de
cada contribución. No se autoriza ni se empaqueta una distribución binaria aquí.

## Inventario de ejecución

Revisión de metadatos y avisos de los paquetes instalados en macOS con Python
3.13. Las versiones exactas y los hashes están en [requirements.txt](../requirements.txt).
Los identificadores resumen las licencias principales. Si se distribuyen ruedas,
bibliotecas nativas o ejecutables, inventaría también sus componentes internos
y conserva sus textos de licencia, avisos y obligaciones de código fuente aplicables.

| Paquete | Versión | Licencia declarada o principal |
|---|---|---|
| PyQt6 | 6.10.1 | GPL-3.0-only en la rueda instalada. [Opciones de Riverbank](https://www.riverbankcomputing.com/software/pyqt/) |
| PyQt6-Qt6 | 6.10.1 | LGPL v3 según el paquete. [Revisar módulos y obligaciones de Qt](https://www.qt.io/licensing/open-source-lgpl-obligations) |
| PyQt6-sip | 13.10.3 | BSD-2-Clause |
| NumPy | 2.4.6 | BSD-3-Clause, 0BSD, MIT, Zlib y CC0-1.0 |
| SciPy | 1.16.3 | BSD-3-Clause y avisos adicionales de bibliotecas incluidas |
| sounddevice | 0.5.3 | MIT. Revisar también [PortAudio](https://www.portaudio.com/license.html) si se incluye |
| cffi | 2.0.0 | MIT |
| pycparser | 2.23 | BSD-3-Clause |

Dependencias opcionales de [la API local](../requirements-lab.txt), agrupadas
según la licencia declarada en los metadatos de las ruedas instaladas:

| Licencia | Distribuciones |
|---|---|
| MIT | FastAPI, annotated-doc, annotated-types, anyio, h11, pydantic, pydantic-core, typing-inspection |
| BSD-3-Clause | Uvicorn, click, idna, Starlette |
| Apache-2.0 | opentelemetry-api |
| PSF-2.0 | typing-extensions |

La preparación del dataset invoca el ejecutable externo [FFmpeg](https://ffmpeg.org/legal.html).
Sus términos dependen de la compilación. Gitleaks, pip-audit y actionlint se usan
para desarrollo. Sus binarios quedan fuera del repositorio.

## Investigación y audio

- Avery Li-Chun Wang, [An Industrial-Strength Audio Search Algorithm](https://doi.org/10.5281/zenodo.1416340),
  ISMIR 2003. El proyecto es una implementación educativa independiente. El visor
  calcula sus propias gráficas y enlaza las figuras originales. No hay afiliación
  con Shazam ni con Apple.
- Michaël Defferrard, Kirell Benzi, Pierre Vandergheynst y Xavier Bresson,
  [FMA: A Dataset for Music Analysis](https://arxiv.org/abs/1612.01840), ISMIR 2017.
  [FMA distingue](https://github.com/mdeff/fma#acknowledgments-and-licenses)
  su código MIT, sus metadatos CC BY 4.0 y el audio bajo la licencia elegida por
  cada artista. Antes de compartir un fragmento, comprueba pista, autor, fuente,
  licencia, restricciones y modificaciones. Esta revisión no verificó derechos
  de redistribución pista por pista.
- El informe original describe los tres WAV de demostración como sintéticos.
  Git solo permite los tres contenidos ya conocidos. Esa comprobación verifica
  integridad. Para una publicación con licencia, confirma también su procedencia.
- FMA, grabaciones, índices, informes de ejecución y visores generados se mantienen
  locales. La plantilla del visor y las estadísticas agregadas se revisan por separado.
