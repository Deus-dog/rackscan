import { useState } from 'react';
import { Plus, Trash2 } from 'lucide-react';
import {
  DEVICE_TYPE_COLORS,
  DEVICE_TYPE_RU,
  getDeviceTypeLabel,
  resolveDeviceType,
} from '../utils/deviceTypes.js';

export default function SlotTable({
  rack,
  hoveredDeviceId,
  onHoverDevice,
  onHoverWindow,
  onRecalculate,
  onResolveSuspect,
  onSwitchToMixView,
}) {
  const [tab, setTab] = useState('windows');
  const [req1u, setReq1u] = useState(rack.mix_check?.requested_1u ?? 2);
  const [req2u, setReq2u] = useState(rack.mix_check?.requested_2u ?? 2);
  const [newStart, setNewStart] = useState(1);
  const [newEnd, setNewEnd] = useState(1);
  const [newType, setNewType] = useState('server');
  const [newNote, setNewNote] = useState('');

  const [maxPowerW, setMaxPowerW] = useState(rack.capacity.max_power_w ?? 7000);
  const [maxWeightKg, setMaxWeightKg] = useState(rack.capacity.max_weight_kg ?? 1000);
  const [powerPerU, setPowerPerU] = useState(rack.capacity.power_per_u_default_w ?? 120);
  const [weightPerU, setWeightPerU] = useState(rack.capacity.weight_per_u_default_kg ?? 6.5);

  const handleDelete = (devId) => {
    onRecalculate({ devices: rack.devices.filter((d) => d.id !== devId) });
  };

  const handleUpdateNote = (devId, note) => {
    onRecalculate({
      devices: rack.devices.map((d) => (d.id === devId ? { ...d, note } : d)),
    });
  };

  const handleToggleBlank = (devId) => {
    onRecalculate({
      devices: rack.devices.map((d) =>
        d.id === devId
          ? {
              ...d,
              is_blank: !d.is_blank,
              note: !d.is_blank && !d.note ? 'Заглушка' : d.is_blank && d.note === 'Заглушка' ? '' : d.note,
            }
          : d
      ),
    });
  };

  const handleResizeDeviceU = (dev, delta) => {
    const nU = rack.summary.rack_height_u;
    const nextH = Math.max(1, Math.min(8, dev.u_height + delta));
    if (nextH === dev.u_height) return;
    const uS = dev.u_start;
    const uE = Math.min(nU, uS + nextH - 1);
    const [tl, tr, br, bl] = rack.corners;
    const lerp = (a, b, t) => ({ x: a.x + (b.x - a.x) * t, y: a.y + (b.y - a.y) * t });
    const tTop = (nU - uE) / nU;
    const tBot = (nU - uS + 1) / nU;
    const pTopL = lerp(tl, bl, tTop);
    const pTopR = lerp(tr, br, tTop);
    const pBotL = lerp(tl, bl, tBot);
    const pBotR = lerp(tr, br, tBot);
    const y1 = 0.5 * (pTopL.y + pTopR.y);
    const y2 = 0.5 * (pBotL.y + pBotR.y);
    onRecalculate({
      devices: rack.devices.map((d) =>
        d.id === dev.id
          ? {
              ...d,
              manual: true,
              manual_u_start: uS,
              manual_u_end: uE,
              bbox_px: { x1: d.bbox_px.x1, y1, x2: d.bbox_px.x2, y2 },
            }
          : d
      ),
    });
  };

  const handleAddManual = () => {
    const nU = rack.summary.rack_height_u;
    const rawS = Math.max(1, Math.min(nU, Number(newStart) || 1));
    const rawE = Math.max(1, Math.min(nU, Number(newEnd) || rawS));
    const uS = Math.min(rawS, rawE);
    const uE = Math.max(rawS, rawE);
    const [tl, tr, br, bl] = rack.corners;
    const lerp = (a, b, t) => ({ x: a.x + (b.x - a.x) * t, y: a.y + (b.y - a.y) * t });
    const tTop = (nU - uE) / nU;
    const tBot = (nU - uS + 1) / nU;
    const pTopL = lerp(tl, bl, tTop);
    const pTopR = lerp(tr, br, tTop);
    const pBotL = lerp(tl, bl, tBot);
    const pBotR = lerp(tr, br, tBot);
    const x1 = 0.5 * (pTopL.x + pBotL.x);
    const x2 = 0.5 * (pTopR.x + pBotR.x);
    const y1 = 0.5 * (pTopL.y + pTopR.y);
    const y2 = 0.5 * (pBotL.y + pBotR.y);
    const existingIds = new Set(rack.devices.map((d) => d.id));
    let nextNum = 1;
    while (existingIds.has(`M${nextNum}`)) nextNum += 1;
    const added = {
      id: `M${nextNum}`,
      label: newType,
      device_type: newType,
      confidence: 1.0,
      bbox_px: { x1, y1, x2, y2 },
      is_blank: newType === 'closed_unit',
      manual: true,
      manual_u_start: uS,
      manual_u_end: uE,
      note: newNote,
      power_w: null,
      weight_kg: null,
    };
    setNewNote('');
    onRecalculate({ devices: [...rack.devices, added] });
  };

  const handleCheckMix = () => {
    onRecalculate({
      req1u: Math.max(0, Number(req1u) || 0),
      req2u: Math.max(0, Number(req2u) || 0),
    });
    onSwitchToMixView?.();
  };

  const handleApplyCapacity = () => {
    onRecalculate({
      maxPowerW: Number(maxPowerW) > 0 ? Number(maxPowerW) : null,
      maxWeightKg: Number(maxWeightKg) > 0 ? Number(maxWeightKg) : null,
      powerPerU: Math.max(0, Number(powerPerU) || 0),
      weightPerU: Math.max(0, Number(weightPerU) || 0),
    });
  };

  const powPct = rack.capacity.power_utilization_pct || 0;
  const wgtPct = rack.capacity.weight_utilization_pct || 0;

  return (
    <div className="panel" style={{ overflow: 'hidden' }}>
      <div className="tabs">
        <button className={`tab-btn ${tab === 'windows' ? 'active' : ''}`} onClick={() => setTab('windows')}>
          Окна ({rack.free_windows.length})
        </button>
        <button className={`tab-btn ${tab === 'devices' ? 'active' : ''}`} onClick={() => setTab('devices')}>
          Устройства ({rack.devices.length})
        </button>
        <button className={`tab-btn ${tab === 'capacity' ? 'active' : ''}`} onClick={() => setTab('capacity')}>
          Лимиты
        </button>
      </div>

      {tab === 'windows' && (
        <>
          <div className="mix-bar">
            <label className="mini-field">
              <span>2U</span>
              <input type="number" min={0} max={60} value={req2u} onChange={(e) => setReq2u(e.target.value)} />
            </label>
            <label className="mini-field">
              <span>1U</span>
              <input type="number" min={0} max={60} value={req1u} onChange={(e) => setReq1u(e.target.value)} />
            </label>
            <button className="btn btn-xs btn-accent" onClick={handleCheckMix}>
              Показать
            </button>
            {rack.mix_check && (
              <span className={`mix-pill ${rack.mix_check.fits ? 'ok' : 'fail'}`}>
                {rack.mix_check.fits
                  ? `ОК · остаток ${rack.mix_check.leftover_free_u}U`
                  : 'Не помещается'}
              </span>
            )}
          </div>

          {onResolveSuspect && rack.slots.some((s) => s.status === 'suspect') && (
            <div className="suspect-bar">
              <span className="suspect-bar-label">Проверить:</span>
              {rack.slots
                .filter((s) => s.status === 'suspect')
                .map((s) => (
                  <span key={s.u} className="suspect-chip">
                    <span className="mono">U{s.u}?</span>
                    <button
                      type="button"
                      className="chip-act free"
                      onClick={() => onResolveSuspect(rack.rack_id, s.u, 'free')}
                      title="Отметить слот свободным"
                    >
                      Своб.
                    </button>
                    <button
                      type="button"
                      className="chip-act occ"
                      onClick={() => onResolveSuspect(rack.rack_id, s.u, 'occupied')}
                      title="Отметить слот занятым (1U)"
                    >
                      Зан.
                    </button>
                  </span>
                ))}
            </div>
          )}

          <div className="table-scroll">
            <table className="tbl">
              <thead>
                <tr>
                  <th>Интервал</th>
                  <th>Размер</th>
                  <th>1U</th>
                  <th>2U</th>
                  <th>3U</th>
                  <th>4U</th>
                </tr>
              </thead>
              <tbody>
                {rack.free_windows.length === 0 ? (
                  <tr>
                    <td colSpan={6} style={{ color: 'var(--ink-3)', padding: 18 }}>
                      Нет свободных окон
                    </td>
                  </tr>
                ) : (
                  rack.free_windows.map((w, i) => (
                    <tr
                      key={i}
                      style={{ cursor: 'pointer' }}
                      onMouseEnter={() => onHoverWindow?.(w)}
                      onMouseLeave={() => onHoverWindow?.(null)}
                    >
                      <td className="mono">{w.u_start === w.u_end ? `U${w.u_start}` : `U${w.u_start}–${w.u_end}`}</td>
                      <td>
                        <span className="u-tag blue">{w.length_u}U</span>
                      </td>
                      <td className="mono">{w.fit_1u}</td>
                      <td className="mono">{w.fit_2u}</td>
                      <td className="mono">{w.fit_3u}</td>
                      <td className="mono">{w.fit_4u}</td>
                    </tr>
                  ))
                )}
              </tbody>
              <tfoot>
                <tr>
                  <td>Итого</td>
                  <td className="mono">{rack.summary.free_u}U</td>
                  <td className="mono" style={{ color: 'var(--blue-deep)' }}>{rack.packing.max_1u}</td>
                  <td className="mono" style={{ color: 'var(--blue-deep)' }}>{rack.packing.max_2u}</td>
                  <td className="mono">{rack.packing.max_3u}</td>
                  <td className="mono">{rack.packing.max_4u}</td>
                </tr>
              </tfoot>
            </table>
          </div>
        </>
      )}

      {tab === 'devices' && (
        <>
          <div className="table-scroll">
            <table className="tbl">
              <thead>
                <tr>
                  <th>ID</th>
                  <th>Тип</th>
                  <th>Слоты</th>
                  <th>U</th>
                  <th>мм</th>
                  <th>Вт / кг</th>
                  <th>Conf</th>
                  <th>Заметка</th>
                  <th></th>
                </tr>
              </thead>
              <tbody>
                {rack.devices.map((d) => (
                  <tr
                    key={d.id}
                    className={`${hoveredDeviceId === d.id ? 'hovered-row' : ''} ${
                      d.uncertain ? 'uncertain-row' : ''
                    }`}
                    onMouseEnter={() => onHoverDevice?.(d.id)}
                    onMouseLeave={() => onHoverDevice?.(null)}
                  >
                    <td className="mono" style={{ fontWeight: 600 }}>{d.id}</td>
                    <td>
                      {(() => {
                        const dt = resolveDeviceType(d);
                        const pal = DEVICE_TYPE_COLORS[dt] || DEVICE_TYPE_COLORS.device;
                        return (
                          <span
                            className="type-badge"
                            style={{ background: pal.bg, color: pal.fg, borderColor: pal.border }}
                            title={d.label}
                          >
                            {getDeviceTypeLabel(d)}
                          </span>
                        );
                      })()}
                    </td>
                    <td className="mono">{d.u_start === d.u_end ? `U${d.u_start}` : `U${d.u_start}–${d.u_end}`}</td>
                    <td>
                      <div className="u-stepper">
                        <button
                          type="button"
                          className="step-btn"
                          onClick={() => handleResizeDeviceU(d, -1)}
                          disabled={d.u_height <= 1}
                          title="Уменьшить высоту на 1U"
                        >
                          −
                        </button>
                        <span className={`u-tag ${d.uncertain ? 'warn' : ''}`}>{d.u_height}U</span>
                        <button
                          type="button"
                          className="step-btn"
                          onClick={() => handleResizeDeviceU(d, +1)}
                          disabled={d.u_height >= 8 || d.u_end >= rack.summary.rack_height_u}
                          title="Увеличить высоту на 1U"
                        >
                          +
                        </button>
                      </div>
                    </td>
                    <td className="mono" title={`Измерено по bbox: ${d.height_mm} мм (dU=${d.u_raw})`}>
                      {d.nominal_height_mm ?? d.height_mm}
                      <span style={{ fontSize: 10, color: 'var(--ink-3)', marginLeft: 3 }}>
                        ({d.height_mm})
                      </span>
                    </td>
                    <td className="mono" style={{ color: 'var(--ink-2)', fontSize: 11, whiteSpace: 'nowrap' }}>
                      {d.estimated_power_w != null ? `${Math.round(d.estimated_power_w)} Вт` : '—'}
                      {d.estimated_weight_kg != null ? ` · ${d.estimated_weight_kg} кг` : ''}
                    </td>
                    <td className="mono">{d.manual ? '—' : `${Math.round(d.confidence * 100)}%`}</td>
                    <td>
                      <input
                        key={`${rack.rack_id}-${d.id}-${d.note}`}
                        className="inline-in"
                        defaultValue={d.note}
                        placeholder={d.is_blank ? 'Заглушка' : '—'}
                        onBlur={(e) => {
                          if (e.target.value !== d.note) handleUpdateNote(d.id, e.target.value);
                        }}
                        onKeyDown={(e) => {
                          if (e.key === 'Enter') e.currentTarget.blur();
                        }}
                      />
                    </td>
                    <td>
                      <div style={{ display: 'flex', alignItems: 'center', gap: 3 }}>
                        <button
                          type="button"
                          className={`btn btn-xs blank-btn ${d.is_blank ? 'active' : 'btn-ghost'}`}
                          onClick={() => handleToggleBlank(d.id)}
                          title={d.is_blank ? 'Убрать пометку «заглушка»' : 'Пометить как съёмную заглушку'}
                        >
                          Загл.
                        </button>
                        <button
                          className="btn btn-xs btn-ghost btn-danger"
                          onClick={() => handleDelete(d.id)}
                          title="Удалить"
                        >
                          <Trash2 size={12} />
                        </button>
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          <div className="add-bar">
            <label className="mini-field">
              <span>От</span>
              <input
                type="number"
                min={1}
                max={rack.summary.rack_height_u}
                value={newStart}
                onChange={(e) => setNewStart(e.target.value)}
              />
            </label>
            <label className="mini-field">
              <span>До</span>
              <input
                type="number"
                min={1}
                max={rack.summary.rack_height_u}
                value={newEnd}
                onChange={(e) => setNewEnd(e.target.value)}
              />
            </label>
            <select
              className="inline-select"
              style={{ height: 30, fontSize: 11.5, padding: '0 6px' }}
              value={newType}
              onChange={(e) => setNewType(e.target.value)}
              title="Тип добавляемого устройства"
            >
              {Object.entries(DEVICE_TYPE_RU).map(([k, ru]) => (
                <option key={k} value={k}>
                  {ru}
                </option>
              ))}
            </select>
            <input
              className="inline-in"
              style={{ flex: 1, minWidth: 90, borderColor: 'var(--line-strong)', background: '#fff' }}
              value={newNote}
              onChange={(e) => setNewNote(e.target.value)}
              placeholder="Название"
            />
            <button className="btn btn-xs btn-dark" onClick={handleAddManual}>
              <Plus size={12} /> Добавить
            </button>
          </div>
        </>
      )}

      {tab === 'capacity' && (
        <div className="cap-body">
          <div className="cap-grid">
            <div className="cap-field">
              <label>Лимит, Вт</label>
              <input type="number" min={0} value={maxPowerW} onChange={(e) => setMaxPowerW(e.target.value)} />
            </div>
            <div className="cap-field">
              <label>Вт на 1U</label>
              <input type="number" min={0} value={powerPerU} onChange={(e) => setPowerPerU(e.target.value)} />
            </div>
            <div className="cap-field">
              <label>Лимит, кг</label>
              <input type="number" min={0} value={maxWeightKg} onChange={(e) => setMaxWeightKg(e.target.value)} />
            </div>
            <div className="cap-field">
              <label>кг на 1U</label>
              <input type="number" min={0} step="0.5" value={weightPerU} onChange={(e) => setWeightPerU(e.target.value)} />
            </div>
          </div>

          <div>
            <button className="btn btn-xs btn-dark" onClick={handleApplyCapacity}>
              Применить
            </button>
          </div>

          <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
            <div>
              <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: 12, marginBottom: 5 }}>
                <span>Питание</span>
                <span className="mono">
                  {rack.capacity.estimated_power_w}
                  {rack.capacity.max_power_w ? ` / ${rack.capacity.max_power_w}` : ''} Вт · {rack.capacity.estimated_heat_btu_hr} BTU/ч
                </span>
              </div>
              <div className="bar-track">
                <div
                  className={`bar-fill ${powPct > 90 ? 'danger' : powPct > 75 ? 'warn' : ''}`}
                  style={{ width: `${Math.min(100, powPct)}%` }}
                />
              </div>
            </div>

            <div>
              <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: 12, marginBottom: 5 }}>
                <span>Масса</span>
                <span className="mono">
                  {rack.capacity.estimated_weight_kg}
                  {rack.capacity.max_weight_kg ? ` / ${rack.capacity.max_weight_kg}` : ''} кг
                </span>
              </div>
              <div className="bar-track">
                <div
                  className={`bar-fill ${wgtPct > 90 ? 'danger' : wgtPct > 75 ? 'warn' : ''}`}
                  style={{ width: `${Math.min(100, wgtPct)}%` }}
                />
              </div>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
