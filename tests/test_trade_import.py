"""SBI証券の取引結果CSV → 日ごとの損益 → 損益カレンダー（2026-11-20）のテスト。CSVは架空のデータ。"""

import json
from datetime import date

import pytest

from report.build_site import build_index
from report.pnl_calendar import fmt_signed, month_summary, render_calendar
from tracking.trade_import import load_daily_pnl, merge_daily_pnl, parse_daily_pnl, save_daily_pnl

HEADER = "銘柄,銘柄,銘柄,取引区分,期限,預り区分,約定日,受渡日,株数,平均約定単価,手数料・諸経費等,課税額・譲渡益税,受渡金額・決済損益,受渡金額(日計り分)\n"


def _row(code, typ, day, qty, price, fee="--", pnl="--", name="テスト銘柄"):
    return f'{code},{name},東証,{typ},６ヵ月,特定,{day},{day},{qty},"{price}",{fee},--,"{pnl}",--\n'


CSV = HEADER + "".join([
    # 11/05: +190（(102-100)×100 - 10）と -1,290（(100-113)×100 + 10 手数料... 架空）
    _row("1111", "信用新規買", "2026/11/05", 100, "100"),
    _row("1111", "信用返済売", "2026/11/05", 100, "102", fee=10, pnl="190"),
    _row("2222", "信用新規売", "2026/11/05", 100, "1,000"),
    _row("2222", "信用返済買", "2026/11/05", 100, "1,013", fee=12, pnl="-1,312"),   # (1,000-1,013)×100 - 12
    # 11/06: 新規のみ（損益なし）→ 日に出ない
    _row("3333", "信用新規買", "2026/11/06", 200, "50"),
    # 11/09: 返済1件（持ち越し分）
    _row("3333", "信用返済売", "2026/11/09", 200, "52.5", fee=8, pnl="492"),         # (52.5-50)×200 - 8
    # 損益が「--」の返済行は無視
    _row("4444", "信用返済売", "2026/11/09", 100, "10", pnl="--"),
])


def test_daily_pnl_hand_calc():
    d = parse_daily_pnl(CSV)
    assert {k: (v["pnl"], v["trades"]) for k, v in d.items()} == {"2026-11-05": (190 - 1312, 2), "2026-11-09": (492, 1)}  # -1,122 / 492
    assert sum(x["pnl"] for x in d["2026-11-05"]["stocks"]) == d["2026-11-05"]["pnl"]  # 内訳の合計=日計
    assert (102 - 100) * 100 - 10 == 190 and (1000 - 1013) * 100 - 12 == -1312 and round((52.5 - 50) * 200 - 8) == 492


def test_encoding_shift_jis_and_bom():
    assert parse_daily_pnl(CSV.encode("cp932")) == parse_daily_pnl(CSV)
    assert parse_daily_pnl(("﻿" + CSV).encode("utf-8")) == parse_daily_pnl(CSV)


def test_merge_replaces_overlapping_days_and_keeps_others():
    old = {"2026-11-05": {"pnl": 1, "trades": 1}, "2026-11-04": {"pnl": 5, "trades": 1}}
    new = parse_daily_pnl(CSV)
    m = merge_daily_pnl(old, new)
    assert m["2026-11-05"]["pnl"] == -1122 and m["2026-11-04"]["pnl"] == 5 and m["2026-11-09"]["pnl"] == 492
    assert merge_daily_pnl(m, new) == m  # 何度取り込んでも同じ


def test_json_roundtrip_keeps_stocks_but_not_quantity_or_price(tmp_path):
    p = tmp_path / "trades" / "daily_pnl.json"
    save_daily_pnl(p, parse_daily_pnl(CSV))
    text = p.read_text(encoding="utf-8")
    assert "テスト銘柄" in text and "1111" in text  # 銘柄別の内訳（銘柄名・コード）は保存する（2026-12-03承認）
    assert "52.5" not in text and "株数" not in text  # 単価・株数は保存しない
    assert load_daily_pnl(p) == parse_daily_pnl(CSV)
    assert load_daily_pnl(tmp_path / "none.json") == {}
    p.write_text("{broken", encoding="utf-8")
    assert load_daily_pnl(p) == {}


def test_signed_format():
    assert fmt_signed(11085) == "+11,085" and fmt_signed(-1693) == "−1,693" and fmt_signed(0) == "0"


