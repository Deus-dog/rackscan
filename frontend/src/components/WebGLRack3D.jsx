import { useEffect, useRef, useState } from 'react';
import * as THREE from 'three';
import { OrbitControls } from 'three/examples/jsm/controls/OrbitControls.js';
import {
  DEVICE_TYPE_SHORT,
  computeDeviceLayouts,
  getDeviceTypeLabel,
  resolveDeviceType,
} from '../utils/deviceTypes.js';

function makeRailTexture(nU) {
  const c = document.createElement('canvas');
  c.width = 48;
  c.height = Math.max(128, nU * 30);
  const ctx = c.getContext('2d');
  ctx.fillStyle = '#1f2937';
  ctx.fillRect(0, 0, c.width, c.height);
  const step = c.height / Math.max(nU, 1);
  for (let i = 0; i < nU; i++) {
    ctx.fillStyle = 'rgba(148, 163, 184, 0.25)';
    ctx.fillRect(0, i * step, c.width, 1);
    for (const f of [0.22, 0.5, 0.78]) {
      const y = i * step + f * step;
      const hs = Math.max(3, Math.min(7, step * 0.16));
      ctx.fillStyle = '#090d16';
      ctx.fillRect((c.width - hs) / 2, y - hs / 2, hs, hs);
    }
  }
  const tex = new THREE.CanvasTexture(c);
  tex.colorSpace = THREE.SRGBColorSpace;
  return tex;
}

function makeSideLouverTexture() {
  const c = document.createElement('canvas');
  c.width = 256;
  c.height = 512;
  const ctx = c.getContext('2d');
  const grad = ctx.createLinearGradient(0, 0, 256, 512);
  grad.addColorStop(0, '#f4f7fb');
  grad.addColorStop(1, '#dce4ef');
  ctx.fillStyle = grad;
  ctx.fillRect(0, 0, 256, 512);
  ctx.strokeStyle = 'rgba(148, 163, 184, 0.42)';
  ctx.lineWidth = 3;
  ctx.strokeRect(18, 28, 220, 456);
  ctx.fillStyle = 'rgba(100, 116, 139, 0.34)';
  for (let y = 70; y < 445; y += 16) {
    ctx.fillRect(46, y, 164, 4);
  }
  const tex = new THREE.CanvasTexture(c);
  tex.colorSpace = THREE.SRGBColorSpace;
  return tex;
}

function makeBadgeTexture(nU) {
  const c = document.createElement('canvas');
  c.width = 512;
  c.height = 72;
  const ctx = c.getContext('2d');
  ctx.fillStyle = '#f8fafc';
  ctx.fillRect(0, 0, 512, 72);
  ctx.fillStyle = '#cbd5e1';
  ctx.fillRect(0, 69, 512, 3);
  ctx.fillStyle = '#334155';
  ctx.font = '700 28px "JetBrains Mono", monospace';
  ctx.textBaseline = 'middle';
  ctx.fillText(`19″ · ${nU}U`, 22, 36);
  ctx.beginPath();
  ctx.arc(478, 36, 9, 0, Math.PI * 2);
  ctx.fillStyle = '#0ea5e9';
  ctx.fill();
  const tex = new THREE.CanvasTexture(c);
  tex.colorSpace = THREE.SRGBColorSpace;
  return tex;
}

function makeHatchTexture(bg, stripe) {
  const c = document.createElement('canvas');
  c.width = 64;
  c.height = 64;
  const ctx = c.getContext('2d');
  ctx.fillStyle = bg;
  ctx.fillRect(0, 0, 64, 64);
  ctx.strokeStyle = stripe;
  ctx.lineWidth = 10;
  for (let i = -64; i < 128; i += 24) {
    ctx.beginPath();
    ctx.moveTo(i, 64);
    ctx.lineTo(i + 64, 0);
    ctx.stroke();
  }
  const tex = new THREE.CanvasTexture(c);
  tex.colorSpace = THREE.SRGBColorSpace;
  tex.wrapS = THREE.RepeatWrapping;
  tex.wrapT = THREE.RepeatWrapping;
  tex.repeat.set(4, 1);
  return tex;
}

