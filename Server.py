import ctypes
import json
import os
import random
import socket
import sqlite3
import threading
import time

HOST = "0.0.0.0"
PORT = 8888
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(BASE_DIR, "undercover.db")

rooms: dict[str, dict] = {}
rooms_lock = threading.Lock()

# ==========================================
# 1. 12 大分類類別描述池（與題目專屬描述合併供人機隨機抽取）
# ==========================================
CATEGORY_HINTS: dict[str, list[str]] = {
    "國家": [
        "這是一個擁有獨特歷史文化與自然風光的國度",
        "出國旅遊規劃行程時很多人會把這裡列入清單",
        "當地有非常具代表性的傳統美食與觀光地標",
        "不同季節前往這裡可以體驗到截然不同的氣候風景",
        "在國際新聞或世界地圖上經常能看到它的名字",
        "當地的語言建築風格與生活節奏都很有特色",
    ],
    "夜市小吃": [
        "這是在台灣夜市或街頭小吃攤非常受歡迎的美食",
        "傍晚逛街肚子餓時買一份邊走邊吃超級享受",
        "剛製作完成熱騰騰的時候香氣最誘人",
        "搭配特製醬料或配料一起吃風味會更有層次",
        "價格親民很有台灣在地庶民美食的代表性",
        "很多外地遊客來逛夜市時都會指名要吃這道",
    ],
    "動物": [
        "這是一種在自然界或動物園裡常見的生物",
        "牠們擁有獨特的外型特徵與生活習性",
        "在生態紀錄片或繪本故事裡經常能看到牠的身影",
        "不同品種之間的體型大小與活動時間不太一樣",
        "人類在日常生活中對這種生物並不陌生",
        "牠們在生態環境中扮演著屬於自己的角色",
    ],
    "大學": [
        "這是一所台灣學生升學時會考慮的高等教育學府",
        "校園裡有來自各地的大學生在這裡學習與生活",
        "學校擁有各自的特色學院社團活動與校園地標",
        "每年考季放榜時都會有許多新生準備來這裡報到",
        "校園周邊通常會形成熱鬧的學生美食與租屋商圈",
        "不同科系的課程內容與學術風氣各有千秋",
    ],
    "生活用品": [
        "這是我們日常生活居家或出門時常會用到的物品",
        "在一般大賣場藥妝店或生活百貨都能輕鬆買到",
        "設計目的主要是為了讓生活變得更方便或更整潔",
        "每個人家裡幾乎都會準備至少一個以備不時之需",
        "使用一段時間後通常需要定期清潔補充或更換",
        "雖然看起來很平凡但少了它生活會變得很不方便",
    ],
    "職業": [
        "這是一份需要具備特定專業技能或訓練的工作",
        "在現代社會運作中扮演著不可或缺的重要角色",
        "這份工作有屬於自己的職場甘苦與專業成就感",
        "每天在工作崗位上都需要面對不同的任務與挑戰",
        "從小到大我們在生活或電視上常接觸到這個行業",
        "要做好這份工作通常需要高度的責任感與耐心",
    ],
    "縣市": [
        "這是台灣本島或離島的一個重要行政區劃",
        "擁有屬於當地的知名觀光景點與特色伴手禮",
        "週末連假時許多遊客會特地安排來這裡旅遊",
        "當地的交通建設與生活步調各有獨特魅力",
        "在台灣地理課本與氣象預報中每天都會出現",
        "不同鄉鎮區之間藏著許多在地人才知道的美食",
    ],
    "交通": [
        "這是一種用來載運人員或貨物的移動工具",
        "在日常生活通勤旅遊或工程運輸中常能見到",
        "使用時必須遵守相關的交通安全規則與操作規範",
        "不同的動力來源與行駛環境決定了它的速度",
        "隨著科技進步現代的款式變得越來越安全便利",
        "在道路軌道水上或空中都有專屬的運行方式",
    ],
    "娛樂活動": [
        "這是現代人在假日或下班下課後常做的休閒消遣",
        "既可以一個人享受也能約三五好友一起同樂",
        "適度參與這項活動有助於放鬆心情並紓解壓力",
        "在社群媒體上經常看到大家分享相關的體驗照片",
        "不同年齡層的人都能從中找到屬於自己的樂趣",
        "需要配合適合的場地時間或天氣條件來進行",
    ],
    "店家": [
        "這是我們在逛街或日常生活中常會走進去的消費場所",
        "連鎖品牌或在地門市通常擁有很高的辨識度",
        "店內販售的商品或提供的服務非常貼近民生需求",
        "每逢假日或特價活動期間店裡總是擠滿人潮",
        "不同分店的空間大小與裝潢風格可能略有不同",
        "現代人生活採買用餐或休閒幾乎都離不開這裡",
    ],
    "飲料": [
        "這是一種在手搖飲店超商或餐廳常見的飲品",
        "喝起來有獨特的香氣甜度或清爽口感",
        "很多人喜歡在吃飯或下午茶時間配上一杯",
        "選擇冰塊與甜度比例時每個人都有自己的堅持",
        "天氣熱的時候喝上一口會覺得特別解渴滿足",
        "不同品牌或店家調製出來的風味各有特色",
    ],
    "自然現象": [
        "這是一種大自然界中發生的物理或氣象變化",
        "通常與大氣溫度濕度水氣或地殼運動有關",
        "出現時往往會帶來令人印象深刻的視覺或體感變化",
        "氣象預報或自然科學課本裡經常會介紹到這個現象",
        "有些出現時非常壯觀美麗但有些則需要提高警覺",
        "大自然的奧妙在這種現象中展現得一覽無遺",
    ],
}


