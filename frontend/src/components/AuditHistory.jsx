import { useEffect, useMemo, useState } from 'react';
import { Camera, ChevronDown, ChevronUp, GitCompare, Trash2 } from 'lucide-react';
import { getDeviceTypeLabel } from '../utils/deviceTypes.js';

function formatDelta(val, suffix = '') {
  const r = Math.round(val * 10) / 10;
  if (r === 0) return `0${suffix}`;
  return `${r > 0 ? '+' : ''}${r}${suffix}`;
}

function multisetDiff(prevList, curList) {
  const keyOf = (d) =>
    `${d.u_start}-${d.u_end}:${d.device_type || d.label}:${d.is_blank ? 1 : 0}`;
  const prevCounts = new Map();
  prevList.forEach((d) => {
    const k = keyOf(d);
    prevCounts.set(k, (prevCounts.get(k) || 0) + 1);
  });
  const newDevs = [];
  const curCounts = new Map();
  curList.forEach((d) => {
    const k = keyOf(d);
    curCounts.set(k, (curCounts.get(k) || 0) + 1);
    const rem = prevCounts.get(k) || 0;
    if (rem > 0) prevCounts.set(k, rem - 1);
    else newDevs.push(d);
  });
  const goneDevs = [];
  prevList.forEach((d) => {
    const k = keyOf(d);
    const rem = curCounts.get(k) || 0;
    if (rem > 0) curCounts.set(k, rem - 1);
    else goneDevs.push(d);
  });
  return { newDevs, goneDevs };
}

