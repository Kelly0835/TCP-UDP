import ctypes
import json
import os
import random
import socket
import sqlite3
import subprocess
import sys
import threading
import time

try:
    import msvcrt
except ImportError:
    msvcrt = None

HOST = "0.0.0.0"
PORT = 8888
MAX_PLAYERS = 12
MIN_PLAYERS = 3
MAX_ROOMS = 30

# 鎖定與 Server.py 同一資料夾，確保穩定讀取 undercover.db 與 Bot.py
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(BASE_DIR, "undercover.db")
BOT_SCRIPT_PATH = os.path.join(BASE_DIR, "Bot.py")

db_lock = threading.Lock()
rooms_lock = threading.RLock()
rooms: dict[str, "Room"] = {}
server_running = True
server_sock_ref: socket.socket | None = None


# ==========================================
# 1. 資料結構定義（玩家與房間）
# ==========================================
class Player:
    def __init__(self, name: str, conn: socket.socket | None = None, is_bot: bool = False):
        self.name = name
        self.conn = conn
        self.is_bot = is_bot
        self.id_number: str | None = None  # None = 房間外（大廳）；有值 = 房間內
        self.seat_id: int = 0               # 房內編號 (#1 ~ #12)
        self.ready: bool = is_bot           # Bot 進房預設已準備
        self.in_post_game: bool = False     # True = 還在賽後選單未決定留房或離開
        self.role: str = ""                 # "平民" 或 "臥底"
        self.word: str = ""                 # 分配到的詞彙
        self.hints: list[str] = []          # 專屬特徵敘述
        self.alive: bool = True


class Room:
    def __init__(self, id_number: str):
        self.id_number = id_number
        self.status = "WAITING"                  # "WAITING" | "DESCRIBING" | "VOTING"
        self.players: list[Player] = []
        self.host_seat_id: int = 1               # 房主編號（第一位進房者為 #1）
        self.target_players: int | None = None   # 房主設定的本局目標人數 (3~12)
        self.category: str = ""
        self.round_num: int = 0
        self.descriptions: dict[int, str] = {}   # seat_id -> 描述文字
        self.votes: dict[int, int] = {}          # 投票者 seat_id -> 被投者 seat_id


