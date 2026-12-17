import argparse
import json
import random
import socket
import time

# 12 大主題類別通用描述庫（與專屬特徵敘述混合使用，讓發言更自然多變）
CATEGORY_DESCRIPTIONS = {
    "國家": [
        "這是一個很有代表性的國家，觀光或文化辨識度都很高。",
        "提到這個地方，很多人馬上會聯想到當地的飲食或代表景點。",
        "在國際新聞或旅遊節目裡滿常看到這個國家的介紹。",
        "這個國家的生活步調與文化氛圍很有自己的特色。",
        "出國旅遊或看國際賽事時，很常聽到這個國家的名字。",
    ],
    "夜市小吃": [
        "逛夜市的時候很容易聞到它的香味，算是一道經典小吃。",
        "這道美食在路邊攤或夜市裡人氣很高，很多人喜歡買來邊走邊吃。",
        "它的口感跟調味很有台灣在地的街頭風味。",
        "點這道小吃的時候，通常會搭配特定的醬料或配菜一起吃。",
        "晚上肚子餓想找點熱騰騰或涮嘴的東西時，常會想到這道食物。",
    ],
    "動物": [
        "這種動物的外型特徵非常明顯，看一眼就能認出來。",
        "牠們的生活習性很有趣，在自然紀錄片裡常常出現。",
        "這種生物的體型與活動方式在動物界裡算很有辨識度。",
        "大家對這種動物的第一印象通常跟牠的外表或叫聲有關。",
        "在動物園或野外生態介紹中，這是很常被提到的物種。",
    ],
    "大學": [
        "這所學校在台灣的高等教育界很有名，校風也各有特色。",
        "提到這間大學，大家常會討論它的地理位置或強項科系。",
        "這間學校的校園環境與周邊生活圈都滿有記憶點的。",
        "在升學選填志願的時候，這所學校經常是熱門討論對象。",
        "這所大學培養出不少相關領域的人才，知名度相當高。",
    ],
    "生活用品": [
        "這是日常生活裡幾乎每天都會接觸到的實用物品。",
        "家裡或隨身包包裡常常會備著這個東西，用起來很方便。",
        "這項物品的設計主要是為了讓生活起居更順手或更整潔。",
        "雖然看起來是很常見的小物，但少了它會覺得有點不方便。",
        "在一般大賣場或生活百貨都可以輕鬆買到這項用品。",
    ],
    "職業": [
        "這份工作需要具備特定的專業技能，對社會運作很重要。",
        "從事這個職業的人，平常的工作環境與裝備很有辨識度。",
        "大家在日常生活中多少都有接觸過這個行業的從業人員。",
        "這個職業的工作內容需要相當的耐心與專業訓練。",
        "提到這個行業，腦中很容易浮現他們忙碌工作的畫面。",
    ],
    "縣市": [
        "這個地方在台灣的地理位置與城市風貌很有自己的特色。",
        "假日安排國內旅遊時，不少人會把這個縣市列為目的地。",
        "這個地區有自己代表性的在地美食與知名觀光景點。",
        "不同季節來到這個地方，能感受到不一樣的氣候與生活步調。",
        "提到這個縣市，大家常會聯想到當地的交通或文化氛圍。",
    ],
    "交通": [
        "這是現代人出門移動或長途旅行時常見的交通工具。",
        "選擇這種交通方式主要是考量速度、路線或搭乘的便利性。",
        "這種運具的外觀構造跟行駛的路線環境都非常容易辨認。",
        "在日常通勤或假日出遊的場景中，經常可以看到它的身影。",
        "搭乘或使用這種交通工具時，通常要遵守特定的規則或動線。",
    ],
    "娛樂活動": [
        "這是許多人在休假或空閒時間用來放鬆身心的熱門活動。",
        "進行這項娛樂活動時，通常會讓人覺得很紓壓或很有參與感。",
        "這項活動不管是自己體驗還是跟朋友一起參與都很有趣。",
        "在現代人的休閒生活裡，這是很常見的一種娛樂選擇。",
        "提到這個活動，大家很容易聯想到熱鬧或輕鬆的氛圍。",
    ],
    "店家": [
        "這是街頭巷尾很常見的消費場所，走進去就能滿足日常需求。",
        "這類店家各有各的主打商品與客群，知名度非常高。",
        "平常逛街或買東西的時候，很容易在路上看到這類店面。",
        "大家走進這間店的目的都很明確，消費流程也很熟悉。",
        "這類品牌或店家的招牌特色在商圈裡相當醒目。",
    ],
    "飲料": [
        "這是大家在飲料店或超商很常點來喝的一款飲品。",
        "這杯飲料的風味層次與口感很有特色，各有死忠愛好者。",
        "天氣熱或吃完飯想解膩的時候，很多人會選擇這杯飲料。",
        "點這杯飲品時，大家通常會依照個人習慣調整甜度或冰塊。",
        "從外觀顏色或喝起來的香氣來看，這杯飲料辨識度很高。",
    ],
    "自然現象": [
        "這是大自然環境中會出現的現象，觀察起來非常壯觀或特別。",
        "這個現象的發生通常跟氣候、季節或地理條件有密切關係。",
        "在自然科學課本或氣象報導裡，經常會提到這個現象。",
        "人們親眼看到這種自然現象時，通常都會留下深刻的印象。",
        "這種現象對周遭環境與天氣變化都會帶來明顯的影響。",
    ],
}

