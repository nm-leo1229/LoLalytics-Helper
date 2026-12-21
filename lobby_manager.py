import tkinter as tk
import threading
from tkinter import messagebox, ttk, filedialog
import json
import os
import re
import sys
import subprocess
import copy
import ctypes
import logging
import webbrowser
from pathlib import Path
from collections import Counter, defaultdict
from bottom_blind import STYLE_LANES, load_lane_snapshot
from center_art import CenterArt
from op_duos_tab import HIGHLIGHT_MIN_GAMES, HIGHLIGHT_WIN_RATE, OpDuosTab
from ignore_tab import IgnoreTab
from my_champions_tab import MyChampionsTab, load_lane_champions, load_my_champions, save_lane_champions
from game_results import MATCH_HISTORY_PATH, fill_results, history_games, pending_snapshots
from banpick_stats import DUO_PARTNER, duo_pairs, load_region, regional_profiles, table_inflations, worst_matchups
from pick_turn import local_lane, pick_turn, turn_record
from pre_pick_tab import PRE_PICK_MIN_WIN_RATE, PrePickTab
from stats_tab import add_stats_tab
from counter_synergy_tab import CounterSynergyTab
from credits_tab import CreditsTab
from data_update import data_lock, installed_sha, update_data
from weight_settings_tab import LANE_DISPLAY_NAMES, WeightSettingsTab, load_weight_settings
from common import (
    resolve_resource_path,
    AutocompletePopup,
    ScoreTooltip,
    LANES,
    COUNTER_LOW_GAMES_DEFAULT,
    SYNERGY_LOW_GAMES_DEFAULT,
    LOW_SAMPLE_COLOR,
    NORMAL_SAMPLE_COLOR,
    TITLE_FONT,
    WARNING_ICON
)

try:
    import requests
    import urllib3
    import threading
    import time
except ImportError:  # requests는 선택적 의존성
    requests = None
    urllib3 = None
    threading = None
    time = None

ALIAS_FILE = resolve_resource_path("champion_aliases.json")
IGNORED_CHAMPIONS_FILE = resolve_resource_path("ignored_champions.json")
CLIENT_ALIASES = {"MonkeyKing": "Wukong"}  # 클라이언트 챔피언 목록의 alias 가 데이터 이름과 다른 챔피언
AP_CHAMPIONS_FILE = resolve_resource_path("ap_champions.json")  # 주 피해가 마법 피해인 딜러
AP_WARNING_COUNT = 2  # 아군 AP 딜러가 이만큼 이상이면 경고
UI_SETTINGS_FILE = resolve_resource_path("ui_settings.json")
LOG_DIR = Path(resolve_resource_path("logs"))
LOG_DIR.mkdir(parents=True, exist_ok=True)
LCU_LOG_FILE = LOG_DIR / "lcu_responses.log"
DEBUG_DATA_DIR = Path(resolve_resource_path("debug_data"))
DEBUG_DATA_DIR.mkdir(parents=True, exist_ok=True)
RESULT_CHECK_INTERVAL = 120  # 픽창 밖에서 승패를 채우러 클라이언트 전적을 읽는 간격(초)
APP_ROOT = Path(__file__).resolve().parent
DEBUG_LOG_PATH = APP_ROOT / ".cursor" / "debug.log"
DEBUG_LOG_PATH.parent.mkdir(parents=True, exist_ok=True)

LCU_LOGGER = logging.getLogger("lcu_trace")
if not LCU_LOGGER.handlers:
    LCU_LOGGER.setLevel(logging.DEBUG)
    _file_handler = logging.FileHandler(LCU_LOG_FILE, encoding="utf-8")
    _file_handler.setFormatter(logging.Formatter("%(asctime)s [%(levelname)s] %(message)s"))
    LCU_LOGGER.addHandler(_file_handler)
    LCU_LOGGER.propagate = False

RECOMMEND_LOW_SAMPLE_TAG = "데이터 부족"
RECOMMEND_HIGH_SAMPLE_TAG = "신뢰도 높음"
RECOMMEND_FULL_COUNTER_TAG = "올카운터"
RECOMMEND_OP_SYNERGY_TAG = "OP 시너지"
RECOMMEND_PRE_PICK_TAG = "선픽 카드"
RECOMMEND_COUNTER_RANK_TAG = "카운터 {}위"
RECOMMEND_SYNERGY_RANK_TAG = "시너지 {}위"

def combine_scores(synergy_sum, synergy_weight_sum, counter_sum, counter_weight_sum):
    """(시너지 점수, 카운터 점수, 최종 점수). 점수는 가중치 합으로 나눈 평균이다."""
    synergy_score = synergy_sum / synergy_weight_sum if synergy_weight_sum > 0 else 0.0
    counter_score = counter_sum / counter_weight_sum if counter_weight_sum > 0 else 0.0
    if synergy_score and counter_score:
        # 둘 다 있으면 가중치를 한 저울에 올려 합친다: 가중치가 작은 쪽(시너지)이 최종 점수에 덜 반영된다.
        # 점수대는 그대로 두려고 2를 곱한다 (가중치 합이 같으면 시너지 점수 + 카운터 점수와 같은 값).
        total = 2 * (synergy_sum + counter_sum) / (synergy_weight_sum + counter_weight_sum)
    else:
        total = synergy_score + counter_score
    return synergy_score, counter_score, total


def load_app_version() -> str:
    """VERSION 파일을 읽어 앱 버전을 반환합니다."""
    candidates = [
        APP_ROOT / "VERSION",
        Path(resolve_resource_path("VERSION")),
    ]
    for candidate in candidates:
        try:
            with open(candidate, "r", encoding="utf-8") as f:
                version = f.read().strip()
                if version:
                    return version
        except OSError:
            continue
    return "v0.0.0"

APP_VERSION = load_app_version()

# 테마 정의 (룰루 에디션): 색은 룰루 기본 일러스트에서 골랐다 - 보라 머리, 금테 두른 모자, 숲의 초록, 픽스의 분홍빛
THEME_LIGHT = {
    "name": "light",
    "bg_color": "#F4EEFB",       # 픽스 날개빛 안개
    "fg_color": "#2A1E4A",       # 룰루 머리색 잉크
    "accent_color": "#DDD0F3",   # 연보라 (탭, 표 머리, 라인 버튼)
    "select_color": "#E6D5FA",   # 선택한 줄
    "highlight_color": "#F3D57C",  # 모자 금테 (선택한 탭, 내 라인)
    "border_color": "#C7B5E6",
    "trim_color": "#C9A44C",     # 묶음 테두리
    "button_color": "#5B3A9B",   # 보라
    "button_fg": "#FFFFFF",
    "button_active_bg": "#7450B8",
    "button_pressed_bg": "#45297A",
    "disabled_fg": "#B9A6DC",    # 보라 버튼 위에서도 읽히는 흐린 글자
    "entry_bg": "#FFFFFF",
    "entry_fg": "#2A1E4A",
    "treeview_bg": "#FFFFFF",
    "treeview_heading_bg": "#DDD0F3",
    "low_sample": "#7A6C96",
    "normal_sample": "#2A1E4A",
    "tooltip_bg": "#FFF6DC",
    "tooltip_fg": "#2A1E4A",
    "titlebar_bg": "#5B3A9B",
    "titlebar_fg": "#FFFFFF",
    "score_default": "#5B3A9B",
    "score_high": "#2B7A30",     # 숲의 초록
    "score_medium": "#9A5600",
    "score_low": "#B3243B",      # 모자의 진홍
    "turn_now": "#D9480F",       # 지금 고르는 차례 (주황)
    "turn_next": "#5B3A9B",      # 다음 차례 (보라)
}

THEME_DARK = {
    "name": "dark",
    "bg_color": "#1E1730",       # 밤의 숲
    "fg_color": "#E9E1F7",
    "accent_color": "#382B5C",
    "select_color": "#56408C",
    "highlight_color": "#8E2F52",  # 모자의 진홍 (선택한 탭, 내 라인)
    "border_color": "#4A3A75",
    "trim_color": "#8A7036",
    "button_color": "#6A4BB3",
    "button_fg": "#FFFFFF",
    "button_active_bg": "#8263C9",
    "button_pressed_bg": "#553A96",
    "disabled_fg": "#CDC0EE",
    "entry_bg": "#2B2145",
    "entry_fg": "#E9E1F7",
    "treeview_bg": "#241B3A",
    "treeview_heading_bg": "#382B5C",
    "low_sample": "#8D80A8",
    "normal_sample": "#E9E1F7",
    "tooltip_bg": "#382B5C",
    "tooltip_fg": "#E9E1F7",
    "titlebar_bg": "#2B2145",
    "titlebar_fg": "#E9E1F7",
    "score_default": "#B79CF0",
    "score_high": "#A9D86E",     # 숲의 초록
    "score_medium": "#F2C864",   # 금테
    "score_low": "#FF8FA3",
    "turn_now": "#F2C864",       # 지금 고르는 차례 (금테)
    "turn_next": "#B79CF0",      # 다음 차례 (연보라)
}

BANPICK_DEFAULT_LANES = ['jungle', 'bottom', 'support', 'middle', 'top']
BANPICK_MIN_GAMES_DEFAULT = 150  # 마스터 이상·최근 30일 데이터 기준 (에메랄드 이상 데이터에서는 900)
BANPICK_PICK_RATE_OVERRIDE = 1.5
BANPICK_HIGH_SAMPLE_THRESHOLD = 2000  # 마스터 이상·최근 30일 데이터 기준 (에메랄드 이상 데이터에서는 10000)
SYNERGY_OP_THRESHOLD = 55.0
COUNTER_RANK_MIN_PICK_RATE = 1.0  # 카운터 순위는 픽률(%)이 이 이상인 챔피언끼리만 매긴다
SYNERGY_RANK_MIN_PICK_RATE = 3.0  # 시너지 순위는 픽률(%)이 이 이상인 챔피언끼리만 매긴다
# 내 라인 -> 시너지 순위를 매길 아군 라인
SYNERGY_RANK_PARTNER_LANES = {
    "bottom": ["support"],
    "support": ["bottom"],
    "middle": ["jungle"],
    "jungle": ["middle", "top"],
    "top": ["jungle"],
}
RANK_TAG_LIMIT = 3  # 이 순위까지만 태그로 보여준다
RECOMMEND_ROW_LIMIT = 20
# 추천 표의 열: (전체 폭일 때 너비, 좌우 두 칸으로 나눴을 때 너비)
LANE_TABLE_COLUMNS = {"챔피언": (100, 110), "태그": (50, 120), "최종 점수": (10, 60), "시너지": (500, 300), "카운터": (500, 300)}
DUO_TABLE_COLUMNS = {"원딜": (110, 100), "서포터": (110, 100), "태그": (100, 100), "조합 점수": (70, 70), "듀오 승률": (120, 120),
                     "원딜 점수": (70, 70), "원딜 근거": (400, 0), "서폿 점수": (70, 70), "서포터 근거": (400, 0)}
DUO_DETAIL_COLUMNS = ("원딜 근거", "서포터 근거")  # 조합 표가 반쪽 폭이면 숨긴다
DUO_MAX_ROWS_PER_CHAMPION = 3  # 제한이 없으면 조합 표 윗줄이 한 챔피언으로 채워진다
DUO_LOW_SAMPLE_GAMES = 500
DUO_OP_TAG = "OP 듀오"
DUO_LOW_SAMPLE_TAG = f"{WARNING_ICON} 표본 적음"
TURN_LABELS = {"now": "지금 픽", "next": "다음 차례"}
TURN_SLOT_MARKS = {"now": "▶ 픽 중", "next": "▷ 다음"}  # 슬롯 제목 자리에 쓴다: '슬롯 N' 보다 넓으면 팀 열이 넓어진다
CHOSEONG_LIST = [
    "ㄱ", "ㄲ", "ㄴ", "ㄷ", "ㄸ", "ㄹ", "ㅁ", "ㅂ", "ㅃ", "ㅅ",
    "ㅆ", "ㅇ", "ㅈ", "ㅉ", "ㅊ", "ㅋ", "ㅌ", "ㅍ", "ㅎ"
]


def extract_choseong(text: str) -> str:
    choseong = []
    for char in text:
        code = ord(char)
        if 0xAC00 <= code <= 0xD7A3:
            index = (code - 0xAC00) // 588
            choseong.append(CHOSEONG_LIST[index])
        elif char.isalpha() or char.isdigit():
            choseong.append(char.lower())
    return "".join(choseong)


def alias_variants(alias: str, include_initials: bool = True) -> set[str]:
    variants = set()
    candidate = alias.strip()   
    if not candidate:
        return variants

    lower_candidate = candidate.lower()
    variants.add(lower_candidate)

    alnum_only = re.sub(r"[^0-9a-z가-힣]", "", lower_candidate)
    if alnum_only:
        variants.add(alnum_only)

    hangul_prefix_match = re.match(r"^[가-힣]+", candidate)
    if hangul_prefix_match:
        hangul_prefix = hangul_prefix_match.group(0)
        variants.add(hangul_prefix.lower())

    initials = extract_choseong(candidate)
    if include_initials and initials:
        variants.add(initials.lower())

    return variants


def contains_hangul_syllable(text: str) -> bool:
    return any(0xAC00 <= ord(ch) <= 0xD7A3 for ch in text)


def log_lcu_response(method: str, path: str, response, source: str = "watcher"):
    """LCU 응답을 필요한 정보만 추출해서 로깅합니다."""
    status = getattr(response, "status_code", "unknown")
    
    # 세션 엔드포인트인 경우 필요한 정보만 파싱
    if "/session" in path:
        try:
            data = response.json()
            # 필요한 정보만 추출
            phase = data.get("phase")
            timer_phase = data.get("timer", {}).get("phase") if isinstance(data.get("timer"), dict) else None
            my_team = data.get("myTeam", [])
            their_team = data.get("theirTeam", [])
            
            # 팀 정보 요약
            allies_summary = []
            for member in my_team[:5]:  # 최대 5명
                champ_id = member.get("championId")
                pos = member.get("assignedPosition", "")
                allies_summary.append(f"champId={champ_id},pos={pos}")
            
            enemies_summary = []
            for member in their_team[:5]:  # 최대 5명
                champ_id = member.get("championId")
                pos = member.get("assignedPosition", "")
                enemies_summary.append(f"champId={champ_id},pos={pos}")
            
            LCU_LOGGER.info(
                "[source=%s] %s %s status=%s phase=%s timer_phase=%s allies=[%s] enemies=[%s]",
                source,
                method,
                path,
                status,
                phase,
                timer_phase,
                "|".join(allies_summary),
                "|".join(enemies_summary),
            )
        except (ValueError, AttributeError, TypeError):
            # JSON 파싱 실패 시 간단히 로깅
            LCU_LOGGER.info(
                "[source=%s] %s %s status=%s body=<JSON 파싱 실패>",
                source,
                method,
                path,
                status,
            )
    elif "/all-grid-champions" in path:
        # 챔피언 그리드 엔드포인트는 간단히만 로깅
        try:
            data = response.json()
            champ_count = len(data) if isinstance(data, list) else 0
            LCU_LOGGER.info(
                "[source=%s] %s %s status=%s champions_count=%d",
                source,
                method,
                path,
                status,
                champ_count,
            )
        except (ValueError, AttributeError, TypeError):
            LCU_LOGGER.info(
                "[source=%s] %s %s status=%s",
                source,
                method,
                path,
                status,
            )
    else:
        # 기타 엔드포인트는 간단히만 로깅
        LCU_LOGGER.info(
            "[source=%s] %s %s status=%s",
            source,
            method,
            path,
            status,
        )


#region agent log helper
def agent_debug_log(hypothesis_id: str, location: str, message: str, data: dict | None = None, run_id: str = "pre-fix"):
    payload = {
        "sessionId": "debug-session",
        "runId": run_id,
        "hypothesisId": hypothesis_id,
        "location": location,
        "message": message,
        "data": data or {},
        "timestamp": int(time.time() * 1000)
    }
    try:
        with open(DEBUG_LOG_PATH, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(payload, ensure_ascii=False) + "\n")
    except Exception:
        # Debug logging 실패는 무시
        pass
#endregion


def log_lcu_error(method: str, path: str, error: Exception, source: str = "watcher"):
    LCU_LOGGER.error(
        "[source=%s] %s %s error=%s", source, method, path, error, exc_info=True
    )


def reset_lcu_log():
    """LCU 로그 파일을 초기화합니다. 새 게임 시작 시 호출됩니다."""
    try:
        # 기존 핸들러 제거
        for handler in LCU_LOGGER.handlers[:]:
            handler.close()
            LCU_LOGGER.removeHandler(handler)
        
        # 파일을 덮어쓰기 모드로 다시 열기 (기존 내용 삭제)
        _file_handler = logging.FileHandler(LCU_LOG_FILE, mode='w', encoding="utf-8")
        _file_handler.setFormatter(logging.Formatter("%(asctime)s [%(levelname)s] %(message)s"))
        LCU_LOGGER.addHandler(_file_handler)
        LCU_LOGGER.info("=== 새 게임 시작: 로그 초기화 ===")
    except Exception as exc:
        # 로그 초기화 실패해도 프로그램은 계속 실행
        print(f"[WARN] LCU 로그 초기화 실패: {exc}")


def save_game_snapshot(snapshot: dict):
    """게임 시작 시 최종 스냅샷을 저장합니다."""
    try:
        timestamp = int(time.time())
        snapshot_file = DEBUG_DATA_DIR / f"snapshot_{timestamp}.json"
        with open(snapshot_file, "w", encoding="utf-8") as f:
            json.dump(snapshot, f, ensure_ascii=False, indent=4)
        LCU_LOGGER.info(f"게임 시작 스냅샷 저장: {snapshot_file.name}")
    except Exception as exc:
        LCU_LOGGER.error(f"스냅샷 저장 실패: {exc}", exc_info=True)


def load_alias_tables():
    if not os.path.exists(ALIAS_FILE):
        print(f"[WARN] Alias file not found at {ALIAS_FILE}")
    try:
        with open(ALIAS_FILE, "r", encoding="utf-8") as handle:
            alias_data = json.load(handle)
    except (FileNotFoundError, json.JSONDecodeError):
        alias_data = {}

    canonical_lookup = {}
    alias_lookup = {}
    display_lookup = {}
    autocomplete_values = set()

    for canonical_name, aliases in alias_data.items():
        normalized = canonical_name.lower()
        canonical_lookup[normalized] = canonical_name

        canonical_title = canonical_name.title()
        autocomplete_values.add(canonical_title)

        display_value = canonical_name.title()
        if isinstance(aliases, list) and aliases:
            display_value = next((alias for alias in aliases if alias and alias[0].isascii()), display_value)
            for alias in aliases:
                if alias:
                    autocomplete_values.add(alias.strip())
                for variant in alias_variants(alias):
                    alias_lookup.setdefault(variant, canonical_name)

        for variant in alias_variants(canonical_name):
            alias_lookup.setdefault(variant, canonical_name)
        alias_lookup.setdefault(normalized, canonical_name)
        display_lookup[canonical_name] = display_value

    autocomplete_list = sorted(value for value in autocomplete_values if value)
    return canonical_lookup, alias_lookup, display_lookup, autocomplete_list


LOCKFILE_ENV = "LOL_LOCKFILE"


def find_lockfile_from_process() -> str | None:
    if sys.platform != "win32":
        return None
    try:
        # wmic를 사용하여 실행 중인 LeagueClientUx.exe 경로 탐색
        cmd = 'wmic process where "name=\'LeagueClientUx.exe\'" get ExecutablePath'
        # 윈도우 창 팝업 방지
        startupinfo = subprocess.STARTUPINFO()
        startupinfo.dwFlags |= subprocess.STARTF_USESHOWWINDOW
        output = subprocess.check_output(
            cmd,
            shell=True,
            startupinfo=startupinfo,
            stderr=subprocess.DEVNULL
        ).decode("utf-8", errors="ignore")
        
        for line in output.splitlines():
            line = line.strip()
            if line.lower().endswith("leagueclientux.exe"):
                install_dir = os.path.dirname(line)
                candidate = os.path.join(install_dir, "lockfile")
                if os.path.exists(candidate):
                    return candidate
    except Exception:
        return None
    return None


def build_lockfile_candidates() -> list[str]:
    candidates = []
    
    # 1순위: 환경변수
    env_path = os.environ.get(LOCKFILE_ENV)
    if env_path:
        candidates.append(env_path)

    # 2순위: 실행 중인 프로세스 기반 (가장 정확함)
    process_path = find_lockfile_from_process()
    if process_path:
        candidates.append(process_path)

    # 3순위: 윈도우 기본 설치 경로
    windows_defaults = [
        Path("C:/Riot Games/League of Legends/lockfile"),
        Path("C:/Program Files/Riot Games/League of Legends/lockfile"),
        Path("C:/Program Files (x86)/Riot Games/League of Legends/lockfile"),
        Path("D:/Riot Games/League of Legends/lockfile")
    ]
    for default_path in windows_defaults:
        candidates.append(str(default_path))

    # 4순위: AppData 등 기타 경로 (Riot Client Config는 제외)
    local_app = os.environ.get("LOCALAPPDATA")
    program_data = os.environ.get("PROGRAMDATA")
    home = Path.home()

    riot_relative = [
        ("Riot Games", "League of Legends", "lockfile"),
        # ("Riot Games", "Riot Client", "Config", "lockfile")  <-- Riot Client 제외
    ]

    for base in filter(None, [local_app, program_data]):
        for parts in riot_relative:
            candidates.append(str(Path(base, *parts)))

    # macOS / Linux 경로
    candidates.append(str(home / "Library/Application Support/League of Legends/lockfile"))
    candidates.append(str(home / ".local/share/League of Legends/lockfile"))

    seen = []
    unique_candidates = []
    for path in candidates:
        if not path:
            continue
        normalized = os.path.abspath(path)
        if normalized in seen:
            continue
        seen.append(normalized)
        unique_candidates.append(normalized)
    return unique_candidates


def locate_lockfile_path() -> str:
    for path in build_lockfile_candidates():
        if os.path.exists(path):
            return path
    raise FileNotFoundError("lockfile을 찾을 수 없습니다. LOL 클라이언트가 켜져 있는지 확인하세요.")


def read_lockfile_metadata(lockfile_path: str) -> dict:
    try:
        with open(lockfile_path, "r", encoding="utf-8") as handle:
            contents = handle.read().strip()
    except OSError as exc:
        raise RuntimeError(f"lockfile을 열 수 없습니다: {exc}") from exc
    parts = contents.split(":")
    if len(parts) < 5:
        raise ValueError(f"lockfile 형식이 올바르지 않습니다: {contents}")
    name, pid, port, password, protocol = parts[:5]
    return {
        "name": name,
        "pid": pid,
        "port": port,
        "password": password,
        "protocol": protocol
    }


class LeagueClientError(Exception):
    def __init__(self, message: str, temporary: bool = False):
        super().__init__(message)
        self.temporary = temporary


