"""網頁版：python -m streamlit run app.py"""
import base64
import json
from concurrent.futures import ThreadPoolExecutor
from datetime import time
from html import escape
from pathlib import Path
from urllib.parse import quote, urlencode
from urllib.request import Request, urlopen

import streamlit as st

from recommend import (STYLES, distance, is_area, is_food, load_places,
                       plan_days, rank_places, remove_duplicates, transport)

SUGGEST = {"台北": "3–4 天", "台中": "2–3 天", "台南": "2–3 天",
           "高雄": "2–3 天", "花蓮": "3 天", "屏東": "2–3 天",
           "小琉球": "2 天", "宜蘭": "2 天", "嘉義": "1–2 天",
           "新竹": "1–2 天"}

CSS = """
<style>
@import url('https://fonts.googleapis.com/css2?family=LXGW+WenKai+TC:wght@400;700&display=swap');
.stApp {background: #f7efe6; color: #4a3f39;}
.stApp h1, .stApp h2, .stApp h3, .stApp p, .stApp label {font-family: 'LXGW WenKai TC', '標楷體', serif;}
header[data-testid="stHeader"] {background: transparent;}
section[data-testid="stSidebar"] {background: #efe0d1;}
.top {display: flex; align-items: center; justify-content: space-between; gap: 16px;
      padding: 14px 30px; border-radius: 18px; border: 2px dashed #fff; outline: 8px solid #d9693a;
      margin: 8px; background-color: #d9693a;
      background-image: repeating-linear-gradient(0deg, rgba(255,255,255,.18) 0 18px, transparent 18px 36px),
                        repeating-linear-gradient(90deg, rgba(255,255,255,.18) 0 18px, transparent 18px 36px);}
.paper {background: #fffaf1; border-radius: 16px; padding: 14px 24px;}
.paper h1 {margin: 0; padding: 0; color: #4a3f39;}
.top img {height: 170px; background: #fffaf1; border-radius: 16px; padding: 6px;}
.tag {display: inline-block; background: #fffaf1; padding: 3px 20px; transform: rotate(-3deg);
      box-shadow: 1px 2px 5px rgba(0,0,0,.15); font-weight: 700;}
.line {border-left: 2px solid #c9a98f; margin-left: 6px; padding: 0 0 12px 14px; position: relative;}
.line::before {content: ""; position: absolute; left: -7px; top: 6px; width: 12px; height: 12px;
               border-radius: 50%; background: #d9693a;}
[class*="st-key-card"], .st-key-mapbox, [class*="st-key-sum"] {
      background: #fffaf1; border: none; border-radius: 16px; padding: 14px;
      box-shadow: 2px 3px 10px rgba(120,80,50,.12);}
div[data-testid="stColumn"]:has(.st-key-mapbox) {position: sticky; top: 4rem; align-self: flex-start;}
iframe {border-radius: 12px;}
</style>
"""

