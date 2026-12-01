"""Baja los datos del INDEC y del BCRA y guarda una version nueva si algo cambio.

uv run python -m monitor.ingesta --modo reciente
uv run python -m monitor.ingesta --modo completo
uv run python -m monitor.ingesta --modo reciente --dataset ipc --salida data/prueba
uv run python -m monitor.ingesta --modo completo --dataset bcra
"""

import argparse
import logging
import os
import sys
from datetime import date
from pathlib import Path

import pandas as pd

from monitor.almacenamiento import Resultado, guardar
from monitor.cliente import ClienteBcra, ClienteIndec, ErrorApi
from monitor.config import RAIZ, cargar_config, token_indec
from monitor.validacion import ErrorValidacion, validar

log = logging.getLogger("monitor.ingesta")


def restar_meses(periodo: int, n: int) -> int:
    # restar_meses(202603, 5) = 202510
    anio, mes = divmod(periodo, 100)
    total = anio * 12 + (mes - 1) - n
    return (total // 12) * 100 + total % 12 + 1


def ingerir(
    cliente: ClienteIndec,
    nombre: str,
    conf: dict,
    modo: str,
    meses_recientes: int,
    carpeta: Path,
) -> Resultado:
    endpoint = conf["endpoint"]
    filtros = {}
    if modo == "reciente":
        ultimo = cliente.ultimo_periodo(endpoint)
        filtros["periodo"] = f"gte.{restar_meses(ultimo, meses_recientes - 1)}"

    esperado = cliente.contar(endpoint, filtros)
    filas = cliente.bajar(endpoint, filtros, conf["clave"], esperado)
    if len(filas) != esperado:
        # pasa si el indec publica justo mientras bajamos. no guardo nada a medias
        raise ErrorApi(f"{endpoint}: se esperaban {esperado} filas y llegaron {len(filas)}")

    df = validar(pd.DataFrame(filas), conf, nombre)
    return guardar(df, nombre, modo, conf["clave"], carpeta)


def ingerir_bcra(
    cliente: ClienteBcra,
    nombre: str,
    conf: dict,
    modo: str,
    meses_recientes: int,
    carpeta: Path,
    hoy: date | None = None,
) -> Resultado:
    hoy = pd.Timestamp(hoy or date.today())
    if modo == "completo":
        desde = conf["desde"]
    else:
        # desde el primer dia del mes: si la ventana corriera un dia cada dia, cada descarga
        # seria distinta y se guardaria una version nueva aunque no haya ningun dato nuevo
        inicio = (hoy - pd.DateOffset(months=meses_recientes)).replace(day=1)
        desde = inicio.strftime("%Y-%m-%d")
    filas = []
    for id_variable, variable in conf["variables"].items():
        for d in cliente.serie(id_variable, desde, hoy.strftime("%Y-%m-%d")):
            filas.append({"id_variable": id_variable, "variable": variable, **d})
    df = pd.DataFrame(filas)
    if not df.empty:
        df["periodo"] = df["fecha"].str[:7].str.replace("-", "")
    df = validar(df, conf, nombre)
    return guardar(df, nombre, modo, conf["clave"], carpeta)


def escribir_resumen(resultados: list[Resultado], errores: list[str]) -> None:
    lineas = ["| dataset | ventana | filas | periodos | nueva version |", "|---|---|---|---|---|"]
    for r in resultados:
        nueva = f"si ({r.archivo})" if r.guardado else "no, sin cambios"
        periodos = f"{r.periodo_desde}-{r.periodo_hasta}"
        lineas.append(f"| {r.dataset} | {r.ventana} | {r.filas} | {periodos} | {nueva} |")
    lineas += [f"\n**Error:** {e}" for e in errores]
    texto = "\n".join(lineas)
    log.info("Resumen:\n%s", texto)
    # en actions esto queda en la pagina de la corrida
    ruta = os.getenv("GITHUB_STEP_SUMMARY")
    if ruta:
        with open(ruta, "a", encoding="utf-8") as f:
            f.write(texto + "\n")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Baja datos de las apis del INDEC y del BCRA")
    parser.add_argument("--modo", choices=["reciente", "completo"], default="reciente")
    parser.add_argument("--dataset", help="uno solo (por defecto, todos)")
    parser.add_argument("--salida", help="carpeta de salida (por defecto, la de config.yaml)")
    args = parser.parse_args(argv)

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    config = cargar_config()
    datasets = config["datasets"]
    if args.dataset and args.dataset not in datasets:
        parser.error(f"dataset desconocido: {args.dataset}. Opciones: {list(datasets)}")

    carpeta = Path(args.salida) if args.salida else RAIZ / config["ingesta"]["carpeta_raw"]
    meses = config["ingesta"]["meses_recientes"]
    clientes = {}  # se arman cuando hacen falta: el del bcra no necesita el token

    resultados, errores = [], []
    for nombre in [args.dataset] if args.dataset else list(datasets):
        conf = datasets[nombre]
        log.info("== %s (%s)", nombre, args.modo)
        try:
            if conf.get("fuente") == "bcra":
                if "bcra" not in clientes:
                    clientes["bcra"] = ClienteBcra(**config["bcra"])
                r = ingerir_bcra(clientes["bcra"], nombre, conf, args.modo, meses, carpeta)
            else:
                if "indec" not in clientes:
                    clientes["indec"] = ClienteIndec(token=token_indec(), **config["api"])
                r = ingerir(clientes["indec"], nombre, conf, args.modo, meses, carpeta)
            resultados.append(r)
        except (ErrorApi, ErrorValidacion) as e:
            # si falla uno sigo con el otro
            log.error("%s: %s", nombre, e)
            errores.append(f"{nombre}: {e}")
        except Exception as e:
            # algo que no esperaba (la api cambio la forma de la respuesta): igual sigo
            log.exception("%s: error inesperado", nombre)
            errores.append(f"{nombre}: error inesperado {type(e).__name__}: {e}")

    escribir_resumen(resultados, errores)
    return 1 if errores else 0


if __name__ == "__main__":
    sys.exit(main())
