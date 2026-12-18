# -*- coding: utf-8 -*-
# SPDX-FileCopyrightText: 2026 門王 (monou.jp)
# SPDX-License-Identifier: AGPL-3.0-or-later
"""デモ用データの投入と自動リセット（config.py の DEMO_MODE = True のとき）

登場する人物・園名はすべて架空です。
"""
import datetime
import os
import random
import shutil
import time

from .config import ROOT_DIR
from .core import CFG, CLASS_COLORS, UPLOAD_DIR, hash_password, save_setting
from .models import (ALL_MODELS, AbsenceNotice, Album, Announcement, AnnouncementRead, Attachment, Attendance, Child,
                     Classroom, Contact, Event, EventSignup, EventTarget, GuardianChild, HealthRecord, ItemRequest,
                     ItemRule, KioskDevice, Measurement, MedicationRequest, Message, NapCheck, NapSession,
                     NotebookEntry, Photo, PhotoOrder, PhotoOrderItem, PickupPlan, StaffClass, Thread, ThreadRead,
                     User, db, now)

PASSWORD = "demo1234"
KIOSK_TOKEN = "demo-kiosk"
ROLE_LOGINS = {"admin": "admin", "staff": "teacher", "guardian": "parent"}
MARKER = "demo_seeded_at"


def quick_logins():
    return [
        {"login_id": "admin", "label": "園長・管理者として見る", "note": "設定・名簿・アカウント管理まで全部"},
        {"login_id": "teacher", "label": "担任（うさぎ組）として見る", "note": "出欠ボード・連絡帳・午睡チェック"},
        {"login_id": "parent", "label": "保護者として見る（スマホ向け）", "note": "きょうだい2人を登録済み"},
    ]


def _marker_path():
    return os.path.join(CFG.DATA_DIR, MARKER)


def maybe_reset():
    """最後の投入から DEMO_RESET_HOURS 経っていたら作り直す（CGIでもcron不要）"""
    p = _marker_path()
    try:
        age = time.time() - os.path.getmtime(p)
    except OSError:
        age = None
    if age is not None and age < CFG.DEMO_RESET_HOURS * 3600 and User.select().exists():
        return False
    if age is None and User.select().exists():
        # デモの印がないのにデータがある＝本番データの可能性。誤って DEMO_MODE を有効にしても消さない
        # （作り直すときは scripts/seed_demo.py --yes を実行する）
        return False
    lock = os.path.join(CFG.DATA_DIR, "demo.lock")
    try:
        fd = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    except FileExistsError:
        # 他のプロセスが作り直し中。古いロック（5分以上）は掃除する
        try:
            if time.time() - os.path.getmtime(lock) > 300:
                os.remove(lock)
        except OSError:
            pass
        return False
    try:
        reset()
        with open(p, "w") as f:
            f.write(now().isoformat())
    finally:
        os.close(fd)
        try:
            os.remove(lock)
        except OSError:
            pass
    return True


def reset():
    db.connect(reuse_if_open=True)
    db.drop_tables(ALL_MODELS, safe=True)
    db.create_tables(ALL_MODELS, safe=True)
    shutil.rmtree(UPLOAD_DIR, ignore_errors=True)
    os.makedirs(UPLOAD_DIR, exist_ok=True)
    seed()


# ---------------------------------------------------------------- 投入
FAMILY = ["相田", "石田", "上野", "大川", "加納", "北村", "久保", "小島", "坂本", "島田", "杉山", "高木", "竹内",
          "田村", "中西", "西田", "野口", "橋本", "林", "平野", "福田", "藤井", "前田", "松尾", "宮本", "村上", "森下",
          "山口", "横山", "吉岡"]
KANA = {"相田": "あいだ", "石田": "いしだ", "上野": "うえの", "大川": "おおかわ", "加納": "かのう", "北村": "きたむら",
        "久保": "くぼ", "小島": "こじま", "坂本": "さかもと", "島田": "しまだ", "杉山": "すぎやま", "高木": "たかぎ",
        "竹内": "たけうち", "田村": "たむら", "中西": "なかにし", "西田": "にしだ", "野口": "のぐち", "橋本": "はしもと",
        "林": "はやし", "平野": "ひらの", "福田": "ふくだ", "藤井": "ふじい", "前田": "まえだ", "松尾": "まつお",
        "宮本": "みやもと", "村上": "むらかみ", "森下": "もりした", "山口": "やまぐち", "横山": "よこやま", "吉岡": "よしおか"}
