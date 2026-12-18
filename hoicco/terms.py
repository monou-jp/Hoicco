# -*- coding: utf-8 -*-
# SPDX-FileCopyrightText: 2026 門王 (monou.jp)
# SPDX-License-Identifier: AGPL-3.0-or-later
"""施設タイプごとの用語・既定機能・連絡帳の項目定義。

ここを書き換える（または FACILITY_TYPES に追加する）だけで、別業種向けに
画面の言葉づかいと使う機能を切り替えられる。
"""
from collections import OrderedDict

# 機能モジュール（設定画面でON/OFFできる）
MODULES = OrderedDict([
    ("pickup", "お迎え予定"),
    ("notebook", "連絡帳"),
    ("nap", "午睡チェック"),
    ("items", "持ち物"),
    ("photos", "写真配布・注文"),
    ("messages", "メッセージ・相談"),
    ("health", "測定・健康記録"),
    ("medication", "与薬依頼"),
    ("kiosk", "QR打刻（玄関端末）"),
])
# 常に有効な基本機能: 出欠・登降園、欠席連絡、お知らせ、行事カレンダー

MOODS = ["良い", "ふつう", "悪い"]
MEAL = ["完食", "おかわり", "8割", "半分", "少し", "食べていない"]
STOOL = ["あり（ふつう）", "あり（やわらかい）", "あり（かたい）", "なし"]

_HOIKU_HOME = [
    {"key": "temp", "label": "体温", "type": "temp"},
    {"key": "mood", "label": "機嫌", "type": "select", "options": MOODS},
    {"key": "bedtime", "label": "昨夜の就寝", "type": "time"},
    {"key": "waketime", "label": "今朝の起床", "type": "time"},
    {"key": "breakfast", "label": "朝食", "type": "select", "options": MEAL},
    {"key": "stool", "label": "排便", "type": "select", "options": STOOL},
]
_HOIKU_FACILITY = [
    {"key": "temp", "label": "体温", "type": "temp"},
    {"key": "mood", "label": "機嫌", "type": "select", "options": MOODS},
    {"key": "lunch", "label": "給食", "type": "select", "options": MEAL},
    {"key": "snack", "label": "おやつ", "type": "select", "options": MEAL},
    {"key": "nap", "label": "午睡", "type": "text", "hint": "例 12:40〜14:50（午睡チェックから自動入力）"},
    {"key": "stool", "label": "排便", "type": "select", "options": STOOL},
]

FACILITY_TYPES = OrderedDict()

FACILITY_TYPES["hoikuen"] = {
    "label": "保育園・認定こども園",
    "member": "園児", "guardian": "保護者", "staff": "保育士", "teacher": "先生",
    "facility": "園", "group": "クラス",
    "checkin": "登園", "checkout": "降園", "pickup": "お迎え",
    "absence": "欠席・遅刻連絡", "notebook": "連絡帳", "event": "行事",
    "modules": ["pickup", "notebook", "nap", "items", "photos", "messages", "health", "medication", "kiosk"],
    "measure_fields": ["height", "weight"],
    "notebook_home": _HOIKU_HOME,
    "notebook_facility": _HOIKU_FACILITY,
    "sample_groups": ["ひよこ組（0歳）", "りす組（1歳）", "うさぎ組（2歳）", "ぱんだ組（3歳）", "きりん組（4歳）", "ぞう組（5歳）"],
}

FACILITY_TYPES["yochien"] = {
    "label": "幼稚園",
    "member": "園児", "guardian": "保護者", "staff": "教諭", "teacher": "先生",
    "facility": "園", "group": "クラス",
    "checkin": "登園", "checkout": "降園", "pickup": "お迎え",
    "absence": "欠席・遅刻連絡", "notebook": "連絡帳", "event": "行事",
    "modules": ["pickup", "notebook", "items", "photos", "messages", "health", "kiosk"],
    "measure_fields": ["height", "weight"],
    "notebook_home": [
        {"key": "temp", "label": "体温", "type": "temp"},
        {"key": "mood", "label": "機嫌", "type": "select", "options": MOODS},
    ],
    "notebook_facility": [
        {"key": "lunch", "label": "お弁当・給食", "type": "select", "options": MEAL},
        {"key": "mood", "label": "様子", "type": "select", "options": MOODS},
    ],
    "sample_groups": ["年少 もも組", "年中 さくら組", "年長 ふじ組"],
}

