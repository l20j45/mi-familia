#!/bin/sh
# Backup diario de la app: base de datos + medios (fotos, avatares, archivos).
# Copia consistente de la SQLite y tar de media/files. Guarda 14 dias.
set -e
DEST=/home/l20j45/mi-familia-backups
TS=$(date +%F)
mkdir -p "$DEST"
docker run --rm \
  -v mi-familia_backend-data:/data:ro \
  -v "$DEST":/backup \
  alpine sh -c "
    apk add -q sqlite >/dev/null 2>&1
    if [ -f /data/app.db ]; then
      sqlite3 /data/app.db \".backup /backup/app-$TS.sqlite\"
    else
      echo 'app.db no existe todavia'
    fi
    tar czf /backup/media-$TS.tar.gz -C /data media files 2>/dev/null \
      || tar czf /backup/media-$TS.tar.gz -C /data media 2>/dev/null \
      || echo 'sin media que guardar'
  "
ls -1t "$DEST"/app-*.sqlite 2>/dev/null | tail -n +15 | xargs -r rm -f
ls -1t "$DEST"/media-*.tar.gz 2>/dev/null | tail -n +15 | xargs -r rm -f
echo "[$(date)] backup app $TS OK"
