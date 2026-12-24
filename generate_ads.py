import asyncio
import csv
import random
import ssl
import zipfile
from pathlib import Path

import aiohttp
from openpyxl import Workbook, load_workbook

ROOT = Path(r"D:\Desktop\project\adsence")
OUT = ROOT / "deliverables"
OUT.mkdir(exist_ok=True)

for path in OUT.glob("ads-*.xlsx"):
    path.unlink()
for path in (OUT / "ads-bulk-upload.zip", OUT / "validation-summary.txt"):
    if path.exists():
        path.unlink()


async def check(session, domain, sem):
    url = "https://" + domain + "/"
    async with sem:
        try:
            async with session.get(
                url,
                allow_redirects=True,
                timeout=aiohttp.ClientTimeout(total=5),
                ssl=False,
            ) as response:
                if 200 <= response.status < 400 or response.status in (401, 403):
                    return url
        except Exception:
            return None
    return None


async def verify_domains(domains):
    sem = asyncio.Semaphore(50)
    connector = aiohttp.TCPConnector(limit=50, ssl=False)
    async with aiohttp.ClientSession(
        connector=connector,
        headers={"User-Agent": "Mozilla/5.0 (compatible; BulkAdValidation/1.0)"},
    ) as session:
        verified = []
        batch_size = 500
        for index in range(0, len(domains), batch_size):
            batch = domains[index:index + batch_size]
            results = await asyncio.gather(*(check(session, domain, sem) for domain in batch))
            verified.extend(result for result in results if result is not None)
            print(
                f"checked={min(index + batch_size, len(domains))} "
                f"verified={len(verified)}",
                flush=True,
            )
            if len(verified) >= 10000:
                break
        return verified[:10000]


domains = []
seen_domains = set()
with open(ROOT / "top-1m.csv", "r", encoding="utf-8", newline="") as source:
    for row in csv.reader(source):
        if len(row) >= 2:
            domain = row[1].strip().lower().rstrip(".")
            if domain and domain not in seen_domains:
                seen_domains.add(domain)
                domains.append(domain)

verified = asyncio.run(verify_domains(domains[:50000]))
print(f"FINAL_VERIFIED={len(verified)}")
if len(verified) < 10000:
    raise SystemExit(f"Insufficient verified unique websites: {len(verified)}")

random.seed(20261213)
headers = [
    "title",
    "destination_url",
    "description",
    "duration_seconds",
    "reward_per_view",
    "budget",
    "max_impressions",
]

for file_index in range(20):
    workbook = Workbook()
    worksheet = workbook.active
    worksheet.title = "Ads"
    worksheet.append(headers)
    chunk = verified[file_index * 500:(file_index + 1) * 500]
    for url in chunk:
        domain = url[8:].rstrip("/")
        title = f"{domain} Official Website"
        description = f"Public website located at {domain}."
        duration = random.randint(10, 60)
        reward = random.randint(50, 200) / 100
        worksheet.append([title, url, description, duration, reward, reward, 1])
    workbook.save(OUT / f"ads-{file_index + 1:03d}.xlsx")

all_urls = set()
total_budget = 0.0
for file_index in range(20):
    path = OUT / f"ads-{file_index + 1:03d}.xlsx"
    workbook = load_workbook(path, data_only=False)
    assert workbook.sheetnames == ["Ads"], (path, workbook.sheetnames)
    worksheet = workbook.active
    rows = list(worksheet.iter_rows(values_only=True))
    assert len(rows) == 501, (path, len(rows))
    assert tuple(rows[0]) == tuple(headers), (path, rows[0])

    file_urls = set()
    file_budget = 0.0
    for row in rows[1:]:
        title, url, description, duration, reward, budget, impressions = row
        assert 3 <= len(title) <= 160
        assert url.startswith("https://")
        assert url not in all_urls
        assert url not in file_urls
        assert isinstance(duration, int) and 10 <= duration <= 60
        assert isinstance(reward, (int, float)) and 0.50 <= reward <= 2.00
        assert isinstance(budget, (int, float)) and 0.50 <= budget <= 2.00
        assert round(reward, 2) == round(budget, 2)
        assert impressions == 1
        file_urls.add(url)
        all_urls.add(url)
        file_budget += round(float(budget), 2)
    total_budget += file_budget
    print(
        f"{path.name}: 500 rows, verified unique URLs={len(file_urls)}, "
        f"budget={file_budget:.2f}"
    )

zip_path = OUT / "ads-bulk-upload.zip"
with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as archive:
    for file_index in range(20):
        filename = f"ads-{file_index + 1:03d}.xlsx"
        archive.write(OUT / filename, arcname=filename)

summary = OUT / "validation-summary.txt"
summary.write_text(
    f"Verified unique URLs: {len(all_urls)}\n"
    "Total data rows: 10000\n"
    "Row count per file: 500\n"
    f"Total budget: ${total_budget:.2f}\n"
    "Workbook count: 20\n"
    "ZIP file: ads-bulk-upload.zip\n",
    encoding="utf-8",
)

print(f"TOTAL_BUDGET={total_budget:.2f}")
print(f"UNIQUE_URLS={len(all_urls)}")
print(f"ZIP={zip_path}")
