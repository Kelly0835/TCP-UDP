import json
import queue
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
        self.location = "LOBBY"          # "LOBBY" | "ROOM" | "PLAYING" | "POST_GAME"
        self.id_number = None            # 隨機房間號 id_number
        self.seat_id = None              # 玩家房內編號 (#1 ~ #12)
        self.host_seat_id = 1            # 房主編號
        self.target_players = None       # 房主設定的本局目標人數
        self.current_player_count = 1    # 目前房內人數

        self.host_config_queued = False
        self.ready_queued = False
        self.waiting_for_ready = False

        self.my_word = ""
        self.my_role = ""
        self.alive = True
        self.running = True

        self.alive_players: list[int] = []
        self.prompt_queue: queue.Queue[str] = queue.Queue()
        self.print_lock = threading.Lock()

    def safe_print(self, text: str = "", end: str = "\n") -> None:
        with self.print_lock:
            print(text, end=end, flush=True)

    def send_json(self, payload: dict) -> None:
        try:
            data = json.dumps(payload, ensure_ascii=False) + "\n"
            self.sock.sendall(data.encode("utf-8"))
        except OSError:
            self.running = False
            self.prompt_queue.put("EXIT")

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
                    self.prompt_queue.put("EXIT")
                    break

                buffer += chunk
                while "\n" in buffer:
                    line, buffer = buffer.split("\n", 1)
                    if not line.strip():
                        continue
                    msg = json.loads(line)
                    self.handle_message(msg)
        except Exception as e:
            if self.running:
                self.safe_print(f"\n[系統] 連線異常中斷：{e}")
            self.running = False
            self.prompt_queue.put("EXIT")

    def handle_message(self, msg: dict) -> None:
        mtype = msg.get("type")

        # 1. 大廳狀態（顯示房間外排行榜）
        if mtype == "LOBBY_STATE":
            self.location = "LOBBY"
            self.id_number = None
            self.seat_id = None
            self.target_players = None
            self.host_config_queued = False
            self.ready_queued = False
            self.waiting_for_ready = False
            self.display_leaderboard(msg.get("leaderboard", []))
            self.prompt_queue.put("LOBBY")

        # 2. 滿房或搜尋進房失敗通知
        elif mtype in ("ROOM_FULL", "JOIN_ROOM_FAILED"):
            self.safe_print(f"\n⚠️ 【無法進房】{msg.get('reason', '進房失敗！')}")
            self.prompt_queue.put("LOBBY")

        # 3. 房間內成員名單、房主與準備狀態更新
        elif mtype == "ROOM_UPDATE":
            if self.location == "POST_GAME":
                return

            self.location = "ROOM"
            self.id_number = msg.get("id_number")
            self.host_seat_id = msg.get("host_seat_id", 1)
            self.target_players = msg.get("target_players")
            players = msg.get("players", [])
            self.current_player_count = len(players)

            for p in players:
                if p["name"] == self.name and not p["is_bot"]:
                    self.seat_id = p["seat_id"]
                    break

            target_display = f"{self.target_players} 人" if self.target_players is not None else "房主設定中"
            self.safe_print(f"\n--- 🏠 房間 id_number: {self.id_number} 成員 ({len(players)}/{target_display}) ---")
            for p in players:
                host_tag = " 👑[房主]" if p.get("is_host") else ""
                bot_tag = " [人機]" if p["is_bot"] else ""
                me_tag = " (你)" if p["seat_id"] == self.seat_id else ""
                if p.get("in_post_game"):
                    status = "🤔 賽後決定中"
                elif p["ready"]:
                    status = "✅ 已準備"
                else:
                    status = "⏳ 等待準備"
                self.safe_print(f"  #{p['seat_id']} {p['name']}{host_tag}{bot_tag}{me_tag} -> {status}")

            me = next((p for p in players if p["seat_id"] == self.seat_id), None)

            # 若自己是房主且尚未設定本局進行人數
            if self.seat_id == self.host_seat_id and self.target_players is None:
                if not self.host_config_queued:
                    self.host_config_queued = True
                    self.prompt_queue.put("HOST_CONFIG")
                return

            # 若自己已決定留房且尚未準備
            if me and not me.get("in_post_game") and not me["ready"]:
                if not self.ready_queued:
                    self.ready_queued = True
                    self.waiting_for_ready = True
                    self.prompt_queue.put("WAITING")
                elif self.waiting_for_ready:
                    # 當有其他人加入、留房或按下準備、而自己還沒準備時，重複顯示準備提示用語
                    t_str = f"需滿 {self.target_players} 人" if self.target_players else "等待房主設定人數"
                    self.safe_print(f"\n[房間內] 輸入 r 進行準備（{t_str}且全員準備即開局）：", end="")

        # 4. 遊戲正式開始
        elif mtype == "GAME_START":
            self.location = "PLAYING"
            self.alive = True
            self.host_config_queued = False
            self.ready_queued = False
            self.waiting_for_ready = False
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
                self.prompt_queue.put("DESCRIBE")
            else:
                self.safe_print("👻 你已被淘汰，目前為觀戰模式，請等待其他玩家完成描述...")

        # 7. Server 端防洩題阻擋通知
        elif mtype == "DESCRIPTION_REJECTED":
            reason = msg.get("reason", "描述不合規定，請重新輸入！")
            self.safe_print(f"\n⚠️ 【防洩題攔截】{reason}")
            self.prompt_queue.put("DESCRIBE")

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
                self.prompt_queue.put("VOTE")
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
            self.location = "POST_GAME"
            self.host_config_queued = False
            self.ready_queued = False
            self.waiting_for_ready = False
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
            self.prompt_queue.put("POST_GAME")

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
        self.send_json({"type": "LOGIN", "name": self.name})

        try:
            while self.running:
                mode = self.prompt_queue.get()
                if mode == "EXIT" or not self.running:
                    break

                # 大廳（房間外）選單
                if mode == "LOBBY":
                    while self.running:
                        print("\n=== [遊戲大廳選單] ===")
                        print("1. 伺服器自動安排房間（快速配對 / 開新房）")
                        print("2. 搜尋房間號加入（輸入三位數 id_number）")
                        print("3. 離開遊戲")
                        choice = input("請選擇功能 (輸入 1、2 或 3): ").strip()

                        if choice == "1":
                            self.send_json({"type": "ENTER_ROOM"})
                            break
                        elif choice == "2":
                            target_id = input("請輸入要加入的房間號 id_number (例: 482): ").strip()
                            if target_id.isdigit() and len(target_id) == 3:
                                self.send_json({"type": "JOIN_ROOM_BY_ID", "id_number": target_id})
                                break
                            else:
                                print("房號格式錯誤！請輸入三位數數字（100～999）。")
                        elif choice == "3":
                            self.running = False
                            break
                        else:
                            print("請輸入 1、2 或 3。")

                # 房主設定本局進行遊戲人數
                elif mode == "HOST_CONFIG":
                    while self.running:
                        min_allowed = max(3, self.current_player_count)
                        raw = input(f"\n👑 [房主設定] 請輸入本局進行遊戲的總人數（{min_allowed}～12 人）：").strip()
                        if raw.isdigit() and min_allowed <= int(raw) <= 12:
                            self.send_json({"type": "SET_TARGET_PLAYERS", "count": int(raw)})
                            break
                        print(f"人數無效！請輸入 {min_allowed} 到 12 之間的整數。")

                # 房間內等待準備
                elif mode == "WAITING":
                    while self.running:
                        t_str = f"需滿 {self.target_players} 人" if self.target_players else "等待房主設定人數"
                        cmd = input(f"\n[房間內] 輸入 r 進行準備（{t_str}且全員準備即開局）：").strip().lower()
                        if cmd == "r":
                            self.waiting_for_ready = False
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
                            self.location = "ROOM"
                            self.host_config_queued = False
                            self.ready_queued = False
                            self.waiting_for_ready = False
                            self.send_json({"type": "STAY_ROOM"})
                            break
                        elif choice == "2":
                            self.send_json({"type": "LEAVE_ROOM"})
                            break
                        else:
                            print("請輸入 1 或 2。")
        except KeyboardInterrupt:
            pass
        finally:
            self.sock.close()
            print("已離開遊戲，感謝遊玩！")


if __name__ == "__main__":
    client = UndercoverClient(SERVER_HOST, SERVER_PORT)
    client.run()