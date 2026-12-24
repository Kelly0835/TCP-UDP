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
        self.root.geometry("920x700")
        self.root.configure(bg="#1e222d")

        self.sock: socket.socket | None = None
        self.my_id: int = 0
        self.room_id: str = ""
        self.is_host: bool = False
        self.my_ready: bool = False
        self.my_word: str = ""
        self.players: list[dict] = []
        self.vote_candidates: list[int] = []
        self.ready_dialog_open: bool = False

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

    def connect_server(self, host: str, port: int = 8888) -> bool:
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
    # 1. 大廳登入畫面（建房 / 隨機進入 / 搜尋房間 + 即時排行榜）
    # ==========================================
    def build_login_ui(self) -> None:
        self.clear_window()
        container = tk.Frame(self.root, bg="#1e222d")
        container.pack(expand=True, fill="both", padx=30, pady=20)

        tk.Label(
            container, text="🕵️ 誰是臥底 Online",
            font=("Microsoft JhengHei", 24, "bold"), fg="#f5b041", bg="#1e222d"
        ).pack(pady=(0, 15))

        content = tk.Frame(container, bg="#1e222d")
        content.pack(expand=True)

        # 左側：登入與進房表單
        form = tk.Frame(content, bg="#282d3c", padx=28, pady=20)
        form.pack(side="left", padx=(0, 20), anchor="n")

        tk.Label(form, text="伺服器 IP：", font=("Microsoft JhengHei", 11), fg="#ecf0f1", bg="#282d3c").grid(row=0, column=0, sticky="e", pady=6)
        self.host_var = tk.StringVar(value="127.0.0.1")
        tk.Entry(form, textvariable=self.host_var, font=("Microsoft JhengHei", 11), width=22).grid(row=0, column=1, pady=6)

        tk.Label(form, text="玩家暱稱：", font=("Microsoft JhengHei", 11), fg="#ecf0f1", bg="#282d3c").grid(row=1, column=0, sticky="e", pady=6)
        self.name_var = tk.StringVar(value="玩家1")
        tk.Entry(form, textvariable=self.name_var, font=("Microsoft JhengHei", 11), width=22).grid(row=1, column=1, pady=6)

        tk.Label(form, text="題庫分類：", font=("Microsoft JhengHei", 11), fg="#ecf0f1", bg="#282d3c").grid(row=2, column=0, sticky="e", pady=6)
        self.cat_var = tk.StringVar(value="隨機全分類")
        ttk.Combobox(form, textvariable=self.cat_var, values=CATEGORIES, state="readonly", width=20).grid(row=2, column=1, pady=6)

        tk.Label(form, text="遊戲人數上限：", font=("Microsoft JhengHei", 11), fg="#ecf0f1", bg="#282d3c").grid(row=3, column=0, sticky="e", pady=6)
        self.max_var = tk.IntVar(value=5)
        tk.Spinbox(form, from_=3, to=12, textvariable=self.max_var, width=20).grid(row=3, column=1, pady=6)

        tk.Button(
            form, text="🏠 建立新房間（成為房主）", font=("Microsoft JhengHei", 11, "bold"),
            bg="#27ae60", fg="white", width=26, command=self.on_create_room
        ).grid(row=4, column=0, columnspan=2, pady=(14, 6))

        tk.Button(
            form, text="🎲 隨機快速進入房間", font=("Microsoft JhengHei", 11, "bold"),
            bg="#8e44ad", fg="white", width=26, command=self.on_random_join
        ).grid(row=5, column=0, columnspan=2, pady=6)

        sep = tk.Frame(form, height=2, bg="#3e465c")
        sep.grid(row=6, column=0, columnspan=2, sticky="ew", pady=12)

        tk.Label(form, text="搜尋房號：", font=("Microsoft JhengHei", 11), fg="#ecf0f1", bg="#282d3c").grid(row=7, column=0, sticky="e", pady=6)
        self.room_var = tk.StringVar()
        tk.Entry(form, textvariable=self.room_var, font=("Microsoft JhengHei", 11), width=22).grid(row=7, column=1, pady=6)

        btn_row = tk.Frame(form, bg="#282d3c")
        btn_row.grid(row=8, column=0, columnspan=2, pady=(10, 4))

        tk.Button(
            btn_row, text="🔍 搜尋房間資訊", font=("Microsoft JhengHei", 10, "bold"),
            bg="#16a085", fg="white", width=13, command=self.on_search_room
        ).pack(side="left", padx=4)

        tk.Button(
            btn_row, text="🚪 直接加入房間", font=("Microsoft JhengHei", 10, "bold"),
            bg="#2980b9", fg="white", width=13, command=self.on_join_room
        ).pack(side="left", padx=4)

        # 右側：大廳累積積分排行榜
        lb_frame = tk.Frame(content, bg="#282d3c", padx=20, pady=20)
        lb_frame.pack(side="right", anchor="n", fill="y")

        tk.Label(
            lb_frame, text="🏆 大廳累積積分排行榜",
            font=("Microsoft JhengHei", 13, "bold"), fg="#f1c40f", bg="#282d3c"
        ).pack(pady=(0, 4))

        tk.Label(
            lb_frame, text="（臥底獲勝 +3 分｜平民獲勝 +1 分）",
            font=("Microsoft JhengHei", 9), fg="#bdc3c7", bg="#282d3c"
        ).pack(pady=(0, 8))

        self.lb_listbox = tk.Listbox(
            lb_frame, font=("Microsoft JhengHei", 10),
            bg="#1e222d", fg="#ecf0f1", width=32, height=13, bd=0
        )
        self.lb_listbox.pack(fill="both", expand=True)

        tk.Button(
            lb_frame, text="🔄 刷新排行榜", font=("Microsoft JhengHei", 10, "bold"),
            bg="#e67e22", fg="white", command=self.on_refresh_leaderboard
        ).pack(fill="x", pady=(10, 0))

        # 若已經連線過，回到大廳時自動抓取最新排行
        if self.sock:
            self.send_json({"type": "GET_LEADERBOARD"})

    def on_refresh_leaderboard(self) -> None:
        if not self.connect_server(self.host_var.get().strip()):
            return
        self.send_json({"type": "GET_LEADERBOARD"})

    def on_create_room(self) -> None:
        if not self.connect_server(self.host_var.get().strip()):
            return
        self.send_json({
            "type": "CREATE_ROOM",
            "name": self.name_var.get().strip(),
            "max_players": self.max_var.get(),
            "category": self.cat_var.get(),
        })

    def on_random_join(self) -> None:
        if not self.connect_server(self.host_var.get().strip()):
            return
        self.send_json({
            "type": "RANDOM_JOIN",
            "name": self.name_var.get().strip(),
        })

    def on_search_room(self) -> None:
        rid = self.room_var.get().strip()
        if not rid:
            messagebox.showwarning("提示", "請輸入要搜尋的房號！")
            return
        if not self.connect_server(self.host_var.get().strip()):
            return
        self.send_json({"type": "SEARCH_ROOM", "room_id": rid})

    def on_join_room(self) -> None:
        rid = self.room_var.get().strip()
        if not rid:
            messagebox.showwarning("提示", "請輸入要加入的房號！")
            return
        if not self.connect_server(self.host_var.get().strip()):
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
            font=("Microsoft JhengHei", 12, "bold"), fg="#f5b041", bg="#282d3c"
        )
        self.header_label.pack(side="left")

        self.word_label = tk.Label(
            top_bar, text="我的題目：【等待發牌】",
            font=("Microsoft JhengHei", 13, "bold"), fg="#2ecc71", bg="#282d3c"
        )
        self.word_label.pack(side="right")

        main_area = tk.Frame(self.root, bg="#1e222d", padx=15, pady=10)
        main_area.pack(fill="both", expand=True)

        left_panel = tk.Frame(main_area, bg="#282d3c", width=265, padx=10, pady=10)
        left_panel.pack(side="left", fill="y", padx=(0, 10))
        left_panel.pack_propagate(False)

        tk.Label(left_panel, text="👥 房間玩家與準備狀態", font=("Microsoft JhengHei", 11, "bold"), fg="#ecf0f1", bg="#282d3c").pack(pady=(0, 6))
        self.players_listbox = tk.Listbox(left_panel, font=("Microsoft JhengHei", 10), bg="#1e222d", fg="#ecf0f1", height=12, bd=0)
        self.players_listbox.pack(fill="both", expand=True)

        self.ready_btn = tk.Button(
            left_panel, text="✋ 點擊準備", font=("Microsoft JhengHei", 11, "bold"),
            bg="#e67e22", fg="white", command=self.on_toggle_ready
        )
        self.ready_btn.pack(fill="x", pady=(8, 6))

        self.host_panel = tk.LabelFrame(
            left_panel, text="👑 房主管理（隨時可改設定）",
            font=("Microsoft JhengHei", 9, "bold"), fg="#f5b041", bg="#282d3c", padx=8, pady=8
        )
        if self.is_host:
            self.host_panel.pack(fill="x", pady=(4, 0))

        row1 = tk.Frame(self.host_panel, bg="#282d3c")
        row1.pack(fill="x", pady=2)
        tk.Label(row1, text="人數上限：", font=("Microsoft JhengHei", 9), fg="#ecf0f1", bg="#282d3c").pack(side="left")
        self.room_max_spin = tk.Spinbox(row1, from_=3, to=12, width=6)
        self.room_max_spin.delete(0, "end")
        self.room_max_spin.insert(0, str(self.max_var.get()))
        self.room_max_spin.pack(side="right")

        row2 = tk.Frame(self.host_panel, bg="#282d3c")
        row2.pack(fill="x", pady=4)
        tk.Label(row2, text="題庫分類：", font=("Microsoft JhengHei", 9), fg="#ecf0f1", bg="#282d3c").pack(side="left")
        self.room_cat_combo = ttk.Combobox(row2, values=CATEGORIES, state="readonly", width=11)
        self.room_cat_combo.set(self.cat_var.get())
        self.room_cat_combo.pack(side="right")

        tk.Button(
            self.host_panel, text="💾 套用人數與分類修改", font=("Microsoft JhengHei", 9, "bold"),
            bg="#2980b9", fg="white", command=self.on_apply_room_settings
        ).pack(fill="x", pady=(4, 4))

        self.start_btn = tk.Button(
            self.host_panel, text="▶️ 開始遊戲", font=("Microsoft JhengHei", 10, "bold"),
            bg="#27ae60", fg="white", command=lambda: self.send_json({"type": "START_GAME"})
        )
        self.start_btn.pack(fill="x", pady=(4, 0))

        right_panel = tk.Frame(main_area, bg="#282d3c", padx=12, pady=10)
        right_panel.pack(side="right", fill="both", expand=True)

        self.status_banner = tk.Label(
            right_panel, text="⚠️ 請先點擊左側【點擊準備】按鈕！",
            font=("Microsoft JhengHei", 12, "bold"), fg="#f39c12", bg="#1e222d", pady=8
        )
        self.status_banner.pack(fill="x", pady=(0, 8))

        self.log_text = tk.Text(
            right_panel, font=("Microsoft JhengHei", 11), bg="#1e222d", fg="#ecf0f1",
            state="disabled", wrap="word", bd=0, padx=10, pady=10
        )
        self.log_text.pack(fill="both", expand=True)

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

        self.vote_frame = tk.Frame(right_panel, bg="#282d3c", pady=4)
        self.vote_frame.pack(fill="x")

    def on_toggle_ready(self) -> None:
        self.send_json({"type": "TOGGLE_READY"})

    def on_leave_room(self) -> None:
        self.send_json({"type": "LEAVE_ROOM"})

    def on_apply_room_settings(self) -> None:
        try:
            new_max = int(self.room_max_spin.get())
        except ValueError:
            messagebox.showwarning("提示", "請輸入有效的數字人數！")
            return
        self.send_json({
            "type": "UPDATE_ROOM_SETTINGS",
            "max_players": new_max,
            "category": self.room_cat_combo.get(),
        })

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

    def submit_vote_by_number(self) -> None:
        raw = self.vote_entry.get().strip()
        if not raw.isdigit():
            messagebox.showwarning("輸入錯誤", "請輸入有效的玩家座號數字！")
            return

        target_id = int(raw)
        if target_id == self.my_id:
            messagebox.showwarning("無效目標", "不能投票給自己，請輸入其他候選人的數字座號！")
            return
        if target_id not in self.vote_candidates:
            valid_list = "、".join(str(cid) for cid in self.vote_candidates if cid != self.my_id)
            messagebox.showwarning("無效目標", f"請從可投票的座號中選擇：{valid_list}")
            return

        self.send_json({"type": "SUBMIT_VOTE", "target_id": target_id})
        for w in self.vote_frame.winfo_children():
            w.destroy()
        self.status_banner.configure(text=f"✅ 已投票給 {target_id}號，等待其他玩家投票...", fg="#2ecc71")

    def render_vote_input(self, candidates: list[int]) -> None:
        self.vote_candidates = list(candidates)
        for w in self.vote_frame.winfo_children():
            w.destroy()

        name_map = {p["id"]: p["name"] for p in self.players}
        valid_options = [f"{cid}({name_map.get(cid, '')})" for cid in candidates if cid != self.my_id]
        hint_text = "🗳️ 可投票座號：" + "、".join(valid_options)

        tk.Label(
            self.vote_frame, text=hint_text,
            font=("Microsoft JhengHei", 10, "bold"), fg="#f1c40f", bg="#282d3c",
            wraplength=580, justify="left", anchor="w"
        ).pack(fill="x", pady=(0, 4))

        row = tk.Frame(self.vote_frame, bg="#282d3c")
        row.pack(fill="x")

        tk.Label(
            row, text="請輸入淘汰者座號：",
            font=("Microsoft JhengHei", 10, "bold"), fg="#ecf0f1", bg="#282d3c"
        ).pack(side="left", padx=(0, 6))

        self.vote_entry = tk.Entry(
            row, font=("Microsoft JhengHei", 12, "bold"),
            width=8, justify="center", state="normal"
        )
        self.vote_entry.pack(side="left", padx=(0, 8))
        self.vote_entry.bind("<Return>", lambda e: self.submit_vote_by_number())

        tk.Button(
            row, text="送出投票",
            font=("Microsoft JhengHei", 10, "bold"), bg="#c0392b", fg="white",
            command=self.submit_vote_by_number
        ).pack(side="left")

        self.root.update_idletasks()
        self.vote_entry.focus_force()

    # ==========================================
    # 3. 接收伺服器封包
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

        elif mtype == "LEADERBOARD_DATA":
            if hasattr(self, "lb_listbox") and self.lb_listbox.winfo_exists():
                self.lb_listbox.delete(0, "end")
                lb = msg.get("leaderboard", [])
                if not lb:
                    self.lb_listbox.insert("end", "目前尚無任何對局紀錄")
                else:
                    for idx, item in enumerate(lb, start=1):
                        self.lb_listbox.insert(
                            "end",
                            f"第{idx}名 {item['name']}｜{item['score']}分 ({item['wins']}勝/{item['games']}場)"
                        )

        elif mtype == "SEARCH_RESULT":
            if not msg.get("found"):
                messagebox.showinfo("搜尋結果", msg.get("message", "查無此房間"))
            else:
                status_zh = "等待中" if msg["status"] == "WAITING" else "遊戲進行中"
                info = (
                    f"房號：{msg['room_id']}\n"
                    f"房主：{msg['host_name']}\n"
                    f"目前人數：{msg['current_count']} / {msg['max_players']} 人\n"
                    f"題庫分類：{msg['category']}\n"
                    f"房間狀態：{status_zh}\n\n"
                    "是否立即加入此房間？"
                )
                if messagebox.askyesno("🔍 找到房間！", info):
                    self.send_json({
                        "type": "JOIN_ROOM",
                        "room_id": msg["room_id"],
                        "name": self.name_var.get().strip(),
                    })

        elif mtype == "ROOM_JOINED":
            self.room_id = msg["room_id"]
            self.my_id = msg["player_id"]
            self.is_host = msg["is_host"]
            self.build_game_ui()
            if self.is_host:
                self.room_max_spin.delete(0, "end")
                self.room_max_spin.insert(0, str(msg.get("max_players", 5)))
                self.room_cat_combo.set(msg.get("category", "隨機全分類"))
            self.append_log(f"🎉 已進入房間【{self.room_id}】，你的座位是 {self.my_id} 號" + ("（你是房主 👑）" if self.is_host else ""))

        elif mtype == "SEAT_UPDATED":
            self.my_id = msg["player_id"]
            old_host = self.is_host
            self.is_host = msg["is_host"]
            if self.is_host and not old_host:
                self.host_panel.pack(fill="x", pady=(4, 0))
                self.append_log("👑 原房主已離開，你已自動成為新任房主！")

        elif mtype == "PROMPT_READY":
            reason = msg.get("reason", "你尚未準備，請點擊【準備】！")
            self.append_log(f"🔔 【準備提醒】{reason}")
            self.status_banner.configure(text=f"🔔 {reason}", fg="#f39c12")
            if not self.ready_dialog_open:
                self.ready_dialog_open = True
                if messagebox.askyesno("🔔 準備指令提醒", f"{reason}\n\n是否現在立刻切換為「已準備」？"):
                    self.send_json({"type": "TOGGLE_READY"})
                self.ready_dialog_open = False

        elif mtype == "SYSTEM_NOTICE":
            self.append_log(msg.get("message", ""))

        elif mtype == "ROOM_UPDATE":
            self.players = msg["players"]
            self.header_label.configure(
                text=f"房號：{msg['room_id']} | 分類：{msg['category']} | 人數：{len(self.players)}/{msg['max_players']}人"
            )
            self.players_listbox.delete(0, "end")
            for p in self.players:
                if p["id"] == self.my_id:
                    self.my_ready = p["ready"]
                ready_icon = "✅" if p["ready"] else "⏳"
                alive_icon = "" if p["alive"] else "💀"
                role_tag = " [房主]" if p["is_host"] else (" [AI]" if p["is_bot"] else "")
                me_tag = " (我)" if p["id"] == self.my_id else ""
                self.players_listbox.insert("end", f"{ready_icon}{alive_icon} {p['id']}號 {p['name']}{role_tag}{me_tag}")

            if msg["status"] == "WAITING":
                if self.my_ready:
                    self.ready_btn.configure(text="✅ 已準備（點擊取消）", bg="#27ae60")
                    if msg.get("all_ready"):
                        self.status_banner.configure(text="🚀 全員已準備完成！等待房主按下【開始遊戲】...", fg="#2ecc71")
                    else:
                        self.status_banner.configure(text="✅ 你已準備完成，等待其他玩家準備...", fg="#2ecc71")
                else:
                    self.ready_btn.configure(text="✋ 點擊準備", bg="#e67e22")

        elif mtype == "ASSIGN_WORD":
            self.my_word = msg["word"]
            self.word_label.configure(text=f"我的題目：【{self.my_word}】（分類：{msg['category']}）")
            self.ready_btn.configure(state="disabled")
            self.append_log("\n" + "=" * 44)
            self.append_log(f"🎮 遊戲開始！題目分類：【{msg['category']}】｜你的詞語：【{self.my_word}】")
            self.append_log("💡 規則：描述可包含題目裡的單字，但不能出現完整題目詞彙！")
            self.append_log("=" * 44)

        elif mtype == "REQUEST_DESCRIPTION":
            rnd = msg["round"]
            is_pk = msg.get("is_pk", False)
            speakers = msg.get("speakers", [])
            if self.my_id in speakers:
                prefix = "⚖️【平票再描述】" if is_pk else f"🗣️【第 {rnd} 回合】"
                self.status_banner.configure(text=f"{prefix} 輪到你輸入描述（不可打出完整題目）！", fg="#f39c12")
                self.desc_entry.configure(state="normal")
                self.desc_btn.configure(state="normal")
                self.desc_entry.focus_set()
            else:
                self.status_banner.configure(text=f"⏳ 等待平票玩家 {speakers} 進行再描述...", fg="#95a5a6")
                self.desc_entry.configure(state="disabled")
                self.desc_btn.configure(state="disabled")

        elif mtype == "DESCRIPTION_REJECTED":
            messagebox.showwarning("防洩題提醒", msg.get("message", "描述不合規定，請重新輸入！"))
            self.desc_entry.configure(state="normal")
            self.desc_btn.configure(state="normal")
            self.desc_entry.focus_set()

        elif mtype == "ALL_DESCRIPTIONS":
            is_pk = msg.get("is_pk", False)
            title = f"⚖️ 第 {msg['round']} 回合【平票再描述】總覽：" if is_pk else f"📝 第 {msg['round']} 回合全體描述總覽："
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
                banner = "⚖️【平票決選投票】請輸入平票玩家的數字座號！" if is_pk else "🗳️【投票階段】請輸入你要投票淘汰的玩家數字座號！"
                self.status_banner.configure(text=banner, fg="#e74c3c")
                self.render_vote_input(candidates)
            else:
                self.status_banner.configure(text="⚖️ 你是平票當事人，請等待其餘玩家投票決選...", fg="#95a5a6")
                for w in self.vote_frame.winfo_children():
                    w.destroy()

        elif mtype == "VOTE_RESULT":
            self.append_log("\n" + msg["message"])
            for w in self.vote_frame.winfo_children():
                w.destroy()

        elif mtype == "GAME_OVER":
            self.ready_btn.configure(state="normal")
            win_txt = "🎉 平民陣營勝利！" if msg["winner"] == "CIVILIAN" else "😈 臥底陣營勝利！"
            self.status_banner.configure(text=f"🏆 遊戲結束！{win_txt}", fg="#f1c40f")
            self.append_log("\n" + "★" * 24)
            self.append_log(f"🏆 {win_txt}")
            self.append_log(f"📌 平民詞：【{msg['civilian_word']}】｜臥底詞：【{msg['undercover_word']}】")
            for p in msg["players"]:
                role_zh = "臥底" if p["role"] == "UNDERCOVER" else "平民"
                res_zh = "勝" if p["won"] else "敗"
                delta = p.get("score_delta", 0)
                self.append_log(f"  • {p['id']}號 {p['name']}：[{role_zh}] 詞語「{p['word']}」({res_zh} +{delta}分)")
            self.append_log("★" * 24)

            go_lobby = messagebox.askyesno(
                "🏆 遊戲結束",
                f"{win_txt}\n\n請問要退出房間回到大廳嗎？\n・選【是】：退回大廳（LEAVE_ROOM）\n・選【否】：留在目前房間等待下一局（STAY_ROOM）",
            )
            if go_lobby:
                self.on_leave_room()

        elif mtype == "LEFT_ROOM":
            self.room_id = ""
            self.my_id = 0
            self.is_host = False
            self.my_ready = False
            self.my_word = ""
            self.players = []
            self.vote_candidates = []
            self.build_login_ui()


if __name__ == "__main__":
    root = tk.Tk()
    app = UndercoverClient(root)
    root.mainloop()