# ==========================================
# 2. 資料庫讀取與排行榜（SQLite）
# ==========================================
def fetch_random_word_pair(category: str | None = None) -> tuple[str, str, str, list[str], list[str]]:
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()
    if category and category != "隨機全分類":
        cursor.execute(
            "SELECT category, word1, word2, word1_hints, word2_hints FROM word_pairs WHERE category = ? ORDER BY RANDOM() LIMIT 1;",
            (category,),
        )
    else:
        cursor.execute(
            "SELECT category, word1, word2, word1_hints, word2_hints FROM word_pairs ORDER BY RANDOM() LIMIT 1;"
        )
    row = cursor.fetchone()
    conn.close()
    if not row:
        return ("飲料", "珍珠奶茶", "波霸奶茶", ["台灣國民飲料"], ["大顆粉圓茶飲"])
    cat, w1, w2, h1_str, h2_str = row
    return cat, w1, w2, h1_str.split("|"), h2_str.split("|")


def update_leaderboard(name: str, score_delta: int, won: bool) -> None:
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()
    cursor.execute("SELECT score, wins, games FROM leaderboard WHERE name = ?;", (name,))
    row = cursor.fetchone()
    if row:
        cursor.execute(
            "UPDATE leaderboard SET score = ?, wins = ?, games = ? WHERE name = ?;",
            (row[0] + score_delta, row[1] + (1 if won else 0), row[2] + 1, name),
        )
    else:
        cursor.execute(
            "INSERT INTO leaderboard (name, score, wins, games) VALUES (?, ?, ?, ?);",
            (name, score_delta, 1 if won else 0, 1),
        )
    conn.commit()
    conn.close()


def get_leaderboard(limit: int = 10) -> list[dict]:
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()
    cursor.execute("SELECT name, score, wins, games FROM leaderboard ORDER BY score DESC, wins DESC LIMIT ?;", (limit,))
    rows = cursor.fetchall()
    conn.close()
    return [{"name": r[0], "score": r[1], "wins": r[2], "games": r[3]} for r in rows]


# ==========================================
# 3. 防洩題檢查（允許出現同單字，僅禁止完整題目詞彙）
# ==========================================
def is_valid_description(text: str, secret_word: str) -> tuple[bool, str]:
    cleaned = text.strip()
    if not cleaned:
        return False, "描述內容不能為空白！"

    compact_text = "".join(ch for ch in cleaned.lower() if ch.isalnum())
    compact_word = "".join(ch for ch in secret_word.strip().lower() if ch.isalnum())

    if compact_word and compact_word in compact_text:
        return False, f"描述中不能直接說出完整題目「{secret_word}」，請重新描述！"

    return True, ""


def build_bot_pool(category: str, personal_hints: list[str], secret_word: str) -> list[str]:
    raw = list(CATEGORY_HINTS.get(category, [])) + list(personal_hints)
    safe: list[str] = []
    for item in raw:
        ok, _ = is_valid_description(item, secret_word)
        if ok and item.strip() not in safe:
            safe.append(item.strip())
    return safe or ["這個東西在日常生活中蠻常見的", "大家對它的特色應該都不陌生"]


# ==========================================
# 4. 封包傳送、狀態廣播、自動開局與「未準備重複提醒」機制
# ==========================================
def send_json(conn: socket.socket | None, payload: dict) -> None:
    if not conn:
        return
    try:
        data = json.dumps(payload, ensure_ascii=False) + "\n"
        conn.sendall(data.encode("utf-8"))
    except OSError:
        pass


def broadcast_room(room: dict, payload: dict) -> None:
    for p in list(room["players"].values()):
        if p.get("conn"):
            send_json(p["conn"], payload)


def remind_unready_players(room: dict, reason: str = "") -> None:
    if room["status"] != "WAITING":
        return
    for pid, p in room["players"].items():
        if not p["is_bot"] and not p["ready"] and p.get("conn"):
            send_json(p["conn"], {
                "type": "PROMPT_READY",
                "room_id": room["room_id"],
                "reason": reason or "房間狀態更新，你尚未準備！請點擊【準備】按鈕。",
            })


def broadcast_room_state(room: dict) -> None:
    players_info = []
    for pid in sorted(room["players"].keys()):
        p = room["players"][pid]
        players_info.append({
            "id": pid,
            "name": p["name"],
            "is_bot": p["is_bot"],
            "is_host": pid == room["host_id"],
            "ready": p["ready"],
            "alive": p["alive"],
        })
    all_ready = len(room["players"]) >= 3 and all(p["ready"] for p in room["players"].values())
    broadcast_room(room, {
        "type": "ROOM_UPDATE",
        "room_id": room["room_id"],
        "host_id": room["host_id"],
        "max_players": room["max_players"],
        "category": room["category"],
        "status": room["status"],
        "all_ready": all_ready,
        "players": players_info,
    })


