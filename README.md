<p align="center">
  <img src="docs/assets/banner.png" alt="СтойкаСкан — аудит 19″ серверных стоек" width="100%" />
</p>

<p align="center">
  <img src="https://img.shields.io/badge/Python-3.12-3776AB?style=for-the-badge&logo=python&logoColor=white" alt="Python 3.12" />
  <img src="https://img.shields.io/badge/FastAPI-0.143-009688?style=for-the-badge&logo=fastapi&logoColor=white" alt="FastAPI" />
  <img src="https://img.shields.io/badge/React-18.3-61DAFB?style=for-the-badge&logo=react&logoColor=111" alt="React 18" />
  <img src="https://img.shields.io/badge/Three.js-WebGL_3D-000000?style=for-the-badge&logo=three.js&logoColor=white" alt="Three.js" />
  <img src="https://img.shields.io/badge/YOLO26M-Hybrid_11_кл.-0284C7?style=for-the-badge" alt="YOLO26M Hybrid" />
  <img src="https://img.shields.io/badge/Deploy-Railway_Docker-0B0D0E?style=for-the-badge&logo=railway&logoColor=white" alt="Railway Docker" />
</p>

<p align="center">
  <b>Веб-приложение для автоматического аудита 19-дюймовых серверных стоек по обычным фотографиям — без линеек, листов А4 и внешних меток.</b><br/>
  Встроенный эталон мирового стандарта <b>EIA-310 / IEC 60297</b> (<code>482,6 мм</code> · <code>1U = 44,45 мм</code>), гибридный детектор <b>YOLO26M + YOLO26N</b> и интерактивная <b>3D-сцена</b>.
</p>

<p align="center">
  <a href="#-возможности">Возможности</a> ·
  <a href="#-демонстрация-интерфейса">Скриншоты</a> ·
  <a href="#-качество-и-бенчмарки">Бенчмарки</a> ·
  <a href="#-архитектура">Архитектура</a> ·
  <a href="#-деплой-на-railway">Railway</a> ·
  <a href="#-локальный-запуск">Запуск</a> ·
  <a href="#-rest-api">REST API</a>
</p>

---

<p align="center">
  <img src="docs/assets/hero-webgl-row.png" alt="Ряд из трёх серверных стоек (16U, 17U, 20U) в WebGL 3D" width="100%" />
  <br/>
  <sub><i>Пакетная загрузка трёх реальных стоек (16U, 17U, 20U) в интерактивном режиме WebGL 3D — свободные окна под 1U и 2U подсвечиваются голубым.</i></sub>
</p>

## 💡 Зачем это нужно

Обычная нейросеть лишь рисует рамки вокруг объектов. **«СтойкаСкан»** сразу превращает фотографию в готовые инженерные данные для сисадмина, ЦОД или интегратора:

- **Измерения без внешних эталонов** — любая 19″ стойка соответствует стандарту **EIA-310 / IEC 60297**:
  - ширина лицевой панели с крепёжными «ушами»: **`482,6 мм`**;
  - шаг центров отверстий: **`465,1 мм`**;
  - чистый монтажный проём: **`450,0 мм`**;
  - высота одного юнита (`1U`): **`44,45 мм`**.
- **Выравнивание перспективы (гомография `H`)** — наклонное фото распрямляется в единую метрическую сетку `2,0 px/мм`, а ручной ввод диапазона слотов (`U4–U6`) проецируется обратно через **`H⁻¹`** без дрейфа `±1U`.
- **Автоопределение высоты стойки в `U`** — по трём признакам: пропорциям `H/W`, регулярной сетке `1U` по устройствам и спектру FFT перфорации направляющих.
- **Ответ на главный вопрос закупки** — *«влезет ли новый 2U-сервер или остались только разрозненные окна по 1U?»* + калькулятор смешанной раскладки (`N × 2U + M × 1U`).

---

## ✨ Возможности

