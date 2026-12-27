import { getDeviceTypeLabel } from '../utils/deviceTypes.js';

export default function PrintPassport({ racks, health }) {
  if (!racks?.length) return null;

  const totalU = racks.reduce((s, r) => s + r.summary.rack_height_u, 0);
  const totalOcc = racks.reduce((s, r) => s + r.summary.occupied_u, 0);
  const totalFree = racks.reduce((s, r) => s + r.summary.free_u, 0);
  const total1u = racks.reduce((s, r) => s + r.packing.max_1u, 0);
  const total2u = racks.reduce((s, r) => s + r.packing.max_2u, 0);
  const totalW = Math.round(racks.reduce((s, r) => s + r.capacity.estimated_power_w, 0));
  const totalBtu = Math.round(racks.reduce((s, r) => s + r.capacity.estimated_heat_btu_hr, 0));
  const totalKg = Math.round(racks.reduce((s, r) => s + r.capacity.estimated_weight_kg, 0) * 10) / 10;
  const nowStr = new Date().toLocaleString('ru-RU', { dateStyle: 'long', timeStyle: 'short' });

  return (
    <div className="print-only">
      <div className="pp-header">
        <div>
          <h1 className="pp-title">СтойкаСкан — Паспорт аудита 19″ стоек</h1>
          <div className="pp-sub">
            Стандарт EIA-310 / IEC 60297 (482.6 мм · 1U = 44.45 мм) · {nowStr}
          </div>
        </div>
        <div className="pp-meta">
          <div>Стоек в отчёте: <strong>{racks.length}</strong></div>
          <div>Модель: <strong>{health?.detector_label || racks[0]?.detector_label || 'YOLO26'}</strong></div>
        </div>
      </div>

      <div className="pp-kpi-grid">
        <div className="pp-kpi"><span>Всего U</span><strong>{totalU}U</strong></div>
        <div className="pp-kpi"><span>Занято</span><strong>{totalOcc}U ({totalU ? Math.round((totalOcc / totalU) * 1000) / 10 : 0}%)</strong></div>
        <div className="pp-kpi"><span>Свободно</span><strong>{totalFree}U</strong></div>
        <div className="pp-kpi"><span>Под 1U / 2U</span><strong>{total1u} / {total2u}</strong></div>
        <div className="pp-kpi"><span>Питание</span><strong>{totalW} Вт</strong></div>
        <div className="pp-kpi"><span>Масса / Тепло</span><strong>{totalKg} кг · {totalBtu} BTU/ч</strong></div>
      </div>

      <h2 className="pp-h2">Сводная таблица стоек</h2>
      <table className="pp-table">
        <thead>
          <tr>
            <th>#</th>
            <th>Файл</th>
            <th>Размер</th>
            <th>Занято</th>
            <th>Свободно</th>
            <th>Окно</th>
            <th>1U / 2U</th>
            <th>Питание</th>
            <th>Масса</th>
          </tr>
        </thead>
        <tbody>
          {racks.map((r, idx) => (
            <tr key={r.rack_id}>
              <td>{idx + 1}</td>
              <td>{r.filename}</td>
              <td>{r.summary.rack_height_u}U</td>
              <td>{r.summary.occupied_u}U ({r.summary.fill_percent}%)</td>
              <td>{r.summary.free_u}U</td>
              <td>до {r.summary.largest_free_window_u}U</td>
              <td>{r.packing.max_1u} / {r.packing.max_2u}</td>
              <td>{Math.round(r.capacity.estimated_power_w)} Вт</td>
              <td>{r.capacity.estimated_weight_kg} кг</td>
            </tr>
          ))}
        </tbody>
      </table>

      {racks.map((r, idx) => (
        <section key={r.rack_id} className="pp-rack-page">
          <div className="pp-rack-head">
            <h2>
              Стойка {idx + 1}: {r.filename}
            </h2>
            <span>
              {r.summary.rack_height_u}U · Занято {r.summary.occupied_u}U ({r.summary.fill_percent}%) · Свободно{' '}
              {r.summary.free_u}U · {Math.round(r.capacity.estimated_power_w)} Вт · {r.capacity.estimated_weight_kg} кг
            </span>
          </div>

          <div className="pp-rack-grid">
            {r.image_data_url && (
              <div className="pp-photo-box">
                <img src={r.image_data_url} alt={r.filename} />
                <div className="pp-caption">
                  {r.image_width_px}×{r.image_height_px} px · масштаб {r.summary.scale_mm_per_px} мм/px ({r.corners_source})
                </div>
              </div>
            )}
            <div>
              <h3 className="pp-h3">Свободные окна ({r.free_windows.length})</h3>
              <table className="pp-table compact">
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
                  {r.free_windows.length === 0 ? (
                    <tr><td colSpan={6}>Свободных слотов нет</td></tr>
                  ) : (
                    r.free_windows.map((w, wi) => (
                      <tr key={wi}>
                        <td>{w.u_start === w.u_end ? `U${w.u_start}` : `U${w.u_start}–U${w.u_end}`}</td>
                        <td>{w.length_u}U</td>
                        <td>{w.fit_1u}</td>
                        <td>{w.fit_2u}</td>
                        <td>{w.fit_3u}</td>
                        <td>{w.fit_4u}</td>
                      </tr>
                    ))
                  )}
                </tbody>
              </table>
            </div>
          </div>

          <h3 className="pp-h3" style={{ marginTop: 12 }}>Состав оборудования ({r.devices.length})</h3>
          <table className="pp-table compact">
            <thead>
              <tr>
                <th>ID</th>
                <th>Тип</th>
                <th>Слоты</th>
                <th>U</th>
                <th>мм</th>
                <th>Вт</th>
                <th>кг</th>
                <th>Conf</th>
                <th>Примечание</th>
              </tr>
            </thead>
            <tbody>
              {r.devices.map((d) => (
                <tr key={d.id}>
                  <td>{d.id}</td>
                  <td>{getDeviceTypeLabel(d)}</td>
                  <td>{d.u_start === d.u_end ? `U${d.u_start}` : `U${d.u_start}–U${d.u_end}`}</td>
                  <td>{d.u_height}U</td>
                  <td>{d.nominal_height_mm ?? d.height_mm}</td>
                  <td>{d.estimated_power_w != null ? Math.round(d.estimated_power_w) : '—'}</td>
                  <td>{d.estimated_weight_kg != null ? d.estimated_weight_kg : '—'}</td>
                  <td>{d.manual ? 'ручн.' : `${Math.round(d.confidence * 100)}%`}</td>
                  <td>{d.note || (d.is_blank ? 'Заглушка' : '—')}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </section>
      ))}
    </div>
  );
}
