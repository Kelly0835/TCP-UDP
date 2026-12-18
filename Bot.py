import argparse
import json
import random
import socket
import time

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


def is_safe_description(text: str, secret_word: str) -> bool:
    """允許包含題目中的單字，僅禁止直接出現完整題目詞彙"""
    compact_text = "".join(ch for ch in text.strip().lower() if ch.isalnum())
    compact_word = "".join(ch for ch in secret_word.strip().lower() if ch.isalnum())
    if not compact_text:
        return False
    if compact_word and compact_word in compact_text:
        return False
    return True


def build_bot_description_pool(category: str, personal_hints: list[str], secret_word: str) -> list[str]:
    """將【類別描述】與【個人題目的專屬描述】合併並過濾防洩題"""
    raw_pool = list(CATEGORY_HINTS.get(category, [])) + list(personal_hints)
    safe_pool: list[str] = []
    for item in raw_pool:
        cleaned = item.strip()
        if is_safe_description(cleaned, secret_word) and cleaned not in safe_pool:
            safe_pool.append(cleaned)

    if not safe_pool:
        safe_pool = ["這個東西在日常生活中其實蠻常見的", "大家應該對它的特色都不會太陌生"]
    return safe_pool


def send_json(conn: socket.socket, payload: dict) -> None:
    try:
        data = json.dumps(payload, ensure_ascii=False) + "\n"
        conn.sendall(data.encode("utf-8"))
    except OSError:
        pass


def run_bot(host: str, port: int, id_number: str, bot_name: str) -> None:
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        sock.connect((host, port))
    except OSError:
        return

    send_json(sock, {
        "type": "BOT_JOIN",
        "id_number": id_number,
        "name": bot_name,
    })

    my_seat_id: int = 0
    description_pool: list[str] = []
    used_descriptions: set[str] = set()
    recent_round_texts: set[str] = set()

    buffer = ""
    try:
        while True:
            chunk = sock.recv(4096).decode("utf-8")
            if not chunk:
                break
            buffer += chunk

            while "\n" in buffer:
                line, buffer = buffer.split("\n", 1)
                if not line.strip():
                    continue
                msg = json.loads(line)
                mtype = msg.get("type")

                if mtype == "ASSIGN_WORD":
                    my_seat_id = int(msg.get("player_id", 0))
                    my_category = msg.get("category", "")
                    my_word = msg.get("word", "")
                    personal_hints = msg.get("hints", [])
                    description_pool = build_bot_description_pool(my_category, personal_hints, my_word)
                    used_descriptions.clear()
                    recent_round_texts.clear()

                elif mtype == "REQUEST_DESCRIPTION":
                    speakers = msg.get("speakers", msg.get("alive_players", []))
                    if my_seat_id in speakers:
                        time.sleep(random.uniform(1.0, 2.5))
                        candidates = [
                            d for d in description_pool
                            if d not in used_descriptions and d not in recent_round_texts
                        ]
                        if not candidates:
                            candidates = [d for d in description_pool if d not in used_descriptions]
                        if not candidates:
                            used_descriptions.clear()
                            candidates = list(description_pool)

                        chosen = random.choice(candidates)
                        used_descriptions.add(chosen)
                        send_json(sock, {"type": "SUBMIT_DESCRIPTION", "text": chosen})

                elif mtype == "DESCRIPTION_REJECTED":
                    candidates = [d for d in description_pool if d not in used_descriptions] or description_pool
                    chosen = random.choice(candidates)
                    used_descriptions.add(chosen)
                    send_json(sock, {"type": "SUBMIT_DESCRIPTION", "text": chosen})

                elif mtype == "ALL_DESCRIPTIONS":
                    for item in msg.get("descriptions", []):
                        recent_round_texts.add(item.get("text", "").strip())

                elif mtype == "REQUEST_VOTE":
                    voters = msg.get("voters", msg.get("alive_players", []))
                    candidates = msg.get("candidates", msg.get("alive_players", []))
                    if my_seat_id in voters:
                        time.sleep(random.uniform(0.8, 2.0))
                        targets = [pid for pid in candidates if pid != my_seat_id]
                        if targets:
                            send_json(sock, {
                                "type": "SUBMIT_VOTE",
                                "target_id": random.choice(targets),
                            })

                elif mtype == "GAME_OVER":
                    if msg.get("close_bot", True):
                        return

    except OSError:
        pass
    finally:
        try:
            sock.close()
        except OSError:
            pass


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="誰是臥底 AI 人機玩家")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8888)
    parser.add_argument("--id_number", required=True)
    parser.add_argument("--name", default="Bot_1")
    args = parser.parse_args()

    run_bot(args.host, args.port, args.id_number, args.name)