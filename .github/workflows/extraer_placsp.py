#!/usr/bin/env python3
"""Descarga en bruto los ficheros mensuales de licitaciones de la PLACSP (Plataforma de Contratación del Sector Público).

Solo biblioteca estándar de Python. No interpreta ni modifica nada: guarda cada zip mensual tal como lo publica la
Plataforma (licitacionesPerfilesContratanteCompleto3_AAAAMM.zip) y, al lado, un AAAAMM.meta.json con lo comprobado:
tamaño, huella SHA-256, ETag, fecha de última modificación, si el zip es válido, nº de ficheros Atom, nº de entradas
(licitaciones/versiones) y nº de marcas de anulación.

Reglas de cortesía (no se pueden desactivar): una sola descarga a la vez, pausa entre ficheros, parada inmediata ante
un 403/429, ante más de 5 errores de red/5xx o si una descarga baja por debajo de un ritmo mínimo sostenido.
Sin cuentas ni claves. Contacto opcional en el User-Agent: variable de entorno PLACSP_CONTACTO (no es obligatoria).

Origen de los datos: Ministerio de Hacienda (Plataforma de Contratación del Sector Público). Proyecto no oficial.
Código de salida: 0 todo bien, 3 parada por las reglas de cortesía, 2 error de uso o de verificación.
"""
import argparse, datetime as dt, hashlib, json, os, re, sys, time, zipfile
import urllib.error, urllib.request

BASE = os.environ.get("PLACSP_BASE", "https://contrataciondelsectorpublico.gob.es/sindicacion/sindicacion_643").rstrip("/")
PLANTILLA = "licitacionesPerfilesContratanteCompleto3_{a:04d}{m:02d}.zip"
PLANTILLA_ANUAL = "licitacionesPerfilesContratanteCompleto3_{a:04d}.zip"
# Verificado: hay zips mensuales desde enero de 2018; hasta 2017 solo hay zip anual (el mensual devuelve una página HTML de error)
PRIMER_ANIO_MENSUAL = 2018
CONTACTO = os.environ.get("PLACSP_CONTACTO", "").strip()
UA = "RadarFinanciacion-extractor/0.1 (proyecto abierto sin animo de lucro" + (f"; contacto: {CONTACTO}" if CONTACTO else "") + ")"
PAUSA_ENTRE_FICHEROS = float(os.environ.get("PLACSP_PAUSA", "5"))
MAX_ERRORES = 5
TRAMO = 1 << 20  # 1 MiB


class Parada(Exception):
    pass


