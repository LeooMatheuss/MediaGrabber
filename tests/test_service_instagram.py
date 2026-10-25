"""Serviço (núcleo) e módulo Instagram com respostas simuladas — sem acesso à rede."""
from __future__ import annotations

import threading

import pytest

from mediagrabber.core.errors import (
    AccessRestrictedError, CancelledError, DuplicateError, HttpStatusError, LoginRequiredError, NetworkError,
    NoVideoError, RateLimitedError, RemovedError, UnavailableError, UnsupportedContentError,
)
from mediagrabber.core.models import DownloadOptions, TaskStatus
from mediagrabber.platforms.instagram import InstagramAdapter, parse_feed_item, parse_graphql_node
from tests.conftest import wait_for

IG = InstagramAdapter()


def gql_node(code, is_video, typename=None, product_type=None, children=None):
    node = {"shortcode": code, "is_video": is_video,
            "__typename": typename or ("GraphVideo" if is_video else "GraphImage")}
    if product_type:
        node["product_type"] = product_type
    if children is not None:
        node["edge_sidecar_to_children"] = {"edges": [{"node": {"is_video": c}} for c in children]}
    return {"node": node}


def profile_response(edges, has_next=False, cursor=None, private=False, count=None):
    return {"data": {"user": {"id": "528817151", "full_name": "NASA", "is_private": private,
                              "edge_owner_to_timeline_media": {
                                  "count": count or len(edges), "edges": edges,
                                  "page_info": {"has_next_page": has_next, "end_cursor": cursor}}}}}


# ------------------------------------------------------------------- parsing
def test_parse_nodes():
    reel = parse_graphql_node(gql_node("REEL1", True, product_type="clips")["node"])
    assert reel.url == "https://www.instagram.com/reel/REEL1/" and reel.is_video
    img = parse_graphql_node(gql_node("IMG01", False)["node"])
    assert not img.is_video and img.reason == "publicação só com imagem"
    car = parse_graphql_node(gql_node("CAR01", False, "GraphSidecar", children=[False, True])["node"])
    assert car.is_video and car.url == "https://www.instagram.com/p/CAR01/"
    car2 = parse_graphql_node(gql_node("CAR02", False, "GraphSidecar", children=[False])["node"])
    assert not car2.is_video and car2.reason == "carrossel sem vídeos"
    assert parse_feed_item({"code": "F1", "media_type": 2, "product_type": "clips"}).is_video
    assert parse_feed_item({"code": "F2", "media_type": 8, "carousel_media": [{"media_type": 1}]}).is_video is False
    assert parse_graphql_node({}) is None


# ------------------------------------------------------------ listagem perfil
def test_list_profile_with_pagination(fake_engine):
    fake_engine.json_responses = [
        profile_response([gql_node("A0001", True), gql_node("A0002", False)], has_next=True, cursor="c1", count=5),
        {"items": [{"code": "A0003", "media_type": 2}, {"code": "A0002", "media_type": 1}],
         "more_available": True, "next_max_id": "c2"},
        {"items": [{"code": "A0004", "media_type": 8, "carousel_media": [{"media_type": 2}]}],
         "more_available": False},
    ]
    listing = IG.list_profile("nasa", fake_engine.fetch_json, limit=50, sleep=lambda s: None)
    assert [e.media_id for e in listing.entries] == ["A0001", "A0002", "A0003", "A0004"]
    assert listing.complete and listing.next_cursor is None and listing.total_posts == 5
    assert "max_id=c1" in fake_engine.fetched[1] and "528817151" in fake_engine.fetched[1]


def test_list_profile_respects_limit(fake_engine):
    fake_engine.json_responses = [profile_response([gql_node(f"B000{i}", True) for i in range(5)], True, "cur")]
    listing = IG.list_profile("nasa", fake_engine.fetch_json, limit=3, sleep=lambda s: None)
    assert len(listing.entries) == 3 and listing.next_cursor == "cur" and "Limite" in listing.message


def test_list_profile_partial_when_login_wall_on_page_two(fake_engine):
    fake_engine.json_responses = [
        profile_response([gql_node("C0001", True)], has_next=True, cursor="c1"),
        HttpStatusError(401, '{"message":"login_required","require_login":true}', "u"),
    ]
    listing = IG.list_profile("nasa", fake_engine.fetch_json, sleep=lambda s: None)
    assert len(listing.entries) == 1 and not listing.complete and listing.next_cursor == "c1"
    assert "sessão" in listing.message


