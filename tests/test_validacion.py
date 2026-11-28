import logging

import pandas as pd
import pytest

from monitor.validacion import ErrorValidacion, validar


def test_datos_buenos_pasan(df_ipc, conf_ipc):
    df = validar(df_ipc, conf_ipc, "ipc")
    assert len(df) == len(df_ipc)
    assert df["periodo"].dtype.kind == "i"
    assert df["valor"].dtype.kind == "f"


def test_vacio_frena(df_ipc, conf_ipc):
    with pytest.raises(ErrorValidacion, match="0 filas"):
        validar(df_ipc.iloc[0:0], conf_ipc)


def test_falta_columna_frena(df_ipc, conf_ipc):
    with pytest.raises(ErrorValidacion, match="valor"):
        validar(df_ipc.drop(columns="valor"), conf_ipc)


def test_filas_repetidas_frenan(df_ipc, conf_ipc):
    with pytest.raises(ErrorValidacion):
        validar(df_ipc.head(3).pipe(lambda d: d.loc[[0, 0, 1]]), conf_ipc)


def test_mes_invalido_frena(df_ipc, conf_ipc):
    df_ipc.loc[0, "periodo"] = 202613
    with pytest.raises(ErrorValidacion):
        validar(df_ipc, conf_ipc)


def test_valor_no_numerico_frena(df_ipc, conf_ipc):
    df_ipc["valor"] = df_ipc["valor"].astype(object)
    df_ipc.loc[0, "valor"] = "abc"
    with pytest.raises(ErrorValidacion):
        validar(df_ipc, conf_ipc)


def test_clave_nula_frena(df_ipc, conf_ipc):
    df_ipc.loc[0, "region"] = None
    with pytest.raises(ErrorValidacion):
        validar(df_ipc, conf_ipc)


def test_valor_nuevo_avisa_pero_no_frena(df_ipc, conf_ipc, caplog):
    df_ipc.loc[0, "region"] = "Antartida"
    with caplog.at_level(logging.WARNING):
        validar(df_ipc, conf_ipc, "ipc")
    assert "Antartida" in caplog.text


def test_columna_nueva_avisa_pero_no_frena(df_ipc, conf_ipc, caplog):
    df_ipc["fecha_publicacion"] = "2026-11-12"
    with caplog.at_level(logging.WARNING):
        validar(df_ipc, conf_ipc, "ipc")
    assert "fecha_publicacion" in caplog.text


def test_tildes_no_cuentan_como_valor_nuevo(df_ipc, conf_ipc, caplog):
    # la api manda "Division" con tilde y en el config esta sin
    with caplog.at_level(logging.WARNING):
        validar(df_ipc, conf_ipc, "ipc")
    assert "valores nuevos" not in caplog.text


def test_valor_vacio_sin_la_marca_del_indec_frena(df_ipc, conf_ipc):
    # el indec marca con /// lo que no pudo relevar. un vacio sin marca es una respuesta rota
    df_ipc.loc[0, "valor"] = None
    with pytest.raises(ErrorValidacion, match="vacios"):
        validar(df_ipc, conf_ipc)


def test_valor_vacio_con_la_marca_pasa(df_ipc, conf_ipc):
    df_ipc["valor_null"] = df_ipc["valor_null"].astype(object)
    df_ipc.loc[0, ["valor", "valor_null"]] = [None, "///"]
    assert len(validar(df_ipc, conf_ipc)) == len(df_ipc)


def test_periodo_futuro_frena(df_ipc, conf_ipc):
    # si la api manda un mes que todavia no paso, el modelo creeria que ya salio el dato
    hoy = pd.Timestamp("2026-11-28", tz="UTC")
    df_ipc.loc[0, "periodo"] = 202612
    with pytest.raises(ErrorValidacion, match="todavia no pasaron"):
        validar(df_ipc, conf_ipc, hoy=hoy)
    df_ipc.loc[0, "periodo"] = 202611
    assert len(validar(df_ipc, conf_ipc, hoy=hoy)) == len(df_ipc)
