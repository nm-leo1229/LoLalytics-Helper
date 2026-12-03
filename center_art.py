"""룰루 그림: 챔피언 추천 탭 가운데의 스킨 일러스트(누르면 다음 스킨, 마지막 스킨을 기억)와 직접 그린 선 장식.

가운데는 롤 클라이언트를 올려 두는 자리라 기능이 있는 위젯을 둘 수 없다. 그래서 가려져도 되는 그림만 둔다.
그림은 처음 실행할 때 Riot Data Dragon 에서 한 번 받아 실행 폴더의 lulu_art 에 둔다 (저장소에는 넣지 않는다).
"""
import glob
import itertools
import json
import math
import os
import threading
import tkinter as tk
import urllib.request

from common import TITLE_FONT, resolve_resource_path

try:
    from PIL import Image, ImageDraw, ImageTk
except ImportError:  # Pillow 는 선택적 의존성: 없으면 안내 문구만 보인다
    Image = None

DDRAGON = "https://ddragon.leagueoflegends.com"
ART_DIR = resolve_resource_path("lulu_art")
DEFAULT_SPLASH = "Lulu_0.jpg"
LAST_SKIN_FILE = "last_skin.txt"  # 마지막으로 보던 스킨 파일 이름 (ART_DIR 안)
HINT = "롤 클라이언트는 이 자리에 올려 두세요"
CLICK_HINT = "누르면 다음 스킨"
MARGIN = 24       # 양쪽 팀 열과 그림 사이
MIN_WIDTH = 320   # 이보다 좁으면 그림 없이 안내 문구만
HINT_HEIGHT = 30  # 안내 문구만 보일 때의 높이
RADIUS = 18       # 액자 모서리
TRIM = 3          # 액자 테두리 두께
SMOOTH = 3        # 모서리를 이 배율로 그린 뒤 줄여 계단 현상을 없앤다
PAD = 48          # 액자 위와 양옆에 장식이 걸터앉는 자리
TITLE_GLYPH = 14  # 탭 이름·묶음 제목 앞 장식의 크기: 글자 높이를 넘으면 줄이 높아진다
WATERMARK = 200   # 빈자리가 넓은 묶음에 흐리게 까는 큰 장식의 크기
WATERMARKS = {"카운터 가중치": "hat", "시너지 가중치": "squirrel"}  # 제목: 장식
TITLE_GLYPHS = {"우리팀": "hat", "상대팀": "squirrel", "나의 라인": "staff"}  # 나머지 제목은 돌아가며 단다


def spiral(cx, cy, r0, r1, start, turns, steps=24):
    return [(cx + (r0 + (r1 - r0) * i / steps) * math.cos(math.radians(start + 360 * turns * i / steps)),
             cy + (r0 + (r1 - r0) * i / steps) * math.sin(math.radians(start + 360 * turns * i / steps)))
            for i in range(steps + 1)]


def mirror(points):
    return [(100 - x, y) for x, y in points]


