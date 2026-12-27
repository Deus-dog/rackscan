"""Скачивает открытые реальные фото 19-дюймовых стоек с Wikimedia Commons (CC BY / CC BY-SA)
и сохраняет реестр источников и лицензий в sources.csv (для раздела «Источники» курсовой).

Пример:
  python ml/fetch_wikimedia.py --limit 40 --out ml/datasets/wikimedia_real
"""

from __future__ import annotations

import argparse
import csv
import json
import time
import urllib.parse
import urllib.request
from pathlib import Path

API_URL = "https://commons.wikimedia.org/w/api.php"
HEADERS = {"User-Agent": "RackScanCoursework/1.0 (https://github.com/example/rackscan; educational)"}
CATEGORIES = ['Category:19"-Racks', "Category:Computer_racks"]


def _api_get(params: dict) -> dict:
    url = API_URL + "?" + urllib.parse.urlencode({**params, "format": "json"})
    req = urllib.request.Request(url, headers=HEADERS)
    with urllib.request.urlopen(req, timeout=20) as resp:
        return json.loads(resp.read().decode("utf-8"))


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description="Загрузка открытых фото 19-дюймовых стоек с Wikimedia Commons")
    p.add_argument("--limit", type=int, default=40)
    p.add_argument("--out", type=str, default="ml/datasets/wikimedia_real")
    return p.parse_args()


def main() -> None:
    args = parse_args()
    out_dir = Path(args.out).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)

    titles: list[str] = []
    seen: set[str] = set()
    for cat in CATEGORIES:
        data = _api_get(
            {
                "action": "query",
                "list": "categorymembers",
                "cmtitle": cat,
                "cmtype": "file",
                "cmlimit": 100,
            }
        )
        for m in data.get("query", {}).get("categorymembers", []):
            t = m["title"]
            if t.lower().endswith((".jpg", ".jpeg", ".png")) and t not in seen:
                seen.add(t)
                titles.append(t)
        time.sleep(0.8)

    print(f"Найдено кандидатов изображений: {len(titles)}")
    saved = 0
    rows: list[list[str]] = []

    # Запрашиваем imageinfo пачками по 15 штук (бережно к API)
    for start in range(0, len(titles), 15):
        if saved >= args.limit:
            break
        batch = titles[start : start + 15]
        info = _api_get(
            {
                "action": "query",
                "titles": "|".join(batch),
                "prop": "imageinfo",
                "iiprop": "url|size|extmetadata",
                "iiurlwidth": 1280,
            }
        )
        pages = info.get("query", {}).get("pages", {})
        for page in pages.values():
            if saved >= args.limit:
                break
            ii_list = page.get("imageinfo")
            if not ii_list:
                continue
            ii = ii_list[0]
            w = int(ii.get("width", 0))
            h = int(ii.get("height", 0))
            if w < 500 or h < 500:
                continue
            dl_url = ii.get("thumburl") or ii.get("url")
            if not dl_url:
                continue
            ext = Path(urllib.parse.urlparse(dl_url).path).suffix.lower() or ".jpg"
            if ext not in (".jpg", ".jpeg", ".png"):
                ext = ".jpg"
            saved += 1
            fname = f"wiki_rack_{saved:03d}{ext}"
            dst = out_dir / fname
            try:
                req = urllib.request.Request(dl_url, headers=HEADERS)
                with urllib.request.urlopen(req, timeout=25) as r:
                    dst.write_bytes(r.read())
            except Exception as exc:
                print(f"  Пропуск {page.get('title')}: {exc}")
                saved -= 1
                continue

            meta = ii.get("extmetadata", {})
            lic = meta.get("LicenseShortName", {}).get("value", "unknown")
            artist = meta.get("Artist", {}).get("value", "").replace("\n", " ")[:120]
            desc_url = ii.get("descriptionurl", "")
            rows.append([fname, page.get("title", ""), f"{w}x{h}", lic, artist, desc_url])
            print(f"  [{saved}/{args.limit}] {fname} ({w}x{h}, {lic}) — {page.get('title')}")
            time.sleep(0.4)

    csv_path = out_dir / "sources.csv"
    with csv_path.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.writer(f, delimiter=";")
        writer.writerow(["file", "title", "orig_size", "license", "author", "page_url"])
        writer.writerows(rows)

    print(f"\nСохранено {saved} реальных фото в {out_dir}")
    print(f"Реестр лицензий и источников: {csv_path}")


if __name__ == "__main__":
    main()
