-- lo que el indec anuncia en su calendario semestral. el informe sale el mes siguiente al
-- que describe; monitor.informes ya descarta las fechas que no cierran

select
    dataset,
    cast(fecha as date) as fecha,
    cast(publica as date) as publica
from {{ source('informes', 'agenda') }}
