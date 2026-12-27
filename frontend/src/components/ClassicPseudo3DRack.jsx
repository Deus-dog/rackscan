import { useMemo } from 'react';
import { getDeviceTypeLabel } from '../utils/deviceTypes.js';

/**
 * Белая псевдо-3D модель 19" стойки (CSS 3D preserve-3d).
 * В режиме фокуса (focused) плавно увеличивается, показывает номера юнитов слева
 * и более детальные подписи на слотах.
 */
export default function Pseudo3DRack({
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
}) {
  const nU = rack.summary.rack_height_u;
  // Масштаб подбираем так, чтобы в фокусе стойка любого размера (12U..47U) смотрелась крупно
  const baseUnitPx = nU >= 40 ? 9 : nU >= 30 ? 10 : nU >= 20 ? 12 : nU >= 14 ? 14 : 17;
  const unitPx = focused
    ? Math.max(12, Math.min(28, Math.floor(420 / Math.max(nU, 1))))
    : baseUnitPx;
  const bayHeight = nU * unitPx;
  const rackWidth = focused ? 226 : 150;
  const rackHeight = bayHeight + (focused ? 24 : 20);
  const rackDepth = focused ? 96 : 74;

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
          delay: (idx % 6) * 0.16,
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
          delay: (idx % 5) * 0.2,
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
          delay: (idx % 5) * 0.18,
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
          delay: (idx % 5) * 0.2,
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
          delay: ((idx + 2) % 5) * 0.2,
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

  // Шаг подписей линейки юнитов в режиме приближения
  const rulerStep = nU <= 18 ? 1 : nU <= 30 ? 2 : 3;

  const isInHoveredWindow = (uStart, uEnd) => {
    if (!hoveredWindow || !selected) return false;
    return uStart <= hoveredWindow.u_end && uEnd >= hoveredWindow.u_start;
  };

  const showTip = (e, text) => onTooltip?.({ x: e.clientX, y: e.clientY, text });
  const hideTip = () => onTooltip?.(null);

  return (
    <div
      className={`rack3d-wrap ${selected ? 'selected' : ''} ${focused ? 'focused' : ''} ${
        dimmed ? 'dimmed' : ''
      }`}
      onClick={(e) => {
        e.stopPropagation();
        if (!dimmed) onSelectRack(rack.rack_id);
      }}
      style={{ '--rack-d': `${rackDepth}px` }}
    >
      <div className="rack3d-box" style={{ width: `${rackWidth}px`, height: `${rackHeight}px` }}>
        <div className="rack3d-shadow" />
        <div className="rack3d-face rack3d-back" />
        <div className="rack3d-face rack3d-left" />
        <div className="rack3d-face rack3d-right" />
        <div className="rack3d-face rack3d-top" />

        <div className="rack3d-face rack3d-front">
          {/* В режиме фокуса — аккуратная линейка номеров U слева */}
          {focused && (
            <div className="rack3d-ruler" style={{ height: `${bayHeight}px` }}>
              {Array.from({ length: nU }).map((_, idx) => {
                const u = idx + 1;
                if (u !== 1 && u !== nU && u % rulerStep !== 0) return null;
                return (
                  <span
                    key={u}
                    className="rack3d-ruler-tick"
                    style={{ bottom: `${(u - 1) * unitPx}px`, height: `${unitPx}px` }}
                  >
                    {u}
                  </span>
                );
              })}
            </div>
          )}

          <div className="rack3d-bay" style={{ height: `${bayHeight}px` }}>
            {Array.from({ length: nU - 1 }).map((_, idx) => (
              <div
                key={idx}
                className="rack3d-slot-gridline"
                style={{ top: `${(idx + 1) * unitPx}px` }}
              />
            ))}

            {rack.devices
              .filter((d) => !d.is_blank || rack.slots.some((s) => s.u === d.u_start && s.status !== 'free'))
              .map((d) => {
              const bottomPx = (d.u_start - 1) * unitPx + 1;
              const hPx = Math.max(4, d.u_height * unitPx - 2);
              const isHovered = hoveredDeviceId === d.id && selected;
              const labelText =
                focused && hPx >= 15
                  ? `${d.id} · ${d.u_height}U${d.is_blank ? ' (загл.)' : ''}`
                  : d.u_height >= 2 && hPx >= 16
                    ? `${d.u_height}U`
                    : '';
              const pwrTxt = d.estimated_power_w != null ? ` · ${Math.round(d.estimated_power_w)} Вт` : '';
              const wgtTxt = d.estimated_weight_kg != null ? ` · ${d.estimated_weight_kg} кг` : '';
              const text = `${d.id} · ${getDeviceTypeLabel(d)} · ${d.u_height}U (${d.nominal_height_mm ?? d.height_mm} мм) · ${
                d.u_start === d.u_end ? `U${d.u_start}` : `U${d.u_start}–U${d.u_end}`
              }${pwrTxt}${wgtTxt}${d.is_blank ? ' · заглушка' : ''}`;
              return (
                <div
                  key={d.id}
                  className={`rack3d-block occupied ${isHovered ? 'hovered' : ''} ${
                    d.uncertain ? 'uncertain' : ''
                  } ${d.is_blank ? 'blank-occ' : ''}`}
                  style={{ bottom: `${bottomPx}px`, height: `${hPx}px` }}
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
                  {labelText && <span className="slot-tag">{labelText}</span>}
                </div>
              );
            })}

            {suspectSlots.map((s) => (
              <div
                key={`sp-${s.u}`}
                className="rack3d-block suspect"
                style={{
                  bottom: `${(s.u - 1) * unitPx + 1}px`,
                  height: `${Math.max(4, unitPx - 2)}px`,
                }}
                onMouseEnter={(e) =>
                  showTip(e, `U${s.u} · возможно занято (нестандартный объект)`)
                }
                onMouseLeave={hideTip}
              >
                {focused && unitPx >= 15 && <span className="slot-tag">U{s.u}?</span>}
              </div>
            ))}

            {conflictSlots.map((s) => (
              <div
                key={`cf-${s.u}`}
                className="rack3d-block conflict"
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
                  className={`rack3d-block ${b.kind} ${hi ? 'win-highlight' : ''}`}
                  style={{
                    bottom: `${bottomPx}px`,
                    height: `${hPx}px`,
                    animationDelay: `${b.delay}s`,
                  }}
                  onMouseEnter={(e) => showTip(e, b.text)}
                  onMouseMove={(e) => showTip(e, b.text)}
                  onMouseLeave={hideTip}
                >
                  {b.label && hPx >= 11 && <span className="slot-tag">{b.label}</span>}
                </div>
              );
            })}
          </div>
        </div>
      </div>
    </div>
  );
}