GIVEN = ["はると", "ゆい", "そうた", "めい", "りく", "ひな", "ゆうと", "さな", "いつき", "こはる", "あおい", "れん",
         "みお", "かいと", "つむぎ", "ひなた", "えま", "そら", "りこ", "ゆうま", "あかり", "たいが", "のあ", "しおん",
         "ほのか", "けいた", "まひろ", "ちさ", "はやと", "いろは"]


def _weekdays_back(n, base):
    out, d = [], base
    while len(out) < n:
        d -= datetime.timedelta(days=1)
        if d.weekday() < 5:
            out.append(d)
    return out


def seed():
    rnd = random.Random(20260401)
    today = datetime.date.today()
    nowdt = now()
    save_setting("facility_name", "ひまわり保育園（デモ）")
    save_setting("facility_type", "hoikuen")
    save_setting("phone", "000-0000-0000")
    save_setting("open_hours", "7:00〜19:00")
    pw = hash_password(PASSWORD)

    rooms = []
    for i, (name, ages) in enumerate([("ひよこ組（0歳）", 0), ("りす組（1歳）", 1), ("うさぎ組（2歳）", 2),
                                      ("ぱんだ組（3歳）", 3), ("きりん組（4歳）", 4), ("ぞう組（5歳）", 5)]):
        rooms.append((Classroom.create(name=name, color=CLASS_COLORS[i], sort=i, nap_interval=5 if ages == 0 else 10), ages))

    admin = User.create(login_id="admin", name="森 さくら", role="admin", password_hash=pw, email="director@example.com")
    teacher = User.create(login_id="teacher", name="小川 ゆい", role="staff", password_hash=pw, email="ogawa@example.com")
    StaffClass.create(user=teacher, classroom=rooms[2][0])
    others = [("t_hiyoko", "原 みさき", 0), ("t_risu", "岡本 なつみ", 1), ("t_panda", "西川 けんた", 3),
              ("t_kirin", "土屋 あや", 4), ("t_zou", "今井 ともこ", 5)]
    staff_by_room = {2: teacher}
    for lid, nm, ri in others:
        u = User.create(login_id=lid, name=nm, role="staff", password_hash=pw)
        StaffClass.create(user=u, classroom=rooms[ri][0])
        staff_by_room[ri] = u

    # 園児 30人（各クラス5人）
    kids = []
    idx = 0
    for room, age in rooms:
        for j in range(5):
            fam, given = FAMILY[idx], GIVEN[idx]
            bd = today - datetime.timedelta(days=int(365.25 * age) + rnd.randint(40, 330))
            c = Child.create(name="%s %s" % (fam, given), kana="%s %s" % (KANA[fam], given), birthday=bd,
                             classroom=room, enrolled_on=datetime.date(today.year if today.month >= 4 else today.year - 1, 4, 1),
                             qr_token="demo%02d%s" % (idx, os.urandom(4).hex()), photo_ok=(idx != 7))
            kids.append(c)
            idx += 1
    # アレルギー
    kids[3].allergy, kids[3].allergy_action = "卵", "完全除去・代替食"
    kids[12].allergy, kids[12].allergy_action = "乳", "除去食。エピペン所持（職員室の救急箱）"
    kids[21].allergy, kids[21].allergy_action = "小麦", "除去食"
    for k in (kids[3], kids[12], kids[21]):
        k.save()

    # 保護者：parent は うさぎ組(kids[10]) と きりん組(kids[20]) のきょうだいの母
    parent = User.create(login_id="parent", name="青木 みほ", role="guardian", password_hash=pw, email="parent@example.com",
                         notify_checkin=True, notify_items=True)
    k_young, k_old = kids[10], kids[20]
    for k in (k_young, k_old):
        k.name = "青木 " + k.name.split(" ")[1]
        k.kana = "あおき " + k.kana.split(" ")[1]
        k.save()
        GuardianChild.create(user=parent, child=k, relation="母")
    father = User.create(login_id="parent_f", name="青木 たかし", role="guardian", password_hash=pw)
    GuardianChild.create(user=father, child=k_young, relation="父")
    GuardianChild.create(user=father, child=k_old, relation="父")
    guardians = {}
    for i, k in enumerate(kids):
        if k in (k_young, k_old):
            guardians[k.id] = parent
            continue
        g = User.create(login_id="p%02d" % i, name="%s %s" % (k.name.split(" ")[0], rnd.choice(["まゆみ", "えり", "なおこ", "ひろし", "さとし", "かおり"])),
                        role="guardian", password_hash=pw)
        GuardianChild.create(user=g, child=k, relation=rnd.choice(["母", "母", "父"]))
        guardians[k.id] = g
    Contact.create(child=k_young, kind="emergency", name="青木 みほ", relation="母", phone="090-0000-0001", note="勤務先 平日9-17時", priority=1)
    Contact.create(child=k_young, kind="emergency", name="青木 たかし", relation="父", phone="090-0000-0002", priority=2)
    Contact.create(child=k_young, kind="emergency", name="青木 ふみ", relation="祖母", phone="090-0000-0003", priority=0,
                   valid_from=today, valid_until=today + datetime.timedelta(days=5), note="母の出張中の連絡先")
    Contact.create(child=k_young, kind="pickup", name="青木 ふみ", relation="祖母", phone="090-0000-0003")
    Contact.create(child=k_old, kind="pickup", name="青木 ふみ", relation="祖母", phone="090-0000-0003")

    # 出欠（過去20日）
    hist_days = _weekdays_back(20, today)
    for d in hist_days:
        for k in kids:
            if rnd.random() < 0.07:
                Attendance.create(child=k, date=d, status="absent")
                continue
            cin = datetime.datetime.combine(d, datetime.time(7, 30)) + datetime.timedelta(minutes=rnd.randint(0, 100))
            cout = datetime.datetime.combine(d, datetime.time(16, 0)) + datetime.timedelta(minutes=rnd.randint(0, 150))
            Attendance.create(child=k, date=d, checkin_at=cin, checkout_at=cout,
                              checkin_person=rnd.choice(["母", "父", "母"]), checkout_person=rnd.choice(["母", "父", "祖母"]))

    # 今日：欠席・遅刻の連絡と、時間に応じた登園状況
    absent_kid, late_kid, early_kid = kids[13], kids[11], kids[22]
    AbsenceNotice.create(child=absent_kid, date=today, kind="absent", reason="体調不良", temperature="38.2",
                         detail="昨夜から発熱があり、午前中に小児科を受診します。", created_by=guardians[absent_kid.id],
                         created_at=nowdt.replace(hour=6, minute=48))
    AbsenceNotice.create(child=late_kid, date=today, kind="late", reason="通院", time="10:30",
                         detail="耳鼻科を受診してから登園します。", created_by=guardians[late_kid.id],
                         created_at=nowdt.replace(hour=7, minute=5), confirmed_by=teacher, confirmed_at=nowdt.replace(hour=7, minute=40))
    AbsenceNotice.create(child=early_kid, date=today, kind="early", reason="家庭の都合", time="15:00",
                         created_by=guardians[early_kid.id], created_at=nowdt.replace(hour=7, minute=20))
    AbsenceNotice.create(child=kids[25], date=today + datetime.timedelta(days=1), kind="absent", reason="家庭の都合",
                         detail="祖父母の家に帰省します。", created_by=guardians[kids[25].id])
    PickupPlan.create(child=k_young, date=today, time="17:30", person="青木 ふみ", relation="祖母",
                      note="母が出張のため祖母が迎えに行きます。", created_by=parent)
    PickupPlan.create(child=kids[4], date=today, time="16:00", person="父", relation="父", created_by=guardians[kids[4].id],
                      confirmed_by=staff_by_room[0], confirmed_at=nowdt.replace(hour=8, minute=10))
    h = nowdt.hour + nowdt.minute / 60.0
    for i, k in enumerate(kids):
        if k in (absent_kid,):
            Attendance.create(child=k, date=today, status="absent", note="発熱")
            continue
        if k == late_kid and h < 10.5:
            continue
        arrive = 7.4 + (i % 9) * 0.17
        if h >= arrive and i % 11 != 5:
            cin = datetime.datetime.combine(today, datetime.time(int(arrive), int((arrive % 1) * 60)))
            a = Attendance.create(child=k, date=today, checkin_at=cin, checkin_person=rnd.choice(["母", "父"]),
                                  method="kiosk" if i % 3 == 0 else "manual")
            leave = 16.2 + (i % 7) * 0.3
            if h >= leave and i % 4 == 0:
                a.checkout_at = datetime.datetime.combine(today, datetime.time(int(leave), int((leave % 1) * 60)))
                a.checkout_person = "母"
                a.save()

    # 連絡帳
    from .terms import MEAL
    comments_fac = [
        "園庭で砂場遊び。お友だちとカップにすなを入れて「ケーキどうぞ」とやりとりを楽しんでいました。",
        "給食の野菜もがんばって食べました。午睡はぐっすり。午後は絵本を何度も読んでほしいと持ってきてくれました。",
        "散歩で公園へ。どんぐりを見つけて大喜びで、ポケットいっぱいに持ち帰りました（袋に入れてあります）。",
        "リズム遊びでうさぎになりきってぴょんぴょん。少し鼻水が出ていたので様子を見ています。",
        "製作でお月見だんごを作りました。のりを指でのばすのが上手になってきました。",
    ]
    comments_home = ["昨夜はよく眠れました。", "朝ごはんをしっかり食べました。", "少し鼻水が出ています。", "週末は公園で遊びました。", ""]
    for k in kids[8:16] + [k_old]:
        for n, d in enumerate([today] + hist_days[:4]):
            NotebookEntry.create(child=k, date=d, side="home",
                                 data={"temp": "%.1f" % rnd.uniform(36.3, 37.0), "mood": "良い", "bedtime": "20:30", "waketime": "6:40",
                                       "breakfast": rnd.choice(MEAL[:4]), "stool": "あり（ふつう）"},
                                 comment=rnd.choice(comments_home), author=guardians[k.id],
                                 updated_at=datetime.datetime.combine(d, datetime.time(7, 10)),
                                 read_at=None if d == today else datetime.datetime.combine(d, datetime.time(8, 30)))
            if d != today:
                NotebookEntry.create(child=k, date=d, side="facility",
                                     data={"temp": "%.1f" % rnd.uniform(36.4, 37.0), "mood": "良い", "lunch": rnd.choice(MEAL[:3]),
                                           "snack": "完食", "nap": "12:40〜14:50", "stool": "あり（ふつう）"},
                                     comment=comments_fac[n % len(comments_fac)], author=staff_by_room.get(2, teacher),
                                     updated_at=datetime.datetime.combine(d, datetime.time(16, 0)),
                                     read_at=None if n == 1 else datetime.datetime.combine(d, datetime.time(18, 0)))

    # 午睡（0〜2歳クラス、時刻が過ぎていれば）
    if h >= 12.7:
        for k in kids[:15]:
            a = Attendance.get_or_none(Attendance.child == k, Attendance.date == today)
            if not a or not a.checkin_at:
                continue
            st = datetime.datetime.combine(today, datetime.time(12, 40))
            end_at = datetime.datetime.combine(today, datetime.time(14, 50))
            ongoing = h < 14.83
            s = NapSession.create(child=k, date=today, started_at=st, ended_at=None if ongoing else end_at, staff=teacher)
            interval = 5 if k.classroom_id == rooms[0][0].id else 10
            t = st
            limit = min(nowdt, end_at) - datetime.timedelta(minutes=interval if k.id % 3 == 0 else 0)
            while t <= limit:
                NapCheck.create(nap=s, checked_at=t, position=rnd.choice(["up", "up", "up", "side"]), staff=teacher)
                t += datetime.timedelta(minutes=interval)

    # お知らせ
    def ann(title, body, cat, days_ago, urgent=False, rooms_=None, read_ratio=0.7):
        a = Announcement.create(title=title, body=body, category=cat, urgent=urgent, author=admin,
                                publish_at=nowdt - datetime.timedelta(days=days_ago, hours=2), notified=True,
                                all_classes=not rooms_)
        for r in rooms_ or []:
            from .models import AnnouncementTarget
            AnnouncementTarget.create(announcement=a, classroom=r)
        targets = list(set(guardians.values())) if not rooms_ else [guardians[k.id] for k in kids if k.classroom_id in [r.id for r in rooms_]]
        for g in targets:
            if rnd.random() < read_ratio and g != parent:
                AnnouncementRead.create(announcement=a, user=g)
        return a
    ann("インフルエンザが流行しはじめています", "市内でインフルエンザの報告が増えています。\n朝の検温と、手洗い・うがいへのご協力をお願いします。\n\n発熱（37.5℃以上）がある場合は登園をお控えください。", "保健", 0, read_ratio=0.3)
    a2 = ann("%d月の園だより・献立表" % today.month, "今月の園だよりと献立表を掲載します。\n行事の日程をご確認ください。", "園だより", 2)
    ann("運動会の駐車場について", "当日は園の駐車場が使えません。近くの市営駐車場（第2）をご利用ください。", "お知らせ", 5, read_ratio=0.9)
    ann("うさぎ組 着替えの補充のお願い", "朝晩が涼しくなってきました。長袖の着替えを1組ずつ補充してください。", "お知らせ", 1,
        rooms_=[rooms[2][0]], read_ratio=0.5)
    ann("台風接近に伴う保育について", "明日は台風の接近が予想されます。警報発令時の対応は以下のとおりです。\n・朝7時の時点で暴風警報 → 休園\n・保育中に発令 → お迎えのご連絡をします", "緊急", 0, urgent=True, read_ratio=0.2)
    pdf = _demo_pdf()
    p = os.path.join(UPLOAD_DIR, "files")
    os.makedirs(p, exist_ok=True)
    with open(os.path.join(p, "demo-news.pdf"), "wb") as f:
        f.write(pdf)
    Attachment.create(owner_type="announcement", owner_id=a2.id, filename="園だより.pdf", stored="files/demo-news.pdf",
                      mime="application/pdf", size=len(pdf))

    # 行事
    def ev(days, title, kind="行事", **kw):
        rooms_ = kw.pop("rooms_", None)
        d = today + datetime.timedelta(days=days)
        while d.weekday() >= 5 and kind != "休園":  # 土日を避ける
            d += datetime.timedelta(days=1)
        if "end_date" in kw:
            kw["end_date"] = max(kw["end_date"], d + datetime.timedelta(days=2))
        e = Event.create(title=title, kind=kind, date=d, author=admin,
                         all_classes=not rooms_, **kw)
        for r in rooms_ or []:
            EventTarget.create(event=e, classroom=r)
        return e
    ev(0, "避難訓練（地震）", start_time="10:00", description="地震を想定した避難訓練です。")
    ev(2, "%d月生まれの誕生会" % today.month, start_time="10:30", location="ホール")
    sports = ev(9, "運動会", start_time="9:30", end_time="12:00", location="市民グラウンド",
                description="雨天の場合は翌日に延期します。当日6時に配信でお知らせします。",
                items="水筒\n帽子\nタオル\nレジャーシート（保護者席用）", signup=True,
                deadline=today + datetime.timedelta(days=5), max_attendees=4)
    sankan = ev(4, "保育参観（うさぎ組）", kind="保護者参加", start_time="10:00", end_time="11:30", signup=True,
                capacity=8, deadline=today + datetime.timedelta(days=2), max_attendees=2, rooms_=[rooms[2][0]],
                description="ふだんの保育の様子をご覧いただけます。1家庭2名まで。")
    ev(14, "個人面談週間", kind="面談", end_date=today + datetime.timedelta(days=18), description="時間は担任からご連絡します。")
    ev(1, "おいも掘り遠足", rooms_=[rooms[4][0], rooms[5][0]], start_time="9:00", location="○○農園", items="軍手\n汚れてもいい服\nビニール袋")
    # 次の祝日以外の第3土曜を休園日に
    d = today.replace(day=1)
    sats = [d + datetime.timedelta(days=i) for i in range(31) if (d + datetime.timedelta(days=i)).weekday() == 5 and (d + datetime.timedelta(days=i)).month == d.month]
    if len(sats) >= 3:
        Event.create(title="休園日（園内研修）", kind="休園", date=sats[2], author=admin)
    for k in kids[:20]:
        if rnd.random() < 0.6:
            EventSignup.create(event=sports, child=k, user=guardians[k.id], attendees=rnd.randint(1, 4))
    for k in kids[10:14]:
        if k != k_young:
            EventSignup.create(event=sankan, child=k, user=guardians[k.id], attendees=2)

    # 持ち物
    ItemRule.create(title="お昼寝布団カバー", detail="週末に持ち帰り、洗濯して持ってきてください", weekday=0)
    ItemRule.create(title="お昼寝布団カバーの持ち帰り", weekday=4)
    ItemRule.create(title="上ばき", detail="洗って持ってきてください", weekday=0, classroom=rooms[5][0])
    ItemRule.create(title="プール用の着替え", weekday=2, classroom=rooms[3][0])
    ItemRequest.create(child=k_young, title="着替え（長袖・上下）の補充", note="今日すべて使いました", due_date=today + datetime.timedelta(days=1), created_by=teacher)
    ItemRequest.create(child=kids[9], title="おむつの補充（10枚）", created_by=teacher)

    # メッセージ
    t1 = Thread.create(subject="お迎えの時間について", child=k_young, guardian=parent, classroom=k_young.classroom,
                       last_at=nowdt - datetime.timedelta(hours=20))
    Message.create(thread=t1, sender=parent, body="来週から仕事の都合で、お迎えが18時半ごろになる日が増えそうです。延長保育の申込みは必要でしょうか？",
                   created_at=nowdt - datetime.timedelta(days=1, hours=3))
    Message.create(thread=t1, sender=teacher, from_staff=True, body="ご連絡ありがとうございます。延長保育の申込書を明日お渡ししますね。記入して事務室に提出してください。",
                   created_at=nowdt - datetime.timedelta(hours=20))
    ThreadRead.create(thread=t1, user=teacher, read_at=nowdt - datetime.timedelta(hours=20))
    t2 = Thread.create(subject="スプーンの持ち方", child=kids[12], guardian=guardians[kids[12].id], classroom=kids[12].classroom,
                       last_at=nowdt - datetime.timedelta(hours=1))
    Message.create(thread=t2, sender=guardians[kids[12].id], body="家でスプーンを下から持てるように練習しています。園ではどんな様子ですか？",
                   created_at=nowdt - datetime.timedelta(hours=1))
    t3 = Thread.create(subject="クラスの人間関係について", category="consult", anonymous=True, guardian=guardians[kids[27].id],
                       to_director=True, last_at=nowdt - datetime.timedelta(hours=5))
    Message.create(thread=t3, sender=guardians[kids[27].id], body="最近、子どもが「行きたくない」と言う日があります。担任の先生には直接言いづらく、相談させてください。",
                   created_at=nowdt - datetime.timedelta(hours=5))

    # 身体測定（毎月）・健康記録
    for k in kids:
        months = 6
        for m in range(months, -1, -1):
            d = (today.replace(day=1) - datetime.timedelta(days=30 * m)).replace(day=10)
            if d > today:
                continue
            age_days = (d - k.birthday).days
            if age_days < 30:
                continue
            f = age_days / 365.25
            Measurement.create(child=k, date=d, height=round(50 + 15 * min(f, 1) + 8 * max(min(f - 1, 1), 0) + 6.5 * max(f - 2, 0) + rnd.uniform(-1, 1), 1),
                               weight=round(3.2 + 6 * min(f, 1) + 2.5 * max(min(f - 1, 1), 0) + 2 * max(f - 2, 0) + rnd.uniform(-.3, .3), 1),
                               staff=teacher)
    for k in (k_young, k_old):
        HealthRecord.create(child=k, kind="予防接種", name="MR（麻しん風しん）1期", date=k.birthday + datetime.timedelta(days=380), created_by=parent)
        HealthRecord.create(child=k, kind="予防接種", name="水痘 2回目", date=k.birthday + datetime.timedelta(days=560), created_by=parent)
    HealthRecord.create(child=k_old, kind="既往歴", name="突発性発疹", date=k_old.birthday + datetime.timedelta(days=300), created_by=parent)

    MedicationRequest.create(child=kids[9], date=today, medicine="カルボシステインシロップ", dosage="2.5ml", timing="昼食後",
                             hospital="さくら小児科", note="咳と鼻水が続いています", requested_by=guardians[kids[9].id],
                             received_by=teacher, received_at=nowdt.replace(hour=8, minute=15))

    # 写真
    _seed_photos(admin, rooms, kids, guardians, parent, k_young, today, rnd)

    # QR打刻の端末（デモ用の固定URL）
    from .core import token_hash
    KioskDevice.create(name="玄関のタブレット（デモ）", token_hash=token_hash(KIOSK_TOKEN))


