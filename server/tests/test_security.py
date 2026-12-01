from __future__ import annotations

import asyncio
import contextlib
import functools
import hashlib
import io
import ipaddress
import json
import math
import struct
import zlib

import numpy as np
import pytest
from conftest import png_bytes
from fastapi.testclient import TestClient
from hypothesis import assume, example, given, settings
from hypothesis import strategies as st
from hypothesis.provisional import domains
from PIL import Image
from starlette.applications import Starlette
from starlette.datastructures import Headers
from starlette.responses import PlainTextResponse
from starlette.routing import WebSocketRoute
from starlette.websockets import WebSocketDisconnect

from yomikae.app import MAX_HINT, MAX_PAGE_INDEX, MAX_RETRANSLATE_NAMES, NAME_FIELDS, app, parse_entry, parse_retranslate
from yomikae.config import INPUT_FORMATS
from yomikae.guard import BROWSER_SITES, EXTENSION_SCHEME, MAX_BODY_BYTES, RequestGuard, refusal
from yomikae.language import LANGUAGES
from yomikae.pipeline import MAX_PIXELS, BadImage, decode_image
from yomikae.reports import MAX_AREAS, BadReport, image_size, parse_areas

EXTENSION = "chrome-extension://abcdefghijklmnopabcdefghijklmnop"
WEB = "https://attacker.example"


def plain_image(value: int) -> bytes:
    return png_bytes(Image.fromarray(np.full((40, 30, 3), value, np.uint8)))


def page_count(client) -> int:
    return len(client.app.state.engine.cache.page_dirs())


def report_count(client) -> int:
    root = client.app.state.engine.settings.reports_dir
    return len(list(root.iterdir())) if root.exists() else 0


def assert_forbidden(r):
    assert r.status_code == 403, r.text
    assert r.json()["error"] == "forbidden"


@pytest.mark.parametrize("origin", [WEB, "http://localhost:3000", "http://127.0.0.1:8765", "null"])
def test_a_web_page_cannot_post_a_page(client, origin):
    before = page_count(client)
    r = client.post("/v1/pages", files={"image": ("p.png", plain_image(11), "image/png")}, headers={"Origin": origin})
    assert_forbidden(r)
    assert page_count(client) == before


def test_a_web_page_cannot_file_a_report(client):
    before = report_count(client)
    fields = {"page_url": "https://a.example/1", "image_url": "https://a.example/1.png"}
    r = client.post("/v1/reports", files={"image": ("p.png", plain_image(12), "image/png")}, data=fields, headers={"Origin": WEB})
    assert_forbidden(r)
    assert report_count(client) == before


def test_a_web_page_cannot_rewrite_names_through_retranslate(client):
    data = plain_image(13)
    ask = {"context_key": "victim.example/work", "bubbles": [0], "names": [{"ja": "山田", "en": "Pwned"}]}
    r = client.post(
        f"/v1/pages/{hashlib.sha256(data).hexdigest()}/retranslate",
        files={"image": ("p.png", data, "image/png")},
        data={"request": json.dumps(ask)},
        headers={"Origin": WEB},
    )
    assert_forbidden(r)
    assert client.get("/v1/names", params={"context_key": "victim.example/work"}).json()["names"] == []


@pytest.mark.parametrize("method", ["PUT", "DELETE"])
def test_a_web_preflight_is_refused(client, method):
    r = client.options("/v1/cache", headers={"Origin": WEB, "Access-Control-Request-Method": method})
    assert_forbidden(r)


@pytest.mark.models
@pytest.mark.parametrize("site", ["cross-site", "same-site"])
def test_web_page_gets_without_an_origin_are_refused(client, translated, site):
    page = translated[0][3]
    assert_forbidden(client.get(page["rendered_url"], headers={"Sec-Fetch-Site": site}))
    assert_forbidden(client.get("/v1/names", params={"context_key": "x"}, headers={"Sec-Fetch-Site": site}))
    assert_forbidden(client.get("/v1/health", headers={"Sec-Fetch-Site": site}))


@pytest.mark.parametrize("host", ["attacker.example:7878", "attacker.example", "192.168.1.20:7878", "127.0.0.1.attacker.example"])
def test_a_rebound_host_name_is_refused(client, host):
    assert_forbidden(client.get("/v1/health", headers={"Host": host}))
    assert_forbidden(client.get("/v1/names", params={"context_key": "x"}, headers={"Host": host, "Origin": EXTENSION}))