function makeFaceplateTexture(dev, isSplit) {
  const type = resolveDeviceType(dev);
  const w = 512;
  const h = Math.max(64, Math.min(256, dev.u_height * 64));
  const c = document.createElement('canvas');
  c.width = w;
  c.height = h;
  const ctx = c.getContext('2d');

  // Подбираем правдоподобную фактуру по типу устройства
  const isBlank = dev.is_blank || type === 'closed_unit';
  const baseTop = dev.uncertain
    ? '#fef3c7'
    : isBlank
      ? '#cbd5e1'
      : type === 'ups'
        ? '#1f2937'
        : type === 'server' || type === 'storage_unit'
          ? '#263241'
          : type === 'firewall' || type === 'router' || type === 'gateway'
            ? '#1e293b'
            : type === 'patch_panel' || type === 'pdu'
              ? '#27303f'
              : type === 'switch'
                ? '#d8e1ec'
                : dev.u_height >= 2
                  ? '#2a3647'
                  : '#d4dee9';
  const baseBot = dev.uncertain
    ? '#fde68a'
    : isBlank
      ? '#94a3b8'
      : baseTop === '#d8e1ec' || baseTop === '#d4dee9'
        ? '#aebdce'
        : '#131922';
  const darkFace = !isBlank && !dev.uncertain && baseTop !== '#d8e1ec' && baseTop !== '#d4dee9';

  const g = ctx.createLinearGradient(0, 0, 0, h);
  g.addColorStop(0, baseTop);
  g.addColorStop(1, baseBot);
  ctx.fillStyle = g;
  ctx.fillRect(0, 0, w, h);

  // Крепёжные уши + винты
  ctx.fillStyle = darkFace ? '#111827' : '#94a3b8';
  ctx.fillRect(0, 0, 26, h);
  ctx.fillRect(w - 26, 0, 26, h);
  ctx.fillStyle = '#e2e8f0';
  for (const x of [13, w - 13]) {
    ctx.beginPath();
    ctx.arc(x, h * 0.25, 4.2, 0, Math.PI * 2);
    ctx.arc(x, h * 0.75, 4.2, 0, Math.PI * 2);
    ctx.fill();
  }

  // Тонкая окантовка панели
  ctx.strokeStyle = dev.uncertain ? '#d97706' : darkFace ? '#475569' : '#64748b';
  ctx.lineWidth = 3;
  ctx.strokeRect(27, 2, w - 54, h - 4);

  if (!isBlank && !isSplit) {
    const midY = h / 2;
    if (type === 'switch' || (type === 'device' && dev.u_height === 1)) {
      // Две группы RJ45-портов + SFP+
      ctx.fillStyle = darkFace ? '#0f172a' : '#334155';
      for (let i = 0; i < 8; i++) {
        ctx.fillRect(46 + i * 20, midY - 14, 14, 11);
        ctx.fillRect(46 + i * 20, midY + 3, 14, 11);
      }
      ctx.fillStyle = '#0ea5e9';
      ctx.fillRect(220, midY - 8, 12, 16);
      ctx.fillRect(236, midY - 8, 12, 16);
    } else if (type === 'patch_panel') {
      // 16 розеток патч-панели + белая полоса маркировки
      ctx.fillStyle = '#e2e8f0';
      ctx.fillRect(46, Math.max(8, h * 0.14), 310, Math.max(6, h * 0.15));
      ctx.fillStyle = '#0f172a';
      for (let i = 0; i < 12; i++) {
        ctx.fillRect(48 + i * 24, h * 0.42, 18, Math.max(12, h * 0.36));
      }
    } else if (type === 'ups') {
      // Жёсткий чёрный корпус + синий ЖК-дисплей + решётка
      ctx.fillStyle = '#0f172a';
      for (let rx = 44; rx < 180; rx += 10) {
        ctx.fillRect(rx, h * 0.2, 6, h * 0.6);
      }
      ctx.fillStyle = '#0284c7';
      ctx.fillRect(w - 156, h * 0.26, 78, h * 0.48);
      ctx.fillStyle = '#bae6fd';
      ctx.font = '700 18px "JetBrains Mono", monospace';
      ctx.fillText('100%', w - 144, h * 0.56);
    } else if (type === 'pdu') {
      // Ряд розеток питания IEC
      ctx.fillStyle = '#0b101a';
      for (let i = 0; i < 8; i++) {
        ctx.fillRect(50 + i * 38, midY - 12, 26, 24);
        ctx.fillStyle = '#475569';
        ctx.fillRect(56 + i * 38, midY - 5, 4, 8);
        ctx.fillRect(66 + i * 38, midY - 5, 4, 8);
        ctx.fillStyle = '#0b101a';
      }
      ctx.fillStyle = '#ef4444';
      ctx.fillRect(w - 92, midY - 9, 16, 18);
    } else if (type === 'storage_unit' || (type === 'device' && dev.u_height >= 3)) {
      // Вертикальные корзины горячей замены HDD
      const cols = Math.min(8, Math.max(4, Math.floor(260 / 32)));
      for (let i = 0; i < cols; i++) {
        ctx.fillStyle = '#0f172a';
        ctx.fillRect(46 + i * 30, h * 0.16, 24, h * 0.68);
        ctx.fillStyle = '#0ea5e9';
        ctx.fillRect(50 + i * 30, h * 0.72, 16, 4);
      }
    } else if (type === 'server' || (type === 'device' && dev.u_height === 2)) {
      // Горизонтальные отсеки дисков 2.5" / 3.5"
      const rows = Math.min(4, Math.max(2, dev.u_height));
      const bh = (h * 0.66) / rows;
      for (let r = 0; r < rows; r++) {
        for (let col = 0; col < 4; col++) {
          ctx.fillStyle = '#0f172a';
          ctx.fillRect(46 + col * 52, h * 0.17 + r * bh + 2, 46, Math.max(6, bh - 5));
          ctx.fillStyle = '#38bdf8';
          ctx.fillRect(48 + col * 52, h * 0.17 + r * bh + 4, 5, Math.max(3, bh - 9));
        }
      }
    } else {
      // Firewall / Router / Gateway / PSU
      ctx.fillStyle = '#0f172a';
      for (let i = 0; i < 6; i++) {
        ctx.fillRect(48 + i * 24, midY - 10, 16, 20);
      }
      ctx.fillStyle = type === 'firewall' ? '#f97316' : '#22c55e';
      ctx.fillRect(204, midY - 6, 10, 12);
    }

    // Статус LED справа
    ctx.beginPath();
    ctx.arc(w - 50, midY - 7, 5, 0, Math.PI * 2);
    ctx.fillStyle = dev.uncertain ? '#f59e0b' : '#22c55e';
    ctx.fill();
    ctx.beginPath();
    ctx.arc(w - 50, midY + 9, 4.2, 0, Math.PI * 2);
    ctx.fillStyle = '#38bdf8';
    ctx.fill();
  }

  // Текстовый шильдик
  const shortType = DEVICE_TYPE_SHORT[type];
  const label = isSplit
    ? `${dev.id} ${dev.u_height}U`
    : shortType
      ? `${dev.id} · ${shortType} · ${dev.u_height}U`
      : `${dev.id} · ${dev.u_height}U`;
  ctx.font = `700 ${isSplit ? 24 : 22}px "JetBrains Mono", monospace`;
  ctx.textAlign = 'right';
  ctx.textBaseline = 'middle';
  ctx.fillStyle = darkFace ? 'rgba(241, 245, 249, 0.92)' : '#1e293b';
  ctx.fillText(label, w - (isSplit ? 38 : 68), h / 2);

  const tex = new THREE.CanvasTexture(c);
  tex.colorSpace = THREE.SRGBColorSpace;
  tex.anisotropy = 4;
  return tex;
}