@pytest.mark.parametrize("response, exc", [
    (HttpStatusError(404, "", "u"), RemovedError),
    (HttpStatusError(401, '{"message":"Please wait a few minutes before you try again.","require_login":true}',
                     "u"), RateLimitedError),
    (HttpStatusError(429, "", "u"), RateLimitedError),
    (HttpStatusError(401, '{"require_login":true}', "u"), LoginRequiredError),
    (HttpStatusError(500, "", "u"), NetworkError),
    ({"data": {"user": None}}, RemovedError),
])
def test_list_profile_errors(fake_engine, response, exc):
    fake_engine.json_responses = [response]
    with pytest.raises(exc) as info:
        IG.list_profile("nasa", fake_engine.fetch_json, sleep=lambda s: None)
    assert info.value.user_message


def test_login_required_message_explains_safe_session(fake_engine):
    fake_engine.json_responses = [HttpStatusError(401, '{"require_login":true}', "u")]
    with pytest.raises(LoginRequiredError) as info:
        IG.list_profile("nasa", fake_engine.fetch_json, sleep=lambda s: None)
    msg = info.value.user_message
    assert "cookies" in msg and "senha" in msg


def test_private_profile_not_bypassed(fake_engine):
    fake_engine.json_responses = [profile_response([], private=True, count=120)]
    with pytest.raises(AccessRestrictedError, match="privado"):
        IG.list_profile("secreto", fake_engine.fetch_json, sleep=lambda s: None)
    assert len(fake_engine.fetched) == 1   # não tenta outras rotas


def test_list_profile_cancel(fake_engine):
    fake_engine.json_responses = [profile_response([gql_node("D0001", True)], True, "c1")]
    cancel = threading.Event()
    cancel.set()
    with pytest.raises(CancelledError):
        IG.list_profile("nasa", fake_engine.fetch_json, cancel=cancel, sleep=lambda s: None)


# ------------------------------------------------------------------ serviço
def test_enqueue_and_download(service, fake_engine, settings_store):
    service.start()
    t = service.enqueue("https://youtu.be/aqz-KE-bpKQ", DownloadOptions(quality="720"))
    assert service.queue.wait_idle(5)
    t = service.queue.get(t.id)
    assert t.status == TaskStatus.COMPLETED and t.progress == 1.0
    assert t.file_paths and "YouTube" in t.file_paths[0]
    url, opts = fake_engine.downloads[0]
    assert url == "https://www.youtube.com/watch?v=aqz-KE-bpKQ" and "[height<=720]" in opts["format"]
    assert service.history()[0].status == "completed"


def test_duplicate_against_history(service):
    service.start()
    service.enqueue("https://youtu.be/aqz-KE-bpKQ")
    assert service.queue.wait_idle(5)
    service.queue.clear_finished()
    with pytest.raises(DuplicateError, match="anteriormente"):
        service.enqueue("https://www.youtube.com/watch?v=aqz-KE-bpKQ")
    assert service.enqueue("https://youtu.be/aqz-KE-bpKQ", force=True)


def test_errors_are_translated_per_platform(service, fake_engine):
    url = "https://www.instagram.com/p/PRIV001/"
    fake_engine.errors[url] = [LoginRequiredError(detail="This content is only available for registered users "
                                                         "who follow this account")]
    service.start()
    t = service.enqueue(url)
    assert service.queue.wait_idle(5)
    t = service.queue.get(t.id)
    assert t.status == TaskStatus.ERROR and t.error_code == "access_restricted"
    assert "privada" in t.error_message


def test_carousel_with_only_images(service, fake_engine):
    url = "https://www.instagram.com/p/IMGONLY/"
    fake_engine.skipped[url] = ["1: imagem", "2: imagem"]
    service.start()
    t = service.enqueue(url)
    assert service.queue.wait_idle(5)
    assert service.queue.get(t.id).error_code == NoVideoError.code.value


def test_enqueue_many_mixed(service):
    text = "\n".join([
        "https://www.instagram.com/reel/AAAAA1/",
        "https://www.instagram.com/p/AAAAA1/",          # duplicata (mesmo código)
        "https://vimeo.com/1",                          # plataforma não suportada
        "isto não é url",
        "https://x.com/u/status/1234567890",
        "https://www.tiktok.com/@user/video/7234567890123456789",
    ])
    result = service.enqueue_many(text)
    assert len(result.added) == 3
    assert {u for u, _ in result.errors} == {"https://www.instagram.com/p/AAAAA1/", "https://vimeo.com/1",
                                             "isto", "não", "é", "url"}


def test_collection_expansion(service, fake_engine):
    url = "https://www.youtube.com/playlist?list=PLabcdefghij"
    fake_engine.info[url] = {"title": "Minha Playlist", "_type": "playlist", "entries": [
        {"id": "aqz-KE-bpKQ", "title": "um"}, {"id": "jNQXAC9IVRw", "title": "dois"},
        {"id": "dQw4w9WgXcQ", "title": "[Private video]"}, {"id": "bad"}]}
    result = service.enqueue_collection(url)
    assert len(result.added) == 2 and len(result.skipped) == 1
    assert all(t.subdir == "Minha Playlist" for t in result.added)