@pytest.mark.parametrize("host", ["127.0.0.1:7878", "localhost:7878", "LOCALHOST", "[::1]:7878"])
def test_loopback_host_names_are_accepted(client, host):
    assert client.get("/v1/health", headers={"Host": host}).status_code == 200


def test_a_request_from_another_machine_is_refused(client):
    remote = TestClient(app, base_url="http://127.0.0.1:7878", client=("192.168.1.30", 50000))
    assert_forbidden(remote.get("/v1/health"))


@pytest.mark.models
def test_the_extension_reaches_every_endpoint(client, translated):
    data, _, _, page = translated[0]
    ext = {"Origin": EXTENSION, "Sec-Fetch-Site": "none"}
    assert client.get("/v1/health", headers={"Sec-Fetch-Site": "none"}).status_code == 200
    assert client.get(page["rendered_url"], headers={"Sec-Fetch-Site": "none"}).status_code == 200
    r = client.post("/v1/pages", files={"image": ("p.png", data, "image/png")}, headers=ext)
    assert r.status_code == 200 and r.json()["cached"]
    r = client.put("/v1/names/entry", params={"context_key": "ext.example/w"}, json={"ja": "鈴木", "en": "Suzuki"}, headers=ext)
    assert r.status_code == 200, r.text
    assert [n["en"] for n in r.json()["names"]] == ["Suzuki"]
    pre = client.options("/v1/names", headers={"Origin": EXTENSION, "Access-Control-Request-Method": "PUT"})
    assert pre.status_code == 200 and pre.headers["access-control-allow-origin"] == EXTENSION


def test_a_same_origin_page_of_the_server_can_read(client):
    assert client.get("/openapi.json", headers={"Sec-Fetch-Site": "same-origin"}).status_code == 200


def test_a_pinned_extension_id_refuses_other_extensions():
    inner = PlainTextResponse("ok")
    guarded = TestClient(RequestGuard(inner, extension_ids=("abcdefghijklmnopabcdefghijklmnop",)), base_url="http://127.0.0.1:7878", client=("127.0.0.1", 1))
    assert guarded.post("/", headers={"Origin": EXTENSION}).status_code == 200
    assert guarded.post("/", headers={"Origin": "chrome-extension://ponmlkjihgfedcbaponmlkjihgfedcba"}).status_code == 403
    unpinned = TestClient(RequestGuard(inner), base_url="http://127.0.0.1:7878", client=("127.0.0.1", 1))
    assert unpinned.post("/", headers={"Origin": "chrome-extension://ponmlkjihgfedcbaponmlkjihgfedcba"}).status_code == 200


def websocket_app(started: list[bool]) -> Starlette:
    async def echo(ws):
        await ws.accept()
        await ws.send_text("hello")
        await ws.close()

    @contextlib.asynccontextmanager
    async def lifespan(app):
        started.append(True)
        yield

    return Starlette(routes=[WebSocketRoute("/ws", echo)], lifespan=lifespan)


@pytest.mark.parametrize("headers", [{"Origin": WEB}, {"Sec-Fetch-Site": "cross-site"}, {"Host": "attacker.example"}])
def test_a_web_page_cannot_open_a_websocket(headers):
    guarded = TestClient(RequestGuard(websocket_app([])), base_url="http://127.0.0.1:7878", client=("127.0.0.1", 1))
    with pytest.raises(WebSocketDisconnect) as refused, guarded.websocket_connect("/ws", headers={"Host": "127.0.0.1:7878", **headers}):
        pass
    assert refused.value.code == 1008


def test_a_local_websocket_and_the_lifespan_pass_the_guard():
    started: list[bool] = []
    with TestClient(RequestGuard(websocket_app(started)), base_url="http://127.0.0.1:7878", client=("127.0.0.1", 1)) as guarded:
        assert started == [True]
        with guarded.websocket_connect("/ws", headers={"Origin": EXTENSION, "Host": "127.0.0.1:7878"}) as ws:
            assert ws.receive_text() == "hello"


