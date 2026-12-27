import { useMemo, useState } from 'react';
import { ChevronDown, ChevronUp, Layers, Sparkles } from 'lucide-react';

function shortRackName(filename) {
  const base = filename.replace(/\.[^.]+$/, '');
  if (base.length <= 20) return base;
  return `${base.slice(0, 8)}…${base.slice(-7)}`;
}

/**
 * Распределяет желаемую закупку модулей (4U, 3U, 2U, 1U) сразу по всем загруженным стойкам.
 * Стратегия: от крупных к мелким (Best-Fit по минимальному остатку окна),
 * с учётом лимитов питания/массы каждой стойки, если они заданы.
 */
function planFleetPlacement(racks, demand, wattsPerU, kgPerU) {
  const modules = [];
  for (const size of [4, 3, 2, 1]) {
    const qty = Math.max(0, Math.min(60, Number(demand[size]) || 0));
    for (let i = 0; i < qty; i++) modules.push(size);
  }
  if (!modules.length) return { placed: [], missing: {}, byRack: [] };

  // Копируем окна и остатки лимитов для каждой стойки
  const state = racks.map((r) => ({
    rack: r,
    intervals: r.free_windows.map((w) => [w.u_start, w.u_end]),
    remPower:
      r.capacity.max_power_w != null
        ? Math.max(0, r.capacity.max_power_w - r.capacity.estimated_power_w)
        : Infinity,
    remWeight:
      r.capacity.max_weight_kg != null
        ? Math.max(0, r.capacity.max_weight_kg - r.capacity.estimated_weight_kg)
        : Infinity,
    items: [],
  }));

  const placed = [];
  const missing = {};
  const wU = Math.max(0, Number(wattsPerU) || 0);
  const kU = Math.max(0, Number(kgPerU) || 0);

  for (const size of modules) {
    const reqW = size * wU;
    const reqK = size * kU;
    let best = null;

    for (let ri = 0; ri < state.length; ri++) {
      const st = state[ri];
      if (st.remPower < reqW || st.remWeight < reqK) continue;
      for (let wi = 0; wi < st.intervals.length; wi++) {
        const [a, b] = st.intervals[wi];
        const len = b - a + 1;
        if (len < size) continue;
        // Приоритет: точное совпадение длины -> минимальный остаток -> меньшая чётность -> более нижний слот
        const leftover = len - size;
        const score = [leftover === 0 ? 0 : 1, leftover % 2, leftover, a];
        if (
          !best ||
          score[0] < best.score[0] ||
          (score[0] === best.score[0] && score[1] < best.score[1]) ||
          (score[0] === best.score[0] && score[1] === best.score[1] && score[2] < best.score[2]) ||
          (score[0] === best.score[0] &&
            score[1] === best.score[1] &&
            score[2] === best.score[2] &&
            score[3] < best.score[3])
        ) {
          best = { ri, wi, uStart: a, uEnd: a + size - 1, score };
        }
      }
    }

    if (best) {
      const st = state[best.ri];
      st.intervals[best.wi][0] += size;
      st.remPower -= reqW;
      st.remWeight -= reqK;
      const item = { rackId: st.rack.rack_id, filename: st.rack.filename, size, uStart: best.uStart, uEnd: best.uEnd };
      st.items.push(item);
      placed.push(item);
    } else {
      missing[size] = (missing[size] || 0) + 1;
    }
  }

  const byRack = state
    .filter((s) => s.items.length > 0)
    .map((s) => ({
      rackId: s.rack.rack_id,
      filename: s.rack.filename,
      rackHeightU: s.rack.summary.rack_height_u,
      items: s.items.sort((a, b) => a.uStart - b.uStart),
    }));

  return { placed, missing, byRack };
}

export default function FleetPlanner({ racks, onFocusRack }) {
  const [open, setOpen] = useState(false);
  const [demand, setDemand] = useState({ 1: 2, 2: 2, 3: 0, 4: 0 });
  const [wattsPerU, setWattsPerU] = useState(120);
  const [kgPerU, setKgPerU] = useState(6.5);

  const plan = useMemo(
    () => planFleetPlacement(racks, demand, wattsPerU, kgPerU),
    [racks, demand, wattsPerU, kgPerU]
  );

  const requestedTotal = Object.values(demand).reduce((s, v) => s + (Number(v) || 0), 0);
  const missingEntries = Object.entries(plan.missing);
  const allFit = requestedTotal > 0 && missingEntries.length === 0;

  const setQty = (size, raw) => {
    const val = Math.max(0, Math.min(60, Number(raw) || 0));
    setDemand((d) => ({ ...d, [size]: val }));
  };

  return (
    <section className="panel fleet-planner no-print">
      <button
        type="button"
        className="fleet-head"
        onClick={() => setOpen((v) => !v)}
      >
        <span className="fleet-title">
          <Sparkles size={14} className="fleet-ico" />
          <strong>Планировщик размещения</strong>
          <span className="fleet-sub">
            {racks.length === 1
              ? 'подбор мест по стойке'
              : `подбор закупки сразу по всем стойкам (${racks.length})`}
          </span>
        </span>
        <span className="fleet-toggle">
          {open ? <ChevronUp size={15} /> : <ChevronDown size={15} />}
        </span>
      </button>

      {open && (
        <div className="fleet-body">
          <div className="fleet-controls">
            {[4, 3, 2, 1].map((sz) => (
              <label key={sz} className="mini-field">
                <span className="u-tag blue">{sz}U</span>
                <input
                  type="number"
                  min={0}
                  max={60}
                  value={demand[sz]}
                  onChange={(e) => setQty(sz, e.target.value)}
                />
              </label>
            ))}
            <span className="fleet-sep" />
            <label className="mini-field" title="Ориентир мощности на 1U для проверки лимита стойки">
              <span>Вт/U</span>
              <input
                type="number"
                min={0}
                value={wattsPerU}
                onChange={(e) => setWattsPerU(e.target.value)}
              />
            </label>
            <label className="mini-field" title="Ориентир веса на 1U для проверки лимита стойки">
              <span>кг/U</span>
              <input
                type="number"
                min={0}
                step="0.5"
                value={kgPerU}
                onChange={(e) => setKgPerU(e.target.value)}
              />
            </label>

            {requestedTotal > 0 && (
              <span className={`mix-pill ${allFit ? 'ok' : 'fail'}`}>
                {allFit
                  ? `Поместится всё (${plan.placed.length} шт.)`
                  : `Не влезает: ${missingEntries.map(([sz, q]) => `${q}×${sz}U`).join(', ')}`}
              </span>
            )}
          </div>

          {plan.byRack.length > 0 && (
            <div className="fleet-results">
              {plan.byRack.map((row) => (
                <div key={row.rackId} className="fleet-row">
                  <button
                    type="button"
                    className="btn btn-xs"
                    onClick={() => onFocusRack(row.rackId)}
                    title="Приблизить эту стойку"
                  >
                    <Layers size={12} />
                    {shortRackName(row.filename)} · {row.rackHeightU}U
                  </button>
                  <div className="fleet-chips">
                    {row.items.map((it, idx) => (
                      <span key={idx} className="fleet-chip mono">
                        {it.size === 1 ? `U${it.uStart}` : `U${it.uStart}–${it.uEnd}`} · {it.size}U
                      </span>
                    ))}
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>
      )}
    </section>
  );
}
