# Laboratorio interactivo

Sigue el [arranque local](../README.md#interactive-lab-optional). La interfaz
envía parámetros a FastAPI y dibuja el resultado calculado en Python. No usa
servicios externos, micrófono ni carga de archivos desde el navegador. El WAV
se lee al arrancar y solo se conserva el segundo elegido en memoria. Para
cambiar de pista, detén el servidor y arráncalo con otro `--wav`. Usa `--port`
si el puerto predeterminado está ocupado.

## 01 · Señal

- **Aliasing**. Un seno de 6000 Hz muestreado a 8000 Hz aparece en 2000 Hz.
  Prueba 16000 Hz. Los tonos se generan en la rejilla elegida, mientras que
  el WAV se remuestrea con filtrado polifásico antes de añadir ruido.
- **Fuga espectral**. Compara una ventana rectangular con Hann, Hamming y
  Blackman. Observa la anchura del máximo y los lóbulos laterales. En tonos
  estables se muestra la ventana central. Para pulsos y WAV se toma el máximo
  por frecuencia entre todas las ventanas.
- **Dos frecuencias**. Aumenta N, sin cambiar la tasa de muestreo. Compara con
  **Relleno con ceros**, donde la FFT crece pero el tiempo observado no.
  La distancia entre filas es `tasa / tamaño FFT`. La FFT admite hasta 4096
  muestras. Al aumentar N se limita automáticamente el relleno.
- **Dos pulsos**. Reduce N y el salto para distinguir dos eventos separados
  por 50 ms en el espectrograma. El salto es un número entero de muestras.
  El solapamiento se recalcula como `100 × (1 − salto / N)`.

## 02 · Constelación

Compara cinco criterios sobre máximos de 3 × 3 con umbral estricto en dB.
Se quita el interior de las mesetas como en el motor de referencia. La opción
adaptativa exige también un margen sobre la mediana de cada columna. Regiones
limita el número por bloque de 8 columnas y 32 filas. Prominencia aproxima
el contraste contra la media local de 9 × 9, no la prominencia topográfica.
Supresión conserva primero los máximos más intensos y excluye vecinos cercanos.

Selecciona **Supervivencia** y sube el ruido. Es ruido gaussiano aditivo con
semilla 42 y desviación estándar σ en unidades de amplitud, no en dB.
Los puntos conservados coinciden exactamente en tiempo y frecuencia con el
análisis sin ruido usando los mismos parámetros. La vista limita cada conjunto
a los 1500 puntos más intensos después del filtrado y avisa si aplica el límite.
El color del espectrograma usa máximos agrupados y escala de −100 a 0 dB.
El detector opera antes de reducir la resolución de la imagen.

## 03 · Huellas

Selecciona un ancla y mueve los límites temporales (saltos), el ancho de banda
(filas) y el máximo de destinos. El rectángulo se recorta al área visible.
Los candidatos se ordenan por tiempo y frecuencia. Solo cuentan los que entran
en la zona, incluidos los bordes. Con espera cero se admiten pares simultáneos.

Agrupar filas y saltos aplica división entera antes de empaquetar
`(f1 << 24) | (f2 << 12) | dt`. Las repeticiones son pares menos claves únicas.
La cifra por agrupación cuenta cuántas claves distintas se pierden respecto a
esos mismos pares sin cuantizar. Los bytes estiman solo el almacenamiento
compacto del entero, no el consumo real del índice.

## Referencia

La tabla final usa el [motor original](../fingerprint.py) sin ruido y con su
configuración fija sobre la misma fuente. Las propiedades de los tonos definen
la fuente y, por tanto, afectan a ambas rutas. El motor busca entre los diez
puntos siguientes, sin la banda experimental ni su desempate por frecuencia.
No se espera igualdad de pares aun si se igualan los picos. Para estudiar
alineación, votos y reconstrucción de Fourier, usa el [visor offline](auditoria.md).
