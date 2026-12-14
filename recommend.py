"""第二步：讀 places.json，用關鍵字＋AI 分數做加權，推薦並排行程"""
import json
import math
import os

import numpy as np
import pandas as pd

BASE = os.path.dirname(os.path.abspath(__file__))
FILE = os.path.join(BASE, "places.json")

STYLES = ("情侶", "網美", "親子", "長輩", "刺激")  # tuple：固定的風格

# dictionary：關鍵字與權重
KEYWORDS = {
    "情侶": {"浪漫": 3, "約會": 3, "夜景": 2, "海景": 2, "夕陽": 2},
    "網美": {"打卡": 3, "拍照": 3, "網美": 3, "彩繪": 2, "裝置藝術": 2},
    "親子": {"親子": 3, "小孩": 2, "互動": 2, "動物": 2, "體驗": 1},
    "長輩": {"長輩": 3, "平坦": 2, "歷史": 2, "古蹟": 2, "休憩": 1},
    "刺激": {"刺激": 3, "冒險": 3, "高空": 2, "衝浪": 2},
}
GOOD = ["推薦", "必吃", "必去", "必訪"]
BAD = ["不推薦", "踩雷", "失望", "擁擠", "排隊"]


def load_places():
    try:
        with open(FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        return []


def keyword_score(description, style):
    """回傳 (分數, 推薦理由)"""
    text = description.strip().lower()
    score = 0.0
    reasons = []
    for word in BAD:  # 先扣分再拿掉，避免「不推薦」被當成「推薦」
        score -= text.count(word) * 2
        text = text.replace(word, "")
    for word, weight in KEYWORDS[style].items():
        if word in text:
            score += text.count(word) * weight
            reasons.append(word)
    for word in GOOD:
        if word in text:
            score += 1
    return score, reasons


def rank_places(places, styles):
    df = pd.DataFrame(places)
    df["總分"] = 0.0
    all_reasons = [set() for _ in places]  # set：理由不重複

    for style in styles:
        scores = []
        for i, p in enumerate(places):
            score, reasons = keyword_score(p["description"], style)
            scores.append(score)
            all_reasons[i].update(reasons)

        kw = np.clip(np.array(scores), 0, None)
        if kw.max() > 0:
            kw = kw / kw.max() * 5  # 標準化成 0~5
        ai = np.array([p["ai_scores"].get(style, 0) for p in places])
        df["總分"] += kw * 0.6 + ai * 0.4  # 關鍵字 60%、AI 40%

    df["理由"] = ["、".join(r) for r in all_reasons]
    return df.sort_values("總分", ascending=False)


def distance(a, b):
    """兩點直線距離（公里）"""
    x = (a["lng"] - b["lng"]) * 111 * math.cos(math.radians(a["lat"]))
    y = (a["lat"] - b["lat"]) * 111
    return math.sqrt(x ** 2 + y ** 2)


def sort_route(spots):
    """每次都走到最近的下一個景點"""
    rest = spots[:]
    route = [rest.pop(0)]
    while rest:
        nearest = min(rest, key=lambda s: distance(route[-1], s))
        rest.remove(nearest)
        route.append(nearest)
    return route


def transport(km):
    if km < 1:
        return "步行"
    elif km < 5:
        return "公車／單車"
    else:
        return "捷運／開車"


AREA_WORDS = ("商圈", "夜市", "老街", "百貨", "Outlet", "SKM")
NEAR_KM = 2  # 幾公里內才算「附近」


def is_area(spot):
    return any(word in spot["name"] for word in AREA_WORDS)


def is_food(spot):
    return spot.get("type") == "餐廳" or is_area(spot)


def price_text(spot):
    if is_food(spot):
        return "餐費依消費而定"
    return f"{spot['cost']} 元"


def plan_days(ranked, days, budget):
    """每天兩個景點，附近有餐廳或商圈才推薦，沒有就自行尋找"""
    spots = []
    total = 0
    for p in ranked:
        if not is_food(p) and len(spots) < days * 2 and total + p["cost"] <= budget:
            spots.append(p)
            total += p["cost"]
    if not spots:
        return [], 0

    foods = [p for p in ranked if is_food(p)]
    route = sort_route(spots)
    plan = []
    for start in range(0, len(route), 2):
        today = []
        for spot in route[start:start + 2]:
            today.append(spot)
            near = [f for f in foods if distance(spot, f) <= NEAR_KM]
            if near:
                food = min(near, key=lambda f: distance(spot, f))
                foods.remove(food)
                today.append(food)
            else:
                today.append({"name": "用餐自行尋找", "type": "自由",
                              "city": spot["city"],
                              "lat": spot["lat"], "lng": spot["lng"]})
        plan.append(today)
    return plan, total


def ask_number(question):
    while True:
        try:
            n = int(input(question).strip())
            if n > 0:
                return n
        except ValueError:
            pass
        print("請輸入大於 0 的整數")


def remove_duplicates(places):
    result = []
    for p in places:
        is_same = False
        for q in result:
            a, b = p["name"], q["name"]
            overlap = len(set(a) & set(b)) / len(set(a) | set(b))
            similar = a in b or b in a or overlap >= 0.7
            if similar and distance(p, q) < 2:
                is_same = True
        if not is_same:
            result.append(p)
    return result


def main():
    places = remove_duplicates(load_places())
    if not places:
        print("還沒有資料，請先執行 import_places.py")
        return

    print("目前有的城市：", "、".join({p["city"] for p in places}))
    city = input("想去哪個城市：").strip()
    places = [p for p in places if city in p["city"]]
    if not places:
        print("找不到這個城市")
        return

    people = ask_number("幾個人：")
    days = ask_number("幾天：")
    budget = ask_number("每人景點預算（元）：")
    print("風格：", "、".join(STYLES))
    answer = input("喜歡的風格（用空格分開）：").split()
    styles = [s for s in answer if s in STYLES]
    if not styles:
        print("沒有符合的風格")
        return

    ranked = rank_places(places, styles).to_dict("records")
    plan, total = plan_days(ranked, days, budget)
    if not plan:
        print("預算內沒有景點")
        return

    for day, today in enumerate(plan, 1):
        print(f"\n===== 第 {day} 天 =====")
        for i, spot in enumerate(today):
            if spot.get("type") == "自由":
                print("   （附近沒有推薦的店家，用餐請自行尋找）")
                continue
            if i > 0:
                km = distance(today[i - 1], spot)
                print(f"   ↓ 約 {km:.1f} 公里，建議{transport(km)}")
            print(f"{spot['name']}（{spot['總分']:.1f} 分，{price_text(spot)}）")
            if spot["理由"]:
                print(f"   特色：{spot['理由']}")
            print(f"   介紹：{spot['description'][:40]}")
    print(f"\n景點花費（不含餐費）：每人 {total} 元，{people} 人共 {total * people} 元")


if __name__ == "__main__":
    main()
