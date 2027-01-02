#!/bin/sh
# Arranca como root solo para corregir el dueño de los datos (volúmenes viejos
# se crearon como root) y después ejecuta el servicio como el usuario "app".
set -e
mkdir -p /app/data
chown -R app:app /app/data
exec setpriv --reuid=app --regid=app --init-groups "$@"