WING_UP = [(49, 48), (38, 30), (22, 14), (10, 12), (14, 30), (30, 44), (49, 51)]
WING_DOWN = [(49, 54), (34, 56), (22, 68), (24, 78), (38, 72), (49, 59)]
# 직접 그린 장식. 100x100 칸 좌표: lines 는 점들을 지나는 곡선, rings·dots·stars 는 (x, y, 반지름)
GLYPHS = {
    "hat": {"lines": [[(22, 70), (29, 48), (41, 29), (57, 16), (72, 12), (82, 19), (81, 30), (72, 33), (67, 27)],
                      [(60, 27), (68, 46), (76, 70)],
                      [(6, 74), (28, 68), (50, 66), (72, 68), (94, 74), (72, 84), (50, 87), (28, 84), (6, 74)],
                      [(31, 47), (48, 52), (67, 45)], [(43, 28), (53, 33), (62, 31)]],
            "stars": [(90, 40, 7), (12, 36, 5)]},
    "staff": {"lines": [[(36, 97), (40, 72), (47, 50)] + spiral(60, 32, 22, 3, 126, 1.6)[1:]],
              "stars": [(22, 28, 8), (88, 66, 6), (16, 62, 4)]},
    "pix": {"lines": [WING_UP, mirror(WING_UP), WING_DOWN, mirror(WING_DOWN), [(50, 46), (50, 68)],
                      [(50, 68), (45, 82)], [(50, 68), (55, 82)], [(47, 33), (42, 24)], [(53, 33), (58, 24)]],
            "dots": [(50, 39, 6)], "stars": [(86, 84, 6), (12, 88, 4)]},
    "vine": {"lines": [[(96, 96), (80, 78), (70, 56)] + spiral(52, 44, 22, 3, 30, -1.5)[1:],
                       [(84, 82), (66, 84), (58, 76)] + spiral(66, 76, 8, 2, 180, 1.0)[1:],
                       [(72, 60), (84, 50), (90, 38)]],
             "stars": [(90, 28, 6), (16, 16, 7), (22, 84, 5), (44, 96, 4)]},
    # 룰루가 변이시킨 다람쥐
    "squirrel": {"lines": [[(40, 84), (22, 80), (10, 62), (12, 40), (26, 28), (40, 34), (40, 48), (30, 50)],
                           [(40, 84), (36, 66), (44, 52), (56, 46)], [(66, 56), (68, 70), (60, 84), (40, 84)],
                           [(58, 30), (60, 16), (68, 26)], [(60, 62), (70, 64)], [(52, 84), (66, 86)]],
                 "rings": [(66, 40, 14)], "dots": [(71, 37, 2.5), (80, 43, 1.5)], "stars": [(90, 14, 6)]},
}


def fetch(path):
    with urllib.request.urlopen(f"{DDRAGON}/{path}", timeout=10) as response:
        return response.read()


def download_art():
    """스킨 일러스트를 받는다. 이미 받았으면 네트워크를 쓰지 않는다."""
    # ponytail: 기본 일러스트가 있으면 다 받은 것으로 본다. 새 스킨은 lulu_art 폴더를 지우면 다시 받는다
    if os.path.exists(os.path.join(ART_DIR, DEFAULT_SPLASH)):
        return
    try:
        os.makedirs(ART_DIR, exist_ok=True)
        version = json.loads(fetch("api/versions.json"))[0]
        lulu = json.loads(fetch(f"cdn/{version}/data/en_US/champion/Lulu.json"))["data"]["Lulu"]
        files = {}
        for skin in lulu["skins"]:
            if "(" not in skin["name"]:  # 크로마는 일러스트가 따로 없다
                files[f"Lulu_{skin['num']}.jpg"] = f"cdn/img/champion/splash/Lulu_{skin['num']}.jpg"
        for name in sorted(files, key=lambda name: name == DEFAULT_SPLASH):  # 기본 일러스트는 "다 받았다"는 표시라 맨 끝에
            target = os.path.join(ART_DIR, name)
            if not os.path.exists(target):
                with open(target + ".part", "wb") as handle:
                    handle.write(fetch(files[name]))
                os.replace(target + ".part", target)  # 받다 만 파일이 그림으로 남지 않게
    except (OSError, ValueError, LookupError) as error:  # 오프라인이면 받은 데까지만 쓴다
        print(f"[WARN] Failed to download Lulu art: {error!r}")


def rounded_mask(size, inset):
    width, height = (side * SMOOTH for side in size)
    mask = Image.new("L", (width, height), 0)
    ImageDraw.Draw(mask).rounded_rectangle(
        (inset * SMOOTH, inset * SMOOTH, width - inset * SMOOTH - 1, height - inset * SMOOTH - 1),
        radius=(RADIUS - inset) * SMOOTH, fill=255)
    return mask.reduce(SMOOTH)


