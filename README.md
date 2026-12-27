<p align="center">
  <img src="docs/assets/banner.png" alt="СтойкаСкан — аудит 19-дюймовых серверных стоек" width="100%" />
</p>

<p align="center">
  <img src="https://img.shields.io/badge/Python-3.12-1e293b?style=flat-square" alt="Python 3.12" />
  <img src="https://img.shields.io/badge/FastAPI-0.143-1e293b?style=flat-square" alt="FastAPI 0.143" />
  <img src="https://img.shields.io/badge/React-18.3-1e293b?style=flat-square" alt="React 18.3" />
  <img src="https://img.shields.io/badge/Three.js-0.188-1e293b?style=flat-square" alt="Three.js 0.188" />
  <img src="https://img.shields.io/badge/YOLO26M-11_classes-0369a1?style=flat-square" alt="YOLO26M 11 classes" />
  <img src="https://img.shields.io/badge/Deploy-Railway-334155?style=flat-square" alt="Railway" />
</p>

<p align="center">
  <a href="#возможности">Возможности</a> &nbsp;·&nbsp;
  <a href="#интерфейс">Интерфейс</a> &nbsp;·&nbsp;
  <a href="#качество-модели">Качество модели</a> &nbsp;·&nbsp;
  <a href="#архитектура">Архитектура</a> &nbsp;·&nbsp;
  <a href="#деплой-на-railway">Railway</a> &nbsp;·&nbsp;
  <a href="#локальный-запуск">Локальный запуск</a> &nbsp;·&nbsp;
  <a href="#rest-api">REST API</a>
</p>

---

**СтойкаСкан** (`RackScan`) — веб-сервис для аудита 19-дюймовых серверных и телекоммуникационных стоек по обычным фотографиям. Программа находит смонтированное оборудование, определяет его тип и высоту в юнитах и миллиметрах, ищет непрерывные свободные окна под модули `1U–4U`, оценивает питание и массу, а также строит интерактивную 3D-модель каждой стойки.

Внешние эталоны (линейки, листы А4, маркеры) не нужны — масштаб вычисляется по мировому стандарту **EIA-310 / IEC 60297**:

- ширина лицевой панели (19″): `482,6 мм`;
- шаг крепёжных отверстий: `465,1 мм`;
- чистый монтажный проём: `450,0 мм`;
- высота одного юнита (`1U`): `44,45 мм`.

<p align="center">
  <img src="docs/assets/hero-webgl-row.png" alt="Ряд из трёх стоек (16U, 17U, 20U) в WebGL 3D" width="100%" />
  <br/>
  <sub><i>Пакетная загрузка трёх реальных стоек (16U, 17U, 20U) в режиме WebGL 3D. Голубым отмечены свободные окна под 1U и 2U.</i></sub>
</p>

## Возможности

| Модуль | Описание |
|---|---|
| Детекция (11 классов) | Гибридная связка `YOLO26m-mc` (`best.pt`) и вспомогательной `YOLO26n-v3` (`aux_recall.pt`): различает `switch`, `patch_panel`, `closed_unit`, `server`, `storage_unit`, `ups`, `pdu`, `psu`, `router`, `gateway`, `firewall` и общий `device`. |
| Выравнивание перспективы | Распрямление наклонного фото по 4 углам монтажной зоны (`H`). Ручной диапазон слотов (`U4–U6`) проецируется обратно через `H⁻¹` без сдвига на `±1U`. |
| Автовысота стойки | Оценка полной высоты (`6U..47U`) по трём признакам: пропорции `H/W`, сетка `1U` по устройствам и спектр FFT перфорации направляющих. |
| Фильтрация ложных рамок | Классонезависимый NMS (`agnostic_nms=True`) и подавление больших ложных рамок на стенках/дверцах шкафа без потери вертикальных блейдов и NAS. |
| Свободные окна и упаковка | Статусы `Занято`, `Свободно`, `Заглушка`, `Возможно занято` и `Перекрытие`. Подсчёт максимума `1U/2U/3U/4U` и проверка смешанной раскладки (`N × 2U + M × 1U`). |
| Питание и масса | Справочные оценки `Вт`, `BTU/ч` и `кг` по типу оборудования с возможностью ручного переопределения и контроля лимитов стойки. |
| 3D-визуализация | Три режима: `WebGL 3D` (Three.js + OrbitControls, приближение по клику), `Детальная` (SVG) и `Классика`. |
| Редактор и отчёты | Правка 4 углов, изменение размера рамок за 8 точек, планировщик по нескольким стойкам, история «До / После», автосохранение в браузере, экспорт в `JSON`, `CSV` и печатный `PDF`. |

## Интерфейс

