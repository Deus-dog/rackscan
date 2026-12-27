const API_BASE = '/api';

async function handleJson(res) {
  if (!res.ok) {
    let detail = `Ошибка сервера (${res.status})`;
    try {
      const err = await res.json();
      if (err?.detail) detail = err.detail;
    } catch {
      // ignore non-JSON body
    }
    throw new Error(detail);
  }
  return res.json();
}

export async function fetchHealth() {
  return handleJson(await fetch(`${API_BASE}/health`));
}

export async function fetchPresets() {
  return handleJson(await fetch(`${API_BASE}/presets`));
}

export async function fetchSamples() {
  return handleJson(await fetch(`${API_BASE}/samples`));
}

export async function analyzeSample(sampleId, params = {}) {
  const qs = new URLSearchParams();
  Object.entries(params).forEach(([k, v]) => {
    if (v !== undefined && v !== null && v !== '') qs.set(k, String(v));
  });
  return handleJson(
    await fetch(`${API_BASE}/samples/${encodeURIComponent(sampleId)}/analyze?${qs}`, {
      method: 'POST',
    })
  );
}

export async function analyzeFiles(files, options = {}) {
  const form = new FormData();
  files.forEach((f) => form.append('files', f));
  if (options.rackHeightU) form.append('rack_height_u', String(options.rackHeightU));
  if (options.conf !== undefined) form.append('conf', String(options.conf));
  if (options.targetU) form.append('target_u', String(options.targetU));
  if (options.req1u !== undefined) form.append('req_1u', String(options.req1u));
  if (options.req2u !== undefined) form.append('req_2u', String(options.req2u));
  if (options.maxPowerW) form.append('max_power_w', String(options.maxPowerW));
  if (options.maxWeightKg) form.append('max_weight_kg', String(options.maxWeightKg));
  if (options.powerPerU !== undefined) form.append('power_per_u_w', String(options.powerPerU));
  if (options.weightPerU !== undefined) form.append('weight_per_u_kg', String(options.weightPerU));

  return handleJson(
    await fetch(`${API_BASE}/analyze-batch`, {
      method: 'POST',
      body: form,
    })
  );
}

export async function analyzeSingleFile(file, options = {}) {
  const form = new FormData();
  form.append('file', file);
  if (options.rackHeightU) form.append('rack_height_u', String(options.rackHeightU));
  if (options.conf !== undefined) form.append('conf', String(options.conf));
  if (options.targetU) form.append('target_u', String(options.targetU));
  if (options.req1u !== undefined) form.append('req_1u', String(options.req1u));
  if (options.req2u !== undefined) form.append('req_2u', String(options.req2u));
  if (options.maxPowerW) form.append('max_power_w', String(options.maxPowerW));
  if (options.maxWeightKg) form.append('max_weight_kg', String(options.maxWeightKg));
  if (options.powerPerU !== undefined) form.append('power_per_u_w', String(options.powerPerU));
  if (options.weightPerU !== undefined) form.append('weight_per_u_kg', String(options.weightPerU));
  if (options.treatBlanksAsFree !== undefined) {
    form.append('treat_blanks_as_free', String(options.treatBlanksAsFree));
  }
  if (options.includeImageDataUrl !== undefined) {
    form.append('include_image_data_url', String(options.includeImageDataUrl));
  }
  if (options.corners) form.append('corners', JSON.stringify(options.corners));
  return handleJson(
    await fetch(`${API_BASE}/analyze`, {
      method: 'POST',
      body: form,
    })
  );
}

export async function recalculateRack(rack, overrides = {}) {
  const payload = {
    rack_id: rack.rack_id,
    filename: rack.filename,
    image_width_px: rack.image_width_px,
    image_height_px: rack.image_height_px,
    detector_mode: rack.detector_mode,
    detector_label: rack.detector_label,
    model_path: rack.model_path,
    corners: overrides.corners ?? rack.corners,
    corners_source: overrides.cornersSource ?? rack.corners_source,
    rack_height_u:
      overrides.rackHeightU !== undefined ? overrides.rackHeightU : rack.summary.rack_height_u,
    target_u: overrides.targetU ?? rack.packing.target_u,
    req_1u: overrides.req1u ?? rack.mix_check?.requested_1u ?? 0,
    req_2u: overrides.req2u ?? rack.mix_check?.requested_2u ?? 0,
    max_power_w:
      overrides.maxPowerW !== undefined ? overrides.maxPowerW : rack.capacity.max_power_w,
    max_weight_kg:
      overrides.maxWeightKg !== undefined ? overrides.maxWeightKg : rack.capacity.max_weight_kg,
    power_per_u_w: overrides.powerPerU ?? rack.capacity.power_per_u_default_w,
    weight_per_u_kg: overrides.weightPerU ?? rack.capacity.weight_per_u_default_kg,
    treat_blanks_as_free:
      overrides.treatBlanksAsFree !== undefined ? overrides.treatBlanksAsFree : true,
    suspect_slots:
      overrides.suspectSlots !== undefined
        ? overrides.suspectSlots
        : rack.slots.filter((s) => s.status === 'suspect').map((s) => s.u),
    devices: (overrides.devices ?? rack.devices).map((d) => ({
      id: d.id,
      label: d.label,
      device_type: d.device_type || d.label || 'device',
      confidence: d.confidence,
      bbox_px: d.bbox_px,
      is_blank: Boolean(d.is_blank),
      manual: d.manual,
      manual_u_start: d.manual_u_start ?? null,
      manual_u_end: d.manual_u_end ?? null,
      note: d.note,
      power_w: d.power_w,
      weight_kg: d.weight_kg,
    })),
  };

  const updated = await handleJson(
    await fetch(`${API_BASE}/recalculate`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    })
  );
  // Сохраняем data URL исходного изображения локально, чтобы не гонять мегабайты туда-сюда
  return { ...updated, image_data_url: rack.image_data_url };
}

export async function downloadCsv(rack) {
  const res = await fetch(`${API_BASE}/export/csv`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ ...rack, image_data_url: null }),
  });
  if (!res.ok) throw new Error('Не удалось сформировать CSV');
  const blob = await res.blob();
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = `${rack.rack_id}_audit.csv`;
  document.body.appendChild(a);
  a.click();
  a.remove();
  URL.revokeObjectURL(url);
}