def check_auto_start(room: dict) -> bool:
    """只要人數達到上限（>= max_players），直接自動開始遊戲"""
    if room["status"] == "WAITING" and len(room["players"]) >= room["max_players"]:
        broadcast_room(room, {
            "type": "SYSTEM_NOTICE",
            "message": f"🚀 房間人數已達上限（{len(room['players'])}/{room['max_players']} 人），遊戲自動開始！",
        })
        start_game(room)
        return True
    return False


def generate_room_id() -> str:
    while True:
        rid = str(random.randint(1000, 9999))
        if rid not in rooms:
            return rid


def reassign_seat_ids(room: dict) -> None:
    old_host_conn = room["players"].get(room["host_id"], {}).get("conn")
    sorted_items = sorted(room["players"].items(), key=lambda x: x[0])
    new_players: dict[int, dict] = {}
    new_host_id = 1

    for idx, (_, pdata) in enumerate(sorted_items, start=1):
        new_players[idx] = pdata
        if pdata.get("conn") == old_host_conn and not pdata["is_bot"]:
            new_host_id = idx

    if new_players.get(new_host_id, {}).get("is_bot", True):
        for idx, pdata in new_players.items():
            if not pdata["is_bot"]:
                new_host_id = idx
                break

    room["players"] = new_players
    room["host_id"] = new_host_id

    for idx, pdata in new_players.items():
        if not pdata["is_bot"] and pdata.get("conn"):
            send_json(pdata["conn"], {
                "type": "SEAT_UPDATED",
                "player_id": idx,
                "is_host": idx == new_host_id,
            })


# ==========================================
# 5. Server 端手動增減人機的操作函式
# ==========================================
def server_manual_add_bots(room_id: str, count: int) -> tuple[bool, str]:
    with rooms_lock:
        room = rooms.get(room_id)
        if not room:
            return False, f"找不到房號 {room_id}"
        if room["status"] != "WAITING":
            return False, f"房間 {room_id} 正在遊戲中，無法新增人機"

        space = room["max_players"] - len(room["players"])
        if space <= 0:
            return False, f"房間 {room_id} 人數已達上限（{room['max_players']}人）"

        actual = min(count, space)
        for _ in range(actual):
            next_id = max(room["players"].keys(), default=0) + 1
            room["players"][next_id] = {
                "name": f"AI玩家_{next_id}",
                "conn": None,
                "is_bot": True,
                "ready": True,
                "alive": True,
                "role": "",
                "word": "",
                "hints": [],
            }

        broadcast_room(room, {
            "type": "SYSTEM_NOTICE",
            "message": f"🤖 管理員已從 Server 端手動加入 {actual} 位 AI 人機（自動準備完成）！",
        })
        broadcast_room_state(room)
        if not check_auto_start(room):
            remind_unready_players(room, f"Server 管理員已加入 {actual} 位人機！你尚未準備，請按下【準備】！")
        return True, f"已成功加入 {actual} 位人機至房間 {room_id}（目前 {len(room['players'])}/{room['max_players']} 人）"


def server_manual_remove_bots(room_id: str, count: int) -> tuple[bool, str]:
    with rooms_lock:
        room = rooms.get(room_id)
        if not room:
            return False, f"找不到房號 {room_id}"
        if room["status"] != "WAITING":
            return False, f"房間 {room_id} 正在遊戲中，無法移除人機"

        bot_ids = sorted([pid for pid, p in room["players"].items() if p["is_bot"]], reverse=True)
        if not bot_ids:
            return False, f"房間 {room_id} 目前沒有 AI 人機"

        actual = min(count, len(bot_ids))
        for pid in bot_ids[:actual]:
            del room["players"][pid]

        reassign_seat_ids(room)
        broadcast_room(room, {
            "type": "SYSTEM_NOTICE",
            "message": f"🤖 管理員已從 Server 端手動移除 {actual} 位 AI 人機。",
        })
        broadcast_room_state(room)
        remind_unready_players(room, "房間成員已調整，你尚未準備，請按下【準備】！")
        return True, f"已從房間 {room_id} 移除 {actual} 位人機（目前 {len(room['players'])}/{room['max_players']} 人）"


# ==========================================
# 6. Server 端內建人機自動行動控制器
# ==========================================
def trigger_server_bots_describe(room_id: str, expected_round: int, is_pk: bool) -> None:
    time.sleep(random.uniform(1.0, 2.0))
    with rooms_lock:
        room = rooms.get(room_id)
        if not room or room["status"] != "PLAYING" or room["phase"] != "DESCRIBING":
            return
        if room["round"] != expected_round or room["is_tie_pk"] != is_pk:
            return

        bot_speakers = [
            pid for pid in room["expected_speakers"]
            if room["players"][pid]["is_bot"] and pid not in room["descriptions"]
        ]

    for bot_id in bot_speakers:
        time.sleep(random.uniform(0.6, 1.3))
        with rooms_lock:
            room = rooms.get(room_id)
            if not room or room["phase"] != "DESCRIBING" or room["round"] != expected_round:
                return
            if bot_id not in room["expected_speakers"] or bot_id in room["descriptions"]:
                continue

            bot = room["players"][bot_id]
            pool: list[str] = bot["bot_pool"]
            used: set[str] = bot["bot_used"]
            recent: set[str] = room["recent_texts"]

            candidates = [d for d in pool if d not in used and d not in recent]
            if not candidates:
                candidates = [d for d in pool if d not in used]
            if not candidates:
                used.clear()
                candidates = list(pool)

            chosen = random.choice(candidates)
            used.add(chosen)
            recent.add(chosen)
            process_submitted_description(room, bot_id, chosen)