def test_an_upload_over_the_size_limit_is_refused_before_it_is_read(client):
    before = page_count(client)
    r = client.post("/v1/pages", files={"image": ("p.png", b"\0" * MAX_BODY_BYTES, "image/png")})
    assert r.status_code == 413, r.text
    assert r.json()["error"] == "bad_request"
    assert page_count(client) == before


def test_a_body_without_a_length_is_refused(client):
    r = client.put("/v1/names", params={"context_key": "x"}, content=iter([b'{"names": []}']), headers={"Content-Type": "application/json"})
    assert r.status_code == 411, r.text
    assert r.json()["error"] == "bad_request"


def png_claiming(width: int, height: int) -> bytes:
    def chunk(kind: bytes, body: bytes) -> bytes:
        return struct.pack(">I", len(body)) + kind + body + struct.pack(">I", zlib.crc32(kind + body))

    header = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) + chunk(b"IDAT", zlib.compress(b"\0" * 64)) + chunk(b"IEND", b"")


@pytest.mark.parametrize("size", [(40000, 40000), (10000, 10000), (6400, 6400), (800, 50001)])
def test_an_image_with_too_many_pixels_is_a_bad_image(client, size):
    r = client.post("/v1/pages", files={"image": ("p.png", png_claiming(*size), "image/png")})
    assert r.status_code == 400, r.text
    assert r.json()["error"] == "bad_image"
    assert "pixels" in r.json()["detail"]


def test_a_tall_webtoon_strip_at_the_pixel_limit_still_decodes():
    buf = io.BytesIO()
    Image.new("RGB", (800, 50000), (250, 250, 250)).save(buf, format="PNG")
    assert decode_image(buf.getvalue()).shape == (50000, 800, 3)


def test_a_decompression_bomb_is_still_reported(client):
    fields = {"page_url": "https://a.example/1", "image_url": "https://a.example/1.png", "areas": json.dumps([{"box": [0.1, 0.1, 0.5, 0.5]}])}
    r = client.post("/v1/reports", files={"image": ("p.png", png_claiming(40000, 40000), "image/png")}, data=fields)
    assert r.status_code == 200, r.text
    meta = json.loads((client.app.state.engine.settings.reports_dir / r.json()["report_id"] / "report.json").read_text())
    assert meta["areas_units"] == "fraction" and meta["marked"] is None


@pytest.mark.parametrize("fmt", ["TIFF", "BMP", "PCX", "ICO"])
def test_only_web_image_formats_reach_the_decoders(client, fmt):
    buf = io.BytesIO()
    Image.fromarray(np.full((40, 30, 3), 90, np.uint8)).save(buf, format=fmt)
    r = client.post("/v1/pages", files={"image": ("p", buf.getvalue(), "application/octet-stream")})
    assert r.status_code == 400, r.text
    assert r.json()["error"] == "bad_image"


@pytest.mark.parametrize("fmt", ["JPEG", "PNG", "WEBP", "GIF", "AVIF"])
def test_web_image_formats_still_decode(fmt):
    buf = io.BytesIO()
    Image.fromarray(np.full((40, 30, 3), 90, np.uint8)).save(buf, format=fmt)
    assert decode_image(buf.getvalue()).shape == (40, 30, 3)


REPORT_FIELDS = {"page_url": "https://a.example/1", "image_url": "https://a.example/1.png"}


@pytest.mark.parametrize("areas", [[{"box": [0.1, 0.1, 0.2, 0.2]}] * 101, [{"box": [float("nan"), 0, 1, 1]}], [{"box": [0, 0, float("inf"), 1]}]])
def test_report_areas_are_bounded_and_finite(client, areas):
    r = client.post("/v1/reports", files={"image": ("p.png", plain_image(14), "image/png")}, data={**REPORT_FIELDS, "areas": json.dumps(areas)})
    assert r.status_code == 400, r.text
    assert r.json()["error"] == "bad_request"


def test_a_huge_page_index_is_a_bad_request_not_a_crash(client):
    huge = "1" + "0" * 400
    r = client.post("/v1/pages", files={"image": ("p.png", plain_image(15), "image/png")}, data={"context_key": "big.example/w", "page_index": huge})
    assert r.status_code == 400, r.text
    data = plain_image(16)
    ask = {"context_key": "big.example/w", "page_index": 10**400, "bubbles": [0]}
    r = client.post(f"/v1/pages/{hashlib.sha256(data).hexdigest()}/retranslate", files={"image": ("p.png", data, "image/png")}, data={"request": json.dumps(ask)})
    assert r.status_code == 400, r.text
    assert r.json()["error"] == "bad_request"


