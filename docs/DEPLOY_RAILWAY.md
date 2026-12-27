# Деплой «СтойкаСкан» на Railway

Проект упакован в один сервис: FastAPI раздаёт и REST API (`/api/*`, `/docs`), и собранный React-фронтенд (`frontend/dist`) с одного домена и динамического порта `$PORT`.

## Активная модель: `Hybrid YOLO26m-mc + YOLO26n-v3`

- По сравнению на замороженной тестовой выборке (**63 реальных фото**) **`YOLO26m-mc`** (11 классов) обошла `YOLO26s-mc`:
  - 11-классовый `mAP50`: **`0.447` vs `0.416`**, `mAP50-95`: **`0.287` vs `0.270`**, `P`: **`0.584` vs `0.507`** (`storage_unit`: `0.665` vs `0.370`, `psu`: `0.344` vs `0.168`).
  - Гибрид с `aux_recall.pt` (`YOLO26n-v3`, 1 класс): **`F1 = 0.8475` vs `0.8369`**, **`FP = 91` vs `107`**, `dup = 4`, `mIoU = 0.8310`, `MAE_h = 7.23 px`, типизация **`82.4%`**.
- **Размер продакшен-весов:** `best.pt` (`44 063 001` байт / `42,02 МиБ`) + `aux_recall.pt` (`5 489 861` байт / `5,24 МиБ`) = **`49 552 862` байт (`47,26 МиБ` / `49,55 МБ` десят.)** — свободно проходит лимит GitHub 100 МБ на файл.
- **CPU-задержка на Railway:** медиана **`629,6 мс`** на фото для основной модели `YOLO26m-mc` (с учётом вспомогательной `aux_recall.pt` — около `0,7–0,9 с`). Если понадобится ультра-лёгкий режим (`~230 мс`), достаточно заменить `ml/weights/best.pt` на резервные веса `YOLO26s-mc`.

## Пошаговый запуск на Railway

1. Убедитесь, что в репозитории присутствуют оба файла весов: `ml/weights/best.pt` и `ml/weights/aux_recall.pt` (в `.gitignore` уже прописаны исключения `!ml/weights/best.pt` и `!ml/weights/aux_recall.pt`, датасеты и прочие веса исключены).
2. На [railway.app](https://railway.app) нажмите **New Project → Deploy from GitHub repo** и выберите репозиторий.
3. Railway автоматически подхватит `railway.json` и multi-stage `Dockerfile` (сборка `Vite` в `node:20-alpine` + `python:3.12-slim` с CPU-only PyTorch).
4. Дождитесь зелёного healthcheck на `/api/health` (таймаут `180 с`) и перейдите на выданный домен `https://<service>.up.railway.app` (Swagger API — `/docs`).

## Переменные окружения (опционально)

| Переменная | По умолчанию | Описание |
|---|---|---|
| `RACKSCAN_ENABLE_HYBRID` | `1` | `1` — гибрид `YOLO26m-mc` + `YOLO26n-v3`, `0` — только `best.pt` |
| `RACKSCAN_AGNOSTIC_NMS` | `1` | Подавление межклассовых дублей на одном устройстве |
| `RACKSCAN_IMGSZ` | `960` | Размер входа модели |
| `RACKSCAN_NMS_IOU` | `0.45` | Порог NMS IoU |
| `RACKSCAN_ENABLE_WBF` | `0` | `0` для гибридного режима, `1` только если обе модели 1-классовые |
| `RACKSCAN_ARCH` | авто | Принудительный тег архитектуры (`yolo26m`, `yolo26s`, `yolo26n`) |

## Локальная проверка production-режима

```powershell
cd frontend
npm ci
npm run build
cd ..\backend
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

После сборки сайт открывается напрямую на `http://127.0.0.1:8000/` (точно так же, как на Railway), документация API — на `http://127.0.0.1:8000/docs`.
