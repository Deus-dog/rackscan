import { useEffect, useRef, useState } from 'react';
import { ArrowLeft, ChevronLeft, ChevronRight, RotateCcw, ZoomIn } from 'lucide-react';
import ClassicPseudo3DRack from './ClassicPseudo3DRack.jsx';
import DetailedPseudo3DRack from './DetailedPseudo3DRack.jsx';
import WebGLRack3D from './WebGLRack3D.jsx';

const ROW_ROT = { x: -7, y: -22 };
const FOCUS_ROT = { x: -4, y: -14 };

function shortRackName(filename) {
  const base = filename.replace(/\.[^.]+$/, '');
  if (base.length <= 20) return base;
  return `${base.slice(0, 8)}…${base.slice(-7)}`;
}

export default function RackRow3D({
  racks,
  selectedRackId,
  focusedRackId,
  onFocusRack,
  viewMode,
  onChangeViewMode,
  conf,
  onChangeConf,
  hoveredDeviceId,
  hoveredWindow,
  onSelectRack,
  onHoverDevice,
  onResolveSuspect,
  rackStyle: rackStyleProp,
  onChangeRackStyle,
}) {
  const [rot, setRot] = useState(ROW_ROT);
  const [localRackStyle, setLocalRackStyle] = useState('webgl');
  const [webglResetSig, setWebglResetSig] = useState(0);
  const rackStyle = rackStyleProp || localRackStyle;
  const setRackStyle = onChangeRackStyle || setLocalRackStyle;
  const [dragging, setDragging] = useState(false);
  const [tooltip, setTooltip] = useState(null);
  const dragStartRef = useRef({ x: 0, y: 0, rx: 0, ry: 0 });
  const movedRef = useRef(false);
  const isWebGL = rackStyle === 'webgl';
  const RackModel = rackStyle === 'detailed' ? DetailedPseudo3DRack : ClassicPseudo3DRack;

  const isFocused = Boolean(focusedRackId && racks.some((r) => r.rack_id === focusedRackId));
  const focusedIdx = isFocused ? racks.findIndex((r) => r.rack_id === focusedRackId) : -1;
  const activeRack = isFocused ? racks[focusedIdx] : null;

  const total1u = racks.reduce((s, r) => s + r.packing.max_1u, 0);
  const total2u = racks.reduce((s, r) => s + r.packing.max_2u, 0);

  // Плавная смена ракурса при переходе в режим приближения и обратно
  useEffect(() => {
    setRot(isFocused ? FOCUS_ROT : ROW_ROT);
  }, [isFocused, focusedRackId]);

  // Esc возвращает к общему ряду
  useEffect(() => {
    if (!isFocused) return;
    const onKey = (e) => {
      if (e.key === 'Escape') onFocusRack(null);
      if (e.key === 'ArrowLeft' && racks.length > 1) {
        const prev = racks[(focusedIdx - 1 + racks.length) % racks.length];
        onSelectRack(prev.rack_id);
        onFocusRack(prev.rack_id);
      }
      if (e.key === 'ArrowRight' && racks.length > 1) {
        const next = racks[(focusedIdx + 1) % racks.length];
        onSelectRack(next.rack_id);
        onFocusRack(next.rack_id);
      }
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [isFocused, focusedIdx, racks, onFocusRack, onSelectRack]);

  const onPointerDown = (e) => {
    if (e.target.closest('button')) return;
    setDragging(true);
    movedRef.current = false;
    dragStartRef.current = {
      x: e.clientX,
      y: e.clientY,
      rx: rot.x,
      ry: rot.y,
      pointerId: e.pointerId,
      captured: false,
    };
  };

  const onPointerMove = (e) => {
    if (!dragging) return;
    const dx = e.clientX - dragStartRef.current.x;
    const dy = e.clientY - dragStartRef.current.y;
    if (Math.hypot(dx, dy) > 4) {
      movedRef.current = true;
      if (!dragStartRef.current.captured) {
        e.currentTarget.setPointerCapture?.(dragStartRef.current.pointerId);
        dragStartRef.current.captured = true;
      }
    }
    if (!movedRef.current) return;
    setRot({
      x: Math.max(-28, Math.min(14, dragStartRef.current.rx - dy * 0.2)),
      y: Math.max(-65, Math.min(65, dragStartRef.current.ry + dx * 0.3)),
    });
  };

  const onPointerUp = (e) => {
    if (dragStartRef.current.captured) {
      e.currentTarget.releasePointerCapture?.(dragStartRef.current.pointerId);
      dragStartRef.current.captured = false;
    }
    setDragging(false);
  };

  const handleRackClick = (rackId) => {
    if (movedRef.current) return;
    onSelectRack(rackId);
    if (focusedRackId === rackId) {
      return;
    }
    onFocusRack(rackId);
  };

  const stepRack = (dir) => {
    if (racks.length < 2) return;
    const next = racks[(focusedIdx + dir + racks.length) % racks.length];
    onSelectRack(next.rack_id);
    onFocusRack(next.rack_id);
  };

  return (
    <section className="panel stage-panel">
      <div className="stage-toolbar">
        <div className="toolbar-group">
          {isFocused ? (
            <button className="btn btn-xs" onClick={() => onFocusRack(null)}>
              <ArrowLeft size={13} />
              Все стойки
            </button>
          ) : (
            <span className="stage-summary">
              {racks.length === 1 ? (
                <>Стойка · <strong>{racks[0].summary.rack_height_u}U</strong></>
              ) : (
                <>
                  Ряд ({racks.length}) · свободно <strong className="mono">{total1u} × 1U</strong> /{' '}
                  <strong className="mono">{total2u} × 2U</strong>
                </>
              )}
            </span>
          )}

          {isFocused && activeRack && (
            <span className="focus-title">
              {shortRackName(activeRack.filename)}
              <span className="mono">
                {activeRack.summary.rack_height_u}U · свободно {activeRack.summary.free_u}U
              </span>
            </span>
          )}
        </div>

        <div className="toolbar-group">
          <div className="segmented">
            <button
              className={viewMode === 'optimal' ? 'active' : ''}
              onClick={() => onChangeViewMode('optimal')}
            >
              1U + 2U
            </button>
            <button
              className={viewMode === '1u' ? 'active' : ''}
              onClick={() => onChangeViewMode('1u')}
            >
              Только 1U
            </button>
            <button
              className={viewMode === '2u' ? 'active' : ''}
              onClick={() => onChangeViewMode('2u')}
            >
              Только 2U
            </button>
            <button
              className={viewMode === 'mix' ? 'active' : ''}
              onClick={() => onChangeViewMode('mix')}
            >
              Мой микс
            </button>
          </div>

          <label className="toolbar-range" title="Порог уверенности детектора">
            <span>Порог</span>
            <span className="mono">{Number(conf).toFixed(2)}</span>
            <input
              type="range"
              min="0.1"
              max="0.85"
              step="0.05"
              value={conf}
              onChange={(e) => onChangeConf(Number(e.target.value))}
            />
          </label>

          <button
            className="btn btn-xs btn-ghost"
            onClick={() => {
              if (isWebGL) setWebglResetSig((v) => v + 1);
              else setRot(isFocused ? FOCUS_ROT : ROW_ROT);
            }}
            title="Сбросить угол обзора"
          >
            <RotateCcw size={13} />
          </button>
        </div>
      </div>

      <div
        className={`stage-viewport ${isFocused ? 'is-focused' : ''} ${isWebGL ? 'is-webgl' : ''}`}
        onPointerDown={isWebGL ? undefined : onPointerDown}
        onPointerMove={isWebGL ? undefined : onPointerMove}
        onPointerUp={isWebGL ? undefined : onPointerUp}
        onPointerCancel={isWebGL ? undefined : onPointerUp}
      >
        <div className="stage-hint">
          {isFocused ? (
            <>{isWebGL ? 'ЛКМ — вращение · колесо — масштаб · ПКМ — сдвиг · Esc — назад' : 'Потяните для вращения · Esc — назад'}</>
          ) : (
            <>
              <ZoomIn size={12} /> {isWebGL ? 'Вращайте сцену или нажмите на стойку' : 'Нажмите на стойку, чтобы приблизить'}
            </>
          )}
        </div>

        <div
          className="stage-style-switch"
          onPointerDown={(e) => e.stopPropagation()}
          onClick={(e) => e.stopPropagation()}
          role="group"
          aria-label="Стиль 3D-модели"
        >
          <button
            type="button"
            className={rackStyle === 'webgl' ? 'active' : ''}
            onClick={() => setRackStyle('webgl')}
            title="Интерактивная 3D-сцена Three.js (WebGL)"
          >
            WebGL 3D
          </button>
          <button
            type="button"
            className={rackStyle === 'detailed' ? 'active' : ''}
            onClick={() => setRackStyle('detailed')}
            title="Детальная псевдо-3D модель (CSS)"
          >
            Детальная
          </button>
          <button
            type="button"
            className={rackStyle === 'classic' ? 'active' : ''}
            onClick={() => setRackStyle('classic')}
            title="Прежняя классическая модель"
          >
            Классика
          </button>
        </div>

        {isFocused && racks.length > 1 && (
          <>
            <button
              type="button"
              className="focus-nav prev"
              onPointerDown={(e) => e.stopPropagation()}
              onClick={(e) => {
                e.stopPropagation();
                stepRack(-1);
              }}
              aria-label="Предыдущая стойка"
            >
              <ChevronLeft size={18} />
            </button>
            <button
              type="button"
              className="focus-nav next"
              onPointerDown={(e) => e.stopPropagation()}
              onClick={(e) => {
                e.stopPropagation();
                stepRack(1);
              }}
              aria-label="Следующая стойка"
            >
              <ChevronRight size={18} />
            </button>
          </>
        )}

        {isWebGL ? (
          <WebGLRack3D
            racks={racks}
            selectedRackId={selectedRackId}
            focusedRackId={focusedRackId}
            viewMode={viewMode}
            hoveredDeviceId={hoveredDeviceId}
            hoveredWindow={hoveredWindow}
            onSelectRack={(id) => {
              onSelectRack(id);
              if (focusedRackId !== id) onFocusRack(id);
            }}
            onHoverDevice={onHoverDevice}
            onTooltip={setTooltip}
            resetSignal={webglResetSig}
          />
        ) : (
          <div
            className={`rack-row-3d ${dragging ? '' : 'smooth'} ${isFocused ? 'focus-mode' : ''}`}
            style={{ transform: `rotateX(${rot.x}deg) rotateY(${rot.y}deg)` }}
          >
            {(isFocused && activeRack ? [activeRack] : racks).map((rack) => (
              <RackModel
                key={`${rackStyle}-${rack.rack_id}`}
                rack={rack}
                selected={rack.rack_id === selectedRackId}
                focused={isFocused && rack.rack_id === focusedRackId}
                dimmed={false}
                viewMode={viewMode}
                hoveredDeviceId={hoveredDeviceId}
                hoveredWindow={hoveredWindow}
                onSelectRack={handleRackClick}
                onHoverDevice={onHoverDevice}
                onTooltip={setTooltip}
                onResolveSuspect={onResolveSuspect}
              />
            ))}
          </div>
        )}
      </div>

      <div className="rack-strip">
        <div className="rack-tabs">
          {racks.map((rack) => {
            const isSel = rack.rack_id === selectedRackId;
            return (
              <button
                key={rack.rack_id}
                className={`rack-tab ${isSel ? 'active' : ''}`}
                onClick={() => {
                  onSelectRack(rack.rack_id);
                  onFocusRack(rack.rack_id);
                }}
                title={`${rack.filename} — нажмите, чтобы приблизить`}
              >
                <span className="rack-tab-name">{shortRackName(rack.filename)}</span>
                <span className="rack-tab-meta">
                  {rack.summary.rack_height_u}U · {rack.packing.max_1u}/{rack.packing.max_2u}
                </span>
              </button>
            );
          })}
        </div>

        <div className="stage-legend">
          <span className="legend-item">
            <span className="sw occ" /> Занято
          </span>
          <span className="legend-item">
            <span className="sw u2" /> Под 2U
          </span>
          <span className="legend-item">
            <span className="sw u1" /> Под 1U
          </span>
          <span className="legend-item">
            <span className="sw sp" /> Проверить
          </span>
          <span className="legend-item">
            <span className="sw cf" /> Перекрытие
          </span>
        </div>
      </div>

      {tooltip && (
        <div
          className="rack-tooltip"
          style={{
            left: `${Math.max(12, Math.min(window.innerWidth - 340, tooltip.x + 12))}px`,
            top: `${Math.max(10, tooltip.y - 38)}px`,
            maxWidth: '326px',
          }}
        >
          {tooltip.text}
        </div>
      )}
    </section>
  );
}
