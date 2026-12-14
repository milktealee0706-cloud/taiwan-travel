"""第一步：貼懶人包網址，讓 AI 整理出景點並打風格分數，存到 places.json"""
import json
import os

from dotenv import load_dotenv
from google import genai
from google.genai import types

load_dotenv()
client = genai.Client()

BASE = os.path.dirname(os.path.abspath(__file__))
FILE = os.path.join(BASE, "places.json")


def load_places():
    if os.path.exists(FILE):
        with open(FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    return []


def save_places(places):
    with open(FILE, "w", encoding="utf-8") as f:
        json.dump(places, f, ensure_ascii=False, indent=2)


def parse_url(url):
    prompt = f"""
請閱讀這個網址的台灣旅遊懶人包：{url}
只整理文章裡有提到的景點，只回傳 JSON 陣列，不要加其他文字：
[
  {{"name": "景點名稱",
    "type": "景點或餐廳(二選一)",
    "city": "城市(例如 高雄)",
    "description": "文章對它的介紹，盡量保留原本的形容詞和評價用語",
    "cost": 每人花費(新台幣整數),
    "lat": 緯度, "lng": 經度,
    "ai_scores": {{"情侶": 0, "網美": 0, "親子": 0, "長輩": 0, "刺激": 0}}
  }}
]
ai_scores 每項給 0 到 5 的整數：0=完全不適合，3=普通，5=非常適合。
如果網頁讀不到，回傳 []，不要自己編。
"""
    response = client.models.generate_content(
        model="gemini-3.5-flash",
        contents=prompt,
        config=types.GenerateContentConfig(
            tools=[types.Tool(url_context=types.UrlContext())]
        ),
    )
    text = response.text
    # 只取 [ ] 中間的部分，避免 AI 多講話
    return json.loads(text[text.find("["): text.rfind("]") + 1])


def add_types(places):
    """幫以前存的資料補上「景點／餐廳」分類"""
    names = [p["name"] for p in places if "type" not in p]
    if not names:
        return
    prompt = ("把下面每個地點分類成「景點」或「餐廳」(吃東西喝飲料的店算餐廳)。"
              '只回傳 JSON 物件，格式 {"地點名稱": "分類"}：'
              + json.dumps(names, ensure_ascii=False))
    text = client.models.generate_content(
        model="gemini-3.5-flash", contents=prompt).text
    types_dict = json.loads(text[text.find("{"): text.rfind("}") + 1])
    for p in places:
        if "type" not in p and p["name"] in types_dict:
            p["type"] = types_dict[p["name"]]
    save_places(places)
    print("分類完成，餐廳有：",
          "、".join(p["name"] for p in places if p.get("type") == "餐廳"))


places = load_places()
try:
    add_types(places)
except Exception as e:
    print("分類失敗，請再執行一次：", e)
print(f"目前已存 {len(places)} 個景點")

while True:
    url = input("\n請貼上懶人包網址（直接按 Enter 結束）：").strip()
    if url == "":
        break
    if any(p["url"] == url for p in places):
        print("這篇已經匯入過了")
        continue

    print("整理中，請稍等...")
    try:
        new_places = parse_url(url)
        saved = {(p["city"], p["name"]) for p in places}  # set + tuple 去重
        count = 0
        for p in new_places:
            key = (p["city"], p["name"])
            if key not in saved:
                p["url"] = url
                places.append(p)
                saved.add(key)
                count += 1
        save_places(places)
        print(f"新增 {count} 個景點")
    except Exception as e:
        print("失敗了：", e)
