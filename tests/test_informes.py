import pandas as pd
import pytest

from monitor import informes
from monitor.informes import leer_listado


def bloque(fecha, titulo, archivo, copete=""):
    return f"""
  <div class="row">
    <div class="col-lg-9"><div>{fecha}</div>
      <div class="mb-3"><span class="font-bold">{titulo}</span></div>
      <div><span class="copete">{copete}</span></div>
    </div>
    <div class="col-lg-3">
      <a class="btn" href="/uploads/informesdeprensa/{archivo}">pdf</a>
    </div>
  </div>"""


HTML = (
    '<div id="resultadosbusqueda">'
    + bloque("17/11/2026", "SIPM", "ipm_11_26ABC123.pdf", "El IPIM subio 1,6%")
    + bloque("25/11/2026", "Supermercados", "super_11_26X.pdf")
    + bloque("15/02/2018", "SIPM, base 1993 = 100", "ipm_02_18.pdf")
    + bloque("13/11/2026", "IPC", "ipc_11_26F00.pdf")
    + "</div>"
)


def test_lee_solo_mayorista_e_ipc_desde_la_base_nueva():
    df = leer_listado(HTML)
    # supermercados no va, y el mayorista de feb-2018 es de la base 1993
    assert df["archivo"].tolist() == ["ipc_11_26F00.pdf", "ipm_11_26ABC123.pdf"]
    ipm = df[df["tipo"] == "ipm"].iloc[0]
    assert ipm["publicado"] == pd.Timestamp("2026-11-17")
    assert "1,6%" in ipm["resumen"]
    assert ipm["url"] == "/uploads/informesdeprensa/ipm_11_26ABC123.pdf"


class ClienteFalso:
    def __init__(self, html):
        self.html = html
        self.session = type("S", (), {"headers": {}})()

    def _get(self, endpoint, params):
        return type("R", (), {"text": self.html})()


def test_calendario_suma_solo_lo_nuevo_y_no_toca_los_hashes(tmp_path, monkeypatch):
    listado = tmp_path / "listado.csv"
    monkeypatch.setattr(informes, "LISTADO", listado)
    previo = leer_listado(HTML).iloc[:1].assign(sha256="abc")
    previo.to_csv(listado, index=False)
    assert informes.actualizar_calendario(ClienteFalso(HTML)) == 1
    df = pd.read_csv(listado, dtype={"sha256": str})
    assert len(df) == 2
    assert df.loc[df["archivo"] == previo["archivo"].iloc[0], "sha256"].iloc[0] == "abc"
    # la segunda vez no hay nada nuevo
    assert informes.actualizar_calendario(ClienteFalso(HTML)) == 0


def test_si_cambia_la_pagina_frena_en_vez_de_guardar_nada():
    with pytest.raises(ValueError, match="ningun informe"):
        leer_listado("<html><body><p>Sitio en mantenimiento</p></body></html>")


# como sale el texto del calendario de difusion: titulo por mes, "dia semana titulo" y lo que
# sale el mismo dia en las lineas de abajo, sin numero
CALENDARIO = """Octubre
13 MA Índice de precios al consumidor (IPC). Cobertura nacional. Septiembre de 2026
Índices de patentamientos. Tercer trimestre de 2026
16 VI Valorización mensual de la canasta de crianza. Septiembre de 2026
Sistema de índices de precios mayoristas (SIPM). Septiembre de 2026
Noviembre
12 JU Índice de precios al consumidor (IPC). Cobertura nacional. Octubre de 2026
17 MA Índice del costo de la construcción (ICC). Octubre de 2026
Sistema de índices de precios mayoristas (SIPM). Octubre de 2026
Diciembre
15 MA Índice de precios al consumidor (IPC). Cobertura nacional. Noviembre de 2026
17 JU Sistema de índices de precios mayoristas (SIPM). Noviembre de 2026""".splitlines()


def test_agenda_lee_el_dia_de_cada_informe():
    df = informes.leer_agenda(CALENDARIO, 2026)
    fechas = {
        (d, f.strftime("%Y-%m")): p.strftime("%Y-%m-%d") for d, f, p in df.itertuples(index=False)
    }
    assert fechas == {
        ("ipc", "2026-09"): "2026-10-13",
        ("mayorista", "2026-09"): "2026-10-16",
        ("ipc", "2026-10"): "2026-11-12",
        ("mayorista", "2026-10"): "2026-11-17",
        ("ipc", "2026-11"): "2026-12-15",
        ("mayorista", "2026-11"): "2026-12-17",
    }


