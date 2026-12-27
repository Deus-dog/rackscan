export const DEVICE_TYPE_RU = {
  closed_unit: 'Панель / заглушка',
  firewall: 'Межсетевой экран',
  gateway: 'Шлюз',
  pdu: 'PDU / питание',
  psu: 'Блок питания',
  patch_panel: 'Патч-панель',
  router: 'Маршрутизатор',
  server: 'Сервер',
  storage_unit: 'СХД / NAS',
  switch: 'Коммутатор',
  ups: 'ИБП',
  device: 'Устройство',
};

export const DEVICE_TYPE_SHORT = {
  closed_unit: 'Загл.',
  firewall: 'FW',
  gateway: 'GW',
  pdu: 'PDU',
  psu: 'PSU',
  patch_panel: 'Патч',
  router: 'Router',
  server: 'Сервер',
  storage_unit: 'СХД',
  switch: 'Switch',
  ups: 'ИБП',
  device: '',
};

export const DEVICE_TYPE_COLORS = {
  closed_unit: { bg: '#e2e8f0', fg: '#475569', border: '#cbd5e1', face: '#94a3b8' },
  firewall: { bg: '#fef2f2', fg: '#b91c1c', border: '#fecaca', face: '#2b2430' },
  gateway: { bg: '#f0fdf4', fg: '#15803d', border: '#bbf7d0', face: '#22303c' },
  pdu: { bg: '#fefce8', fg: '#a16207', border: '#fef08a', face: '#292d34' },
  psu: { bg: '#fff7ed', fg: '#c2410c', border: '#fed7aa', face: '#333a45' },
  patch_panel: { bg: '#f1f5f9', fg: '#334155', border: '#cbd5e1', face: '#2d3748' },
  router: { bg: '#eff6ff', fg: '#1d4ed8', border: '#bfdbfe', face: '#1f334a' },
  server: { bg: '#eef2ff', fg: '#4338ca', border: '#c7d2fe', face: '#273142' },
  storage_unit: { bg: '#f5f3ff', fg: '#6d28d9', border: '#ddd6fe', face: '#1e2530' },
  switch: { bg: '#ecfeff', fg: '#0e7490', border: '#a5f3fc', face: '#314154' },
  ups: { bg: '#f3f4f6', fg: '#111827', border: '#d1d5db', face: '#161b22' },
  device: { bg: '#f8fafc', fg: '#475569', border: '#e2e8f0', face: '#334155' },
};

export function resolveDeviceType(dev) {
  if (!dev) return 'device';
  if (dev.is_blank) return 'closed_unit';
  const raw = String(dev.device_type || dev.label || 'device')
    .trim()
    .toLowerCase()
    .replaceAll('-', '_')
    .replaceAll(' ', '_');
  if (raw in DEVICE_TYPE_RU) return raw;
  return 'device';
}

export function getDeviceTypeLabel(dev) {
  const key = resolveDeviceType(dev);
  return dev?.device_type_ru && key !== 'closed_unit'
    ? dev.device_type_ru
    : DEVICE_TYPE_RU[key] || 'Устройство';
}

export function orderCorners(corners) {
  if (!corners || corners.length !== 4) return null;
  const pts = corners.map((c) => ({ x: Number(c.x), y: Number(c.y) }));
  const sums = pts.map((p) => p.x + p.y);
  const diffs = pts.map((p) => p.y - p.x);
  const tl = pts[sums.indexOf(Math.min(...sums))];
  const br = pts[sums.indexOf(Math.max(...sums))];
  const tr = pts[diffs.indexOf(Math.min(...diffs))];
  const bl = pts[diffs.indexOf(Math.max(...diffs))];
  return [tl, tr, br, bl];
}

/**
 * Раскладывает устройства с общими U-слотами без наложения друг на друга.
 * Используется и в CSS 3D (`DetailedPseudo3DRack`), и в WebGL 3D (`WebGLRack3D`).
 */