| Раздел | Что умеет сервис |
|---|---|
| **Детекция (11 классов)** | Гибридная связка `YOLO26m-mc` (`best.pt`) + `YOLO26n-v3` (`aux_recall.pt`): распознаёт `switch`, `patch_panel`, `closed_unit`, `server`, `storage_unit`, `ups`, `pdu`, `psu`, `router`, `gateway`, `firewall` и общий `device`. |
| **Подавление ошибок** | `agnostic_nms=True` (без межклассовых дублей) и `suppress_container_boxes` v2 (убирает гигантские ложные рамки на стенках/дверцах шкафа, не затрагивая вертикальные блейды/NAS). |
| **Аудит слотов и окон** | Статусы `Занято`, `Свободно`, `Заглушка` (переключаемое поведение), `Возможно занято` (защита от ложной пустоты на полках с ПК/кабелями) и `Перекрытие`. |
| **Питание и масса** | Типовые оценки `Вт`, `BTU/ч` и `кг` отдельно для каждого из 11 классов, с ручным переопределением и контролем лимитов стойки (`%` утилизации и остаток). |
| **3 режима 3D-вида** | **`WebGL 3D`** (Three.js + OrbitControls, плавный налёт к стойке при клике, фасады под каждый класс) · **`Детальная`** (лёгкий SVG) · **`Классика`** (первая схема). |
| **Живой редактор** | Перетаскивание 4 углов гомографии, **8-точечное изменение размера рамок**, добавление/удаление блоков, авто-обмен `От > До`, защита от случайных `0 px`-кликов. |
| **Пакетный режим и история** | До **12 фото** за раз, общий планировщик закупки по всему ряду (`FleetPlanner`), **история «До / После»** со сравнением снимков, автосохранение в `localStorage`. |
| **Экспорт** | `JSON`, `CSV` (с типами, мощностью и массой, безопасный `Content-Disposition`) и **многостоечный PDF-паспорт** (`@media print`). |

---

## 🖼 Демонстрация интерфейса

<table>
  <tr>
    <td width="50%" align="center">
      <img src="docs/assets/focus-detailed.png" alt="Стойка 16U в векторном режиме Детальная" /><br/>
      <sub><b>Фокус 16U · режим «Детальная» (SVG)</b> — мгновенная схема с подсветкой 1U/2U окон и сомнительного слота <code>U6?</code></sub>
    </td>
    <td width="50%" align="center">
      <img src="docs/assets/inspector-devices.png" alt="Инспектор: фото с рамками и таблица устройств" /><br/>
      <sub><b>Инспектор «Фото + Устройства»</b> — 8-точечное выделение блока, цветные бейджи классов, <code>Вт / кг</code> и переключатель заглушек</sub>
    </td>
  </tr>
  <tr>
    <td width="50%" align="center">
      <img src="docs/assets/windows-history.png" alt="Вкладка Окна и история До/После" /><br/>
      <sub><b>Вкладка «Окна» + история «До / После»</b> — калькулятор <code>2U + 1U</code>, проверка <code>U6?</code> и сохранение снимков</sub>
    </td>
    <td width="50%" align="center">
      <img src="docs/assets/detection-16u.jpg" width="46%" alt="Детекция 16U" />
      <img src="docs/assets/detection-17u.jpg" width="48%" alt="Детекция 17U" /><br/>
      <sub><b>Примеры работы гибридного детектора</b> — реальные фото тестовой выборки (<code>16U</code> и <code>17U</code>, 0 конфликтов)</sub>
    </td>
  </tr>
</table>

---

## 📊 Качество и бенчмарки

Все модели оценивались на одной и той же **замороженной тестовой выборке из 63 реальных фотографий** (контроль отсутствия утечек из `train` по `MD5` и перцептивному `dHash`).

### Эволюция детектора (`test`, 63 фото, class-agnostic)

| Модель / режим | `conf` | TP | FP | FN | dup | P | R | F1 | mIoU | `MAE_w / MAE_h` | Типиз. |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `v1` (`YOLO26n`, 640) | `0.25` | 510 | 124 | 64 | — | 0.8535 | 0.8432 | — | — | `18.95 / 9.00` | `0%` |
| `v2` (`YOLO26n`, 960) | `0.25` | 491 | 126 | 83 | — | 0.8824 | 0.8108 | — | — | `17.91 / 8.95` | `0%` |
| `v3` (`YOLO26n`, 960) | `0.35` | 488 | 105 | 86 | 16 | 0.8229 | 0.8502 | 0.8363 | 0.8237 | `19.40 / 8.03` | `0%` |
| `v3 + v4` WBF (1 класс) | `0.35` | 496 | 91 | 78 | 15\* | 0.8450 | 0.8641 | 0.8544 | 0.8258 | `18.38 / 7.74` | `0%` |
| `YOLO26s-mc` (соло, 11 кл.) | `0.35` | 376 | 75 | 198 | 1 | 0.8337 | 0.6551 | 0.7337 | 0.8334 | `16.93 / 5.84` | `100%` |
| `Hybrid YOLO26s-mc + n-v3` | `0.35` | 490 | 107 | 84 | 3 | 0.8208 | 0.8537 | 0.8369 | 0.8311 | `18.26 / 6.85` | `89.4%` |
| `YOLO26m-mc` (соло, 11 кл.) | `0.35` | 335 | 48 | 239 | 1 | 0.8747 | 0.5836 | 0.7001 | 0.8351 | `17.56 / 5.49` | `100%` |
| **`Hybrid YOLO26m-mc + n-v3` ★** | **`0.35`** | **489** | **91** | **85** | **4** | **0.8431** | **0.8519** | **0.8475** | **0.8310** | **`18.81 / 7.23`** | **`82.4%`** |

