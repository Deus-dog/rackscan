import { useEffect, useRef, useState } from 'react';
import { Layers, Loader2, Plus, Server, UploadCloud } from 'lucide-react';
import {
  analyzeFiles,
  analyzeSingleFile,
  fetchHealth,
  recalculateRack,
} from './api.js';
import AuditHistory from './components/AuditHistory.jsx';
import ExportBar from './components/ExportBar.jsx';
import FleetPlanner from './components/FleetPlanner.jsx';
import ImageOverlay from './components/ImageOverlay.jsx';
import PrintPassport from './components/PrintPassport.jsx';
import RackRow3D from './components/RackRow3D.jsx';
import SlotTable from './components/SlotTable.jsx';
import {
  clearSession,
  loadSession,
  loadSnapshots,
  saveSession,
  saveSnapshots,
} from './storage.js';

export default function App() {
  const savedInit = useRef(null);
  if (savedInit.current === null) {
    savedInit.current = loadSession() || false;
  }
  const initSession = savedInit.current || null;

  const [health, setHealth] = useState(null);
  const [conf, setConf] = useState(initSession?.conf ?? 0.35);

  const [racks, setRacks] = useState(initSession?.racks ?? []);
  const [selectedRackId, setSelectedRackId] = useState(initSession?.selectedRackId ?? null);
  const [focusedRackId, setFocusedRackId] = useState(null);
  const [blanksFreeMap, setBlanksFreeMap] = useState(initSession?.blanksFreeMap ?? {});
  const [rackStyle, setRackStyle] = useState(initSession?.rackStyle ?? 'webgl');
  const [snapshots, setSnapshots] = useState(() => loadSnapshots());
  const [viewMode, setViewMode] = useState('optimal');
  const [hoveredDeviceId, setHoveredDeviceId] = useState(null);
  const [hoveredWindow, setHoveredWindow] = useState(null);

  const [loading, setLoading] = useState(false);
  const [reanalyzingCorners, setReanalyzingCorners] = useState(false);
  const [error, setError] = useState('');
  const [dragActive, setDragActive] = useState(false);
  const fileInputRef = useRef(null);
  const recalcSeqRef = useRef(0);
  const filesMapRef = useRef(new Map());
  const confMountedRef = useRef(false);

  useEffect(() => {
    fetchHealth()
      .then((h) => setHealth(h))
      .catch((err) => setError(err.message));
  }, []);

  // Автосохранение сессии в localStorage (переживает перезагрузку F5)
  useEffect(() => {
    if (!racks.length) {
      clearSession();
      return;
    }
    const t = setTimeout(() => {
      saveSession({ racks, selectedRackId, blanksFreeMap, rackStyle, conf });
    }, 450);
    return () => clearTimeout(t);
  }, [racks, selectedRackId, blanksFreeMap, rackStyle, conf]);

  const handleSaveSnapshot = (rackObj, label) => {
    const snap = {
      id: `snap-${Date.now().toString(36)}`,
      label,
      filename: rackObj.filename,
      createdAt: new Date().toISOString(),
      summary: rackObj.summary,
      packing: rackObj.packing,
      capacity: rackObj.capacity,
      slots: rackObj.slots,
      devices: rackObj.devices.map((d) => ({
        id: d.id,
        label: d.label,
        device_type: d.device_type,
        device_type_ru: d.device_type_ru,
        u_start: d.u_start,
        u_end: d.u_end,
        u_height: d.u_height,
        is_blank: d.is_blank,
      })),
    };
    setSnapshots((prev) => {
      const next = [snap, ...prev].slice(0, 30);
      const ok = saveSnapshots(next);
      if (!ok) {
        setError('Не удалось сохранить снимок в память браузера (localStorage переполнен).');
      }
      return next;
    });
  };

  const handleDeleteSnapshot = (snapId) => {
    setSnapshots((prev) => {
      const next = prev.filter((s) => s.id !== snapId);
      saveSnapshots(next);
      return next;
    });
  };

  const handleCommitDeviceBox = (devId, nextBbox) => {
    if (!selectedRack) return;
    handleRecalculate({
      devices: selectedRack.devices.map((d) =>
        d.id === devId
          ? {
              ...d,
              manual: true,
              manual_u_start: null,
              manual_u_end: null,
              bbox_px: nextBbox,
            }
          : d
      ),
    });
  };

  const selectedRack = racks.find((r) => r.rack_id === selectedRackId) || racks[0] || null;

  const appendRacks = (newItems) => {
    if (!newItems?.length) return;
    setRacks((prev) => {
      const merged = [...prev];
      newItems.forEach((item) => {
        const idx = merged.findIndex((r) => r.rack_id === item.rack_id);
        if (idx >= 0) merged[idx] = item;
        else merged.push(item);
      });
      return merged;
    });
    setSelectedRackId(newItems[0].rack_id);
    // Если загружено 1 фото — сразу показываем крупный план, если несколько — общий ряд
    setFocusedRackId(newItems.length === 1 && racks.length === 0 ? newItems[0].rack_id : null);
  };

  const handleUploadFiles = async (fileList) => {
    const files = Array.from(fileList || []).filter((f) => f.type.startsWith('image/'));
    if (!files.length) return;
    setLoading(true);
    setError('');
    try {
      // Высота стойки всегда определяется автоматически по стандарту EIA-310
      const results = await analyzeFiles(files, {
        rackHeightU: null,
        conf: Number(conf),
        targetU: 2,
      });
      results.forEach((item, idx) => {
        if (files[idx]) filesMapRef.current.set(item.rack_id, files[idx]);
      });
      appendRacks(results);
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
      if (fileInputRef.current) fileInputRef.current.value = '';
    }
  };

  const handleRecalculate = async (overrides, rackOverride = null) => {
    const baseRack = rackOverride || selectedRack;
    if (!baseRack) return;
    const rackId = baseRack.rack_id;
    const seq = ++recalcSeqRef.current;
    setError('');
    // Оптимистично обновляем углы сразу, чтобы ручки не «отпрыгивали» во время запроса
    const prevCorners = baseRack.corners.map((c) => ({ ...c }));
    const prevSource = baseRack.corners_source;
    if (overrides?.corners) {
      setRacks((prev) =>
        prev.map((r) =>
          r.rack_id === rackId
            ? {
                ...r,
                corners: overrides.corners.map((c) => ({ ...c })),
                corners_source: overrides.cornersSource ?? r.corners_source,
              }
            : r
        )
      );
    }
    const nextTreatBlanks =
      overrides.treatBlanksAsFree !== undefined
        ? overrides.treatBlanksAsFree
        : (blanksFreeMap[rackId] ?? true);
    try {
      const updated = await recalculateRack(baseRack, {
        ...overrides,
        treatBlanksAsFree: nextTreatBlanks,
      });
      if (seq !== recalcSeqRef.current) return;
      setRacks((prev) => prev.map((r) => (r.rack_id === updated.rack_id ? updated : r)));
    } catch (err) {
      if (seq !== recalcSeqRef.current) return;
      if (overrides?.corners) {
        setRacks((prev) =>
          prev.map((r) =>
            r.rack_id === rackId ? { ...r, corners: prevCorners, corners_source: prevSource } : r
          )
        );
      }
      setError(err.message);
    }
  };

  // Полный повторный анализ фото по новым ручным углам (с перепроверкой устройств, заглушек, suspect и высоты U)
  const handleCommitCorners = async (corners) => {
    if (!selectedRack) return;
    const rackId = selectedRack.rack_id;
    const storedFile = filesMapRef.current.get(rackId);
    const keepBlanksFree = blanksFreeMap[rackId] ?? true;

    if (!storedFile) {
      handleRecalculate({ corners, cornersSource: 'manual', rackHeightU: null });
      return;
    }

    const seq = ++recalcSeqRef.current;
    const prevCorners = selectedRack.corners.map((c) => ({ ...c }));
    const prevSource = selectedRack.corners_source;
    setError('');
    setReanalyzingCorners(true);
    // Сразу двигаем ручки на экране, чтобы они не отпрыгивали назад во время анализа
    setRacks((prev) =>
      prev.map((r) =>
        r.rack_id === rackId
          ? {
              ...r,
              corners: corners.map((c) => ({ ...c })),
              corners_source: 'manual',
            }
          : r
      )
    );
    try {
      const fresh = await analyzeSingleFile(storedFile, {
        conf: Number(conf),
        rackHeightU: null,
        corners,
        targetU: selectedRack.packing.target_u ?? 2,
        req1u: selectedRack.mix_check?.requested_1u ?? 0,
        req2u: selectedRack.mix_check?.requested_2u ?? 0,
        maxPowerW: selectedRack.capacity.max_power_w,
        maxWeightKg: selectedRack.capacity.max_weight_kg,
        powerPerU: selectedRack.capacity.power_per_u_default_w,
        weightPerU: selectedRack.capacity.weight_per_u_default_kg,
        treatBlanksAsFree: keepBlanksFree,
        includeImageDataUrl: false,
      });
      if (seq !== recalcSeqRef.current) return;
      setRacks((prev) =>
        prev.map((r) =>
          r.rack_id === rackId
            ? { ...fresh, rack_id: rackId, image_data_url: r.image_data_url }
            : r
        )
      );
    } catch (err) {
      if (seq !== recalcSeqRef.current) return;
      setRacks((prev) =>
        prev.map((r) =>
          r.rack_id === rackId ? { ...r, corners: prevCorners, corners_source: prevSource } : r
        )
      );
      setError(err.message);
    } finally {
      if (seq === recalcSeqRef.current) setReanalyzingCorners(false);
    }
  };

  // Передетекция активной стойки при изменении ползунка «Порог» (с дебаунсом)
  useEffect(() => {
    if (!confMountedRef.current) {
      confMountedRef.current = true;
      return;
    }
    if (!selectedRack) return;
    const storedFile = filesMapRef.current.get(selectedRack.rack_id);
    if (!storedFile) return;
    const targetId = selectedRack.rack_id;
    const manualCorners = selectedRack.corners_source === 'manual' ? selectedRack.corners : null;
    const keepBlanksFree = blanksFreeMap[targetId] ?? true;
    const timer = setTimeout(async () => {
      const seq = ++recalcSeqRef.current;
      try {
        const fresh = await analyzeSingleFile(storedFile, {
          conf: Number(conf),
          targetU: selectedRack.packing.target_u ?? 2,
          req1u: selectedRack.mix_check?.requested_1u ?? 0,
          req2u: selectedRack.mix_check?.requested_2u ?? 0,
          maxPowerW: selectedRack.capacity.max_power_w,
          maxWeightKg: selectedRack.capacity.max_weight_kg,
          powerPerU: selectedRack.capacity.power_per_u_default_w,
          weightPerU: selectedRack.capacity.weight_per_u_default_kg,
          corners: manualCorners,
          treatBlanksAsFree: keepBlanksFree,
          includeImageDataUrl: false,
        });
        if (seq !== recalcSeqRef.current) return;
        setRacks((prev) =>
          prev.map((r) =>
            r.rack_id === targetId
              ? { ...fresh, rack_id: targetId, image_data_url: r.image_data_url }
              : r
          )
        );
      } catch (err) {
        if (seq !== recalcSeqRef.current) return;
        setError(err.message);
      }
    }, 350);
    return () => clearTimeout(timer);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [conf]);

  const handleResolveSuspect = (rackId, u, action) => {
    const target = racks.find((r) => r.rack_id === rackId);
    if (!target) return;
    const remainSuspect = target.slots
      .filter((s) => s.status === 'suspect' && s.u !== u)
      .map((s) => s.u);
    if (action === 'free') {
      handleRecalculate({ suspectSlots: remainSuspect }, target);
      return;
    }
    const nU = target.summary.rack_height_u;
    const [tl, tr, br, bl] = target.corners;
    const lerp = (a, b, t) => ({ x: a.x + (b.x - a.x) * t, y: a.y + (b.y - a.y) * t });
    const tTop = (nU - u) / nU;
    const tBot = (nU - u + 1) / nU;
    const pTopL = lerp(tl, bl, tTop);
    const pTopR = lerp(tr, br, tTop);
    const pBotL = lerp(tl, bl, tBot);
    const pBotR = lerp(tr, br, tBot);
    const x1 = 0.5 * (pTopL.x + pBotL.x);
    const x2 = 0.5 * (pTopR.x + pBotR.x);
    const y1 = 0.5 * (pTopL.y + pTopR.y);
    const y2 = 0.5 * (pBotL.y + pBotR.y);
    const existingIds = new Set(target.devices.map((d) => d.id));
    let nextNum = 1;
    while (existingIds.has(`M${nextNum}`)) nextNum += 1;
    const added = {
      id: `M${nextNum}`,
      label: 'device',
      confidence: 1.0,
      bbox_px: { x1, y1, x2, y2 },
      manual: true,
      manual_u_start: u,
      manual_u_end: u,
      note: 'Подтверждено вручную',
      power_w: null,
      weight_kg: null,
    };
    handleRecalculate(
      {
        suspectSlots: remainSuspect,
        devices: [...target.devices, added],
      },
      target
    );
  };

  const handleRemoveRack = (rackId) => {
    filesMapRef.current.delete(rackId);
    setBlanksFreeMap((m) => {
      const next = { ...m };
      delete next[rackId];
      return next;
    });
    setRacks((prev) => {
      const next = prev.filter((r) => r.rack_id !== rackId);
      if (selectedRackId === rackId) setSelectedRackId(next[0]?.rack_id ?? null);
      if (focusedRackId === rackId) setFocusedRackId(null);
      return next;
    });
  };

  const shortWarning = (w) => {
    if (w.startsWith('Отфильтровано')) return w;
    if (w.includes('наклон')) {
      const m = w.match(/(\d+%)/);
      return `Наклон кадра ${m ? m[1] : ''}`.trim();
    }
    if (w.includes('перекрытие')) {
      const m = w.match(/(\d+)/);
      return `Перекрытие: ${m ? m[1] : ''}U`;
    }
    if (w.includes('дробная высота')) {
      const m = w.match(/(\d+)/);
      return `Уточните высоту: ${m ? m[1] : ''} шт.`;
    }
    return w;
  };

  return (
    <div className="shell">
      <input
        ref={fileInputRef}
        type="file"
        accept="image/*"
        multiple
        hidden
        onChange={(e) => handleUploadFiles(e.target.files)}
      />

      <header className="topbar">
        <div className="topbar-inner">
          <div className="brand">
            <span className="brand-mark">
              <Server size={16} />
            </span>
            <div>
              <div className="brand-name">СтойкаСкан</div>
              <div className="brand-sub">Аудит 19″ стоек · EIA-310</div>
            </div>
          </div>

          <div className="topbar-actions">
            {health && (
              <span className="status-chip" title={health.detector_label}>
                <span className={`dot ${health.detector_mode !== 'heuristic_preview' ? 'ok' : 'warn'}`} />
                {health.detector_mode === 'heuristic_preview'
                  ? 'OpenCV'
                  : health.detector_mode.toUpperCase()}
              </span>
            )}
            <a
              className="status-chip"
              href="/docs"
              target="_blank"
              rel="noreferrer"
            >
              API Docs
            </a>
            <button
              className="btn btn-dark"
              disabled={loading}
              onClick={() => fileInputRef.current?.click()}
            >
              {loading ? <Loader2 size={14} className="spin" /> : <Plus size={14} />}
              Добавить фото
            </button>
          </div>
        </div>
      </header>

      <main
        className="main"
        onDragOver={(e) => {
          e.preventDefault();
          setDragActive(true);
        }}
        onDragLeave={() => setDragActive(false)}
        onDrop={(e) => {
          e.preventDefault();
          setDragActive(false);
          handleUploadFiles(e.dataTransfer.files);
        }}
      >
        {error && <div className="err-bar">{error}</div>}

        {racks.length === 0 ? (
          <section
            className={`landing-drop ${dragActive ? 'active' : ''}`}
            onClick={() => fileInputRef.current?.click()}
          >
            <div className="landing-icon">
              {loading ? (
                <Loader2 size={26} className="spin" />
              ) : (
                <UploadCloud size={26} />
              )}
            </div>
            <div className="landing-title">
              {loading ? 'Анализируем фото...' : 'Загрузите фото серверной стойки'}
            </div>
            <div className="landing-sub">
              JPG, PNG, WEBP · можно выбрать сразу несколько фото
            </div>
            <button
              type="button"
              className="btn btn-accent"
              disabled={loading}
              onClick={(e) => {
                e.stopPropagation();
                fileInputRef.current?.click();
              }}
            >
              <UploadCloud size={15} />
              Выбрать файлы
            </button>

            <div className="landing-features">
              <span className="feature-item">
                <Layers size={14} /> Автоопределение высоты U
              </span>
              <span className="feature-sep">·</span>
              <span className="feature-item">Свободные места 1U и 2U</span>
              <span className="feature-sep">·</span>
              <span className="feature-item">3D-осмотр каждой стойки</span>
            </div>
          </section>
        ) : (
          <>
            <RackRow3D
              racks={racks}
              selectedRackId={selectedRack?.rack_id}
              focusedRackId={focusedRackId}
              onFocusRack={setFocusedRackId}
              viewMode={viewMode}
              onChangeViewMode={setViewMode}
              conf={conf}
              onChangeConf={setConf}
              hoveredDeviceId={hoveredDeviceId}
              hoveredWindow={hoveredWindow}
              onSelectRack={setSelectedRackId}
              onHoverDevice={setHoveredDeviceId}
              onResolveSuspect={handleResolveSuspect}
              rackStyle={rackStyle}
              onChangeRackStyle={setRackStyle}
            />

            <FleetPlanner
              racks={racks}
              onFocusRack={(id) => {
                setSelectedRackId(id);
                setFocusedRackId(id);
              }}
            />

            {selectedRack && (
              <>
                <section className="metrics-strip">
                  <div className="metric">
                    <div className="metric-k">Занято</div>
                    <div className="metric-v">
                      {selectedRack.summary.occupied_u}/{selectedRack.summary.rack_height_u}U
                    </div>
                    <div className="metric-sub">{selectedRack.summary.fill_percent}%</div>
                  </div>
                  <div className="metric metric-blue">
                    <div className="metric-k">Свободно</div>
                    <div className="metric-v blue">{selectedRack.summary.free_u}U</div>
                    <div className="metric-sub">окно до {selectedRack.summary.largest_free_window_u}U</div>
                  </div>
                  <div className="metric metric-blue">
                    <div className="metric-k">Модулей 1U</div>
                    <div className="metric-v blue">{selectedRack.packing.max_1u}</div>
                    <div className="metric-sub">макс. шт.</div>
                  </div>
                  <div className="metric metric-blue">
                    <div className="metric-k">Модулей 2U</div>
                    <div className="metric-v blue">{selectedRack.packing.max_2u}</div>
                    <div className="metric-sub">парных слотов</div>
                  </div>
                  <div className="metric">
                    <div className="metric-k">Устройств</div>
                    <div className="metric-v">{selectedRack.summary.device_count}</div>
                    <div className="metric-sub">на стойке</div>
                  </div>
                </section>

                {(selectedRack.auto_height || selectedRack.warnings?.length > 0) && (
                  <div className="meta-row">
                    <div className="meta-left">
                      {selectedRack.auto_height && (
                        <>
                          <span className="meta-label">
                            Определённый размер:{' '}
                            <strong className="mono">{selectedRack.summary.rack_height_u}U</strong>
                            <span className="meta-conf">
                              {' '}
                              ({Math.round(selectedRack.auto_height.confidence * 100)}%)
                            </span>
                          </span>
                          {selectedRack.auto_height.candidates
                            .filter((c) => c.rack_height_u !== selectedRack.summary.rack_height_u)
                            .map((c) => (
                              <button
                                key={c.rack_height_u}
                                className="btn btn-xs btn-ghost"
                                onClick={() =>
                                  handleRecalculate({ rackHeightU: c.rack_height_u })
                                }
                                title="Пересчитать под эту высоту"
                              >
                                {c.rack_height_u}U?
                              </button>
                            ))}
                        </>
                      )}
                    </div>

                    <div className="meta-left">
                      {selectedRack.summary.blank_u > 0 && (
                        <button
                          className={`btn btn-xs ${
                            (blanksFreeMap[selectedRack.rack_id] ?? true) ? 'btn-active' : ''
                          }`}
                          onClick={() => {
                            const cur = blanksFreeMap[selectedRack.rack_id] ?? true;
                            const nextVal = !cur;
                            setBlanksFreeMap((m) => ({ ...m, [selectedRack.rack_id]: nextVal }));
                            handleRecalculate({ treatBlanksAsFree: nextVal });
                          }}
                          title="Переключить: считать ли съёмные заглушки свободным местом"
                        >
                          Заглушки ({selectedRack.summary.blank_u}U):{' '}
                          {(blanksFreeMap[selectedRack.rack_id] ?? true) ? 'свободно' : 'занято'}
                        </button>
                      )}
                      {selectedRack.warnings?.map((w, idx) => (
                        <span key={idx} className="warn-chip">
                          {shortWarning(w)}
                        </span>
                      ))}
                    </div>
                  </div>
                )}

                <section className="inspector">
                  <ImageOverlay
                    rack={selectedRack}
                    hoveredDeviceId={hoveredDeviceId}
                    onHoverDevice={setHoveredDeviceId}
                    onCommitCorners={handleCommitCorners}
                    onCommitDeviceBox={handleCommitDeviceBox}
                    reanalyzing={reanalyzingCorners}
                  />

                  <SlotTable
                    key={selectedRack.rack_id}
                    rack={selectedRack}
                    hoveredDeviceId={hoveredDeviceId}
                    onHoverDevice={setHoveredDeviceId}
                    onHoverWindow={setHoveredWindow}
                    onRecalculate={handleRecalculate}
                    onResolveSuspect={handleResolveSuspect}
                    onSwitchToMixView={() => setViewMode('mix')}
                  />
                </section>

                <AuditHistory
                  rack={selectedRack}
                  snapshots={snapshots}
                  onSaveSnapshot={handleSaveSnapshot}
                  onDeleteSnapshot={handleDeleteSnapshot}
                />

                <ExportBar
                  rack={selectedRack}
                  racks={racks}
                  totalRacks={racks.length}
                  onRemoveRack={handleRemoveRack}
                  onError={setError}
                  onClearAll={() => {
                    filesMapRef.current.clear();
                    clearSession();
                    setBlanksFreeMap({});
                    setRacks([]);
                    setSelectedRackId(null);
                    setFocusedRackId(null);
                  }}
                />
              </>
            )}
          </>
        )}
      </main>

      <PrintPassport racks={racks} health={health} />
    </div>
  );
}