# ---- 架空の9日分での、カレンダーの集計（手計算: 合計 +2,150 / 勝ち4日・負け5日 / 週計 -1,000・-4,750・+7,900） ----
SAMPLE = {
    "2026-11-06": -1000, "2026-11-10": -2000, "2026-11-11": -3000, "2026-11-12": 500, "2026-11-13": -250,
    "2026-11-16": 4000, "2026-11-17": 1500, "2026-11-18": 2500, "2026-11-19": -100,
}


def _days():
    return {k: {"pnl": v, "trades": 1} for k, v in SAMPLE.items()}


def test_month_summary_hand_calc():
    s = month_summary(_days(), 2026, 11)
    assert s == {"total": 2150, "win_days": 4, "loss_days": 5, "days": 9}


def test_calendar_html_signs_colors_and_week_totals():
    h = render_calendar(_days())
    assert "合計 +2,150円" in h and "勝ち4日・負け5日" in h
    assert '<td class="minus"><span class="d">6<i class="mk">▼</i></span><span class="v">−1,000</span></td>' in h
    assert '<td class="plus"><span class="d">18<i class="mk">▲</i></span><span class="v">+2,500</span></td>' in h
    assert '<td class="wk minus">−1,000</td>' in h and '<td class="wk minus">−4,750</td>' in h and '<td class="wk plus">+7,900</td>' in h
    assert h.count('class="cal-month active"') == 1  # 最新の月が初期表示


def test_calendar_weekend_pnl_goes_to_week_total_and_multiple_months():
    d = {"2026-10-30": {"pnl": 100, "trades": 1}, "2026-11-07": {"pnl": 50, "trades": 1}, "2026-11-06": {"pnl": 10, "trades": 1}}
    h = render_calendar(d)
    assert 'data-month="2026-10"' in h and 'data-month="2026-11"' in h
    assert '<td class="wk plus">+60</td>' in h  # 土曜(11/7)の+50は、その週の週計に含む（金曜の+10と合わせて+60）
    assert render_calendar({}) == ""


def test_site_shows_calendar_only_when_data_exists(tmp_path):
    reports = tmp_path / "reports"
    reports.mkdir()
    (reports / "2026-11-06.md").write_text("# 日本株デイクローズ・リサーチレポート\n", encoding="utf-8")
    page = build_index(reports, tmp_path / "docs", "t").read_text(encoding="utf-8")
    assert 'id="pnl-cal"' not in page  # データが無ければ出さない
    save_daily_pnl(tmp_path / "trades" / "daily_pnl.json", _days())
    page = build_index(reports, tmp_path / "docs", "t").read_text(encoding="utf-8")
    assert 'id="pnl-cal"' in page and "損益カレンダー" in page
    assert page.index('id="now-banner"') < page.index('id="pnl-cal"') < page.index('class="fund"') if 'class="fund"' in page else True


# ---- 銘柄別の内訳（2026-12-03承認・案1＋案3）。すべて架空のデータ。手計算の期待値は承認済みのとおり ----
STOCK_CSV = HEADER + "".join([
    _row("1001", "信用返済売", "2030/01/07", 100, "1", fee=10, pnl="1,000", name="架空Ａ"),
    _row("1001", "信用返済売", "2030/01/07", 100, "1", pnl="500", name="架空Ａ"),   # PTSの細かい約定は同じ行にまとまる
    _row("1001", "信用新規買", "2030/01/07", 100, "1", name="架空Ａ"),             # 損益なし（新規）は含めない
    _row("1002", "信用返済買", "2030/01/07", 100, "1", pnl="-300", name="架空Ｂ"),
    _row("1001", "信用返済買", "2030/01/07", 100, "1", pnl="200", name="架空Ａ"),   # 同じ銘柄でも向きが違えば別の行
    _row("1002", "信用返済売", "2030/01/08", 100, "1", pnl="-100", name="架空Ｂ"),
])


