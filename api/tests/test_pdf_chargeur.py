"""Chargeur d'URL de WeasyPrint : seules les images data: passent, sur l'ancienne et la nouvelle API."""

import base64
import sys
import types

from app import report

# PNG 1×1 transparent
PNG = base64.b64encode(
    bytes.fromhex(
        "89504e470d0a1a0a0000000d4948445200000001000000010806000000"
        "1f15c4890000000d49444154789c6360000002000154a24f5d0000000049454e44ae426082"
    )
).decode()


def _page(*srcs: str) -> str:
    imgs = "".join(f'<img src="{s}" width="10" height="10">' for s in srcs)
    return f"<!doctype html><html><body><p>Essai</p>{imgs}</body></html>"


def test_pdf_avec_image_data_et_image_refusee(tmp_path):
    # Le cas qui plantait avec WeasyPrint 70 : une image dans la page déclenche le chargeur
    secret = tmp_path / "secret.png"
    secret.write_bytes(base64.b64decode(PNG))
    pdf = report.render_pdf(_page(f"data:image/png;base64,{PNG}", secret.as_uri(), "http://127.0.0.1:9/x.png"))
    assert pdf.startswith(b"%PDF")


def test_chargeur_refuse_fichier_et_reseau():
    fetcher = report._data_url_fetcher()
    for url in ("file:///etc/passwd", "http://127.0.0.1:9/x.png", "https://exemple.invalid/a.png", "DATA:x"):
        try:
            (fetcher.fetch if hasattr(fetcher, "fetch") else fetcher)(url)
        except ValueError:
            pass
        else:
            raise AssertionError(f"{url} ne doit pas être chargé")


def test_chargeur_lit_data():
    fetcher = report._data_url_fetcher()
    res = (fetcher.fetch if hasattr(fetcher, "fetch") else fetcher)(f"data:image/png;base64,{PNG}")
    body = res.read() if hasattr(res, "read") else res["string"]
    assert body == base64.b64decode(PNG)


def test_ancienne_api_sans_urlfetcher(monkeypatch):
    # WeasyPrint < 68 : pas de classe URLFetcher, seulement default_url_fetcher
    vus = []

    def default_url_fetcher(url, timeout=10, ssl_context=None):
        vus.append(url)
        return {"string": b"ok", "mime_type": "image/png"}

    ancien = types.ModuleType("weasyprint.urls")
    ancien.default_url_fetcher = default_url_fetcher
    monkeypatch.setitem(sys.modules, "weasyprint.urls", ancien)

    fetcher = report._data_url_fetcher()
    assert fetcher is report._only_data_urls
    assert fetcher("data:text/plain,ok")["string"] == b"ok"
    try:
        fetcher("file:///etc/passwd")
    except ValueError:
        pass
    else:
        raise AssertionError("un fichier local ne doit pas être lu")
    assert vus == ["data:text/plain,ok"]