FALLBACK_DESCRIPTIONS = [
    "這個東西在日常生活裡還算常見，特徵滿明顯的。",
    "仔細想想，它跟同類別的其他項目其實有滿清楚的差別。",
    "大家對這個詞應該都不陌生，稍微聯想一下就能猜到方向。",
    "如果講得太具體的話，好像很容易直接暴露自己的身分。",
]


def send_json(sock: socket.socket, payload: dict) -> None:
    data = json.dumps(payload, ensure_ascii=False) + "\n"
    sock.sendall(data.encode("utf-8"))


def filter_safe_sentences(sentences: list[str], secret_word: str) -> list[str]:
    """過濾任何包含題目字元的句子，確保絕對不觸發防洩題攔截"""
    norm_word = secret_word.strip().lower()
    safe = []
    for s in sentences:
        norm_s = s.lower()
        if not any(ch.strip() and ch in norm_s for ch in norm_word):
            safe.append(s)
    return safe


def choose_bot_description(
    category: str,
    secret_word: str,
    hints: list[str],
    used_sentences: set[str],
) -> str:
    """結合專屬特徵敘述與類別描述，隨機挑選不重複的安全發言"""
    pool = list(hints) + CATEGORY_DESCRIPTIONS.get(category, []) + FALLBACK_DESCRIPTIONS
    safe_pool = filter_safe_sentences(pool, secret_word)

    unused = [s for s in safe_pool if s not in used_sentences]
    candidates = unused if unused else safe_pool

    if not candidates:
        return "這個項目在這個主題分類裡算很有辨識度的存在。"

    chosen = random.choice(candidates)
    used_sentences.add(chosen)
    return chosen


def run_bot(host: str, port: int, id_number: str, bot_name: str) -> None:
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        sock.connect((host, port))

        # 向 Server 報到並加入指定房間 (id_number)
        send_json(sock, {
            "type": "BOT_JOIN",
            "id_number": id_number,
            "name": bot_name,
        })

        my_id = None
        my_category = ""
        my_word = ""
        my_hints: list[str] = []
        used_sentences: set[str] = set()
        buffer = ""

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

                # 接收個人詞彙與專屬特徵敘述
                if mtype == "ASSIGN_WORD":
                    my_id = msg["player_id"]
                    my_category = msg.get("category", "")
                    my_word = msg["word"]
                    my_hints = msg.get("hints", [])
                    used_sentences.clear()

                # 輪到描述階段：若存活則隨機送出安全描述
                elif mtype == "REQUEST_DESCRIPTION":
                    alive_players = msg.get("alive_players", [])
                    if my_id in alive_players:
                        time.sleep(random.uniform(0.8, 1.8))
                        desc = choose_bot_description(my_category, my_word, my_hints, used_sentences)
                        send_json(sock, {
                            "type": "SUBMIT_DESCRIPTION",
                            "text": desc,
                        })

                # 若意外被 Server 退回，立即改用保底安全句重送
                elif mtype == "DESCRIPTION_REJECTED":
                    safe_fallbacks = filter_safe_sentences(FALLBACK_DESCRIPTIONS, my_word)
                    backup = random.choice(safe_fallbacks) if safe_fallbacks else "這個特徵滿好聯想的。"
                    send_json(sock, {
                        "type": "SUBMIT_DESCRIPTION",
                        "text": backup,
                    })

                # 輪到同時投票階段：隨機投給其他存活玩家
                elif mtype == "REQUEST_VOTE":
                    alive_players = msg.get("alive_players", [])
                    if my_id in alive_players:
                        candidates = [pid for pid in alive_players if pid != my_id]
                        if candidates:
                            time.sleep(random.uniform(0.8, 1.8))
                            target = random.choice(candidates)
                            send_json(sock, {
                                "type": "SUBMIT_VOTE",
                                "target_id": target,
                            })

                # 遊戲結束：自動結束人機執行緒並關閉程式
                elif mtype == "GAME_OVER" and msg.get("close_bot"):
                    return

    except (ConnectionResetError, OSError, json.JSONDecodeError):
        pass
    finally:
        sock.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="誰是臥底 外部人機程式 (Bot.py)")
    parser.add_argument("--host", default="127.0.0.1", help="Server IP")
    parser.add_argument("--port", type=int, default=8888, help="Server Port")
    parser.add_argument("--id_number", required=True, help="目標房間號 id_number")
    parser.add_argument("--name", default="Bot", help="人機顯示名稱")
    args = parser.parse_args()

    run_bot(args.host, args.port, args.id_number, args.name)