<table>
  <tr>
    <td width="50%" align="center">
      <img src="docs/assets/focus-detailed.png" alt="Стойка 16U в режиме Детальная" /><br/>
      <sub>Фокус на стойке 16U, векторный режим «Детальная» (SVG)</sub>
    </td>
    <td width="50%" align="center">
      <img src="docs/assets/inspector-devices.png" alt="Инспектор: фото и таблица устройств" /><br/>
      <sub>Фото с 8-точечной правкой рамок и таблица устройств с типами, Вт и кг</sub>
    </td>
  </tr>
  <tr>
    <td width="50%" align="center">
      <img src="docs/assets/windows-history.png" alt="Вкладка Окна и история До / После" /><br/>
      <sub>Вкладка «Окна», проверка слота <code>U6?</code> и история «До / После»</sub>
    </td>
    <td width="50%" align="center">
      <img src="docs/assets/detection-16u.jpg" width="46%" alt="Пример детекции 16U" />
      <img src="docs/assets/detection-17u.jpg" width="48%" alt="Пример детекции 17U" /><br/>
      <sub>Примеры работы детектора на реальных фото (16U и 17U, 0 конфликтов)</sub>
    </td>
  </tr>
</table>

## Качество модели

Все модели проверены на одной и той же замороженной тестовой выборке из **63 реальных фотографий** (контроль отсутствия дубликатов между `train`, `val` и `test` по `MD5` и `dHash`).

| Модель / режим | `conf` | TP | FP | FN | dup | P | R | F1 | mIoU | `MAE_w / MAE_h` | С типом |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `v1` (`YOLO26n`, 640) | `0.25` | 510 | 124 | 64 | — | 0.8535 | 0.8432 | — | — | `18.95 / 9.00` | `0%` |
| `v2` (`YOLO26n`, 960) | `0.25` | 491 | 126 | 83 | — | 0.8824 | 0.8108 | — | — | `17.91 / 8.95` | `0%` |
| `v3` (`YOLO26n`, 960) | `0.35` | 488 | 105 | 86 | 16 | 0.8229 | 0.8502 | 0.8363 | 0.8237 | `19.40 / 8.03` | `0%` |
| `v3 + v4` WBF (1 класс) | `0.35` | 496 | 91 | 78 | 15\* | 0.8450 | 0.8641 | 0.8544 | 0.8258 | `18.38 / 7.74` | `0%` |
| `YOLO26s-mc` (соло, 11 кл.) | `0.35` | 376 | 75 | 198 | 1 | 0.8337 | 0.6551 | 0.7337 | 0.8334 | `16.93 / 5.84` | `100%` |
| `Hybrid YOLO26s-mc + n-v3` | `0.35` | 490 | 107 | 84 | 3 | 0.8208 | 0.8537 | 0.8369 | 0.8311 | `18.26 / 6.85` | `89.4%` |
| `YOLO26m-mc` (соло, 11 кл.) | `0.35` | 335 | 48 | 239 | 1 | 0.8747 | 0.5836 | 0.7001 | 0.8351 | `17.56 / 5.49` | `100%` |
| **`Hybrid YOLO26m-mc + n-v3`** | **`0.35`** | **489** | **91** | **85** | **4** | **0.8431** | **0.8519** | **0.8475** | **0.8310** | **`18.81 / 7.23`** | **`82.4%`** |

<sub>\* Для `v3 + v4` дубли (`15`) посчитаны по перекрытию пар рамок (`IoU ≥ 0,30`); для остальных строк с `conf = 0.35` — как повторные попадания в уже найденный эталон (`IoU ≥ 0,50`).</sub>

<details>
<summary>Поклассовое сравнение YOLO26s-mc и YOLO26m-mc (mAP50: 0.4164 → 0.4470)</summary>

<br/>

| Класс | `YOLO26s-mc` AP50 | `YOLO26m-mc` AP50 | Разница |
|---|---:|---:|---:|
| `ups` | 0.7674 | 0.7346 | −0.033 |
| `storage_unit` | 0.3699 | 0.6648 | +0.295 |
| `patch_panel` | 0.6728 | 0.6405 | −0.032 |
| `closed_unit` | 0.7041 | 0.6374 | −0.067 |
| `switch` | 0.6160 | 0.6079 | −0.008 |
| `pdu` | 0.5562 | 0.4929 | −0.063 |
| `psu` | 0.1683 | 0.3443 | +0.176 |
| `gateway` | 0.2301 | 0.2452 | +0.015 |
| `server` | 0.2409 | 0.2429 | +0.002 |
| `router` | 0.1177 | 0.1566 | +0.039 |
| `firewall` | 0.1366 | 0.1499 | +0.013 |
| **Среднее (mAP50)** | **0.4164** | **0.4470** | **+0.031** |

- Веса в репозитории: `best.pt` (`42,02 МиБ`) + `aux_recall.pt` (`5,24 МиБ`) = `47,26 МиБ` (`49,55 МБ` десят.).
- Скорость: медиана `629,6 мс` на CPU (основная модель `YOLO26m-mc`) и `113 мс` на RTX 4050 (полный запрос).
- Основные параметры: `960 px`, `batch=2`, `AdamW`, `cos_lr`, `box=12.0`, `degrees=0`, `shear=0`, `perspective=0`, `flipud=0`, ранняя остановка на эпохе `77` (лучшая по fitness — эпоха `42`, пик `mAP50` на `val` — эпоха `39`).