function buildFreeBlocks(rack, viewMode) {
  const blocks = [];
  if (viewMode === '1u') {
    rack.packing.suggested_1u_slots.forEach((u) => {
      blocks.push({ kind: 'free-1u', uStart: u, uEnd: u, label: `1U`, text: `U${u} · Свободно 1U` });
    });
  } else if (viewMode === '2u') {
    const covered = new Set();
    rack.packing.suggested_2u_blocks.forEach((b) => {
      for (let u = b.u_start; u <= b.u_end; u++) covered.add(u);
      blocks.push({
        kind: 'free-2u',
        uStart: b.u_start,
        uEnd: b.u_end,
        label: `2U`,
        text: `U${b.u_start}–U${b.u_end} · Свободно под 2U`,
      });
    });
    rack.slots
      .filter((s) => s.status === 'free' && !covered.has(s.u))
      .forEach((s) => {
        blocks.push({
          kind: 'free-muted',
          uStart: s.u,
          uEnd: s.u,
          label: '',
          text: `U${s.u} · Одиночный 1U`,
        });
      });
  } else if (viewMode === 'mix' && rack.mix_check?.placements?.length) {
    const covered = new Set();
    rack.mix_check.placements.forEach((p) => {
      for (let u = p.u_start; u <= p.u_end; u++) covered.add(u);
      blocks.push({
        kind: p.size_u >= 2 ? 'free-2u' : 'free-1u',
        uStart: p.u_start,
        uEnd: p.u_end,
        label: `${p.size_u}U`,
        text:
          p.u_start === p.u_end
            ? `U${p.u_start} · Подобрано 1U`
            : `U${p.u_start}–U${p.u_end} · Подобрано ${p.size_u}U`,
      });
    });
    rack.slots
      .filter((s) => s.status === 'free' && !covered.has(s.u))
      .forEach((s) => {
        blocks.push({ kind: 'free-muted', uStart: s.u, uEnd: s.u, label: '', text: `U${s.u} · Резерв` });
      });
  } else {
    rack.packing.mixed_optimal_2u.forEach((b) => {
      blocks.push({
        kind: 'free-2u',
        uStart: b.u_start,
        uEnd: b.u_end,
        label: '2U',
        text: `U${b.u_start}–U${b.u_end} · Свободно (2U или 2×1U)`,
      });
    });
    rack.packing.mixed_optimal_1u.forEach((u) => {
      blocks.push({ kind: 'free-1u', uStart: u, uEnd: u, label: '1U', text: `U${u} · Свободно (1U)` });
    });
  }
  return blocks;
}

