"""Los informes tecnicos del INDEC, para saber cual fue el primer dato que se publico.

La API solo tiene el dato vigente. Los informes de prensa quedan online tal como salieron,
asi que comparandolos con la API se ve cuanto corrigio el indec despues.

uv run python -m monitor.informes bajar        (necesita llegar a indec.gob.ar)
uv run python -m monitor.informes procesar     (lee los pdf, tarda unos minutos)
uv run python -m monitor.informes calendario   (fechas nuevas y la agenda del semestre, sin pdf)
"""

import argparse
import hashlib
import io
import logging
import re
import sys
import time

import pandas as pd
import pdfplumber
from bs4 import BeautifulSoup

from monitor import extraer_pdf
from monitor.cliente import ClienteHttp, ErrorApi
from monitor.config import RAIZ

log = logging.getLogger("monitor.informes")

WEB = "https://www.indec.gob.ar"
LISTADO_URL = "Institucional/Indec/InformesTecnicos/32"  # todos los informes, de todos los temas
CARPETA = RAIZ / "data" / "informes"
CARPETA_PDF = CARPETA / "pdf"
LISTADO = CARPETA / "listado.csv"
PRIMEROS_DATOS = CARPETA / "primeros_datos.csv"
AGENDA = CARPETA / "agenda.csv"
# el calendario de difusion sale por semestre, en pdf: calendario_2sem2026.pdf
CALENDARIO_PDF = "ftp/cuadros/publicaciones/calendario_{semestre}sem{anio}.pdf"
SEMANA = {"LU": 0, "MA": 1, "MI": 2, "JU": 3, "VI": 4, "SA": 5, "DO": 6}
RENGLON_DIA = re.compile(r"^(\d{1,2}) (LU|MA|MI|JU|VI|SA|DO)\b ?(.*)$")
QUE_SALE = {
    "ipc": "precios al consumidor (ipc)",
    "mayorista": "precios mayoristas (sipm)",
}

# desde cuando los informes usan la misma base que la api
DESDE = {
    "ipm": "2018-03-01",  # base dic-2015, antes era base 1993
    "ipc": "2017-02-01",  # ipc nacional base dic-2016
}
# dos meses del mayorista estan subidos como sipm_ en vez de ipm_
PATRON_PDF = re.compile(r"/uploads/informesdeprensa/s?(ipm|ipc)_(\d{2})_(\d{2})[A-Za-z0-9]*\.pdf$")


def leer_listado(html: str) -> pd.DataFrame:
    """Cada informe es un div.row con la fecha, el titulo, un resumen y el link al pdf."""
    sopa = BeautifulSoup(html, "html.parser")
    filas = []
    for link in sopa.select("div.row a[href$='.pdf']"):
        m = PATRON_PDF.search(link["href"])
        if not m:
            continue
        bloque = link.find_parent("div", class_="row")
        fecha = re.search(r"\d{2}/\d{2}/\d{4}", bloque.get_text(" "))
        titulo = bloque.select_one("span.font-bold")
        copete = bloque.select_one("span.copete")
        filas.append(
            {
                "tipo": m.group(1),
                "publicado": pd.to_datetime(fecha.group(0), dayfirst=True) if fecha else pd.NaT,
                "titulo": titulo.get_text(strip=True) if titulo else "",
                "resumen": copete.get_text(" ", strip=True) if copete else "",
                "url": link["href"],
                "archivo": link["href"].rsplit("/", 1)[1],
            }
        )
    if not filas:
        # si el indec cambia la pagina no hay que guardar un calendario vacio
        raise ValueError("el listado del indec no tiene ningun informe del ipc o del mayorista")
    df = pd.DataFrame(filas).drop_duplicates("archivo")
    desde = df["tipo"].map(DESDE).pipe(pd.to_datetime)
    return df[df["publicado"] >= desde].sort_values(["tipo", "publicado"]).reset_index(drop=True)


def bajar(cliente: ClienteHttp | None = None, pausa: float = 1.0) -> pd.DataFrame:
    cliente = cliente or ClienteHttp(WEB, timeout_seg=120)
    cliente.session.headers.update({"User-Agent": "monitor-de-traslado (proyecto personal)"})
    listado = leer_listado(cliente._get(LISTADO_URL, {}).text)
    log.info("%d informes: %s", len(listado), listado["tipo"].value_counts().to_dict())

    CARPETA_PDF.mkdir(parents=True, exist_ok=True)
    hashes = []
    for i, fila in enumerate(listado.itertuples(), 1):
        destino = CARPETA_PDF / fila.archivo
        if not destino.exists():
            log.info("(%d/%d) %s", i, len(listado), fila.archivo)
            destino.write_bytes(cliente._get(fila.url.lstrip("/"), {}).content)
            time.sleep(pausa)  # sin apuro, es la web del indec
        hashes.append(hashlib.sha256(destino.read_bytes()).hexdigest())
    listado["sha256"] = hashes
    listado.to_csv(LISTADO, index=False)
    log.info("listo, %s", LISTADO.relative_to(RAIZ))
    return listado


def actualizar_calendario(cliente: ClienteHttp | None = None) -> int:
    """Suma al listado los informes nuevos, sin bajar los pdf. Lo corre la ingesta todos los
    dias: con la fecha real de publicacion se corta el dolar que usa el pronostico. El hash
    queda vacio hasta que se corra bajar."""
    cliente = cliente or ClienteHttp(WEB, timeout_seg=120)
    cliente.session.headers.update({"User-Agent": "monitor-de-traslado (proyecto personal)"})
    web = leer_listado(cliente._get(LISTADO_URL, {}).text)
    previo = pd.read_csv(LISTADO, parse_dates=["publicado"], dtype={"sha256": str})
    nuevos = web[~web["archivo"].isin(previo["archivo"])].assign(sha256="")
    if not nuevos.empty:
        pd.concat([previo, nuevos], ignore_index=True).to_csv(LISTADO, index=False)
    log.info("%d informes nuevos en el calendario", len(nuevos))
    return len(nuevos)


