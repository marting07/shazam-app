# Cómo reconoce música MiniShazam

Auditoría de MiniShazam v2 con un subconjunto local de FMA Small. El objetivo es entender el algoritmo publicado por Avery Wang en [ISMIR 2003](https://doi.org/10.5281/zenodo.1416340) y comprobar cómo lo implementa este repositorio. Los detalles internos de la aplicación comercial actual quedan fuera de lo que se puede verificar con ese artículo.

**Dictamen.** El prototipo sirve para estudiar la identificación de una grabación conocida. Falta calibrar el rechazo de pistas ausentes antes de usarlo como identificador abierto.

## Recorrido visual

1. Genera el visor con el comando de abajo y abre `data/results/constelaciones.html` en el navegador. El archivo contiene 128 muestras del audio, nombres de pistas y datos derivados. Consérvalo en local. No requiere servidor.
2. Alterna **Espectrograma**, **Constelación** y **Superponer**. Compara con la [figura 1 del artículo](https://labrosa.ee.columbia.edu/~dpwe/papers/Wang03-shazam.pdf#page=2). Las figuras del visor usan tu audio FMA. Los parámetros son los de este repositorio.
3. En **Pares**, elige un punto. El naranja es el ancla y los amarillos son destinos reales. Cambia el número de par y observa los votos de esa huella. Las flechas recorren las anclas. La escala completa llega a 22.050 Hz.
4. Alterna **Origen** y **Otra pista** debajo. Compara la nube de coincidencias de la [figura 2](https://labrosa.ee.columbia.edu/~dpwe/papers/Wang03-shazam.pdf#page=3) con la diagonal de la [figura 3](https://labrosa.ee.columbia.edu/~dpwe/papers/Wang03-shazam.pdf#page=3). Mira la escala vertical de cada histograma antes de comparar alturas.

Desde la raíz del proyecto, con el entorno de Python activo:

```bash
python explore_constellations.py \
  data/subsets/fma_small_1000_wav/000/000200.wav \
  data/subsets/fma_small_1000_wav/000/000825.wav \
  --seed 42 --output data/results/constelaciones.html
```

El [generador](../explore_constellations.py) construye un índice independiente de dos WAV, extrae hasta cinco segundos del primero con el mismo procedimiento del evaluador y traza las coincidencias. Acepta otras parejas de WAV. El tamaño del HTML crece con el número de coincidencias. Para la demo sin FMA se pueden usar `music_db/song_a.wav` y `music_db/song_b.wav`. Usa otro nombre de salida para conservar el primer ejemplo.

### Fourier: del espectro a la señal y vuelta

En **DFT**, elige una frecuencia y pulsa **Reconstruir la señal**. La componente
seleccionada será la última en la suma. También puedes entrar por **Fourier**,
reiniciar y añadir ondas una a una. El orden es por energía, no por frecuencia.
La gráfica naranja cambia de escala para hacer visibles las ondas débiles.
Las tres curvas inferiores comparten escala. Pulsa en el gráfico o mueve el
cursor para comprobar la suma de una muestra. El error RMS y el máximo se
calculan sobre las 128 muestras del recorte, no sobre la canción entera.

Cada término vale `A cos(2πkn/N + φ)`. La fase es el argumento de `X[k]`.
Como la señal es real, los coeficientes de índices `k` y `N−k` son conjugados.
Juntos dan amplitud `2|X[k]|/N`. La media (0) y Nyquist (64) no tienen pareja
distinta y usan `|X[k]|/N`. Por eso bastan 65 componentes para 128 muestras.

En **FFT paso a paso**, la etapa 0 invierte el orden de los siete bits de cada
índice. Por ejemplo, la muestra 16 pasa a la posición 4. Después se combinan
bloques de 2, 4, 8 y hasta 128 elementos. En un bloque de tamaño `m`, la posición
`j` de la primera mitad se empareja con `j + m/2`. La rotación
`W = exp(−2πij/m)` se aplica a la segunda entrada antes de sumar y restar.
Cada etapa tiene 64 de estas operaciones, llamadas mariposas.

Selecciona una barra o una posición para inspeccionar los dos números complejos
de entrada y ambas salidas. Solo la última etapa contiene los coeficientes
finales. **Seguir bin de la DFT** salta a esa etapa y recupera el índice elegido
en la comparación. Los estados intermedios proceden de la misma ejecución del
motor educativo. No se registran durante la STFT de la consulta completa.

### Comparar motores

El [motor educativo](../educational_dsp.py) solo usa la biblioteca estándar de Python.
Empieza después de la lectura, conversión a mono y remuestreo, que son comunes.
No reemplaza al motor de la aplicación. Los dos caminos analizan la misma consulta y
usan las mismas reglas de emparejamiento, el mismo índice de referencia construido
con SciPy y el mismo contador de votos. Así se aísla el efecto de cambiar el análisis
de la consulta sin cambiar también las pistas de referencia.

1. **DFT**. Tomamos 128 muestras alrededor del mayor valor absoluto de la consulta.
   Para cada frecuencia sumamos las muestras multiplicadas por rotaciones complejas.
   La referencia es la FFT de SciPy sin normalización. El gráfico muestra magnitudes
   no negativas en frecuencia, pero el error usa los 128 coeficientes complejos.
2. **FFT**. Repetimos el cálculo en el mismo recorte, sin ventana. El orden de bits
   invertido reúne las subsecuencias pares e impares. Cada etapa combina dos mitades
   con una rotación. Se requieren potencias de dos. La DFT directa solo se ejecuta
   en la demostración corta, no en cada ventana de 4096 muestras.
3. **Hann**. Comparamos los 4096 pesos de la ventana periódica, no simétrica.
   El cursor indica el peso por el que se multiplica cada muestra antes de la FFT.
4. **STFT**. Sobre toda la consulta avanzamos 512 muestras por salto. Centramos la
   primera ventana en la muestra cero, completamos los bordes con ceros y llegamos
   al primer múltiplo del salto igual o posterior a la longitud de la consulta.
   Dividimos por la suma de los pesos y conservamos 2049 frecuencias. Comparamos
   los espectros complejos antes de convertir a dB y cuantizar la imagen.
   El máximo y la raíz del error cuadrático medio se calculan en escala lineal.
5. **Picos**. Comparamos coordenadas exactas, no solo el total. Si aparece
   **Primer pico distinto**, contrasta la celda con sus ocho vecinos. El cálculo
   manual usa doble precisión, mientras que la STFT de producción recibe float32.
   Una diferencia pequeña puede crear o deshacer un empate cerca de un máximo.
6. **Votos**. Elige una pista y compara el desfase y su puntuación. Las huellas
   comunes se cuentan con multiplicidad y tiempo de ancla. Un pico diferente puede
   alterar varios pares, incluso el orden de picos simultáneos al ordenar por tiempo.
   El selector sobre el mapa detallado cambia también la alineación inferior.

Los gráficos usan la misma escala por etapa. Haz clic en un gráfico o mueve el
cursor para comparar la misma posición. Los cálculos se realizan al generar el
archivo, no en el navegador. Si picos, pares y votos son idénticos, el HTML
almacena una sola copia de esos resultados tras calcular ambas rutas.

## De la onda al voto

### 1. Una rejilla común

[prepare_fma.py](../prepare_fma.py) usa FFmpeg para producir WAV mono PCM16 a 44.100 Hz. [El motor](../fingerprint.py#L258) también admite WAV a otras tasas. Convierte PCM16 y PCM32 a flotantes, mezcla los canales por promedio y remuestrea con un filtro polifásico cuando hace falta. Escalar según el tipo de dato conserva diferencias de volumen entre canciones.

[La transformada de Fourier de tiempo corto](../fingerprint.py#L121), o STFT, analiza bloques superpuestos. Cada columna del espectrograma describe las frecuencias durante una ventana de Hann.

| Magnitud | Cálculo | Qué se ve |
|---|---|---|
| Ventana | 4.096 / 44.100 | 92,88 ms de señal por columna |
| Salto | 512 / 44.100 | 11,61 ms entre columnas |
| Solapamiento | 4.096 − 512 | 3.584 muestras, 87,5 % |
| Separación de frecuencias | 44.100 / 4.096 | 10,77 Hz entre filas |
| Filas | 4.096 / 2 + 1 | 2.049, de 0 a 22.050 Hz |

El motor mide `20 log10(|STFT| + 10⁻¹⁰)`. Son dB de magnitud de la transformada con la escala de SciPy, no una medición física de presión sonora. El visor reduce la precisión del color para dibujar. La detección usa las magnitudes originales.

### 2. Una constelación

[El detector](../fingerprint.py#L131) conserva celdas iguales al máximo de un vecindario de 3 × 3 que superan −50 dB. La igualdad admite empates. La erosión y el XOR eliminan interiores de mesetas. Cada punto guarda solo `(columna temporal, fila de frecuencia)`. Una banda persistente puede producir muchos puntos. La constelación tampoco equivale a una partitura.

En el ejemplo real quedan **1.640 picos**. El [artículo, sección 2.1](https://labrosa.ee.columbia.edu/~dpwe/papers/Wang03-shazam.pdf#page=2) describe además una selección por densidad para cubrir de manera uniforme el plano tiempo-frecuencia. Aquí no hay cuota local. Esa diferencia ayuda a explicar por qué un umbral fijo puede dejar una pista sin representación y otra con muchísimos puntos.

### 3. Dos picos hacen una huella

[El generador de pares](../fingerprint.py#L181) ordena por tiempo y mira las diez entradas siguientes. Acepta una distancia temporal de 0 a 200 saltos, hasta unos 2,322 s. En zonas densas se agotan los diez destinos mucho antes. El orden para picos simultáneos depende del ordenamiento de NumPy. No se delimita una banda de frecuencias como la zona ilustrada en la figura 1C.

En la consulta hay **16.345 pares**, de los cuales **4.136 (25,3 %) son simultáneos**. Los enlaces parecen casi verticales en la vista de cinco segundos. Examina el primer par que abre el visor con el ejemplo FMA:

| Punto | Columna | Fila | Tiempo local | Frecuencia |
|---|---:|---:|---:|---:|
| Ancla | 195 | 103 | 2,264 s | 1.109 Hz |
| Destino | 196 | 91 | 2,276 s | 980 Hz |

La separación interna es `Δt = 196 − 195 = 1`. El motor empaqueta tres campos de 12 bits en una clave de hasta 36 bits:

```python
h = (103 << 24) | (91 << 12) | 1  # 1728425985
```

El tiempo absoluto 195 se guarda aparte. Al empezar una grabación más tarde, dos picos correspondientes pueden conservar sus frecuencias y su separación. Esto permite buscar el mismo entero aunque desconozcamos el inicio de la consulta. Si cambia la velocidad, la afinación o la rejilla de ventanas, algunos pares cambian. La identificación depende de que sobrevivan suficientes pares.

### 4. Qué guarda la base

[build_db.py](../build_db.py) recorre los archivos ordenados, asigna IDs consecutivos y usa el nombre sin extensión como título. No carga el nombre del artista de FMA. [add_track](../fingerprint.py#L242) añade cada aparición al índice invertido. Se puede consultar sin guardar la forma de onda en la base. Para evaluar sí hacen falta los WAV.

En el índice de dos pistas la clave anterior aparece dos veces en la primera. El ID interno 0 corresponde al archivo `000200.wav`.

```python
hash_table[1728425985] == [(0, 651), (0, 1758)]
```

El ID depende del orden de indexación. Los números FMA en los nombres son independientes. [El formato v2](../fingerprint.py#L352) guarda versión, configuración, índice y metadatos. El reemplazo atómico protege la base anterior ante fallos durante la escritura. Cargar solo bases de confianza. La cabecera comprueba compatibilidad y el contenido se deserializa con pickle.

### 5. Por qué aparece una diagonal

Para cada aparición se resta la columna del ancla de la consulta a la columna en la pista. Este **desfase D** mide el posible inicio del fragmento. Es distinto de **Δt**, la distancia interna usada en la huella.

| Aparición | Voto |
|---|---|
| 651 | 651 − 195 = 456 |
| 1.758 | 1.758 − 195 = 1.563 |

Una sola huella admite ambas explicaciones. Al repetir la operación para todas las huellas, los aciertos consistentes satisfacen `t_pista = t_consulta + D`. Es una recta de pendiente 1 en segundos, aunque con diferentes escalas por eje se vea inclinada en otro ángulo. Las coincidencias dispersas pueden proceder de repeticiones, ritmos compartidos o asociaciones accidentales.

[El motor](../fingerprint.py#L281) suma por pista y desfase exacto. El máximo del histograma es el puntaje. El visor conserva la multiplicidad de puntos superpuestos y comprueba el máximo contra el motor.

| Pista | Votos totales | Máximo de un desfase | Interpretación |
|---|---:|---:|---|
| 000200 | 34.904 | 11.425 | 456 saltos, inicio estimado a los 5,294 s |
| 000825 | 7.342 | 12 | Dos máximos empatados, sin alineación dominante |

El corte real comenzó en la muestra 233.478. La estimación es `456 × 512 = 233.472`, un error de seis muestras, unos 0,14 ms en este ejemplo. La puntuación cuenta votos correlacionados, no probabilidades ni observaciones independientes.

### 6. Del micrófono a la pantalla

[app.py](../app.py#L41) captura cinco segundos mono a 44.100 Hz en un hilo y entrega a `recognise` un WAV en memoria. Una señal de Qt devuelve el candidato y su puntaje a la interfaz. La interfaz acepta si hay un candidato con cinco votos o más. El método del motor por sí solo puede devolver una pista con un único voto.

## Auditoría por prioridad

| Prioridad | Evidencia y efecto | Cambio recomendado y prueba |
|---|---|---|
| Alta | [La interfaz acepta desde 5](../app.py#L115). Los 20 IDs ausentes probados produjeron máximos entre 9 y 54 en una base de tres pistas. | Calibrar con consultas ausentes y positivas separadas de las pruebas finales. Medir falsos positivos por consulta, rechazos de pistas conocidas y sensibilidad al tamaño del catálogo. Validar también ruido, sala y micrófono. |
| Resuelta localmente | Una excepción del motor dejaba el WAV del micrófono en disco. | Ahora se usa un búfer en memoria. Las [pruebas de seguridad](../tests/test_security.py) verifican éxito y fallo sin micrófono físico. |
| Migración | El lector v2 rechaza el índice antiguo de demostración. | El índice se genera en local con `python build_db.py` antes de iniciar la app. Para preservar bases antiguas usa una ruta nueva con `--output` y pásala a la app con `--db-path`. |
| Media | [add_track](../fingerprint.py#L245) registra metadatos aunque haya cero huellas. La cobertura del evaluador solo comprueba la ruta. La pista 024745 se cuenta como cubierta y resulta imposible reconocerla. | Registrar picos y pares por pista. Informar por separado pistas sin huellas. Comparar umbral adaptativo y control de densidad, con evaluación de falsos positivos y un índice nuevo. |
| Media | [recognise](../fingerprint.py#L324) resuelve empates por primer candidato encontrado y [recognise_topk](../fingerprint.py#L349) por menor ID. El evaluador y la interfaz pueden elegir pistas distintas. | Compartir una función de ranking y probar empates con orden inverso al ID. |
| Media | [La carga de la base](../app.py#L72) bloquea el hilo gráfico antes de mostrar la ventana. El índice v2 de 999 pistas ocupa aproximadamente 1,1 GB en disco. En la evaluación guardada, 9.651,9 s para 999 consultas equivalen a 9,66 s por consulta con preparación y E/S. | Medir memoria y latencias p50/p95 por fase. Mostrar progreso de carga. Evaluar listas compactas de apariciones antes de paralelizar. |
| Media | [La conversión](../prepare_fma.py#L106) omite cualquier destino existente y contabiliza errores sin devolver fallo al proceso llamador. Un WAV parcial puede persistir. | Convertir a temporal, validar, reemplazar al terminar y emitir un resumen que permita repetir los fallos. |

Wang propone elegir el umbral según la distribución de puntuaciones incorrectas y el tamaño del catálogo en la [sección 2.3.1](https://labrosa.ee.columbia.edu/~dpwe/papers/Wang03-shazam.pdf#page=5). Un conjunto pequeño de negativos sirve para revelar el problema. Usar 55 como umbral a partir de este ensayo sería sobreajustarlo.

## Evidencia de la ejecución de 999 pistas

Los resultados corresponden a una ejecución histórica de v2, anterior al endurecimiento del lector de índices. El resumen, la cobertura y los fallos se guardan en local. Para ejecutar el mismo procedimiento con tus WAV, usa [el script de evaluación](../scripts/rebuild_fma_v2.sh). El resultado depende del subconjunto y de las versiones instaladas.

El [evaluador](../evaluate_dataset.py#L300) toma un fragmento limpio de cinco segundos por WAV indexado, con semilla 42. Hubo 999 rutas resueltas, 997 aciertos top-1 (99,80 %), un rechazo y una etiqueta incorrecta. Top-3 y top-5 fueron 998/999 (99,90 %). Esos dos indicadores comprueban posición antes de aplicar el umbral. El 0,10 % de rechazo se refiere a pistas presentes. La evaluación no mide la tasa de falsas aceptaciones de música desconocida.

- **024745.** El máximo de la STFT de toda la pista es −58,57 dB. Ningún punto supera −50 dB. El motor no guardó pares para esa pista.
- **093523 frente a 093520.** Comparé las 220.500 muestras PCM desde la posición 980.188 del primer WAV con las de la posición 274.012 del segundo. Son idénticas. Al repetir la consulta contra solo esas dos pistas obtuve los mismos 2.769 y 7.133 votos, respectivamente. Los inicios tienen residuos distintos al dividir por 512, de modo que las ventanas del análisis se sitúan en posiciones diferentes respecto al fragmento. El audio compartido impide identificar unívocamente el ID con esos cinco segundos. Mantener la métrica estricta por ID y reportar las ambigüedades aparte.

### Prueba reproducible de pistas ausentes

Desde la raíz, con el subconjunto local de 999 WAV. El ensayo reconstruye tres pistas en memoria. Selecciona los otros 20 IDs entre los primeros 23 archivos ordenados. Reinicia la semilla para cada consulta. Son IDs distintos, sin comprobación exhaustiva de duplicados acústicos.

```python
from pathlib import Path
from random import Random
from evaluate_dataset import make_query_clip
from fingerprint import FingerprintDB

files = sorted(Path("data/subsets/fma_small_1000_wav").rglob("*.wav"))
db = FingerprintDB()
known = {"000200", "000825", "001087"}
for path in files:
    if path.stem in known:
        db.add_track(str(path))
assert len(db.metadata) == 3
scores = []
for path in files[:23]:
    if path.stem in known:
        continue
    clip = Path(make_query_clip(str(path), 5, Random(42)))
    try:
        candidate, score = db.recognise(str(clip))
        scores.append(score)
        print(path.stem, candidate, score)
    finally:
        clip.unlink(missing_ok=True)
print(len(scores), min(scores), max(scores), sum(s >= 5 for s in scores))
# 20 9 54 20
```

### Verificación y límites

En la auditoría inicial se ejecutó `python -m unittest discover -s tests` con 60 pruebas correctas, incluidas las del [visor](../tests/test_constellations.py). Se verificaron en Chrome las capas, los pares, la elección de candidato y una pantalla de 375 px. La prueba de PyQt se hizo fuera de pantalla con captura simulada. No se activó el micrófono físico. El visor es una herramienta de análisis independiente de la app. Los datos y resultados locales permanecen fuera de Git.