def trigger_server_bots_vote(room_id: str, expected_round: int, is_pk: bool) -> None:
    time.sleep(random.uniform(0.8, 1.8))
    with rooms_lock:
        room = rooms.get(room_id)
        if not room or room["status"] != "PLAYING" or room["phase"] != "VOTING":
            return
        if room["round"] != expected_round or room["is_tie_pk"] != is_pk:
            return

        bot_voters = [
            pid for pid in room["expected_voters"]
            if room["players"][pid]["is_bot"] and pid not in room["votes"]
        ]

    for bot_id in bot_voters:
        time.sleep(random.uniform(0.5, 1.0))
        with rooms_lock:
            room = rooms.get(room_id)
            if not room or room["phase"] != "VOTING" or room["round"] != expected_round:
                return
            if bot_id not in room["expected_voters"] or bot_id in room["votes"]:
                continue

            targets = [cid for cid in room["vote_candidates"] if cid != bot_id]
            if targets:
                process_submitted_vote(room, bot_id, random.choice(targets))


# ==========================================
# 7. 遊戲核心流程（開局、描述、投票、詳細票型明細、平票 PK）
# ==========================================
def start_game(room: dict) -> None:
    player_ids = sorted(room["players"].keys())
    total = len(player_ids)
    if total < 3:
        return

    undercover_count = 2 if total >= 7 else 1
    undercover_ids = set(random.sample(player_ids, undercover_count))

    cat, w1, w2, h1, h2 = fetch_random_word_pair(room["category"])
    if random.choice([True, False]):
        civilian_word, civilian_hints = w1, h1
        undercover_word, undercover_hints = w2, h2
    else:
        civilian_word, civilian_hints = w2, h2
        undercover_word, undercover_hints = w1, h1

    room["status"] = "PLAYING"
    room["round"] = 1
    room["is_tie_pk"] = False
    room["pk_candidates"] = []
    room["civilian_word"] = civilian_word
    room["undercover_word"] = undercover_word
    room["recent_texts"] = set()
    room["descriptions"] = {}
    room["votes"] = {}

    for pid in player_ids:
        p = room["players"][pid]
        p["alive"] = True
        if pid in undercover_ids:
            p["role"] = "UNDERCOVER"
            p["word"] = undercover_word
            p["hints"] = undercover_hints
        else:
            p["role"] = "CIVILIAN"
            p["word"] = civilian_word
            p["hints"] = civilian_hints

        if p["is_bot"]:
            p["bot_pool"] = build_bot_pool(cat, p["hints"], p["word"])
            p["bot_used"] = set()
        else:
            send_json(p["conn"], {
                "type": "ASSIGN_WORD",
                "player_id": pid,
                "category": cat,
                "word": p["word"],
                "total_players": total,
                "undercover_count": undercover_count,
            })

    broadcast_room_state(room)
    begin_description_phase(room, speakers=player_ids, is_pk=False)


def begin_description_phase(room: dict, speakers: list[int], is_pk: bool = False) -> None:
    room["phase"] = "DESCRIBING"
    room["is_tie_pk"] = is_pk
    room["expected_speakers"] = list(speakers)
    room["descriptions"] = {}

    broadcast_room(room, {
        "type": "REQUEST_DESCRIPTION",
        "round": room["round"],
        "is_pk": is_pk,
        "speakers": speakers,
        "alive_players": [pid for pid, p in room["players"].items() if p["alive"]],
    })

    if any(room["players"][pid]["is_bot"] for pid in speakers):
        threading.Thread(
            target=trigger_server_bots_describe,
            args=(room["room_id"], room["round"], is_pk),
            daemon=True,
        ).start()


def begin_voting_phase(room: dict, voters: list[int], candidates: list[int], is_pk: bool = False) -> None:
    room["phase"] = "VOTING"
    room["is_tie_pk"] = is_pk
    room["expected_voters"] = list(voters)
    room["vote_candidates"] = list(candidates)
    room["votes"] = {}

    broadcast_room(room, {
        "type": "REQUEST_VOTE",
        "round": room["round"],
        "is_pk": is_pk,
        "voters": voters,
        "candidates": candidates,
        "alive_players": [pid for pid, p in room["players"].items() if p["alive"]],
    })

    if any(room["players"][pid]["is_bot"] for pid in voters):
        threading.Thread(
            target=trigger_server_bots_vote,
            args=(room["room_id"], room["round"], is_pk),
            daemon=True,
        ).start()


def process_submitted_description(room: dict, player_id: int, text: str) -> None:
    player = room["players"][player_id]
    room["descriptions"][player_id] = text.strip()
    room["recent_texts"].add(text.strip())

    broadcast_room(room, {
        "type": "PLAYER_DESCRIBED",
        "player_id": player_id,
        "name": player["name"],
        "is_pk": room["is_tie_pk"],
        "done_count": len(room["descriptions"]),
        "total_speakers": len(room["expected_speakers"]),
    })

    if len(room["descriptions"]) >= len(room["expected_speakers"]):
        desc_list = [
            {
                "player_id": pid,
                "name": room["players"][pid]["name"],
                "text": room["descriptions"][pid],
            }
            for pid in room["expected_speakers"]
        ]
        broadcast_room(room, {
            "type": "ALL_DESCRIPTIONS",
            "round": room["round"],
            "is_pk": room["is_tie_pk"],
            "descriptions": desc_list,
        })

        alive_ids = [pid for pid, p in room["players"].items() if p["alive"]]
        if room["is_tie_pk"]:
            pk_cands = list(room["pk_candidates"])
            other_voters = [pid for pid in alive_ids if pid not in pk_cands]
            begin_voting_phase(room, voters=other_voters, candidates=pk_cands, is_pk=True)
        else:
            begin_voting_phase(room, voters=alive_ids, candidates=alive_ids, is_pk=False)


