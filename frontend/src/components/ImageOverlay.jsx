import { useEffect, useRef, useState } from 'react';
import { Eye, Grid, Loader2, Move } from 'lucide-react';

export default function ImageOverlay({
  rack,
  hoveredDeviceId,
  onHoverDevice,
  onCommitCorners,
  onCommitDeviceBox,
  reanalyzing = false,
}) {
  const [showBoxes, setShowBoxes] = useState(true);
  const [showGrid, setShowGrid] = useState(true);
  const [editCorners, setEditCorners] = useState(false);
  const [draftCorners, setDraftCorners] = useState(null);
  const [activeDragIdx, setActiveDragIdx] = useState(null);
  const [draftBox, setDraftBox] = useState(null); // { id, x1, y1, x2, y2 }
  const [selectedDevId, setSelectedDevId] = useState(null);

  const dragIdxRef = useRef(null);
  const draftBoxRef = useRef(null);
  const boxDragModeRef = useRef(null); // { id, handle, startPt, orig }
  const activePointerIdRef = useRef(null);
  const draftCornersRef = useRef(null);
  const cleanupRef = useRef(null);
  const svgRef = useRef(null);
  const imgRef = useRef(null);

  const w = rack.image_width_px;
  const h = rack.image_height_px;
  const corners = draftCorners || rack.corners;
  const nU = rack.summary.rack_height_u;

  // Сбрасываем черновик при смене стойки
  useEffect(() => {
    cleanupRef.current?.();
    cleanupRef.current = null;
    dragIdxRef.current = null;
    boxDragModeRef.current = null;
    draftBoxRef.current = null;
    activePointerIdRef.current = null;
    draftCornersRef.current = null;
    setDraftCorners(null);
    setDraftBox(null);
    setSelectedDevId(null);
    setActiveDragIdx(null);
  }, [rack.rack_id]);

  // Синхронизируем черновик с подтверждёнными углами, только если сейчас не идёт перетаскивание
  useEffect(() => {
    if (dragIdxRef.current === null) {
      draftCornersRef.current = null;
      setDraftCorners(null);
    }
  }, [rack.corners]);

  // Гарантированно снимаем глобальные слушатели при размонтировании
  useEffect(() => () => cleanupRef.current?.(), []);

  const toImageCoords = (clientX, clientY) => {
    const el = imgRef.current || svgRef.current;
    const rect = el.getBoundingClientRect();
    const x = ((clientX - rect.left) / Math.max(1, rect.width)) * w;
    const y = ((clientY - rect.top) / Math.max(1, rect.height)) * h;
    return {
      x: Math.max(0, Math.min(w, Math.round(x * 10) / 10)),
      y: Math.max(0, Math.min(h, Math.round(y * 10) / 10)),
    };
  };

  const finishDrag = (commit = true) => {
    cleanupRef.current?.();
    cleanupRef.current = null;
    const idx = dragIdxRef.current;
    if (idx === null) return;
    const updated = draftCornersRef.current;
    const origCorner = rack.corners[idx];
    const moved =
      updated && origCorner
        ? Math.hypot(updated[idx].x - origCorner.x, updated[idx].y - origCorner.y) >= 1.5
        : false;
    dragIdxRef.current = null;
    activePointerIdRef.current = null;
    setActiveDragIdx(null);
    if (commit && updated && moved) {
      onCommitCorners(updated);
    } else {
      draftCornersRef.current = null;
      setDraftCorners(null);
    }
  };

  const handleCornerDown = (idx, e) => {
    if (!editCorners) return;
    if (e.pointerType === 'mouse' && e.button !== 0) return;
    e.preventDefault();
    e.stopPropagation();

    // На случай если предыдущий drag не успел завершиться штатно
    cleanupRef.current?.();

    dragIdxRef.current = idx;
    activePointerIdRef.current = e.pointerId;
    setActiveDragIdx(idx);

    const seed = (draftCornersRef.current || rack.corners).map((c) => ({ x: c.x, y: c.y }));
    draftCornersRef.current = seed;
    setDraftCorners(seed);

    const onWindowMove = (ev) => {
      if (dragIdxRef.current === null) return;
      if (activePointerIdRef.current !== null && ev.pointerId !== activePointerIdRef.current) {
        return;
      }
      ev.preventDefault();
      const pt = toImageCoords(ev.clientX, ev.clientY);
      const prev = draftCornersRef.current;
      if (!prev) return;
      const next = prev.map((c, i) => (i === dragIdxRef.current ? pt : { x: c.x, y: c.y }));
      draftCornersRef.current = next;
      setDraftCorners(next);
    };

    const onWindowUp = (ev) => {
      if (activePointerIdRef.current !== null && ev.pointerId !== activePointerIdRef.current) {
        return;
      }
      finishDrag(true);
    };

    const onWindowCancel = (ev) => {
      if (activePointerIdRef.current !== null && ev.pointerId !== activePointerIdRef.current) {
        return;
      }
      finishDrag(true);
    };

    window.addEventListener('pointermove', onWindowMove, { passive: false });
    window.addEventListener('pointerup', onWindowUp);
    window.addEventListener('pointercancel', onWindowCancel);

    cleanupRef.current = () => {
      window.removeEventListener('pointermove', onWindowMove);
      window.removeEventListener('pointerup', onWindowUp);
      window.removeEventListener('pointercancel', onWindowCancel);
    };
  };

  const handleBoxHandleDown = (dev, handle, e) => {
    if (editCorners || !onCommitDeviceBox) return;
    if (e.pointerType === 'mouse' && e.button !== 0) return;
    e.preventDefault();
    e.stopPropagation();
    cleanupRef.current?.();

    const startPt = toImageCoords(e.clientX, e.clientY);
    const orig = { x1: dev.bbox_px.x1, y1: dev.bbox_px.y1, x2: dev.bbox_px.x2, y2: dev.bbox_px.y2 };
    boxDragModeRef.current = { id: dev.id, handle, startPt, orig };
    activePointerIdRef.current = e.pointerId;
    draftBoxRef.current = { id: dev.id, ...orig };
    setSelectedDevId(dev.id);
    setDraftBox({ id: dev.id, ...orig });

    const onWindowMove = (ev) => {
      const m = boxDragModeRef.current;
      if (!m) return;
      if (activePointerIdRef.current !== null && ev.pointerId !== activePointerIdRef.current) return;
      ev.preventDefault();
      const pt = toImageCoords(ev.clientX, ev.clientY);
      const dx = pt.x - m.startPt.x;
      const dy = pt.y - m.startPt.y;
      let { x1, y1, x2, y2 } = m.orig;
      const minW = 14;
      const minH = 8;
      if (m.handle === 'move') {
        const bw = x2 - x1;
        const bh = y2 - y1;
        x1 = Math.max(0, Math.min(w - bw, x1 + dx));
        y1 = Math.max(0, Math.min(h - bh, y1 + dy));
        x2 = x1 + bw;
        y2 = y1 + bh;
      } else {
        if (m.handle.includes('l')) x1 = Math.max(0, Math.min(x2 - minW, x1 + dx));
        if (m.handle.includes('r')) x2 = Math.min(w, Math.max(x1 + minW, x2 + dx));
        if (m.handle.includes('t')) y1 = Math.max(0, Math.min(y2 - minH, y1 + dy));
        if (m.handle.includes('b')) y2 = Math.min(h, Math.max(y1 + minH, y2 + dy));
      }
      const next = { id: m.id, x1: Math.round(x1 * 10) / 10, y1: Math.round(y1 * 10) / 10, x2: Math.round(x2 * 10) / 10, y2: Math.round(y2 * 10) / 10 };
      draftBoxRef.current = next;
      setDraftBox(next);
    };

    const finishBox = () => {
      cleanupRef.current?.();
      cleanupRef.current = null;
      const mode = boxDragModeRef.current;
      const updated = draftBoxRef.current;
      boxDragModeRef.current = null;
      draftBoxRef.current = null;
      activePointerIdRef.current = null;
      setDraftBox(null);
      if (mode && updated) {
        const moved =
          Math.abs(updated.x1 - mode.orig.x1) >= 1.5 ||
          Math.abs(updated.y1 - mode.orig.y1) >= 1.5 ||
          Math.abs(updated.x2 - mode.orig.x2) >= 1.5 ||
          Math.abs(updated.y2 - mode.orig.y2) >= 1.5;
        if (moved) {
          onCommitDeviceBox(mode.id, { x1: updated.x1, y1: updated.y1, x2: updated.x2, y2: updated.y2 });
        }
      }
    };

    window.addEventListener('pointermove', onWindowMove, { passive: false });
    window.addEventListener('pointerup', finishBox);
    window.addEventListener('pointercancel', finishBox);
    cleanupRef.current = () => {
      window.removeEventListener('pointermove', onWindowMove);
      window.removeEventListener('pointerup', finishBox);
      window.removeEventListener('pointercancel', finishBox);
    };
  };

  const lerpPt = (a, b, t) => ({ x: a.x + (b.x - a.x) * t, y: a.y + (b.y - a.y) * t });
  const polygonPoints = corners.map((c) => `${c.x},${c.y}`).join(' ');
  const handleRadius = Math.max(8, Math.min(w, h) * 0.015);
  const strokeW = Math.max(1.5, Math.min(w, h) * 0.0024);
  const fontSize = Math.max(11, Math.min(w, h) * 0.018);

  return (
    <div className="panel" style={{ overflow: 'hidden' }}>
      <div className="panel-head">
        <span className="panel-title" style={{ display: 'inline-flex', alignItems: 'center', gap: 6 }}>
          Фото
          {reanalyzing && (
            <span style={{ fontSize: 11, fontWeight: 500, color: 'var(--blue-deep)', display: 'inline-flex', alignItems: 'center', gap: 4 }}>
              <Loader2 size={12} className="spin" /> Пересчёт…
            </span>
          )}
        </span>
        <div style={{ display: 'flex', gap: 4 }}>
          <button
            className={`btn btn-xs ${showBoxes ? 'btn-active' : 'btn-ghost'}`}
            onClick={() => setShowBoxes((v) => !v)}
          >
            <Eye size={12} /> Рамки
          </button>
          <button
            className={`btn btn-xs ${showGrid ? 'btn-active' : 'btn-ghost'}`}
            onClick={() => setShowGrid((v) => !v)}
          >
            <Grid size={12} /> Сетка
          </button>
          <button
            className={`btn btn-xs ${editCorners ? 'btn-accent' : 'btn-ghost'}`}
            onClick={() => {
              setSelectedDevId(null);
              setEditCorners((v) => !v);
            }}
          >
            <Move size={12} /> Углы
          </button>
        </div>
      </div>

      <div className="overlay-wrap">
        <div
          className="overlay-stage"
          onDragStart={(e) => e.preventDefault()}
        >
          <img
            ref={imgRef}
            src={rack.image_data_url}
            alt={rack.filename}
            draggable={false}
          />
          <svg
            ref={svgRef}
            className="overlay-svg"
            viewBox={`0 0 ${w} ${h}`}
            preserveAspectRatio="none"
            style={{ overflow: 'visible' }}
          >
            {(showGrid || editCorners) && (
              <g style={{ pointerEvents: 'none' }}>
                <polygon
                  points={polygonPoints}
                  fill="none"
                  stroke="#0ea5e9"
                  strokeWidth={strokeW * 1.1}
                  strokeDasharray={editCorners ? 'none' : `${strokeW * 4} ${strokeW * 2.5}`}
                />
                {showGrid &&
                  Array.from({ length: nU - 1 }).map((_, idx) => {
                    const t = (idx + 1) / nU;
                    const pL = lerpPt(corners[0], corners[3], t);
                    const pR = lerpPt(corners[1], corners[2], t);
                    return (
                      <line
                        key={idx}
                        x1={pL.x}
                        y1={pL.y}
                        x2={pR.x}
                        y2={pR.y}
                        stroke="rgba(56, 189, 248, 0.36)"
                        strokeWidth={Math.max(0.8, strokeW * 0.5)}
                      />
                    );
                  })}
              </g>
            )}

            {showBoxes &&
              rack.devices.map((d) => {
                const isHover = hoveredDeviceId === d.id || selectedDevId === d.id || draftBox?.id === d.id;
                const stroke = d.uncertain ? '#eab308' : isHover ? '#0284c7' : '#38bdf8';
                const fill = isHover
                  ? 'rgba(14, 165, 233, 0.25)'
                  : d.uncertain
                    ? 'rgba(234, 179, 8, 0.14)'
                    : 'rgba(56, 189, 248, 0.08)';
                const activeBox = draftBox?.id === d.id ? draftBox : d.bbox_px;
                const bx = activeBox.x1;
                const by = activeBox.y1;
                const bw = activeBox.x2 - activeBox.x1;
                const bh = activeBox.y2 - activeBox.y1;
                const tag = `${d.id} ${d.u_height}U`;
                const tagW = Math.max(fontSize * 3.8, tag.length * fontSize * 0.58);
                const tagX = Math.max(0, Math.min(w - tagW, bx));
                const showHandles = !editCorners && onCommitDeviceBox && isHover;
                const hr = Math.max(4.5, strokeW * 2.1);
                const handles = showHandles
                  ? [
                      { k: 'l', x: bx, y: by + bh / 2, cur: 'ew-resize' },
                      { k: 'r', x: bx + bw, y: by + bh / 2, cur: 'ew-resize' },
                      { k: 't', x: bx + bw / 2, y: by, cur: 'ns-resize' },
                      { k: 'b', x: bx + bw / 2, y: by + bh, cur: 'ns-resize' },
                      { k: 'tl', x: bx, y: by, cur: 'nwse-resize' },
                      { k: 'tr', x: bx + bw, y: by, cur: 'nesw-resize' },
                      { k: 'br', x: bx + bw, y: by + bh, cur: 'nwse-resize' },
                      { k: 'bl', x: bx, y: by + bh, cur: 'nesw-resize' },
                    ]
                  : [];
                return (
                  <g
                    key={d.id}
                    style={{
                      cursor: editCorners ? 'default' : 'pointer',
                      pointerEvents: editCorners ? 'none' : 'auto',
                    }}
                    onMouseEnter={() => onHoverDevice?.(d.id)}
                    onMouseLeave={() => {
                      if (!boxDragModeRef.current) onHoverDevice?.(null);
                    }}
                    onClick={(e) => {
                      if (editCorners) return;
                      e.stopPropagation();
                      setSelectedDevId((cur) => (cur === d.id ? null : d.id));
                    }}
                  >
                    <rect
                      x={bx}
                      y={by}
                      width={bw}
                      height={bh}
                      fill={fill}
                      stroke={stroke}
                      strokeWidth={isHover ? strokeW * 1.8 : strokeW}
                      onPointerDown={(e) => {
                        if (!editCorners && onCommitDeviceBox && selectedDevId === d.id) {
                          handleBoxHandleDown(d, 'move', e);
                        }
                      }}
                    />
                    <rect
                      x={tagX}
                      y={Math.max(0, by - fontSize * 1.24)}
                      width={tagW}
                      height={fontSize * 1.24}
                      fill={d.uncertain ? '#ca8a04' : '#0284c7'}
                      rx={2}
                      style={{ pointerEvents: 'none' }}
                    />
                    <text
                      x={tagX + fontSize * 0.26}
                      y={Math.max(fontSize * 0.92, by - fontSize * 0.28)}
                      fill="#fff"
                      fontSize={fontSize * 0.8}
                      fontWeight="600"
                      fontFamily="JetBrains Mono, monospace"
                      style={{ pointerEvents: 'none', userSelect: 'none' }}
                    >
                      {tag}
                    </text>
                    {handles.map((hd) => (
                      <g
                        key={hd.k}
                        style={{ cursor: hd.cur, touchAction: 'none' }}
                        onPointerDown={(e) => handleBoxHandleDown(d, hd.k, e)}
                      >
                        <circle cx={hd.x} cy={hd.y} r={hr * 2.1} fill="transparent" />
                        <circle
                          cx={hd.x}
                          cy={hd.y}
                          r={hr}
                          fill="#ffffff"
                          stroke="#0284c7"
                          strokeWidth={Math.max(1.2, strokeW * 0.75)}
                        />
                      </g>
                    ))}
                  </g>
                );
              })}

            {editCorners &&
              corners.map((c, idx) => {
                const isActive = activeDragIdx === idx;
                return (
                  <g
                    key={idx}
                    style={{
                      cursor: isActive ? 'grabbing' : 'grab',
                      touchAction: 'none',
                    }}
                    onPointerDown={(e) => handleCornerDown(idx, e)}
                  >
                    <circle
                      cx={c.x}
                      cy={c.y}
                      r={handleRadius * 2.4}
                      fill="transparent"
                    />
                    <circle
                      cx={c.x}
                      cy={c.y}
                      r={isActive ? handleRadius * 1.8 : handleRadius * 1.35}
                      fill={isActive ? 'rgba(14,165,233,0.34)' : 'rgba(14,165,233,0.22)'}
                      style={{ pointerEvents: 'none' }}
                    />
                    <circle
                      cx={c.x}
                      cy={c.y}
                      r={handleRadius}
                      fill={isActive ? '#0284c7' : '#0ea5e9'}
                      stroke="#fff"
                      strokeWidth={strokeW}
                      style={{ pointerEvents: 'none' }}
                    />
                  </g>
                );
              })}
          </svg>
        </div>
      </div>

      <div className="overlay-foot">
        <span>
          {w}×{h} px · {rack.summary.scale_mm_per_px} мм/px
        </span>
        <span>{rack.corners_source}</span>
      </div>
    </div>
  );
}
