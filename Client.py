import json
import socket
import threading

SERVER_HOST = "127.0.0.1"
SERVER_PORT = 8888


class UndercoverClient:
    def __init__(self, host: str, port: int):
        self.host = host
        self.port = port
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)

        self.name = ""
        self.location = "LOBBY"      # "LOBBY"（房間外） | "ROOM"（房間內）
        self.id_number = None        # 隨機房間號 id_number
        self.seat_id = None          # 玩家房內編號 (#1 ~ #12)
        self.my_word = ""
        self.my_role = ""
        self.alive = True
        self.running = True

        # 協調背景接收執行緒與主執行緒輸入狀態
        self.prompt_mode = "NONE"    # "LOBBY" | "WAITING" | "DESCRIBE" | "VOTE" | "POST_GAME"
        self.alive_players: list[int] = []
        self.state_event = threading.Event()
        self.print_lock = threading.Lock()

    def safe_print(self, text: str = "") -> None:
        with self.print_lock:
            print(text)

    def send_json(self, payload: dict) -> None:
        try:
            data = json.dumps(payload, ensure_ascii=False) + "\n"
            self.sock.sendall(data.encode("utf-8"))
        except OSError:
            self.running = False

    def display_leaderboard(self, leaderboard: list[dict]) -> None:
        self.safe_print("\n" + "=" * 42)
        self.safe_print("🏆 【誰是臥底 - 累積積分排行榜】")
        self.safe_print("=" * 42)
        if not leaderboard:
            self.safe_print("  目前尚無對戰紀錄，快進入房間搶下首勝吧！")
        else:
            self.safe_print(f"  {'名次':<4} {'玩家名稱':<12} {'積分':<6} {'勝場/總場'}")
            self.safe_print("-" * 42)
            for row in leaderboard:
                record = f"{row['wins']}/{row['games']}"
                self.safe_print(f"  #{row['rank']:<3} {row['name']:<12} {row['score']:<6} {record}")
        self.safe_print("=" * 42)

    def receive_loop(self) -> None:
        """背景執行緒：持續接收 Server 廣播與個人通知"""
        buffer = ""
        try:
            while self.running:
                chunk = self.sock.recv(4096).decode("utf-8")
                if not chunk:
                    self.safe_print("\n[系統] 與伺服器連線已中斷。")
                    self.running = False
                    self.state_event.set()
                    break

                buffer += chunk
                while "\n" in buffer:
                    line, buffer = buffer.split("\n", 1)
                    if not line.strip():
                        continue
                    msg = json.loads(line)
                    self.handle_message(msg)
        except (ConnectionResetError, OSError, json.JSONDecodeError):
            if self.running:
                self.safe_print("\n[系統] 連線異常中斷。")
            self.running = False
            self.state_event.set()

    def handle_message(self, msg: dict) -> None:
        mtype = msg.get("type")

        # 1. 大廳狀態（顯示房間外排行榜）
        if mtype == "LOBBY_STATE":
            self.location = "LOBBY"
            self.id_number = None
            self.seat_id = None
            self.display_leaderboard(msg.get("leaderboard", []))
            self.prompt_mode = "LOBBY"
            self.state_event.set()

        # 2. 滿房通知（超過 30 個房間上限時）
        elif mtype == "ROOM_FULL":
            self.safe_print(f"\n⚠️ 【無法進房】{msg.get('reason', '目前房間已滿！')}")
            self.prompt_mode = "LOBBY"
            self.state_event.set()

        # 3. 房間內成員名單與準備狀態更新
        elif mtype == "ROOM_UPDATE":
            self.location = "ROOM"
            self.id_number = msg.get("id_number")
            players = msg.get("players", [])

            for p in players:
                if p["name"] == self.name and not p["is_bot"]:
                    self.seat_id = p["seat_id"]
                    break

            self.safe_print(f"\n--- 🏠 房間 id_number: {self.id_number} 目前成員 ({len(players)}/12 人) ---")
            for p in players:
                tag = " [人機]" if p["is_bot"] else ""
                me_tag = " (你)" if p["seat_id"] == self.seat_id else ""
                status = "✅ 已準備" if p["ready"] else "⏳ 等待準備"
                self.safe_print(f"  #{p['seat_id']} {p['name']}{tag}{me_tag} -> {status}")

            me = next((p for p in players if p["seat_id"] == self.seat_id), None)
            if me and not me["ready"]:
                self.prompt_mode = "WAITING"
                self.state_event.set()

        # 4. 遊戲正式開始
        elif mtype == "GAME_START":
            self.alive = True
            self.safe_print("\n" + "*" * 42)
            self.safe_print(f"🎮 房間 id_number: {msg.get('id_number')} 全員準備完成，遊戲正式開始！")
            self.safe_print("*" * 42)

        # 5. 接收單獨發送的詞彙
        elif mtype == "ASSIGN_WORD":
            self.seat_id = msg["player_id"]
            self.my_word = msg["word"]
            self.my_role = msg.get("role", "")
            category = msg.get("category", "")
            self.safe_print(f"\n📩 【你的個人資訊】你的編號：#{self.seat_id}")
            self.safe_print(f"   題目分類：{category}")
            self.safe_print(f"   你的詞彙：【 {self.my_word} 】（請勿說出詞彙中的任何字！）")

        # 6. 輪到描述階段
        elif mtype == "REQUEST_DESCRIPTION":
            round_num = msg.get("round", 1)
            self.alive_players = msg.get("alive_players", [])
            self.safe_print(f"\n========== 第 {round_num} 回合：詞彙描述階段 ==========")
            if self.seat_id in self.alive_players:
                self.prompt_mode = "DESCRIBE"
                self.state_event.set()
            else:
                self.safe_print("👻 你已被淘汰，目前為觀戰模式，請等待其他玩家完成描述...")

        # 7. Server 端防洩題阻擋通知
        elif mtype == "DESCRIPTION_REJECTED":
            reason = msg.get("reason", "描述不合規定，請重新輸入！")
            self.safe_print(f"⚠️ 【防洩題攔截】{reason}")
            self.prompt_mode = "DESCRIBE"
            self.state_event.set()

        # 8. 接收全體玩家描述廣播
        elif mtype == "ALL_DESCRIPTIONS":
            self.safe_print("\n💬 【本回合全體玩家描述】")
            for item in msg.get("descriptions", []):
                self.safe_print(f"  #{item['seat_id']} {item['name']}：{item['text']}")

        # 9. 輪到同時投票階段
        elif mtype == "REQUEST_VOTE":
            self.alive_players = msg.get("alive_players", [])
            self.safe_print("\n🗳️ 【投票階段】請根據上方描述找出臥底！")
            if self.seat_id in self.alive_players:
                self.prompt_mode = "VOTE"
                self.state_event.set()
            else:
                self.safe_print("👻 你已被淘汰，請等待存活玩家投票...")

        # 10. 接收票型明細與淘汰結果
        elif mtype == "VOTE_RESULT":
            self.safe_print("\n📊 【本回合投票統計與票型明細】")
            for line in msg.get("ballots", []):
                self.safe_print(f"  {line}")

            elim = msg.get("eliminated")
            if elim:
                self.safe_print(f"💥 最高票淘汰：#{elim['seat_id']} {elim['name']}（真實身分：【{elim['role']}】）")
                if elim["seat_id"] == self.seat_id:
                    self.alive = False
                    self.safe_print("💀 你已被淘汰出局！")
            else:
                self.safe_print("⚖️ 本回合出現平票，無人淘汰，直接進入下一回合！")

        # 11. 遊戲結束與積分結算
        elif mtype == "GAME_OVER":
            winner = msg.get("winner", "")
            reason = msg.get("reason", "")
            self.safe_print("\n" + "=" * 42)
            self.safe_print(f"🎉 遊戲結束！【{winner}陣營】獲勝！")
            self.safe_print(f"📢 結算原因：{reason}")
            self.safe_print("-" * 42)
            self.safe_print("🔍 【全體玩家身分與詞彙揭曉】")
            for p in msg.get("reveal", []):
                self.safe_print(f"  #{p['seat_id']} {p['name']} -> 身分：【{p['role']}】 | 詞彙：【{p['word']}】")
            self.safe_print("=" * 42)

            self.display_leaderboard(msg.get("leaderboard", []))
            self.prompt_mode = "POST_GAME"
            self.state_event.set()

    def run(self) -> None:
        try:
            self.sock.connect((self.host, self.port))
        except OSError as e:
            print(f"[錯誤] 無法連線至伺服器 ({self.host}:{self.port})：{e}")
            return

        print("=== 歡迎來到多人連線推理遊戲《誰是臥底》 ===")
        while not self.name:
            self.name = input("請輸入你的玩家名稱：").strip()

        threading.Thread(target=self.receive_loop, daemon=True).start()

        # 送出登入封包（先進入房間外大廳）
        self.send_json({"type": "LOGIN", "name": self.name})

        while self.running:
            self.state_event.wait()
            if not self.running:
                break
            self.state_event.clear()

            mode = self.prompt_mode
            self.prompt_mode = "NONE"

            # 大廳（房間外）選單
            if mode == "LOBBY":
                while self.running:
                    choice = input("\n[大廳選單] 輸入 1 進入房間（自動配對） | 輸入 2 離開遊戲：").strip()
                    if choice == "1":
                        self.send_json({"type": "ENTER_ROOM"})
                        break
                    elif choice == "2":
                        self.running = False
                        break
                    else:
                        print("請輸入 1 或 2。")

            # 房間內等待準備
            elif mode == "WAITING":
                while self.running:
                    cmd = input("\n[房間內] 輸入 r 進行準備（滿 3 人且全員準備即開局）：").strip().lower()
                    if cmd == "r":
                        self.send_json({"type": "READY"})
                        print("已送出準備狀態，等待其他成員準備...")
                        break
                    else:
                        print("請輸入 r 完成準備。")

            # 輸入詞彙描述
            elif mode == "DESCRIBE":
                while self.running:
                    desc = input(f"\n請輸入對【{self.my_word}】的描述（不可包含詞彙字眼）：").strip()
                    if desc:
                        self.send_json({"type": "SUBMIT_DESCRIPTION", "text": desc})
                        print("已送出描述，等待其他玩家發言...")
                        break
                    print("描述不可為空白！")

            # 輸入投票對象編號
            elif mode == "VOTE":
                candidates = [pid for pid in self.alive_players if pid != self.seat_id]
                cand_display = [f"#{pid}" for pid in candidates]
                while self.running:
                    raw = input(f"\n請輸入你要投票淘汰的玩家編號 {cand_display}（輸入數字或 #數字 皆可）：").strip().lstrip("#")
                    if raw.isdigit() and int(raw) in candidates:
                        self.send_json({"type": "SUBMIT_VOTE", "target_id": int(raw)})
                        print(f"已投票給 #{raw}，等待其他玩家完成投票...")
                        break
                    print(f"編號無效！請從存活名單 {cand_display} 中選擇（不可投自己）。")

            # 賽後選擇：留房再來一局 或 退回大廳
            elif mode == "POST_GAME":
                while self.running:
                    choice = input("\n[賽後選單] 輸入 1 留在房間等待下一局 | 輸入 2 退回大廳（房間外）：").strip()
                    if choice == "1":
                        print("已留在房間內，等待新一局準備...")
                        self.prompt_mode = "WAITING"
                        self.state_event.set()
                        break
                    elif choice == "2":
                        self.send_json({"type": "LEAVE_ROOM"})
                        break
                    else:
                        print("請輸入 1 或 2。")

        self.sock.close()
        print("已離開遊戲，感謝遊玩！")


if __name__ == "__main__":
    client = UndercoverClient(SERVER_HOST, SERVER_PORT)
    client.run()