<sub>\* Для `v3 + v4` число `15` — метрика `dup_pairs_iou_030` (перекрытия пар рамок при `IoU ≥ 0.30`); для остальных строк с `conf=0.35` — повторные попадания в уже сопоставленный GT (`IoU ≥ 0.50`).</sub>

<details>
<summary><b>Поклассовое сравнение YOLO26s-mc vs YOLO26m-mc (11 классов, mAP50: 0.4164 → 0.4470)</b></summary>

| Класс | `YOLO26s-mc` AP50 | `YOLO26m-mc` AP50 | Δ AP50 |
|---|---:|---:|---:|
| `ups` | 0.7674 | 0.7346 | −0.033 |
| `storage_unit` | 0.3699 | **0.6648** | **+0.295** |
| `patch_panel` | 0.6728 | 0.6405 | −0.032 |
| `closed_unit` | 0.7041 | 0.6374 | −0.067 |
| `switch` | 0.6160 | 0.6079 | −0.008 |
| `pdu` | 0.5562 | 0.4929 | −0.063 |
| `psu` | 0.1683 | **0.3443** | **+0.176** |
| `gateway` | 0.2301 | 0.2452 | +0.015 |
| `server` | 0.2409 | 0.2429 | +0.002 |
| `router` | 0.1177 | **0.1566** | **+0.039** |
| `firewall` | 0.1366 | 0.1499 | +0.013 |
| **Среднее (mAP50)** | **0.4164** | **0.4470** | **+0.031** |

- **Веса в репозитории:** `best.pt` (`42.02 МиБ`) + `aux_recall.pt` (`5.24 МиБ`) = **`47.26 МиБ`** (`49.55 МБ` десят.).
- **Скорость:** `629.6 мс` медиана на CPU (основная модель `YOLO26m-mc`), `113 мс` медиана полного запроса на RTX 4050.
- **Границы обучения:** `960 px`, `batch=2`, `AdamW`, `cos_lr`, `box=12.0`, отключённые `degrees/shear/perspective/flipud` (чтобы не раздувать высоту `1U`-рамок с пропорцией `~11:1`), ранняя остановка на эпохе `77` (лучшая по fitness — эпоха `42`, пик `mAP50` на `val` — `39`).

</details>

<p align="center">
  <img src="docs/assets/evolution-metrics.png" width="49%" alt="Эволюция MAE_h и дублей" />
  <img src="docs/assets/compare-ap50.png" width="49%" alt="Сравнение AP50 по 11 классам" />
</p>
<p align="center">
  <img src="docs/assets/yolo26m-results.png" width="98%" alt="Кривые обучения YOLO26m-mc" />
</p>

---

## 🏗 Архитектура

```mermaid
flowchart LR
    U["Браузер · React 18 + Vite<br/>Three.js WebGL 3D / SVG"] -->|"/api/* (same-origin)"| A["FastAPI 0.143<br/>Pydantic 2.13 · Validation"]
    A --> D["RackDetector<br/>YOLO26m-mc + YOLO26n-v3<br/>agnostic_nms + suppress v2"]
    D --> G["EIA-310 Geometry<br/>Гомография H / H⁻¹ · FFT<br/>Упаковка 1U–4U · Вт / кг"]
    G --> A
    A --> U
```