def leer_agenda(lineas: list[str], anio: int) -> pd.DataFrame:
    """Las fechas del ipc y del mayorista en el calendario de difusion del semestre.

    El pdf tiene un titulo por mes y debajo cada dia ("15 MA Indice de precios al
    consumidor..."); lo que sale el mismo dia sigue en las lineas de abajo, sin numero.
    Cada fecha se valida con el dia de la semana y con que el informe salga el mes siguiente
    al que describe: si algo no cierra, la linea se descarta y la web vuelve a estimar.
    """
    filas = []
    mes = dia = semana = None
    for renglon in lineas:
        texto = extraer_pdf.normalizar(renglon)
        if texto in extraer_pdf.MESES:
            mes, dia = extraer_pdf.MESES[texto], None
            continue
        m = RENGLON_DIA.match(" ".join(renglon.split()))
        if m:
            dia, semana = int(m.group(1)), m.group(2)
        dataset = next((d for d, que in QUE_SALE.items() if que in texto), None)
        referencia = extraer_pdf.mes_del_titulo(texto)
        if dataset is None or referencia is None or mes is None or dia is None:
            continue
        describe = pd.Timestamp(referencia // 100, referencia % 100, 1)
        try:
            sale = pd.Timestamp(anio, mes, dia)
        except ValueError:
            continue
        if sale.weekday() != SEMANA[semana] or sale.replace(day=1) != describe + pd.DateOffset(
            months=1
        ):
            log.warning("agenda: no cierra %r el %s/%s", renglon, dia, mes)
            continue
        filas.append({"dataset": dataset, "fecha": describe, "publica": sale})
    return pd.DataFrame(filas, columns=["dataset", "fecha", "publica"])


def lineas_del_pdf(contenido: bytes) -> list[list[str]]:
    """El texto de cada pagina entera y de cada mitad: si el pdf viene en dos columnas,
    extract_text mezcla los renglones de las dos."""
    lecturas: list[list[str]] = [[], [], []]
    with pdfplumber.open(io.BytesIO(contenido)) as pdf:
        for pagina in pdf.pages:
            ancho, alto = pagina.width, pagina.height
            partes = [
                pagina,
                pagina.crop((0, 0, ancho / 2, alto)),
                pagina.crop((ancho / 2, 0, ancho, alto)),
            ]
            for i, parte in enumerate(partes):
                lecturas[i] += (parte.extract_text() or "").splitlines()
    return lecturas


def agenda_del_pdf(contenido: bytes, anio: int) -> pd.DataFrame:
    leidas = pd.concat(
        [leer_agenda(lineas, anio) for lineas in lineas_del_pdf(contenido)], ignore_index=True
    ).drop_duplicates()
    # si dos lecturas dan fechas distintas para el mismo mes, no se usa ninguna
    dudosas = leidas.duplicated(["dataset", "fecha"], keep=False)
    if dudosas.any():
        log.warning("agenda: fechas que no coinciden, se descartan\n%s", leidas[dudosas])
    return leidas[~dudosas].reset_index(drop=True)


def actualizar_agenda(cliente: ClienteHttp | None = None, hoy: pd.Timestamp | None = None) -> int:
    """Baja el calendario de este semestre y el del que viene (si ya salio) y guarda las
    fechas en agenda.csv. Lo que ya estaba se pisa solo si el indec lo cambio."""
    cliente = cliente or ClienteHttp(WEB, timeout_seg=120, reintentos=1)
    cliente.session.headers.update({"User-Agent": "monitor-de-traslado (proyecto personal)"})
    hoy = hoy or pd.Timestamp.today()
    semestre = 1 if hoy.month <= 6 else 2
    pedidos = [(hoy.year, semestre), (hoy.year + semestre - 1, 3 - semestre)]
    nuevas = []
    for anio, sem in pedidos:
        try:
            pdf = cliente._get(CALENDARIO_PDF.format(semestre=sem, anio=anio), {}).content
        except ErrorApi as e:
            log.info("calendario %ssem%s: %s", sem, anio, e)
            continue
        nuevas.append(agenda_del_pdf(pdf, anio))
    if not nuevas or all(n.empty for n in nuevas):
        log.warning("agenda: no se pudo leer ningun calendario, queda la anterior")
        return 0
    agenda = pd.concat(nuevas, ignore_index=True)
    if AGENDA.exists():
        previa = pd.read_csv(AGENDA, parse_dates=["fecha", "publica"])
        agenda = pd.concat([previa, agenda], ignore_index=True)
    agenda = (
        agenda.drop_duplicates(["dataset", "fecha"], keep="last")
        .sort_values(["dataset", "fecha"])
        .reset_index(drop=True)
    )
    agenda.to_csv(AGENDA, index=False, date_format="%Y-%m-%d")
    log.info("agenda: %d fechas", len(agenda))
    return len(agenda)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Informes tecnicos del INDEC")
    parser.add_argument("paso", choices=["bajar", "procesar", "calendario"])
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    if args.paso == "bajar":
        bajar()
    elif args.paso == "calendario":
        actualizar_calendario()
        actualizar_agenda()
    else:
        extraer_pdf.main([str(CARPETA_PDF), str(PRIMEROS_DATOS)])
    return 0


if __name__ == "__main__":
    sys.exit(main())