</details>

<p align="center">
  <img src="docs/assets/evolution-metrics.png" width="49%" alt="Динамика MAE_h и числа дублей" />
  <img src="docs/assets/compare-ap50.png" width="49%" alt="Сравнение AP50 по 11 классам" />
</p>
<p align="center">
  <img src="docs/assets/yolo26m-results.png" width="98%" alt="Графики обучения YOLO26m-mc" />
</p>

## Архитектура

```mermaid
flowchart LR
    U["React 18 + Vite<br/>Three.js WebGL 3D / SVG"] -->|"/api/*"| A["FastAPI 0.143<br/>Pydantic 2.13"]
    A --> D["RackDetector<br/>YOLO26m-mc + YOLO26n-v3"]
    D --> G["EIA-310 Geometry<br/>H / H⁻¹ · FFT · окна 1U–4U"]
    G --> A
    A --> U
```

```text
Dockerfile                 # multi-stage: node:20-alpine → python:3.12-slim (CPU PyTorch)
railway.json               # конфиг Railway (healthcheck /api/health)
backend/
  requirements-prod.txt
  app/
    constants.py           # константы EIA-310 и коэффициенты Вт/кг для 11 классов
    schemas.py             # схемы запросов и ответов API
    detector.py            # гибридное слияние и фильтр больших ложных рамок
    geometry.py            # гомография H / H⁻¹, автовысота, расчёт окон
    samples.py             # встроенные демо-стойки
    main.py                # REST API и раздача frontend/dist
  tests/test_geometry.py   # 13 тестов геометрии и упаковки
frontend/                  # React 18 + Vite 6 + Three.js 0.188
ml/
  weights/                 # best.pt + aux_recall.pt (47,26 МиБ)
  build_mc_dataset.py      # сборка датасета (Copy-Paste + MD5/dHash)
  train.py                 # обучение YOLO26
  eval_compare_sm.py       # сравнение YOLO26s-mc и YOLO26m-mc
docs/
  DEPLOY_RAILWAY.md        # инструкция по деплою
  ANNOTATION_GUIDE.md      # правила разметки
  assets/                  # изображения для README
```

## Деплой на Railway

Проект собирается в один контейнер — интерфейс, REST API и Swagger `/docs` работают с одного домена на порту `$PORT`.

1. На [railway.app](https://railway.app) выберите **New Project → Deploy from GitHub repo** и подключите этот репозиторий.
2. Railway подхватит `railway.json` и `Dockerfile` автоматически.
3. После прохождения healthcheck `/api/health` откройте выданный URL `https://<service>.up.railway.app` (документация API — `/docs`).

Подробности и переменные окружения приведены в [docs/DEPLOY_RAILWAY.md](docs/DEPLOY_RAILWAY.md).

## Локальный запуск

Production-режим (как на Railway):

```bash
cd frontend
npm ci && npm run build
cd ../backend
pip install -r requirements-prod.txt
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

После запуска интерфейс доступен на `http://127.0.0.1:8000/`, Swagger UI — на `http://127.0.0.1:8000/docs`.

Проверка тестов:

```bash
pytest backend/tests/test_geometry.py -q
```

Проверенные результаты: `13 passed` (pytest), `13/13` edge API (`413`, `400`, CSV), `9/9` deep edge, стресс-тест на `63` реальных фото (`0` падений), E2E в браузере (`0` ошибок в консоли).

## REST API

| Метод | Путь | Назначение |
|---|---|---|
| `GET` | `/api/health` | Состояние сервера, тег модели и путь к весам |
| `POST` | `/api/reload-model` | Перезагрузка весов без рестарта процесса |
| `GET` | `/api/presets` | Константы EIA-310 и список высот `6U..47U` |
| `GET` | `/api/samples` | Каталог встроенных демо-стоек |
| `POST` | `/api/samples/{sample_id}/analyze` | Анализ встроенного образца |
| `POST` | `/api/analyze` | Анализ одного фото (`multipart/form-data`, до `25 МБ`) |
| `POST` | `/api/analyze-batch` | Пакетный анализ до 12 фото |
| `POST` | `/api/recalculate` | Пересчёт после правки углов, рамок, `H⁻¹` или лимитов |
| `POST` | `/api/export/csv` | Выгрузка отчёта в CSV |

## Данные и источники

- Стандарт монтажных конструкций: ANSI/EIA-310-E / IEC 60297-3-100.
- Модели и обучение: [Ultralytics YOLO26](https://docs.ultralytics.com/) (`ultralytics 8.4.251`, `torch 2.14.1`).
- Основной набор изображений: [`rack_devices` v1](https://app.roboflow.com/-tqbdi/rack_devices-4f4g4-ook10/1) (424 реальных фото, `CC BY 4.0`, плюс 200 синтетических Copy-Paste стоек в `train`).
- В разработке (фронтенд, часть кода бэкенда, подбор параметров обучения и поиск датасетов) использовался ИИ-ассистент; тестирование и проверка результатов выполнены автором.