# 手繪風台灣（自己畫的 SVG）
TAIWAN = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 140 200" fill="none" stroke="#4a3f39" stroke-linecap="round" stroke-linejoin="round">
<path d="M82 10C97 8 112 18 107 31C104 46 102 62 96 81C90 106 82 130 76 150C71 166 68 180 64 192C59 187 59 173 51 166C38 159 26 148 24 133C22 116 28 101 37 86C47 66 54 45 65 28C69 19 73 12 82 10Z" fill="#b9d8a8" stroke-width="2.5"/>
<path d="M84 14C99 15 107 23 104 34M29 134C31 147 43 156 53 163" stroke-width="1"/>
<path d="M56 112L66 88L73 105L83 72L91 96" stroke="#5b7f4f" stroke-width="2.5"/>
<path d="M87 36V20M83 36H91M84 30H90M84 25H90" stroke="#d9693a" stroke-width="2"/>
<circle cx="24" cy="174" r="4" fill="#b9d8a8" stroke-width="2"/>
<path d="M104 130q6-5 12 0t12 0M98 146q6-5 12 0t12 0M8 62q6-5 12 0t12 0" stroke="#6ea8c4" stroke-width="2"/>
</svg>"""


def ask_wiki(extra):
    params = {"action": "query", "format": "json", "prop": "pageimages",
              "piprop": "thumbnail", "pithumbsize": 500, **extra}
    request = Request("https://zh.wikipedia.org/w/api.php?" + urlencode(params),
                      headers={"User-Agent": "student-travel-project/1.0"})
    try:
        with urlopen(request, timeout=4) as response:
            return list(json.load(response)["query"]["pages"].values())
    except Exception as e:
        print("照片查詢失敗：", e)
        return []


def find_photo(name):
    """先找同名條目，沒有再用搜尋；找不到回傳 None"""
    for page in ask_wiki({"titles": name, "redirects": 1, "converttitles": 1}):
        if "thumbnail" in page:
            return page["thumbnail"]["source"]
    for page in ask_wiki({"generator": "search", "gsrsearch": name, "gsrlimit": 1}):
        same = len(set(page["title"]) & set(name)) / len(set(page["title"]))
        if "thumbnail" in page and same >= 0.7:  # 名稱夠像才用，避免放錯照片
            return page["thumbnail"]["source"]
    return None


@st.cache_data(show_spinner="正在找景點照片…", ttl=86400)
def find_photos(names):
    """同時查很多張照片，比一張一張查快"""
    with ThreadPoolExecutor(max_workers=6) as pool:
        return dict(zip(names, pool.map(find_photo, names)))


def photo_of(name, found):
    mine = Path(__file__).parent / "images" / f"{name}.jpg"  # 自己放的照片優先
    return str(mine) if mine.exists() else found.get(name)


# 建議停留時間（分鐘）：依名稱關鍵字估計
STAY = {"樂園": 240, "動物園": 180, "海生館": 180, "博物館": 120, "美術館": 120,
        "步道": 120, "農場": 120, "夜市": 90, "商圈": 90, "老街": 90,
        "吊橋": 60, "教堂": 40, "碼頭": 40, "燈塔": 40, "車站": 30}


def stay_minutes(spot):
    for word, minutes in STAY.items():
        if word in spot["name"]:
            return minutes
    if spot.get("type") in ("餐廳", "自由"):
        return 60
    return 90


def clock(minutes):
    return f"{minutes // 60:02d}:{minutes % 60:02d}"


NIGHT_WORDS = ("夜市", "商圈", "老街", "夜景", "觀景", "碼頭", "港", "橋")


def travel_to(a, b):
    """回傳 (交通分鐘, 說明文字)"""
    km = distance(a, b)
    speed = 4.5 if km < 1 else 15 if km < 5 else 30  # 公里／小時
    minutes = round(km / speed * 60)
    return minutes, f"｜{transport(km)} {km:.1f} 公里（約 {minutes} 分）"


def schedule(today, start, end, extras, wallet):
    """排時間；用餐前空太久就從 extras 補景點，wallet 是每人剩下的預算"""
    now = start
    items, skipped = [], []
    last = None  # 上一個去過的地方
    for i, spot in enumerate(today):
        earliest = {1: 11 * 60 + 30, 3: 17 * 60 + 30}.get(i, start)  # 午餐、晚餐時間
        while i in (1, 3) and last and min(earliest, end) - now >= 60:
            fits = [p for p in extras
                    if p["cost"] <= wallet[0] and distance(last, p) <= 30
                    and now + travel_to(last, p)[0] + stay_minutes(p) <= min(earliest, end)]
            if not fits:
                break
            extra = min(fits, key=lambda p: distance(last, p))
            extras.remove(extra)
            wallet[0] -= extra["cost"]
            minutes, move = travel_to(last, extra)
            finish = now + minutes + stay_minutes(extra)
            items.append((2, extra, now + minutes, finish, move))
            now, last = finish, extra
        minutes, move = 0, ""
        if last and spot.get("type") != "自由":
            minutes, move = travel_to(last, spot)
        begin = max(now + minutes, earliest)
        finish = begin + stay_minutes(spot)
        if finish > end:
            skipped.append(spot["name"])
            continue
        items.append((i, spot, begin, finish, move))
        now = finish
        if spot.get("type") != "自由":
            last = spot
    # 晚餐後：先排適合晚上去的地方，剩下的時間留給自由活動
    number = 4
    while last and end - now >= 60:
        fits = [p for p in extras
                if any(w in p["name"] for w in NIGHT_WORDS)
                and p["cost"] <= wallet[0] and distance(last, p) <= 30
                and now + travel_to(last, p)[0] + stay_minutes(p) <= end]
        if not fits:
            break
        extra = min(fits, key=lambda p: distance(last, p))
        extras.remove(extra)
        wallet[0] -= extra["cost"]
        minutes, move = travel_to(last, extra)
        finish = now + minutes + stay_minutes(extra)
        items.append((number, extra, now + minutes, finish, move))
        now, last, number = finish, extra, number + 1
    return items, skipped


def map_url(query):
    return f"https://www.google.com/maps/search/?api=1&query={quote(query)}"


def show_on_map(query):
    st.session_state.selected = query


def city_label(name):
    if name in SUGGEST:
        return f"{name}（建議玩 {SUGGEST[name]}）"
    return name


st.set_page_config(page_title="台灣旅遊規劃器", page_icon="🌺", layout="wide")
st.html(CSS)
svg = base64.b64encode(TAIWAN.encode()).decode()
st.html(f'<div class="top"><div class="paper"><h1>台灣小旅行手帳</h1>'
        f'<p>慢慢走，好好玩</p></div>'
        f'<img src="data:image/svg+xml;base64,{svg}"></div>')

places = remove_duplicates(load_places())
if not places:
    st.warning("還沒有資料，請先執行匯入程式")
    st.stop()
for p in places:
    p["city"] = p["city"].replace("臺", "台").removesuffix("市").removesuffix("縣")
    if 22.3 < p["lat"] < 22.37 and 120.34 < p["lng"] < 120.41:
        p["city"] = "小琉球"

with st.sidebar:
    st.header("行程設定")
    cities = sorted({p["city"] for p in places})
    city = st.selectbox("想去哪個城市", cities, format_func=city_label)
    people = st.number_input("幾個人", min_value=1, value=2)
    days = st.slider("幾天", 1, 5, 2)
    start_time = st.time_input("每天幾點開始", time(9, 0))
    end_time = st.time_input("每天幾點結束", time(20, 0))
    budget = st.number_input("景點總預算（全部人，元）", min_value=0, value=3000, step=500)
    styles = st.pills("喜歡的風格（可複選）", STYLES, selection_mode="multi")
    generate = st.button("生成行程", type="primary", width="stretch")

if generate:
    if not styles:
        st.error("請至少選一個風格")
        st.stop()
    in_city = [p for p in places if p["city"] == city]
    plan, total = plan_days(rank_places(in_city, styles).to_dict("records"), days, budget // people)
    if not plan:
        st.error("預算內沒有景點")
        st.stop()
    # 存起來，按地圖按鈕後行程才不會消失
    st.session_state.result = (city, plan, total, people, budget, in_city, styles)
    first = plan[0][0]
    show_on_map(f"{first['city']} {first['name']}")

if "result" not in st.session_state:
    st.info("在左邊選好條件，按「生成行程」")
    st.stop()

city, plan, total, people, budget, in_city, chosen_styles = st.session_state.result
start = start_time.hour * 60 + start_time.minute
end = end_time.hour * 60 + end_time.minute
if end <= start:
    st.error("結束時間要晚於開始時間")
    st.stop()
used = {p["name"] for today in plan for p in today}
extras = [p for p in rank_places(in_city, chosen_styles).to_dict("records")
          if not is_food(p) and p["name"] not in used]
wallet = [budget // people - total]
days_plan = [schedule(today, start, end, extras, wallet) for today in plan]
photos = find_photos(tuple(spot["name"] for items, _ in days_plan
                           for _, spot, *rest in items if spot.get("type") != "自由"))
shown = [item[1] for items, _ in days_plan for item in items]
total = sum(p.get("cost", 0) for p in shown if not is_food(p) and p.get("type") != "自由")
left, right = st.columns([3, 2], gap="medium")

with left:
    with st.container(key="cardhero"):
        photo = Path(__file__).parent / "images" / f"{city}.jpg"
        if photo.exists():
            st.image(str(photo), width="stretch")
        st.subheader(f"{city} {len(plan)} 日遊")
        st.caption(f"{people} 人同行｜{SUGGEST.get(city, '自由安排')}為建議天數")

    tabs = st.tabs([f"第 {n} 天" for n in range(1, len(plan) + 1)])
    for day, (tab, today) in enumerate(zip(tabs, plan)):
        with tab:
            items, skipped = days_plan[day]
            previous = None
            for i, spot, begin, finish, move in items:
                if previous and begin - previous >= 45:
                    st.caption(f"☕ {clock(previous)}–{clock(begin)} 自由活動／休息")
                previous = finish
                free = spot.get("type") == "自由"
                with st.container(key=f"card{day}_{begin}"):
                    when, pic, info, action = st.columns([1, 2, 4, 2])
                    photo = None if free else photo_of(spot["name"], photos)
                    if photo:
                        pic.image(photo, width="stretch")
                    when.markdown(f"**:blue[{clock(begin)}]**")
                    when.caption(f"至 {clock(finish)}")
                    if free:
                        query = f"{today[i - 1]['city']} {today[i - 1]['name']} 附近美食"
                        info.write("附近沒有推薦店家，用餐自行尋找")
                    else:
                        query = f"{spot['city']} {spot['name']}"
                        info.markdown(f"**{spot['name']}**")
                        price = "依消費而定" if is_food(spot) else f"每人 ${spot['cost']}"
                        stay = f"｜建議停留 {stay_minutes(spot)} 分"
                        info.caption(price + stay + move)
                        with info.expander("介紹"):
                            st.write(spot["description"])
                            if spot["理由"]:
                                st.caption(f"特色：{spot['理由']}")
                    action.button("看地圖", key=f"m{day}_{begin}", width="stretch",
                                  on_click=show_on_map, args=(query,))
                    action.link_button("導航", map_url(query), width="stretch")
            if previous and end - previous >= 30:
                st.info(f"🌙 {clock(previous)}–{clock(end)} 晚上自由活動（逛逛附近或回住宿休息）")
            if skipped:
                st.caption("時間不夠，未排入：" + "、".join(skipped))

with right:
    with st.container(key="sumbox"):
        st.markdown(f"**景點花費：{people} 人共 ${total * people}**")
        st.caption(f"總預算 ${budget}，每人約 ${total}，剩下 ${budget - total * people}")
    with st.container(key="mapbox"):
        selected = st.session_state.selected
        st.markdown(f"**{selected}**")
        src = f"https://maps.google.com/maps?q={quote(selected)}&z=15&hl=zh-TW&output=embed"
        st.iframe(src, height=460)

st.markdown("### 總行程表")
for day, (column, (items, _)) in enumerate(zip(st.columns(len(days_plan)), days_plan)):
    with column, st.container(key=f"sum{day}"):
        st.html(f'<span class="tag">Day {day + 1}</span>')
        for i, spot, begin, finish, move in items:
            name = "用餐自行尋找" if spot.get("type") == "自由" else spot["name"]
            st.html(f'<div class="line"><b>{clock(begin)}</b><br>{escape(name)}</div>')
st.caption("照片來源：維基百科／維基共享資源，授權依各照片頁面標示")