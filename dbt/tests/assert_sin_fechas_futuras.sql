-- ningun dato puede ser de un mes (o un dia, el dolar) posterior a cuando se bajo

select 'bcra' as fuente, fecha, descargado_utc
from {{ ref('stg_bcra__versiones') }}
where fecha > cast(descargado_utc as date)
union all
select fuente, fecha, descargado_utc
from {{ ref('int_series_indice') }}
inner join (
    select 'ipc' as fuente, max(cast(_descargado_utc as timestamp)) as descargado_utc
    from {{ source('raw', 'ipc') }}
    union all
    select 'mayorista', max(cast(_descargado_utc as timestamp))
    from {{ source('raw', 'mayorista') }}
) using (fuente)
where fecha > date_trunc('month', descargado_utc)
