#!/bin/sh
# Arranca como root solo para corregir el dueño de los datos (volúmenes viejos
# se crearon como root) y después ejecuta el servicio como el usuario "app".
set -e
mkdir -p /app/data /app/data/home
chown -R app:app /app/data
export HOME=/app/data/home
exec setpriv --reuid=app --regid=app --init-groups "$@"
