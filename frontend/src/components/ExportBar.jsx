import { Download, FileJson, Layers, Printer, Trash2 } from 'lucide-react';
import { downloadCsv } from '../api.js';

function downloadBlob(content, filename, mime) {
  const blob = new Blob([content], { type: mime });
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  URL.revokeObjectURL(url);
}

function escapeCsv(val) {
  const s = String(val ?? '');
  if (s.includes(';') || s.includes('"') || s.includes('\n')) {
    return `"${s.replaceAll('"', '""')}"`;
  }
  return s;
}

export default function ExportBar({ rack, racks, onRemoveRack, onClearAll, onError, totalRacks }) {
  const handleJson = () => {
    const clean = { ...rack, image_data_url: undefined };
    downloadBlob(
      JSON.stringify(clean, null, 2),
      `${rack.rack_id}_audit.json`,
      'application/json;charset=utf-8'
    );
  };

  const handleFleetJson = () => {
    const all = racks.map((r) => ({ ...r, image_data_url: undefined }));
    const summary = {
      exported_at: new Date().toISOString(),
      rack_count: all.length,
      total_u: all.reduce((s, r) => s + r.summary.rack_height_u, 0),
      occupied_u: all.reduce((s, r) => s + r.summary.occupied_u, 0),
      free_u: all.reduce((s, r) => s + r.summary.free_u, 0),
      max_1u: all.reduce((s, r) => s + r.packing.max_1u, 0),
      max_2u: all.reduce((s, r) => s + r.packing.max_2u, 0),
      total_power_w: Math.round(all.reduce((s, r) => s + r.capacity.estimated_power_w, 0) * 10) / 10,
      total_heat_btu_hr: Math.round(all.reduce((s, r) => s + r.capacity.estimated_heat_btu_hr, 0) * 10) / 10,
      total_weight_kg: Math.round(all.reduce((s, r) => s + r.capacity.estimated_weight_kg, 0) * 10) / 10,
      racks: all,
    };
    downloadBlob(
      JSON.stringify(summary, null, 2),
      `rackscan_fleet_${all.length}_racks.json`,
      'application/json;charset=utf-8'
    );
  };

  const handleFleetCsv = () => {
    const rows = [
      ['Стойка', 'Файл', 'Высота (U)', 'Занято (U)', 'Свободно (U)', 'Под проверкой (U)', 'Заглушки (U)', 'Заполнение (%)', 'Макс 1U', 'Макс 2U', 'Макс окно (U)', 'Питание (Вт)', 'Тепло (BTU/ч)', 'Масса (кг)', 'Устройств'],
    ];
    let totU = 0, totOcc = 0, totFree = 0, totSus = 0, totBlank = 0;
    let tot1u = 0, tot2u = 0, totW = 0, totBtu = 0, totKg = 0, totDev = 0;
    racks.forEach((r) => {
      totU += r.summary.rack_height_u;
      totOcc += r.summary.occupied_u;
      totFree += r.summary.free_u;
      totSus += r.summary.suspect_u;
      totBlank += r.summary.blank_u;
      tot1u += r.packing.max_1u;
      tot2u += r.packing.max_2u;
      totW += r.capacity.estimated_power_w;
      totBtu += r.capacity.estimated_heat_btu_hr;
      totKg += r.capacity.estimated_weight_kg;
      totDev += r.summary.device_count;
      rows.push([
        r.rack_id,
        r.filename,
        r.summary.rack_height_u,
        r.summary.occupied_u,
        r.summary.free_u,
        r.summary.suspect_u,
        r.summary.blank_u,
        r.summary.fill_percent,
        r.packing.max_1u,
        r.packing.max_2u,
        r.summary.largest_free_window_u,
        r.capacity.estimated_power_w,
        r.capacity.estimated_heat_btu_hr,
        r.capacity.estimated_weight_kg,
        r.summary.device_count,
      ]);
    });
    rows.push([
      'ИТОГО',
      `${racks.length} стоек`,
      totU,
      totOcc,
      totFree,
      totSus,
      totBlank,
      totU ? Math.round((totOcc / totU) * 1000) / 10 : 0,
      tot1u,
      tot2u,
      Math.max(...racks.map((r) => r.summary.largest_free_window_u), 0),
      Math.round(totW * 10) / 10,
      Math.round(totBtu * 10) / 10,
      Math.round(totKg * 10) / 10,
      totDev,
    ]);
    const csvText = '\ufeff' + rows.map((row) => row.map(escapeCsv).join(';')).join('\n');
    downloadBlob(
      csvText,
      `rackscan_fleet_${racks.length}_racks.csv`,
      'text/csv;charset=utf-8'
    );
  };

  const handleCsv = async () => {
    try {
      await downloadCsv(rack);
    } catch (err) {
      onError?.(err.message || 'Не удалось скачать CSV');
    }
  };

  return (
    <div className="footer-bar">
      <span className="mono" style={{ fontSize: 11.5, color: 'var(--ink-2)' }}>
        {rack.filename} · {rack.summary.rack_height_u}U
      </span>
      <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap', alignItems: 'center' }}>
        <button className="btn btn-xs" onClick={handleJson}>
          <FileJson size={12} /> JSON
        </button>
        <button className="btn btn-xs" onClick={handleCsv}>
          <Download size={12} /> CSV
        </button>
        <button className="btn btn-xs" onClick={() => window.print()}>
          <Printer size={12} /> PDF
        </button>
        {totalRacks > 1 && (
          <>
            <span className="footer-sep" />
            <button
              className="btn btn-xs"
              onClick={handleFleetCsv}
              title="Сводная таблица сразу по всем загруженным стойкам"
            >
              <Layers size={12} /> Сводный CSV
            </button>
            <button
              className="btn btn-xs"
              onClick={handleFleetJson}
              title="Сводный JSON сразу по всем загруженным стойкам"
            >
              <FileJson size={12} /> Сводный JSON
            </button>
          </>
        )}
        <button className="btn btn-xs btn-ghost btn-danger" onClick={() => onRemoveRack(rack.rack_id)}>
          <Trash2 size={12} /> Убрать
        </button>
        {totalRacks > 1 && (
          <button className="btn btn-xs btn-ghost" onClick={onClearAll}>
            Сбросить
          </button>
        )}
      </div>
    </div>
  );
}
