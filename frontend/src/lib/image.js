// Reduce una foto en el navegador antes de subirla: menos datos en móvil,
// orientación correcta y JPEG uniforme (las cámaras suelen dar fotos de varios MB
// o formatos que el servidor no siempre puede leer).
export async function prepareImage(file, { maxSide = 1280, quality = 0.88 } = {}) {
  if (!file || !file.type?.startsWith("image/")) return file;
  let url = "";
  try {
    let source;
    if (typeof createImageBitmap === "function") {
      try {
        source = await createImageBitmap(file, { imageOrientation: "from-image" });
      } catch {
        source = await createImageBitmap(file);
      }
    } else {
      url = URL.createObjectURL(file);
      const img = new Image();
      img.decoding = "async";
      await new Promise((resolve, reject) => {
        img.onload = resolve;
        img.onerror = () => reject(new Error("imagen ilegible"));
        img.src = url;
      });
      source = img;
    }
    const width = "naturalWidth" in source ? source.naturalWidth : source.width;
    const height = "naturalHeight" in source ? source.naturalHeight : source.height;
    if (!width || !height) return file;
    const scale = Math.min(1, maxSide / Math.max(width, height));
    const canvas = document.createElement("canvas");
    canvas.width = Math.max(1, Math.round(width * scale));
    canvas.height = Math.max(1, Math.round(height * scale));
    const ctx = canvas.getContext("2d");
    if (!ctx) return file;
    // Fondo blanco por si la foto es PNG con transparencia.
    ctx.fillStyle = "#fff";
    ctx.fillRect(0, 0, canvas.width, canvas.height);
    ctx.drawImage(source, 0, 0, canvas.width, canvas.height);
    const blob = await new Promise((resolve) => canvas.toBlob(resolve, "image/jpeg", quality));
    if (!blob) return file;
    const name = `${(file.name || "foto").replace(/\.[^.]+$/, "")}.jpg`;
    return new File([blob], name, { type: "image/jpeg" });
  } catch {
    // Si el navegador no puede decodificarla (p. ej. HEIC), se intenta tal cual.
    return file;
  } finally {
    if (url) URL.revokeObjectURL(url);
  }
}
