-- todas las series terminan en el ultimo mes publicado de su etapa.
-- si una se corta antes, la api dejo de mandar ese rubro o esa region y el modelo
-- usaria datos viejos sin enterarse

with series as (
    select par_id, etapa, region, max(fecha) as hasta
    from {{ ref('fct_precios') }}
    group by all
),

ultimo as (
    select etapa, max(hasta) as ultimo_mes
    from series
    group by all
)

select s.*, u.ultimo_mes
from series as s
inner join ultimo as u using (etapa)
where s.hasta < u.ultimo_mes