export default function AuditHistory({ rack, snapshots, onSaveSnapshot, onDeleteSnapshot }) {
  const [open, setOpen] = useState(false);
  const [snapName, setSnapName] = useState('');
  const [compareId, setCompareId] = useState('');

  // При переключении на другую стойку сбрасываем выбранный вручную снимок
  useEffect(() => {
    setCompareId('');
  }, [rack.rack_id]);

  const activeSnap = useMemo(() => {
    if (!snapshots.length) return null;
    if (compareId) return snapshots.find((s) => s.id === compareId) || null;
    // По умолчанию предлагаем последний снимок того же файла или вообще последний
    const sameFile = snapshots.find((s) => s.filename === rack.filename);
    return sameFile || snapshots[0] || null;
  }, [snapshots, compareId, rack.filename]);

  const diff = useMemo(() => {
    if (!activeSnap) return null;
    const prevSlots = {};
    (activeSnap.slots || []).forEach((s) => {
      prevSlots[s.u] = s;
    });
    const curSlots = {};
    (rack.slots || []).forEach((s) => {
      curSlots[s.u] = s;
    });
    const maxU = Math.max(activeSnap.summary.rack_height_u, rack.summary.rack_height_u);
    const added = [];
    const removed = [];
    const changed = [];
    for (let u = maxU; u >= 1; u--) {
      const p = prevSlots[u]?.status || 'absent';
      const c = curSlots[u]?.status || 'absent';
      if (p === c) continue;
      if ((p === 'free' || p === 'absent') && (c === 'occupied' || c === 'conflict')) {
        added.push(u);
      } else if ((p === 'occupied' || p === 'conflict') && (c === 'free' || c === 'absent')) {
        removed.push(u);
      } else {
        changed.push({ u, from: p, to: c });
      }
    }
    const { newDevs, goneDevs } = multisetDiff(activeSnap.devices || [], rack.devices || []);

    return {
      occDelta: rack.summary.occupied_u - activeSnap.summary.occupied_u,
      freeDelta: rack.summary.free_u - activeSnap.summary.free_u,
      max1uDelta: rack.packing.max_1u - activeSnap.packing.max_1u,
      max2uDelta: rack.packing.max_2u - activeSnap.packing.max_2u,
      pwrDelta: rack.capacity.estimated_power_w - activeSnap.capacity.estimated_power_w,
      wgtDelta: rack.capacity.estimated_weight_kg - activeSnap.capacity.estimated_weight_kg,
      added,
      removed,
      changed,
      newDevs,
      goneDevs,
    };
  }, [activeSnap, rack]);

  const handleSave = () => {
    const label =
      snapName.trim() || `${rack.filename.replace(/\.[^.]+$/, '').slice(0, 18)} · ${rack.summary.rack_height_u}U`;
    onSaveSnapshot(rack, label);
    setSnapName('');
    setOpen(true);
  };

  return (
    <section className="panel audit-history">
      <div className="panel-head" style={{ cursor: 'pointer' }} onClick={() => setOpen((v) => !v)}>
        <span className="panel-title" style={{ display: 'inline-flex', alignItems: 'center', gap: 7 }}>
          <GitCompare size={14} />
          История «До / После»
          <span className="badge-count">{snapshots.length}</span>
        </span>
        <div style={{ display: 'flex', alignItems: 'center', gap: 6 }} onClick={(e) => e.stopPropagation()}>
          <input
            className="inline-in"
            style={{ width: 170, background: '#fff', borderColor: 'var(--line-strong)' }}
            value={snapName}
            onChange={(e) => setSnapName(e.target.value)}
            placeholder="Название снимка..."
            onKeyDown={(e) => {
              if (e.key === 'Enter') handleSave();
            }}
          />
          <button type="button" className="btn btn-xs btn-dark" onClick={handleSave}>
            <Camera size={12} /> Сохранить снимок
          </button>
          <button
            type="button"
            className="btn btn-xs btn-ghost"
            onClick={() => setOpen((v) => !v)}
            aria-label="Свернуть или развернуть историю"
          >
            {open ? <ChevronUp size={14} /> : <ChevronDown size={14} />}
          </button>
        </div>
      </div>

      {open && (
        <div className="audit-body">
          {snapshots.length === 0 ? (
            <div className="audit-empty">
              Сохраните текущий снимок стойки «До», затем загрузите более новое фото или измените состав
              оборудования — здесь появится точный diff по слотам, питанию и массе.
            </div>
          ) : (
            <>
              <div className="audit-controls">
                <label className="mini-field">
                  <span>Сравнить с:</span>
                  <select
                    className="inline-select"
                    value={activeSnap?.id || ''}
                    onChange={(e) => setCompareId(e.target.value)}
                  >
                    {snapshots.map((s) => (
                      <option key={s.id} value={s.id}>
                        {s.label} ({new Date(s.createdAt).toLocaleString('ru-RU', { dateStyle: 'short', timeStyle: 'short' })})
                      </option>
                    ))}
                  </select>
                </label>
                {activeSnap && (
                  <button
                    type="button"
                    className="btn btn-xs btn-ghost btn-danger"
                    onClick={() => {
                      onDeleteSnapshot(activeSnap.id);
                      if (compareId === activeSnap.id) setCompareId('');
                    }}
                  >
                    <Trash2 size={12} /> Удалить снимок
                  </button>
                )}
              </div>

              {diff && activeSnap && (
                <>
                  <div className="diff-pills">
                    <span className={`diff-pill ${diff.occDelta > 0 ? 'up' : diff.occDelta < 0 ? 'down' : ''}`}>
                      Занято: <strong className="mono">{formatDelta(diff.occDelta, 'U')}</strong>
                    </span>
                    <span className={`diff-pill ${diff.freeDelta > 0 ? 'ok' : diff.freeDelta < 0 ? 'warn' : ''}`}>
                      Свободно: <strong className="mono">{formatDelta(diff.freeDelta, 'U')}</strong>
                    </span>
                    <span className="diff-pill">
                      Макс 1U: <strong className="mono">{formatDelta(diff.max1uDelta)}</strong>
                    </span>
                    <span className="diff-pill">
                      Макс 2U: <strong className="mono">{formatDelta(diff.max2uDelta)}</strong>
                    </span>
                    <span className="diff-pill">
                      Питание: <strong className="mono">{formatDelta(diff.pwrDelta, ' Вт')}</strong>
                    </span>
                    <span className="diff-pill">
                      Масса: <strong className="mono">{formatDelta(diff.wgtDelta, ' кг')}</strong>
                    </span>
                  </div>

                  {diff.added.length === 0 && diff.removed.length === 0 && diff.newDevs.length === 0 && diff.goneDevs.length === 0 ? (
                    <div className="audit-empty" style={{ padding: '10px 12px' }}>
                      Изменений относительно снимка «{activeSnap.label}» не обнаружено.
                    </div>
                  ) : (
                    <div className="diff-lists">
                      {diff.newDevs.length > 0 && (
                        <div className="diff-group add">
                          <div className="diff-group-title">+ Добавлено / изменилось ({diff.newDevs.length})</div>
                          <div className="diff-chips">
                            {diff.newDevs.map((d) => (
                              <span key={`${d.id}-${d.u_start}`} className="diff-item add">
                                <strong className="mono">
                                  {d.u_start === d.u_end ? `U${d.u_start}` : `U${d.u_start}–${d.u_end}`}
                                </strong>{' '}
                                {getDeviceTypeLabel(d)} ({d.u_height}U)
                              </span>
                            ))}
                          </div>
                        </div>
                      )}
                      {diff.goneDevs.length > 0 && (
                        <div className="diff-group rem">
                          <div className="diff-group-title">− Снято / перемещено ({diff.goneDevs.length})</div>
                          <div className="diff-chips">
                            {diff.goneDevs.map((d) => (
                              <span key={`${d.id}-${d.u_start}`} className="diff-item rem">
                                <strong className="mono">
                                  {d.u_start === d.u_end ? `U${d.u_start}` : `U${d.u_start}–${d.u_end}`}
                                </strong>{' '}
                                {getDeviceTypeLabel(d)} ({d.u_height}U)
                              </span>
                            ))}
                          </div>
                        </div>
                      )}
                    </div>
                  )}
                </>
              )}
            </>
          )}
        </div>
      )}
    </section>
  );
}