if requests is None:  # pragma: no cover - optional dependency
    class LeagueClientWatcher:
        def __init__(self, *_args, **_kwargs):
            raise RuntimeError("requests 패키지가 설치되어 있지 않아 LCU 연동 기능을 사용할 수 없습니다.")
else:
    class LeagueClientWatcher:
        LOCKFILE_ENV = "LOL_LOCKFILE"
        ALIAS_REFRESH_INTERVAL = 60.0
        DEFAULT_INTERVAL = 2.0

        def __init__(self, poll_interval: float = DEFAULT_INTERVAL):
            self.poll_interval = poll_interval
            self._callback = None
            self._status_callback = None
            self._thread = None
            self._stop_event = threading.Event()
            self._lockfile_path = None
            self._lockfile_mtime = None
            self._base_url = None
            self._auth = None
            self._champion_cache: dict[int, str] = {}
            self._last_signature = None
            self._last_status = ""
            self._alias_refreshed = 0.0
            self._had_session = False  # 이전에 세션이 있었는지 추적
            self._last_phase = None  # 이전 phase 추적 (게임 시작 감지용)
            self._snapshot_saved = False  # 이번 게임에서 스냅샷을 저장했는지
            self._first_pick_side = None  # 첫 픽이 어느 진영인지
            self._pick_counter = 0  # synthetic pickTurn 카운터
            self._seen_picks: set[tuple[int, int]] = set()  # (cellId, championId)
            self._next_result_check = 0.0  # 픽창 밖에서 스냅샷 승패를 채우러 갈 시각
            self._turn_game = None  # 차례 기록을 모으는 판의 gameId
            self._turn_log: list[dict] = []  # 이번 픽창의 차례 기록 (turn_record 가 바뀔 때마다 한 건). 픽 확정 스냅샷에 넣는다
            if urllib3 is not None:
                urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

        def start(self, callback, status_callback=None):
            self._callback = callback
            self._status_callback = status_callback
            if self._thread and self._thread.is_alive():
                return
            self._last_signature = None
            self._last_status = ""
            self._had_session = False  # 시작 시 세션 상태 초기화
            self._last_phase = None
            self._snapshot_saved = False
            self._first_pick_side = None
            self._pick_counter = 0
            self._seen_picks.clear()
            self._stop_event.clear()
            self._thread = threading.Thread(target=self._poll_loop, daemon=True)
            self._thread.start()

        def stop(self):
            if self._thread and self._thread.is_alive():
                self._stop_event.set()
                self._thread.join(timeout=1.0)
            self._thread = None

        def is_running(self):
            return bool(self._thread and self._thread.is_alive())

        def fetch_snapshot(self):
            try:
                session = self._fetch_session()
            except LeagueClientError as exc:
                return None, str(exc)
            snapshot = self._session_to_snapshot(session)
            # phase가 있거나 myTeam/theirTeam 데이터가 있으면 유효한 스냅샷으로 간주.
            # 밴 단계처럼 아직 아무도 챔피언을 올리지 않았어도 우리 팀이 있으면 픽창이다 (차례와 밴을 보여 줘야 한다)
            if snapshot.get("phase") or snapshot.get("allies") or snapshot.get("enemies") or session.get("myTeam"):
                return snapshot, "픽 정보를 불러왔습니다."
            return None, "픽 정보를 감지하지 못했습니다."

        def resolve_champion_id(self, champion_id: int) -> str | None:
            return self._resolve_alias(champion_id)

        def _poll_loop(self):
            while not self._stop_event.is_set():
                snapshot, message = self.fetch_snapshot()
                if snapshot:
                    # 세션이 없었다가 새로 나타난 경우 (새 게임 시작) 로그 초기화
                    if not self._had_session:
                        reset_lcu_log()
                        self._snapshot_saved = False  # 새 게임 시작 시 스냅샷 저장 플래그 리셋
                        self._first_pick_side = None
                        self._pick_counter = 0
                        self._seen_picks.clear()
                    # 응답이 한 번 끊겼다 돌아온 것은 같은 판이다: 판이 바뀔 때만 차례 기록을 새로 시작한다
                    if snapshot.get("gameId") != self._turn_game or not (self._had_session or snapshot.get("gameId")):
                        self._turn_game, self._turn_log = snapshot.get("gameId"), []
                    self._had_session = True

                    record = snapshot.pop("turnRecord", None)
                    if record and (not self._turn_log or record != self._turn_log[-1]["record"]):
                        self._turn_log.append({"time": round(time.time(), 1), "record": record})
                    
                    # 게임 시작 시점 감지 (FINALIZATION phase 또는 timer phase가 FINALIZATION)
                    current_phase = snapshot.get("phase")
                    timer = snapshot.get("timer", {})
                    timer_phase = timer.get("phase") if isinstance(timer, dict) else None
                    
                    # FINALIZATION phase 감지 및 스냅샷 저장
                    is_finalization = (
                        current_phase == "FINALIZATION" or 
                        timer_phase == "FINALIZATION"
                    )
                    
                    # 모든 챔피언이 픽되었는지 확인 (allies와 enemies 모두 5명)
                    allies = snapshot.get("allies", [])
                    enemies = snapshot.get("enemies", [])
                    all_picked = (
                        len(allies) >= 5 and 
                        len(enemies) >= 5 and
                        all(entry.get("championId") for entry in allies) and
                        all(entry.get("championId") for entry in enemies)
                    )
                    has_any_pick = bool(allies or enemies)
                    #region agent log
                    agent_debug_log(
                        hypothesis_id="H7_save_gate",
                        location="lobby_manager.py:_poll_loop",
                        message="save_gate_state",
                        data={
                            "phase": current_phase,
                            "timer_phase": timer_phase,
                            "is_finalization": is_finalization,
                            "allies_len": len(allies),
                            "enemies_len": len(enemies),
                            "allies_champs": [e.get("championId") for e in allies],
                            "enemies_champs": [e.get("championId") for e in enemies],
                            "all_picked": all_picked,
                            "has_any_pick": has_any_pick,
                            "snapshot_saved": self._snapshot_saved,
                        }
                    )
                    #endregion
                    
                    # FINALIZATION phase이고 (모든 픽 완료 또는 일부라도 존재)하며 아직 스냅샷을 저장하지 않았으면 저장
                    if is_finalization and (all_picked or has_any_pick) and not self._snapshot_saved:
                        # 스왑이 응답에 어떻게 나타났는지 나중에 확인하게 그 판의 차례 기록을 함께 남긴다 (새 픽창마다 지워지는 로그 대신)
                        save_game_snapshot({**snapshot, "turnLog": list(self._turn_log)})
                        self._snapshot_saved = True
                    
                    self._last_phase = current_phase or timer_phase
                    
                    # 챔피언이 그대로여도 스왑(차례·포지션)과 밴은 바뀐다: 그때도 화면에 알린다
                    signature = (
                        tuple(entry["championId"] for entry in snapshot.get("allies", [])),
                        tuple(entry["championId"] for entry in snapshot.get("enemies", [])),
                        tuple((entry.get("cellId"), entry.get("assignedPosition")) for entry in snapshot.get("allies", [])),
                        json.dumps(snapshot.get("turn")),
                        snapshot.get("localLane"),
                        tuple(snapshot.get("allyBans", [])),
                        tuple(snapshot.get("enemyBans", [])),
                    )
                    if signature != self._last_signature:
                        self._last_signature = signature
                        if self._callback:
                            self._callback(snapshot, message)
                else:
                    # 세션이 사라진 경우 (게임 종료 또는 픽창 종료)
                    if self._had_session:
                        self._had_session = False
                        self._snapshot_saved = False  # 세션 종료 시 스냅샷 저장 플래그 리셋
                        self._last_phase = None
                        self._first_pick_side = None
                        self._pick_counter = 0
                        self._seen_picks.clear()
                        # 다음 픽창의 첫 응답이 반드시 전달되게 비교 값을 지우고, 화면의 차례 표시도 지우게 알린다
                        self._last_signature = None
                        if self._callback:
                            self._callback(None, message)
                    if message and message != self._last_status:
                        self._last_status = message
                        if self._status_callback:
                            self._status_callback(message)
                    self._fill_game_results()
                self._stop_event.wait(self.poll_interval)

        def _fill_game_results(self):
            """픽창 밖에 있을 때 2분마다, 승패가 빈 스냅샷이 있으면 클라이언트 전적에서 찾아 채운다."""
            if time.time() < self._next_result_check:
                return
            self._next_result_check = time.time() + RESULT_CHECK_INTERVAL
            try:
                if not pending_snapshots(DEBUG_DATA_DIR):
                    return
                response = self._perform_lcu_get(MATCH_HISTORY_PATH, timeout=5)
                filled = fill_results(DEBUG_DATA_DIR, history_games(response.json()))
                if filled:
                    LCU_LOGGER.info(f"스냅샷 {filled}개에 승패를 채웠습니다.")
            except Exception as exc:  # 곁다리 일이다: 손으로 고친 스냅샷 하나 때문에 픽창 감시 스레드가 죽으면 안 된다
                LCU_LOGGER.warning(f"승패 채우기 실패: {exc!r}")

        def _fetch_session(self):
            self._ensure_connection()
            
            endpoints = [
                "/lol-champ-select/v1/session",
                "/lol-champ-select-legacy/v1/session"
            ]
            
            for endpoint in endpoints:
                response = self._perform_lcu_get(endpoint, timeout=2.5, allow_404=True)
                if response is None:
                    continue
                try:
                    session = response.json()
                    
                    if session.get("phase") or session.get("myTeam") or session.get("theirTeam"):
                        return session
                except ValueError:
                    pass
            
            raise LeagueClientError("현재 픽창 단계가 아닙니다.", temporary=True)

        def _fetch_session_from_endpoint(self, path):
            # This method is deprecated and replaced by loop in _fetch_session, keeping it if needed or can be removed
            try:
                response = self._perform_lcu_get(path, timeout=2.5, allow_404=True)
            except LeagueClientError:
                raise
            if response is None:
                return None
            try:
                return response.json()
            except ValueError:
                return None

        def _ensure_connection(self):
            lockfile = self._find_lockfile()
            if not lockfile:
                raise LeagueClientError("League Client lockfile을 찾을 수 없습니다.")
            try:
                mtime = os.path.getmtime(lockfile)
            except OSError as exc:
                raise LeagueClientError(f"lockfile 정보를 읽을 수 없습니다: {exc}", temporary=True)
            if self._lockfile_mtime == mtime and self._base_url and self._auth:
                return
            self._lockfile_mtime = mtime
            try:
                with open(lockfile, "r", encoding="utf-8") as handle:
                    contents = handle.read().strip()
            except OSError as exc:
                raise LeagueClientError(f"lockfile 열기에 실패했습니다: {exc}", temporary=True)
            parts = contents.split(":")
            if len(parts) < 5:
                raise LeagueClientError("lockfile 포맷이 올바르지 않습니다.", temporary=True)
            _name, _pid, port, password, protocol = parts[:5]
            self._base_url = f"{protocol}://127.0.0.1:{port}"
            self._auth = ("riot", password)

        def _find_lockfile(self):
            if self._lockfile_path and os.path.exists(self._lockfile_path):
                return self._lockfile_path
            candidates = build_lockfile_candidates()
            for path in candidates:
                if os.path.exists(path):
                    self._lockfile_path = path
                    return path
            return None

        def _session_to_snapshot(self, session):
            allies = self._collect_team_entries(session, allies=True)
            enemies = self._collect_team_entries(session, allies=False)

            # synthetic pickTurn 부여
            allies, enemies = self._assign_synthetic_pickturn(allies, enemies)

            # 첫 픽 진영 감지
            if self._first_pick_side is None:
                self._first_pick_side = self._detect_first_pick_side(allies, enemies)
                #region agent log
                agent_debug_log(
                    hypothesis_id="H5_first_pick_side",
                    location="lobby_manager.py:_session_to_snapshot",
                    message="first_pick_side_detected",
                    data={"firstPickSide": self._first_pick_side}
                )
                #endregion

            # 밴 챔피언 수집 (우리팀 / 상대팀)
            ally_bans = self._collect_ban_champions(session, allies=True)
            enemy_bans = self._collect_ban_champions(session, allies=False)

            return {
                "phase": session.get("phase"),
                "timestamp": time.time(),
                "allies": allies,
                "enemies": enemies,
                "timer": session.get("timer"),
                "firstPickSide": self._first_pick_side,
                "gameId": session.get("gameId"),  # 결과를 전적에서 찾을 때 쓴다 (없으면 시각과 내 챔피언으로 찾는다)
                # raw championId 리스트 (밴 정보는 이후 단계에서 이름으로 해석)
                "allyBans": ally_bans,
                "enemyBans": enemy_bans,
                "turn": pick_turn(session),  # 우리 팀의 이번(또는 다음) 픽 차례. 없으면 None
                "localLane": local_lane(session),
                "turnRecord": turn_record(session),  # 감시 스레드가 꺼내 차례 기록 파일에 쌓는다
            }

        def _collect_team_entries(self, session, allies: bool):
            team_key = "myTeam" if allies else "theirTeam"
            members = session.get(team_key, [])
            actions = self._collect_pick_actions(session, allies)
            local_player_cell_id = session.get("localPlayerCellId")
            
            cell_map = {}
            for member in members:
                cell_id = member.get("cellId")
                if cell_id is None:
                    continue
                cell_map[cell_id] = {
                    "cellId": cell_id,
                    "championId": member.get("championId"),
                    "assignedPosition": member.get("assignedPosition"),
                    "completed": True,  # 이미 완료된 픽으로 가정하되 actions로 덮어씌움
                    "pickTurn": 0,  # 유지 (정렬용)
                    "isLocalPlayer": (cell_id == local_player_cell_id)
                }
            
            for action in actions:
                cell_id = action.get("actorCellId")
                if cell_id is None:
                    continue
                
                # 아직 맵에 없는 셀(상대의 경우)이면 생성
                entry = cell_map.setdefault(cell_id, {
                    "cellId": cell_id,
                    "championId": 0,
                    "completed": False,
                    "pickTurn": 0,
                    "isLocalPlayer": (cell_id == local_player_cell_id)
                })
                
                # 멤버의 챔피언이 있으면 그것을 쓴다: 챔피언 교환 뒤에도 끝난 액션에는 교환 전 챔피언이 남을 수 있다.
                # 멤버 값이 없을 때(상대 등)만 액션의 챔피언을 쓴다
                action_champ_id = action.get("championId")
                if action_champ_id and not entry.get("championId"):
                    entry["championId"] = action_champ_id
                
                entry["completed"] = action.get("completed", entry.get("completed", False))
                entry["pickTurn"] = action.get("pickTurn", entry.get("pickTurn", 0))
            
            results = []
            for entry in cell_map.values():
                champ_id = entry.get("championId")
                if not champ_id:
                    continue
                entry = entry.copy()
                entry["name"] = self._resolve_alias(champ_id)
                results.append(entry)
            results.sort(key=lambda item: (item.get("pickTurn", 0), item.get("cellId", 0)))
            return results

        def _collect_pick_actions(self, session, allies: bool):
            collected = []
            actions_struct = session.get("actions", [])
            # actions는 [[action1, action2], [action3]] 형태일 수 있음
            if not isinstance(actions_struct, list):
                return collected
                
            for action_group in actions_struct:
                if not isinstance(action_group, list):
                    continue
                for action in action_group:
                    if action.get("type") != "pick":
                        continue
                    is_ally_action = action.get("isAllyAction")
                    # 본인/아군 여부 필터링
                    if is_ally_action is not None and is_ally_action != allies:
                        continue
                        
                    champion_id = action.get("championId")
                    if not champion_id:
                        continue
                    collected.append(action)
            return collected

        def _collect_ban_champions(self, session, allies: bool) -> list[int]:
            """세션에서 우리팀/상대팀 밴 챔피언 ID를 수집합니다."""
            banned_ids: set[int] = set()

            # 1) bans 구조 (표준 LCU 필드)
            bans_struct = session.get("bans")
            if isinstance(bans_struct, dict):
                key = "myTeamBans" if allies else "theirTeamBans"
                raw_ids = bans_struct.get(key) or []
                for cid in raw_ids:
                    if isinstance(cid, int) and cid > 0:
                        banned_ids.add(cid)

            # 2) actions 구조 안의 "ban" 타입 액션 (혹시 모를 변형/커스텀 모드 대비)
            actions_struct = session.get("actions", [])
            if isinstance(actions_struct, list):
                for action_group in actions_struct:
                    if not isinstance(action_group, list):
                        continue
                    for action in action_group:
                        if action.get("type") != "ban" or not action.get("completed"):  # 올려만 둔 밴은 아직 밴이 아니다
                            continue
                        is_ally_action = action.get("isAllyAction")
                        if is_ally_action is not None and is_ally_action != allies:
                            continue
                        cid = action.get("championId")
                        if isinstance(cid, int) and cid > 0:
                            banned_ids.add(cid)

            # 정렬된 리스트로 반환 (디버깅용 가독성 향상)
            return sorted(banned_ids)

        def _detect_first_pick_side(self, allies: list, enemies: list):
            """첫 픽이 어느 진영인지 allies/enemies에 처음 등장한 챔피언으로 판정"""
            for entry in allies:
                if entry.get("championId"):
                    return "ally"
            for entry in enemies:
                if entry.get("championId"):
                    return "enemy"
            return None

        def _assign_synthetic_pickturn(self, allies: list, enemies: list):
            """LCU가 pickTurn을 주지 않는 경우를 대비해 완료된 순서대로 synthetic pickTurn을 부여"""
            updated_allies = []
            updated_enemies = []

            def process_entries(src_list, target_list, is_ally: bool):
                for entry in src_list:
                    entry = entry.copy()
                    champ_id = entry.get("championId")
                    cell_id = entry.get("cellId")
                    completed = entry.get("completed", False)
                    if champ_id and cell_id is not None and completed:
                        key = (cell_id, champ_id)
                        if key not in self._seen_picks:
                            self._pick_counter += 1
                            self._seen_picks.add(key)
                            #region agent log
                            agent_debug_log(
                                hypothesis_id="H6_synth_pickturn",
                                location="lobby_manager.py:_assign_synthetic_pickturn",
                                message="synthetic_pick_assigned",
                                data={
                                    "pickCounter": self._pick_counter,
                                    "cellId": cell_id,
                                    "championId": champ_id,
                                    "isAlly": is_ally
                                }
                            )
                            #endregion
                        old_pick = entry.get("pickTurn")
                        if not isinstance(old_pick, int) or old_pick <= 0:
                            entry["pickTurn"] = self._pick_counter
                        else:
                            entry["pickTurn"] = old_pick
                    target_list.append(entry)

            # allies 먼저, 이후 enemies 순서 유지
            process_entries(allies, updated_allies, is_ally=True)
            process_entries(enemies, updated_enemies, is_ally=False)

            return updated_allies, updated_enemies

        def _resolve_alias(self, champion_id: int):
            alias = self._champion_cache.get(champion_id)
            now = time.time()
            if not alias and (now - self._alias_refreshed) > self.ALIAS_REFRESH_INTERVAL:
                self._refresh_champion_aliases()
                alias = self._champion_cache.get(champion_id)
            return alias or str(champion_id)

        def _refresh_champion_aliases(self):
            try:
                self._ensure_connection()
            except LeagueClientError:
                return
            payload = self._fetch_champion_grid_payload()
            if not payload:
                return
            updated = False
            for champion in payload:
                champ_id = champion.get("id")
                alias = champion.get("alias") or champion.get("name")
                alias = CLIENT_ALIASES.get(alias, alias)
                if champ_id and alias:
                    self._champion_cache[int(champ_id)] = alias
                    updated = True
            if updated:
                self._alias_refreshed = time.time()

        def _fetch_champion_grid_payload(self):
            endpoints = [
                "/lol-champ-select/v1/all-grid-champions",
                "/lol-champ-select-legacy/v1/all-grid-champions"
            ]
            for endpoint in endpoints:
                try:
                    response = self._perform_lcu_get(endpoint, timeout=3.0, allow_404=True)
                except LeagueClientError:
                    return None
                if response is None:
                    continue
                try:
                    return response.json()
                except ValueError:
                    continue
            return None

        def _perform_lcu_get(self, path, timeout=2.5, allow_404=False):
            if not self._base_url or not self._auth:
                raise LeagueClientError("LCU 연결 정보가 없습니다.", temporary=True)
            url = f"{self._base_url}{path}"
            try:
                response = requests.get(url, auth=self._auth, timeout=timeout, verify=False)
            except requests.RequestException as exc:
                log_lcu_error("GET", path, exc, source="watcher")
                raise LeagueClientError(f"LCU 연결 실패: {exc}", temporary=True)
            log_lcu_response("GET", path, response, source="watcher")
            if response.status_code == 401:
                self._lockfile_mtime = None
                raise LeagueClientError("LCU 인증에 실패했습니다. 잠시 후 다시 시도하세요.", temporary=True)
            if response.status_code == 404 and allow_404:
                return None
            response.raise_for_status()
            return response