```text
├── Dockerfile                 # Multi-stage сборка: node:20-alpine → python:3.12-slim (CPU PyTorch)
├── railway.json               # Конфиг Railway (healthcheck: /api/health)
├── backend/
│   ├── requirements-prod.txt  # Минимальные production-зависимости
│   ├── app/
│   │   ├── constants.py       # Константы EIA-310 и метаданные 11 классов (Вт/кг на 1U)
│   │   ├── schemas.py         # Pydantic-схемы запросов и ответов
│   │   ├── detector.py        # Гибридное слияние и suppress_container_boxes v2
│   │   ├── geometry.py        # Гомография H / H⁻¹, автовысота, упаковка окон
│   │   ├── samples.py         # Встроенные демо-стойки
│   │   └── main.py            # REST API (/api/*, /docs) + раздача SPA frontend/dist
│   └── tests/test_geometry.py # 13 pytest-тестов геометрии и упаковки
├── frontend/                  # React 18 + Vite 6 + Three.js 0.188
│   └── src/components/        # WebGLRack3D, Detailed/ClassicPseudo3DRack, ImageOverlay, SlotTable…
├── ml/
│   ├── weights/               # Только production-веса: best.pt + aux_recall.pt (47.26 МиБ)
│   ├── build_mc_dataset.py    # Сборка 11-классового датасета (Copy-Paste + MD5/dHash)
│   ├── train.py               # Дообучение YOLO26
│   └── eval_compare_sm.py     # Честное сравнение YOLO26s-mc vs YOLO26m-mc + CPU бенчмарк
└── docs/
    ├── DEPLOY_RAILWAY.md      # Инструкция по деплою на Railway
    ├── ANNOTATION_GUIDE.md    # Правила разметки данных
    └── assets/                # Скриншоты и графики для README
```

---

## 🚀 Деплой на Railway

Проект полностью готов к развёртыванию в **один контейнер** (фронтенд, API и Swagger `/docs` отдаются с одного домена на динамическом `$PORT`):

1. Создайте проект на [railway.app](https://railway.app): **New Project → Deploy from GitHub repo**.
2. Выберите этот репозиторий — Railway автоматически использует `railway.json` и multi-stage `Dockerfile`.
3. Дождитесь зелёного healthcheck на `/api/health` (таймаут `180 с`) и откройте выданный URL `https://<service>.up.railway.app` (API-документация — `/docs`).

Подробная инструкция и переменные окружения (`RACKSCAN_ENABLE_HYBRID`, `RACKSCAN_AGNOSTIC_NMS`, `RACKSCAN_IMGSZ`, `RACKSCAN_NMS_IOU`) описаны в [docs/DEPLOY_RAILWAY.md](docs/DEPLOY_RAILWAY.md).

---

## 💻 Локальный запуск

### Production-режим (как на Railway)
```bash
cd frontend
npm ci && npm run build
cd ../backend
pip install -r requirements-prod.txt
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```
Открыть: `http://127.0.0.1:8000/` · Swagger UI: `http://127.0.0.1:8000/docs`

### Режим разработки (hot reload)
```bash
# Терминал 1 — backend
cd backend && python -m uvicorn app.main:app --reload --port 8000

# Терминал 2 — frontend
cd frontend && npm install && npm run dev
```

### Тестирование
```bash
pytest backend/tests/test_geometry.py -q
```
Результаты последних проверок: **`13 passed` (pytest)** · **`13/13` edge API (`413`, `400`, CSV)** · **`9/9` deep edge** · **стресс-тест на 63 реальных фото: `0` падений** · **браузерный E2E: `0` ошибок в консоли**.

---

## 🔌 REST API

| Метод | Эндпоинт | Назначение |
|---|---|---|
| `GET` | `/api/health` | Статус сервера, тег модели (`yolo26m`) и пути активных весов |
| `POST` | `/api/reload-model` | Горячая перезагрузка весов без рестарта процесса |
| `GET` | `/api/presets` | Константы EIA-310 и списки стандартных высот (`6U..47U`) |
| `GET` | `/api/samples` | Список встроенных демо-стоек |
| `POST` | `/api/samples/{sample_id}/analyze` | Анализ встроенного образца |
| `POST` | `/api/analyze` | Загрузка и анализ одного фото (`multipart/form-data`, до `25 МБ`) |
| `POST` | `/api/analyze-batch` | Пакетный анализ до **12 фотографий** |
| `POST` | `/api/recalculate` | Мгновенный пересчёт после правки углов, рамок, `H⁻¹` или лимитов |
| `POST` | `/api/export/csv` | Экспорт отчёта в CSV (с колонками типа, мощности и массы) |

---

## 📚 Данные и источники

- Стандарт монтажных конструкций: **ANSI/EIA-310-E / IEC 60297-3-100**.
- Детектор и базовые веса: [Ultralytics YOLO26](https://docs.ultralytics.com/) (`ultralytics 8.4.251`, `torch 2.14.1`).
- Основной набор изображений для обучения: [`rack_devices` v1](https://app.roboflow.com/-tqbdi/rack_devices-4f4g4-ook10/1) (`424` реальных фото, лицензия `CC BY 4.0`, плюс `200` синтетических Copy-Paste стоек строго в `train`).
- В разработке (фронтенд, часть кода бэкенда, подбор гиперпараметров и поиск датасетов) использовался ИИ-ассистент; тестирование и проверка результатов выполнены автором.
