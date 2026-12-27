const SESSION_KEY = 'rackscan_session_v1';
const SNAPSHOTS_KEY = 'rackscan_snapshots_v1';
let sessionWriteGen = 0;

export function makeThumbnailDataUrl(dataUrl, maxDim = 900, quality = 0.68) {
  return new Promise((resolve) => {
    if (!dataUrl || typeof Image === 'undefined') {
      resolve(dataUrl || null);
      return;
    }
    const img = new Image();
    img.onload = () => {
      try {
        const scale = Math.min(1, maxDim / Math.max(img.width || 1, img.height || 1));
        if (scale >= 0.99 && dataUrl.length < 320_000) {
          resolve(dataUrl);
          return;
        }
        const cw = Math.max(1, Math.round(img.width * scale));
        const ch = Math.max(1, Math.round(img.height * scale));
        const canvas = document.createElement('canvas');
        canvas.width = cw;
        canvas.height = ch;
        const ctx = canvas.getContext('2d');
        ctx.drawImage(img, 0, 0, cw, ch);
        resolve(canvas.toDataURL('image/jpeg', quality));
      } catch {
        resolve(dataUrl.length < 400_000 ? dataUrl : null);
      }
    };
    img.onerror = () => resolve(null);
    img.src = dataUrl;
  });
}

export function loadSession() {
  try {
    const raw = localStorage.getItem(SESSION_KEY);
    if (!raw) return null;
    const parsed = JSON.parse(raw);
    if (!parsed || !Array.isArray(parsed.racks)) return null;
    return parsed;
  } catch {
    return null;
  }
}

export async function saveSession({ racks, selectedRackId, blanksFreeMap, rackStyle, conf }) {
  const gen = ++sessionWriteGen;
  try {
    const compactRacks = [];
    for (const r of racks.slice(0, 10)) {
      const thumb = r.image_data_url ? await makeThumbnailDataUrl(r.image_data_url, 860, 0.66) : null;
      if (gen !== sessionWriteGen) return;
      compactRacks.push({ ...r, image_data_url: thumb });
    }
    if (gen !== sessionWriteGen) return;
    const payload = {
      savedAt: new Date().toISOString(),
      selectedRackId,
      blanksFreeMap,
      rackStyle,
      conf,
      racks: compactRacks,
    };
    const json = JSON.stringify(payload);
    localStorage.setItem(SESSION_KEY, json);
  } catch {
    if (gen !== sessionWriteGen) return;
    // Если квота localStorage переполнена — пробуем сохранить без картинок
    try {
      const metaOnly = racks.slice(0, 10).map((r) => ({ ...r, image_data_url: null }));
      localStorage.setItem(
        SESSION_KEY,
        JSON.stringify({
          savedAt: new Date().toISOString(),
          selectedRackId,
          blanksFreeMap,
          rackStyle,
          conf,
          racks: metaOnly,
        })
      );
    } catch {
      // ignore storage errors gracefully
    }
  }
}

export function clearSession() {
  sessionWriteGen += 1;
  try {
    localStorage.removeItem(SESSION_KEY);
  } catch {
    // ignore
  }
}

export function loadSnapshots() {
  try {
    const raw = localStorage.getItem(SNAPSHOTS_KEY);
    if (!raw) return [];
    const parsed = JSON.parse(raw);
    return Array.isArray(parsed) ? parsed : [];
  } catch {
    return [];
  }
}

export function saveSnapshots(list) {
  try {
    localStorage.setItem(SNAPSHOTS_KEY, JSON.stringify(list.slice(0, 30)));
    return true;
  } catch {
    return false;
  }
}