def process_submitted_vote(room: dict, voter_id: int, target_id: int) -> None:
    room["votes"][voter_id] = target_id
    broadcast_room(room, {
        "type": "VOTE_PROGRESS",
        "done_count": len(room["votes"]),
        "total_voters": len(room["expected_voters"]),
    })

    if len(room["votes"]) >= len(room["expected_voters"]):
        resolve_votes(room)


def check_victory(room: dict) -> bool:
    alive_civilians = [pid for pid, p in room["players"].items() if p["alive"] and p["role"] == "CIVILIAN"]
    alive_undercovers = [pid for pid, p in room["players"].items() if p["alive"] and p["role"] == "UNDERCOVER"]

    winner_team = None
    if len(alive_undercovers) == 0:
        winner_team = "CIVILIAN"
    elif len(alive_undercovers) >= len(alive_civilians):
        winner_team = "UNDERCOVER"

    if not winner_team:
        return False

    room["status"] = "WAITING"
    room["phase"] = "WAITING"

    summary = []
    for pid in sorted(room["players"].keys()):
        p = room["players"][pid]
        won = p["role"] == winner_team

        # 計分規則：臥底獲勝 +3 分、平民獲勝 +1 分，落敗 +0 分
        if won:
            score_delta = 3 if p["role"] == "UNDERCOVER" else 1
        else:
            score_delta = 0

        # 自動排除人機（Bot），僅統計真人玩家成績寫入 SQLite 排行榜
        if not p["is_bot"]:
            update_leaderboard(p["name"], score_delta, won)
            p["ready"] = False
        else:
            p["ready"] = True
        p["alive"] = True
        summary.append({
            "id": pid,
            "name": p["name"],
            "role": p["role"],
            "word": p["word"],
            "won": won,
            "score_delta": score_delta,
        })

    broadcast_room(room, {
        "type": "GAME_OVER",
        "winner": winner_team,
        "civilian_word": room["civilian_word"],
        "undercover_word": room["undercover_word"],
        "players": summary,
        "leaderboard": get_leaderboard(10),
    })
    broadcast_room_state(room)
    remind_unready_players(room, "遊戲結束！若要再玩一局，請重新按下【準備】。")
    return True


def build_vote_detail_text(room: dict, tally: dict[int, int]) -> str:
    """組出報告指定的票型明細，例如：[1]、[4] 投給 [2]（得 2 票）"""
    voters_by_target: dict[int, list[int]] = {}
    for voter_id, target_id in sorted(room["votes"].items()):
        voters_by_target.setdefault(target_id, []).append(voter_id)

    lines = ["📊 投票明細："]
    for target_id in sorted(voters_by_target.keys()):
        voter_str = "、".join(f"[{vid}]" for vid in voters_by_target[target_id])
        lines.append(f"  {voter_str} 投給 [{target_id}]（得 {tally.get(target_id, 0)} 票）")
    return "\n".join(lines)


def resolve_votes(room: dict) -> None:
    tally: dict[int, int] = {cid: 0 for cid in room["vote_candidates"]}
    for _, target_id in room["votes"].items():
        if target_id in tally:
            tally[target_id] += 1

    vote_detail_text = build_vote_detail_text(room, tally)
    max_votes = max(tally.values()) if tally else 0
    top_candidates = [cid for cid, count in tally.items() if count == max_votes and max_votes > 0]

    # 出現平票 -> 平票玩家再描述一輪，其餘玩家進行決選投票
    if len(top_candidates) > 1:
        alive_ids = [pid for pid, p in room["players"].items() if p["alive"]]
        remaining_voters = [pid for pid in alive_ids if pid not in top_candidates]

        if not room.get("is_tie_pk", False) and len(remaining_voters) > 0:
            room["pk_candidates"] = top_candidates
            tied_names = [f"{pid}號({room['players'][pid]['name']})" for pid in top_candidates]
            broadcast_room(room, {
                "type": "TIE_BREAKER",
                "round": room["round"],
                "tied_players": top_candidates,
                "voters": remaining_voters,
                "message": (
                    f"{vote_detail_text}\n"
                    f"⚖️ 出現平票！平票玩家【{'、'.join(tied_names)}】請再描述一輪，其餘玩家稍後進行決選投票！"
                ),
            })
            begin_description_phase(room, speakers=top_candidates, is_pk=True)
            return

        broadcast_room(room, {
            "type": "VOTE_RESULT",
            "round": room["round"],
            "eliminated_id": None,
            "message": f"{vote_detail_text}\n⚖️ 再次平票（或全體平票），本回合無人被淘汰，直接進入下一回合！",
        })
        room["round"] += 1
        next_alive = [pid for pid, p in room["players"].items() if p["alive"]]
        begin_description_phase(room, speakers=next_alive, is_pk=False)
        return

    eliminated_id = top_candidates[0] if top_candidates else random.choice(room["vote_candidates"])
    eliminated_player = room["players"][eliminated_id]
    eliminated_player["alive"] = False
    role_zh = "臥底 😈" if eliminated_player["role"] == "UNDERCOVER" else "平民 😊"

    broadcast_room(room, {
        "type": "VOTE_RESULT",
        "round": room["round"],
        "eliminated_id": eliminated_id,
        "eliminated_name": eliminated_player["name"],
        "eliminated_role": role_zh,
        "message": (
            f"{vote_detail_text}\n"
            f"🔨 投票結果：{eliminated_id}號【{eliminated_player['name']}】獲得最高票（{max_votes}票）被淘汰出局！\n"
            f"📢 身分揭曉：他/她是【{role_zh}】！"
        ),
    })
    broadcast_room_state(room)

    if check_victory(room):
        return

    room["round"] += 1
    next_alive = [pid for pid, p in room["players"].items() if p["alive"]]
    begin_description_phase(room, speakers=next_alive, is_pk=False)


