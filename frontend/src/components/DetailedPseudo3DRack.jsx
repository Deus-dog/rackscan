import { useMemo, useState } from 'react';
import {
  DEVICE_TYPE_SHORT,
  computeDeviceLayouts,
  getDeviceTypeLabel,
  resolveDeviceType,
} from '../utils/deviceTypes.js';

/**
 * Улучшенная архитектурная псевдо-3D модель 19" стойки (CSS 3D preserve-3d).
 * - Матово-белый корпус с вентиляционными решётками, ножками и двойной тенью.
 * - Углублённая тёмно-графитовая монтажная полость с перфорированными рельсами EIA-310.
 * - Объёмные лицевые панели устройств с крепёжными «ушами», винтами, вентиляцией/отсеками
 *   и лёгким выдвижением при наведении.
 * - Объёмные матово-голубые свободные окна 1U / 2U с мягким свечением.
 */
export default function DetailedPseudo3DRack({
  rack,
  selected,
  focused,
  dimmed,
  viewMode,
  hoveredDeviceId,
  hoveredWindow,
  onSelectRack,
  onHoverDevice,
  onTooltip,
  onResolveSuspect,
}) {
  const [openSuspectU, setOpenSuspectU] = useState(null);
  const nU = rack.summary.rack_height_u;
  const baseUnitPx = nU >= 40 ? 9 : nU >= 30 ? 10 : nU >= 20 ? 12 : nU >= 14 ? 14 : 17;
  const unitPx = focused
    ? Math.max(12, Math.min(28, Math.floor(420 / Math.max(nU, 1))))
    : baseUnitPx;

  const topTrim = focused ? 26 : 22;
  const botTrim = focused ? 16 : 13;
  const sideTrim = focused ? 13 : 10;
  const railW = focused ? 11 : 8;
  const bayHeight = nU * unitPx;
  const rackWidth = focused ? 256 : 162;
  const rackHeight = bayHeight + topTrim + botTrim;
  const rackDepth = focused ? 114 : 84;
  const cavityDepth = focused ? 18 : 13;

  const freeBlocks = useMemo(() => {
    const blocks = [];
    if (viewMode === '1u') {
      rack.packing.suggested_1u_slots.forEach((u, idx) => {
        blocks.push({
          key: `f1-${u}`,
          kind: 'free-1u',
          uStart: u,
          uEnd: u,
          label: unitPx >= 11 ? (focused ? `U${u} · 1U` : '1U') : '',
          text: `U${u} · Свободно 1U`,
          delay: (idx % 6) * 0.18,
        });
      });
    } else if (viewMode === '2u') {
      const covered = new Set();
      rack.packing.suggested_2u_blocks.forEach((b, idx) => {
        for (let u = b.u_start; u <= b.u_end; u++) covered.add(u);
        blocks.push({
          key: `f2-${b.u_start}`,
          kind: 'free-2u',
          uStart: b.u_start,
          uEnd: b.u_end,
          label: focused ? `U${b.u_start}–${b.u_end} · 2U` : '2U',
          text: `U${b.u_start}–U${b.u_end} · Свободно под 2U`,
          delay: (idx % 5) * 0.22,
        });
      });
      rack.slots
        .filter((s) => s.status === 'free' && !covered.has(s.u))
        .forEach((s) => {
          blocks.push({
            key: `fm-${s.u}`,
            kind: 'free-muted',
            uStart: s.u,
            uEnd: s.u,
            label: focused && unitPx >= 14 ? `U${s.u}` : '',
            text: `U${s.u} · Одиночный 1U (под 2U не подойдёт)`,
            delay: 0,
          });
        });
    } else if (viewMode === 'mix' && rack.mix_check?.placements?.length) {
      const covered = new Set();
      rack.mix_check.placements.forEach((p, idx) => {
        for (let u = p.u_start; u <= p.u_end; u++) covered.add(u);
        blocks.push({
          key: `mx-${p.u_start}-${p.size_u}`,
          kind: p.size_u >= 2 ? 'free-2u' : 'free-1u',
          uStart: p.u_start,
          uEnd: p.u_end,
          label: focused
            ? p.u_start === p.u_end
              ? `U${p.u_start} · 1U`
              : `U${p.u_start}–${p.u_end} · ${p.size_u}U`
            : `${p.size_u}U`,
          text:
            p.u_start === p.u_end
              ? `U${p.u_start} · Подобрано: 1U`
              : `U${p.u_start}–U${p.u_end} · Подобрано: ${p.size_u}U`,
          delay: (idx % 5) * 0.2,
        });
      });
      rack.slots
        .filter((s) => s.status === 'free' && !covered.has(s.u))
        .forEach((s) => {
          blocks.push({
            key: `ml-${s.u}`,
            kind: 'free-muted',
            uStart: s.u,
            uEnd: s.u,
            label: '',
            text: `U${s.u} · Резерв`,
            delay: 0,
          });
        });
    } else {
      rack.packing.mixed_optimal_2u.forEach((b, idx) => {
        blocks.push({
          key: `o2-${b.u_start}`,
          kind: 'free-2u',
          uStart: b.u_start,
          uEnd: b.u_end,
          label: focused ? `U${b.u_start}–${b.u_end} · 2U` : '2U',
          text: `U${b.u_start}–U${b.u_end} · Свободно (2U или 2×1U)`,
          delay: (idx % 5) * 0.22,
        });
      });
      rack.packing.mixed_optimal_1u.forEach((u, idx) => {
        blocks.push({
          key: `o1-${u}`,
          kind: 'free-1u',
          uStart: u,
          uEnd: u,
          label: unitPx >= 11 ? (focused ? `U${u} · 1U` : '1U') : '',
          text: `U${u} · Свободно (1U)`,
          delay: ((idx + 2) % 5) * 0.22,
        });
      });
    }
    return blocks;
  }, [rack, viewMode, unitPx, focused]);

  const conflictSlots = useMemo(
    () => rack.slots.filter((s) => s.status === 'conflict'),
    [rack.slots]
  );

  const suspectSlots = useMemo(
    () => rack.slots.filter((s) => s.status === 'suspect'),
    [rack.slots]
  );

  const occupiedDevices = useMemo(
    () =>
      rack.devices.filter(
        (d) => !d.is_blank || rack.slots.some((s) => s.u === d.u_start && s.status !== 'free')
      ),
    [rack.devices, rack.slots]
  );

  const deviceLayouts = useMemo(
    () => computeDeviceLayouts(occupiedDevices, rack.corners),
    [occupiedDevices, rack.corners]
  );

  const rulerStep = nU <= 18 ? 1 : nU <= 30 ? 2 : 3;

  const isInHoveredWindow = (uStart, uEnd) => {
    if (!hoveredWindow || !selected) return false;
    return uStart <= hoveredWindow.u_end && uEnd >= hoveredWindow.u_start;
  };

  const showTip = (e, text) => onTooltip?.({ x: e.clientX, y: e.clientY, text });
  const hideTip = () => onTooltip?.(null);

  return (
    <div
      className={`drack-wrap ${selected ? 'selected' : ''} ${focused ? 'focused' : ''} ${
        dimmed ? 'dimmed' : ''
      }`}
      onClick={(e) => {
        e.stopPropagation();
        if (!dimmed) onSelectRack(rack.rack_id);
      }}
      style={{
        '--drack-d': `${rackDepth}px`,
        '--drack-cav': `${cavityDepth}px`,
        '--drack-top': `${topTrim}px`,
        '--drack-bot': `${botTrim}px`,
        '--drack-side': `${sideTrim}px`,
        '--drack-rail': `${railW}px`,
        '--drack-u': `${unitPx}px`,
      }}
    >
      <div className="drack-box" style={{ width: `${rackWidth}px`, height: `${rackHeight}px` }}>
        {/* Студийные тени + опорные ножки */}
        <div className="drack-ambient-shadow" />
        <div className="drack-contact-shadow" />
        <div className="drack-feet">
          <span className="drack-foot fl" />
          <span className="drack-foot fr" />
          <span className="drack-foot bl" />
          <span className="drack-foot br" />
        </div>

        {/* Внешние грани матово-белого корпуса */}
        <div className="drack-face drack-back" />
        <div className="drack-face drack-bottom" />
        <div className="drack-face drack-left">
          <div className="drack-side-grille" />
          <div className="drack-side-seam" />
        </div>
        <div className="drack-face drack-right">
          <div className="drack-side-grille" />
          <div className="drack-side-seam" />
        </div>
        <div className="drack-face drack-top">
          <div className="drack-top-fans">
            <span className="drack-fan-vent" />
            <span className="drack-fan-vent" />
          </div>
          <div className="drack-top-grommet" />
        </div>

        {/* Углублённая внутренняя полость стойки */}
        <div className="drack-cavity" style={{ height: `${bayHeight}px` }}>
          <div className="drack-cav-back">
            {/* Тонкие направляющие штрихи по U */}
            {Array.from({ length: nU - 1 }).map((_, idx) => (
              <div
                key={idx}
                className="drack-gridline"
                style={{ top: `${(idx + 1) * unitPx}px` }}
              />
            ))}
          </div>
          <div className="drack-cav-wall drack-cav-left" />
          <div className="drack-cav-wall drack-cav-right" />
          <div className="drack-cav-wall drack-cav-top" />
          <div className="drack-cav-wall drack-cav-bottom" />

          {/* Перфорированные рельсы EIA-310 */}
          <div className="drack-rail left" />
          <div className="drack-rail right" />

          {/* Объёмные блоки (устройства, конфликты, подозрительные и свободные окна) */}
          <div className="drack-bay-content">
            {occupiedDevices.map((d) => {
              const bottomPx = (d.u_start - 1) * unitPx + 1;
              const hPx = Math.max(4, d.u_height * unitPx - 2);
              const lay = deviceLayouts[d.id] || { leftPct: 0, widthPct: 100, isSplit: false };
              const showMotif = !d.is_blank && hPx >= 8 && !lay.isSplit;
              const isHovered = hoveredDeviceId === d.id && selected;
              const devType = resolveDeviceType(d);
              const devTypeRu = getDeviceTypeLabel(d);
              const shortType = DEVICE_TYPE_SHORT[devType];
              const isTall = d.u_height >= 3;
              const is2U = d.u_height === 2;
              const labelText =
                focused && hPx >= 15
                  ? lay.isSplit
                    ? lay.widthPct >= 42
                      ? `${d.id} · ${d.u_height}U`
                      : `${d.id}`
                    : `${d.id}${shortType ? ` · ${shortType}` : ''} · ${d.u_height}U${d.is_blank ? ' · загл.' : ''}`
                  : d.u_height >= 2 && hPx >= 16
                    ? `${d.u_height}U`
                    : lay.isSplit && lay.widthPct >= 30 && hPx >= 10
                      ? `${d.u_height}U`
                      : '';
              const pwrTxt = d.estimated_power_w != null ? ` · ${Math.round(d.estimated_power_w)} Вт` : '';
              const wgtTxt = d.estimated_weight_kg != null ? ` · ${d.estimated_weight_kg} кг` : '';
              const text = `${d.id} · ${devTypeRu} · ${d.u_height}U (${d.nominal_height_mm ?? d.height_mm} мм) · ${
                d.u_start === d.u_end ? `U${d.u_start}` : `U${d.u_start}–U${d.u_end}`
              }${pwrTxt}${wgtTxt}${d.is_blank ? ' · заглушка' : ''}${lay.isSplit ? ' · рядом' : ''}`;
              const variant = d.is_blank || devType === 'closed_unit'
                ? 'is-blank'
                : d.uncertain
                  ? 'is-uncertain'
                  : devType === 'ups'
                    ? 'is-ups'
                    : devType === 'storage_unit' || (devType === 'device' && isTall)
                      ? 'is-storage'
                      : devType === 'server' || (devType === 'device' && is2U)
                        ? 'is-server'
                        : 'is-switch';

              return (
                <div
                  key={d.id}
                  className={`drack-dev ${variant} ${lay.isSplit ? 'is-split' : ''} ${
                    isHovered ? 'hovered' : ''
                  }`}
                  style={{
                    bottom: `${bottomPx}px`,
                    height: `${hPx}px`,
                    left: `calc(${lay.leftPct}% + 1px)`,
                    width: `calc(${lay.widthPct}% - 2px)`,
                    right: 'auto',
                  }}
                  onMouseEnter={(e) => {
                    onHoverDevice?.(selected ? d.id : null);
                    showTip(e, text);
                  }}
                  onMouseMove={(e) => showTip(e, text)}
                  onMouseLeave={() => {
                    onHoverDevice?.(null);
                    hideTip();
                  }}
                >
                  {/* 3D толщина модуля при вращении */}
                  <span className="drack-dev-cap top" />
                  <span className="drack-dev-cap bottom" />
                  <span className="drack-dev-cap side-l" />
                  <span className="drack-dev-cap side-r" />

                  <div className="drack-dev-face">
                    <span className="drack-ear left">
                      <i className="drack-screw" />
                    </span>

                    <div className="drack-chassis">
                      {showMotif && (
                        <span className="drack-motif" aria-hidden="true">
                          {devType === 'ups' ? (
                            <span className="drack-ups-lcd" />
                          ) : devType === 'pdu' ? (
                            <span className="drack-pdu-outlets">
                              <i /><i /><i /><i /><i />
                            </span>
                          ) : devType === 'storage_unit' || devType === 'server' || (devType === 'device' && (isTall || is2U)) ? (
                            <span className="drack-bays">
                              <i /><i /><i /><i />
                            </span>
                          ) : (
                            <span className="drack-ports">
                              <i /><i /><i /><i /><i /><i />
                            </span>
                          )}
                        </span>
                      )}

                      {labelText && <span className="drack-tag">{labelText}</span>}

                      {!d.is_blank && hPx >= 7 && (
                        <span className="drack-leds" aria-hidden="true">
                          <i className={`led ${d.uncertain ? 'amber' : 'green'}`} />
                          {hPx >= 11 && <i className="led blue" />}
                        </span>
                      )}
                    </div>

                    <span className="drack-ear right">
                      <i className="drack-screw" />
                    </span>
                  </div>
                </div>
              );
            })}

            {suspectSlots.map((s) => (
              <div
                key={`sp-${s.u}`}
                className={`drack-slot-box suspect ${focused && onResolveSuspect ? 'clickable' : ''} ${
                  openSuspectU === s.u ? 'pop-open' : ''
                }`}
                style={{
                  bottom: `${(s.u - 1) * unitPx + 1}px`,
                  height: `${Math.max(4, unitPx - 2)}px`,
                }}
                onMouseEnter={(e) =>
                  showTip(
                    e,
                    focused && onResolveSuspect
                      ? `U${s.u} · возможно занято (нажмите, чтобы уточнить)`
                      : `U${s.u} · возможно занято (нестандартный объект)`
                  )
                }
                onMouseLeave={hideTip}
                onPointerDown={(e) => {
                  if (focused && onResolveSuspect) e.stopPropagation();
                }}
                onClick={(e) => {
                  if (!focused || !onResolveSuspect) return;
                  e.stopPropagation();
                  hideTip();
                  setOpenSuspectU((cur) => (cur === s.u ? null : s.u));
                }}
              >
                {focused && unitPx >= 15 && <span className="drack-slot-tag">U{s.u}?</span>}
                {focused && openSuspectU === s.u && onResolveSuspect && (
                  <div
                    className="suspect-popover"
                    onClick={(e) => e.stopPropagation()}
                    onPointerDown={(e) => e.stopPropagation()}
                  >
                    <button
                      type="button"
                      className="pop-btn free"
                      onClick={() => {
                        setOpenSuspectU(null);
                        onResolveSuspect(rack.rack_id, s.u, 'free');
                      }}
                    >
                      Свободно
                    </button>
                    <button
                      type="button"
                      className="pop-btn occ"
                      onClick={() => {
                        setOpenSuspectU(null);
                        onResolveSuspect(rack.rack_id, s.u, 'occupied');
                      }}
                    >
                      Занято 1U
                    </button>
                  </div>
                )}
              </div>
            ))}

            {conflictSlots.map((s) => (
              <div
                key={`cf-${s.u}`}
                className="drack-slot-box conflict"
                style={{
                  bottom: `${(s.u - 1) * unitPx + 1}px`,
                  height: `${Math.max(4, unitPx - 2)}px`,
                }}
                onMouseEnter={(e) =>
                  showTip(e, `U${s.u} · перекрытие (${s.device_ids.join(', ')})`)
                }
                onMouseLeave={hideTip}
              />
            ))}

            {freeBlocks.map((b) => {
              const span = b.uEnd - b.uStart + 1;
              const bottomPx = (b.uStart - 1) * unitPx + 1;
              const hPx = Math.max(4, span * unitPx - 2);
              const hi = isInHoveredWindow(b.uStart, b.uEnd);
              return (
                <div
                  key={b.key}
                  className={`drack-slot-box ${b.kind} ${hi ? 'win-highlight' : ''}`}
                  style={{
                    bottom: `${bottomPx}px`,
                    height: `${hPx}px`,
                    animationDelay: `${b.delay}s`,
                  }}
                  onMouseEnter={(e) => showTip(e, b.text)}
                  onMouseMove={(e) => showTip(e, b.text)}
                  onMouseLeave={hideTip}
                >
                  {b.label && hPx >= 11 && <span className="drack-slot-tag">{b.label}</span>}
                </div>
              );
            })}
          </div>
        </div>

        {/* Передняя архитектурная рамка (4 планки, чтобы не перекрывать полость) */}
        <div className="drack-front-frame">
          <div className="drack-frame-bar top">
            <span className="drack-badge">19″ · {nU}U</span>
            <span className="drack-power-dot" />
          </div>
          <div className="drack-frame-bar bottom">
            <span className="drack-bottom-slot" />
          </div>
          <div className="drack-frame-bar left" />
          <div className="drack-frame-bar right" />

          {focused && (
            <div className="drack-ruler" style={{ height: `${bayHeight}px` }}>
              {Array.from({ length: nU }).map((_, idx) => {
                const u = idx + 1;
                if (u !== 1 && u !== nU && u % rulerStep !== 0) return null;
                return (
                  <span
                    key={u}
                    className="drack-ruler-tick"
                    style={{ bottom: `${(u - 1) * unitPx}px`, height: `${unitPx}px` }}
                  >
                    {u}
                  </span>
                );
              })}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