def diagnose_lcu_connection():
    if requests is None:
        return False, "requests 패키지가 설치되어 있지 않아 LCU 연결을 점검할 수 없습니다.", {}
    if urllib3 is not None:
        urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

    report_lines = []
    details = {}
    try:
        lockfile_path = locate_lockfile_path()
        report_lines.append(f"lockfile 감지: {lockfile_path}")
        details["lockfile"] = lockfile_path
    except FileNotFoundError as exc:
        return False, str(exc), details

    try:
        metadata = read_lockfile_metadata(lockfile_path)
    except (RuntimeError, ValueError) as exc:
        return False, str(exc), details

    port = metadata["port"]
    password = metadata["password"]
    protocol = metadata["protocol"]
    base_url = f"{protocol}://127.0.0.1:{port}"
    details["base_url"] = base_url
    auth = ("riot", password)
    headers = {
        "Accept": "application/json"
    }
    report_lines.append(f"LCU 포트 {port} 연결 정보 확보 (protocol={protocol}).")

    try:
        summoner_resp = requests.get(
            f"{base_url}/lol-summoner/v1/current-summoner",
            auth=auth,
            headers=headers,
            timeout=2.0,
            verify=False
        )
        log_lcu_response("GET", "/lol-summoner/v1/current-summoner", summoner_resp, source="diagnose")
        summoner_resp.raise_for_status()
        summoner_data = summoner_resp.json()
        display_name = None
        if isinstance(summoner_data, dict):
            display_name = (
                summoner_data.get("displayName")
                or summoner_data.get("gameName")
                or summoner_data.get("internalName")
            )
        if display_name:
            report_lines.append(f"소환사 인증 확인: {display_name}")
            details["summoner"] = display_name
        else:
            report_lines.append("소환사 정보를 불러왔지만 이름을 확인하지 못했습니다.")
    except requests.RequestException as exc:
        log_lcu_error("GET", "/lol-summoner/v1/current-summoner", exc, source="diagnose")
        report_lines.append(f"소환사 정보를 불러오지 못했습니다 (계속 진행): {exc}")
    except ValueError:
        report_lines.append("소환사 정보 JSON 파싱 실패.")

    session_detected = False
    for endpoint in ("/lol-champ-select/v1/session", "/lol-champ-select-legacy/v1/session"):
        try:
            session_resp = requests.get(
                f"{base_url}{endpoint}",
                auth=auth,
                headers=headers,
                timeout=1.5,
                verify=False
            )
            log_lcu_response("GET", endpoint, session_resp, source="diagnose")
        except requests.RequestException as exc:
            log_lcu_error("GET", endpoint, exc, source="diagnose")
            report_lines.append(f"{endpoint} 호출 실패: {exc}")
            continue
        if session_resp.status_code == 404:
            report_lines.append(f"{endpoint}: 현재 픽창 단계가 아닙니다 (404).")
            continue
        try:
            session_resp.raise_for_status()
        except requests.RequestException as exc:
            log_lcu_error("GET", endpoint, exc, source="diagnose")
            report_lines.append(f"{endpoint} 응답 오류: {exc}")
            continue
        try:
            session_payload = session_resp.json()
        except ValueError:
            report_lines.append(f"{endpoint} JSON 파싱 실패.")
            continue
        phase = session_payload.get("phase")
        # 커스텀 게임 등에서 phase가 없더라도 팀 정보가 있으면 유효 세션으로 간주
        has_team_info = bool(session_payload.get("myTeam") or session_payload.get("theirTeam"))
        
        if not phase:
            timer = session_payload.get("timer", {})
            timer_phase = timer.get("phase")
            if timer_phase:
                phase = f"Timer:{timer_phase}"
            elif has_team_info:
                phase = "Custom/Active (Phase 없음)"
            else:
                # phase도 없고 팀 정보도 없으면 유효하지 않은 세션일 가능성 높음
                report_lines.append(f"{endpoint}: 세션 데이터가 비어있거나 유효하지 않습니다.")
                continue
        
        report_lines.append(f"픽창 세션 감지 ({phase}) via {endpoint}")
        details["phase"] = phase
        session_detected = True
        break

    if not session_detected:
        summoner_name = details.get("summoner", "소환사")
        report_lines.append(f"연결 완료! {summoner_name} 님 테스트 감사드립니다. (_ _)")
    else:
        # 세션이 감지되었지만 phase가 없는 경우(커스텀 등), 챔피언 정보도 확인
        if details.get("phase") == "Custom/Active (Phase 없음)":    
            report_lines.append("참고: 커스텀 게임은 픽창 단계 정보(Phase)가 없을 수 있습니다.")

    return True, "\n".join(report_lines), details



