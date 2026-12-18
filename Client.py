import json
import socket
import threading
import tkinter as tk
from tkinter import messagebox, ttk

CATEGORIES = [
    "隨機全分類", "國家", "夜市小吃", "動物", "大學", "生活用品",
    "職業", "縣市", "交通", "娛樂活動", "店家", "飲料", "自然現象",
]


class UndercoverClient:
    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        self.root.title("🕵️ 誰是臥底 - 連線對戰版")
        self.root.geometry("860x660")
        self.root.configure(bg="#1e222d")

        self.sock: socket.socket | None = None
        self.my_id: int = 0
        self.room_id: str = ""
        self.is_host: bool = False
        self.my_word: str = ""
        self.players: list[dict] = []

        self.build_login_ui()

    def clear_window(self) -> None:
        for widget in self.root.winfo_children():
            widget.destroy()

    def send_json(self, payload: dict) -> None:
        if not self.sock:
            return
        try:
            data = json.dumps(payload, ensure_ascii=False) + "\n"
            self.sock.sendall(data.encode("utf-8"))
        except OSError:
            messagebox.showerror("連線錯誤", "與伺服器斷開連線！")

    def connect_server(self, host: str, port: int) -> bool:
        if self.sock:
            return True
        try:
            self.sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            self.sock.connect((host, port))
            threading.Thread(target=self.receive_loop, daemon=True).start()
            return True
        except OSError as e:
            self.sock = None
            messagebox.showerror("連線失敗", f"無法連線至伺服器 {host}:{port}\n{e}")
            return False

    # ==========================================
    # 1. 大廳登入與建房/加房畫面
    # ==========================================
    def build_login_ui(self) -> None:
        self.clear_window()
        frame = tk.Frame(self.root, bg="#1e222d")
        frame.pack(expand=True)

        tk.Label(frame, text="🕵️ 誰是臥底 Online", font=("Microsoft JhengHei", 24, "bold"), fg="#f5b041", bg="#1e222d").pack(pady=15)

        form = tk.Frame(frame, bg="#282d3c", padx=30, pady=25)
        form.pack()

        tk.Label(form, text="伺服器 IP：", font=("Microsoft JhengHei", 11), fg="#ecf0f1", bg="#282d3c").grid(row=0, column=0, sticky="e", pady=6)
        self.host_var = tk.StringVar(value="127.0.0.1")
        tk.Entry(form, textvariable=self.host_var, font=("Microsoft JhengHei", 11), width=20).grid(row=0, column=1, pady=6)

        tk.Label(form, text="玩家暱稱：", font=("Microsoft JhengHei", 11), fg="#ecf0f1", bg="#282d3c").grid(row=1, column=0, sticky="e", pady=6)
        self.name_var = tk.StringVar(value="戰神")
        tk.Entry(form, textvariable=self.name_var, font=("Microsoft JhengHei", 11), width=20).grid(row=1, column=1, pady=6)

        tk.Label(form, text="題庫分類：", font=("Microsoft JhengHei", 11), fg="#ecf0f1", bg="#282d3c").grid(row=2, column=0, sticky="e", pady=6)
        self.cat_var = tk.StringVar(value="隨機全分類")
        ttk.Combobox(form, textvariable=self.cat_var, values=CATEGORIES, state="readonly", width=18).grid(row=2, column=1, pady=6)

        tk.Label(form, text="房間上限：", font=("Microsoft JhengHei", 11), fg="#ecf0f1", bg="#282d3c").grid(row=3, column=0, sticky="e", pady=6)
        self.max_var = tk.IntVar(value=5)
        tk.Spinbox(form, from_=3, to=12, textvariable=self.max_var, width=18).grid(row=3, column=1, pady=6)

        tk.Button(
            form, text="🏠 建立新房間", font=("Microsoft JhengHei", 11, "bold"),
            bg="#27ae60", fg="white", width=22, command=self.on_create_room
        ).grid(row=4, column=0, columnspan=2, pady=(15, 8))

        sep = tk.Frame(form, height=2, bg="#3e465c")
        sep.grid(row=5, column=0, columnspan=2, sticky="ew", pady=10)

        tk.Label(form, text="輸入房號：", font=("Microsoft JhengHei", 11), fg="#ecf0f1", bg="#282d3c").grid(row=6, column=0, sticky="e", pady=6)
        self.room_var = tk.StringVar()
        tk.Entry(form, textvariable=self.room_var, font=("Microsoft JhengHei", 11), width=20).grid(row=6, column=1, pady=6)

        tk.Button(
            form, text="🚪 加入現有房間", font=("Microsoft JhengHei", 11, "bold"),
            bg="#2980b9", fg="white", width=22, command=self.on_join_room
        ).grid(row=7, column=0, columnspan=2, pady=(10, 5))

    def on_create_room(self) -> None:
        if not self.connect_server(self.host_var.get().strip(), 8888):
            return
        self.send_json({
            "type": "CREATE_ROOM",
            "name": self.name_var.get().strip(),
            "max_players": self.max_var.get(),
            "category": self.cat_var.get(),
        })

    def on_join_room(self) -> None:
        rid = self.room_var.get().strip()
        if not rid:
            messagebox.showwarning("提示", "請先輸入 4 位數房號！")
            return
        if not self.connect_server(self.host_var.get().strip(), 8888):
            return
        self.send_json({
            "type": "JOIN_ROOM",
            "room_id": rid,
            "name": self.name_var.get().strip(),
        })

    # ==========================================
    # 2. 遊戲主畫面
    # ==========================================
    def build_game_ui(self) -> None:
        self.clear_window()

        top_bar = tk.Frame(self.root, bg="#282d3c", pady=10, padx=15)
        top_bar.pack(fill="x")

        self.header_label = tk.Label(
            top_bar, text=f"房號：{self.room_id} | 座位：{self.my_id}號",
            font=("Microsoft JhengHei", 13, "bold"), fg="#f5b041", bg="#282d3c"
        )
        self.header_label.pack(side="left")

        self.word_label = tk.Label(
            top_bar, text="我的題目：【等待發牌】",
            font=("Microsoft JhengHei", 14, "bold"), fg="#2ecc71", bg="#282d3c"
        )
        self.word_label.pack(side="right")

        main_area = tk.Frame(self.root, bg="#1e222d", padx=15, pady=10)
        main_area.pack(fill="both", expand=True)

        # 左側玩家列表
        left_panel = tk.Frame(main_area, bg="#282d3c", width=230, padx=10, pady=10)
        left_panel.pack(side="left", fill="y", padx=(0, 10))
        left_panel.pack_propagate(False)

        tk.Label(left_panel, text="👥 房間玩家列表", font=("Microsoft JhengHei", 12, "bold"), fg="#ecf0f1", bg="#282d3c").pack(pady=(0, 8))
        self.players_listbox = tk.Listbox(left_panel, font=("Microsoft JhengHei", 11), bg="#1e222d", fg="#ecf0f1", height=16, bd=0)
        self.players_listbox.pack(fill="both", expand=True)

        if self.is_host:
            self.fill_bot_btn = tk.Button(
                left_panel, text="🤖 一鍵補滿 AI 人機", font=("Microsoft JhengHei", 10, "bold"),
                bg="#8e44ad", fg="white", command=lambda: self.send_json({"type": "FILL_BOTS"})
            )
            self.fill_bot_btn.pack(fill="x", pady=(8, 4))

            self.start_btn = tk.Button(
                left_panel, text="▶️ 開始遊戲", font=("Microsoft JhengHei", 11, "bold"),
                bg="#27ae60", fg="white", command=lambda: self.send_json({"type": "START_GAME"})
            )
            self.start_btn.pack(fill="x", pady=4)

        # 右側對局紀錄與互動區
        right_panel = tk.Frame(main_area, bg="#282d3c", padx=12, pady=10)
        right_panel.pack(side="right", fill="both", expand=True)

        self.status_banner = tk.Label(
            right_panel, text="等待房主開始遊戲...", font=("Microsoft JhengHei", 12, "bold"),
            fg="#3498db", bg="#1e222d", pady=8
        )
        self.status_banner.pack(fill="x", pady=(0, 8))

        self.log_text = tk.Text(
            right_panel, font=("Microsoft JhengHei", 11), bg="#1e222d", fg="#ecf0f1",
            state="disabled", wrap="word", bd=0, padx=10, pady=10
        )
        self.log_text.pack(fill="both", expand=True)

        # 描述輸入區
        input_frame = tk.Frame(right_panel, bg="#282d3c", pady=8)
        input_frame.pack(fill="x")

        self.desc_entry = tk.Entry(input_frame, font=("Microsoft JhengHei", 11), state="disabled")
        self.desc_entry.pack(side="left", fill="x", expand=True, padx=(0, 8))
        self.desc_entry.bind("<Return>", lambda e: self.submit_description())

        self.desc_btn = tk.Button(
            input_frame, text="送出描述", font=("Microsoft JhengHei", 10, "bold"),
            bg="#e67e22", fg="white", state="disabled", command=self.submit_description
        )
        self.desc_btn.pack(side="right")

        # 投票按鈕區
        self.vote_frame = tk.Frame(right_panel, bg="#282d3c", pady=4)
        self.vote_frame.pack(fill="x")

    def append_log(self, text: str) -> None:
        self.log_text.configure(state="normal")
        self.log_text.insert("end", text + "\n")
        self.log_text.see("end")
        self.log_text.configure(state="disabled")

    def submit_description(self) -> None:
        text = self.desc_entry.get().strip()
        if not text:
            return
        self.send_json({"type": "SUBMIT_DESCRIPTION", "text": text})
        self.desc_entry.delete(0, "end")
        self.desc_entry.configure(state="disabled")
        self.desc_btn.configure(state="disabled")

    def submit_vote(self, target_id: int) -> None:
        self.send_json({"type": "SUBMIT_VOTE", "target_id": target_id})
        for w in self.vote_frame.winfo_children():
            w.destroy()
        self.status_banner.configure(text=f"✅ 已投票給 {target_id}號，等待其他玩家投票...", fg="#2ecc71")

    def render_vote_buttons(self, candidates: list[int]) -> None:
        for w in self.vote_frame.winfo_children():
            w.destroy()
        tk.Label(self.vote_frame, text="🗳️ 點擊投票淘汰：", font=("Microsoft JhengHei", 10, "bold"), fg="#f1c40f", bg="#282d3c").pack(side="left", padx=(0, 6))
        name_map = {p["id"]: p["name"] for p in self.players}
        for cid in candidates:
            if cid == self.my_id:
                continue
            btn = tk.Button(
                self.vote_frame, text=f"{cid}號 {name_map.get(cid, '')}",
                font=("Microsoft JhengHei", 10, "bold"), bg="#c0392b", fg="white",
                command=lambda target=cid: self.submit_vote(target)
            )
            btn.pack(side="left", padx=3)

    # ==========================================
    # 3. 接收伺服器事件並更新畫面
    # ==========================================
    def receive_loop(self) -> None:
        buffer = ""
        try:
            while self.sock:
                chunk = self.sock.recv(4096).decode("utf-8")
                if not chunk:
                    break
                buffer += chunk
                while "\n" in buffer:
                    line, buffer = buffer.split("\n", 1)
                    if not line.strip():
                        continue
                    msg = json.loads(line)
                    self.root.after(0, self.handle_server_message, msg)
        except OSError:
            pass

    def handle_server_message(self, msg: dict) -> None:
        mtype = msg.get("type")

        if mtype == "ERROR":
            messagebox.showwarning("提示", msg.get("message", "發生錯誤"))

        elif mtype == "ROOM_JOINED":
            self.room_id = msg["room_id"]
            self.my_id = msg["player_id"]
            self.is_host = msg["is_host"]
            self.build_game_ui()
            self.append_log(f"🎉 成功進入房間 {self.room_id}，你的座位是 {self.my_id} 號！")

        elif mtype == "ROOM_UPDATE":
            self.players = msg["players"]
            self.header_label.configure(
                text=f"房號：{msg['room_id']} | 分類：{msg['category']} | 人數：{len(self.players)}/{msg['max_players']}"
            )
            self.players_listbox.delete(0, "end")
            for p in self.players:
                status_icon = "🟢" if p["alive"] else "💀"
                tag = " [房主]" if p["is_host"] else (" [AI]" if p["is_bot"] else "")
                me_tag = " (我)" if p["id"] == self.my_id else ""
                self.players_listbox.insert("end", f"{status_icon} {p['id']}號 {p['name']}{tag}{me_tag}")

        elif mtype == "ASSIGN_WORD":
            self.my_word = msg["word"]
            self.word_label.configure(text=f"我的題目：【{self.my_word}】（分類：{msg['category']}）")
            self.append_log("\n" + "=" * 42)
            self.append_log(f"🎮 遊戲開始！題目分類：【{msg['category']}】｜你的詞語是：【{self.my_word}】")
            self.append_log("💡 規則提示：描述中可包含題目裡的單字，但不能直接打出完整題目！")
            self.append_log("=" * 42)

        elif mtype == "REQUEST_DESCRIPTION":
            rnd = msg["round"]
            is_pk = msg.get("is_pk", False)
            speakers = msg.get("speakers", [])
            if self.my_id in speakers:
                label_prefix = "⚖️【平票加賽】" if is_pk else f"🗣️【第 {rnd} 回合】"
                self.status_banner.configure(text=f"{label_prefix} 輪到你輸入描述（不可出現完整題目）！", fg="#f39c12")
                self.desc_entry.configure(state="normal")
                self.desc_btn.configure(state="normal")
                self.desc_entry.focus_set()
            else:
                self.status_banner.configure(text=f"⏳ 等待平票玩家 {speakers} 進行加賽描述...", fg="#95a5a6")
                self.desc_entry.configure(state="disabled")
                self.desc_btn.configure(state="disabled")

        elif mtype == "DESCRIPTION_REJECTED":
            messagebox.showwarning("防洩題提醒", msg.get("message", "描述不合規定，請重新輸入！"))
            self.desc_entry.configure(state="normal")
            self.desc_btn.configure(state="normal")
            self.desc_entry.focus_set()

        elif mtype == "ALL_DESCRIPTIONS":
            is_pk = msg.get("is_pk", False)
            title = f"⚖️ 第 {msg['round']} 回合【平票再描述】發言總覽：" if is_pk else f"📝 第 {msg['round']} 回合全體描述總覽："
            self.append_log("\n" + title)
            for item in msg["descriptions"]:
                self.append_log(f"  ▪ {item['player_id']}號 ({item['name']})：{item['text']}")

        elif mtype == "TIE_BREAKER":
            self.append_log("\n" + msg["message"])

        elif mtype == "REQUEST_VOTE":
            voters = msg.get("voters", [])
            candidates = msg.get("candidates", [])
            is_pk = msg.get("is_pk", False)
            if self.my_id in voters:
                banner_txt = "⚖️【平票決選投票】請從平票玩家中選出淘汰者！" if is_pk else "🗳️【投票階段】請選擇你要投票淘汰的玩家！"
                self.status_banner.configure(text=banner_txt, fg="#e74c3c")
                self.render_vote_buttons(candidates)
            else:
                self.status_banner.configure(text="⚖️ 你是平票當事人，請等待其餘玩家投票決選...", fg="#95a5a6")
                for w in self.vote_frame.winfo_children():
                    w.destroy()

        elif mtype == "VOTE_RESULT":
            self.append_log("\n" + msg["message"])
            for w in self.vote_frame.winfo_children():
                w.destroy()

        elif mtype == "GAME_OVER":
            win_txt = "🎉 平民陣營勝利！" if msg["winner"] == "CIVILIAN" else "😈 臥底陣營勝利！"
            self.status_banner.configure(text=f"🏆 遊戲結束！{win_txt}", fg="#f1c40f")
            self.append_log("\n" + "★" * 22)
            self.append_log(f"🏆 {win_txt}")
            self.append_log(f"📌 平民詞：【{msg['civilian_word']}】｜臥底詞：【{msg['undercover_word']}】")
            for p in msg["players"]:
                role_zh = "臥底" if p["role"] == "UNDERCOVER" else "平民"
                res_zh = "勝" if p["won"] else "敗"
                self.append_log(f"  • {p['id']}號 {p['name']}：[{role_zh}] 詞語「{p['word']}」({res_zh})")
            self.append_log("★" * 22)


if __name__ == "__main__":
    root = tk.Tk()
    app = UndercoverClient(root)
    root.mainloop()