export function computeDeviceLayouts(devices, corners) {
  const layouts = {};
  const n = devices.length;
  if (!n) return layouts;

  const ord = orderCorners(corners);
  const normX = devices.map((d) => {
    if (!ord) return { x1: 0, x2: 1 };
    const [tl, tr, br, bl] = ord;
    const yMid = 0.5 * (d.bbox_px.y1 + d.bbox_px.y2);
    const lh = Math.max(1, bl.y - tl.y);
    const rh = Math.max(1, br.y - tr.y);
    const tL = Math.max(0, Math.min(1, (yMid - tl.y) / lh));
    const tR = Math.max(0, Math.min(1, (yMid - tr.y) / rh));
    const rx1 = tl.x + (bl.x - tl.x) * tL;
    const rx2 = tr.x + (br.x - tr.x) * tR;
    const span = Math.max(1, rx2 - rx1);
    const x1 = Math.max(0, Math.min(1, (d.bbox_px.x1 - rx1) / span));
    const x2 = Math.max(x1 + 0.08, Math.min(1, (d.bbox_px.x2 - rx1) / span));
    return { x1, x2 };
  });

  const adj = Array.from({ length: n }, () => []);
  for (let i = 0; i < n; i++) {
    for (let j = i + 1; j < n; j++) {
      if (devices[i].u_start <= devices[j].u_end && devices[j].u_start <= devices[i].u_end) {
        adj[i].push(j);
        adj[j].push(i);
      }
    }
  }

  const visited = new Array(n).fill(false);
  for (let i = 0; i < n; i++) {
    if (visited[i]) continue;
    const stack = [i];
    visited[i] = true;
    const comp = [];
    while (stack.length) {
      const cur = stack.pop();
      comp.push(cur);
      adj[cur].forEach((nb) => {
        if (!visited[nb]) {
          visited[nb] = true;
          stack.push(nb);
        }
      });
    }

    if (comp.length === 1) {
      layouts[devices[comp[0]].id] = { leftPct: 0, widthPct: 100, isSplit: false };
      continue;
    }

    let sideBySide = true;
    for (let a = 0; a < comp.length && sideBySide; a++) {
      const ia = comp[a];
      const wa = normX[ia].x2 - normX[ia].x1;
      if (wa > 0.72) sideBySide = false;
      for (let b = a + 1; b < comp.length && sideBySide; b++) {
        const ib = comp[b];
        if (devices[ia].u_start > devices[ib].u_end || devices[ib].u_start > devices[ia].u_end) {
          continue;
        }
        const wb = normX[ib].x2 - normX[ib].x1;
        const ovX = Math.min(normX[ia].x2, normX[ib].x2) - Math.max(normX[ia].x1, normX[ib].x1);
        if (ovX > 0.30 * Math.min(wa, wb)) {
          sideBySide = false;
        }
      }
    }

    if (sideBySide) {
      const sorted = [...comp].sort((a, b) => normX[a].x1 - normX[b].x1);
      const count = sorted.length;
      if (count === 2) {
        const [lIdx, rIdx] = sorted;
        const lx1 = Math.max(0, Math.min(48, normX[lIdx].x1 * 100));
        const rx2 = Math.max(52, Math.min(100, normX[rIdx].x2 * 100));
        const midRaw = 0.5 * (normX[lIdx].x2 + normX[rIdx].x1) * 100;
        const mid = Math.max(lx1 + 26, Math.min(rx2 - 26, midRaw));
        layouts[devices[lIdx].id] = { leftPct: lx1, widthPct: Math.max(26, mid - lx1), isSplit: true };
        layouts[devices[rIdx].id] = { leftPct: mid, widthPct: Math.max(26, rx2 - mid), isSplit: true };
      } else {
        const eqW = 100 / count;
        sorted.forEach((idx, pos) => {
          layouts[devices[idx].id] = { leftPct: pos * eqW, widthPct: eqW, isSplit: true };
        });
      }
      continue;
    }

    const sorted = [...comp].sort((a, b) => {
      if (devices[a].u_start !== devices[b].u_start) return devices[a].u_start - devices[b].u_start;
      return devices[b].u_height - devices[a].u_height;
    });
    const colOf = {};
    const colIntervals = [];
    for (const idx of sorted) {
      const d = devices[idx];
      let chosen = -1;
      for (let c = 0; c < colIntervals.length; c++) {
        const busy = colIntervals[c].some((iv) => d.u_start <= iv.u_end && iv.u_start <= d.u_end);
        if (!busy) {
          chosen = c;
          break;
        }
      }
      if (chosen < 0) {
        chosen = colIntervals.length;
        colIntervals.push([]);
      }
      colIntervals[chosen].push(d);
      colOf[idx] = chosen;
    }
    const maxCols = colIntervals.length;
    const colW = 100 / maxCols;
    comp.forEach((idx) => {
      layouts[devices[idx].id] = { leftPct: colOf[idx] * colW, widthPct: colW, isSplit: maxCols > 1 };
    });
  }

  return layouts;
}