def test_an_internal_error_hides_the_exception_from_the_client(client, monkeypatch, caplog):
    class Broken:
        name = "broken"

        async def health(self):
            raise RuntimeError("/home/someone/models/secret.onnx")

    monkeypatch.setattr(client.app.state.engine, "translator", Broken())
    quiet = TestClient(client.app, base_url="http://127.0.0.1:7878", client=("127.0.0.1", 50000), raise_server_exceptions=False)
    r = quiet.get("/v1/health")
    assert r.status_code == 500
    body = r.json()
    assert body["error"] == "internal"
    assert "secret" not in body["detail"] and "RuntimeError" not in body["detail"]
    request_id = body["detail"].rsplit(" ", 1)[-1]
    assert any(request_id in record.getMessage() and record.exc_info for record in caplog.records)


@pytest.mark.parametrize(
    ("path", "fields"),
    [
        ("/v1/pages", {"context_key": "k"}),
        ("/v1/pages/" + "0" * 64 + "/retranslate", {}),
        ("/v1/reports", {"page_url": "https://a.example/1"}),
    ],
)
def test_a_missing_field_is_a_bad_request_not_a_bad_image(client, path, fields):
    r = client.post(path, data=fields)
    assert r.status_code == 400, r.text
    assert r.json()["error"] == "bad_request"


ASCII = st.characters(min_codepoint=32, max_codepoint=126)
LOOPBACK_NETS = tuple(map(ipaddress.ip_network, ("127.0.0.0/8", "::1/128", "::ffff:127.0.0.0/104")))
GOOD_HEADERS = {"host": "127.0.0.1:7878", "origin": EXTENSION, "content-length": "10"}
NON_WEB_FORMATS = ("BMP", "DDS", "DIB", "ICNS", "ICO", "IM", "JPEG2000", "PCX", "PPM", "QOI", "SGI", "SPIDER", "TGA", "TIFF")


def on_this_computer(client: str | None) -> bool:
    try:
        address = ipaddress.ip_address(client)
    except ValueError:
        return False
    return any(address in net for net in LOOPBACK_NETS)


def guard_says(client: str | None = "127.0.0.1", extension_ids: tuple[str, ...] = (), **fields: str | None):
    headers = GOOD_HEADERS | {k.replace("_", "-"): v for k, v in fields.items()}
    raw = [(k.encode(), v.encode("latin-1")) for k, v in headers.items() if v is not None]
    return refusal(Headers(raw=raw), client, extension_ids)


def assert_guard_forbids(problem):
    assert problem is not None and problem.status == 403 and problem.code == "forbidden"


def ip_text(address) -> str:
    return f"[{address}]" if address.version == 6 else str(address)


strangers = st.one_of(st.ip_addresses().map(str).filter(lambda c: not on_this_computer(c)), st.text(ASCII, max_size=30).filter(lambda c: not on_this_computer(c)))
attacker_hosts = st.tuples(
    st.sampled_from(["", "127.0.0.1.", "localhost.", "127.0.0.1@", "LOCALHOST."]),
    st.one_of(domains(), st.ip_addresses().filter(lambda a: not on_this_computer(str(a))).map(ip_text)),
    st.one_of(st.just(""), st.integers(1, 65535).map(lambda p: f":{p}")),
).map("".join)


@given(client=strangers)
@example(client="192.168.1.30")
@example(client="testclient")
def test_any_caller_off_this_computer_is_refused(client):
    assert_guard_forbids(guard_says(client))


@given(host=attacker_hosts)
@example(host="attacker.example:7878")
@example(host="127.0.0.1.attacker.example")
def test_any_host_an_attacker_can_name_is_refused(host):
    assert_guard_forbids(guard_says(host=host))


@given(origin=st.text(ASCII, max_size=60).filter(lambda o: not o.startswith(EXTENSION_SCHEME)))
@example(origin="null")
@example(origin="http://localhost:3000")
def test_any_origin_but_an_extension_is_refused(origin):
    assert_guard_forbids(guard_says(origin=origin))