def test_enqueue_rejects_collections_directly(service):
    with pytest.raises(UnsupportedContentError):
        service.enqueue("https://www.instagram.com/nasa/")


def test_process_instagram_profile_report(service, fake_engine, no_sleep):
    fake_engine.json_responses = [profile_response([
        gql_node("V00001", True, product_type="clips"), gql_node("V00002", True), gql_node("I00001", False),
        gql_node("S00001", False, "GraphSidecar", children=[False, True]),
    ])]
    fake_engine.errors["https://www.instagram.com/p/V00002/"] = [UnavailableError()]
    service.start()
    report = service.process_instagram_profile("https://www.instagram.com/NASA/")
    assert report.posts_identified == 4 and report.videos_found == 3 and report.queued == 3
    assert service.queue.wait_idle(5)
    assert wait_for(lambda: service.profile_report(report.run_id).pending == 0)
    report = service.profile_report(report.run_id)
    assert report.completed == 2
    assert [u for u, _ in report.skipped] == ["https://www.instagram.com/p/I00001/"]
    assert report.failed == [("https://www.instagram.com/p/V00002/", UnavailableError.default_message)]
    assert report.status == "concluído"
    tasks = service.queue.tasks()
    assert all(t.group == "@nasa" and t.subdir == "nasa" for t in tasks)
    assert all("/Instagram/nasa/" in t.file_paths[0] for t in tasks if t.file_paths)
    text = report.as_text()
    for label in ("Publicações identificadas: 4", "Vídeos encontrados: 3", "Downloads concluídos: 2",
                  "Itens ignorados: 1", "URLs que falharam: 1"):
        assert label in text


def test_profile_failure_is_reported(service, fake_engine, no_sleep):
    fake_engine.json_responses = [HttpStatusError(401, '{"require_login":true}', "u")]
    report = service.process_instagram_profile("https://www.instagram.com/nasa/")
    assert report.status == "falhou" and "sessão" in report.message
    assert report.posts_identified == 0


def test_profile_resume_after_partial_listing(service, fake_engine, no_sleep):
    fake_engine.json_responses = [
        profile_response([gql_node("R00001", True)], has_next=True, cursor="c1"),
        HttpStatusError(429, "", "u"),
    ]
    fake_engine.errors["https://www.instagram.com/p/R00001/"] = [UnavailableError()]
    service.start()
    report = service.process_instagram_profile("https://www.instagram.com/nasa/")
    assert report.status in ("parcial", "em andamento") and report.videos_found == 1
    assert service.queue.wait_idle(5)
    assert wait_for(lambda: len(service.profile_report(report.run_id).failed) == 1)

    # retomada: continua do cursor salvo e repete o item que falhou
    fake_engine.json_responses = [{"items": [{"code": "R00002", "media_type": 2}], "more_available": False}]
    report = service.resume_profile(report.run_id)
    assert "max_id=c1" in fake_engine.fetched[-1]
    assert service.queue.wait_idle(5)
    assert wait_for(lambda: service.profile_report(report.run_id).completed == 2)
    final = service.profile_report(report.run_id)
    assert final.videos_found == 2 and final.failed == [] and final.status == "concluído"


def test_profile_skips_already_downloaded(service, fake_engine, no_sleep):
    service.start()
    service.enqueue("https://www.instagram.com/reel/DUP001/")
    assert service.queue.wait_idle(5)
    fake_engine.json_responses = [profile_response([gql_node("DUP001", True), gql_node("NEW001", True)])]
    report = service.process_instagram_profile("https://www.instagram.com/nasa/")
    assert len(report.skipped) == 1 and "anteriormente" in report.skipped[0][1]
    assert report.queued == 1


def test_cancel_running_download_through_service(service, fake_engine):
    fake_engine.step_delay = 0.2
    fake_engine.steps = 50
    service.start()
    t = service.enqueue("https://youtu.be/aqz-KE-bpKQ")
    assert wait_for(lambda: service.queue.get(t.id).status == TaskStatus.DOWNLOADING)
    service.cancel(t.id)
    assert wait_for(lambda: service.queue.get(t.id).status == TaskStatus.CANCELLED)
    assert service.history()[0].status == "cancelled"


def test_secure_cookies_file(tmp_path, service):
    cookie = tmp_path / "cookies.txt"
    cookie.write_text("# Netscape HTTP Cookie File\n")
    cookie.chmod(0o644)
    msg = service.secure_cookies_file(cookie)
    assert "0600" in msg and (cookie.stat().st_mode & 0o777) == 0o600
    assert service.secure_cookies_file(cookie) is None
