"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import type { Resumen } from "@/lib/tipos";
import { useArchivo } from "@/lib/cliente";
import type { Mapa } from "@/lib/medidas";
import type { RegionId } from "@/lib/colores";
import { indexar } from "@/lib/consultas";
import { Franja } from "./Franja";
import { MapaRegiones } from "./MapaRegiones";
import { PanelRegion } from "./PanelRegion";
import { VistaRubro } from "./VistaRubro";
import { SeccionPronostico } from "./SeccionPronostico";
import { Seguro } from "./Seguro";

// la region elegida gobierna todo: franja, panel, rubro y pronostico cambian juntos
export function Monitor({ resumen, mapa }: { resumen: Resumen; mapa: Mapa }) {
  const [region, setRegion] = useState<RegionId>("GBA");
  const [rubro, setRubro] = useState("carnes");
  const idx = useMemo(() => indexar(resumen), [resumen]);
  // las series se piden apenas carga la pagina: el panel y el rubro las usan enseguida
  const series = useArchivo("series");

  // el mes del panel. arranca en el ultimo dato; con ?mes=2023-12 en el link abre en ese mes.
  // un mes que no existe (2025-13, 2010-01) se ignora y queda el ultimo
  const ultimo = resumen.meta.ultimoMes;
  const primero = resumen.automatizacion.primerMes;
  const [mes, setMesEstado] = useState(ultimo);
  useEffect(() => {
    const pedido = new URLSearchParams(window.location.search).get("mes");
    if (
      pedido &&
      /^\d{4}-(0[1-9]|1[0-2])$/.test(pedido) &&
      pedido >= primero &&
      pedido < ultimo
    ) {
      setMesEstado(pedido);
    }
  }, [ultimo, primero]);
  const setMes = useCallback(
    (m: string) => {
      setMesEstado(m);
      const url = new URL(window.location.href);
      if (m === ultimo) url.searchParams.delete("mes");
      else url.searchParams.set("mes", m);
      window.history.replaceState(null, "", url);
    },
    [ultimo],
  );

  // la pagina quedo abierta y mientras tanto salio un mes nuevo: lo que se baja ahora no
  // coincide con lo que vino en el html
  const desactualizada = !!series?.meses?.length && series.meses.at(-1)! > ultimo;

  return (
    <>
      {desactualizada && (
        <p
          role="status"
          className="mx-auto max-w-[1200px] px-4 pt-3 text-[0.9375rem] md:px-8"
        >
          <span className="block border border-tinta px-4 py-2">
            Salieron datos nuevos desde que abriste la página.{" "}
            <a href="">Recargá para verlos</a>.
          </span>
        </p>
      )}
      <Franja
        resumen={resumen}
        idx={idx}
        region={region}
        onRegion={setRegion}
      />

      <section
        id="region"
        aria-labelledby="titulo-region"
        className="mx-auto grid scroll-mt-4 max-w-[1200px] gap-x-12 px-4 md:grid-cols-[minmax(0,5fr)_minmax(0,6fr)] md:px-8"
      >
        <div className="border-b border-filete py-6 md:sticky md:top-0 md:self-start md:border-b-0 md:py-8">
          <Seguro>
            <MapaRegiones
              mapa={mapa}
              resumen={resumen}
              idx={idx}
              region={region}
              onRegion={setRegion}
              series={series}
              mes={mes}
            />
          </Seguro>
        </div>
        <Seguro>
          <PanelRegion
            resumen={resumen}
            series={series}
            idx={idx}
            region={region}
            mes={mes}
            onMes={setMes}
          />
        </Seguro>
      </section>

      <Seguro>
        <VistaRubro
          resumen={resumen}
          series={series}
          idx={idx}
          region={region}
          rubro={rubro}
          onRubro={setRubro}
        />
      </Seguro>

      <Seguro>
        <SeccionPronostico resumen={resumen} idx={idx} region={region} />
      </Seguro>
    </>
  );
}