def _seed_photos(admin, rooms, kids, guardians, parent, k_young, today, rnd):
    from . import images
    src_dir = os.path.join(ROOT_DIR, "demo_assets")
    files = sorted(f for f in os.listdir(src_dir) if f.lower().endswith(".jpg")) if os.path.isdir(src_dir) else []
    if not files:
        return
    a1 = Album.create(title="夏まつり", description="うちわ作りと盆踊り、ヨーヨー釣りを楽しみました。", taken_on=today - datetime.timedelta(days=40),
                      is_published=True, allow_download=True, publish_until=today + datetime.timedelta(days=20), created_by=admin)
    a2 = Album.create(title="遠足の写真（注文受付中）", description="販売用の写真です。番号を確認して枚数を入力してください。",
                      taken_on=today - datetime.timedelta(days=12), is_published=True, allow_download=False, for_sale=True,
                      price_l=40, price_2l=120, price_data=60, order_deadline=today + datetime.timedelta(days=7), created_by=admin)
    for album, names in ((a1, files[:8]), (a2, files[4:])):
        folder = os.path.join(UPLOAD_DIR, "photos", str(album.id))
        os.makedirs(folder, exist_ok=True)
        for n, name in enumerate(names, 1):
            stored = "photos/%d/%s" % (album.id, name)
            dst = os.path.join(UPLOAD_DIR, stored)
            shutil.copyfile(os.path.join(src_dir, name), dst)
            thumb, preview, w, h = images.process_photo(dst, n, watermark=album.for_sale)
            rel = lambda p: os.path.relpath(p, UPLOAD_DIR).replace(os.sep, "/") if p else ""  # noqa: E731
            Photo.create(album=album, number=n, stored=stored, thumb=rel(thumb), preview=rel(preview), filename=name, width=w, height=h)
    photos = list(Photo.select().where(Photo.album == a2))
    for i, k in enumerate(kids[:12]):
        if k == k_young or i % 3:
            continue
        o = PhotoOrder.create(album=a2, user=guardians[k.id], child=k, status=rnd.choice(["ordered", "paid"]))
        total = 0
        for p in rnd.sample(photos, 3):
            q = rnd.randint(1, 2)
            PhotoOrderItem.create(order=o, photo=p, size="l", qty=q, price=40)
            total += 40 * q
        o.total = total
        o.save()


def _demo_pdf():
    """依存なしで作る最小のPDF（英数字のみ）"""
    text = "Hoicco demo - monthly newsletter (sample file)"
    stream = "BT /F1 18 Tf 60 760 Td (%s) Tj ET" % text
    objs = [
        "<< /Type /Catalog /Pages 2 0 R >>",
        "<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>",
        "<< /Length %d >>\nstream\n%s\nendstream" % (len(stream), stream),
        "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    out = "%PDF-1.4\n"
    offsets = []
    for i, o in enumerate(objs, 1):
        offsets.append(len(out))
        out += "%d 0 obj\n%s\nendobj\n" % (i, o)
    xref = len(out)
    out += "xref\n0 %d\n0000000000 65535 f \n" % (len(objs) + 1)
    for off in offsets:
        out += "%010d 00000 n \n" % off
    out += "trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objs) + 1, xref)
    return out.encode("latin-1")
