"""URLs de los archivos servidos bajo /api/media."""

from app.database import DATA_DIR

MEDIA_DIR = DATA_DIR / "media"


def media_url(relative: str) -> str:
    """Devuelve la URL pública de un archivo de media.

    Añade `?v=<mtime>` para que, cuando una foto se reemplaza conservando el
    mismo nombre (avatares, fotos de despensa, casa, etc.), el navegador y la
    PWA no sigan mostrando la versión vieja en caché.
    """
    if not relative:
        return ""
    try:
        version = int((MEDIA_DIR / relative).stat().st_mtime)
    except OSError:
        version = 0
    return f"/api/media/{relative}?v={version}"