def test_agenda_descarta_lo_que_no_cierra():
    lineas = [
        "Diciembre",
        # el 15 de diciembre de 2026 es martes, no lunes
        "15 LU Índice de precios al consumidor (IPC). Cobertura nacional. Noviembre de 2026",
        # sale en diciembre pero dice describir septiembre
        "17 JU Sistema de índices de precios mayoristas (SIPM). Septiembre de 2026",
        # sin titulo de mes antes no se sabe que dia es
    ]
    assert informes.leer_agenda(lineas, 2026).empty
    sin_mes = ["15 MA Índice de precios al consumidor (IPC). Noviembre de 2026"]
    assert informes.leer_agenda(sin_mes, 2026).empty


def test_agenda_en_el_cambio_de_anio():
    lineas = ["Enero", "14 JU Índice de precios al consumidor (IPC). Diciembre de 2026"]
    df = informes.leer_agenda(lineas, 2027)
    assert df.iloc[0]["fecha"] == pd.Timestamp("2026-12-01")
    assert df.iloc[0]["publica"] == pd.Timestamp("2027-01-14")


def test_agenda_descarta_si_dos_lecturas_no_coinciden(monkeypatch):
    otra = [x.replace("15 MA", "22 MA") for x in CALENDARIO]
    monkeypatch.setattr(informes, "lineas_del_pdf", lambda _: [CALENDARIO, otra, []])
    df = informes.agenda_del_pdf(b"", 2026)
    assert ("ipc", pd.Timestamp("2026-11-01")) not in set(zip(df.dataset, df.fecha, strict=True))
    assert len(df) == 5


class ClientePdf:
    """Devuelve el calendario de 2sem2026 y 404 para el siguiente, que todavia no salio."""

    def __init__(self):
        self.session = type("S", (), {"headers": {}})()
        self.pedidos = []

    def _get(self, endpoint, params):
        self.pedidos.append(endpoint)
        if "2sem2026" not in endpoint:
            raise informes.ErrorApi(f"{endpoint}: status 404")
        return type("R", (), {"content": b"pdf"})()


def test_actualizar_agenda_guarda_y_pisa_lo_que_cambio(tmp_path, monkeypatch):
    agenda = tmp_path / "agenda.csv"
    monkeypatch.setattr(informes, "AGENDA", agenda)
    monkeypatch.setattr(informes, "lineas_del_pdf", lambda _: [CALENDARIO])
    pd.DataFrame(
        {
            "dataset": ["ipc", "ipc"],
            "fecha": ["2026-06-01", "2026-11-01"],
            "publica": ["2026-07-14", "2026-12-10"],
        }
    ).to_csv(agenda, index=False)
    cliente = ClientePdf()
    assert informes.actualizar_agenda(cliente, hoy=pd.Timestamp("2026-12-01")) == 7
    assert cliente.pedidos == [
        "ftp/cuadros/publicaciones/calendario_2sem2026.pdf",
        "ftp/cuadros/publicaciones/calendario_1sem2027.pdf",
    ]
    df = pd.read_csv(agenda)
    # junio queda, y noviembre se corrige con lo que dice el calendario
    assert (
        df.loc[(df.dataset == "ipc") & (df.fecha == "2026-11-01"), "publica"].item() == "2026-12-15"
    )
    assert "2026-06-01" in set(df.fecha)


def test_actualizar_agenda_sin_calendario_deja_la_anterior(tmp_path, monkeypatch):
    agenda = tmp_path / "agenda.csv"
    monkeypatch.setattr(informes, "AGENDA", agenda)
    agenda.write_text("dataset,fecha,publica\nipc,2026-11-01,2026-12-15\n")
    cliente = ClientePdf()
    cliente._get = lambda endpoint, params: (_ for _ in ()).throw(informes.ErrorApi("caido"))
    assert informes.actualizar_agenda(cliente, hoy=pd.Timestamp("2026-12-01")) == 0
    assert "2026-12-15" in agenda.read_text()