class ChampionScraperApp:
    pick_turn = None  # 클라이언트가 알려 준 우리 팀의 픽 차례 {"state", "lanes"}. 자동 동기화로 계속 읽는 동안만 둔다
    _synced_local_lane = None  # 나의 라인을 마지막으로 맞춘 (gameId, 클라이언트의 내 포지션)

    def __init__(self, root):
        self.root = root
        self.base_title = f"luluStaff for lyn {APP_VERSION}"
        self.root.title(self.base_title)
        try:
            self.root.iconbitmap("icon.ico")
        except tk.TclError:
            pass  # 아이콘 파일이 없거나 로드 실패 시 무시
        self.root.state('zoomed')  # Start maximized
        self.root.grid_rowconfigure(0, weight=1)
        self.root.grid_columnconfigure(0, weight=1)
        self.notebook = ttk.Notebook(root)
        self.notebook.grid(row=0, column=0, sticky="nsew", padx=5, pady=5)
        
        self.dashboard_tab = tk.Frame(self.notebook)
        self.notebook.add(self.dashboard_tab, text="챔피언 추천")
        self.inflation = {}  # {(kind, 파일의 라인, 칸의 라인): 승률에서 뺄 부풀림}. 데이터를 다 읽은 뒤 채운다
        self.pre_pick_worst = {}  # {라인: {챔피언: (선픽 점수, 그 점수를 정한 상대, 밴할 상대)}}
        self.duo_pairs = {}  # {(원딜, 서포터): (듀오 승률, 원딜 파일의 (판수, 픽률), 서포터 파일의 (판수, 픽률))}

        # 챔피언 데이터 캐시 및 사전 로딩
        self.champion_data_cache = {}
        self.data_update_result = None  # 백그라운드 스레드가 "updated" / "reread" / "latest" / "failed" 로 채운다
        threading.Thread(target=self._load_and_update_data, daemon=True).start()
        if getattr(sys, "frozen", False):
            self.root.title(f"{self.base_title} · 통계 업데이트 확인 중…")
            self.root.after(500, self._poll_data_update)
        
        self._lane_swap_guard = False
        self.paned_window = None  # Will be set in build_dashboard_tab
        self.ui_settings = self._load_ui_settings()  # Load UI settings
        self.weight_settings = load_weight_settings()  # Load weight settings
        
        # 테마 초기화
        saved_theme = self.ui_settings.get("theme", "light")
        self.current_theme = THEME_DARK if saved_theme == "dark" else THEME_LIGHT
        
        self.client_watcher = None
        self.client_sync_supported = True
        self.client_sync_error = None
        self.last_client_snapshot = None
        # 현재 게임에서 밴된 챔피언 (canonical/alias 기준, 모두 소문자)
        self.banned_champions: set[str] = set()
        # 팀별 밴 표시용 레이블 ({"allies": Label, "enemies": Label})
        self.ban_labels: dict[str, tk.Label] = {}
        
        (
            self.canonical_lookup,
            self.alias_lookup,
            self.display_lookup,
            self.autocomplete_candidates
        ) = load_alias_tables()

    def _load_and_update_data(self):
        """백그라운드 스레드: 있는 통계로 먼저 뜨고, 배포 exe 면 GitHub 의 최신 통계를 받아 다시 읽는다.
        받은 결과를 화면에 반영하는 일은 메인 스레드의 _poll_data_update 가 한다."""
        data_dir = Path(sys.executable).parent / "data"
        loaded = installed_sha(data_dir)  # 읽기 전에 적어 둔다: 읽는 사이 다른 창이 data/ 를 바꿔 넣으면 이 값과 달라진다
        self.preload_all_champion_data()
        if not getattr(sys, "frozen", False):  # 개발 중에는 git 으로 받은 data/ 를 그대로 쓴다
            return
        result = "failed"
        try:
            # 다른 창이 받는 중이면 끝나길 기다린다. 쥐고 있는 동안은 아무도 data/ 를 바꾸지 못하므로 아래에서 다시 읽는 것은 섞이지 않는다
            with data_lock(data_dir):
                changed = installed_sha(data_dir) != loaded  # 읽는 사이 다른 창이 바꿔 넣었다: 옛것과 새것이 섞여 읽혔을 수 있다
                try:
                    changed = update_data(data_dir) or changed
                    result = "latest"
                except Exception as error:  # 오프라인·GitHub 제한 등: 있는 통계로 계속 쓴다
                    print(f"[WARN] Data update failed: {error!r}")
                if changed:
                    self._read_stats()
                    result = "updated" if result == "latest" else "reread"  # 이 창의 확인이 실패했으면 다시 읽은 것이 최신인지는 모른다
        finally:  # 잠글 수 없거나 다시 읽다 실패해도 제목이 "확인 중" 에 머물지 않는다
            self.data_update_result = result

    def _poll_data_update(self):
        """메인 스레드: 업데이트가 끝나면 제목을 바꾸고, 새 통계를 미리 계산해 둔 탭들에 반영한다."""
        result = self.data_update_result
        if result is None:
            self.root.after(500, self._poll_data_update)
            return
        self.root.title(self.base_title + (" · 최신 통계로 업데이트됨" if result == "updated" else ""))
        if result in ("updated", "reread"):
            self.op_duos_tab.populate_synergy_highlights()
            self.pre_pick_tab.refresh()
            self.stats_tab.refresh()
            # 이미 올린 챔피언은 옛 통계로 읽어 둔 상성·시너지를 들고 있으므로 새 통계로 다시 읽는다
            for slot in (slot for slots in self.banpick_slots.values() for slot in slots):
                if slot.get("canonical_name"):
                    for field, label, key, sanitize in (
                            ("synergy_dataset", "Synergy", "synergy", self.sanitize_synergy_entry),
                            ("counter_dataset", "Counter", "counters", self.sanitize_counter_entry)):
                        slot[field] = self._load_lane_dataset(slot["canonical_name"], slot.get("selected_lane"),
                                                              label, key, sanitize, suppress_errors=True)[0]
            self.counter_synergy_tab.reset_main_tab()  # 옛 통계로 검색해 둔 결과는 비운다. 다시 검색하면 새 통계로 나온다
            self._update_all_slot_scores()
            self.update_banpick_recommendations()
            self.update_team_total_scores()

    def _read_stats(self):
        """data/ 의 통계를 읽어 계산해 둔다. 새 통계를 받은 뒤 다시 부른다. data/ 가 없으면 False."""
        data_dir = resolve_resource_path("data")
        if not os.path.exists(data_dir):
            return False
        cache = {}  # 다시 읽을 때 빠진 파일이 남지 않도록 새 dict 에 모은 뒤 바꾼다
        try:
            for filename in os.listdir(data_dir):
                if not filename.endswith(".json"):
                    continue
                    
                path = os.path.join(data_dir, filename)
                try:
                    with open(path, "r", encoding="utf-8") as f:
                        data = json.load(f)
                        cache[filename] = data
                except Exception as e:
                    print(f"Failed to load {filename}: {e}")
        except Exception as e:
            print(f"Error during data preload: {e}")
        print(f"Preloaded {len(cache)} champion data files.")
        # 화면이 떠 있는 동안 다시 읽을 수 있으므로 지역 변수에 다 만든 뒤 마지막에 한꺼번에 바꾼다
        lane_files = {tuple(filename[:-len(".json")].rsplit("_", 1)): content for filename, content in cache.items()}
        # 데이터가 없거나 깨져도 앱은 떠야 한다: 실패한 부분만 빼고 (보정 없이, 그 라인의 선픽 카드 없이) 뜬다
        inflation = {}
        try:
            inflation = table_inflations(lane_files)
        except Exception as error:
            print(f"[WARN] Failed to prepare win rate correction: {error!r}")
        pairs = {}
        try:
            pairs = duo_pairs(lane_files)
        except Exception as error:
            print(f"[WARN] Failed to prepare bottom duo win rates: {error!r}")
        region = load_region(data_dir)
        pre_pick_worst = {}
        for lane in LANES:
            try:
                pre_pick_worst[lane] = worst_matchups(lane_files, lane, region)
            except Exception as error:
                print(f"[WARN] Failed to prepare pre-pick scores for {lane}: {error!r}")

        blind_snapshots = {}
        for lane in STYLE_LANES:
            snapshot = load_lane_snapshot(data_dir, lane)
            if snapshot:
                snapshot["profiles"] = regional_profiles(snapshot["profiles"], region, lane)
            blind_snapshots[lane] = snapshot
        (self.champion_data_cache, self.lane_files, self.inflation, self.duo_pairs, self.region, self.pre_pick_worst,
         self.blind_snapshots) = cache, lane_files, inflation, pairs, region, pre_pick_worst, blind_snapshots
        return True

    def preload_all_champion_data(self):
        """
        data 디렉토리의 모든 JSON 파일을 읽어 메모리에 캐싱하고 나머지 탭을 만듭니다.
        백그라운드 스레드에서 실행됩니다.
        """
        if not self._read_stats():
            return
        self.ignored_champions = self._initialize_ignored_champions()
        try:
            with open(AP_CHAMPIONS_FILE, "r", encoding="utf-8") as handle:
                ap_names = json.load(handle)
        except (OSError, ValueError):
            ap_names = []
        if not isinstance(ap_names, list):  # 손으로 고친 파일이 목록이 아니어도 앱은 떠야 한다
            ap_names = []
        self.ap_champions = {resolved.lower() for name in ap_names if isinstance(name, str)
                             for resolved in [self.resolve_champion_name(name)] if resolved}
        my_champions_only, self.my_champions = load_my_champions()
        self.my_champions_only_var = tk.BooleanVar(value=my_champions_only)
        
        try:
            self.client_watcher = LeagueClientWatcher()
        except RuntimeError as exc:
            self.client_sync_supported = False
            self.client_sync_error = str(exc)

        initial_lcu_status = "연결 상태 미확인"
        if requests is None:
            initial_lcu_status = "requests 미설치로 LCU 점검 불가"
        self.lcu_status_var = tk.StringVar(value=initial_lcu_status)
        self.client_sync_var = tk.BooleanVar(value=True)

        self.apply_theme()
        
        self.build_dashboard_tab()
        
        # Initialize other tabs
        self.counter_synergy_tab = CounterSynergyTab(self.notebook, self)
        self.counter_synergy_tab.update_tree_colors(self.current_theme["low_sample"], self.current_theme["normal_sample"])
        self.op_duos_tab = OpDuosTab(self.notebook, self)
        self.ignore_tab = IgnoreTab(self.notebook, self)
        self.my_champions_tab = MyChampionsTab(self.notebook, self)
        self.pre_pick_tab = PrePickTab(self.notebook, self)
        self.credits_tab = CreditsTab(self.notebook, self)
        self.notebook.add(self.credits_tab, text="고마운 분들")
        
        # Weight settings tab
        self.weight_settings_tab = WeightSettingsTab(self.notebook, self)
        self.stats_tab = add_stats_tab(self.notebook, self)  # 라인별 설계는 초기화 때 한 번 계산한다
        self.center_art.decorate(self.notebook)

    def apply_theme(self, theme=None):
        """현재 테마 또는 지정된 테마를 적용합니다."""
        if theme is not None:
            self.current_theme = theme
        
        t = self.current_theme
        bg_color = t["bg_color"]
        fg_color = t["fg_color"]
        accent_color = t["accent_color"]
        select_color = t["select_color"]
        button_color = t["button_color"]
        button_fg = t["button_fg"]
        entry_bg = t["entry_bg"]
        entry_fg = t["entry_fg"]
        treeview_bg = t["treeview_bg"]
        treeview_heading_bg = t["treeview_heading_bg"]
        button_active_bg = t["button_active_bg"]
        button_pressed_bg = t["button_pressed_bg"]
        
        border_color = t["border_color"]
        highlight_color = t["highlight_color"]
        disabled_fg = t["disabled_fg"]
        is_dark = t["name"] == "dark"
        
        # Configure standard Tk widgets via option database
        self.root.option_add("*Background", bg_color)
        self.root.option_add("*Foreground", fg_color)
        self.root.option_add("*Entry.Background", entry_bg)
        self.root.option_add("*Entry.Foreground", entry_fg)
        self.root.option_add("*Listbox.Background", entry_bg)
        self.root.option_add("*Listbox.Foreground", entry_fg)
        self.root.option_add("*Button.Background", button_color)
        self.root.option_add("*Button.Foreground", button_fg)
        self.root.option_add("*Button.activeBackground", button_active_bg)
        self.root.option_add("*Button.activeForeground", button_fg)
        self.root.option_add("*Button.disabledForeground", disabled_fg)
        self.root.option_add("*Label.Background", bg_color)
        self.root.option_add("*Label.Foreground", fg_color)
        self.root.option_add("*Frame.Background", bg_color)
        self.root.option_add("*Checkbutton.Background", bg_color)
        self.root.option_add("*Checkbutton.Foreground", fg_color)
        self.root.option_add("*Checkbutton.selectColor", entry_bg)
        self.root.option_add("*Radiobutton.Background", accent_color)  # 라인 버튼: 고르면 highlight_color 로 칠해진다
        self.root.option_add("*Radiobutton.Foreground", fg_color)
        self.root.option_add("*Radiobutton.selectColor", highlight_color)
        for pattern, value in {
            "*Button.font": f"{TITLE_FONT} 10", "*Radiobutton.font": f"{TITLE_FONT} 10",
            "*Labelframe.font": f"{TITLE_FONT} 10",
            # 입체 테두리 대신 한 줄 선. 안쪽 여백(padX·padY)은 테두리를 뺀 만큼 더해 위젯 크기를 그대로 둔다
            "*Button.relief": "flat", "*Button.borderWidth": 0, "*Button.padX": 2, "*Button.padY": 2,
            "*Button.highlightThickness": 1, "*Button.highlightBackground": bg_color,  # 붙어 있는 버튼 사이의 틈
            "*Button.highlightColor": highlight_color,
            "*Radiobutton.offRelief": "flat", "*Radiobutton.borderWidth": 0,
            "*Radiobutton.padX": 3, "*Radiobutton.padY": 3,
            "*Entry.relief": "flat", "*Entry.borderWidth": 1, "*Entry.highlightThickness": 1,
            "*Entry.highlightBackground": border_color, "*Entry.highlightColor": button_color,
            "*Entry.insertBackground": entry_fg,
            "*Listbox.relief": "flat", "*Listbox.borderWidth": 0, "*Listbox.highlightThickness": 1,
            "*Listbox.highlightBackground": border_color, "*Listbox.highlightColor": border_color,
            "*Listbox.selectBackground": select_color, "*Listbox.selectForeground": fg_color,
            "*Listbox.activeStyle": "none",
            "*Labelframe.relief": "flat", "*Labelframe.borderWidth": 1, "*Labelframe.highlightThickness": 1,
            "*Labelframe.highlightBackground": t["trim_color"],
            "*Frame.highlightBackground": border_color,  # 슬롯 칸의 테두리
        }.items():
            self.root.option_add(pattern, value)
        
        self.root.configure(bg=bg_color)
        self.dashboard_tab.configure(bg=bg_color)  # 테마를 적용하기 전에 만들어진 프레임
        ScoreTooltip.bg_color, ScoreTooltip.fg_color = t["tooltip_bg"], t["tooltip_fg"]
        
        # Configure TTK styles
        style = ttk.Style(self.root)
        style.theme_use('clam')  # Use clam as base for better color customization
        
        style.configure(".", background=bg_color, foreground=fg_color, font=("Segoe UI", 9))
        style.configure("TFrame", background=bg_color)
        style.configure("TLabel", background=bg_color, foreground=fg_color)
        style.configure("TButton", background=button_color, foreground=button_fg, borderwidth=1)
        style.map("TButton",
            background=[("pressed", button_pressed_bg), ("active", button_active_bg)],
            foreground=[("pressed", button_fg), ("active", button_fg), ("disabled", disabled_fg)]
        )
        # clam 의 회색 입체 테두리(bordercolor·lightcolor·darkcolor)를 테마 색으로 맞춘다
        style.configure("TNotebook", background=bg_color, tabposition='n',
                        bordercolor=border_color, lightcolor=bg_color, darkcolor=bg_color)
        style.configure("TNotebook.Tab", background=accent_color, foreground=fg_color, padding=[12, 1],
                        font=(TITLE_FONT, 11),
                        bordercolor=border_color, lightcolor=accent_color, darkcolor=accent_color)
        style.map("TNotebook.Tab",
            background=[("selected", highlight_color)],
            lightcolor=[("selected", highlight_color)],
            foreground=[("selected", fg_color)]
        )
        style.configure("Treeview", 
            background=treeview_bg,
            foreground=fg_color,
            fieldbackground=treeview_bg,
            borderwidth=0,
            bordercolor=border_color, lightcolor=border_color, darkcolor=border_color
        )
        style.configure("Treeview.Heading", 
            background=treeview_heading_bg, 
            foreground=fg_color,
            font=(TITLE_FONT, 10),
            relief="flat"
        )
        style.map("Treeview.Heading", background=[("active", border_color)])
        style.map("Treeview", background=[("selected", select_color)], foreground=[("selected", fg_color)])
        style.configure("TScrollbar", background=accent_color, troughcolor=bg_color, arrowcolor=fg_color,
                        bordercolor=bg_color, lightcolor=accent_color, darkcolor=accent_color, gripcount=0)
        style.map("TScrollbar", background=[("active", border_color)])
        
        # TCombobox 스타일 (다크모드 호환)
        style.configure("TCombobox",
            background=entry_bg,
            foreground=entry_fg,
            fieldbackground=entry_bg,
            selectbackground=select_color,
            selectforeground=fg_color,
            arrowcolor=entry_fg,
            bordercolor=border_color, lightcolor=entry_bg, darkcolor=entry_bg
        )
        style.map("TCombobox",
            fieldbackground=[("readonly", entry_bg)],
            selectbackground=[("readonly", select_color)]
        )
        
        # Custom styles for specific widgets
        style.configure("TLabelframe", background=bg_color, foreground=fg_color)
        style.configure("TLabelframe.Label", background=bg_color, foreground=fg_color)
        
        # Treeview 태그 색상 갱신
        low_sample_color = t["low_sample"]
        normal_sample_color = t["normal_sample"]
        
        # counter_synergy_tab이 있으면 Treeview 색상 갱신
        if hasattr(self, "counter_synergy_tab") and self.counter_synergy_tab:
            self.counter_synergy_tab.update_tree_colors(low_sample_color, normal_sample_color)
        
        # 테마 토글 버튼 텍스트 갱신
        if hasattr(self, "theme_toggle_button"):
            if is_dark:
                self.theme_toggle_button.config(text="☀️ 라이트")
            else:
                self.theme_toggle_button.config(text="🌙 다크")

        # 창 제목 표시줄도 테마 색으로 (Windows 11 에서만 되고, 다른 환경에서는 그대로 둔다)
        try:
            frame_handle = int(self.root.wm_frame(), 16)
            for attribute, key in ((35, "titlebar_bg"), (36, "titlebar_fg")):  # DWMWA_CAPTION_COLOR, DWMWA_TEXT_COLOR
                red, green, blue = (channel >> 8 for channel in self.root.winfo_rgb(t[key]))
                ctypes.windll.dwmapi.DwmSetWindowAttribute(
                    frame_handle, attribute, ctypes.byref(ctypes.c_int(blue << 16 | green << 8 | red)), 4)
        except (AttributeError, OSError):
            pass


    def build_dashboard_tab(self):
        self.banpick_slots = {"allies": [], "enemies": []}
        self.my_lane_var = tk.StringVar(value="")
        self.my_lane_var.trace_add("write", lambda *_: (self.update_banpick_recommendations(), self.update_team_total_scores()))
        lcu_frame = tk.LabelFrame(self.dashboard_tab, text="클라이언트 연결 상태")
        lcu_frame.pack(fill="x", padx=10, pady=(0, 5))
        tk.Label(
            lcu_frame,
            textvariable=self.lcu_status_var,
            anchor="w"
        ).pack(side="left", padx=(8, 10))
        self.lcu_check_button = tk.Button(
            lcu_frame,
            text="연결",
            command=self.on_lcu_check_clicked,
            state="normal" if requests is not None else "disabled"
        )
        self.lcu_check_button.pack(side="left")
        
        # 자동 동기화 및 수동 버튼 프레임
        sync_frame = tk.Frame(lcu_frame)
        sync_frame.pack(side="left", padx=(10, 0))
        self.client_sync_checkbox = tk.Checkbutton(
            sync_frame,
            text="자동 동기화",
            variable=self.client_sync_var,
            command=self.on_client_sync_toggle,
            state="disabled" # 연결 점검 성공 후 활성화
        )
        self.client_sync_checkbox.pack(side="left")
        
        self.client_fetch_button = tk.Button(
            sync_frame,
            text="수동 불러오기",
            command=self.manual_client_import,
            state="disabled" # 연결 점검 성공 후 활성화
        )
        self.client_fetch_button.pack(side="left", padx=(5, 0))

        self.load_snapshot_button = tk.Button(
            sync_frame,
            text="스냅샷 불러오기",
            command=self.load_snapshot
        )
        self.load_snapshot_button.pack(side="left", padx=(5, 0))
        
        # 테마 토글 버튼
        is_dark = self.current_theme["name"] == "dark"
        theme_text = "☀️ 라이트" if is_dark else "🌙 다크"
        self.theme_toggle_button = tk.Button(
            lcu_frame,
            text=theme_text,
            command=self.toggle_theme,
            width=10
        )
        self.theme_toggle_button.pack(side="right", padx=(5, 8))
        
        # My Lane selection frame
        my_lane_frame = tk.LabelFrame(self.dashboard_tab, text="나의 라인")
        my_lane_frame.pack(fill="x", padx=10, pady=(5, 5))
        
        lane_names = [
            ("top", "탑"),
            ("jungle", "정글"),
            ("middle", "미드"),
            ("bottom", "바텀"),
            ("support", "서포터")
        ]
        
        for lane_value, lane_label in lane_names:
            tk.Radiobutton(
                my_lane_frame,
                text=lane_label,
                variable=self.my_lane_var,
                value=lane_value,
                indicatoron=0,
                width=8
            ).pack(side="left", padx=5, pady=5)
        
        # Clear selection button
        tk.Button(
            my_lane_frame,
            text="선택 해제",
            command=lambda: self.my_lane_var.set("")
        ).pack(side="left", padx=10)

        # 켜면 추천 표가 나의 라인 대신 지금(또는 다음에) 고를 차례인 아군의 라인을 보여 준다 (자동 동기화 중에만)
        self.follow_pick_var = tk.BooleanVar(value=self.ui_settings.get("follow_pick_order") is True)
        self.follow_pick_var.trace_add("write", lambda *_: self._on_option_changed("follow_pick_order", self.follow_pick_var))
        tk.Checkbutton(my_lane_frame, text="픽 순서 따라가기", variable=self.follow_pick_var).pack(side="left", padx=(10, 0))
        self.turn_status_label = tk.Label(my_lane_frame, font=("Segoe UI", 9, "bold"))
        self.turn_status_label.pack(side="left", padx=(8, 0))

        # Create PanedWindow for resizable layout
        # 구분선은 PanedWindow 의 배경이 비쳐 보이는 띠다
        self.paned_window = tk.PanedWindow(self.dashboard_tab, orient=tk.VERTICAL, sashwidth=5,
                                           bg=self.current_theme["border_color"])
        self.paned_window.pack(fill="both", expand=True, padx=10, pady=10)
        
        # Top pane: slots container
        top_pane = tk.Frame(self.paned_window)
        self.paned_window.add(top_pane, minsize=200)
        
        container = tk.Frame(top_pane)
        container.pack(fill="both", expand=True)
        container.columnconfigure(0, weight=1)
        container.columnconfigure(1, weight=1)
        self.center_art = CenterArt(container, self)

        tk.Button(
            top_pane,
            text="대시보드 초기화",
            command=self.reset_dashboard_tab
        ).pack(anchor="ne", padx=0, pady=(5, 0))

        left_column, left_total_label, left_ban_label = self._create_banpick_column(container, "우리팀", "allies")
        left_column.grid(row=0, column=0, sticky="nsw", padx=(0, 5))
        
        right_column, right_total_label, right_ban_label = self._create_banpick_column(container, "상대팀", "enemies")
        right_column.grid(row=0, column=1, sticky="nse", padx=(5, 0))

        self.team_total_labels = {
            "allies": left_total_label,
            "enemies": right_total_label
        }

        # 팀별 밴 챔피언 레이블 참조 저장
        self.ban_labels = {
            "allies": left_ban_label,
            "enemies": right_ban_label,
        }

        # Bottom pane: recommendations. 필터 줄 아래에 추천 라인마다 제목 달린 칸을 둔다 (틀이 한 겹이라 표 줄 수는 그대로다)
        recommend_frame = tk.Frame(self.paned_window)
        self.paned_window.add(recommend_frame, minsize=150)
        
        # Restore saved sash position after a delay to ensure window is rendered
        if "paned_sash_percentage" in self.ui_settings:
            self.root.after(500, lambda: self._restore_sash_position())
        
        # Bind events to save position when dragging ends
        self.paned_window.bind("<ButtonRelease-1>", self._on_paned_window_moved)

        filter_frame = tk.Frame(recommend_frame)
        filter_frame.pack(fill="x", padx=5, pady=(5, 0))
        tk.Label(filter_frame, text="최소 게임 수").pack(side="left")
        self.recommend_min_games_entry = tk.Entry(filter_frame, width=6)
        self.recommend_min_games_entry.insert(0, str(BANPICK_MIN_GAMES_DEFAULT))
        self.recommend_min_games_entry.pack(side="left", padx=(4, 0))
        self.recommend_min_games_entry.bind("<KeyRelease>", lambda _e: self.update_banpick_recommendations())
        self.recommend_min_games_entry.bind("<FocusOut>", lambda _e: self.update_banpick_recommendations())

        tk.Label(filter_frame, text="최소 픽률").pack(side="left", padx=(10, 0))
        self.recommend_pick_rate_entry = tk.Entry(filter_frame, width=6)
        self.recommend_pick_rate_entry.insert(0, str(BANPICK_PICK_RATE_OVERRIDE))
        self.recommend_pick_rate_entry.pack(side="left", padx=(4, 0))
        self.recommend_pick_rate_entry.bind("<KeyRelease>", lambda _e: self.update_banpick_recommendations())
        self.recommend_pick_rate_entry.bind("<FocusOut>", lambda _e: self.update_banpick_recommendations())
        # 켜고 끄면 내 챔피언 탭이 저장하고 추천을 다시 계산한다
        tk.Checkbutton(filter_frame, text="내 챔피언만", variable=self.my_champions_only_var).pack(side="left", padx=(10, 0))
        # 나를 뺀 아군 AP 딜러가 AP_WARNING_COUNT 명 이상이면(경고와 같은 조건) 추천에서 AP 딜러를 뺀다
        self.exclude_ap_var = tk.BooleanVar(value=self.ui_settings.get("exclude_ap_when_team_ap") is True)
        self.exclude_ap_var.trace_add("write", lambda *_: self._on_option_changed("exclude_ap_when_team_ap", self.exclude_ap_var))
        tk.Checkbutton(filter_frame, text=f"아군 AP {AP_WARNING_COUNT}명 이상이면 AP 제외",
                       variable=self.exclude_ap_var).pack(side="left", padx=(10, 0))
        # 우리팀 바텀·서포터가 둘 다 비어 있는 동안 두 라인의 표 대신 원딜 + 서포터 조합 표를 보여 준다
        self.bottom_duo_var = tk.BooleanVar(value=self.ui_settings.get("bottom_duo") is True)
        self.bottom_duo_var.trace_add("write", lambda *_: self._on_option_changed("bottom_duo", self.bottom_duo_var))
        tk.Checkbutton(filter_frame, text="바텀 듀오 조합", variable=self.bottom_duo_var).pack(side="left", padx=(10, 0))

        action_frame = tk.Frame(recommend_frame)
        action_frame.pack(side="bottom", fill="x", padx=5, pady=(5, 5))
        tk.Button(
            action_frame,
            text="선택 챔피언 제외",
            command=self.ignore_selected_recommendations
        ).pack(side="right")
        panels = tk.Frame(recommend_frame)
        panels.pack(fill="both", expand=True)
        panels.grid_rowconfigure(0, weight=1)
        for column in range(2):
            panels.grid_columnconfigure(column, weight=1, uniform="panel")
        self.lane_panels = [self._create_recommend_panel(panels, LANE_TABLE_COLUMNS) for _ in range(2)]
        self.duo_panel = self._create_recommend_panel(panels, DUO_TABLE_COLUMNS)
        self._panel_layout = None  # 지금 놓인 칸들. 배치가 바뀔 때만 다시 놓는다
        self.update_banpick_recommendations()

    def _create_recommend_panel(self, parent, columns):
        """제목 달린 추천 칸 하나: {"frame", "tree", "columns"}. 놓는 일은 update_banpick_recommendations 가 한다."""
        frame = tk.LabelFrame(parent, text="추천 챔피언")
        tree = ttk.Treeview(frame, columns=tuple(columns), show="headings", height=8)
        for index, col in enumerate(columns):
            tree.heading(col, text=col)
            tree.column(col, anchor="w" if index < 2 else "center")
        scroll = ttk.Scrollbar(frame, orient="vertical", command=tree.yview)
        scroll.pack(side="right", fill="y")
        tree.configure(yscrollcommand=scroll.set)
        tree.pack(fill="both", expand=True)
        return {"frame": frame, "tree": tree, "columns": columns}

    @staticmethod
    def panel_title(panel, title=None):
        """칸 제목을 읽거나 바꾼다. 테마 장식(center_art.decorate)이 제목을 그림 달린 Label 로 바꿔 두므로 그쪽을 고친다."""
        frame = panel["frame"]
        label = frame.nametowidget(frame.cget("labelwidget")) if frame.cget("labelwidget") else None
        if title is None:
            return (label.cget("text") if label else frame.cget("text")).strip()
        if label:
            label.configure(text=" " + title)
        else:
            frame.configure(text=title)

    def manual_client_import(self):
        if not self.client_sync_supported or not self.client_watcher:
            if self.client_sync_error:
                messagebox.showerror("클라이언트 연동", self.client_sync_error)
            return
        snapshot, message = self.client_watcher.fetch_snapshot()
        if snapshot:
            changed = self._apply_client_snapshot(snapshot)
            phase = snapshot.get("phase")
            
            # phase가 없으면 타이머나 팀 정보 유무로 대체 표시
            if not phase:
                has_team_info = bool(snapshot.get("allies") or snapshot.get("enemies"))
                timer_phase = snapshot.get("timer", {}).get("phase") if isinstance(snapshot, dict) else None
                if timer_phase:
                    phase = f"Timer:{timer_phase}"
                elif has_team_info:
                    phase = "Custom/Active"
                else:
                    phase = "알 수 없음"

            status = f"{phase} - 수동 동기화 완료"
            self._set_client_status(status)
            if not changed:
                info = "픽창 정보를 확인했으나 변경된 내용이 없습니다."
                if message:
                    info = f"{message} (변경 없음)"
                messagebox.showinfo("클라이언트 연동", info)
            return
        info = message or "픽창 정보를 가져올 수 없습니다."
        messagebox.showinfo("클라이언트 연동", info)
        self._set_client_status(info)

    def load_snapshot(self):
        """저장된 스냅샷 파일을 불러와 시뮬레이션 모드로 재생합니다."""
        initial_dir = DEBUG_DATA_DIR if os.path.exists(DEBUG_DATA_DIR) else os.getcwd()
        filepath = filedialog.askopenfilename(
            initialdir=initial_dir,
            title="스냅샷 파일 선택",
            filetypes=[("JSON files", "*.json"), ("All files", "*.*")]
        )
        
        if not filepath:
            return
            
        try:
            with open(filepath, "r", encoding="utf-8") as f:
                snapshot = json.load(f)
            
            # 자동 동기화 끄기 (덮어쓰기 방지)
            if self.client_sync_var.get():
                self.client_sync_var.set(False)
                self._stop_client_sync()
            
            self._set_client_status(f"스냅샷 로드됨: {os.path.basename(filepath)}")
            
            # 시뮬레이션 시작
            self.start_replay_simulation(snapshot)
            
        except Exception as e:
            messagebox.showerror("오류", f"스냅샷을 불러오는 중 오류가 발생했습니다:\n{e}")

    def start_replay_simulation(self, snapshot):
        """스냅샷 데이터를 기반으로 1-2-2-2-2-1 패턴의 픽 시뮬레이션을 시작합니다."""
        # 1. 픽 데이터 준비 (유효한 챔피언 픽만)
        raw_allies = self._normalize_client_entries(snapshot.get("allies", []))
        items_allies = [
            {"data": e, "is_ally": True, "pickTurn": e.get("pickTurn", 0)} 
            for e in raw_allies if e.get("canonical")
        ]
        
        raw_enemies = self._normalize_client_entries(snapshot.get("enemies", []))
        items_enemies = [
            {"data": e, "is_ally": False, "pickTurn": e.get("pickTurn", 0)} 
            for e in raw_enemies if e.get("canonical")
        ]
        
        # DEBUG: Check if items are loaded
        # messagebox.showinfo("Debug", f"Allies: {len(items_allies)}, Enemies: {len(items_enemies)}")
        if not items_allies and not items_enemies:
             messagebox.showerror("Debug", "데이터 정규화 실패: 챔피언 이름을 인식할 수 없습니다.")
             return
        
        # pickTurn이 있으면 정렬해서 순서 최대한 준수
        items_allies.sort(key=lambda x: (x["pickTurn"] if x["pickTurn"] > 0 else 999))
        items_enemies.sort(key=lambda x: (x["pickTurn"] if x["pickTurn"] > 0 else 999))
        
        # 2. 선픽 진영 확인
        first_pick_side = snapshot.get("firstPickSide")
        if not first_pick_side:
            # pickTurn 최소값을 가진 진영이 선픽
            min_ally = min((x["pickTurn"] for x in items_allies if x["pickTurn"] > 0), default=999)
            min_enemy = min((x["pickTurn"] for x in items_enemies if x["pickTurn"] > 0), default=999)
            if min_ally < min_enemy:
                first_pick_side = "ally"
            elif min_enemy < min_ally:
                first_pick_side = "enemy"
            else:
                first_pick_side = "ally" # Default
                
        is_ally_first = (first_pick_side == "ally")
        
        # 3. 1-2-2-2-2-1 패턴으로 그룹 생성
        # 전체 순서: [First(1), Second(2), First(2), Second(2), First(2), Second(1)]
        pattern = [1, 2, 2, 2, 2, 1]
        groups = []
        
        import collections
        q_ally = collections.deque(items_allies)
        q_enemy = collections.deque(items_enemies)
        
        # 현재 턴이 선픽팀인지 여부 (True면 Ally 차례, False면 Enemy 차례)
        # 선픽이 Ally면 True부터 시작.
        is_current_turn_ally = is_ally_first
        
        for count in pattern:
            current_group = []
            target_q = q_ally if is_current_turn_ally else q_enemy
            
            # 필요한 개수만큼 꺼내기
            for _ in range(count):
                if target_q:
                    current_group.append(target_q.popleft())
            
            if current_group:
                groups.append(current_group)
            
            # 다음 그룹을 위해 턴 교체
            is_current_turn_ally = not is_current_turn_ally
            
        # 잔여 픽 처리 (혹시 패턴보다 데이터가 많거나 꼬인 경우)
        while q_ally or q_enemy:
            remnants = []
            if q_ally: remnants.append(q_ally.popleft())
            if q_enemy: remnants.append(q_enemy.popleft())
            if remnants:
                groups.append(remnants)

        if not groups:
            messagebox.showinfo("알림", "재생할 픽 데이터가 없습니다.")
            return

        # UI 초기화 (기존 슬롯 비우기)
        self.reset_banpick_slots()
        
        # 시뮬레이션 실행 (재귀 호출)
        self._replay_step(groups, 0, snapshot)

    def _replay_step(self, groups, step_index, original_snapshot):
        if step_index >= len(groups):
            self._set_client_status("시뮬레이션 완료")
            self.last_client_snapshot = original_snapshot
            return
            
        current_group = groups[step_index]
        self._set_client_status(f"시뮬레이션 중... 단계 {step_index + 1}/{len(groups)}")
        
        # 현재 단계까지의 모든 픽을 모아서 전체 스냅샷을 재구성
        current_picks_flat = []
        for i in range(step_index + 1):
            current_picks_flat.extend(groups[i])
            
        # allies / enemies 분리
        current_allies = [p["data"] for p in current_picks_flat if p["is_ally"]]
        current_enemies = [p["data"] for p in current_picks_flat if not p["is_ally"]]
        
        # UI 업데이트 (기존 로직 활용, 단 정렬 끄기)
        changed = False
        changed |= self._populate_side_from_client("allies", current_allies, sort_by_lane=False)
        changed |= self._populate_side_from_client("enemies", current_enemies, sort_by_lane=False)
        
        if changed:
            self.update_banpick_recommendations()

        # 다음 단계 예약 (3초 후)
        self.root.after(3000, lambda: self._replay_step(groups, step_index + 1, original_snapshot))

    def on_lcu_check_clicked(self):
        if requests is None:
            messagebox.showerror("클라이언트 연결 점검", "requests 패키지가 설치되어 있지 않아 점검을 수행할 수 없습니다.")
            return
        success, report, _details = diagnose_lcu_connection()
        if report:
            status_line = report.splitlines()[-1]
        else:
            status_line = "연결 성공" if success else "연결 실패"
        self.lcu_status_var.set(status_line)
        if success:
            self.client_sync_checkbox.config(state="normal")
            self.client_fetch_button.config(state="normal")
            messagebox.showinfo("클라이언트 연결 점검", report)
            if self.client_sync_var.get():
                self._start_client_sync()
        else:
            self.client_sync_checkbox.config(state="disabled")
            self.client_fetch_button.config(state="disabled")
            messagebox.showerror("클라이언트 연결 점검", report)

    def ignore_selected_recommendations(self):
        if self.ignore_tab:
            # 어느 라인 칸에서 고른 줄이든 뺀다. 조합 표의 줄은 둘 중 누구를 뺄지 알 수 없어 다루지 않는다
            picks = [(panel.get("lane"), panel["tree"].item(item, "values")[0])
                     for panel in self.lane_panels for item in panel["tree"].selection()]
            self.ignore_tab.ignore_selected_recommendations(picks)

    def persist_ignored_champions(self):
        save_lane_champions(IGNORED_CHAMPIONS_FILE, self.ignored_champions)

    def on_ignore_list_updated(self):
        if hasattr(self, "stats_tab"):
            self.stats_tab.refresh_ignored()
        # Update caches if necessary (not directly exposed now, managed by tabs)
        # But wait, counter_synergy_tab has caches.
        if self.counter_synergy_tab:
            for dataset in self.counter_synergy_tab.counter_cache.values():
                self._apply_ignore_filter(dataset)
            for dataset in self.counter_synergy_tab.synergy_cache.values():
                self._apply_ignore_filter(dataset)
            self._apply_ignore_filter(self.counter_synergy_tab.all_data)
            self._apply_ignore_filter(self.counter_synergy_tab.synergy_data)
            self.counter_synergy_tab.update_GUI()
            self.counter_synergy_tab.update_synergy_GUI()

        self.update_banpick_recommendations()
        if self.op_duos_tab:
            self.op_duos_tab.populate_synergy_highlights()
        if self.ignore_tab:
            self.ignore_tab.refresh()

    def _create_banpick_column(self, parent, title, side_key):
        column = tk.LabelFrame(parent, text=title)
        for idx in range(5):
            slot_frame = tk.Frame(column, highlightthickness=1, padx=6, pady=6)  # 테두리 색은 apply_theme 의 *Frame.highlightBackground
            slot_frame.pack(fill="x", pady=4)

            title_label = tk.Label(slot_frame, text=f"슬롯 {idx + 1}", font=(TITLE_FONT, 10))
            title_label.grid(row=0, column=0, sticky="w")

            # 슬롯 프레임의 컬럼 가중치 설정 (가로 크기 최적화)
            # 제목이 차례 표시(TURN_SLOT_MARKS)로 바뀌어도 열이 넓어지지 않게, 수동 체크박스 왼쪽에 두던 여백 10px 을 제목 칸에 준다
            slot_frame.grid_columnconfigure(0, weight=1, minsize=title_label.winfo_reqwidth() + 10)  # entry 영역 확장
            slot_frame.grid_columnconfigure(2, weight=0)  # lane_box 영역 (고정 크기)
            slot_frame.grid_columnconfigure(4, weight=0)  # search_button 영역 (고정 크기)
            
            # Manual Checkbox
            manual_var = tk.BooleanVar(value=False)
            manual_check = tk.Checkbutton(
                slot_frame,
                text="수동",
                variable=manual_var
            )
            manual_check.grid(row=0, column=1, sticky="e")

            # Exclude Checkbox
            exclude_var = tk.BooleanVar(value=False)
            exclude_var.trace_add("write", lambda *args: (self.update_banpick_recommendations(), self.update_team_total_scores()))
            exclude_check = tk.Checkbutton(
                slot_frame,
                text="데이터 제외",
                variable=exclude_var
            )
            exclude_check.grid(row=0, column=2, padx=(2, 0), sticky="e")

            clear_button = tk.Button(slot_frame, text="데이터 제거", width=8)
            clear_button.grid(row=0, column=3, padx=(6, 0), sticky="e")

            entry = tk.Entry(slot_frame, width=11)
            entry.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(4, 2))

            lane_box = ttk.Combobox(slot_frame, values=LANES, state="readonly", width=9)
            lane_box.grid(row=1, column=2, padx=(6, 0), pady=(4, 2), sticky="w")
            if idx < len(BANPICK_DEFAULT_LANES):
                lane_box.set(BANPICK_DEFAULT_LANES[idx])
            else:
                lane_box.set("라인 선택")

            search_button = tk.Button(slot_frame, text="검색", width=5)
            search_button.grid(row=1, column=3, padx=(6, 0), sticky="e")

            stats_button = tk.Button(slot_frame, text="통계 확인", width=8)
            stats_button.grid(row=2, column=3, padx=(6, 0), pady=(1, 0), sticky="e")

            result_var = tk.StringVar(value="검색 결과 없음")
            result_label = tk.Label(slot_frame, textvariable=result_var, anchor="w")
            # 통계 확인 버튼과 같은 줄에 둔다 (줄을 따로 쓰면 슬롯이 한 줄씩 높아진다)
            result_label.grid(row=2, column=0, columnspan=3, sticky="ew", pady=(6, 0))

            slot = {
                "side": side_key,
                "index": idx,
                "frame": slot_frame,
                "title_label": title_label,
                "entry": entry,
                "lane": lane_box,
                "button": search_button,
                "stats_button": stats_button,
                "clear_button": clear_button,
                "result_var": result_var,
                "result_label": result_label,  # 툴팁용
                "exclude_var": exclude_var,
                "manual_var": manual_var,
                "display_name": None,
                "canonical_name": None,
                "selected_lane": None,
                "synergy_dataset": None,
                "counter_dataset": None,
                "last_lane_value": None,
                "last_lane": None,
                "score_details": None  # 점수 계산 상세 정보
            }

            search_button.configure(command=lambda s=slot: self.perform_banpick_search(s))
            stats_button.configure(command=lambda s=slot: self.open_champion_stats(s))
            entry.bind("<Return>", lambda event, s=slot: self.perform_banpick_search(s))
            lane_box.bind("<<ComboboxSelected>>", lambda _event, s=slot: self.on_banpick_lane_changed(s))
            clear_button.configure(command=lambda s=slot: self.clear_banpick_slot(s))

            slot["autocomplete"] = AutocompletePopup(
                entry,
                self.get_autocomplete_candidates,
                on_select=lambda _value, s=slot: self.perform_banpick_search(s, auto_trigger=False)
            )
            
            # 점수 상세 정보 툴팁 추가
            slot["tooltip"] = ScoreTooltip(
                result_label,
                lambda s=slot: self._get_score_tooltip_text(s)
            )

            self._update_slot_lane_cache(slot)
            self.banpick_slots[side_key].append(slot)

        # 밴 챔피언 표시 레이블 (각 팀 컬럼 상단)
        ban_label = tk.Label(
            column,
            text="밴: -",
            anchor="w",
        )
        ban_label.pack(fill="x", pady=(10, 2))

        # 조합 점수 레이블을 컬럼 내부 하단에 추가
        default_color = self.current_theme.get("score_default", "blue")
        total_label = tk.Label(column, text="조합 점수: 0.00", font=(TITLE_FONT, 11), fg=default_color)
        total_label.pack(fill="x", pady=(0, 5))

        if side_key == "allies":
            # AP 딜러 경고(나를 뺀 아군 AP 딜러가 2명 이상)는 "우리팀" 제목 줄 옆에 둔다: 줄을 새로 쓰면 열이 높아져 아래 버튼이 눌린다
            title_row = tk.Frame(column)
            tk.Label(title_row, text=title, font=(TITLE_FONT, 10)).pack(side="left")
            self.ap_warning_label = tk.Label(title_row, font=("Segoe UI", 9, "bold"),
                                             fg=self.current_theme.get("score_low", "#C62828"))
            self.ap_warning_names = []
            ScoreTooltip(self.ap_warning_label, lambda: "AP 딜러: " + ", ".join(self.ap_warning_names))
            column.configure(labelwidget=title_row)

        return column, total_label, ban_label

    def manual_client_import(self):
        if not self.client_sync_supported or not self.client_watcher:
            if self.client_sync_error:
                messagebox.showerror("클라이언트 연동", self.client_sync_error)
            return
        snapshot, message = self.client_watcher.fetch_snapshot()
        if snapshot:
            changed = self._apply_client_snapshot(snapshot)
            phase = snapshot.get("phase")
            
            # phase가 없으면 타이머나 팀 정보 유무로 대체 표시
            if not phase:
                has_team_info = bool(snapshot.get("allies") or snapshot.get("enemies"))
                timer_phase = snapshot.get("timer", {}).get("phase") if isinstance(snapshot, dict) else None
                if timer_phase:
                    phase = f"Timer:{timer_phase}"
                elif has_team_info:
                    phase = "Custom/Active"
                else:
                    phase = "알 수 없음"

            status = f"{phase} - 수동 동기화 완료"
            self._set_client_status(status)
            if not changed:
                info = "픽창 정보를 확인했으나 변경된 내용이 없습니다."
                if message:
                    info = f"{message} (변경 없음)"
                messagebox.showinfo("클라이언트 연동", info)
            return
        info = message or "픽창 정보를 가져올 수 없습니다."
        messagebox.showinfo("클라이언트 연동", info)
        self._set_client_status(info)

    def on_client_sync_toggle(self):
        if not self.client_sync_supported or not self.client_watcher:
            self.client_sync_var.set(False)
            if self.client_sync_error:
                messagebox.showerror("클라이언트 연동", self.client_sync_error)
            return
        if self.client_sync_var.get():
            self._start_client_sync()
        else:
            self._stop_client_sync()

    def _start_client_sync(self):
        if not self.client_watcher:
            return
        self._set_client_status("클라이언트 감지 중...")
        self.client_watcher.start(self.handle_client_snapshot, self.handle_client_status)

    def _stop_client_sync(self):
        if self.client_watcher:
            self.client_watcher.stop()
        self._set_client_status("클라이언트 연동 꺼짐")
        self._set_pick_turn(None)

    def _set_pick_turn(self, turn):
        if turn != self.pick_turn:
            self.pick_turn = turn
            self.update_banpick_recommendations()

    def handle_client_snapshot(self, snapshot, _message=None):
        if not snapshot:
            # 픽창이 사라졌다 (게임 시작, 닷지): 슬롯은 남기고 차례 표시만 지운다
            self.root.after(0, lambda: self._set_pick_turn(None))
            return
        self.root.after(0, lambda: self._apply_snapshot_and_status(snapshot))

    def handle_client_status(self, message):
        self.root.after(0, lambda: self._set_client_status(message))

    def save_snapshot(self):
        if not hasattr(self, "last_client_snapshot") or not self.last_client_snapshot:
            messagebox.showinfo("Info", "저장할 스냅샷 데이터가 없습니다.")
            return

        debug_dir = "debug_data"
        if not os.path.exists(debug_dir):
            os.makedirs(debug_dir)
        
        timestamp = int(time.time())
        filename = f"snapshot_{timestamp}.json"
        filepath = os.path.join(debug_dir, filename)
        
        try:
            with open(filepath, "w", encoding="utf-8") as f:
                json.dump(self.last_client_snapshot, f, indent=4, ensure_ascii=False)
            messagebox.showinfo("Success", f"스냅샷이 저장되었습니다:\n{filepath}")
        except Exception as e:
            messagebox.showerror("Error", f"스냅샷 저장 실패: {e}")

    def _apply_snapshot_and_status(self, snapshot):
        changed = self._apply_client_snapshot(snapshot)
        # 차례는 감시 스레드가 계속 새로 읽어 줄 때만 따라간다 (자동 동기화를 끈 직후에 도착한 응답의 차례는 버린다)
        self._set_pick_turn(snapshot.get("turn") if self.client_sync_var.get() else None)
        phase = snapshot.get("phase")
        
        # 자동 동기화 상태에서도 phase가 없을 때 메시지 구체화
        if not phase:
            has_team_info = bool(snapshot.get("allies") or snapshot.get("enemies"))
            timer_phase = snapshot.get("timer", {}).get("phase") if isinstance(snapshot, dict) else None
            if timer_phase:
                phase = f"Timer:{timer_phase}"
            elif has_team_info:
                phase = "Custom/Active"
            else:
                phase = "알 수 없음"
                
        status = f"{phase} - 자동 동기화"
        if not changed:
            status = f"{phase} - 업데이트 없음"
        self._set_client_status(status)

    def _apply_client_snapshot(self, snapshot):
        # 클라이언트가 알려 주는 내 포지션이 바뀌면(새 판, 포지션 스왑) 나의 라인을 거기에 맞춘다.
        # 값이 그대로인 동안은 건드리지 않아서, 그 판에서 손으로 바꾼 라인은 남는다
        local = (snapshot.get("gameId"), snapshot.get("localLane"))
        if all(local) and local != self._synced_local_lane:
            self._synced_local_lane = local
            self.my_lane_var.set(local[1])
        allies = self._normalize_client_entries(snapshot.get("allies", []))
        enemies = self._normalize_client_entries(snapshot.get("enemies", []))
        changed = False
        changed |= self._populate_side_from_client("allies", allies)
        changed |= self._populate_side_from_client("enemies", enemies)

        # 밴 정보 업데이트
        previous_bans = self.banned_champions
        self._update_banned_champions_from_snapshot(snapshot)
        if self.banned_champions != previous_bans:
            changed = True
            self._refresh_blind_pick_views()

        if changed:
            self.update_banpick_recommendations()
        self.last_client_snapshot = snapshot
        return changed

    def _normalize_client_entries(self, entries):
        normalized_entries = []
        for entry in entries:
            name = entry.get("name")
            champion_id = entry.get("championId")
            is_local_player = entry.get("isLocalPlayer", False)
            
            canonical = self.resolve_champion_name(name) if name else None
            if not canonical and isinstance(champion_id, int) and self.client_watcher:
                alias = self.client_watcher.resolve_champion_id(champion_id)
                canonical = self.resolve_champion_name(alias) if alias else None
                name = name or alias
            display = name or str(champion_id)
            normalized = None
            if canonical:
                normalized = canonical.lower()
                display = self.display_lookup.get(canonical, canonical.title())
            elif isinstance(name, str):
                normalized = name.lower()
            elif champion_id:
                normalized = str(champion_id)
            normalized_entries.append({
                "display": display,
                "canonical": canonical or name or str(champion_id),
                "normalized": normalized,
                "isLocalPlayer": is_local_player,
                "pickTurn": entry.get("pickTurn", 0), # Preserve data
                "cellId": entry.get("cellId"),       # Preserve data
                "assignedPosition": entry.get("assignedPosition"), # Preserve data
                # 클라이언트가 준 포지션인지 (없으면 _resolve_lane_conflicts_by_pick_rate 가 픽률로 추정해 채운다)
                "positionFromClient": bool(entry.get("assignedPosition"))
            })
        return normalized_entries

    def _update_banned_champions_from_snapshot(self, snapshot: dict | None):
        """LCU 스냅샷에서 밴된 챔피언 목록을 추출해 self.banned_champions 및 UI를 갱신합니다."""
        if not snapshot:
            self.banned_champions = set()
            self._update_ban_labels([], [])
            return

        def _extract_ids(snapshot_dict, primary_key: str, fallback_key: str) -> list[int]:
            """allyBans/enemyBans → 없으면 bans.myTeamBans/theirTeamBans 순으로 ID 리스트 추출."""
            ids = snapshot_dict.get(primary_key)
            if not isinstance(ids, list):
                ids = []
                bans_struct = snapshot_dict.get("bans")
                if isinstance(bans_struct, dict):
                    raw_ids = bans_struct.get(fallback_key) or []
                    if isinstance(raw_ids, list):
                        ids = raw_ids
            # 정수 ID만 필터링
            return [cid for cid in ids if isinstance(cid, int) and cid > 0]

        ally_ids = _extract_ids(snapshot, "allyBans", "myTeamBans")
        enemy_ids = _extract_ids(snapshot, "enemyBans", "theirTeamBans")

        if not ally_ids and not enemy_ids:
            self.banned_champions = set()
            self._update_ban_labels([], [])
            return

        def _resolve_ids(id_list: list[int]) -> tuple[set[str], list[str]]:
            lowered_set: set[str] = set()
            display_names: list[str] = []
            for cid in id_list:
                alias = None
                if getattr(self, "client_watcher", None) is not None:
                    try:
                        alias = self.client_watcher.resolve_champion_id(cid)
                    except Exception:
                        alias = None

                name_candidate = alias or str(cid)
                canonical = self.resolve_champion_name(name_candidate)
                if canonical:
                    lowered = canonical.strip().lower()
                    lowered_set.add(lowered)
                    display_names.append(self.format_display_name(canonical))
                else:
                    lowered = str(name_candidate).strip().lower()
                    lowered_set.add(lowered)
                    display_names.append(str(name_candidate))
            return lowered_set, display_names

        ally_set, ally_names = _resolve_ids(ally_ids)
        enemy_set, enemy_names = _resolve_ids(enemy_ids)

        # 추천 필터링용: 양 팀 밴을 모두 합친 집합
        self.banned_champions = ally_set.union(enemy_set)

        # UI 텍스트 갱신
        self._update_ban_labels(ally_names, enemy_names)

    def _update_ban_labels(self, ally_names: list[str], enemy_names: list[str]):
        """팀별 밴 챔피언 레이블 텍스트를 갱신합니다."""
        labels = getattr(self, "ban_labels", None)
        if not isinstance(labels, dict):
            return

        def _format(names: list[str]) -> str:
            if not names:
                return "밴: -"
            return "밴: " + ", ".join(names)

        ally_label = labels.get("allies")
        if ally_label:
            ally_label.config(text=_format(ally_names))

        enemy_label = labels.get("enemies")
        if enemy_label:
            enemy_label.config(text=_format(enemy_names))

    def _get_champion_lane_pick_rates(self, champion_name):
        """
        Calculate pick rate (games count) for each lane for a champion.
        Returns a dict: {'jungle': 12000, 'support': 500, ...}
        """
        if not champion_name:
            return {}
            
        full_name = self.resolve_champion_name(champion_name)
        if not full_name:
            return {}
            
        pick_rates = {}
        
        for lane in LANES:
            data_filename = f"{full_name}_{lane}.json".replace(" ", "_")
            filename = os.path.join(resolve_resource_path("data"), data_filename)
            
            try:
                with open(filename, "r", encoding="utf-8") as file:
                    raw_data = json.load(file)
                    
                    # Get games count from counters -> [lane]
                    # We use the same lane key to avoid double counting
                    counters = raw_data.get("counters", {})
                    lane_data = counters.get(lane, {})
                    
                    total_games = 0
                    for enemy_data in lane_data.values():
                        games_str = enemy_data.get("games", "0")
                        games = int(str(games_str).replace(",", ""))
                        total_games += games
                        
                    if total_games > 0:
                        pick_rates[lane] = total_games
                        
            except (FileNotFoundError, json.JSONDecodeError, OSError, ValueError):
                continue
                
        return pick_rates

    def _resolve_lane_conflicts_by_pick_rate(self, side_key, entries):
        """
        Resolve lane conflicts using pick rate data.
        Uses optimal matching algorithm to maximize total pick rate sum.
        """
        # Only process if any entry is missing assignedPosition
        if all(e.get("assignedPosition") for e in entries):
            return entries

        # Separate entries with and without assigned positions
        fixed_assignments = {}  # {index: lane}
        unassigned_champions = []  # [(index, entry, rates)]
        
        for i, entry in enumerate(entries):
            name = entry.get("canonical") or entry.get("display")
            rates = self._get_champion_lane_pick_rates(name)
            current_pos = entry.get("assignedPosition")
            
            # If entry already has a valid position, fix it
            if current_pos and current_pos.lower() in LANES:
                fixed_assignments[i] = current_pos.lower()
            else:
                unassigned_champions.append({
                    "index": i,
                    "entry": entry,
                    "rates": rates
                })
        
        # If all are fixed, return early
        if not unassigned_champions:
            return entries
        
        # Get fixed lanes to avoid conflicts
        fixed_lanes = set(fixed_assignments.values())
        available_lanes = set(LANES) - fixed_lanes
        
        # If no available lanes, can't assign anything
        if not available_lanes:
            return entries
        
        # Find optimal assignment for unassigned champions using backtracking
        best_assignment = {}
        best_score = -1
        
        def backtrack(champion_idx, used_lanes, current_score):
            nonlocal best_assignment, best_score
            
            if champion_idx >= len(unassigned_champions):
                # All champions assigned, check if this is better
                if current_score > best_score:
                    best_score = current_score
                    best_assignment = used_lanes.copy()
                return
            
            champ = unassigned_champions[champion_idx]
            champ_index = champ["index"]
            rates = champ["rates"]
            
            # Get possible lanes for this champion (lanes with pick rate > 0)
            possible_lanes = [lane for lane in available_lanes if rates.get(lane, 0) > 0]
            
            # If no rates available, try all available lanes
            if not rates:
                possible_lanes = list(available_lanes)
            
            # Try each possible lane for this champion
            for lane in possible_lanes:
                if lane in used_lanes.values():
                    continue  # Lane already used
                
                # Get pick rate for this lane
                pick_rate = rates.get(lane, 0)
                
                used_lanes[champ_index] = lane
                backtrack(champion_idx + 1, used_lanes, current_score + pick_rate)
                del used_lanes[champ_index]
            
            # Also try not assigning this champion (if it has no valid rates or all lanes are taken)
            if not possible_lanes:
                backtrack(champion_idx + 1, used_lanes, current_score)
        
        # Start backtracking
        backtrack(0, {}, 0)
        
        # Apply the best assignment found
        for champ_index, lane in best_assignment.items():
            entries[champ_index]["assignedPosition"] = lane
        
        # If some champions weren't assigned, try greedy fallback for remaining
        remaining_champions = [
            champ for champ in unassigned_champions 
            if champ["index"] not in best_assignment
        ]
        remaining_lanes = available_lanes - set(best_assignment.values())
        
        if remaining_champions and remaining_lanes:
            # Greedy assignment for remaining
            remaining_assignments = []
            for champ in remaining_champions:
                rates = champ["rates"]
                for lane in remaining_lanes:
                    if lane in rates:
                        remaining_assignments.append({
                            "index": champ["index"],
                            "lane": lane,
                            "count": rates[lane]
                        })
            
            remaining_assignments.sort(key=lambda x: x["count"], reverse=True)
            used_lanes = set(best_assignment.values())
            assigned_champions = set(best_assignment.keys())
            
            for assign in remaining_assignments:
                idx = assign["index"]
                lane = assign["lane"]
                
                if idx in assigned_champions:
                    continue
                if lane in used_lanes:
                    continue
                
                entries[idx]["assignedPosition"] = lane
                assigned_champions.add(idx)
                used_lanes.add(lane)
            
        return entries

    def _populate_side_from_client(self, side_key, entries, sort_by_lane=True):
        # Apply fallback logic for both allies and enemies if needed (e.g. custom games)
        entries = self._resolve_lane_conflicts_by_pick_rate(side_key, entries)

        slots = self.banpick_slots.get(side_key, [])
        if not slots:
            return False
        
        # Sort entries by lane if assignedPosition is available
        lane_priority = {
            'top': 0,
            'jungle': 1,
            'middle': 2,
            'bottom': 3,
            'utility': 4,
            'support': 4
        }
        
        def get_sort_key(entry):
            pos = entry.get("assignedPosition", "").lower()
            return lane_priority.get(pos, 99)

        # Only sort if at least one entry has a valid assigned position
        if sort_by_lane and any(entry.get("assignedPosition") for entry in entries):
            entries = sorted(entries, key=get_sort_key)

        changed = False
        for idx, slot in enumerate(slots):
            if idx < len(entries):
                changed |= self._populate_slot_from_client(slot, entries[idx])
            else:
                changed |= self._clear_slot_from_client(slot)
        if side_key == "allies":
            # 포지션 스왑으로 채워진 슬롯이 다른 슬롯의 라인을 가져가면 그 라인이 둘이 되고 하나가 사라진다:
            # 겹친 빈 슬롯에 사라진 라인을 돌려줘서 차례의 라인을 가진 슬롯이 늘 있게 한다
            seen = set()
            missing = [lane for lane in LANES if lane not in {slot["lane"].get() for slot in slots}]
            for slot in sorted(slots, key=lambda slot: not slot["entry"].get()):  # 채워진 슬롯이 라인을 지킨다
                lane = slot["lane"].get()
                if lane in seen and missing and not slot["entry"].get():
                    slot["lane"].set(missing.pop(0))
                    self._update_slot_lane_cache(slot)
                    changed = True
                seen.add(slot["lane"].get())
        return changed

    def _populate_slot_from_client(self, slot, entry):
        normalized = entry.get("normalized")
        canonical = entry.get("canonical")
        display = entry.get("display")
        is_local_player = entry.get("isLocalPlayer")
        
        if not canonical:
            return False
            
        slot_canonical = slot.get("canonical_name")
        
        # If this is the local player and my_lane_var is not set, set it to the lane this slot ends up on:
        # the client's assigned position (applied below unless the slot is manual), else the slot's current lane
        if is_local_player and not self.my_lane_var.get():
            lane_value = (entry.get("assignedPosition") or "").lower().replace("utility", "support")
            if lane_value not in LANES or (slot.get("manual_var") and slot["manual_var"].get()):
                lane_value = slot["lane"].get().lower() if slot.get("lane") else ""
            if lane_value in LANES:
                self.my_lane_var.set(lane_value)
        
        is_manual = slot.get("manual_var") and slot.get("manual_var").get()
        # 클라이언트가 알려 준 우리팀 포지션. 상대팀과 포지션 없는 방의 값은 픽률로 추정한 것이라 여기서 쓰지 않는다
        client_lane = None
        if slot.get("side") == "allies" and entry.get("positionFromClient"):
            client_lane = (entry.get("assignedPosition") or "").lower().replace("utility", "support")

        if slot_canonical and normalized and slot_canonical.lower() == normalized:
            slot["client_last_champion"] = normalized
            # 챔피언은 그대로인데 클라이언트의 포지션이 바뀌었으면(포지션 스왑) 아래에서 슬롯의 라인을 고친다.
            # 클라이언트 값이 그대로면 손으로 바꾼 라인을 둔다
            last_lane = slot.get("client_last_lane")
            if is_manual or client_lane not in LANES or not last_lane or client_lane == last_lane:
                return False

        widget = slot.get("entry")
        if widget:
            widget.delete(0, tk.END)
            widget.insert(0, display)

        # LCU assignedPosition handling
        assigned_position = entry.get("assignedPosition")
        target_lane = None
        
        if assigned_position and not is_manual:
            assigned_position = assigned_position.lower()
            if assigned_position == "utility":
                assigned_position = "support"
            if assigned_position in LANES:
                target_lane = assigned_position
                lane_box = slot.get("lane")
                if lane_box:
                    current_lane = lane_box.get()
                    
                    # Check if target_lane is already used by another slot
                    side_key = slot.get("side")
                    conflicting_slot = None
                    
                    if side_key and target_lane != current_lane:
                        for other_slot in self.banpick_slots.get(side_key, []):
                            if other_slot is slot:
                                continue
                            other_lane = other_slot.get("lane")
                            if other_lane and other_lane.get() == target_lane:
                                # Found a conflict - check if the other slot is empty
                                other_entry = other_slot.get("entry")
                                if other_entry and not other_entry.get():
                                    # Other slot is empty, we can take this lane
                                    conflicting_slot = other_slot
                                    break
                    
                    # Set the lane for current slot
                    lane_box.set(target_lane)
                    self._update_slot_lane_cache(slot, target_lane)
                    
                    # If there was a conflicting empty slot, swap its lane
                    if conflicting_slot:
                        conflicting_lane_box = conflicting_slot.get("lane")
                        if conflicting_lane_box and current_lane:
                            conflicting_lane_box.set(current_lane)
                            self._update_slot_lane_cache(conflicting_slot, current_lane)
                        
                        # Swap exclude_var
                        slot_exclude = slot.get("exclude_var")
                        conflicting_exclude = conflicting_slot.get("exclude_var")
                        if slot_exclude and conflicting_exclude:
                            val1 = slot_exclude.get()
                            val2 = conflicting_exclude.get()
                            slot_exclude.set(val2)
                            conflicting_exclude.set(val1)
                        
                        # Swap manual_var (optional but good for consistency)
                        slot_manual = slot.get("manual_var")
                        conflicting_manual = conflicting_slot.get("manual_var")
                        if slot_manual and conflicting_manual:
                            val1 = slot_manual.get()
                            val2 = conflicting_manual.get()
                            slot_manual.set(val2)
                            conflicting_manual.set(val1)
                        
                        # Note: my_lane_var doesn't need to be swapped because it's lane-based, not slot-based

        success = self.perform_banpick_search(slot, auto_trigger=True, force_lane=target_lane)
        if success:
            slot["client_last_champion"] = normalized or (canonical.lower() if isinstance(canonical, str) else canonical)
            slot["client_last_lane"] = client_lane
        return success

    def _clear_slot_from_client(self, slot):
        if not slot.get("client_last_champion"):
            return False
        self.clear_banpick_slot(slot, reset_lane=False, suppress_update=True)
        slot["client_last_champion"] = None
        slot["client_last_lane"] = None
        return True

    def _set_client_status(self, message):
        if hasattr(self, "client_status_var"):
            self.client_status_var.set(message)

    def _update_slot_lane_cache(self, slot, lane_value=None):
        if not slot:
            return
        lane_text = lane_value
        if lane_text is None:
            lane_widget = slot.get("lane")
            if lane_widget:
                lane_text = lane_widget.get()
        slot["last_lane_value"] = lane_text
        if isinstance(lane_text, str):
            lowered = lane_text.lower()
            slot["last_lane"] = lowered if lowered in LANES else None
        else:
            slot["last_lane"] = None

    def on_banpick_lane_changed(self, slot):
        if not slot or self._lane_swap_guard:
            return
        lane_box = slot.get("lane")
        if not lane_box:
            return
        new_value = lane_box.get()
        previous_value = slot.get("last_lane_value")
        if previous_value == new_value:
            return

        self._update_slot_lane_cache(slot, new_value)
        new_lane = slot.get("last_lane")
        if not new_lane:
            self.update_banpick_recommendations()
            return

        side_key = slot.get("side")
        if not side_key or side_key not in self.banpick_slots:
            self.update_banpick_recommendations()
            return

        swap_target = None
        for other in self.banpick_slots.get(side_key, []):
            if other is slot:
                continue
            other_box = other.get("lane")
            if not other_box:
                continue
            other_value = other_box.get()
            other_lane = other_value.lower() if isinstance(other_value, str) else ""
            if other_lane == new_lane:
                swap_target = other
                break

        if swap_target and previous_value is not None:
            swap_box = swap_target.get("lane")
            if swap_box:
                self._lane_swap_guard = True
                try:
                    swap_box.set(previous_value)
                finally:
                    self._lane_swap_guard = False
                self._update_slot_lane_cache(swap_target, previous_value)
            # Note: my_lane_var doesn't need to be swapped because it's lane-based, not slot-based

        self.update_banpick_recommendations()

    def clear_banpick_slot(self, slot, reset_lane=False, suppress_update=False):
        if not slot:
            return
        entry = slot.get("entry")
        lane_box = slot.get("lane")
        result_var = slot.get("result_var")
        if entry:
            entry.delete(0, tk.END)
        if reset_lane and lane_box:
            idx = slot.get("index", 0)
            if idx < len(BANPICK_DEFAULT_LANES):
                lane_box.set(BANPICK_DEFAULT_LANES[idx])
            else:
                lane_box.set("Select Lane")
            self._update_slot_lane_cache(slot)
        if result_var:
            result_var.set("검색 결과 없음")
        slot["display_name"] = None
        slot["canonical_name"] = None
        slot["selected_lane"] = None
        slot["synergy_dataset"] = None
        slot["counter_dataset"] = None
        
        # Reset exclude and manual checkbox
        exclude_var = slot.get("exclude_var")
        if exclude_var:
            exclude_var.set(False)
        manual_var = slot.get("manual_var")
        if manual_var:
            manual_var.set(False)
        
        if not suppress_update:
            self.update_banpick_recommendations()
            self.update_team_total_scores()
            # 모든 슬롯의 점수 표시 업데이트
            self._update_all_slot_scores()

    def get_autocomplete_candidates(self):
        return self.autocomplete_candidates

    def open_champion_stats(self, slot):
        """슬롯 챔피언의 LoLalytics 빌드 페이지를 연다."""
        if not slot:
            return

        canonical = slot.get("canonical_name")
        if not canonical:
            entry_widget = slot.get("entry")
            champion_name = entry_widget.get().strip() if entry_widget else ""
            if champion_name:
                canonical = self.resolve_champion_name(champion_name)

        if not canonical:
            messagebox.showerror("통계 확인", "챔피언을 먼저 입력하거나 검색하세요.")
            return

        slug = canonical.lower().replace("'", "").replace(".", "").replace(" ", "")
        lane_box = slot.get("lane")
        lane = lane_box.get().lower() if lane_box else ""
        if lane not in LANES:
            lane = slot.get("selected_lane")
        lane_param = f"lane={lane}&" if lane in LANES else ""
        url = f"https://lolalytics.com/ko/lol/{slug}/build/?{lane_param}tier=master_plus&patch=30"
        webbrowser.open(url)

    def perform_banpick_search(self, slot, auto_trigger=False, force_lane=None):
        if not slot:
            return False
        entry_widget = slot.get("entry")
        lane_box = slot.get("lane")
        result_var = slot.get("result_var")
        if not entry_widget or not lane_box or not result_var:
            return False

        champion_name = entry_widget.get().strip()
        if not champion_name:
            if not auto_trigger:
                messagebox.showerror("Error", "챔피언 이름을 입력하세요.")
            return False

        lane = lane_box.get().lower()
        # "select lane" or empty string check
        is_lane_selected = lane in LANES

        if not is_lane_selected and not auto_trigger:
             # If manual search and no lane selected, show error
             messagebox.showerror("Error", "라인을 선택하세요.")
             return False

        full_name = self.resolve_champion_name(champion_name)
        if not full_name:
            autocomplete = slot.get("autocomplete")
            if autocomplete:
                unique_match = autocomplete.get_unique_match(champion_name)
                if unique_match:
                    entry_widget.delete(0, tk.END)
                    entry_widget.insert(0, unique_match)
                    entry_widget.icursor(tk.END)
                    champion_name = unique_match.strip()
                    full_name = self.resolve_champion_name(champion_name)
        if not full_name:
            if not auto_trigger:
                messagebox.showerror("Error", f"Champion name '{champion_name}' not found.")
            return False

        display_name = self.display_lookup.get(full_name, full_name.title())

        synergy_dataset = None
        counter_dataset = None
        
        is_manual = slot.get("manual_var") and slot.get("manual_var").get()
        if is_manual and auto_trigger:
            force_lane = lane

        
        # Determine best lane based on games count (only for auto-trigger AND if no lane selected)
        target_lane = lane
        if auto_trigger:
            if force_lane:
                target_lane = force_lane
            elif not is_lane_selected:
                # Only auto-detect lane if user hasn't selected one
                best_lane = self._find_best_lane_by_counters(full_name)
                if best_lane:
                    target_lane = best_lane
        
        # If we still don't have a valid target lane (e.g. manual trigger but invalid lane, though caught above),
        # or auto trigger failed to find best lane, ensure we have something valid or fallback
        if target_lane not in LANES:
             # Try to find best lane as fallback even if not auto_trigger, if the current selection is invalid
             best_lane = self._find_best_lane_by_counters(full_name)
             if best_lane:
                 target_lane = best_lane

        # Load datasets and capture the actual lane found
        synergy_dataset, synergy_lane, _ = self._load_lane_dataset(
            full_name,
            target_lane,
            "Synergy",
            "synergy",
            self.sanitize_synergy_entry,
            suppress_errors=True,
            apply_ignore_filter=False  # 슬롯 점수 계산에는 ignore filter 적용하지 않음
        )
        counter_dataset, counter_lane, _ = self._load_lane_dataset(
            full_name,
            target_lane,
            "Counter",
            "counters",
            self.sanitize_counter_entry,
            suppress_errors=True,
            apply_ignore_filter=False  # 슬롯 점수 계산에는 ignore filter 적용하지 않음
        )

        # Determine the final lane to use (prefer synergy lane if available, otherwise counter lane, or fallback to requested lane)
        final_lane = synergy_lane or counter_lane or lane

        # Lane Swap Logic
        if is_manual and auto_trigger:
            final_lane = lane  # Force final lane to current lane if manual

        current_lane_val = lane_box.get()
        current_lane = current_lane_val.lower() if current_lane_val else ""

        if final_lane != current_lane and final_lane in LANES:
            side_key = slot.get("side")
            swap_target = None
            if side_key:
                for other in self.banpick_slots.get(side_key, []):
                    if other is slot:
                        continue
                    other_val = other.get("lane").get()
                    other_l = other_val.lower() if other_val else ""
                    if other_l == final_lane:
                        swap_target = other
                        break
            
            # Update current slot
            lane_box.set(final_lane)
            self._update_slot_lane_cache(slot, final_lane)
            
            # Update swap target if found
            if swap_target:
                target_box = swap_target.get("lane")
                if target_box:
                    target_box.set(current_lane_val)
                    self._update_slot_lane_cache(swap_target, current_lane_val)
                
                # Swap active slot check if applicable
                current_active = self.active_slot_var.get()
                slot_key = f"{side_key}:{slot.get('index')}"
                target_key = f"{side_key}:{swap_target.get('index')}"
                
                if current_active == slot_key:
                    self.active_slot_var.set(target_key)
                elif current_active == target_key:
                    self.active_slot_var.set(slot_key)

        slot["display_name"] = display_name
        slot["canonical_name"] = full_name
        slot["selected_lane"] = final_lane
        slot["synergy_dataset"] = synergy_dataset
        slot["counter_dataset"] = counter_dataset
        
        # 모든 슬롯의 점수 재계산 (새 챔피언이 등록되면 다른 슬롯의 점수도 변경될 수 있음)
        self._update_all_slot_scores()

        if not auto_trigger:
            entry_widget.delete(0, tk.END)

        self.update_banpick_recommendations()
        self.update_team_total_scores()
        return True
    
    def _score_style(self, score):
        """점수에 따른 (이모지, 테마 색)"""
        t = self.current_theme
        if score > 102:
            return "🟢", t["score_high"]
        if score >= 98:
            return "🟡", t["score_medium"]
        return "🔴", t["score_low"]

    def _update_slot_score_display(self, slot):
        """슬롯의 점수를 계산하고 표시를 업데이트합니다"""
        result_var = slot.get("result_var")
        result_label = slot.get("result_label")
        if not result_var:
            return
        
        display_name = slot.get("display_name")
        selected_lane = slot.get("selected_lane")
        
        if not display_name or not selected_lane:
            result_var.set("검색 결과 없음")
            slot["score_details"] = None
            if result_label:
                # 테마에 맞는 텍스트 색상 사용
                fg_color = self.current_theme.get("fg_color", "#111111")
                result_label.config(fg=fg_color)
            return
        
        # 점수 계산 및 상세 정보 수집
        score, details = self.calculate_champion_score_with_details(slot)
        slot["score_details"] = details
        
        emoji, color = self._score_style(score)

        result_var.set(f"{emoji} {display_name} ({selected_lane}) score: {score:.2f}")
        if result_label:
            result_label.config(fg=color)
    
    def _update_all_slot_scores(self):
        """모든 슬롯의 점수 표시를 업데이트합니다"""
        for side_key in ["allies", "enemies"]:
            for slot in self.banpick_slots.get(side_key, []):
                self._update_slot_score_display(slot)

    def _check_champion_data_exists(self, champion_name, lane):
        """
        Check if the data file for the champion and lane exists.
        """
        if not champion_name or not lane:
            return False
            
        full_name = self.resolve_champion_name(champion_name)
        if not full_name:
            return False
            
        data_filename = f"{full_name.lower()}_{lane.lower()}.json".replace(" ", "_")
        filename = os.path.join(resolve_resource_path("data"), data_filename)
        return os.path.exists(filename)

    def calculate_champion_score(self, champion_slot, target_lane=None):
        score, _ = self.calculate_champion_score_with_details(champion_slot, target_lane)
        return score

    def calculate_champion_score_with_details(self, champion_slot, target_lane=None):
        """점수 계산과 상세 정보를 함께 반환합니다"""
        details = {
            "synergy_entries": [],  # [(champion_name, lane, win_rate, weight, weighted_score)]
            "counter_entries": [],  # [(champion_name, lane, win_rate, counter_score, weight, weighted_score)]
            "excluded_synergy": [], # [(champion_name, lane, games, pick_rate, win_rate)]
            "excluded_counter": [], # [(champion_name, lane, games, pick_rate, win_rate)]
            "synergy_score": 0.0,
            "counter_score": 0.0,
            "synergy_weight_sum": 0.0,
            "counter_weight_sum": 0.0,
            "total_score": 0.0
        }
        
        if not champion_slot.get("canonical_name") or not champion_slot.get("selected_lane"):
            return 0.0, details
        
        if champion_slot.get("exclude_var") and champion_slot["exclude_var"].get():
            return 0.0, details
        
        side_key = champion_slot.get("side")
        opponent_side = "enemies" if side_key == "allies" else "allies"
        champion_lane = target_lane if target_lane else champion_slot.get("selected_lane")
        slot_champion_canonical = champion_slot.get("canonical_name", "")
        
        if not self._check_champion_data_exists(champion_slot.get("canonical_name"), champion_lane):
            return 0.0, details
        
        synergy_sum = 0.0
        synergy_weight_sum = 0.0  # 가중치 합 (정규화용)
        counter_sum = 0.0
        counter_weight_sum = 0.0  # 가중치 합 (정규화용)
        
        min_games = self.parse_int(self.recommend_min_games_entry.get()) if hasattr(self, "recommend_min_games_entry") else BANPICK_MIN_GAMES_DEFAULT
        if min_games < 0:
            min_games = 0
        
        pick_rate_override = (
            self.parse_float(self.recommend_pick_rate_entry.get())
            if hasattr(self, "recommend_pick_rate_entry") else BANPICK_PICK_RATE_OVERRIDE
        )
        if pick_rate_override < 0:
            pick_rate_override = 0.0
        
        # 시너지 점수 계산 (같은 팀)
        for friend in self.banpick_slots.get(side_key, []):
            if friend is champion_slot:
                continue
            if friend.get("exclude_var") and friend["exclude_var"].get():
                continue
                
            source_lane = friend.get("selected_lane")
            friend_name = friend.get("display_name") or friend.get("canonical_name") or "Unknown"
            friend_canonical = friend.get("canonical_name")

            # 1. Look for ME in Friend's Dataset
            entry_a = None
            dataset_a = friend.get("synergy_dataset")
            if dataset_a:
                lane_entries = dataset_a.get(champion_lane, {})
                # Normalize lookup - loop or direct? Loop is safer for resolving names matches
                # But optimizing: Try resolve_champion_name match
                for name, data in lane_entries.items():
                    if self.resolve_champion_name(name) == slot_champion_canonical:
                        entry_a = data
                        break
            
            # 2. Look for Friend in MY Dataset
            entry_b = None
            dataset_b = champion_slot.get("synergy_dataset")
            if dataset_b and friend_canonical:
                lane_entries = dataset_b.get(source_lane, {})
                for name, data in lane_entries.items():
                    if self.resolve_champion_name(name) == friend_canonical:
                        entry_b = data
                        break
            
            # 올려둔 아군의 통계를 먼저 쓰고, 거기에 이 매치업이 없을 때만 내 파일을 쓴다 (추천 표는 그런 매치업을 빼고 계산한다).
            use_source = 'a' if entry_a else ('b' if entry_b else None)
            
            final_entry = None
            if use_source == 'a':
                final_entry = entry_a
            elif use_source == 'b':
                final_entry = entry_b
            
            if not final_entry:
                continue

            # Process Final Entry
            games = self.parse_int(final_entry.get("games"))
            pick_rate = self.parse_float(final_entry.get("pick_rate") or final_entry.get("popularity"))
            win_rate = self.parse_float(final_entry.get("win_rate"))
            
            # Check requirements again (for exclusion list)
            is_valid = (games >= min_games) or (pick_rate >= pick_rate_override)
            
            if not is_valid:
                details["excluded_synergy"].append((friend_name, source_lane, games, pick_rate, win_rate))
                continue

            weight = self.get_lane_weight(champion_lane, source_lane, "synergy")
            if weight <= 0:
                continue
            
            weighted_score = win_rate * weight
            synergy_sum += weighted_score
            synergy_weight_sum += weight
            details["synergy_entries"].append((friend_name, source_lane, win_rate, weight, weighted_score))

        # 카운터 점수 계산 (상대팀)
        for enemy in self.banpick_slots.get(opponent_side, []):
            if enemy.get("exclude_var") and enemy["exclude_var"].get():
                continue
            
            source_lane = enemy.get("selected_lane")
            enemy_name = enemy.get("display_name") or enemy.get("canonical_name") or "Unknown"
            enemy_canonical = enemy.get("canonical_name")

            # 1. Look for ME in Enemy's Dataset (Enemy vs Me)
            entry_a = None
            dataset_a = enemy.get("counter_dataset")
            if dataset_a:
                lane_entries = dataset_a.get(champion_lane, {})
                for name, data in lane_entries.items():
                    if self.resolve_champion_name(name) == slot_champion_canonical:
                        entry_a = data
                        break

            # 2. Look for Enemy in MY Dataset (Me vs Enemy)
            entry_b = None
            dataset_b = champion_slot.get("counter_dataset")
            if dataset_b and enemy_canonical:
                lane_entries = dataset_b.get(source_lane, {})
                for name, data in lane_entries.items():
                    if self.resolve_champion_name(name) == enemy_canonical:
                        entry_b = data
                        break

            # 올려둔 상대의 통계를 먼저 쓰고, 거기에 이 매치업이 없을 때만 내 파일을 쓴다. 내 파일 값은 기준선이 달라 평균 약 5점 높게 나오고, 추천 표는 그런 매치업을 빼고 계산한다.
            use_source = 'a' if entry_a else ('b' if entry_b else None)
            
            final_entry = None
            is_inverted = False # True if using 'a' (Enemy vs Me), False if 'b' (Me vs Enemy)
            
            if use_source == 'a':
                final_entry = entry_a
                is_inverted = True # entry from enemy perspective
            elif use_source == 'b':
                final_entry = entry_b
                is_inverted = False # entry from my perspective
            
            if not final_entry:
                continue
                
            games = self.parse_int(final_entry.get("games"))
            pick_rate = self.parse_float(final_entry.get("pick_rate") or final_entry.get("popularity"))
            win_rate_raw = self.parse_float(final_entry.get("win_rate"))
            
            # Counter logic: If inverted (Enemy vs Me), My Win Rate = 100 - EnemyWinRate
            # If not inverted (Me vs Enemy), My Win Rate = Raw WinRate
            # Wait. "Counter Score" usually wants "How much do I counter them?".
            # If win_rate_raw is "Me vs Enemy" (e.g. 52%), then Counter Value is usually defined as (WinRate - 50)?
            # Or in this app: `100 - win_rate_value` (line 2312 of original) was used when source was Enemy (Enemy vs Me).
            # If Enemy vs Me is 48% -> My Win Rate is 52%. Score is 52.
            # So: if is_inverted (Enemy's data), Score = 100 - win_rate_raw.
            #     if not inverted (My data), Score = win_rate_raw.
            
            if is_inverted:
                my_win_rate = 100.0 - win_rate_raw
            else:
                my_win_rate = win_rate_raw

            is_valid = (games >= min_games) or (pick_rate >= pick_rate_override)
            
            if not is_valid:
                # For display, we might want to show the 'my_win_rate' equivalent
                details["excluded_counter"].append((enemy_name, source_lane, games, pick_rate, my_win_rate))
                continue
            
            weight = self.get_lane_weight(champion_lane, source_lane, "counter")
            if weight <= 0:
                continue
                
            # Counter Score Logic:
            # Often apps measure "Counter" as "Advantage". 
            # If My Win Rate is 55%, advantage is +5%.
            # The original code did `weighted_score = counter_value * weight` where counter_value = 100 - enemy_win_rate.
            # So it's just My Win Rate.
            
            weighted_score = my_win_rate * weight
            counter_sum += weighted_score
            counter_weight_sum += weight
            details["counter_entries"].append((enemy_name, source_lane, win_rate_raw, my_win_rate, weight, weighted_score))
        
        # 가중치 합으로 나눠서 정규화 (라인 간 비교 가능하게)
        synergy_score, counter_score, total_score = combine_scores(
            synergy_sum, synergy_weight_sum, counter_sum, counter_weight_sum)
        
        details["synergy_score"] = synergy_score
        details["counter_score"] = counter_score
        details["synergy_weight_sum"] = synergy_weight_sum
        details["counter_weight_sum"] = counter_weight_sum
        details["total_score"] = total_score
        
        return total_score, details
    
    def _get_score_tooltip_text(self, slot):
        """슬롯의 점수 상세 정보를 툴팁 텍스트로 포맷팅합니다"""
        details = slot.get("score_details")
        if not details:
            return None
        
        display_name = slot.get("display_name", "Unknown")
        selected_lane = slot.get("selected_lane", "?")
        
        lines = []
        lines.append(f"=== {display_name} ({selected_lane}) 점수 상세 ===")
        lines.append("")
        
        # 시너지 정보
        synergy_entries = details.get("synergy_entries", [])
        synergy_weight_sum = details.get("synergy_weight_sum", 0.0)
        if synergy_entries:
            lines.append("[ 시너지 ]")
            for name, lane, win_rate, weight, weighted in synergy_entries:
                lines.append(f"  {name}({lane}): {win_rate:.1f}% × {weight:g} = {weighted:.1f}")
            synergy_sum = sum(w for _, _, _, _, w in synergy_entries)
            lines.append(f"  합계: {synergy_sum:.1f} / 가중치합: {synergy_weight_sum:g}")
            lines.append(f"  → 시너지 점수: {details['synergy_score']:.2f}")
            lines.append("")
        
        # 카운터 정보
        counter_entries = details.get("counter_entries", [])
        counter_weight_sum = details.get("counter_weight_sum", 0.0)
        if counter_entries:
            lines.append("[ 카운터 ]")
            for name, lane, win_rate, counter_val, weight, weighted in counter_entries:
                lines.append(f"  {name}({lane}): 100-{win_rate:.1f}={counter_val:.1f} × {weight:g} = {weighted:.1f}")
            counter_sum = sum(w for _, _, _, _, _, w in counter_entries)
            lines.append(f"  합계: {counter_sum:.1f} / 가중치합: {counter_weight_sum:g}")
            lines.append(f"  → 카운터 점수: {details['counter_score']:.2f}")
            lines.append("")
            
        # 제외된 정보 표시
        excluded_synergy = details.get("excluded_synergy", [])
        excluded_counter = details.get("excluded_counter", [])
        
        if excluded_synergy or excluded_counter:
            lines.append("[ 제외됨(데이터 부족) ]")
            if excluded_synergy:
                lines.append("  <시너지 제외>")
                for name, lane, games, pick_rate, win_rate in excluded_synergy:
                    lines.append(f"    - {name}({lane}): {games}판 / 픽률 {pick_rate:.1f}% (승률 {win_rate:.1f}%)")
            
            if excluded_counter:
                lines.append("  <카운터 제외>")
                for name, lane, games, pick_rate, win_rate in excluded_counter:
                    lines.append(f"    - {name}({lane}): {games}판 / 픽률 {pick_rate:.1f}% (상대승률 {win_rate:.1f}%)")
            lines.append("")
        
        if not synergy_entries and not counter_entries and not excluded_synergy and not excluded_counter:
            lines.append("(데이터 없음)")
            lines.append("")
        
        if details["synergy_score"] and details["counter_score"]:
            lines.append(f"총점: 2 × (시너지 합계 + 카운터 합계) / (가중치합의 합) = {details['total_score']:.2f}")
        else:
            lines.append(f"총점: {details['total_score']:.2f}")
        
        return "\n".join(lines)

    def _ally_ap_names(self, lane=None):
        """그 라인(기본은 나의 라인)을 뺀 아군 AP 딜러 이름들. 그 라인의 슬롯은 AP 를 고를지 정하는 자리라 세지 않는다."""
        if lane is None:
            lane = self.my_lane_var.get()
        return [slot.get("display_name") or slot["canonical_name"] for slot in self.banpick_slots.get("allies", [])
                if slot.get("canonical_name") and slot["canonical_name"].lower() in self.ap_champions
                and not (lane and (slot["lane"].get() or "").lower() == lane)]

    def _on_option_changed(self, key, variable):
        """추천 옵션 체크박스: 설정 파일에 저장하고 추천을 다시 계산한다."""
        self.ui_settings[key] = variable.get()
        self._save_ui_settings()
        self.update_banpick_recommendations()

    def update_team_total_scores(self):
        """우리팀과 상대팀의 총 조합 점수를 업데이트합니다"""
        if not hasattr(self, "team_total_labels"):
            return

        # 팀별 유효 슬롯(점수 > 0) 기준으로 "모든 슬롯이 채워졌는지" 판단
        def _team_stats(side_key: str):
            slots = self.banpick_slots.get(side_key, [])
            total = 0.0
            valid_scores: list[float] = []
            for slot in slots:
                if slot.get("canonical_name") and slot.get("selected_lane"):
                    score = self.calculate_champion_score(slot)
                    if score > 0:
                        total += score
                        valid_scores.append(score)
            # 5개 슬롯 모두 유효 점수(>0)를 가진 경우에만 완성 상태로 간주
            is_complete = len(slots) == 5 and len(valid_scores) == 5
            avg = total / len(valid_scores) if is_complete and valid_scores else 0.0
            return total, avg, is_complete

        _allies_total, allies_avg, allies_complete = _team_stats("allies")
        _enemies_total, enemies_avg, enemies_complete = _team_stats("enemies")

        # 예상 승률 계산: 두 팀 모두 완성되었을 때만 계산
        # 50% + (우리팀 점수 - 상대팀 점수) / 2, 범위 제한: 5% ~ 95%
        if allies_complete and enemies_complete and allies_avg > 0 and enemies_avg > 0:
            allies_win_rate = 50 + (allies_avg - enemies_avg) / 2
            allies_win_rate = max(5, min(95, allies_win_rate))  # 5~95% 범위 제한
            enemies_win_rate = 100 - allies_win_rate
        else:
            allies_win_rate = None
            enemies_win_rate = None
        
        allies_label = self.team_total_labels.get("allies")
        enemies_label = self.team_total_labels.get("enemies")

        ap_names = self._ally_ap_names()
        if len(ap_names) >= AP_WARNING_COUNT:
            self.ap_warning_names = ap_names  # 이름은 툴팁으로 (제목 줄이 넓어지지 않게)
            self.ap_warning_label.config(text=f"⚠ AP 딜러 {len(ap_names)}명",
                                         fg=self.current_theme.get("score_low", "#C62828"))
            self.ap_warning_label.pack(side="left", padx=(8, 0))
        else:
            self.ap_warning_label.pack_forget()
        
        if allies_label:
            if allies_complete and allies_avg > 0:
                emoji, color = self._score_style(allies_avg)
                if allies_win_rate is not None:
                    allies_label.config(text=f"{emoji} 조합 점수: {allies_avg:.2f} (승률 {allies_win_rate:.1f}%)", fg=color)
                else:
                    allies_label.config(text=f"{emoji} 조합 점수: {allies_avg:.2f}", fg=color)
            else:
                default_color = self.current_theme.get("score_default", "blue")
                # 모든 슬롯이 채워지지 않았다면 점수 대신 기본 표기만 노출
                allies_label.config(text="조합 점수: -", fg=default_color)
        if enemies_label:
            if enemies_complete and enemies_avg > 0:
                emoji, color = self._score_style(enemies_avg)
                if enemies_win_rate is not None:
                    enemies_label.config(text=f"{emoji} 조합 점수: {enemies_avg:.2f} (승률 {enemies_win_rate:.1f}%)", fg=color)
                else:
                    enemies_label.config(text=f"{emoji} 조합 점수: {enemies_avg:.2f}", fg=color)
            else:
                default_color = self.current_theme.get("score_default", "blue")
                enemies_label.config(text="조합 점수: -", fg=default_color)

    def _recommend_lanes(self):
        """(추천 표가 보여 줄 라인 1~2개, 차례 상태 "now"/"next"/None). 따라갈 차례가 없으면 나의 라인 하나다."""
        turn = self.pick_turn if self.follow_pick_var.get() else None
        if turn:
            return turn["lanes"], turn["state"]
        my_lane = self.my_lane_var.get()
        return ([my_lane] if my_lane in LANES else []), None

    def _ally_slot(self, lane):
        """우리팀에서 그 라인으로 보이는 슬롯 (없으면 None)"""
        for slot in self.banpick_slots.get("allies", []):
            slot_lane = slot.get("lane")
            if slot_lane and slot_lane.get().lower() == lane:
                return slot
        return None

    def _show_pick_turn(self, lanes, state):
        """따라가는 차례를 '나의 라인' 줄의 글자와 우리팀 슬롯의 테두리·제목으로 보여 준다. state 가 None 이면 모두 되돌린다.

        슬롯에는 줄이나 위젯을 더하지 않는다: 팀 열의 폭과 슬롯 높이가 그대로여야 가운데(LoL 클라이언트 자리)를 가리지 않는다."""
        theme = self.current_theme
        color = theme["turn_now"] if state == "now" else theme["turn_next"]
        names = " · ".join(LANE_DISPLAY_NAMES[lane] for lane in lanes)
        self.turn_status_label.config(text=f"{TURN_LABELS[state]}: {names}" if state else "", fg=color)
        for side, slots in self.banpick_slots.items():
            for slot in slots:
                marked = bool(state) and side == "allies" and slot["lane"].get().lower() in lanes
                # 차례인 슬롯은 테두리를 2px 색 선으로 굵히고 안쪽 여백을 1px 줄인다 (바깥 크기는 그대로)
                slot["frame"].config(highlightbackground=color if marked else theme["border_color"],
                                     highlightthickness=2 if marked else 1, padx=5 if marked else 6, pady=5 if marked else 6)
                slot["title_label"].config(text=TURN_SLOT_MARKS[state] if marked else f"슬롯 {slot['index'] + 1}",
                                           fg=color if marked else theme["fg_color"])

    def update_banpick_recommendations(self):
        if not getattr(self, "duo_panel", None):
            return
        lanes, state = self._recommend_lanes()
        self._show_pick_turn(lanes, state)
        # 조합 표는 추천 라인에 바텀이나 서포터가 있고 우리팀의 두 슬롯이 모두 비어 있는 동안만 쓴다.
        # 한 명이라도 챔피언을 올리면 그 챔피언과의 시너지가 들어가는 한 라인 표로 돌아간다
        duo = (self.bottom_duo_var.get() and any(lane in DUO_PARTNER for lane in lanes)
               and all(slot is not None and not slot.get("canonical_name") for slot in map(self._ally_slot, DUO_PARTNER)))
        units = list(dict.fromkeys("duo" if duo and lane in DUO_PARTNER else lane for lane in lanes))
        half = len(units) == 2
        turn_label = f" · {TURN_LABELS[state]}" if state else ""
        free_panels = iter(self.lane_panels)
        shown = []  # [(칸, 제목, 줄들)]: 픽 순서대로 왼쪽부터
        for unit in units:
            if unit == "duo":
                shown.append((self.duo_panel, "바텀 듀오 조합" + turn_label, self._duo_rows()))
            else:
                rows, note = self._lane_rows(unit, 1 if half else 2)
                panel = next(free_panels)
                panel["lane"] = unit  # '선택 챔피언 제외'가 이 칸의 라인 제외 목록에 넣는다
                shown.append((panel, (LANE_DISPLAY_NAMES[unit] + turn_label if state else "추천 챔피언") + note, rows))
        if not shown:
            self.lane_panels[0]["lane"] = None
            shown.append((self.lane_panels[0], "추천 챔피언", []))

        layout = [(id(panel), half) for panel, _, _ in shown]
        if layout != self._panel_layout:
            self._panel_layout = layout
            for panel in (*self.lane_panels, self.duo_panel):
                panel["frame"].grid_forget()
            for column, (panel, _, _) in enumerate(shown):
                for name, widths in panel["columns"].items():
                    panel["tree"].column(name, width=widths[half])
                panel["tree"].configure(displaycolumns=[name for name in panel["columns"]
                                                        if not (half and name in DUO_DETAIL_COLUMNS)])
                panel["frame"].grid(row=0, column=column, columnspan=1 if half else 2, sticky="nsew")
        # 보이지 않는 칸도 비운다: 남은 선택이 '선택 챔피언 제외'에 걸리면 안 된다
        for panel in (*self.lane_panels, self.duo_panel):
            for item in panel["tree"].get_children():
                panel["tree"].delete(item)
        for panel, title, rows in shown:
            self.panel_title(panel, title)
            for values in rows:
                panel["tree"].insert("", "end", values=values)

        # 총 조합 점수 업데이트
        self.update_team_total_scores()
        # 모든 슬롯의 점수 표시 업데이트
        self._update_all_slot_scores()

    def _sample_thresholds(self):
        """(최소 게임 수, 최소 픽률): 통계 한 칸은 둘 중 하나를 넘어야 쓴다. 추천 표 필터 줄에 적은 값이다."""
        return (max(self.parse_int(self.recommend_min_games_entry.get()), 0),
                max(self.parse_float(self.recommend_pick_rate_entry.get()), 0.0))

    def _is_candidate(self, champ_name, lane, selected_lowers, exclude_ap):
        """그 라인의 추천 칸에 올릴 수 있는 챔피언인지."""
        # 목록 이름과 슬롯 이름이 다른 챔피언(Renata Glasc/renata, Nunu & Willump/nunu)도 걸러지게 정식 이름으로도 비교한다
        canonical_name = self.resolve_champion_name(champ_name)
        if champ_name.lower() in selected_lowers or (canonical_name and canonical_name.lower() in selected_lowers):
            return False
        # 밴된 챔피언은 추천 목록에서 제외
        if self.is_champion_banned(champ_name):
            return False
        if self.my_champions_only_var.get() and lane == self.my_lane_var.get() and self.my_champions[lane]:
            # 내 챔피언만 추천: 내 챔피언 탭에서 이 라인에 넣어 둔 챔피언만 남긴다 (직접 넣었으니 제외 목록보다 우선).
            # 내가 뛰는 라인의 칸에만 건다: 따라가기로 보는 다른 라인은 친구가 고르는 자리다.
            # 그 라인에 넣어 둔 챔피언이 없으면 걸지 않는다 (기본으로 켜져 있어 처음엔 추천 표가 비어 버린다)
            if (canonical_name or champ_name).lower() not in self.my_champions[lane]:
                return False
        elif self.is_champion_ignored(champ_name, lane):
            return False
        if exclude_ap and (canonical_name or champ_name).lower() in self.ap_champions:
            return False
        # 데이터 파일 존재 여부 확인 (추천 목록에서도 제외)
        return self._check_champion_data_exists(champ_name, lane)

    def _pre_pick_rows(self, lane):
        """그 라인의 선픽 카드 순위 (선픽 카드 탭과 같은 점수): 보드가 비어 추천 점수를 낼 통계가 없을 때 추천 표에 대신 보여 준다."""
        name = self.format_display_name
        ranked = sorted(((win, champion, opponent, ban) for champion, (win, opponent, ban) in self.pre_pick_worst.get(lane, {}).items()
                         if self._is_candidate(champion, lane, set(), False)), key=lambda row: row[0], reverse=True)
        return [(name(champion), RECOMMEND_PRE_PICK_TAG if win >= PRE_PICK_MIN_WIN_RATE else "-", f"{win:.2f}", "-",
                 f"밴 {name(ban)} → {name(opponent)}") for win, champion, opponent, ban in ranked[:RECOMMEND_ROW_LIMIT]]

    def _duo_rows(self):
        """바텀 듀오 조합 표의 줄들. 원딜과 서포터 각각의 추천 점수(아군 시너지 + 상대 카운터)에 둘의 듀오 승률을
        시너지 한 항으로 더하고, 두 점수의 평균(조합 점수)이 높은 순으로 올린다."""
        min_games, pick_rate_override = self._sample_thresholds()
        sides = {}  # 라인: ({정식 이름: 점수 재료}, 이미 뽑힌 이름들, AP 를 뺄지, 듀오 승률에 줄 가중치)
        for lane, partner_lane in DUO_PARTNER.items():
            scores, selected_lowers, _, _ = self._score_lane(lane, self._ally_slot(lane), 1)
            by_name = {}
            for champ_name, components in scores.items():
                by_name.setdefault((self.resolve_champion_name(champ_name) or champ_name).lower(), components)
            # AP 제외는 원딜 쪽에만 건다 (팀의 주 피해 유형을 정하는 자리)
            exclude_ap = lane == "bottom" and self.exclude_ap_var.get() and len(self._ally_ap_names(lane)) >= AP_WARNING_COUNT
            sides[lane] = (by_name, selected_lowers, exclude_ap, self.get_lane_weight(lane, partner_lane, "synergy"))
        allowed = {}

        def side_score(lane, champion, duo_win):
            """(점수, 근거 글자). 후보가 아니면 None"""
            by_name, selected_lowers, exclude_ap, weight = sides[lane]
            if (lane, champion) not in allowed:
                allowed[lane, champion] = self._is_candidate(champion, lane, selected_lowers, exclude_ap)
            if not allowed[lane, champion]:
                return None
            components = by_name.get(champion, {})
            total = combine_scores(components.get("synergy_sum", 0.0) + duo_win * weight,
                                   components.get("synergy_weight_sum", 0.0) + weight,
                                   components.get("counter_sum", 0.0), components.get("counter_weight_sum", 0.0))[2]
            reasons = [", ".join(components.get("synergy_sources", [])),
                       "상대 " + ", ".join(components["counter_sources"]) if components.get("counter_sources") else ""]
            return total, " · ".join(filter(None, reasons)) or "-"

        pairs = []
        for (adc, support), (duo_win, adc_sample, support_sample) in self.duo_pairs.items():
            if adc == support or not all(games >= min_games or pick_rate >= pick_rate_override
                                         for games, pick_rate in (adc_sample, support_sample)):
                continue
            adc_score = side_score("bottom", adc, duo_win)
            support_score = adc_score and side_score("support", support, duo_win)
            if not support_score or not adc_score[0] or not support_score[0]:
                continue
            games = min(adc_sample[0], support_sample[0])
            tags = [DUO_OP_TAG] if duo_win >= HIGHLIGHT_WIN_RATE and games >= HIGHLIGHT_MIN_GAMES else []
            if games < DUO_LOW_SAMPLE_GAMES:
                tags.append(DUO_LOW_SAMPLE_TAG)
            pairs.append(((adc_score[0] + support_score[0]) / 2, adc, support, ", ".join(tags) or "-",
                          f"{duo_win:.1f}% ({games:,.0f}판)", adc_score, support_score))
        pairs.sort(key=lambda pair: pair[0], reverse=True)

        rows, appearances = [], Counter()
        for total, adc, support, tag_label, duo_label, adc_score, support_score in pairs:
            if max(appearances[adc], appearances[support]) >= DUO_MAX_ROWS_PER_CHAMPION:
                continue
            appearances.update((adc, support))
            rows.append((self.format_display_name(adc), self.format_display_name(support), tag_label, f"{total:.2f}", duo_label,
                         f"{adc_score[0]:.2f}", adc_score[1], f"{support_score[0]:.2f}", support_score[1]))
            if len(rows) == RECOMMEND_ROW_LIMIT:
                break
        return rows

    def _score_lane(self, target_lane, target_slot, decimals=2):
        """보드에 올라온 챔피언들의 통계로 그 라인 후보들의 점수 재료를 모은다.

        ({후보: 시너지·카운터 합과 근거}, 다른 슬롯에 이미 있는 이름들, 같은 라인 상대의 카운터 목록, {짝 라인: 그 아군의 시너지 목록})
        decimals: 근거에 적는 승률의 소수 자리 (칸이 좁으면 1)"""
        # 추천을 받는 자리는 늘 우리팀이다
        side_key = "allies"

        scores = {}
        min_games, pick_rate_override = self._sample_thresholds()

        def ensure_score_entry(champion):
            entry = scores.get(champion)
            if entry is None:
                entry = {
                    "synergy_sum": 0.0,
                    "synergy_weight_sum": 0.0,  # 가중치 합 (정규화용)
                    "counter_sum": 0.0,
                    "counter_weight_sum": 0.0,  # 가중치 합 (정규화용)
                    "synergy_sources": [],
                    "counter_sources": [],
                    "has_low_sample": False,
                    "has_low_pick_gap": False, # deprecated but kept for compatibility
                    "tags": [],
                    "all_high_sample": True,
                    "all_counter_under_50": True,
                    "has_op_synergy": False,
                    "synergy_slots_with_data": set(),  # 데이터가 있는 아군 슬롯 인덱스
                    "counter_slots_with_data": set()   # 데이터가 있는 적군 슬롯 인덱스
                }
                scores[champion] = entry
            return entry

        def append_tag(components, label):
            if label and label not in components["tags"]:
                components["tags"].append(label)

        def should_use_entry(details):
            games = self.parse_int(details.get("games"))
            pick_rate_value = 0.0
            if "pick_rate" in details:
                pick_rate_value = self.parse_float(details.get("pick_rate"))
            elif "popularity" in details:
                pick_rate_value = self.parse_float(details.get("popularity"))
            meets_games_requirement = games >= min_games
            meets_pick_rate_override = pick_rate_value >= pick_rate_override
            include_entry = meets_games_requirement or meets_pick_rate_override
            low_sample = not meets_games_requirement
            # penalized_pick = (not include_entry) and (not meets_pick_rate_override) # No longer used to exclude
            high_sample = games >= BANPICK_HIGH_SAMPLE_THRESHOLD
            return include_entry, low_sample, high_sample, games, pick_rate_value

        selected_lowers = set()
        for slot_list in self.banpick_slots.values():
            for s in slot_list:
                # 내 라인(target_slot)에 있는 챔피언은 제외 목록에 넣지 않음
                if s is target_slot:
                    continue

                name = s.get("display_name")
                canon = s.get("canonical_name")
                if name:
                    selected_lowers.add(name.lower())
                if canon:
                    selected_lowers.add(canon.lower())

        def is_shown_in(slot, lane):
            """보드에 그 라인으로 보이고, 불러온 데이터도 그 라인 것인 슬롯인지 (라인만 바꾸고 다시 검색하지 않은 슬롯은 아니다)."""
            lane_box = slot.get("lane")
            return slot.get("selected_lane") == lane and bool(lane_box) and lane_box.get().lower() == lane

        # Synergy contributions from same side
        partner_lanes = SYNERGY_RANK_PARTNER_LANES.get(target_lane, [])
        synergy_rank_entries = {}  # 짝 라인 -> 그 아군의 시너지 목록
        for friend_idx, friend in enumerate(self.banpick_slots.get(side_key, [])):
            if friend.get("exclude_var") and friend["exclude_var"].get():
                continue
            dataset = friend.get("synergy_dataset")
            if not dataset:
                continue
            source_lane = friend.get("selected_lane")
            lane_entries = dataset.get(target_lane, {})
            if friend is not target_slot and source_lane in partner_lanes and is_shown_in(friend, source_lane):
                # 내 라인과 짝인 아군과 잘 맞는 순위를 태그로 보여준다
                synergy_rank_entries[source_lane] = lane_entries
            
            for champ_name, details in lane_entries.items():
                # 올려둔 챔피언(아군/상대)의 통계를 쓴다. 후보 쪽 파일은 기준선이 달라(카운터는 평균 약 5점) 섞으면 순서가 뒤집힌다.
                final_entry = details
                
                include_entry, low_sample, high_sample, games, pick_rate_val = should_use_entry(final_entry)
                source_name = friend.get("display_name") or friend.get("canonical_name") or "Unknown"
                
                if not include_entry:
                    components = ensure_score_entry(champ_name)
                    label = f"{source_name}(제외: {games}판, {pick_rate_val:.1f}%)"
                    components["synergy_sources"].append(label)
                    continue

                value = self.parse_float(final_entry.get("win_rate"))
                weight = self.get_lane_weight(target_lane, source_lane, "synergy")
                if weight <= 0:
                    continue
                components = ensure_score_entry(champ_name)
                components["synergy_sum"] += value * weight
                components["synergy_weight_sum"] += weight
                components["synergy_slots_with_data"].add(friend_idx)
                if low_sample:
                    components["has_low_sample"] = True
                    append_tag(components, RECOMMEND_LOW_SAMPLE_TAG)
                if not high_sample:
                    components["all_high_sample"] = False
                if value >= SYNERGY_OP_THRESHOLD:
                    components["has_op_synergy"] = True
                
                label = f"{source_name}({value:.{decimals}f})"
                if low_sample:
                    label = f"{WARNING_ICON} {label}"
                components["synergy_sources"].append(label)

        # Counter contributions from opposing side
        opponent_side = "enemies" if side_key == "allies" else "allies"
        counter_rank_entries = {}
        for enemy_idx, enemy in enumerate(self.banpick_slots.get(opponent_side, [])):
            if enemy.get("exclude_var") and enemy["exclude_var"].get():
                continue
            dataset = enemy.get("counter_dataset")
            if not dataset:
                continue
            source_lane = enemy.get("selected_lane")
            lane_entries = dataset.get(target_lane, {})
            if is_shown_in(enemy, target_lane):
                # 같은 라인 상대를 잘 잡는 순위를 태그로 보여준다
                counter_rank_entries = lane_entries
            
            for champ_name, details in lane_entries.items():
                # 올려둔 챔피언(아군/상대)의 통계를 쓴다. 후보 쪽 파일은 기준선이 달라(카운터는 평균 약 5점) 섞으면 순서가 뒤집힌다.
                final_entry = details
                
                include_entry, low_sample, high_sample, games, pick_rate_val = should_use_entry(final_entry)
                source_name = enemy.get("display_name") or enemy.get("canonical_name") or "Unknown"
                
                if not include_entry:
                    components = ensure_score_entry(champ_name)
                    label = f"{source_name}(제외: {games}판, {pick_rate_val:.1f}%)"
                    components["counter_sources"].append(label)
                    continue

                # Calculate Score
                win_rate_value = self.parse_float(final_entry.get("win_rate"))
                
                value = 100.0 - win_rate_value  # 상대 파일의 승률은 상대 쪽 승률이다
                
                weight = self.get_lane_weight(target_lane, source_lane, "counter")
                if weight <= 0:
                    continue
                components = ensure_score_entry(champ_name)
                components["counter_sum"] += value * weight
                components["counter_weight_sum"] += weight
                components["counter_slots_with_data"].add(enemy_idx)
                if low_sample:
                    components["has_low_sample"] = True
                    append_tag(components, RECOMMEND_LOW_SAMPLE_TAG)
                if not high_sample:
                    components["all_high_sample"] = False
                # 상대 승률이 50% 이상인 상대가 하나라도 있으면 올카운터가 아니다
                if win_rate_value >= 50.0:
                    components["all_counter_under_50"] = False
                
                display_val = value # This is My Score
                label = f"{source_name}({display_val:.{decimals}f})"
                if low_sample:
                    label = f"{WARNING_ICON} {label}"
                components["counter_sources"].append(label)

        return scores, selected_lowers, counter_rank_entries, synergy_rank_entries

    def _lane_rows(self, target_lane, decimals=2):
        """(그 라인 추천 표의 줄들, 칸 제목에 덧붙일 말)"""
        target_slot = self._ally_slot(target_lane)
        if not target_slot:
            return [], ""
        if not any(slot.get("canonical_name") for slots in self.banpick_slots.values() for slot in slots if slot is not target_slot):
            # 보드가 비어 있으면(밴 단계, 첫 픽) 점수를 낼 통계가 없다: 표를 비워 두지 않고 선픽 카드 순위를 보여 준다
            return self._pre_pick_rows(target_lane), " · 보드가 비어 선픽 카드 순위 (점수: 밴 하나 뒤 최저 승률 · 카운터 칸: 밴할 상대 → 그다음 상대)"
        scores, selected_lowers, counter_rank_entries, synergy_rank_entries = self._score_lane(target_lane, target_slot, decimals)
        partner_lanes = SYNERGY_RANK_PARTNER_LANES.get(target_lane, [])

        recommendations = []
        # 그 칸의 라인을 뺀 아군의 AP 딜러를 센다 (그 자리가 AP 를 고를지 정하는 중이므로)
        exclude_ap = self.exclude_ap_var.get() and len(self._ally_ap_names(target_lane)) >= AP_WARNING_COUNT

        for champ_name, components in scores.items():
            if not self._is_candidate(champ_name, target_lane, selected_lowers, exclude_ap):
                continue

            # 가중치 합으로 나눠서 정규화 (라인 간 비교 가능하게)
            synergy_score, counter_score, total = combine_scores(
                components["synergy_sum"], components["synergy_weight_sum"],
                components["counter_sum"], components["counter_weight_sum"])
            if total == 0:
                continue
            if components["counter_weight_sum"] > 0 and components["all_counter_under_50"]:
                components["tags"].append(RECOMMEND_FULL_COUNTER_TAG)
            if components["all_high_sample"] and (components["synergy_weight_sum"] > 0 or components["counter_weight_sum"] > 0):
                components["tags"].append(RECOMMEND_HIGH_SAMPLE_TAG)
            if components["has_op_synergy"]:
                components["tags"].append(RECOMMEND_OP_SYNERGY_TAG)
            if self._qualifies_for_pre_pick_tag(champ_name, target_lane):
                components["tags"].append(RECOMMEND_PRE_PICK_TAG)
            recommendations.append((
                champ_name,
                total,
                synergy_score,
                counter_score,
                components["synergy_sources"],
                components["counter_sources"],
                components["has_low_sample"],
                list(components["tags"])
            ))

        recommendations.sort(key=lambda item: item[1], reverse=True)
        shown = recommendations[:RECOMMEND_ROW_LIMIT]
        rows = []
        # 순위 태그: 표에 보이는 챔피언끼리만 순위를 매겨 태그 맨 앞에 둔다 (카운터, 시너지 순)
        candidates = {item[0] for item in shown}
        counter_ranks = self.rank_counters(counter_rank_entries, candidates)
        synergy_ranks = [
            (
                # 짝이 둘인 라인(정글)은 어느 라인과의 순위인지 앞에 붙인다
                RECOMMEND_SYNERGY_RANK_TAG if len(partner_lanes) == 1
                else f"{LANE_DISPLAY_NAMES[lane]} {RECOMMEND_SYNERGY_RANK_TAG}",
                self.rank_synergies(synergy_rank_entries[lane], candidates),
            )
            for lane in partner_lanes if lane in synergy_rank_entries
        ]
        for champ_name, total, synergy_score, counter_score, synergy_sources, counter_sources, has_low_sample, tags in shown:
            rank_tags = [RECOMMEND_COUNTER_RANK_TAG.format(counter_ranks[champ_name])] if champ_name in counter_ranks else []
            rank_tags += [label.format(ranks[champ_name]) for label, ranks in synergy_ranks if champ_name in ranks]
            tags[:0] = rank_tags
            display_name = f"{WARNING_ICON} {champ_name}" if has_low_sample else champ_name
            synergy_label = " / ".join(synergy_sources) if synergy_sources else "-"
            counter_label = " / ".join(counter_sources) if counter_sources else "-"
            tag_label = ", ".join(tags) if tags else "-"
            rows.append((display_name, tag_label, f"{total:.2f}", synergy_label, counter_label))
        return rows, ""

    def _resolve_canonical_for_dataset(self, champion_name: str | None) -> str | None:
        if not champion_name:
            return None
        stripped = str(champion_name).strip()
        if not stripped:
            return None
        lowered = stripped.lower()
        canonical = self.canonical_lookup.get(lowered)
        if canonical:
            return canonical
        resolved = self.resolve_champion_name(stripped)
        if resolved:
            return resolved
        return stripped

    def _refresh_blind_pick_views(self):
        if hasattr(self, "stats_tab"):
            self.stats_tab.refresh_styles()

    def _qualifies_for_pre_pick_tag(self, champion_name: str, lane: str) -> bool:
        canonical = self._resolve_canonical_for_dataset(champion_name)
        worst = self.pre_pick_worst.get(lane, {}).get((canonical or "").lower())
        return worst is not None and worst[0] >= PRE_PICK_MIN_WIN_RATE

    def get_lane_weight(self, target_lane, source_lane, weight_type="counter"):
        """
        라인 가중치를 반환합니다.
        weight_type: "synergy" 또는 "counter"
        저장된 값이 있으면 그것을 사용하고, 없으면 코드의 기본값을 사용합니다.
        """
        if not target_lane or not source_lane:
            from weight_settings_tab import LANE_WEIGHT_DEFAULT
            return LANE_WEIGHT_DEFAULT
        
        # 저장된 가중치 확인 (사용자가 수정한 값)
        weight_settings_ui = self.ui_settings.get("lane_weights", {})
        lane_settings = weight_settings_ui.get(target_lane, {})
        type_settings = lane_settings.get(weight_type, {})
        
        saved_weight = type_settings.get(source_lane)
        if saved_weight is not None:
            return float(saved_weight)
        
        # 기본값 사용
        from weight_settings_tab import LANE_WEIGHT_DEFAULT
        weight_settings = load_weight_settings()
        weight_type_settings = weight_settings.get(weight_type, {})
        lane_weight_map = weight_type_settings.get("lane_weight_map", {})
        mapping = lane_weight_map.get(target_lane, {})
        return mapping.get(source_lane, LANE_WEIGHT_DEFAULT)
    

    def _parse_threshold_value(self, entry_widget, default_value):
        if not entry_widget:
            return default_value
        value = entry_widget.get().strip()
        if not value:
            return default_value
        try:
            parsed = int(value)
        except ValueError:
            return default_value
        return parsed if parsed >= 0 else default_value

    def _find_best_lane_by_counters(self, full_name):
        best_lane = None
        max_games = -1

        for lane in LANES:
            data_filename = f"{full_name}_{lane}.json".replace(" ", "_")
            filename = os.path.join(resolve_resource_path("data"), data_filename)
            if not os.path.exists(filename):
                continue
            
            try:
                with open(filename, "r", encoding="utf-8") as file:
                    raw_data = json.load(file)
            except (OSError, json.JSONDecodeError):
                continue

            counters_data = raw_data.get("counters")
            if not isinstance(counters_data, dict):
                continue

            total_games = 0
            for sub_lane_data in counters_data.values():
                if not isinstance(sub_lane_data, dict):
                    continue
                for entry in sub_lane_data.values():
                    if isinstance(entry, dict):
                        total_games += self.parse_int(entry.get("games"))
            
            if total_games > max_games:
                max_games = total_games
                best_lane = lane
        
        return best_lane

    def _load_lane_dataset(
        self,
        full_name,
        preferred_lane,
        data_label,
        data_key,
        sanitize_entry,
        suppress_errors=False,
        apply_ignore_filter=False  # 기본값 False: 점수 계산에는 ignore list 적용 안 함
    ):
        if preferred_lane in LANES:
            lanes_to_try = [preferred_lane]
        else:
            lanes_to_try = [preferred_lane] + [lane for lane in LANES if lane != preferred_lane]
        best_candidate = None

        for lane_candidate in lanes_to_try:
            data_filename = f"{full_name}_{lane_candidate}.json".replace(" ", "_")
            
            # Check cache first
            raw_data = self.champion_data_cache.get(data_filename)
            
            if raw_data is None:
                filename = os.path.join(resolve_resource_path("data"), data_filename)
                try:
                    with open(filename, "r", encoding="utf-8") as file:
                        raw_data = json.load(file)
                except FileNotFoundError:
                    continue
                except ValueError as e:  # JSON 문법 오류와 UTF-8 이 아닌 파일 둘 다
                    if not suppress_errors:
                        messagebox.showerror(
                            "Error",
                            f"{data_label} 데이터 파일 '{data_filename}'을 읽을 수 없습니다.\n에러: {e}"
                        )
                    return None, None, False
                except OSError as e:
                    if not suppress_errors:
                        messagebox.showerror(
                            "Error",
                            f"{data_label} 데이터 파일 '{data_filename}'을 여는 중 오류가 발생했습니다.\n경로: {filename}\n에러: {e}"
                        )
                    return None, None, False

            if not isinstance(raw_data, dict):
                continue
            payload = raw_data.get(data_key)
            if payload is None and data_key == "counters":
                payload = raw_data
            if not isinstance(payload, dict):
                continue

            sanitized_dataset = {ln: {} for ln in LANES}
            for lane_name in LANES:
                lane_payload = payload.get(lane_name, {})
                if not isinstance(lane_payload, dict):
                    continue
                for name, entry in lane_payload.items():
                    if not isinstance(entry, dict):
                        continue
                    sanitized = sanitize_entry(entry)
                    win_rate = self.parse_float(sanitized["win_rate"])
                    if win_rate:  # 수집한 승률에 얹힌 부풀림(마스터 이상 필터 때문에 약 2.5%p)을 뺀다
                        win_rate -= self.inflation.get((data_key, lane_candidate, lane_name), 0.0)
                        sanitized["win_rate"] = f"{win_rate:.2f}"
                        if "win_rate_diff" in sanitized:
                            sanitized["win_rate_diff"] = f"{win_rate - 50:.2f}"
                    sanitized_dataset[lane_name][name] = sanitized

            if apply_ignore_filter:
                self._apply_ignore_filter(sanitized_dataset)
            has_entries = any(sanitized_dataset[lane] for lane in LANES)
            if not has_entries:
                continue

            if lane_candidate == preferred_lane:
                return sanitized_dataset, lane_candidate, False

            total_games = sum(
                self.parse_int(details.get("games"))
                for lane_data in sanitized_dataset.values()
                for details in lane_data.values()
            )
            if best_candidate is None or total_games > best_candidate["games"]:
                best_candidate = {
                    "dataset": sanitized_dataset,
                    "lane": lane_candidate,
                    "games": total_games
                }

        if best_candidate:
            return best_candidate["dataset"], best_candidate["lane"], best_candidate["lane"] != preferred_lane

        return None, None, False

    def reset_main_tab(self):
        # Delegate to CounterSynergyTab if needed, but it was already removed from here.
        if self.counter_synergy_tab:
            self.counter_synergy_tab.reset_main_tab()

    def reset_dashboard_tab(self):
        self.reset_banpick_slots()
        self.recommend_min_games_entry.delete(0, tk.END)
        self.recommend_min_games_entry.insert(0, str(BANPICK_MIN_GAMES_DEFAULT))
        # 밴 정보 및 표시 초기화
        self.banned_champions = set()
        self._update_ban_labels([], [])
        self._refresh_blind_pick_views()
        self.update_banpick_recommendations()

    def reset_banpick_slots(self):
        if not hasattr(self, "banpick_slots"):
            return
        for _side_key, slots in self.banpick_slots.items():
            for slot in slots:
                self.clear_banpick_slot(slot, reset_lane=True, suppress_update=True)
        # my_lane_var should NOT be reset - it persists across dashboard resets
        self.update_banpick_recommendations()

    def format_display_name(self, slug: str) -> str:
        key = slug.lower().replace("_", "")
        display = self.display_lookup.get(key)
        if display:
            return display
        return slug.replace("_", " ").title()

    def resolve_champion_name(self, query: str):
        allow_initials = not contains_hangul_syllable(query or "")
        variants = alias_variants(query, include_initials=allow_initials)
        variants.add(query.lower().strip())

        for variant in variants:
            if variant in self.alias_lookup:
                return self.alias_lookup[variant]

        lowered_query = query.lower().strip()
        for normalized, canonical in self.canonical_lookup.items():
            if lowered_query and lowered_query in normalized:
                return canonical
        return None
    
    def sanitize_counter_entry(self, entry):
        sanitized = entry.copy()
        sanitized["games"] = f"{self.parse_int(entry.get('games'))}"
        sanitized["popularity"] = f"{self.parse_float(entry.get('popularity')):.2f}"
        sanitized["win_rate"] = f"{self.parse_float(entry.get('win_rate')):.2f}"
        sanitized["win_rate_diff"] = f"{self.parse_float(entry.get('win_rate_diff')):.2f}"
        return sanitized

    def sanitize_synergy_entry(self, entry):
        sanitized = entry.copy()
        sanitized["games"] = f"{self.parse_int(entry.get('games'))}"
        sanitized["pick_rate"] = f"{self.parse_float(entry.get('pick_rate')):.2f}"
        sanitized["win_rate"] = f"{self.parse_float(entry.get('win_rate')):.2f}"
        return sanitized

    def _initialize_ignored_champions(self) -> dict[str, set[str]]:
        _, lanes = load_lane_champions(IGNORED_CHAMPIONS_FILE)
        return {lane: {self.canonical_lookup.get(name.strip(), name.strip()).lower() for name in names if name.strip()}
                for lane, names in lanes.items()}

    def _apply_ignore_filter(self, dataset):
        if not dataset:
            return
        for lane, champions in dataset.items():
            if not isinstance(champions, dict):
                continue
            for champ_name in list(champions.keys()):
                if self.is_champion_ignored(champ_name, lane):
                    champions.pop(champ_name, None)

    def is_champion_ignored(self, name: str, lane: str) -> bool:
        ignored = self.ignored_champions.get(lane)
        if not name or not ignored:
            return False
        lowered = str(name).strip().lower()
        if lowered in ignored:
            return True
        canonical = self.canonical_lookup.get(lowered)
        if canonical and canonical.lower() in ignored:
            return True
        resolved = self.resolve_champion_name(name)
        if resolved and resolved.lower() in ignored:
            return True
        return False

    def is_champion_banned(self, name: str) -> bool:
        """현재 게임에서 밴된 챔피언인지 여부를 반환합니다."""
        if not name or not getattr(self, "banned_champions", None):
            return False
        lowered = str(name).strip().lower()
        if lowered in self.banned_champions:
            return True
        canonical = self.canonical_lookup.get(lowered)
        if canonical and canonical.lower() in self.banned_champions:
            return True
        resolved = self.resolve_champion_name(name)
        if resolved and resolved.lower() in self.banned_champions:
            return True
        return False

    @staticmethod
    def parse_int(value):
        if isinstance(value, int):
            return value
        if isinstance(value, float):
            return int(value)
        if isinstance(value, str):
            value = value.replace(",", "").strip()
            if not value:
                return 0
        try:
            return int(value)
        except (TypeError, ValueError):
            return 0

    @staticmethod
    def parse_float(value):
        if isinstance(value, (int, float)):
            return float(value)
        if isinstance(value, str):
            value = value.replace(",", "").strip()
            if not value:
                return 0.0
        try:
            return float(value)
        except (TypeError, ValueError):
            return 0.0
    
    @staticmethod
    def _rank_by_win_rate(lane_entries, candidates, pick_rate_key, min_pick_rate, highest_first):
        """candidates 중 픽률 기준을 넘는 챔피언을 승률순으로 세워 {챔피언: 순위} 로 돌려준다 (RANK_TAG_LIMIT 위까지)."""
        parse = ChampionScraperApp.parse_float
        eligible = [
            (parse(details.get("win_rate")), name)
            for name, details in lane_entries.items()
            if name in candidates and parse(details.get(pick_rate_key)) >= min_pick_rate
        ]
        # 승률이 같으면 목록에 있던 순서(픽률이 높은 순)를 그대로 둔다
        eligible.sort(key=lambda entry: entry[0], reverse=highest_first)
        return {name: rank for rank, (_, name) in enumerate(eligible[:RANK_TAG_LIMIT], start=1)}

    @staticmethod
    def rank_counters(lane_entries, candidates):
        """상대의 카운터 목록에서 그 상대를 잘 잡는(상대 승률이 낮은) 순위."""
        return ChampionScraperApp._rank_by_win_rate(
            lane_entries, candidates, "popularity", COUNTER_RANK_MIN_PICK_RATE, False)

    @staticmethod
    def rank_synergies(lane_entries, candidates):
        """아군의 시너지 목록에서 함께했을 때 승률이 높은 순위."""
        return ChampionScraperApp._rank_by_win_rate(
            lane_entries, candidates, "pick_rate", SYNERGY_RANK_MIN_PICK_RATE, True)

    def toggle_theme(self):
        """다크모드/라이트모드 전환"""
        if self.current_theme["name"] == "dark":
            new_theme = THEME_LIGHT
        else:
            new_theme = THEME_DARK
        
        # 테마 적용
        self.apply_theme(new_theme)
        
        # 설정 저장
        self.ui_settings["theme"] = new_theme["name"]
        self._save_ui_settings()
        
        # 모든 위젯 색상 갱신
        self._refresh_all_widgets()
        self.center_art.schedule()
        self.center_art.paint()
        self._show_pick_turn(*self._recommend_lanes())  # 차례 표시 색은 위 갱신이 기본색으로 덮는다

        # 조합 점수 및 추천 목록 색상 갱신
        self.update_team_total_scores()
        
        # 각 슬롯의 챔피언 점수 색상 재적용 (이모지 및 색상)
        self._update_all_slot_scores()
    
    def _refresh_all_widgets(self):
        """테마 변경 후 모든 위젯 색상을 갱신합니다."""
        t = self.current_theme
        bg_color = t["bg_color"]
        fg_color = t["fg_color"]
        entry_bg = t["entry_bg"]
        entry_fg = t["entry_fg"]
        button_color = t["button_color"]
        button_fg = t["button_fg"]
        accent_color = t["accent_color"]
        
        def refresh_widget(widget):
            """재귀적으로 위젯 색상을 갱신합니다."""
            widget_class = widget.winfo_class()
            
            try:
                if widget_class == "Labelframe":
                    widget.configure(bg=bg_color, fg=fg_color, highlightbackground=t["trim_color"])
                elif widget_class in ("Frame", "Toplevel"):
                    widget.configure(bg=bg_color, highlightbackground=t["border_color"])
                elif widget_class == "Panedwindow":
                    widget.configure(bg=t["border_color"])
                elif widget_class == "Label":
                    widget.configure(bg=bg_color, fg=fg_color)
                elif widget_class == "Button":
                    widget.configure(bg=button_color, fg=button_fg, activebackground=t["button_active_bg"],
                                     disabledforeground=t["disabled_fg"], highlightbackground=bg_color,
                                     highlightcolor=t["highlight_color"])
                elif widget_class == "Entry":
                    widget.configure(bg=entry_bg, fg=entry_fg, insertbackground=entry_fg,
                                     highlightbackground=t["border_color"], highlightcolor=button_color)
                elif widget_class == "Listbox":
                    widget.configure(bg=entry_bg, fg=entry_fg, selectbackground=t["select_color"],
                                     selectforeground=fg_color, highlightbackground=t["border_color"],
                                     highlightcolor=t["border_color"])
                elif widget_class == "Checkbutton":
                    widget.configure(bg=bg_color, fg=fg_color, selectcolor=entry_bg, activebackground=bg_color)
                elif widget_class == "Radiobutton":
                    widget.configure(bg=accent_color, fg=fg_color, selectcolor=t["highlight_color"],
                                     activebackground=accent_color)
            except tk.TclError:
                pass  # 일부 위젯은 특정 옵션을 지원하지 않음
            
            # 자식 위젯 갱신
            for child in widget.winfo_children():
                refresh_widget(child)
        
        # 루트 윈도우부터 시작
        refresh_widget(self.root)
    
    def _load_ui_settings(self):
        """Load UI settings from file"""
        try:
            if os.path.exists(UI_SETTINGS_FILE):
                with open(UI_SETTINGS_FILE, "r", encoding="utf-8") as f:
                    return json.load(f)
        except Exception:
            pass
        return {}
    
    def _save_ui_settings(self):
        """Save UI settings to file"""
        try:
            with open(UI_SETTINGS_FILE, "w", encoding="utf-8") as f:
                json.dump(self.ui_settings, f, indent=2)
        except Exception:
            pass
    
    def _restore_sash_position(self):
        """Restore PanedWindow sash position from saved settings"""
        if self.paned_window and "paned_sash_percentage" in self.ui_settings:
            try:
                # Restore as percentage of window height
                percentage = self.ui_settings["paned_sash_percentage"]
                # Ensure window is fully rendered
                self.root.update_idletasks()
                # Get PanedWindow height
                paned_height = self.paned_window.winfo_height()
                
                if paned_height > 100:  # Window is rendered
                    y_pos = int(paned_height * percentage)
                    self.paned_window.sash_place(0, 0, y_pos)
                else:
                    # Window not ready, try again after another delay
                    self.root.after(200, lambda: self._restore_sash_position())
            except Exception as e:
                # Silently fail - not critical
                pass
    
    def _on_paned_window_moved(self, event):
        """Save PanedWindow sash position when dragging ends"""
        if self.paned_window:
            try:
                # Get sash position and PanedWindow height
                sash_coord = self.paned_window.sash_coord(0)
                paned_height = self.paned_window.winfo_height()
                if sash_coord and paned_height > 0:
                    # Save as percentage of total height
                    percentage = sash_coord[1] / paned_height
                    self.ui_settings["paned_sash_percentage"] = percentage
                    self._save_ui_settings()
            except Exception:
                pass


if __name__ == "__main__":
    root = tk.Tk()
    app = ChampionScraperApp(root)
    root.mainloop()
