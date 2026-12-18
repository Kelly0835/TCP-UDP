import json
import os
import random
import socket
import sqlite3
import subprocess
import sys
import threading
import time

HOST = "0.0.0.0"
PORT = 8888
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(BASE_DIR, "undercover.db")
BOT_SCRIPT = os.path.join(BASE_DIR, "Bot.py")

rooms: dict[str, dict] = {}
rooms_lock = threading.Lock()


# ==========================================
# 1. 資料庫讀取與戰績更新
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
        new_score = row[0] + score_delta
        new_wins = row[1] + (1 if won else 0)
        new_games = row[2] + 1
        cursor.execute(
            "UPDATE leaderboard SET score = ?, wins = ?, games = ? WHERE name = ?;",
            (new_score, new_wins, new_games, name),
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
# 2. 防洩題檢查（允許同單字，僅禁止完整題目詞彙）
# ==========================================
def is_valid_description(text: str, secret_word: str) -> tuple[bool, str]:
    """
    允許玩家敘述中出現與題目相同的單字（如題目「韓國」時說「韓劇」或「國家」），
    僅在直接出現「完整題目詞彙」時判定為洩題並擋下。
    """
    cleaned = text.strip()
    if not cleaned:
        return False, "描述內容不能為空白！"

    # 去除空白與常見標點後比對是否包含完整題目詞彙
    compact_text = "".join(ch for ch in cleaned.lower() if ch.isalnum())
    compact_word = "".join(ch for ch in secret_word.strip().lower() if ch.isalnum())

    if compact_word and compact_word in compact_text:
        return False, f"描述中不能直接說出完整題目「{secret_word}」，請重新描述！"

    return True, ""


# ==========================================
# 3. 廣播與房間管理輔助函式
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


def broadcast_room_state(room: dict) -> None:
    players_info = []
    for pid in sorted(room["players"].keys()):
        p = room["players"][pid]
        players_info.append({
            "id": pid,
            "name": p["name"],
            "is_bot": p["is_bot"],
            "is_host": pid == room["host_id"],
            "alive": p["alive"],
        })
    broadcast_room(room, {
        "type": "ROOM_UPDATE",
        "room_id": room["room_id"],
        "max_players": room["max_players"],
        "category": room["category"],
        "status": room["status"],
        "players": players_info,
    })


def generate_room_id() -> str:
    while True:
        rid = str(random.randint(1000, 9999))
        if rid not in rooms:
            return rid


def spawn_bots_for_room(room_id: str, count: int) -> None:
    for i in range(1, count + 1):
        bot_name = f"AI玩家_{i}"
        subprocess.Popen(
            [
                sys.executable,
                BOT_SCRIPT,
                "--host",
                "127.0.0.1",
                "--port",
                str(PORT),
                "--id_number",
                room_id,
                "--name",
                bot_name,
            ],
            cwd=BASE_DIR,
        )
        time.sleep(0.15)


# ==========================================
# 4. 遊戲流程控制（含平票再描述一輪 + 其餘玩家投票）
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

        send_json(p["conn"], {
            "type": "ASSIGN_WORD",
            "player_id": pid,
            "category": cat,
            "word": p["word"],
            "hints": p["hints"],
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

    room["status"] = "ENDED"
    room["phase"] = "ENDED"

    summary = []
    for pid in sorted(room["players"].keys()):
        p = room["players"][pid]
        won = p["role"] == winner_team
        score_delta = 100 if won else 20
        if not p["is_bot"]:
            update_leaderboard(p["name"], score_delta, won)
        summary.append({
            "id": pid,
            "name": p["name"],
            "role": p["role"],
            "word": p["word"],
            "won": won,
        })

    broadcast_room(room, {
        "type": "GAME_OVER",
        "winner": winner_team,
        "civilian_word": room["civilian_word"],
        "undercover_word": room["undercover_word"],
        "players": summary,
        "leaderboard": get_leaderboard(10),
        "close_bot": True,
    })
    broadcast_room_state(room)
    return True


def resolve_votes(room: dict) -> None:
    tally: dict[int, int] = {cid: 0 for cid in room["vote_candidates"]}
    for voter_id, target_id in room["votes"].items():
        if target_id in tally:
            tally[target_id] += 1

    max_votes = max(tally.values()) if tally else 0
    top_candidates = [cid for cid, count in tally.items() if count == max_votes and max_votes > 0]

    # 情況 A：出現平票（超過 1 人同為最高票）
    if len(top_candidates) > 1:
        alive_ids = [pid for pid, p in room["players"].items() if p["alive"]]
        remaining_voters = [pid for pid in alive_ids if pid not in top_candidates]

        # 若尚未進行過本輪平票 PK，且場上還有其他非平票玩家可投票 -> 進入平票再描述一輪！
        if not room.get("is_tie_pk", False) and len(remaining_voters) > 0:
            room["pk_candidates"] = top_candidates
            tied_names = [f"{pid}號({room['players'][pid]['name']})" for pid in top_candidates]
            broadcast_room(room, {
                "type": "TIE_BREAKER",
                "round": room["round"],
                "tied_players": top_candidates,
                "voters": remaining_voters,
                "message": f"⚖️ 出現平票！平票玩家【{'、'.join(tied_names)}】請再描述一輪，其餘玩家稍後進行決選投票！",
            })
            begin_description_phase(room, speakers=top_candidates, is_pk=True)
            return

        # 若全體平票無人可投，或二次決選依然平票 -> 本回合無人淘汰
        broadcast_room(room, {
            "type": "VOTE_RESULT",
            "round": room["round"],
            "eliminated_id": None,
            "tally": {str(k): v for k, v in tally.items()},
            "message": "⚖️ 再次平票（或全員平票），本回合無人被淘汰，直接進入下一回合！",
        })
        room["round"] += 1
        next_alive = [pid for pid, p in room["players"].items() if p["alive"]]
        begin_description_phase(room, speakers=next_alive, is_pk=False)
        return

    # 情況 B：最高票唯一確定 -> 淘汰該玩家
    eliminated_id = top_candidates[0] if top_candidates else random.choice(room["vote_candidates"])
    eliminated_player = room["players"][eliminated_id]
    eliminated_player["alive"] = False

    broadcast_room(room, {
        "type": "VOTE_RESULT",
        "round": room["round"],
        "eliminated_id": eliminated_id,
        "eliminated_name": eliminated_player["name"],
        "tally": {str(k): v for k, v in tally.items()},
        "message": f"🔨 投票結果：{eliminated_id}號【{eliminated_player['name']}】獲得最高票（{max_votes}票）被淘汰出局！",
    })
    broadcast_room_state(room)

    if check_victory(room):
        return

    room["round"] += 1
    next_alive = [pid for pid, p in room["players"].items() if p["alive"]]
    begin_description_phase(room, speakers=next_alive, is_pk=False)


# ==========================================
# 5. 客戶端連線封包處理
# ==========================================
def handle_client(conn: socket.socket, addr: tuple) -> None:
    current_room_id: str | None = None
    my_player_id: int | None = None
    buffer = ""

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
                    max_players = max(3, min(12, int(msg.get("max_players", 6))))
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
                                    "alive": True,
                                    "role": "",
                                    "word": "",
                                    "hints": [],
                                }
                            },
                        }
                        rooms[rid] = room
                        current_room_id = rid
                        my_player_id = 1

                    send_json(conn, {"type": "ROOM_JOINED", "room_id": rid, "player_id": 1, "is_host": True})
                    broadcast_room_state(room)

                elif mtype in ("JOIN_ROOM", "BOT_JOIN"):
                    rid = str(msg.get("id_number") or msg.get("room_id", "")).strip()
                    player_name = msg.get("name", "玩家").strip() or "玩家"
                    is_bot = mtype == "BOT_JOIN"

                    with rooms_lock:
                        room = rooms.get(rid)
                        if not room:
                            send_json(conn, {"type": "ERROR", "message": f"找不到房號 {rid}！"})
                            continue
                        if room["status"] != "WAITING":
                            send_json(conn, {"type": "ERROR", "message": "該房間遊戲已經開始！"})
                            continue
                        if len(room["players"]) >= room["max_players"]:
                            send_json(conn, {"type": "ERROR", "message": "房間人數已滿！"})
                            continue

                        next_id = max(room["players"].keys(), default=0) + 1
                        room["players"][next_id] = {
                            "name": player_name,
                            "conn": conn,
                            "is_bot": is_bot,
                            "alive": True,
                            "role": "",
                            "word": "",
                            "hints": [],
                        }
                        current_room_id = rid
                        my_player_id = next_id

                    send_json(conn, {
                        "type": "ROOM_JOINED",
                        "room_id": rid,
                        "player_id": my_player_id,
                        "is_host": False,
                    })
                    broadcast_room_state(room)

                elif mtype == "FILL_BOTS":
                    with rooms_lock:
                        room = rooms.get(current_room_id or "")
                        if room and my_player_id == room["host_id"] and room["status"] == "WAITING":
                            needed = room["max_players"] - len(room["players"])
                            if needed > 0:
                                threading.Thread(
                                    target=spawn_bots_for_room, args=(room["room_id"], needed), daemon=True
                                ).start()

                elif mtype == "START_GAME":
                    with rooms_lock:
                        room = rooms.get(current_room_id or "")
                        if room and my_player_id == room["host_id"] and room["status"] == "WAITING":
                            if len(room["players"]) < 3:
                                send_json(conn, {"type": "ERROR", "message": "至少需要 3 位玩家才能開始遊戲！"})
                            else:
                                start_game(room)

                elif mtype == "SUBMIT_DESCRIPTION":
                    text = msg.get("text", "")
                    with rooms_lock:
                        room = rooms.get(current_room_id or "")
                        if not room or room["phase"] != "DESCRIBING" or my_player_id is None:
                            continue
                        if my_player_id not in room["expected_speakers"]:
                            continue

                        player = room["players"][my_player_id]
                        ok, err_msg = is_valid_description(text, player["word"])
                        if not ok:
                            send_json(conn, {"type": "DESCRIPTION_REJECTED", "message": err_msg})
                            continue

                        room["descriptions"][my_player_id] = text.strip()
                        broadcast_room(room, {
                            "type": "PLAYER_DESCRIBED",
                            "player_id": my_player_id,
                            "name": player["name"],
                            "is_pk": room["is_tie_pk"],
                            "done_count": len(room["descriptions"]),
                            "total_speakers": len(room["expected_speakers"]),
                        })

                        # 所有本輪應發言者皆完成描述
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
                                # 平票 PK 描述結束 -> 僅由「其餘非平票玩家」針對「平票玩家」投票！
                                pk_cands = list(room["pk_candidates"])
                                other_voters = [pid for pid in alive_ids if pid not in pk_cands]
                                begin_voting_phase(room, voters=other_voters, candidates=pk_cands, is_pk=True)
                            else:
                                # 一般回合描述結束 -> 全體存活玩家互相投票
                                begin_voting_phase(room, voters=alive_ids, candidates=alive_ids, is_pk=False)

                elif mtype == "SUBMIT_VOTE":
                    target_id = int(msg.get("target_id", 0))
                    with rooms_lock:
                        room = rooms.get(current_room_id or "")
                        if not room or room["phase"] != "VOTING" or my_player_id is None:
                            continue
                        if my_player_id not in room["expected_voters"]:
                            send_json(conn, {"type": "ERROR", "message": "你是平票當事人，本輪由其餘玩家投票！"})
                            continue
                        if target_id not in room["vote_candidates"] or target_id == my_player_id:
                            send_json(conn, {"type": "ERROR", "message": "無效的投票目標！"})
                            continue

                        room["votes"][my_player_id] = target_id
                        broadcast_room(room, {
                            "type": "VOTE_PROGRESS",
                            "done_count": len(room["votes"]),
                            "total_voters": len(room["expected_voters"]),
                        })

                        if len(room["votes"]) >= len(room["expected_voters"]):
                            resolve_votes(room)

    except (OSError, json.JSONDecodeError):
        pass
    finally:
        if current_room_id and my_player_id:
            with rooms_lock:
                room = rooms.get(current_room_id)
                if room and my_player_id in room["players"]:
                    if room["status"] == "WAITING":
                        del room["players"][my_player_id]
                        if not room["players"]:
                            del rooms[current_room_id]
                        else:
                            if my_player_id == room["host_id"]:
                                room["host_id"] = min(room["players"].keys())
                            broadcast_room_state(room)
                    else:
                        room["players"][my_player_id]["alive"] = False
                        room["players"][my_player_id]["conn"] = None
                        broadcast_room_state(room)
        try:
            conn.close()
        except OSError:
            pass


def start_server() -> None:
    server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    server.bind((HOST, PORT))
    server.listen(64)
    print(f"🚀 誰是臥底伺服器啟動成功！監聽 {HOST}:{PORT}")
    while True:
        conn, addr = server.accept()
        threading.Thread(target=handle_client, args=(conn, addr), daemon=True).start()


if __name__ == "__main__":
    start_server()