# ==========================================
# 2. SQLite 資料庫模組（排行榜與抽題）
# ==========================================
def init_db(db_path: str = DB_PATH) -> None:
    with db_lock:
        conn = sqlite3.connect(db_path)
        cursor = conn.cursor()
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS leaderboard (
                name TEXT PRIMARY KEY,
                score INTEGER DEFAULT 0,
                wins INTEGER DEFAULT 0,
                games INTEGER DEFAULT 0
            )
        """)
        conn.commit()
        conn.close()


def get_top_leaderboard(limit: int = 10, db_path: str = DB_PATH) -> list[dict]:
    try:
        with db_lock:
            conn = sqlite3.connect(db_path)
            cursor = conn.cursor()
            cursor.execute("""
                SELECT name, score, wins, games
                FROM leaderboard
                ORDER BY score DESC, wins DESC, games ASC
                LIMIT ?
            """, (limit,))
            rows = cursor.fetchall()
            conn.close()

        return [
            {"rank": idx, "name": r[0], "score": r[1], "wins": r[2], "games": r[3]}
            for idx, r in enumerate(rows, start=1)
        ]
    except sqlite3.Error:
        return []


def update_leaderboard(players: list[Player], winner_role: str, db_path: str = DB_PATH) -> None:
    try:
        with db_lock:
            conn = sqlite3.connect(db_path)
            cursor = conn.cursor()

            for p in players:
                if p.is_bot:
                    continue

                is_win = (p.role == winner_role)
                add_score = (3 if winner_role == "臥底" else 1) if is_win else 0
                add_win = 1 if is_win else 0

                cursor.execute("""
                    INSERT INTO leaderboard (name, score, wins, games)
                    VALUES (?, ?, ?, 1)
                    ON CONFLICT(name) DO UPDATE SET
                        score = score + excluded.score,
                        wins = wins + excluded.wins,
                        games = games + 1
                """, (p.name, add_score, add_win))

            conn.commit()
            conn.close()
    except sqlite3.Error as e:
        print(f"[資料庫警告] 更新排行榜失敗：{e}")


def draw_random_word_pair(db_path: str = DB_PATH) -> tuple[str, str, list[str], str, list[str]]:
    try:
        with db_lock:
            conn = sqlite3.connect(db_path)
            cursor = conn.cursor()
            cursor.execute("""
                SELECT category, word1, word2, word1_hints, word2_hints
                FROM word_pairs
                ORDER BY RANDOM()
                LIMIT 1
            """)
            row = cursor.fetchone()
            conn.close()
    except sqlite3.Error:
        row = None

    if not row:
        return "生活用品", "牙刷", ["用來清潔牙齒"], "牙膏", ["擠在刷毛上使用"]

    category, w1, w2, h1_raw, h2_raw = row
    h1 = [s.strip() for s in (h1_raw or "").split("|") if s.strip()]
    h2 = [s.strip() for s in (h2_raw or "").split("|") if s.strip()]
    return category, w1, h1, w2, h2


# ==========================================
# 3. 封包傳送與防洩題驗證
# ==========================================
def send_json(conn: socket.socket | None, payload: dict) -> None:
    if not conn:
        return
    try:
        data = json.dumps(payload, ensure_ascii=False) + "\n"
        conn.sendall(data.encode("utf-8"))
    except OSError:
        pass


def broadcast_room(room: Room, payload: dict) -> None:
    for p in list(room.players):
        send_json(p.conn, payload)


def validate_description(desc_text: str, secret_word: str) -> tuple[bool, str]:
    """嚴格檢查描述是否包含題目中的任何字元（防洩題攔截）"""
    cleaned = desc_text.strip()
    if not cleaned:
        return False, "描述不可為空白，請重新輸入！"

    norm_desc = cleaned.lower()
    norm_word = secret_word.strip().lower()
    leaked = [ch for ch in norm_word if ch.strip() and ch in norm_desc]
    if leaked:
        unique_chars = "".join(dict.fromkeys(leaked))
        return False, f"描述包含題目關鍵字元「{unique_chars}」，已阻擋，請重新描述！"

    return True, ""


# ==========================================
# 4. 房間分流（房主制、最多30房、隨機id_number）、開局與結算
# ==========================================
def generate_random_id_number() -> str:
    """隨機產生不重複的三位數房間號 id_number（100~999）"""
    available_ids = [str(n) for n in range(100, 1000) if str(n) not in rooms]
    return random.choice(available_ids)


def reassign_seats(room: Room) -> None:
    for idx, p in enumerate(room.players, start=1):
        p.seat_id = idx
    # 確保房主永遠是房內第一位真人玩家
    first_human = next((p for p in room.players if not p.is_bot), None)
    room.host_seat_id = first_human.seat_id if first_human else 1


def get_room_roster(room: Room) -> list[dict]:
    return [
        {
            "seat_id": p.seat_id,
            "name": p.name,
            "is_bot": p.is_bot,
            "is_host": (p.seat_id == room.host_seat_id and not p.is_bot),
            "ready": p.ready,
            "in_post_game": p.in_post_game,
            "alive": p.alive,
        }
        for p in room.players
    ]


def build_room_update_payload(room: Room) -> dict:
    return {
        "type": "ROOM_UPDATE",
        "id_number": room.id_number,
        "host_seat_id": room.host_seat_id,
        "target_players": room.target_players,
        "players": get_room_roster(room),
    }


def assign_player_to_room(player: Player) -> Room | None:
    """自動分配可用房間（第一位進入者為房主），若無則隨機產生新 id_number（上限 30 間）"""
    with rooms_lock:
        target_room = None
        for r in rooms.values():
            cap = r.target_players if r.target_players is not None else MAX_PLAYERS
            if r.status == "WAITING" and len(r.players) < cap:
                target_room = r
                break

        if not target_room:
            if len(rooms) >= MAX_ROOMS:
                return None
            new_id_number = generate_random_id_number()
            target_room = Room(new_id_number)
            rooms[new_id_number] = target_room

        target_room.players.append(player)
        player.id_number = target_room.id_number
        player.ready = player.is_bot
        player.in_post_game = False
        player.alive = True
        reassign_seats(target_room)
        return target_room


def get_undercover_count(total_players: int) -> int:
    if total_players <= 6:
        return 1
    elif total_players <= 10:
        return 2
    return 3


def try_start_game(room: Room) -> None:
    with rooms_lock:
        if room.status != "WAITING":
            return
        if room.target_players is None:
            return
        if len(room.players) != room.target_players:
            return
        if any(p.in_post_game for p in room.players):
            return
        if not all(p.ready for p in room.players):
            return

        room.status = "DESCRIBING"
        room.round_num = 1
        reassign_seats(room)

        broadcast_room(room, {
            "type": "GAME_START",
            "id_number": room.id_number,
            "players": get_room_roster(room),
        })

        category, w1, h1, w2, h2 = draw_random_word_pair()
        room.category = category
        pairs = [(w1, h1), (w2, h2)]
        random.shuffle(pairs)
        civilian_word, civilian_hints = pairs[0]
        undercover_word, undercover_hints = pairs[1]

        uc_count = get_undercover_count(len(room.players))
        undercovers = set(random.sample(room.players, uc_count))

        for p in room.players:
            p.alive = True
            if p in undercovers:
                p.role = "臥底"
                p.word = undercover_word
                p.hints = undercover_hints
            else:
                p.role = "平民"
                p.word = civilian_word
                p.hints = civilian_hints

            send_json(p.conn, {
                "type": "ASSIGN_WORD",
                "player_id": p.seat_id,
                "category": category,
                "role": p.role if not p.is_bot else "未知",
                "word": p.word,
                "hints": p.hints,
            })

        start_describe_phase(room)


def start_describe_phase(room: Room) -> None:
    room.status = "DESCRIBING"
    room.descriptions.clear()
    alive_ids = [p.seat_id for p in room.players if p.alive]
    broadcast_room(room, {
        "type": "REQUEST_DESCRIPTION",
        "round": room.round_num,
        "alive_players": alive_ids,
    })


def start_vote_phase(room: Room) -> None:
    room.status = "VOTING"
    room.votes.clear()
    alive_ids = [p.seat_id for p in room.players if p.alive]
    broadcast_room(room, {
        "type": "REQUEST_VOTE",
        "round": room.round_num,
        "alive_players": alive_ids,
    })


def resolve_votes(room: Room) -> None:
    vote_counts: dict[int, int] = {}
    voters_by_target: dict[int, list[int]] = {}

    for voter_id, target_id in room.votes.items():
        vote_counts[target_id] = vote_counts.get(target_id, 0) + 1
        voters_by_target.setdefault(target_id, []).append(voter_id)

    # 票型明細維持原本的 [1]、[4] 投給 [2] 格式
    ballot_lines = []
    for target_id, voters in sorted(voters_by_target.items()):
        v_str = "、".join(f"[{v}]" for v in sorted(voters))
        ballot_lines.append(f"{v_str} 投給 [{target_id}]（共 {len(voters)} 票）")

    max_votes = max(vote_counts.values())
    top_targets = [tid for tid, cnt in vote_counts.items() if cnt == max_votes]

    eliminated_info = None
    if len(top_targets) == 1:
        elim_id = top_targets[0]
        elim_player = next((p for p in room.players if p.seat_id == elim_id), None)
        if elim_player:
            elim_player.alive = False
            eliminated_info = {
                "seat_id": elim_player.seat_id,
                "name": elim_player.name,
                "role": elim_player.role,
            }

    broadcast_room(room, {
        "type": "VOTE_RESULT",
        "ballots": ballot_lines,
        "eliminated": eliminated_info,
    })

    if not check_game_over(room):
        room.round_num += 1
        start_describe_phase(room)


def check_game_over(room: Room) -> bool:
    if room.status == "WAITING":
        return False

    alive_players = [p for p in room.players if p.alive]
    alive_uc = [p for p in alive_players if p.role == "臥底"]
    alive_civ = [p for p in alive_players if p.role == "平民"]

    winner_role = None
    reason = ""

    if len(alive_uc) == 0:
        winner_role = "平民"
        reason = "所有臥底已出局，平民獲勝！"
    elif len(alive_uc) >= len(alive_civ):
        winner_role = "臥底"
        reason = "臥底人數已達半數以上，臥底獲勝！"

    if not winner_role:
        return False

    update_leaderboard(room.players, winner_role)
    latest_board = get_top_leaderboard(10)

    reveal_list = [
        {"seat_id": p.seat_id, "name": p.name, "role": p.role, "word": p.word}
        for p in room.players
    ]

    broadcast_room(room, {
        "type": "GAME_OVER",
        "winner": winner_role,
        "reason": reason,
        "reveal": reveal_list,
        "leaderboard": latest_board,
        "close_bot": True,
    })

    # 清除 Bot 並將真人玩家設為「賽後決定中」，等他們在賽後選單選擇留房或退回大廳
    room.players = [p for p in room.players if not p.is_bot]
    room.status = "WAITING"
    for p in room.players:
        p.ready = False
        p.in_post_game = True
        p.alive = True
        p.role = ""
        p.word = ""
    reassign_seats(room)

    if not room.players:
        rooms.pop(room.id_number, None)

    return True


# ==========================================
# 5. 客戶端與 Bot 連線處理執行緒
# ==========================================
def handle_disconnect(player: Player | None) -> None:
    if not player or not player.id_number:
        return
    with rooms_lock:
        room = rooms.get(player.id_number)
        if not room:
            return
        if player in room.players:
            room.players.remove(player)

        # 若房內已無真人玩家，清理剩餘 Bot 並關閉房間
        if not any(not p.is_bot for p in room.players):
            for p in room.players:
                send_json(p.conn, {"type": "GAME_OVER", "close_bot": True})
            rooms.pop(room.id_number, None)
            return

        if room.status == "WAITING":
            reassign_seats(room)
            broadcast_room(room, build_room_update_payload(room))
            try_start_game(room)
        else:
            if not check_game_over(room):
                alive_ids = {p.seat_id for p in room.players if p.alive}
                if room.status == "DESCRIBING" and alive_ids.issubset(room.descriptions.keys()):
                    ordered_desc = [
                        {"seat_id": p.seat_id, "name": p.name, "text": room.descriptions[p.seat_id]}
                        for p in room.players if p.alive
                    ]
                    broadcast_room(room, {"type": "ALL_DESCRIPTIONS", "descriptions": ordered_desc})
                    start_vote_phase(room)
                elif room.status == "VOTING" and alive_ids.issubset(room.votes.keys()):
                    resolve_votes(room)


def client_handler(conn: socket.socket, addr: tuple) -> None:
    player: Player | None = None
    buffer = ""
    try:
        while server_running:
            chunk = conn.recv(4096).decode("utf-8")
            if not chunk:
                break
            buffer += chunk

            while "\n" in buffer:
                line, buffer = buffer.split("\n", 1)
                if not line.strip():
                    continue
                msg = json.loads(line)
                mtype = msg.get("type")

                if mtype == "LOGIN":
                    player = Player(msg["name"].strip(), conn=conn, is_bot=False)
                    send_json(conn, {
                        "type": "LOBBY_STATE",
                        "leaderboard": get_top_leaderboard(10),
                    })

                elif mtype == "BOT_JOIN":
                    target_id_number = str(msg["id_number"])
                    with rooms_lock:
                        room = rooms.get(target_id_number)
                        cap = room.target_players if (room and room.target_players is not None) else MAX_PLAYERS
                        if room and room.status == "WAITING" and len(room.players) < cap:
                            player = Player(msg["name"], conn=conn, is_bot=True)
                            player.id_number = target_id_number
                            player.in_post_game = False
                            room.players.append(player)
                            reassign_seats(room)
                            broadcast_room(room, build_room_update_payload(room))
                            try_start_game(room)

                elif mtype == "ENTER_ROOM" and player:
                    room = assign_player_to_room(player)
                    if not room:
                        send_json(conn, {
                            "type": "ROOM_FULL",
                            "reason": "目前伺服器房間已達 30 間上限，請稍後再試！",
                        })
                    else:
                        broadcast_room(room, build_room_update_payload(room))

                elif mtype == "JOIN_ROOM_BY_ID" and player:
                    target_id = str(msg.get("id_number", "")).strip()
                    with rooms_lock:
                        room = rooms.get(target_id)
                        if not room:
                            send_json(conn, {
                                "type": "JOIN_ROOM_FAILED",
                                "reason": f"找不到房號 id_number: {target_id}，請確認後再試！",
                            })
                        elif room.status != "WAITING":
                            send_json(conn, {
                                "type": "JOIN_ROOM_FAILED",
                                "reason": f"房間 id_number: {target_id} 已經開始遊戲，無法中途加入！",
                            })
                        else:
                            cap = room.target_players if room.target_players is not None else MAX_PLAYERS
                            if len(room.players) >= cap:
                                send_json(conn, {
                                    "type": "JOIN_ROOM_FAILED",
                                    "reason": f"房間 id_number: {target_id} 人數已滿（{len(room.players)}/{cap} 人）！",
                                })
                            else:
                                room.players.append(player)
                                player.id_number = room.id_number
                                player.ready = False
                                player.in_post_game = False
                                player.alive = True
                                reassign_seats(room)
                                broadcast_room(room, build_room_update_payload(room))

                elif mtype == "SET_TARGET_PLAYERS" and player and player.id_number:
                    with rooms_lock:
                        room = rooms.get(player.id_number)
                        if room and room.status == "WAITING" and player.seat_id == room.host_seat_id:
                            count = int(msg.get("count", 0))
                            if MIN_PLAYERS <= count <= MAX_PLAYERS and count >= len(room.players):
                                room.target_players = count
                                broadcast_room(room, build_room_update_payload(room))
                                try_start_game(room)

                elif mtype == "STAY_ROOM" and player and player.id_number:
                    with rooms_lock:
                        room = rooms.get(player.id_number)
                        if room and room.status == "WAITING":
                            player.in_post_game = False
                            player.ready = False
                            broadcast_room(room, build_room_update_payload(room))

                elif mtype == "READY" and player and player.id_number:
                    with rooms_lock:
                        room = rooms.get(player.id_number)
                        if room and room.status == "WAITING" and not player.in_post_game:
                            player.ready = True
                            broadcast_room(room, build_room_update_payload(room))
                            try_start_game(room)

                elif mtype == "SUBMIT_DESCRIPTION" and player and player.id_number:
                    with rooms_lock:
                        room = rooms.get(player.id_number)
                        if not room or room.status != "DESCRIBING" or not player.alive:
                            continue

                        text = msg.get("text", "")
                        ok, err = validate_description(text, player.word)
                        if not ok:
                            send_json(conn, {"type": "DESCRIPTION_REJECTED", "reason": err})
                            continue

                        room.descriptions[player.seat_id] = text.strip()
                        alive_ids = {p.seat_id for p in room.players if p.alive}
                        if alive_ids.issubset(room.descriptions.keys()):
                            ordered_desc = [
                                {"seat_id": p.seat_id, "name": p.name, "text": room.descriptions[p.seat_id]}
                                for p in room.players if p.alive
                            ]
                            broadcast_room(room, {
                                "type": "ALL_DESCRIPTIONS",
                                "descriptions": ordered_desc,
                            })
                            start_vote_phase(room)

                elif mtype == "SUBMIT_VOTE" and player and player.id_number:
                    with rooms_lock:
                        room = rooms.get(player.id_number)
                        if not room or room.status != "VOTING" or not player.alive:
                            continue

                        target_id = int(msg.get("target_id", 0))
                        alive_ids = {p.seat_id for p in room.players if p.alive}
                        if target_id in alive_ids and target_id != player.seat_id:
                            room.votes[player.seat_id] = target_id
                            if alive_ids.issubset(room.votes.keys()):
                                resolve_votes(room)

                elif mtype == "LEAVE_ROOM" and player and player.id_number:
                    handle_disconnect(player)
                    player.id_number = None
                    player.ready = False
                    player.in_post_game = False
                    send_json(conn, {
                        "type": "LOBBY_STATE",
                        "leaderboard": get_top_leaderboard(10),
                    })

    except Exception as e:
        if server_running:
            print(f"[連線記錄] 客戶端 {addr} 結束連線 ({type(e).__name__}: {e})")
    finally:
        handle_disconnect(player)
        try:
            conn.close()
        except OSError:
            pass


# ==========================================
# 6. Server 端控制台（按 Ctrl 開啟選單、隨便鍵關掉）
# ==========================================
def clear_console_view() -> None:
    """清空控制台畫面"""
    os.system("cls" if os.name == "nt" else "clear")


def flush_key_buffer() -> None:
    """清空殘留按鍵緩衝區，避免連按誤觸"""
    if msvcrt:
        while msvcrt.kbhit():
            msvcrt.getwch()


def wait_ctrl_to_open() -> None:
    """待機狀態：直到偵測到按下 Ctrl 鍵才開啟選單"""
    print("💤 [選單已關閉，伺服器背景運行中] 按 Ctrl 鍵開啟控制台選單...", flush=True)
    VK_CONTROL = 0x11
    while server_running:
        flush_key_buffer()
        if os.name == "nt" and hasattr(ctypes, "windll"):
            # 最高位元為 1 代表目前正按下 Ctrl 鍵
            if ctypes.windll.user32.GetAsyncKeyState(VK_CONTROL) & 0x8000:
                while ctypes.windll.user32.GetAsyncKeyState(VK_CONTROL) & 0x8000:
                    time.sleep(0.03)
                flush_key_buffer()
                return
        else:
            input()
            return
        time.sleep(0.05)


def wait_any_key(prompt_text: str) -> str:
    """不需按 Enter，隨便按任意單鍵即刻觸發並回傳按鍵字元"""
    flush_key_buffer()
    print(prompt_text, end="", flush=True)
    if msvcrt:
        ch = msvcrt.getwch()
        if ch in ("\x00", "\xe0"):
            msvcrt.getwch()
            return ""
        print()
        return ch
    return input().strip()


def server_console() -> None:
    while server_running:
        # 1. 待機：按 Ctrl 開啟選單
        wait_ctrl_to_open()
        if not server_running:
            break

        clear_console_view()
        print("=== [Server 控制台主選單]（伺服器持續運行中）===")
        print("1. 開啟「目前所有房間」視窗")
        print("2. 開啟「新增人機至指定房間」視窗")
        choice = wait_any_key("請按 1 或 2 開啟對應視窗（隨便按其他鍵直接關掉選單）: ").strip()

        # 視窗 1：查看目前所有房間
        if choice == "1":
            clear_console_view()
            print("==========================================")
            print("📋 【目前所有房間清單】")
            print("==========================================")
            with rooms_lock:
                if not rooms:
                    print("  目前尚無任何房間。")
                else:
                    for target_id_number, r in rooms.items():
                        cap_str = str(r.target_players) if r.target_players is not None else "房主尚未設定"
                        print(f"  房間 id_number: {target_id_number} | 狀態: {r.status} | 人數: {len(r.players)}/{cap_str}")
            print("==========================================")
            wait_any_key("👉 隨便按任意鍵關掉此視窗...")
            clear_console_view()

        # 視窗 2：新增人機至指定房間
        elif choice == "2":
            clear_console_view()
            print("==========================================")
            print("🤖 【新增人機至指定房間 (Bot.py)】")
            print("==========================================")
            target_id_number = input("請輸入目標房間的 id_number (直接按 Enter 關掉視窗): ").strip()
            if not target_id_number:
                clear_console_view()
                continue

            count_str = input("請輸入要新增的人機數量 (例: 2，直接按 Enter 關掉視窗): ").strip()
            if not count_str:
                clear_console_view()
                continue

            if not count_str.isdigit() or int(count_str) <= 0:
                print("\n[提示] 數量必須為正整數！")
                wait_any_key("👉 隨便按任意鍵關掉此視窗...")
                clear_console_view()
                continue

            count = int(count_str)
            with rooms_lock:
                room = rooms.get(target_id_number)
                if not room:
                    print(f"\n[提示] 找不到房間 id_number: {target_id_number}")
                    wait_any_key("👉 隨便按任意鍵關掉此視窗...")
                    clear_console_view()
                    continue
                if room.status != "WAITING":
                    print(f"\n[提示] 房間 id_number: {target_id_number} 正在遊戲中，無法加入人機")
                    wait_any_key("👉 隨便按任意鍵關掉此視窗...")
                    clear_console_view()
                    continue

                cap = room.target_players if room.target_players is not None else MAX_PLAYERS
                slots = cap - len(room.players)
                actual = min(count, slots)
                if actual <= 0:
                    print(f"\n[提示] 房間 id_number: {target_id_number} 已達設定上限 ({cap} 人)")
                    wait_any_key("👉 隨便按任意鍵關掉此視窗...")
                    clear_console_view()
                    continue

                current_len = len(room.players)

            for i in range(1, actual + 1):
                bot_name = f"Bot_{current_len + i}"
                subprocess.Popen([
                    sys.executable,
                    BOT_SCRIPT_PATH,
                    "--host", "127.0.0.1",
                    "--port", str(PORT),
                    "--id_number", target_id_number,
                    "--name", bot_name,
                ])
            print(f"\n[成功] 已為房間 id_number: {target_id_number} 啟動 {actual} 隻人機 (Bot.py)")
            wait_any_key("👉 隨便按任意鍵關掉此視窗...")
            clear_console_view()

        # 按 1、2 以外的隨便鍵直接關掉主選單
        else:
            clear_console_view()


def main() -> None:
    global server_running, server_sock_ref
    init_db()
    server_sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    server_sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    server_sock.bind((HOST, PORT))
    server_sock.listen(50)
    server_sock_ref = server_sock
    print(f"=== 誰是臥底 Server 已啟動於 {HOST}:{PORT}（上限 {MAX_ROOMS} 房）===")

    threading.Thread(target=server_console, daemon=True).start()

    try:
        while server_running:
            try:
                conn, addr = server_sock.accept()
                threading.Thread(target=client_handler, args=(conn, addr), daemon=True).start()
            except OSError:
                break
    except KeyboardInterrupt:
        print("\nServer 關閉中...")
    finally:
        server_running = False
        try:
            server_sock.close()
        except OSError:
            pass


if __name__ == "__main__":
    main()