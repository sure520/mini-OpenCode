import requests
from urllib.parse import urlparse, urljoin
from bs4 import BeautifulSoup

# ====================== 只改这里 ======================
BASE_URL = "https://textual.textualize.io/"
# ======================================================

domain = urlparse(BASE_URL).netloc
visited = set()
queue = [BASE_URL]

headers = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
}

print("正在抓取所有子页面链接...\n")

while queue:
    url = queue.pop(0)
    if url in visited:
        continue
    visited.add(url)

    try:
        resp = requests.get(url, headers=headers, timeout=8)
        if resp.status_code != 200:
            continue
        
        soup = BeautifulSoup(resp.text, "html.parser")
        for a in soup.find_all("a", href=True):
            full_url = urljoin(url, a["href"])
            if (
                urlparse(full_url).netloc == domain
                and "#" not in full_url
                and "?" not in full_url
            ):
                if full_url not in visited and full_url not in queue:
                    queue.append(full_url)
    except:
        continue

# 输出所有 URL
for link in sorted(visited):
    print(link)

# 保存到文件
with open("urls.txt", "w", encoding="utf-8") as f:
    f.write("\n".join(sorted(visited)))

print(f"\n✅ 抓取完成！共 {len(visited)} 个链接，已保存到 urls.txt")