@given(other=st.text(ASCII, max_size=40))
def test_a_pinned_extension_id_refuses_every_other_id(other):
    pinned = "abcdefghijklmnopabcdefghijklmnop"
    assume(other != pinned)
    assert_guard_forbids(guard_says(origin=EXTENSION_SCHEME + other, extension_ids=(pinned,)))


@given(site=st.text(ASCII, max_size=20).filter(lambda s: s not in BROWSER_SITES))
@example(site="cross-site")
@example(site="same-site")
def test_any_web_fetch_without_an_origin_is_refused(site):
    assert_guard_forbids(guard_says(origin=None, sec_fetch_site=site))


@given(length=st.one_of(st.integers(MAX_BODY_BYTES + 1, 10**30).map(str), st.text(ASCII, max_size=12).filter(lambda s: not s.isdigit())))
@example(length=str(MAX_BODY_BYTES + 1))
def test_any_body_over_the_limit_or_with_a_broken_length_is_refused(length):
    problem = guard_says(content_length=length)
    assert problem is not None and problem.status == 413 and problem.code == "bad_request"


@given(
    before=st.text(ASCII, max_size=10),
    word=st.lists(st.booleans(), min_size=7, max_size=7).map(lambda ups: "".join(c.upper() if up else c for c, up in zip("chunked", ups, strict=True))),
    after=st.text(ASCII, max_size=10),
)
def test_any_chunked_body_is_refused(before, word, after):
    problem = guard_says(transfer_encoding=before + word + after)
    assert problem is not None and problem.status == 411 and problem.code == "bad_request"


def mostly(good, bad):
    return st.integers(0, 4).flatmap(lambda n: bad if n == 0 else good)


@settings(max_examples=300)
@given(
    client=mostly(st.sampled_from(["127.0.0.1", "::1", "127.4.5.6"]), st.one_of(st.none(), strangers)),
    host=mostly(st.sampled_from(["127.0.0.1:7878", "localhost", "LOCALHOST:1", "[::1]:7878"]), st.one_of(attacker_hosts, st.text(ASCII, max_size=20))),
    origin=mostly(st.one_of(st.none(), st.just(EXTENSION)), st.text(ASCII, max_size=40)),
    site=mostly(st.sampled_from([None, "none", "same-origin"]), st.text(ASCII, max_size=12)),
    encoding=mostly(st.sampled_from([None, "identity", "gzip"]), st.one_of(st.sampled_from(["chunked", "gzip, Chunked"]), st.text(ASCII, max_size=12))),
    length=mostly(st.one_of(st.none(), st.integers(0, MAX_BODY_BYTES).map(str)), st.one_of(st.integers(0, 2 * MAX_BODY_BYTES).map(str), st.text(ASCII, max_size=12))),
)
def test_a_request_the_guard_lets_through_meets_every_rule(client, host, origin, site, encoding, length):
    problem = guard_says(client, host=host, origin=origin, sec_fetch_site=site, transfer_encoding=encoding, content_length=length)
    if problem is not None:
        return
    assert on_this_computer(client)
    assert host.lower().split(":")[0] in ("127.0.0.1", "localhost") or host.startswith("[::1]")
    assert origin is None or origin.startswith(EXTENSION_SCHEME)
    assert origin is not None or site in (None, *BROWSER_SITES)
    assert "chunked" not in (encoding or "").lower()
    assert length is None or (length.isdigit() and int(length) <= MAX_BODY_BYTES)


def run_guard(scope: dict) -> tuple[list, list]:
    reached, sent = [], []

    async def inner(scope, receive, send):
        reached.append(scope["type"])

    async def receive():
        return {"type": "http.request", "body": b""}

    async def send(message):
        sent.append(message)

    asyncio.run(RequestGuard(inner)(scope, receive, send))
    return reached, sent


@given(kind=st.text(ASCII, max_size=20).filter(lambda k: k not in ("http", "websocket", "lifespan")))
@example(kind="webtransport")
def test_any_connection_that_is_not_http_or_a_websocket_never_reaches_the_app(kind):
    reached, _ = run_guard({"type": kind, "path": "/", "headers": [(b"host", b"127.0.0.1:7878")], "client": ("127.0.0.1", 1)})
    assert reached == []


