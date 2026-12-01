"""靜態檔補 Cache-Control: no-cache（微7-7；1.18.0 之後從舊開發線補回，R1 的一部分）。

StaticFiles 只送 ETag／Last-Modified，改完 JS 要硬重新整理才拿到新版（N4／N6 都踩過）。
這裡驗三件事：靜態檔帶 no-cache、帶 If-None-Match 回 304 且 304 也帶 header、
以及動態頁面與既有的 FileResponse(headers=...) 不受影響。
執行：python -m pytest tests/test_static_cache.py
"""
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import app as app_module  # noqa: E402

client = TestClient(app_module.app, base_url="http://127.0.0.1")

STATIC = ["/static/app.js", "/static/app.css"]
FEKIT = ["/fekit/css/base.css", "/fekit/fe/core.js", "/fekit/vendor/marked/marked.umd.js"]


@pytest.mark.parametrize("url", STATIC)
def test_static_files_send_no_cache(url):
    response = client.get(url)
    assert response.status_code == 200
    assert response.content
    assert response.headers["cache-control"] == "no-cache"
    assert response.headers.get("etag")                # no-cache 要靠 ETag 換 304


@pytest.mark.parametrize("url", FEKIT)
def test_fekit_files_send_no_cache(url):
    response = client.get(url)
    assert response.status_code == 200
    assert response.content
    assert response.headers["cache-control"] == "no-cache"


@pytest.mark.parametrize("url", STATIC + FEKIT)
def test_etag_revalidation_returns_304_with_no_cache(url):
    etag = client.get(url).headers["etag"]
    response = client.get(url, headers={"If-None-Match": etag})
    assert response.status_code == 304
    assert response.headers["cache-control"] == "no-cache"
    assert response.headers["etag"] == etag
    assert response.content == b""                      # 304 不重送內容


def test_dynamic_pages_keep_their_own_cache_control():
    assert client.get("/").headers["cache-control"] == "no-store"    # 首頁帶權杖，維持 fekit 的設定
    assert "cache-control" not in client.get("/api/info").headers    # 動態 API 不憑空多出 header