FACILITY_TYPES["gakudo"] = {
    "label": "学童保育・放課後児童クラブ",
    "member": "児童", "guardian": "保護者", "staff": "支援員", "teacher": "先生",
    "facility": "クラブ", "group": "グループ",
    "checkin": "入室", "checkout": "退室", "pickup": "お迎え・帰宅",
    "absence": "お休み連絡", "notebook": "連絡ノート", "event": "行事",
    "modules": ["pickup", "notebook", "items", "photos", "messages", "kiosk"],
    "measure_fields": ["height", "weight"],
    "notebook_home": [
        {"key": "temp", "label": "体温", "type": "temp"},
        {"key": "going_home", "label": "帰り方", "type": "select", "options": ["お迎え", "ひとり帰り", "習い事へ"]},
    ],
    "notebook_facility": [
        {"key": "homework", "label": "宿題", "type": "select", "options": ["終わった", "途中", "なし"]},
        {"key": "snack", "label": "おやつ", "type": "select", "options": MEAL},
    ],
    "sample_groups": ["1・2年生", "3・4年生", "5・6年生"],
}

FACILITY_TYPES["school"] = {
    "label": "習い事・スクール・塾",
    "member": "生徒", "guardian": "保護者", "staff": "講師", "teacher": "先生",
    "facility": "教室", "group": "コース",
    "checkin": "入室", "checkout": "退室", "pickup": "お迎え",
    "absence": "欠席・振替連絡", "notebook": "レッスンノート", "event": "イベント",
    "modules": ["items", "photos", "messages", "kiosk"],
    "measure_fields": [],
    "notebook_home": [],
    "notebook_facility": [
        {"key": "lesson", "label": "今日の内容", "type": "text"},
        {"key": "homework", "label": "次回までの課題", "type": "text"},
    ],
    "sample_groups": ["キッズ（年中〜年長）", "ジュニア（小1〜小3）", "アドバンス（小4〜）"],
}

FACILITY_TYPES["dayservice"] = {
    "label": "デイサービス（通所介護）",
    "member": "利用者", "guardian": "ご家族", "staff": "職員", "teacher": "職員",
    "facility": "事業所", "group": "グループ",
    "checkin": "来所", "checkout": "退所", "pickup": "送迎",
    "absence": "お休み連絡", "notebook": "連絡帳", "event": "行事・レクリエーション",
    "modules": ["pickup", "notebook", "items", "photos", "messages", "health", "medication"],
    "measure_fields": ["weight", "bp_high", "bp_low", "pulse"],
    "notebook_home": [
        {"key": "temp", "label": "体温", "type": "temp"},
        {"key": "sleep", "label": "睡眠", "type": "select", "options": ["よく眠れた", "ふつう", "眠れなかった"]},
        {"key": "breakfast", "label": "朝食", "type": "select", "options": MEAL},
    ],
    "notebook_facility": [
        {"key": "temp", "label": "体温", "type": "temp"},
        {"key": "bp", "label": "血圧", "type": "text", "hint": "例 128/76"},
        {"key": "lunch", "label": "昼食", "type": "select", "options": MEAL},
        {"key": "bath", "label": "入浴", "type": "select", "options": ["入浴", "シャワー浴", "清拭", "なし"]},
        {"key": "activity", "label": "活動", "type": "text", "hint": "例 機能訓練・書道"},
    ],
    "sample_groups": ["月・木グループ", "火・金グループ", "水・土グループ"],
}

MEASURE_LABELS = OrderedDict([
    ("height", ("身長", "cm")),
    ("weight", ("体重", "kg")),
    ("bp_high", ("血圧(上)", "mmHg")),
    ("bp_low", ("血圧(下)", "mmHg")),
    ("pulse", ("脈拍", "回/分")),
])

ABSENCE_KINDS = OrderedDict([
    ("absent", "欠席"),
    ("late", "遅刻"),
    ("early", "早退"),
])
ABSENCE_REASONS = ["体調不良", "通院", "家庭の都合", "感染症（出席停止）", "その他"]

NAP_POSITIONS = OrderedDict([
    ("up", "仰向け"),
    ("side", "横向き"),
    ("down", "うつぶせ"),
])

ROLE_LABELS = {"admin": "管理者", "staff": "職員", "guardian": "保護者"}


def facility(type_key):
    return FACILITY_TYPES.get(type_key) or FACILITY_TYPES["hoikuen"]