@given(client=strangers, host=st.one_of(st.just("127.0.0.1:7878"), attacker_hosts), origin=st.one_of(st.just(EXTENSION), st.text(ASCII, max_size=30)))
def test_a_websocket_from_a_stranger_closes_before_the_app(client, host, origin):
    scope = {"type": "websocket", "path": "/ws", "headers": [(b"host", host.encode()), (b"origin", origin.encode())], "client": (client, 1)}
    reached, sent = run_guard(scope)
    assert reached == [] and sent == [{"type": "websocket.close", "code": 1008}]


@functools.cache
def small_image(fmt: str, width: int, height: int, value: int) -> bytes:
    buf = io.BytesIO()
    Image.fromarray(np.full((height, width, 3), value, np.uint8)).save(buf, format=fmt)
    return buf.getvalue()


@st.composite
def damaged_images(draw):
    data = bytearray(small_image(draw(st.sampled_from(sorted(INPUT_FORMATS))), draw(st.integers(1, 24)), draw(st.integers(1, 24)), draw(st.integers(0, 255))))
    for _ in range(draw(st.integers(0, 8))):
        data[draw(st.integers(0, len(data) - 1))] = draw(st.integers(0, 255))
    return bytes(data[: draw(st.integers(0, len(data)))])


@settings(deadline=None, max_examples=300)
@given(data=st.one_of(st.binary(max_size=2048), damaged_images()))
@example(data=small_image("AVIF", 1, 1, 0)[:-1])
def test_any_upload_decodes_to_a_bounded_page_or_is_a_bad_image(data):
    try:
        image = decode_image(data)
    except BadImage:
        pass
    else:
        assert image.dtype == np.uint8 and image.ndim == 3 and image.shape[2] == 3
        assert image.shape[0] * image.shape[1] <= MAX_PIXELS
    size = image_size(data)
    assert size is None or (len(size) == 2 and all(isinstance(v, int) and v > 0 for v in size))


@settings(deadline=None)
@given(fmt=st.sampled_from(NON_WEB_FORMATS), width=st.integers(1, 32), height=st.integers(1, 32), value=st.integers(0, 255))
def test_no_image_outside_the_web_formats_reaches_a_decoder(fmt, width, height, value):
    with pytest.raises(BadImage):
        decode_image(small_image(fmt, width, height, value))


@settings(deadline=None, max_examples=40)
@given(size=st.tuples(st.integers(1, 2**31 - 1), st.integers(1, 2**31 - 1)).filter(lambda s: s[0] * s[1] > MAX_PIXELS))
@example(size=(800, 50001))
@example(size=(6400, 6400))
def test_any_image_over_the_pixel_limit_is_a_bad_image(client, size):
    r = client.post("/v1/pages", files={"image": ("p.png", png_claiming(*size), "image/png")})
    assert r.status_code == 400, r.text
    assert r.json()["error"] == "bad_image"


json_scalars = st.one_of(st.none(), st.booleans(), st.integers(), st.integers(-(10**500), 10**500), st.floats(), st.text(max_size=20))
json_values = st.recursive(json_scalars, lambda inner: st.one_of(st.lists(inner, max_size=5), st.dictionaries(st.text(max_size=12), inner, max_size=5)), max_leaves=30)
area_rows = st.fixed_dictionaries({"box": st.one_of(st.lists(json_scalars, max_size=6), json_values)}, optional={"bubble_index": json_scalars})


@given(raw=st.one_of(st.text(max_size=200), json_values.map(json.dumps), st.lists(area_rows, max_size=MAX_AREAS + 5).map(json.dumps)))
@example(raw=json.dumps([{"box": [10**400, 0, 1, 1]}]))
def test_any_report_areas_parse_to_bounded_finite_boxes_or_a_bad_request(raw):
    try:
        areas = parse_areas(raw)
    except BadReport:
        return
    assert len(areas) <= MAX_AREAS
    for area in areas:
        assert len(area["box"]) == 4 and all(isinstance(v, float) and math.isfinite(v) for v in area["box"])
        assert area["bubble_index"] is None or isinstance(area["bubble_index"], int)