# ==========================================
# 8. 客戶端連線處理
# ==========================================
def handle_client(conn: socket.socket, addr: tuple) -> None:
    current_room_id: str | None = None
    buffer = ""

    def get_my_id(room: dict) -> int | None:
        for pid, pdata in room["players"].items():
            if pdata.get("conn") == conn:
                return pid
        return None

    try:
        while True:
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

                if mtype == "GET_LEADERBOARD":
                    send_json(conn, {"type": "LEADERBOARD_DATA", "leaderboard": get_leaderboard(10)})

                elif mtype == "CREATE_ROOM":
                    player_name = msg.get("name", "房主").strip() or "房主"
                    max_players = max(3, min(12, int(msg.get("max_players", 5))))
                    category = msg.get("category", "隨機全分類")

                    with rooms_lock:
                        rid = generate_room_id()
                        room = {
                            "room_id": rid,
                            "host_id": 1,
                            "max_players": max_players,
                            "category": category,
                            "status": "WAITING",
                            "phase": "WAITING",
                            "round": 0,
                            "is_tie_pk": False,
                            "pk_candidates": [],
                            "players": {
                                1: {
                                    "name": player_name,
                                    "conn": conn,
                                    "is_bot": False,
                                    "ready": False,
                                    "alive": True,
                                    "role": "",
                                    "word": "",
                                    "hints": [],
                                }
                            },
                        }
                        rooms[rid] = room
                        current_room_id = rid

                    print(f"🏠 [新房間建立] 房號：{rid}｜房主：{player_name}｜上限：{max_players}人｜分類：{category}")
                    send_json(conn, {
                        "type": "ROOM_JOINED",
                        "room_id": rid,
                        "player_id": 1,
                        "is_host": True,
                        "max_players": max_players,
                        "category": category,
                    })
                    broadcast_room_state(room)
                    remind_unready_players(room, "你已建立房間（房主），請先按下【準備】！")

                elif mtype == "SEARCH_ROOM":
                    rid = str(msg.get("room_id", "")).strip()
                    with rooms_lock:
                        room = rooms.get(rid)
                        if not room:
                            send_json(conn, {"type": "SEARCH_RESULT", "found": False, "message": f"找不到房號【{rid}】！"})
                        else:
                            host_name = room["players"].get(room["host_id"], {}).get("name", "未知")
                            send_json(conn, {
                                "type": "SEARCH_RESULT",
                                "found": True,
                                "room_id": rid,
                                "host_name": host_name,
                                "current_count": len(room["players"]),
                                "max_players": room["max_players"],
                                "category": room["category"],
                                "status": room["status"],
                            })

                elif mtype in ("JOIN_ROOM", "RANDOM_JOIN"):
                    player_name = msg.get("name", "玩家").strip() or "玩家"
                    target_rid = str(msg.get("room_id", "")).strip()

                    with rooms_lock:
                        room = None
                        if mtype == "RANDOM_JOIN":
                            available = [
                                r for r in rooms.values()
                                if r["status"] == "WAITING" and len(r["players"]) < r["max_players"]
                            ]
                            if not available:
                                send_json(conn, {"type": "ERROR", "message": "目前沒有可加入的空餘房間，請自行建立新房間！"})
                                continue
                            room = random.choice(available)
                        else:
                            room = rooms.get(target_rid)
                            if not room:
                                send_json(conn, {"type": "ERROR", "message": f"找不到房號 {target_rid}！"})
                                continue
                            if room["status"] != "WAITING":
                                send_json(conn, {"type": "ERROR", "message": "該房間遊戲已經開始！"})
                                continue
                            if len(room["players"]) >= room["max_players"]:
                                send_json(conn, {"type": "ERROR", "message": "該房間人數已滿！"})
                                continue

                        existing_names = {p["name"] for p in room["players"].values()}
                        if player_name in existing_names:
                            player_name = f"{player_name}_{len(room['players']) + 1}"

                        next_id = max(room["players"].keys(), default=0) + 1
                        room["players"][next_id] = {
                            "name": player_name,
                            "conn": conn,
                            "is_bot": False,
                            "ready": False,
                            "alive": True,
                            "role": "",
                            "word": "",
                            "hints": [],
                        }
                        current_room_id = room["room_id"]
                        is_host = next_id == room["host_id"]

                    print(f"👤 [玩家加入] 房號：{room['room_id']}｜玩家：{player_name}（目前 {len(room['players'])}/{room['max_players']}人）")
                    send_json(conn, {
                        "type": "ROOM_JOINED",
                        "room_id": room["room_id"],
                        "player_id": next_id,
                        "is_host": is_host,
                        "max_players": room["max_players"],
                        "category": room["category"],
                    })
                    broadcast_room(room, {"type": "SYSTEM_NOTICE", "message": f"👋 玩家【{player_name}】加入了房間！"})
                    broadcast_room_state(room)
                    if not check_auto_start(room):
                        remind_unready_players(room, f"新玩家【{player_name}】已加入！你尚未準備，請按下【準備】！")

                elif mtype == "UPDATE_ROOM_SETTINGS":
                    with rooms_lock:
                        room = rooms.get(current_room_id or "")
                        if not room or room["status"] != "WAITING":
                            continue
                        my_id = get_my_id(room)
                        if my_id != room["host_id"]:
                            send_json(conn, {"type": "ERROR", "message": "只有房主可以修改房間人數與設定！"})
                            continue

                        new_max = max(3, min(12, int(msg.get("max_players", room["max_players"]))))
                        new_cat = msg.get("category", room["category"])

                        if new_max < len(room["players"]):
                            send_json(conn, {"type": "ERROR", "message": f"目前房間已有 {len(room['players'])} 位成員，人數上限不能低於目前人數！"})
                            continue

                        room["max_players"] = new_max
                        room["category"] = new_cat
                        broadcast_room(room, {
                            "type": "SYSTEM_NOTICE",
                            "message": f"⚙️ 房主已更新設定：人數上限 {new_max} 人｜題庫分類【{new_cat}】",
                        })
                        broadcast_room_state(room)
                        if not check_auto_start(room):
                            remind_unready_players(room, "房主已更新房間設定！你尚未準備，請按下【準備】！")

                elif mtype == "TOGGLE_READY":
                    with rooms_lock:
                        room = rooms.get(current_room_id or "")
                        if not room or room["status"] != "WAITING":
                            continue
                        my_id = get_my_id(room)
                        if my_id is None:
                            continue

                        player = room["players"][my_id]
                        player["ready"] = not player["ready"]
                        state_str = "已準備 ✅" if player["ready"] else "取消準備 ⏳"
                        broadcast_room(room, {
                            "type": "SYSTEM_NOTICE",
                            "message": f"📢 {my_id}號【{player['name']}】{state_str}",
                        })
                        broadcast_room_state(room)
                        remind_unready_players(room, f"【{player['name']}】已更新狀態，你尚未準備，請點擊【準備】！")

                elif mtype == "START_GAME":
                    with rooms_lock:
                        room = rooms.get(current_room_id or "")
                        if not room or room["status"] != "WAITING":
                            continue
                        my_id = get_my_id(room)
                        if my_id != room["host_id"]:
                            send_json(conn, {"type": "ERROR", "message": "只有房主可以開始遊戲！"})
                            continue
                        if len(room["players"]) < 3:
                            send_json(conn, {"type": "ERROR", "message": f"目前僅有 {len(room['players'])} 人，至少需要 3 人才能開始（請等待玩家或請 Server 管理員加入人機）！"})
                            continue
                        if not all(p["ready"] for p in room["players"].values()):
                            unready_names = [p["name"] for p in room["players"].values() if not p["ready"]]
                            send_json(conn, {"type": "ERROR", "message": f"尚有玩家未準備：{', '.join(unready_names)}"})
                            remind_unready_players(room, "房主準備開始遊戲了！你尚未準備，請立刻按下【準備】！")
                            continue

                        start_game(room)

                elif mtype == "SUBMIT_DESCRIPTION":
                    text = msg.get("text", "")
                    with rooms_lock:
                        room = rooms.get(current_room_id or "")
                        if not room or room["phase"] != "DESCRIBING":
                            continue
                        my_id = get_my_id(room)
                        if my_id is None or my_id not in room["expected_speakers"]:
                            continue

                        player = room["players"][my_id]
                        ok, err_msg = is_valid_description(text, player["word"])
                        if not ok:
                            send_json(conn, {"type": "DESCRIPTION_REJECTED", "message": err_msg})
                            continue

                        process_submitted_description(room, my_id, text)

                elif mtype == "SUBMIT_VOTE":
                    target_id = int(msg.get("target_id", 0))
                    with rooms_lock:
                        room = rooms.get(current_room_id or "")
                        if not room or room["phase"] != "VOTING":
                            continue
                        my_id = get_my_id(room)
                        if my_id is None or my_id not in room["expected_voters"]:
                            send_json(conn, {"type": "ERROR", "message": "你是平票當事人，本輪由其餘玩家投票！"})
                            continue
                        if target_id not in room["vote_candidates"] or target_id == my_id:
                            send_json(conn, {"type": "ERROR", "message": "無效的投票目標！"})
                            continue

                        process_submitted_vote(room, my_id, target_id)

                elif mtype == "LEAVE_ROOM":
                    with rooms_lock:
                        room = rooms.get(current_room_id or "")
                        if room:
                            leaver_id = get_my_id(room)
                            if leaver_id is not None:
                                leaver_name = room["players"][leaver_id]["name"]
                                del room["players"][leaver_id]
                                human_left = [p for p in room["players"].values() if not p["is_bot"]]
                                if not human_left:
                                    del rooms[current_room_id]
                                else:
                                    reassign_seat_ids(room)
                                    broadcast_room(room, {
                                        "type": "SYSTEM_NOTICE",
                                        "message": f"🚪 玩家【{leaver_name}】已退出房間返回大廳。",
                                    })
                                    broadcast_room_state(room)
                                    remind_unready_players(room, "房間成員已變動，你尚未準備，請點擊【準備】！")
                    current_room_id = None
                    send_json(conn, {"type": "LEFT_ROOM"})

    except (OSError, json.JSONDecodeError):
        pass
    finally:
        if current_room_id:
            with rooms_lock:
                room = rooms.get(current_room_id)
                if room:
                    leaver_id = get_my_id(room)
                    if leaver_id is not None:
                        leaver_name = room["players"][leaver_id]["name"]
                        del room["players"][leaver_id]
                        human_left = [p for p in room["players"].values() if not p["is_bot"]]
                        if not human_left:
                            del rooms[current_room_id]
                        else:
                            reassign_seat_ids(room)
                            broadcast_room(room, {"type": "SYSTEM_NOTICE", "message": f"🚪 玩家【{leaver_name}】已離開房間。"})
                            broadcast_room_state(room)
                            remind_unready_players(room, "房間成員已變動，你尚未準備，請點擊【準備】！")
        try:
            conn.close()
        except OSError:
            pass


