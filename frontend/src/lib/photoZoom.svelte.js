// Visor de fotos global con zoom (estado compartido entre componentes).

export const photoZoom = $state({
  open: false,
  items: [],
  index: 0,
});

function normalize(items) {
  const list = Array.isArray(items) ? items : [items];
  return list
    .map((item) => {
      if (typeof item === 'string') return { src: item, alt: '' };
      return { src: item?.src ?? item?.url ?? '', alt: item?.alt ?? item?.caption ?? '' };
    })
    .filter((item) => !!item.src);
}

export function openPhotos(items, index = 0) {
  const list = normalize(items);
  if (!list.length) return;
  photoZoom.items = list;
  photoZoom.index = Math.max(0, Math.min(Number(index) || 0, list.length - 1));
  photoZoom.open = true;
}

export function openPhoto(src, alt = '') {
  openPhotos([{ src, alt }], 0);
}

export function closeZoom() {
  photoZoom.open = false;
}
