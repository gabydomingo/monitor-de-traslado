-- cuando se publico cada mes. el informe sale el mes siguiente al que describe.
-- si el indec vuelve a subir el informe de un mes (una fe de erratas, otro nombre de archivo)
-- vale la primera fecha: el dato fue publico desde ese dia

select
    case tipo when 'ipm' then 'mayorista' else tipo end as dataset,
    cast(date_trunc('month', cast(publicado as date)) - interval 1 month as date) as fecha,
    cast(publicado as date) as publicado,
    archivo
from {{ source('informes', 'listado') }}
qualify row_number() over (partition by dataset, fecha order by publicado, archivo) = 1