# ==========================================
# 9. Server 端手動控制台（平常隱藏，按 Ctrl 鍵才彈出清單）
# ==========================================
def print_all_rooms() -> None:
    with rooms_lock:
        if not rooms:
            print("📭 目前沒有任何進行中或等待中的房間。")
            return
        print("\n" + "-" * 65)
        print("📋 目前所有房間狀況清單：")
        for rid, r in rooms.items():
            bots = sum(1 for p in r["players"].values() if p["is_bot"])
            humans = len(r["players"]) - bots
            ready_cnt = sum(1 for p in r["players"].values() if p["ready"])
            host_name = r["players"].get(r["host_id"], {}).get("name", "未知")
            print(
                f"  房號 [{rid}] | 房主: {host_name} | 狀態: {r['status']} | "
                f"人數: {len(r['players'])}/{r['max_players']} (真人:{humans}, 人機:{bots}) | "
                f"已準備: {ready_cnt}/{len(r['players'])} | 分類: {r['category']}"
            )
        print("-" * 65)


def server_admin_console() -> None:
    print("💡 Server 端已啟動！平常不顯示選單，需要時請按下 [Ctrl] 鍵開啟管理清單...")
    VK_CONTROL = 0x11
    was_pressed = False

    while True:
        is_pressed = bool(ctypes.windll.user32.GetAsyncKeyState(VK_CONTROL) & 0x8000)

        if is_pressed and not was_pressed:
            print("\n" + "=" * 55)
            print("🎛️  Server 端管理清單（僅限本機 Server 操作）：")
            print("  [1] 查詢所有房間狀況")
            print("  [2] 手動增加指定房間的人機數量")
            print("  [3] 手動補滿指定房間的人機")
            print("  [4] 手動移除指定房間的人機")
            print("  [任意鍵 / Enter] 取消並關閉選單")
            print("=" * 55)

            try:
                choice = input("請輸入選項 (1-4，或按任意鍵關閉)：").strip()
            except EOFError:
                break

            if choice == "1":
                print_all_rooms()

            elif choice == "2":
                print_all_rooms()
                rid = input("請輸入房號：").strip()
                cnt_str = input("請輸入要增加的人機數量：").strip()
                try:
                    cnt = max(1, int(cnt_str))
                    _, msg = server_manual_add_bots(rid, cnt)
                    print(f"👉 {msg}")
                except ValueError:
                    print("❌ 數量必須為正整數！")

            elif choice == "3":
                print_all_rooms()
                rid = input("請輸入要補滿人機的房號：").strip()
                _, msg = server_manual_add_bots(rid, 99)
                print(f"👉 {msg}")

            elif choice == "4":
                print_all_rooms()
                rid = input("請輸入房號：").strip()
                cnt_str = input("請輸入要移除的人機數量：").strip()
                try:
                    cnt = max(1, int(cnt_str))
                    _, msg = server_manual_remove_bots(rid, cnt)
                    print(f"👉 {msg}")
                except ValueError:
                    print("❌ 數量必須為正整數！")

            else:
                print("✅ 已關閉選單，繼續監聽...")

            print("\n💡 需要再次操作時，請按下 [Ctrl] 鍵開啟管理清單...")

        was_pressed = is_pressed
        time.sleep(0.08)


def start_server() -> None:
    server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    server.bind((HOST, PORT))
    server.listen(64)
    print(f"🚀 誰是臥底伺服器啟動成功！監聽 {HOST}:{PORT}")

    threading.Thread(target=server_admin_console, daemon=True).start()

    while True:
        conn, addr = server.accept()
        threading.Thread(target=handle_client, args=(conn, addr), daemon=True).start()


if __name__ == "__main__":
    start_server()