def framed(picture, size, background, trim):
    """picture 를 size 로 줄여 둥근 액자(trim 색 테두리)에 넣고 바깥은 background 로 채운다."""
    result = Image.new("RGB", size, background)
    result.paste(Image.new("RGB", size, trim), mask=rounded_mask(size, 0))
    result.paste(picture.resize(size, Image.LANCZOS), mask=rounded_mask(size, TRIM))
    return result


def smooth(points, steps=8):
    """주어진 점들을 지나는 부드러운 곡선 (Catmull-Rom)."""
    padded = [points[0]] + points + [points[-1]]
    curve = []
    for p0, p1, p2, p3 in zip(padded, padded[1:], padded[2:], padded[3:]):
        for step in range(steps):
            t = step / steps
            curve.append(tuple(0.5 * (2 * b + (c - a) * t + (2 * a - 5 * b + 4 * c - d) * t * t
                                      + (3 * b - a - 3 * c + d) * t ** 3) for a, b, c, d in zip(p0, p1, p2, p3)))
    return curve + [points[-1]]


def glyph(name, size, stars=True):
    """장식을 한 변이 size 픽셀인 마스크로 그린다. 색은 쓰는 쪽에서 입힌다. 작게 그릴 때는 반짝이(stars)를 뺀다."""
    scale = size * SMOOTH / 100
    width = max(2, round(size * SMOOTH / 26))
    mask = Image.new("L", (size * SMOOTH, size * SMOOTH), 0)
    draw = ImageDraw.Draw(mask)
    parts = GLYPHS[name]
    for line in parts["lines"]:
        points = [(x * scale, y * scale) for x, y in smooth(line)]
        draw.line(points, fill=255, width=width, joint="curve")
        for x, y in (points[0], points[-1]):  # 둥근 끝
            draw.ellipse((x - width / 2, y - width / 2, x + width / 2, y + width / 2), fill=255)
    for kind, style in (("rings", {"outline": 255, "width": width}), ("dots", {"fill": 255})):
        for x, y, r in parts.get(kind, ()):
            draw.ellipse(((x - r) * scale, (y - r) * scale, (x + r) * scale, (y + r) * scale), **style)
    for x, y, r in parts["stars"] if stars else ():  # 네 갈래 반짝이
        draw.polygon([((x + (r if i % 2 == 0 else r * 0.3) * math.sin(math.radians(45 * i))) * scale,
                       (y - (r if i % 2 == 0 else r * 0.3) * math.cos(math.radians(45 * i))) * scale)
                      for i in range(8)], fill=255)
    return mask.reduce(SMOOTH)


def ink(name, size, color, stars=True):
    """color 로 칠한 장식. 바탕은 투명하다."""
    image = Image.new("RGBA", (size, size), color)
    image.putalpha(glyph(name, size, stars))
    return image


def decorated(picture, size, background, trim):
    """액자(framed) 둘레에 장식을 걸터앉힌다. 결과는 위와 양옆으로 PAD 만큼 크다."""
    width, height = size
    result = Image.new("RGB", (width + 2 * PAD, height + PAD), background)
    result.paste(framed(picture, size, background, trim), (PAD, PAD))
    for name, glyph_size, angle, x, y in (("hat", 76, 14, PAD - 30, -8), ("squirrel", 54, 0, width - 110, 1),
                                          ("pix", 46, -12, width + PAD - 14, -4),
                                          ("staff", 70, -8, width + PAD - 30, height + PAD - 76),
                                          ("vine", 64, 0, PAD - 46, height + PAD - 66)):
        mask = glyph(name, glyph_size).rotate(angle, resample=Image.BICUBIC, expand=True)
        result.paste(trim, (x, y), mask)
    return result


