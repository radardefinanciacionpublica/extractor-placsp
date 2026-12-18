# Extractor de la PLACSP

Descarga en bruto los zips mensuales de licitaciones de la
[Plataforma de Contratación del Sector Público](https://contrataciondelestado.es) (`licitacionesPerfilesContratanteCompleto3_AAAAMM.zip`),
con un `AAAAMM.meta.json` por mes: tamaño, huella SHA-256, ETag, fecha de última modificación, validez del zip,
nº de ficheros Atom, entradas y anulaciones. **No interpreta ni modifica nada.**

- **Origen de los datos:** Ministerio de Hacienda (Plataforma de Contratación del Sector Público). Proyecto no oficial;
  no está vinculado al Ministerio ni cuenta con su respaldo.
- No usa claves ni cuentas. Solo biblioteca estándar de Python 3.
- Respeta el servidor: una descarga a la vez, pausa entre ficheros y parada ante un 403/429, más de 5 errores o un zip inválido.
  Los meses ya completos no se vuelven a descargar (el mes en curso y el anterior sí, porque se publican a diario).

## Uso en GitHub Actions
1. Ejecutar el flujo **Extraer en bruto la PLACSP** con `prueba = SI` (por defecto 2012, mes 1). No publica nada: deja un artefacto
   de 1 día. Repetir con un mes reciente (por ejemplo 2025, mes 1) para ver el tamaño y la velocidad reales.
2. Extracción real: `prueba = NO` y `confirmo_publico = SI`. Sube a la Release `placsp` los zips y sus `.meta.json`.
   - La Release es **pública** y el XML en bruto incluye adjudicatarios personas físicas sin enmascarar.
   - Un zip de más de 2 GB no cabe en una Release: no se sube y se avisa.
3. Opcional: un secreto `PLACSP_CONTACTO` añade un contacto al User-Agent. No es obligatorio.

## Uso local
```
python3 scripts/extraer_placsp.py --anio 2025 --mes 1
```
Código de salida: 0 correcto, 3 parada por las reglas de cortesía, 2 error de uso.

## Licencia
AGPL-3.0-or-later. Los datos se rigen por el [aviso legal de la Plataforma de Contratación del Sector Público](https://contrataciondelestado.es).
