import pytest

from lobby_manager import THEME_DARK, THEME_LIGHT


def test_themes_define_the_same_colors():
    # 한쪽 테마에만 있는 색은 다른 테마로 바꾸는 순간 KeyError 가 된다
    assert THEME_LIGHT.keys() == THEME_DARK.keys()


def test_framed_fills_outside_with_background_and_edges_with_trim():
    Image = pytest.importorskip("PIL.Image")
    from center_art import framed

    result = framed(Image.new("RGB", (40, 20), "#00FF00"), (200, 100), "#112233", "#AA8800")
    assert result.size == (200, 100)
    assert result.getpixel((0, 0)) == (0x11, 0x22, 0x33)    # 둥근 모서리 바깥은 배경
    assert result.getpixel((100, 1)) == (0xAA, 0x88, 0x00)  # 액자 테두리
    assert result.getpixel((100, 50)) == (0, 255, 0)        # 그림


def test_click_cycles_skins_in_order_and_remembers_the_last(tmp_path, monkeypatch):
    Image = pytest.importorskip("PIL.Image")
    import center_art

    for number in (0, 2, 10):  # 번호 순서: 문자열 순서라면 10 이 2 보다 앞선다
        Image.new("RGB", (4, 4)).save(tmp_path / f"Lulu_{number}.jpg")
    monkeypatch.setattr(center_art, "ART_DIR", str(tmp_path))
    art = center_art.CenterArt.__new__(center_art.CenterArt)
    art.picture, art.schedule = None, lambda: None
    assert art.saved_skin() == "Lulu_0.jpg"  # 처음에는 기본 스킨
    shown = []
    for _ in range(4):
        art.next_skin()
        shown.append(art.saved_skin())
    assert shown == ["Lulu_0.jpg", "Lulu_2.jpg", "Lulu_10.jpg", "Lulu_0.jpg"]
    art.next_skin()
    restarted = center_art.CenterArt.__new__(center_art.CenterArt)
    restarted.picture, restarted.schedule = None, lambda: None
    assert restarted.show(restarted.saved_skin())  # 다시 켜면 마지막 스킨
    assert restarted.picture.filename.endswith("Lulu_2.jpg")


def test_ornaments_are_drawn_around_the_frame():
    Image = pytest.importorskip("PIL.Image")
    from center_art import GLYPHS, PAD, decorated, glyph

    assert all(glyph(name, 40).getbbox() for name in GLYPHS)  # 빈 그림이 없다
    result = decorated(Image.new("RGB", (40, 20), "#00FF00"), (400, 200), "#112233", "#AA8800")
    assert result.size == (400 + 2 * PAD, 200 + PAD)
    assert result.getpixel((PAD + 200, PAD + 100)) == (0, 255, 0)             # 그림은 PAD 만큼 안쪽
    assert (0xAA, 0x88, 0x00) in set(result.crop((0, 0, 400, PAD - 4)).getdata())  # 액자 위에 걸터앉은 장식


def test_broken_skin_or_record_never_blocks(tmp_path, monkeypatch):
    Image = pytest.importorskip("PIL.Image")
    import center_art

    for number in (0, 1, 2):
        Image.new("RGB", (4, 4)).save(tmp_path / f"Lulu_{number}.jpg")
    (tmp_path / "Lulu_1.jpg").write_bytes(b"garbage")    # 깨진 스킨
    (tmp_path / "Lulu_copy.jpg").write_bytes(b"")        # 손으로 넣은 파일
    (tmp_path / "Lulu_².jpg").write_bytes(b"")           # isdigit 은 통과하지만 int() 는 못 읽는 이름
    monkeypatch.setattr(center_art, "ART_DIR", str(tmp_path))
    art = center_art.CenterArt.__new__(center_art.CenterArt)
    art.picture, art.schedule = None, lambda: None
    for record in (b"\x00\x00", b"\xff\xfe\x00", b"Lulu.png", b"../Lulu_0.jpg"):  # 깨졌거나 스킨이 아닌 기록
        (tmp_path / "last_skin.txt").write_bytes(record)
        assert art.saved_skin() == "Lulu_0.jpg"
    art.show("Lulu_0.jpg")
    art.next_skin()
    assert art.picture.filename.endswith("Lulu_2.jpg")  # 깨진 1번을 건너뛴다
