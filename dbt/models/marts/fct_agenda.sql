-- cuando va a salir cada mes. la web lo usa para decir el dia exacto del proximo dato;
-- si el mes no esta, lo estima con los dias de los ultimos dos anios
select dataset, fecha, publica
from {{ ref('stg_informes__agenda') }}