def test_stocks_by_day_code_side_hand_calc():
    d = parse_daily_pnl(STOCK_CSV)
    day7 = d["2030-01-07"]
    assert (day7["pnl"], day7["trades"]) == (1000 + 500 - 300 + 200, 4)  # +1,400・返済4件
    assert day7["stocks"] == [  # 損益の大きい順
        {"code": "1001", "name": "架空A", "side": "買い", "pnl": 1500, "n": 2},   # 全角→半角。返済売=買い建玉の決済
        {"code": "1001", "name": "架空A", "side": "売り", "pnl": 200, "n": 1},    # 返済買=売り建玉の決済
        {"code": "1002", "name": "架空B", "side": "売り", "pnl": -300, "n": 1},
    ]
    assert d["2030-01-08"] == {"pnl": -100, "trades": 1, "stocks": [{"code": "1002", "name": "架空B", "side": "買い", "pnl": -100, "n": 1}]}


def test_stocks_sum_equals_daily_total_and_reimport_is_idempotent():
    d = parse_daily_pnl(STOCK_CSV)
    for v in d.values():
        assert sum(x["pnl"] for x in v["stocks"]) == v["pnl"] and sum(x["n"] for x in v["stocks"]) == v["trades"]
    assert merge_daily_pnl(d, parse_daily_pnl(STOCK_CSV)) == d


def test_old_json_without_stocks_loads(tmp_path):
    p = tmp_path / "daily_pnl.json"
    p.write_text(json.dumps({"updated": "2026-11-20", "days": {"2026-11-05": {"pnl": 10, "trades": 1}}}), encoding="utf-8")
    assert load_daily_pnl(p) == {"2026-11-05": {"pnl": 10, "trades": 1}}  # stocksキーは持たない
    h = render_calendar(load_daily_pnl(p))
    assert "day-detail" not in h and 'class="tap' not in h  # 内訳が無い日はタップできない


def test_stocks_roundtrip_json(tmp_path):
    p = tmp_path / "t" / "daily_pnl.json"
    save_daily_pnl(p, parse_daily_pnl(STOCK_CSV))
    assert load_daily_pnl(p) == parse_daily_pnl(STOCK_CSV)


def test_calendar_detail_panel_html():
    h = render_calendar(parse_daily_pnl(STOCK_CSV))
    assert 'data-date="2030-01-07" tabindex="0" role="button"' in h and 'class="plus tap"' in h  # タップできるセル
    assert 'data-date="2030-01-08"' in h
    assert "1/7(月)" in h and "+1,400円" in h and "返済4件" in h and "1/8(火)" in h and "−100円" in h
    assert h.index("架空A") < h.index("架空B")  # 利益の大きい順
    assert "▲" in h and "▼" in h and "+1,500円" in h and "−300円" in h and "1001・2件" in h
    assert '<span class="tag b">買い</span>' in h and '<span class="tag s">売り</span>' in h


def test_bar_width_hand_calc():
    from report.pnl_calendar import bar_width
    # その日の最大の絶対値(1,500)が50%。200→6.7%、−300→10%（案3のサンプルと同じ）
    assert bar_width(1500, 1500) == 50.0 and bar_width(200, 1500) == 6.7 and bar_width(-300, 1500) == 10.0
    assert bar_width(0, 1500) == 0.0 and bar_width(1, 1500) == 2.0 and bar_width(5, 0) == 0.0  # 最小2%・最大0なら0%
    h = render_calendar(parse_daily_pnl(STOCK_CSV))
    assert 'class="p" style="width:50.0%"' in h and 'class="m" style="width:10.0%"' in h


def test_calendar_escapes_stock_name():
    d = {"2030-01-07": {"pnl": 5, "trades": 1, "stocks": [{"code": "9", "name": "<b>X&Y", "side": "買い", "pnl": 5, "n": 1}]}}
    h = render_calendar(d)
    assert "<b>X&Y" not in h and "&lt;b&gt;X&amp;Y" in h


def test_site_includes_tap_script_for_details(tmp_path):
    reports = tmp_path / "reports"
    reports.mkdir()
    (reports / "2026-11-06.md").write_text("# 日本株デイクローズ・リサーチレポート\n", encoding="utf-8")
    save_daily_pnl(tmp_path / "trades" / "daily_pnl.json", parse_daily_pnl(STOCK_CSV))
    page = build_index(reports, tmp_path / "docs", "t").read_text(encoding="utf-8")
    assert "day-detail" in page and "classList.add('js')" in page and ".pnl-cal.js .day-detail" in page