export default function WebGLRack3D({
  racks,
  selectedRackId,
  focusedRackId,
  viewMode,
  hoveredDeviceId,
  hoveredWindow,
  onSelectRack,
  onHoverDevice,
  onTooltip,
  resetSignal,
}) {
  const hostRef = useRef(null);
  const [webglError, setWebglError] = useState('');
  const callbacksRef = useRef({ onSelectRack, onHoverDevice, onTooltip });
  const hoverStateRef = useRef({ hoveredDeviceId, hoveredWindow, selectedRackId });
  const selectionFramesRef = useRef(new Map());

  useEffect(() => {
    callbacksRef.current = { onSelectRack, onHoverDevice, onTooltip };
  }, [onSelectRack, onHoverDevice, onTooltip]);

  useEffect(() => {
    hoverStateRef.current = { hoveredDeviceId, hoveredWindow, selectedRackId };
    selectionFramesRef.current.forEach((line, rId) => {
      line.visible = rId === selectedRackId;
    });
  }, [hoveredDeviceId, hoveredWindow, selectedRackId]);

  useEffect(() => {
    const host = hostRef.current;
    if (!host) return undefined;

    let renderer;
    try {
      renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true, powerPreference: 'default' });
    } catch (err) {
      setWebglError('WebGL недоступен в этом браузере — переключитесь на «Детальная».');
      return undefined;
    }
    setWebglError('');
    renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
    renderer.shadowMap.enabled = true;
    renderer.shadowMap.type = THREE.PCFSoftShadowMap;
    renderer.toneMapping = THREE.ACESFilmicToneMapping;
    renderer.toneMappingExposure = 1.06;

    const width = Math.max(300, host.clientWidth);
    const height = Math.max(360, host.clientHeight);
    renderer.setSize(width, height);
    host.innerHTML = '';
    host.appendChild(renderer.domElement);

    const scene = new THREE.Scene();

    // Освещение архитектурной студии
    const hemi = new THREE.HemisphereLight(0xf8fbff, 0xcbd5e1, 1.05);
    scene.add(hemi);
    const keyLight = new THREE.DirectionalLight(0xffffff, 1.45);
    keyLight.position.set(5, 9, 8);
    keyLight.castShadow = true;
    keyLight.shadow.mapSize.width = 1024;
    keyLight.shadow.mapSize.height = 1024;
    keyLight.shadow.camera.near = 1;
    keyLight.shadow.camera.far = 30;
    const sc = 8;
    keyLight.shadow.camera.left = -sc;
    keyLight.shadow.camera.right = sc;
    keyLight.shadow.camera.top = sc;
    keyLight.shadow.camera.bottom = -sc;
    keyLight.shadow.bias = -0.0005;
    scene.add(keyLight);

    const fillLight = new THREE.DirectionalLight(0xdbeafe, 0.55);
    fillLight.position.set(-6, 4, 4);
    scene.add(fillLight);

    const rimLight = new THREE.DirectionalLight(0xbae6fd, 0.4);
    rimLight.position.set(0, 5, -7);
    scene.add(rimLight);

    // Пол для мягкой тени
    const floorGeo = new THREE.PlaneGeometry(40, 40);
    const floorMat = new THREE.ShadowMaterial({ opacity: 0.14 });
    const floor = new THREE.Mesh(floorGeo, floorMat);
    floor.rotation.x = -Math.PI / 2;
    floor.receiveShadow = true;
    scene.add(floor);

    // Стойки в сцене
    const isFocused = Boolean(focusedRackId && racks.some((r) => r.rack_id === focusedRackId));
    const displayRacks = isFocused ? racks.filter((r) => r.rack_id === focusedRackId) : racks;

    const disposables = [];
    const pickables = [];
    const devAnimItems = [];
    const freePulseItems = [];
    const selFrames = new Map();
    selectionFramesRef.current = selFrames;

    const matShell = new THREE.MeshStandardMaterial({ color: 0xf4f7fb, roughness: 0.42, metalness: 0.08 });
    const matShellEdge = new THREE.MeshStandardMaterial({ color: 0xdbe5f1, roughness: 0.5, metalness: 0.1 });
    const matCavity = new THREE.MeshStandardMaterial({ color: 0x0f172a, roughness: 0.85, metalness: 0.25 });
    const matFoot = new THREE.MeshStandardMaterial({ color: 0x1e293b, roughness: 0.65, metalness: 0.35 });
    const sideTex = makeSideLouverTexture();
    const matSide = new THREE.MeshStandardMaterial({ map: sideTex, roughness: 0.45, metalness: 0.08 });
    const susTex = makeHatchTexture('rgba(51,65,85,0.85)', 'rgba(203,213,225,0.38)');
    const confTex = makeHatchTexture('rgba(245,158,11,0.45)', 'rgba(217,119,6,0.75)');
    disposables.push(floorGeo, floorMat, matShell, matShellEdge, matCavity, matFoot, sideTex, matSide, susTex, confTex);

    const bayW = 1.65;
    const wallT = 0.14;
    const railW = 0.11;
    const rackD = 1.15;
    const cavD = 0.22;
    const cabW = bayW + 2 * railW + 2 * wallT;
    const topH = 0.26;
    const botH = 0.16;
    const footH = 0.09;
    const spacing = cabW + 0.72;
    const maxCabH = Math.max(
      2.0,
      ...displayRacks.map((r) => {
        const uH = r.summary.rack_height_u >= 30 ? 0.115 : r.summary.rack_height_u >= 18 ? 0.14 : 0.175;
        return r.summary.rack_height_u * uH + topH + botH + footH;
      })
    );

    const groupRoot = new THREE.Group();
    scene.add(groupRoot);

    displayRacks.forEach((rack, rIdx) => {
      const nU = rack.summary.rack_height_u;
      const uH = isFocused
        ? Math.max(0.11, Math.min(0.24, 3.6 / Math.max(nU, 1)))
        : nU >= 30
          ? 0.115
          : nU >= 18
            ? 0.14
            : 0.175;
      const bayH = nU * uH;
      const cabH = bayH + topH + botH;
      const xOffset = (rIdx - (displayRacks.length - 1) / 2) * spacing;

      const rGroup = new THREE.Group();
      rGroup.position.set(xOffset, footH, 0);
      groupRoot.add(rGroup);

      // Ножки
      const footGeo = new THREE.CylinderGeometry(0.06, 0.075, footH, 12);
      disposables.push(footGeo);
      for (const fx of [-cabW / 2 + 0.18, cabW / 2 - 0.18]) {
        for (const fz of [-rackD / 2 + 0.18, rackD / 2 - 0.18]) {
          const fm = new THREE.Mesh(footGeo, matFoot);
          fm.position.set(fx, -footH / 2, fz);
          fm.castShadow = true;
          rGroup.add(fm);
        }
      }

      // Корпус (верх, низ, зад, боковые грани с жалюзи)
      const backGeo = new THREE.BoxGeometry(cabW, cabH, rackD - cavD);
      const backMesh = new THREE.Mesh(backGeo, matShell);
      backMesh.position.set(0, cabH / 2, -cavD / 2);
      backMesh.castShadow = true;
      backMesh.receiveShadow = true;
      backMesh.userData = { kind: 'rack', rackId: rack.rack_id };
      pickables.push(backMesh);
      rGroup.add(backMesh);

      const leftSideGeo = new THREE.PlaneGeometry(rackD - cavD, cabH);
      const leftMesh = new THREE.Mesh(leftSideGeo, matSide);
      leftMesh.rotation.y = -Math.PI / 2;
      leftMesh.position.set(-cabW / 2 - 0.002, cabH / 2, -cavD / 2);
      rGroup.add(leftMesh);
      const rightMesh = new THREE.Mesh(leftSideGeo, matSide);
      rightMesh.rotation.y = Math.PI / 2;
      rightMesh.position.set(cabW / 2 + 0.002, cabH / 2, -cavD / 2);
      rGroup.add(rightMesh);

      const topBarGeo = new THREE.BoxGeometry(cabW, topH, cavD);
      const topBar = new THREE.Mesh(topBarGeo, matShell);
      topBar.position.set(0, cabH - topH / 2, rackD / 2 - cavD / 2);
      topBar.castShadow = true;
      rGroup.add(topBar);

      const badgeTex = makeBadgeTexture(nU);
      const badgeGeo = new THREE.PlaneGeometry(cabW - 0.04, topH - 0.03);
      const badgeMat = new THREE.MeshStandardMaterial({ map: badgeTex, roughness: 0.35 });
      const badge = new THREE.Mesh(badgeGeo, badgeMat);
      badge.position.set(0, cabH - topH / 2, rackD / 2 + 0.004);
      rGroup.add(badge);

      const botBarGeo = new THREE.BoxGeometry(cabW, botH, cavD);
      const botBar = new THREE.Mesh(botBarGeo, matShell);
      botBar.position.set(0, botH / 2, rackD / 2 - cavD / 2);
      rGroup.add(botBar);

      const sideRimGeo = new THREE.BoxGeometry(wallT, bayH, cavD);
      const lRim = new THREE.Mesh(sideRimGeo, matShellEdge);
      lRim.position.set(-cabW / 2 + wallT / 2, botH + bayH / 2, rackD / 2 - cavD / 2);
      rGroup.add(lRim);
      const rRim = new THREE.Mesh(sideRimGeo, matShellEdge);
      rRim.position.set(cabW / 2 - wallT / 2, botH + bayH / 2, rackD / 2 - cavD / 2);
      rGroup.add(rRim);

      // Подсветка выбранной стойки голубой окантовкой (обновляется без пересборки сцены!)
      if (displayRacks.length > 1) {
        const tmpBox = new THREE.BoxGeometry(cabW + 0.03, cabH + 0.03, rackD + 0.03);
        const frameEdges = new THREE.EdgesGeometry(tmpBox);
        tmpBox.dispose();
        const frameMat = new THREE.LineBasicMaterial({ color: 0x0ea5e9 });
        const frameLine = new THREE.LineSegments(frameEdges, frameMat);
        frameLine.position.set(0, cabH / 2, 0);
        frameLine.visible = rack.rack_id === hoverStateRef.current.selectedRackId;
        rGroup.add(frameLine);
        selFrames.set(rack.rack_id, frameLine);
        disposables.push(frameEdges, frameMat);
      }

      // Тёмная задняя стенка полости + перфорированные рельсы EIA-310
      const cavBackGeo = new THREE.PlaneGeometry(bayW + 2 * railW, bayH);
      const cavBack = new THREE.Mesh(cavBackGeo, matCavity);
      cavBack.position.set(0, botH + bayH / 2, rackD / 2 - cavD + 0.005);
      rGroup.add(cavBack);

      const railTex = makeRailTexture(nU);
      const railGeo = new THREE.BoxGeometry(railW, bayH, 0.04);
      const railMat = new THREE.MeshStandardMaterial({ map: railTex, roughness: 0.55, metalness: 0.45 });
      const lRail = new THREE.Mesh(railGeo, railMat);
      lRail.position.set(-bayW / 2 - railW / 2, botH + bayH / 2, rackD / 2 - 0.06);
      rGroup.add(lRail);
      const rRail = new THREE.Mesh(railGeo, railMat);
      rRail.position.set(bayW / 2 + railW / 2, botH + bayH / 2, rackD / 2 - 0.06);
      rGroup.add(rRail);

      disposables.push(
        backGeo, leftSideGeo, topBarGeo, badgeTex, badgeGeo, badgeMat,
        botBarGeo, sideRimGeo, cavBackGeo, railTex, railGeo, railMat
      );

      // Устройства
      const occupiedDevices = rack.devices.filter(
        (d) => !d.is_blank || rack.slots.some((s) => s.u === d.u_start && s.status !== 'free')
      );
      const layouts = computeDeviceLayouts(occupiedDevices, rack.corners);
      const frontZ = rackD / 2 - 0.07;

      occupiedDevices.forEach((d) => {
        const lay = layouts[d.id] || { leftPct: 0, widthPct: 100, isSplit: false };
        const dw = Math.max(0.18, (bayW * lay.widthPct) / 100 - 0.025);
        const dh = Math.max(0.05, d.u_height * uH - 0.015);
        const cx = -bayW / 2 + (bayW * (lay.leftPct + lay.widthPct / 2)) / 100;
        const cy = botH + (d.u_start - 1 + d.u_height / 2) * uH;
        const dd = 0.22;

        const faceTex = makeFaceplateTexture(d, lay.isSplit);
        const sideMat = new THREE.MeshStandardMaterial({
          color: d.is_blank ? 0x94a3b8 : 0x334155,
          roughness: 0.45,
          metalness: 0.45,
        });
        const faceMat = new THREE.MeshStandardMaterial({
          map: faceTex,
          roughness: 0.36,
          metalness: 0.32,
          emissive: new THREE.Color(0x0ea5e9),
          emissiveIntensity: 0,
        });
        const dGeo = new THREE.BoxGeometry(dw, dh, dd);
        const dMesh = new THREE.Mesh(dGeo, [sideMat, sideMat, sideMat, sideMat, faceMat, sideMat]);
        const restZ = frontZ - dd / 2 + 0.065;
        dMesh.position.set(cx, cy, restZ);
        dMesh.castShadow = true;

        const typeRu = getDeviceTypeLabel(d);
        const wStr = d.estimated_power_w != null ? ` · ${Math.round(d.estimated_power_w)} Вт` : '';
        const kgStr = d.estimated_weight_kg != null ? ` · ${d.estimated_weight_kg} кг` : '';
        const tip = `${d.id} · ${typeRu} · ${d.u_height}U (${d.nominal_height_mm ?? d.height_mm} мм) · ${
          d.u_start === d.u_end ? `U${d.u_start}` : `U${d.u_start}–U${d.u_end}`
        }${wStr}${kgStr}`;

        dMesh.userData = { kind: 'device', rackId: rack.rack_id, deviceId: d.id, tip };
        pickables.push(dMesh);
        devAnimItems.push({ mesh: dMesh, faceMat, restZ, rackId: rack.rack_id, deviceId: d.id });
        rGroup.add(dMesh);
        disposables.push(faceTex, sideMat, faceMat, dGeo);
      });

      // Свободные окна (пульсирующий полупрозрачный голубой объём)
      const freeBlocks = buildFreeBlocks(rack, viewMode);
      freeBlocks.forEach((b, bIdx) => {
        const span = b.uEnd - b.uStart + 1;
        const fh = Math.max(0.05, span * uH - 0.015);
        const cy = botH + (b.uStart - 1 + span / 2) * uH;
        const color = b.kind === 'free-2u' ? 0x0ea5e9 : b.kind === 'free-1u' ? 0x38bdf8 : 0x7dd3fc;
        const baseOp = b.kind === 'free-2u' ? 0.50 : b.kind === 'free-1u' ? 0.34 : 0.16;

        const fGeo = new THREE.BoxGeometry(bayW - 0.03, fh, 0.14);
        const fMat = new THREE.MeshStandardMaterial({
          color,
          transparent: true,
          opacity: baseOp,
          emissive: color,
          emissiveIntensity: b.kind === 'free-muted' ? 0.08 : 0.38,
          roughness: 0.25,
        });
        const fMesh = new THREE.Mesh(fGeo, fMat);
        fMesh.position.set(0, cy, frontZ - 0.02);
        fMesh.userData = { kind: 'free', rackId: rack.rack_id, uStart: b.uStart, uEnd: b.uEnd, tip: b.text };
        pickables.push(fMesh);
        rGroup.add(fMesh);

        const eGeo = new THREE.EdgesGeometry(fGeo);
        const eMat = new THREE.LineBasicMaterial({ color: 0x0284c7, transparent: true, opacity: 0.85 });
        const edges = new THREE.LineSegments(eGeo, eMat);
        fMesh.add(edges);

        freePulseItems.push({
          mat: fMat,
          baseOp,
          baseEm: b.kind === 'free-muted' ? 0.08 : 0.38,
          phase: bIdx * 0.7,
          rackId: rack.rack_id,
          uStart: b.uStart,
          uEnd: b.uEnd,
          muted: b.kind === 'free-muted',
        });
        disposables.push(fGeo, fMat, eGeo, eMat);
      });

      // Подозрительные (suspect) и конфликтующие слоты
      rack.slots
        .filter((s) => s.status === 'suspect' || s.status === 'conflict')
        .forEach((s) => {
          const isConf = s.status === 'conflict';
        const sGeo = new THREE.BoxGeometry(bayW - 0.02, Math.max(0.05, uH - 0.015), isConf ? 0.02 : 0.14);
        const sMat = new THREE.MeshStandardMaterial({
          map: isConf ? confTex : susTex,
          transparent: true,
          opacity: isConf ? 0.62 : 0.80,
          depthWrite: !isConf,
          roughness: 0.45,
        });
        const sMesh = new THREE.Mesh(sGeo, sMat);
        // Конфликтную ленту выносим чуть вперёд перед лицевой панелью (без z-fighting)
        sMesh.position.set(0, botH + (s.u - 0.5) * uH, isConf ? frontZ + 0.088 : frontZ - 0.01);
        sMesh.userData = {
          kind: s.status,
          rackId: rack.rack_id,
          tip: isConf
            ? `U${s.u} · перекрытие (${s.device_ids.join(', ')})`
            : `U${s.u} · возможно занято (проверьте в таблице или режиме «Детальная»)`,
        };
        pickables.push(sMesh);
        rGroup.add(sMesh);
        disposables.push(sGeo, sMat);
        });
    });

    // Камера и OrbitControls — вычисляем дистанцию по вертикальному и горизонтальному FOV с запасом 20%
    const fovDeg = 35;
    const aspect = width / height;
    const vHalf = Math.tan(((fovDeg / 2) * Math.PI) / 180);
    const totalSpanW = displayRacks.length * spacing;
    const distV = (maxCabH * 0.66) / vHalf;
    const distH = (totalSpanW * 0.62) / (vHalf * Math.max(0.9, aspect));
    const dist = Math.max(5.2, distV, distH) * (isFocused ? 0.96 : 1.0);
    const targetY = maxCabH * 0.50;

    const camera = new THREE.PerspectiveCamera(fovDeg, aspect, 0.1, 100);
    camera.position.set(dist * (isFocused ? 0.24 : 0.34), targetY + dist * 0.11, dist * 0.96);

    const controls = new OrbitControls(camera, renderer.domElement);
    controls.target.set(0, targetY, 0);
    controls.enableDamping = true;
    controls.dampingFactor = 0.07;
    controls.minDistance = 2.0;
    controls.maxDistance = 26.0;
    controls.maxPolarAngle = Math.PI * 0.53;
    controls.update();

    const raycaster = new THREE.Raycaster();
    const pointer = new THREE.Vector2();
    let downPt = { x: 0, y: 0 };
    let localHoverDev = null;

    const handleMove = (ev) => {
      const rect = renderer.domElement.getBoundingClientRect();
      pointer.x = ((ev.clientX - rect.left) / rect.width) * 2 - 1;
      pointer.y = -((ev.clientY - rect.top) / rect.height) * 2 + 1;
      raycaster.setFromCamera(pointer, camera);
      const hits = raycaster.intersectObjects(pickables, false);
      if (hits.length > 0) {
        const hit = hits[0].object.userData;
        renderer.domElement.style.cursor = 'pointer';
        if (hit.tip) callbacksRef.current.onTooltip?.({ x: ev.clientX, y: ev.clientY, text: hit.tip });
        if (hit.kind === 'device') {
          if (localHoverDev !== hit.deviceId) {
            localHoverDev = hit.deviceId;
            callbacksRef.current.onHoverDevice?.(hit.deviceId);
          }
        } else if (localHoverDev !== null) {
          localHoverDev = null;
          callbacksRef.current.onHoverDevice?.(null);
        }
      } else {
        renderer.domElement.style.cursor = 'grab';
        callbacksRef.current.onTooltip?.(null);
        if (localHoverDev !== null) {
          localHoverDev = null;
          callbacksRef.current.onHoverDevice?.(null);
        }
      }
    };

    const handleDown = (ev) => {
      downPt = { x: ev.clientX, y: ev.clientY };
    };

    const handleUp = (ev) => {
      if (Math.hypot(ev.clientX - downPt.x, ev.clientY - downPt.y) > 6) return;
      const rect = renderer.domElement.getBoundingClientRect();
      pointer.x = ((ev.clientX - rect.left) / rect.width) * 2 - 1;
      pointer.y = -((ev.clientY - rect.top) / rect.height) * 2 + 1;
      raycaster.setFromCamera(pointer, camera);
      const hits = raycaster.intersectObjects(pickables, false);
      if (hits.length > 0 && hits[0].object.userData.rackId) {
        callbacksRef.current.onSelectRack?.(hits[0].object.userData.rackId);
      }
    };

    const handleLeave = () => {
      callbacksRef.current.onTooltip?.(null);
      if (localHoverDev !== null) {
        localHoverDev = null;
        callbacksRef.current.onHoverDevice?.(null);
      }
    };

    renderer.domElement.addEventListener('pointermove', handleMove);
    renderer.domElement.addEventListener('pointerdown', handleDown);
    renderer.domElement.addEventListener('pointerup', handleUp);
    renderer.domElement.addEventListener('pointerleave', handleLeave);

    const resizeObserver = new ResizeObserver(() => {
      const nw = Math.max(200, host.clientWidth);
      const nh = Math.max(300, host.clientHeight);
      camera.aspect = nw / nh;
      camera.updateProjectionMatrix();
      renderer.setSize(nw, nh);
    });
    resizeObserver.observe(host);

    let rafId = 0;
    const clock = new THREE.Clock();
    const animate = () => {
      rafId = requestAnimationFrame(animate);
      const t = clock.getElapsedTime();
      const { hoveredDeviceId: hDev, hoveredWindow: hWin, selectedRackId: sRack } = hoverStateRef.current;

      devAnimItems.forEach((item) => {
        const active = hDev === item.deviceId && (displayRacks.length === 1 || item.rackId === sRack);
        const targetZ = item.restZ + (active ? 0.14 : 0);
        item.mesh.position.z += (targetZ - item.mesh.position.z) * 0.18;
        const targetEm = active ? 0.28 : 0.0;
        item.faceMat.emissiveIntensity += (targetEm - item.faceMat.emissiveIntensity) * 0.2;
      });

      freePulseItems.forEach((p) => {
        const inWin =
          hWin &&
          (displayRacks.length === 1 || p.rackId === sRack) &&
          p.uStart <= hWin.u_end &&
          p.uEnd >= hWin.u_start;
        if (inWin) {
          p.mat.opacity = 0.85;
          p.mat.emissiveIntensity = 0.9;
        } else if (p.muted) {
          p.mat.opacity = p.baseOp;
          p.mat.emissiveIntensity = p.baseEm;
        } else {
          const wave = 0.5 + 0.5 * Math.sin(t * 2.2 + p.phase);
          p.mat.opacity = p.baseOp + wave * 0.18;
          p.mat.emissiveIntensity = p.baseEm + wave * 0.26;
        }
      });

      controls.update();
      renderer.render(scene, camera);
    };
    animate();

    return () => {
      cancelAnimationFrame(rafId);
      resizeObserver.disconnect();
      renderer.domElement.removeEventListener('pointermove', handleMove);
      renderer.domElement.removeEventListener('pointerdown', handleDown);
      renderer.domElement.removeEventListener('pointerup', handleUp);
      renderer.domElement.removeEventListener('pointerleave', handleLeave);
      controls.dispose();
      disposables.forEach((d) => d.dispose?.());
      selFrames.clear();
      renderer.dispose();
    };
  }, [racks, focusedRackId, viewMode, resetSignal]);

  if (webglError) {
    return (
      <div className="webgl-fallback">
        <div>{webglError}</div>
      </div>
    );
  }

  return <div ref={hostRef} className="webgl-stage-canvas" />;
}