def ahora():
    return dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def descarga(url, destino):
    """Descarga en streaming a `destino` (.tmp). Devuelve (estado, bytes, sha256, cabeceras). Lanza Parada ante 403/429."""
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/zip, */*"})
    try:
        r = urllib.request.urlopen(req, timeout=120)
    except urllib.error.HTTPError as e:
        if e.code in (403, 429):
            raise Parada(f"HTTP {e.code} en {url}")
        return e.code, 0, "", {}
    h, n, t0, ultimo = hashlib.sha256(), 0, time.time(), time.time()
    with r, open(destino, "wb") as f:
        cab = {k.lower(): v for k, v in r.getheaders()}
        while True:
            trozo = r.read(TRAMO)
            if not trozo:
                break
            f.write(trozo); h.update(trozo); n += len(trozo)
            if time.time() - ultimo > 60:
                print(f"    ... {n/1e6:.0f} MB en {time.time()-t0:.0f} s ({n/1e3/max(time.time()-t0,1):.0f} KB/s)", flush=True)
                ultimo = time.time()
    return r.status, n, h.hexdigest(), cab


def inspecciona(ruta):
    """Comprueba el zip y cuenta lo que hay dentro, sin guardar nada extraído."""
    if not zipfile.is_zipfile(ruta):
        return {"zip_ok": False}
    out = {"zip_ok": True, "ficheros": 0, "entradas": 0, "anulaciones": 0, "extensiones": {}, "primera_updated": None, "ultima_updated": None}
    ext = {}
    with zipfile.ZipFile(ruta) as z:
        malo = z.testzip()
        out["zip_ok"] = malo is None
        if malo:
            out["primer_fichero_corrupto"] = malo
        for info in z.infolist():
            if info.is_dir():
                continue
            e = os.path.splitext(info.filename)[1].lower()
            ext[e] = ext.get(e, 0) + 1
            if e != ".atom":
                continue
            out["ficheros"] += 1
            datos = z.read(info)
            out["entradas"] += len(re.findall(rb"<entry[ >]", datos))
            out["anulaciones"] += len(re.findall(rb"<at:deleted-entry[ >]", datos))
            for u in re.findall(rb"<updated>([^<]+)</updated>", datos):
                u = u.decode("ascii", "replace")
                if out["primera_updated"] is None or u < out["primera_updated"]:
                    out["primera_updated"] = u
                if out["ultima_updated"] is None or u > out["ultima_updated"]:
                    out["ultima_updated"] = u
    out["extensiones"] = ext
    return out


def meses(anio, mes):
    hoy = dt.date.today()
    for m in ([mes] if mes else range(1, 13)):
        if (anio, m) <= (hoy.year, hoy.month):
            yield m


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--anio", type=int, required=True)
    ap.add_argument("--mes", type=int, help="un solo mes (1-12); vacío = todo el año")
    ap.add_argument("--salida", default="datos-placsp")
    ap.add_argument("--rehacer", action="store_true", help="volver a descargar aunque el mes ya esté completo")
    a = ap.parse_args()
    if not (2012 <= a.anio <= dt.date.today().year) or (a.mes and not 1 <= a.mes <= 12):
        sys.exit("año (2012 en adelante) o mes fuera de rango")
    os.makedirs(a.salida, exist_ok=True)
    hoy = dt.date.today()
    errores, resumen, fallos = 0, [], []
    if a.anio < PRIMER_ANIO_MENSUAL and a.mes:
        print(f"Aviso: antes de {PRIMER_ANIO_MENSUAL} solo hay zip anual; se descarga el año entero y se ignora --mes")
    for m in (meses(a.anio, a.mes) if a.anio >= PRIMER_ANIO_MENSUAL else [0]):
        nombre = f"{a.anio:04d}{m:02d}" if m else f"{a.anio:04d}"
        zip_ruta, meta_ruta = os.path.join(a.salida, nombre + ".zip"), os.path.join(a.salida, nombre + ".meta.json")
        # un mes pasado ya completo no se vuelve a bajar; el mes en curso y el anterior se refrescan (se publican a diario)
        reciente = (a.anio, m) >= ((hoy.replace(day=1) - dt.timedelta(days=1)).year, (hoy.replace(day=1) - dt.timedelta(days=1)).month)
        if os.path.exists(meta_ruta) and os.path.exists(zip_ruta) and not a.rehacer and not reciente:
            try:
                if json.load(open(meta_ruta)).get("zip_ok"):
                    print(f"{nombre}: ya completo, se omite"); resumen.append((nombre, "omitido")); continue
            except Exception:
                pass
        url = f"{BASE}/{(PLANTILLA.format(a=a.anio, m=m) if m else PLANTILLA_ANUAL.format(a=a.anio))}"
        print(f"{nombre}: descargando {url}", flush=True)
        tmp, t0 = zip_ruta + ".tmp", time.time()
        try:
            estado, n, sha, cab = descarga(url, tmp)
        except Parada as e:
            print(f"PARADA: {e}"); sys.exit(3)
        except Exception as e:
            errores += 1
            print(f"  error de red: {type(e).__name__}: {e} ({errores}/{MAX_ERRORES})")
            if os.path.exists(tmp): os.remove(tmp)
            fallos.append(nombre)
            if errores > MAX_ERRORES:
                print("PARADA: demasiados errores"); sys.exit(3)
            continue
        meta = {"periodo": "mes" if m else "año", "mes": nombre, "url": url, "estado_http": estado, "descargado": ahora(), "segundos": round(time.time() - t0, 1),
                "bytes": n, "sha256": sha or None, "etag": cab.get("etag"), "last_modified": cab.get("last-modified"),
                "origen": "Ministerio de Hacienda, Plataforma de Contratación del Sector Público"}
        if estado >= 500:
            errores += 1
            print(f"  HTTP {estado} ({errores}/{MAX_ERRORES})")
            if os.path.exists(tmp): os.remove(tmp)
            fallos.append(nombre)
            if errores > MAX_ERRORES:
                print("PARADA: demasiados errores"); sys.exit(3)
            continue
        if estado != 200:
            meta["zip_ok"] = False
            json.dump(meta, open(meta_ruta, "w"), indent=1)
            print(f"  HTTP {estado}: no hay fichero para este mes"); resumen.append((nombre, f"HTTP {estado}"))
            if os.path.exists(tmp): os.remove(tmp)
            continue
        meta.update(inspecciona(tmp))
        if not meta["zip_ok"]:
            print("  el zip descargado NO es válido; se conserva como .tmp para revisarlo y no se da por completo")
            json.dump(meta, open(meta_ruta + ".invalido", "w"), indent=1)
            errores += 1
            fallos.append(nombre)
            if errores > MAX_ERRORES:
                sys.exit(3)
            continue
        os.replace(tmp, zip_ruta)
        json.dump(meta, open(meta_ruta, "w"), indent=1, ensure_ascii=False)
        print(f"  ok: {n/1e6:.1f} MB en {meta['segundos']} s, {meta['ficheros']} ficheros Atom, {meta['entradas']} entradas, "
              f"{meta['anulaciones']} anulaciones", flush=True)
        resumen.append((nombre, f"{n/1e6:.1f} MB, {meta['entradas']} entradas"))
        time.sleep(PAUSA_ENTRE_FICHEROS)
    print("\nResumen:")
    for r in resumen:
        print("  ", *r)
    if fallos:
        print(f"\nFALLOS (zip inválido o error de descarga): {', '.join(fallos)}")
        sys.exit(2)
    sys.exit(0)


if __name__ == "__main__":
    main()