# ---- 月の銘柄別まとめ（2026-12-03承認・案4）。手計算: 架空A=買い+1,500+売り+200=+1,700(3件)、架空B=買い−100+売り−300=−400(2件) ----
def test_month_stock_summary_hand_calc():
    from report.pnl_calendar import month_stock_summary
    d = parse_daily_pnl(STOCK_CSV)
    sm = month_stock_summary(d, 2030, 1)
    assert [(x["code"], x["pnl"], x["n"]) for x in sm["stocks"]] == [("1001", 1700, 3), ("1002", -400, 2)]  # 損益の大きい順
    assert sm["stocks"][0]["sides"] == {"買い": 1500, "売り": 200} and sm["stocks"][1]["sides"] == {"売り": -300, "買い": -100}
    assert (sm["win"], sm["loss"], sm["count"], sm["partial"]) == (1, 1, 2, False)
    assert sum(x["pnl"] for x in sm["stocks"]) == month_summary(d, 2030, 1)["total"] == 1300  # 銘柄別の合計=月の合計
    assert month_stock_summary(d, 2030, 2)["stocks"] == []  # 他の月は空


def test_month_stock_summary_zero_total_and_partial_days():
    from report.pnl_calendar import month_stock_summary
    d = {
        "2030-01-07": {"pnl": 100, "trades": 1, "stocks": [{"code": "1", "name": "A", "side": "買い", "pnl": 100, "n": 1}]},
        "2030-01-08": {"pnl": -100, "trades": 1, "stocks": [{"code": "1", "name": "A", "side": "売り", "pnl": -100, "n": 1}]},
        "2030-01-09": {"pnl": 50, "trades": 1},  # 内訳のない古い日
    }
    sm = month_stock_summary(d, 2030, 1)
    assert sm["stocks"][0]["pnl"] == 0 and (sm["win"], sm["loss"], sm["count"], sm["partial"]) == (0, 0, 1, True)  # 合計0は勝ちでも負けでもない


def test_month_stock_summary_html():
    h = render_calendar(parse_daily_pnl(STOCK_CSV))
    assert "この月の銘柄別（損益の大きい順）" in h
    assert '勝ち銘柄 <b class="plus">1</b>' in h and '負け銘柄 <b class="minus">1</b>' in h and '取引した銘柄 <b>2</b>' in h
    assert "1001・買い+1,500・売り+200（3件）" in h and "1002・買い−100・売り−300（2件）" in h
    assert "+1,700円" in h and "−400円" in h and "内訳がある日だけの集計" not in h
    old = {"2030-01-07": {"pnl": 5, "trades": 1}}
    assert "この月の銘柄別" not in render_calendar(old)  # 内訳が無ければ出さない


def _many_stocks(n):  # 架空の銘柄コード 1..n。損益は大きい順に n*100, (n-1)*100, ... 100
    stocks = [{"code": f"{i:04d}", "name": f"架空{i}", "side": "買い", "pnl": i * 100, "n": 1} for i in range(1, n + 1)]
    return {"2030-01-07": {"pnl": sum(s["pnl"] for s in stocks), "trades": n, "stocks": stocks}}


def test_month_summary_collapses_middle_when_more_than_ten():
    # 12銘柄: 上位5（架空12〜8）・下位5（架空5〜1）を常に表示、真ん中の2銘柄（架空7・6）は開閉
    h = render_calendar(_many_stocks(12))
    mon = h[h.index('class="mon-stocks"'):]
    assert "ほかの2銘柄を見る" in mon and mon.count('<details class="mid-stocks">') == 1
    inside = mon[mon.index('<details class="mid-stocks">'):mon.index("</details>")]
    assert "架空7" in inside and "架空6" in inside and "架空8" not in inside and "架空5" not in inside
    order = [mon.index(f"架空{i}<") if f"架空{i}<" in mon else -1 for i in (12, 8, 7, 6, 5, 1)]
    assert order == sorted(order) and -1 not in order  # 上位 → 開閉の中 → 下位 の順


def test_month_summary_shows_all_when_ten_or_fewer():
    for n in (10, 3):
        h = render_calendar(_many_stocks(n))
        assert "mid-stocks" not in h.replace(".pnl-cal .mid-stocks", "") .split('class="mon-stocks"')[1] and f"架空{n}" in h
    h11 = render_calendar(_many_stocks(11))
    assert "ほかの1銘柄を見る" in h11  # 11件からは開閉（真ん中=1件）
