-- el dolar tiene que ser positivo y no puede multiplicarse o dividirse por mas de 3 de un
-- dia habil al otro (la devaluacion de dic-2023 fue x2,2). el rem va entre 0 y 1000% anual.
-- atrapa comas corridas, ceros y signos cambiados

with dolar as (
    select
        fecha,
        valor,
        lag(valor) over (order by fecha) as anterior
    from {{ ref('stg_bcra') }}
    where variable = 'tipo_cambio_mayorista'
)

select 'dolar' as serie, fecha, valor
from dolar
where valor <= 0 or valor / anterior > 3 or valor / anterior < 1.0 / 3
union all
select 'rem', fecha, valor
from {{ ref('stg_bcra') }}
where variable = 'rem_12m' and (valor <= 0 or valor > 1000)