class CenterArt:
    def __init__(self, parent, app):
        self.parent = parent
        self.app = app
        self.picture = None   # 지금 보여 주는 스킨 일러스트 (PIL)
        self.photo = None     # 캔버스에 올린 그림: 참조를 잡고 있어야 지워지지 않는다
        self.job = None
        self.marks = []       # (Label, 장식 이름, 크기, 테마 색 이름)
        self.canvas = tk.Canvas(parent, highlightthickness=0, bd=0)
        # place 로 띄운다: 양쪽 팀 열의 grid 배치에 끼어들지 않는다. 팀 열보다 먼저 만들어 그 아래에 깔린다
        self.canvas.place(relx=0.5, rely=0.5, anchor="center")
        parent.bind("<Configure>", lambda _event: self.schedule(), add="+")
        self.canvas.tag_bind("art", "<Button-1>", lambda _event: self.next_skin())  # 그림이 보일 때만
        self.canvas.tag_bind("art", "<Enter>", lambda _event: self.canvas.configure(cursor="hand2"))
        self.canvas.tag_bind("art", "<Leave>", lambda _event: self.canvas.configure(cursor=""))
        if Image:
            loader = threading.Thread(target=download_art, daemon=True)
            loader.start()
            self.wait_for(loader)

    def wait_for(self, loader):
        """마지막으로 보던 스킨을 띄운다. 처음 실행이면 받기가 끝날 때(기본 스킨은 맨 끝에 온다)까지 기다린다."""
        waiting = loader.is_alive()  # 먼저 읽는다: 끝난 뒤의 마지막 한 번까지 그리도록
        if not self.picture and not self.show(self.saved_skin()) and not waiting:
            self.next_skin()  # 적어 둔 스킨 파일이 없어졌다: 첫 스킨부터
        if waiting:
            self.canvas.after(300, self.wait_for, loader)

    @staticmethod
    def skins():
        """받아 둔 스킨 파일 이름을 스킨 번호 순서로."""
        names = [os.path.basename(path) for path in glob.glob(os.path.join(glob.escape(ART_DIR), "Lulu_*.jpg"))]
        return sorted((name for name in names if name[5:-4].isdecimal() and name[5:-4].isascii()), key=lambda name: int(name[5:-4]))

    @classmethod
    def saved_skin(cls):
        try:
            with open(os.path.join(ART_DIR, LAST_SKIN_FILE), encoding="utf-8") as handle:
                name = handle.read().strip()
        except (OSError, ValueError):  # 처음 실행이거나 기록 파일이 깨졌다
            return DEFAULT_SPLASH
        return name if name in cls.skins() else DEFAULT_SPLASH

    def next_skin(self):
        """다음 번호의 스킨으로 바꾸고, 다음 실행에도 이 스킨이 뜨게 적어 둔다."""
        skins = self.skins()
        if not skins:
            return
        current = os.path.basename(getattr(self.picture, "filename", ""))
        start = skins.index(current) + 1 if current in skins else 0
        for name in (skins[(start + step) % len(skins)] for step in range(len(skins))):
            if self.show(name):  # 깨진 파일은 건너뛴다
                break
        else:
            return
        try:
            with open(os.path.join(ART_DIR, LAST_SKIN_FILE), "w", encoding="utf-8") as handle:
                handle.write(name)
        except OSError:  # 쓰기 금지 폴더: 이번 실행에서만 바뀐다
            pass

    def show(self, name):
        """ART_DIR 의 name 그림을 띄운다. 없거나 깨졌으면 False."""
        if not Image:
            return False
        try:
            picture = Image.open(os.path.join(ART_DIR, name))
            picture.load()
        except (OSError, Image.DecompressionBombError):  # 깨진 파일
            return False
        self.picture = picture
        self.schedule()
        return True

    def decorate(self, notebook):
        """모든 탭에 장식을 단다: 탭 이름과 묶음(LabelFrame) 제목 앞의 작은 그림, 빈자리가 넓은 묶음의 큰 그림."""
        if not Image:
            return
        self.notebook = notebook
        names = itertools.cycle(GLYPHS)

        def walk(widget):
            for child in widget.winfo_children():
                if child.winfo_class() == "Labelframe" and (child.cget("labelwidget") or child.cget("text")):
                    if child.cget("labelwidget"):  # 제목 줄을 직접 만든 묶음("우리팀"): 그 줄의 첫 Label 이 제목
                        label = child.nametowidget(child.cget("labelwidget")).winfo_children()[0]
                    else:
                        label = tk.Label(child, text=child.cget("text"), font=(TITLE_FONT, 10), bd=0, pady=0)
                        child.configure(labelwidget=label)
                    name = TITLE_GLYPHS.get(label.cget("text")) or next(names)
                    if label.cget("text") in WATERMARKS:
                        mark = tk.Label(child, bd=0)
                        mark.place(relx=1.0, rely=1.0, x=-40, y=-30, anchor="se")
                        mark.lower()  # 다른 위젯과 겹치면 그 밑에 깔린다
                        self.marks.append((mark, WATERMARKS[label.cget("text")], WATERMARK, "border_color"))
                    label.configure(compound="left", text=" " + label.cget("text"))
                    self.marks.append((label, name, TITLE_GLYPH, "score_default"))
                walk(child)

        walk(notebook)
        self.paint()

    def paint(self):
        """장식을 지금 테마 색으로 (다시) 칠한다."""
        theme = self.app.current_theme
        for label, name, size, color in self.marks:
            label.image = ImageTk.PhotoImage(ink(name, size, theme[color], stars=size > TITLE_GLYPH))
            label.configure(image=label.image)
        self.tab_icons = []  # 참조를 잡고 있어야 지워지지 않는다
        for tab, name in zip(self.notebook.tabs() if self.marks else (), itertools.cycle(GLYPHS)):
            self.tab_icons.append(ImageTk.PhotoImage(ink(name, TITLE_GLYPH, theme["fg_color"], stars=False)))
            self.notebook.tab(tab, image=self.tab_icons[-1], compound="left")

    def schedule(self):
        """크기가 연달아 바뀌는 동안(구분선 드래그)에는 기다렸다가 한 번만 그린다."""
        if self.job:
            self.canvas.after_cancel(self.job)
        self.job = self.canvas.after(120, self.draw)

    def draw(self):
        self.job = None
        theme = self.app.current_theme
        free_width = self.parent.winfo_width() - sum(w.winfo_width() for w in self.parent.grid_slaves()) - 2 * MARGIN
        free_height = self.parent.winfo_height() - 2 * MARGIN
        width = 0
        if self.picture:
            ratio = self.picture.width / self.picture.height
            width = int(min(free_width - 2 * PAD, (free_height - PAD) * ratio))
        with_picture = width >= MIN_WIDTH
        size = (width, int(width / ratio)) if with_picture else (max(free_width, 1), HINT_HEIGHT)
        self.canvas.delete("all")  # 지운 그림 위의 포인터에는 <Leave> 가 오지 않는다: 커서도 되돌린다
        self.canvas.configure(cursor="")
        self.canvas.configure(bg=theme["bg_color"], width=size[0] + 2 * PAD * with_picture,
                              height=size[1] + PAD * with_picture)
        if not with_picture:
            self.canvas.create_text(size[0] // 2, HINT_HEIGHT // 2, text=HINT, fill=theme["low_sample"])
            return
        self.photo = ImageTk.PhotoImage(decorated(self.picture.convert("RGB"), size, theme["bg_color"],
                                                  theme["trim_color"]))
        self.canvas.create_image(0, 0, anchor="nw", image=self.photo, tags="art")
        for offset, color in ((1, "#1E1730"), (0, "#FFFFFF")):  # 그림자 한 겹 위에 흰 글자
            self.canvas.create_text(PAD + 22 + offset, PAD + size[1] - 16 + offset, anchor="sw", text=HINT, tags="art",
                                    fill=color, font=(TITLE_FONT, 12))
            self.canvas.create_text(PAD + size[0] - 22 + offset, PAD + 14 + offset, anchor="ne", tags="art",
                                    text=CLICK_HINT, fill=color, font=(TITLE_FONT, 10))