name_rows = st.one_of(
    json_values,
    st.fixed_dictionaries(
        {},
        optional={
            "ja": st.one_of(st.text(max_size=220), json_scalars),
            "en": st.one_of(st.text(max_size=120), json_scalars),
            "reading": st.one_of(st.text(max_size=120), json_scalars),
            "source": st.one_of(st.sampled_from(["auto", "user", "furigana", "admin"]), json_scalars),
            "kind": st.one_of(st.sampled_from(["name", "term", "place"]), json_scalars),
            "was": st.one_of(st.lists(st.text(max_size=120), max_size=25), json_values),
        },
    ),
)


def assert_bounded_entry(entry):
    for field, limit in NAME_FIELDS.items():
        assert len(getattr(entry, field)) <= limit
    assert entry.en and entry.source in ("auto", "user", "furigana") and entry.kind in ("name", "term")
    assert len(entry.was) <= 20 and all(len(w) <= NAME_FIELDS["en"] for w in entry.was)


@given(row=name_rows)
def test_any_name_row_parses_to_a_bounded_entry_or_a_bad_request(row):
    try:
        entry = parse_entry(row)
    except BadReport:
        return
    assert_bounded_entry(entry)


retranslate_requests = st.fixed_dictionaries(
    {},
    optional={
        "context_key": st.one_of(st.text(max_size=30), json_scalars),
        "page_index": st.one_of(st.integers(-2 * MAX_PAGE_INDEX, 2 * MAX_PAGE_INDEX), json_scalars),
        "bubbles": st.one_of(st.lists(st.one_of(st.integers(-5, 50), json_scalars), max_size=6), json_values),
        "hint": st.one_of(st.text(max_size=MAX_HINT + 20), json_scalars),
        "names": st.one_of(st.lists(name_rows, max_size=MAX_RETRANSLATE_NAMES + 3), json_values),
    },
)


@given(raw=st.one_of(st.text(max_size=100), json_values.map(json.dumps), retranslate_requests.map(json.dumps)))
@example(raw=json.dumps({"page_index": 10**400, "bubbles": [0]}))
def test_any_retranslate_request_parses_within_bounds_or_is_a_bad_request(raw):
    try:
        ask = parse_retranslate(raw)
    except BadReport:
        return
    assert ask["context_key"] is None or isinstance(ask["context_key"], str)
    assert ask["page_index"] is None or (type(ask["page_index"]) is int and abs(ask["page_index"]) <= MAX_PAGE_INDEX)
    assert ask["bubbles"] and all(type(i) is int for i in ask["bubbles"])
    assert len(ask["hint"]) <= MAX_HINT
    assert len(ask["names"]) <= MAX_RETRANSLATE_NAMES and (not ask["names"] or ask["context_key"])
    for entry in ask["names"]:
        assert_bounded_entry(entry)
        assert entry.source == "user"


form_values = st.text(ASCII, max_size=30)
ENDPOINTS = ("/v1/pages", "/v1/pages/" + "0" * 64 + "/retranslate", "/v1/reports")
FIELDS = ("context_key", "page_index", "source_lang", "request", "page_url", "image_url", "note", "areas")


@settings(deadline=None, max_examples=60)
@given(path=st.sampled_from(ENDPOINTS), fields=st.dictionaries(st.sampled_from(FIELDS), form_values, max_size=len(FIELDS)))
def test_any_request_without_an_image_is_a_bad_request(client, path, fields):
    r = client.post(path, data=fields)
    assert r.status_code == 400, r.text
    assert r.json()["error"] == "bad_request"


bad_page_indexes = st.one_of(
    st.integers(MAX_PAGE_INDEX + 1, 10**500),
    st.integers(-(10**500), -MAX_PAGE_INDEX - 1),
).map(str) | st.text(ASCII, min_size=1, max_size=12).filter(lambda s: any(c.isalpha() and c not in "eE" for c in s))
bad_languages = st.text(ASCII, min_size=1, max_size=8).filter(lambda s: s not in LANGUAGES)


