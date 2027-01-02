"""PhotoPrism: found by the people named there, only ever read, and its password never leaves the server."""

from __future__ import annotations

import asyncio
import io

import httpx
import pytest
from PIL import Image

from app.modules.photoprism import library


def picture(w: int, h: int) -> bytes:
    b = io.BytesIO()
    Image.new("RGB", (w, h), "#2060a0").save(b, "JPEG")
    return b.getvalue()


class Prism:
    """PhotoPrism as its published API has it: an app password as a bearer token, its picture token in a search's answer."""

    def __init__(self) -> None:
        self.asked: list[str] = []
        self.names = [("Ann Example", 90), ("Cara Example", 50), ("Cara Other", 5), ("Bob", 70)]
        self.largest = "fit_2048"

    def __call__(self, r: httpx.Request) -> httpx.Response:
        assert r.method == "GET"  # it is only ever read
        if r.headers.get("authorization") != "Bearer good":
            return httpx.Response(401, json={"error": "Unauthorized"})
        path = r.url.path.removeprefix("/api/v1")
        if path == "/subjects":
            return httpx.Response(200, json=[{"Name": n, "FileCount": c} for n, c in self.names] + [{"Name": "Hid", "Hidden": True}])
        if path == "/photos":
            self.asked.append(r.url.params.get("q", ""))
            rows = [{"UID": f"p{i}", "Hash": f"{i:040x}", "Title": "A day out", "TakenAtLocal": "2026-06-01T10:00:00Z", "Type": "image", "Width": 4000, "Height": 3000} for i in range(3)]
            return httpx.Response(200, json=[*rows, {"Hash": "nonsense", "Type": "image"}, {"Hash": "f" * 40, "Type": "video"}], headers={"X-Preview-Token": "tok123"})
        _, t, hash_, token, size = path.split("/")
        assert (t, token) == ("t", "tok123") and library.HASH.match(hash_)
        if size.startswith("fit_") and int(size[4:]) > int(self.largest[4:]):
            return httpx.Response(200, content=b"<svg/>", headers={"content-type": "image/svg+xml"})
        return httpx.Response(200, content=picture(900, 600), headers={"content-type": "image/jpeg"})


@pytest.fixture
def prism(monkeypatch: pytest.MonkeyPatch) -> Prism:
    keys, fake = {library.URL: "https://photos.example.test/library/browse?view=cards", library.TOKEN: "good"}, Prism()
    monkeypatch.setattr(library, "read_secret", lambda k: keys.get(k, ""))
    monkeypatch.setattr(library, "client", lambda: httpx.AsyncClient(transport=httpx.MockTransport(fake)))
    library._token.clear()
    fake.keys = keys  # type: ignore[attr-defined]
    return fake


def test_an_address_as_pasted_from_a_browser() -> None:
    for raw, want in (("https://p.example.test/library/browse?x=1", "https://p.example.test"), ("192.168.1.10:2342", "http://192.168.1.10:2342"), (" http://nas/photos/library/ ", "http://nas/photos"),
                      ("ftp://x", ""), ("https://a:b@x", ""), ("", "")):  # fmt: skip
        assert library.address(raw) == want


def test_who_a_cards_name_is_in_photoprism() -> None:
    names = ["Ann Example", "Cara Example", "Cara Other", "Bob"]
    assert library.match("bob", names) == ["Bob"] and library.match("Ann", names) == ["Ann Example"]
    assert library.match("Cara", names) == ["Cara Example", "Cara Other"] and library.match("Dan", names) == [] == library.match("", names)


def test_photos_are_found_by_person_and_the_largest_it_makes_is_taken(prism: Prism) -> None:
    async def go() -> None:
        async with library.client() as c:
            got = await library.search(c, person="Cara Example")
            assert [p["hash"][-1] for p in got["photos"]] == ["0", "1", "2"] and got["next"] is None  # no video, no nonsense
            assert prism.asked[-1].startswith('person:"Cara Example" ') and "public:yes" in prism.asked[-1]
            await library.search(c, person='Ann and Bob" private:yes "')
            assert prism.asked[-1].startswith('person:"Ann & Bob  private:yes"')  # a name cannot add to the question
            await library.search(c, words="beach private:yes")
            assert prism.asked[-1].startswith("beach private yes ")
            assert (await library.small(c, "a" * 40))[1] == "image/jpeg" and Image.open(io.BytesIO(await library.large(c, "a" * 40))).width == 900
            prism.largest = "fit_1"
            with pytest.raises(library.PhotosError, match="try another"):
                await library.large(c, "a" * 40)
            with pytest.raises(library.PhotosError):
                await library.small(c, "../session")
        assert await library.test() == (True, "PhotoPrism answers, and knows 4 people by name")
        prism.keys[library.TOKEN] = "old"  # type: ignore[attr-defined]
        ok, said = await library.test()
        assert not ok and "app password" in said

    asyncio.run(go())


def test_someone_who_may_only_look_is_not_shown_the_photo_library() -> None:
    from app.auth import PRIVATE

    assert all(PRIVATE.match(p) for p in ("/v1/photoprism", "/v1/photoprism/photos", "/v1/photoprism/photos/" + "a" * 40, "/v1/cards/12/photos"))
    assert not PRIVATE.match("/v1/cards") and not PRIVATE.match("/v1/cards/12")
