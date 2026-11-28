#!/usr/bin/env bash
# commitea y pushea lo que cambio en las rutas que se pasan. lo usan los dos workflows del bot.
#   scripts/commitear.sh "mensaje" ruta [ruta...]
# si alguien pusheo en el medio, rebasa y reintenta. si no habia nada que subir, sale con 0
set -euo pipefail

mensaje="$1"
shift

git config user.name "github-actions[bot]"
git config user.email "41898282+github-actions[bot]@users.noreply.github.com"
git add -- "$@"
if git diff --cached --quiet; then
  echo "Sin cambios en $*, no hay nada que commitear"
  exit 0
fi
git commit -q -m "$mensaje"

# el token se usa solo en este paso y nunca queda escrito en .git/config: los pasos de antes
# (dependencias, dbt, los modelos) corren sin poder pushear
auth=()
if [ -n "${GH_TOKEN:-}" ]; then
  cabecera="$(printf 'x-access-token:%s' "$GH_TOKEN" | base64 -w0)"
  echo "::add-mask::$cabecera"
  auth=(-c "http.https://github.com/.extraheader=AUTHORIZATION: basic $cabecera")
fi

for intento in 1 2 3; do
  # -X theirs: si choca con un push de otro en los mismos archivos de datos, gana lo que acaba
  # de generar el bot (en un rebase "theirs" es el commit que se esta aplicando)
  if git "${auth[@]}" pull -q --rebase -X theirs && git "${auth[@]}" push -q; then
    echo "Subido: $mensaje"
    exit 0
  fi
  git rebase --abort 2>/dev/null || true
  sleep $((intento * ${ESPERA_SEG:-15}))
done
echo "No se pudo pushear despues de 3 intentos" >&2
exit 1