@settings(deadline=None, max_examples=60)
@given(page_index=st.one_of(st.none(), bad_page_indexes), source_lang=st.one_of(st.none(), bad_languages), path=st.sampled_from(["/v1/pages", "/v1/reports"]))
def test_any_malformed_page_field_is_a_bad_request_before_the_image_is_read(client, page_index, source_lang, path):
    assume(page_index is not None or source_lang is not None)
    fields = {"page_url": "https://a.example/1", "image_url": "https://a.example/1.png"} if path == "/v1/reports" else {}
    fields |= {k: v for k, v in {"page_index": page_index, "source_lang": source_lang}.items() if v is not None}
    r = client.post(path, files={"image": ("p.png", plain_image(17), "image/png")}, data=fields)
    assert r.status_code == 400, r.text
    assert r.json()["error"] == "bad_request"


exception_types = st.sampled_from([RuntimeError, ValueError, KeyError, OSError, TypeError, AssertionError, ZeroDivisionError, PermissionError])


@settings(deadline=None, max_examples=40)
@given(kind=exception_types, message=st.text(min_size=1, max_size=80), where=st.sampled_from(["health", "names"]))
def test_any_internal_error_reaches_the_client_only_as_a_request_id(client, kind, message, where):
    engine = client.app.state.engine

    async def broken_health():
        raise kind(message)

    def broken_cast(key):
        raise kind(message)

    quiet = TestClient(client.app, base_url="http://127.0.0.1:7878", client=("127.0.0.1", 50000), raise_server_exceptions=False)
    with pytest.MonkeyPatch.context() as mp:
        if where == "health":
            mp.setattr(engine.translator, "health", broken_health)
            r = quiet.get("/v1/health")
        else:
            mp.setattr(engine.context, "cast", broken_cast)
            r = quiet.get("/v1/names", params={"context_key": "x"})
    assert r.status_code == 500
    body = r.json()
    assert set(body) == {"error", "detail"} and body["error"] == "internal"
    prefix, request_id = body["detail"].rsplit(" ", 1)
    assert prefix == "internal error, see the server log for" and len(request_id) == 8 and set(request_id) <= set("0123456789abcdef")


valid_names = st.lists(st.fixed_dictionaries({"ja": st.text("山田鈴木佐藤", min_size=1, max_size=4), "en": st.text("abcdefgh", min_size=1, max_size=8)}), min_size=1, max_size=3)
invalid_parts = st.sampled_from(["hint", "bubbles", "page_index", "too_many_names", "bad_name", "page_id", "source_lang", "empty_image"])


@settings(deadline=None, max_examples=60)
@given(names=valid_names, broken=invalid_parts)
def test_any_retranslate_that_fails_validation_stores_none_of_its_names(client, names, broken):
    key = "prop.example/retranslate-rejected"
    data = plain_image(18)
    ask = {"context_key": key, "page_index": 0, "bubbles": [0], "names": names, "hint": ""}
    page_id = hashlib.sha256(data).hexdigest()
    fields = {}
    if broken == "hint":
        ask["hint"] = "x" * (MAX_HINT + 1)
    elif broken == "bubbles":
        ask["bubbles"] = []
    elif broken == "page_index":
        ask["page_index"] = MAX_PAGE_INDEX + 1
    elif broken == "too_many_names":
        ask["names"] = names * (MAX_RETRANSLATE_NAMES + 1)
    elif broken == "bad_name":
        ask["names"] = [*names, {"ja": "x", "en": ""}]
    elif broken == "page_id":
        page_id = hashlib.sha256(data + b"other").hexdigest()
    elif broken == "source_lang":
        fields["source_lang"] = "ko"
    elif broken == "empty_image":
        data = b""
    r = client.post(f"/v1/pages/{page_id}/retranslate", files={"image": ("p.png", data, "image/png")}, data={"request": json.dumps(ask), **fields})
    assert r.status_code == 400, r.text
    assert client.get("/v1/names", params={"context_key": key}).json()["names"] == []


def test_a_truncated_avif_is_a_bad_image_and_is_still_reported(client):
    data = small_image("AVIF", 1, 1, 0)[:-1]
    r = client.post("/v1/pages", files={"image": ("p.avif", data, "image/avif")})
    assert r.status_code == 400, r.text
    assert r.json()["error"] == "bad_image"
    r = client.post("/v1/reports", files={"image": ("p.avif", data, "image/avif")}, data={**REPORT_FIELDS, "areas": json.dumps([{"box": [0.1, 0.1, 0.5, 0.5]}])})
    assert r.status_code == 200, r.text
