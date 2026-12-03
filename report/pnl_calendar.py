"""損益カレンダー（ページ上部）。SBI証券の取引結果CSVから集計した、日ごとの実現損益を月間カレンダーで表示する。

承認済み設計（2026-11-20）:
    月曜〜金曜の5列＋週計の列。日ごとの損益を、符号付きの数字（+/−）と色（プラス=青、マイナス=橙）、▲▼で示す。
    月の合計・勝ち日（損益>0）・負け日（損益<0）の数・週計を出す。土日に損益がある場合は、その週の週計に含める。
    色だけに頼らず、必ず符号と▲▼も付ける。
銘柄別の内訳（2026-12-03承認・案1＋案3）:
    銘柄別の内訳がある日は、日付のセルをタップすると、その月のカレンダーの下に「M/D(曜) ±損益円・返済N件」と
    銘柄ごとの行（▲▼・銘柄名・買い/売り・コード・件数・損益・損益の大きさを示す棒）が出る。利益の大きい順。
    棒は中央から、利益は右（青）・損失は左（橙）。長さはその日の損益の絶対値の最大を50%とする。
    同じ日をもう一度タップすると閉じる。JSなしでは、内訳を全日ぶん開いた状態で表示する。
月の銘柄別まとめ（2026-12-03承認・案4）:
    各月のカレンダーの下に、銘柄コードごとに買い・売りと全日を合算した損益を、損益の大きい順（同値はコード順）に出す。
    チップ: 勝ち銘柄（合計>0）・負け銘柄（合計<0）・取引した銘柄の数。各行の補足は「買い+x・売り+y（N件）」（買い→売りの順、あるものだけ）。
    銘柄別の合計は、その月の内訳のある日の損益の合計と一致する。内訳のない日がある月は、その旨を注記する。
    銘柄が11件以上のときは、上位5件・下位5件だけ見せ、真ん中の銘柄は「ほかのN銘柄を見る」で開閉する（2026-12-03承認）。10件以下は全件表示。
"""

import calendar
import html
from datetime import date, timedelta

WEEKDAYS = "月火水木金土日"
TOP_BOTTOM = 5  # 月の銘柄別まとめで、常に見せる上位・下位の件数


def fmt_signed(v: int) -> str:
    """+12,345 / −1,693（マイナスはU+2212）。0は「0」。"""
    if v > 0:
        return f"+{v:,}"
    if v < 0:
        return f"−{-v:,}"
    return "0"


def _cls(v: int) -> str:
    return "plus" if v > 0 else "minus" if v < 0 else "zero"


def _mark(v: int) -> str:
    return "▲" if v > 0 else "▼" if v < 0 else "－"


def bar_width(pnl: int, max_abs: int) -> float:
    """棒の長さ（%）。その日の損益の絶対値の最大が50%、最小は見えるように2%。0は0%。"""
    if pnl == 0 or max_abs <= 0:
        return 0.0
    return round(max(abs(pnl) / max_abs * 50, 2.0), 1)


def _detail_html(day: str, info: dict) -> str:
    stocks = info.get("stocks") or []
    d = date.fromisoformat(day)
    max_abs = max((abs(x["pnl"]) for x in stocks), default=0)
    rows = ""
    for x in stocks:
        v = x["pnl"]
        side_cls = "b" if x["side"] == "買い" else "s" if x["side"] == "売り" else "o"
        w = bar_width(v, max_abs)
        bar = f'<i class="{"p" if v > 0 else "m"}" style="width:{w}%"></i>' if v else ""
        rows += (
            f'<div class="st-row"><div class="st-top"><span class="mk {_cls(v)}">{_mark(v)}</span>'
            f'<div class="nm"><b>{html.escape(x["name"])} <span class="tag {side_cls}">{html.escape(x["side"])}</span></b>'
            f'<small>{html.escape(x["code"])}・{x["n"]}件</small></div>'
            f'<span class="amt {_cls(v)}">{html.escape(fmt_signed(v))}円</span></div>'
            f'<div class="bar"><span class="c"></span>{bar}</div></div>'
        )
    return (
        f'<div class="day-detail" data-date="{day}"><div class="dh"><b>{d.month}/{d.day}({WEEKDAYS[d.weekday()]}) '
        f'<span class="{_cls(info["pnl"])}">{html.escape(fmt_signed(info["pnl"]))}円</span></b>'
        f'<span>返済{info["trades"]}件</span></div>{rows}</div>'
    )


def month_stock_summary(days: dict[str, dict], year: int, month: int) -> dict:
    """その月の銘柄別まとめ。{"stocks": [...損益の大きい順], "win": 勝ち銘柄数, "loss": 負け銘柄数, "count": 銘柄数, "partial": 内訳のない日があるか}"""
    by: dict[str, dict] = {}
    partial = False
    for k, v in sorted(days.items()):
        d = date.fromisoformat(k)
        if (d.year, d.month) != (year, month):
            continue
        if not v.get("stocks"):
            partial = True
            continue
        for x in v["stocks"]:
            cur = by.setdefault(x["code"], {"code": x["code"], "name": x["name"], "pnl": 0, "n": 0, "sides": {}})
            cur["name"] = x["name"]  # 最新の日の名前
            cur["pnl"] += x["pnl"]
            cur["n"] += x["n"]
            cur["sides"][x["side"]] = cur["sides"].get(x["side"], 0) + x["pnl"]
    stocks = sorted(by.values(), key=lambda x: (-x["pnl"], x["code"]))
    return {
        "stocks": stocks,
        "win": sum(1 for x in stocks if x["pnl"] > 0),
        "loss": sum(1 for x in stocks if x["pnl"] < 0),
        "count": len(stocks),
        "partial": partial,
    }


def _stock_summary_html(days: dict[str, dict], year: int, month: int) -> str:
    sm = month_stock_summary(days, year, month)
    if not sm["stocks"]:
        return ""
    def row_html(x: dict) -> str:
        parts = [f"{side}{fmt_signed(x['sides'][side])}" for side in ("買い", "売り", "その他") if side in x["sides"]]
        return (
            f'<div class="st-row"><div class="st-top"><span class="mk {_cls(x["pnl"])}">{_mark(x["pnl"])}</span>'
            f'<div class="nm"><b>{html.escape(x["name"])}</b>'
            f'<small>{html.escape(x["code"])}・{html.escape("・".join(parts))}（{x["n"]}件）</small></div>'
            f'<span class="amt {_cls(x["pnl"])}">{html.escape(fmt_signed(x["pnl"]))}円</span></div></div>'
        )

    stocks = sm["stocks"]
    if len(stocks) > 2 * TOP_BOTTOM:  # 上位・下位だけ見せ、真ん中は開閉にする
        mid = stocks[TOP_BOTTOM:-TOP_BOTTOM]
        rows = (
            "".join(row_html(x) for x in stocks[:TOP_BOTTOM])
            + f'<details class="mid-stocks"><summary>ほかの{len(mid)}銘柄を見る</summary>{"".join(row_html(x) for x in mid)}</details>'
            + "".join(row_html(x) for x in stocks[-TOP_BOTTOM:])
        )
    else:
        rows = "".join(row_html(x) for x in stocks)
    note = '<p class="cal-hint2">※銘柄別の内訳がある日だけの集計です。</p>' if sm["partial"] else ""
    return (
        '<div class="mon-stocks"><div class="sec">この月の銘柄別（損益の大きい順）</div>'
        f'<div class="chips"><span class="chip">勝ち銘柄 <b class="plus">{sm["win"]}</b></span>'
        f'<span class="chip">負け銘柄 <b class="minus">{sm["loss"]}</b></span>'
        f'<span class="chip">取引した銘柄 <b>{sm["count"]}</b></span></div>{rows}{note}</div>'
    )


def month_summary(days: dict[str, dict], year: int, month: int) -> dict:
    items = {date.fromisoformat(k): v["pnl"] for k, v in days.items() if date.fromisoformat(k).year == year and date.fromisoformat(k).month == month}
    return {
        "total": sum(items.values()),
        "win_days": sum(1 for v in items.values() if v > 0),
        "loss_days": sum(1 for v in items.values() if v < 0),
        "days": len(items),
    }


def _month_html(days: dict[str, dict], year: int, month: int, active: bool) -> str:
    pnl = {date.fromisoformat(k): v["pnl"] for k, v in days.items()}
    sm = month_summary(days, year, month)
    head = "".join(f"<th>{w}</th>" for w in "月火水木金") + "<th>週計</th>"
    weeks = calendar.Calendar(firstweekday=0).monthdatescalendar(year, month)
    body = ""
    for week in weeks:
        cells, week_total, has = "", 0, False
        for i, d in enumerate(week):
            v = pnl.get(d)
            if v is not None:
                week_total += v
                has = True
            if i >= 5:  # 土日は列を出さない（損益があれば週計に含める）
                continue
            if d.month != month:
                cells += '<td class="out"></td>'
            elif v is None:
                cells += f'<td class="none"><span class="d">{d.day}</span></td>'
            else:
                has_detail = bool(days.get(d.isoformat(), {}).get("stocks"))
                attrs = (
                    f' data-date="{d.isoformat()}" tabindex="0" role="button" aria-expanded="false"'
                    f' aria-label="{d.month}月{d.day}日の銘柄別の内訳"'
                    if has_detail
                    else ""
                )
                cells += (
                    f'<td class="{_cls(v)}{" tap" if has_detail else ""}"{attrs}><span class="d">{d.day}<i class="mk">{_mark(v)}</i></span>'
                    f'<span class="v">{html.escape(fmt_signed(v))}</span></td>'
                )
        if all(d.month != month for d in week[:5]) and not any(pnl.get(d) is not None and d.month == month for d in week):
            continue
        wk = f'<td class="wk {_cls(week_total)}">{html.escape(fmt_signed(week_total))}</td>' if has else '<td class="wk none"></td>'
        body += f"<tr>{cells}{wk}</tr>"
    summary = (
        f'<p class="cal-sum"><b class="{_cls(sm["total"])}">合計 {html.escape(fmt_signed(sm["total"]))}円</b>'
        f'<span>勝ち{sm["win_days"]}日・負け{sm["loss_days"]}日</span></p>'
    )
    details = "".join(
        _detail_html(k, v) for k, v in sorted(days.items())
        if v.get("stocks") and date.fromisoformat(k).year == year and date.fromisoformat(k).month == month
    )
    details_html = (
        f'<p class="cal-hint">日付をタップすると、銘柄ごとの損益が見られます。</p><div class="cal-details">{details}</div>' if details else ""
    )
    return (
        f'<div class="cal-month{" active" if active else ""}" data-month="{year}-{month:02d}">'
        f'<h3 class="cal-title">{year}年{month}月</h3>{summary}'
        f'<table class="cal-table"><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table>{details_html}{_stock_summary_html(days, year, month)}</div>'
    )


def render_calendar(days: dict[str, dict]) -> str:
    """損益のデータが無ければ空文字（ページに出さない）。最新の月を初期表示にする。"""
    if not days:
        return ""
    months = sorted({(date.fromisoformat(k).year, date.fromisoformat(k).month) for k in days})
    last = months[-1]
    body = "".join(_month_html(days, y, m, (y, m) == last) for y, m in months)
    total = sum(v["pnl"] for v in days.values())
    return (
        '<section class="pnl-cal" id="pnl-cal"><div class="cal-head"><span class="cal-h-title">損益カレンダー</span>'
        '<span class="cal-nav"><button type="button" class="cal-prev" aria-label="前の月">◀</button>'
        '<button type="button" class="cal-next" aria-label="次の月">▶</button></span></div>'
        f"{body}"
        '<p class="cal-note">SBI証券の取引結果から集計した、実際の売買の実現損益です（信用返済・手数料込み）。'
        "返済した日に計上します。このツールの予想の成績ではありません。"
        f'全期間の合計: <b>{html.escape(fmt_signed(total))}円</b></p></section>'
    )


CAL_STYLE = """
.pnl-cal { background: var(--surface); border: 1px solid var(--border); border-radius: 14px; box-shadow: var(--shadow); padding: 12px 12px 10px; margin: 0 0 14px; }
.pnl-cal .cal-head { display: flex; align-items: center; justify-content: space-between; margin-bottom: 4px; }
.pnl-cal .cal-h-title { font-weight: 800; font-size: 0.95rem; color: var(--ink); }
.pnl-cal .cal-nav button { border: 1px solid var(--border); background: var(--surface-2); color: var(--ink); border-radius: 8px; width: 36px; height: 30px; margin-left: 6px; font-size: 0.8rem; cursor: pointer; }
.pnl-cal .cal-month { display: none; } .pnl-cal .cal-month.active { display: block; }
.pnl-cal .cal-title { margin: 4px 0 2px; font-size: 1rem; color: var(--ink); }
.pnl-cal .cal-sum { display: flex; flex-wrap: wrap; gap: 4px 12px; align-items: baseline; margin: 0 0 8px; font-size: 0.82rem; color: var(--text-muted); }
.pnl-cal .cal-sum b { font-size: 1.15rem; }
.pnl-cal .plus { color: var(--win); } .pnl-cal .minus { color: var(--loss); } .pnl-cal .zero { color: var(--idle); }
.pnl-cal .cal-table { width: 100%; border-collapse: separate; border-spacing: 2px; table-layout: fixed; }
.pnl-cal .cal-table th:last-child, .pnl-cal .cal-table td.wk { width: 17%; }
.pnl-cal .cal-table th { font-size: 0.68rem; font-weight: 700; color: var(--text-muted); padding: 2px 0; }
.pnl-cal .cal-table td { height: 54px; vertical-align: top; border-radius: 8px; padding: 3px 2px 3px 4px; overflow: hidden; background: var(--surface-2); position: relative; }
.pnl-cal .cal-table td.out { background: transparent; }
.pnl-cal .cal-table td.plus { background: var(--win-bg); } .pnl-cal .cal-table td.minus { background: var(--loss-bg); }
.pnl-cal .cal-table .d { display: flex; justify-content: space-between; font-size: 0.66rem; color: var(--text-muted); }
.pnl-cal .cal-table .mk { font-style: normal; font-size: 0.7rem; font-weight: 800; }
.pnl-cal .cal-table td.plus .mk { color: var(--win); } .pnl-cal .cal-table td.minus .mk { color: var(--loss); }
.pnl-cal .cal-table .v { display: block; font-size: 0.66rem; font-weight: 800; line-height: 1.25; margin-top: 6px; letter-spacing: -0.02em; white-space: nowrap; }
.pnl-cal .cal-table td.wk { background: transparent; vertical-align: middle; text-align: center; font-size: 0.72rem; font-weight: 800; border-left: 2px solid var(--border); border-radius: 0; }
.pnl-cal .cal-note { margin: 8px 0 0; font-size: 0.7rem; color: var(--text-muted); line-height: 1.5; }
.pnl-cal .cal-table td.tap { cursor: pointer; }
.pnl-cal .cal-table td.sel { outline: 2px solid var(--accent); outline-offset: -2px; }
.pnl-cal .cal-hint { display: none; margin: 8px 0 0; font-size: 0.72rem; color: var(--text-muted); }
.pnl-cal.js .cal-hint { display: block; }
.pnl-cal .cal-details { margin-top: 6px; }
.pnl-cal .day-detail { margin-top: 10px; padding-top: 8px; border-top: 1px solid var(--border); }
.pnl-cal.js .day-detail { display: none; } .pnl-cal.js .day-detail.open { display: block; }
.pnl-cal .dh { display: flex; justify-content: space-between; align-items: baseline; margin: 0 0 4px; }
.pnl-cal .dh b { font-size: 0.95rem; color: var(--ink); } .pnl-cal .dh > span { font-size: 0.74rem; color: var(--text-muted); }
.pnl-cal .st-row { padding: 8px 0 6px; border-top: 1px solid var(--border); }
.pnl-cal .st-top { display: flex; align-items: center; gap: 8px; }
.pnl-cal .st-top .mk { font-weight: 800; width: 1.1em; text-align: center; }
.pnl-cal .st-top .nm { flex: 1; min-width: 0; } .pnl-cal .st-top .nm b { display: block; font-size: 0.9rem; line-height: 1.3; color: var(--ink); }
.pnl-cal .st-top .nm small { color: var(--text-muted); font-size: 0.7rem; }
.pnl-cal .st-top .amt { font-weight: 800; font-size: 0.92rem; white-space: nowrap; }
.pnl-cal .tag { font-size: 0.66rem; font-weight: 800; padding: 1px 7px; border-radius: 999px; margin-left: 4px; }
.pnl-cal .tag.b { background: var(--buy-bg); color: var(--buy-text); } .pnl-cal .tag.s { background: var(--sell-bg); color: var(--sell-text); } .pnl-cal .tag.o { background: var(--idle-bg); color: var(--idle); }
.pnl-cal .mon-stocks { margin-top: 14px; padding-top: 8px; border-top: 1px solid var(--border); }
.pnl-cal .sec { font-size: 0.78rem; font-weight: 700; color: var(--text-muted); margin: 0 0 6px; }
.pnl-cal .chips { display: flex; flex-wrap: wrap; gap: 6px; margin: 0 0 4px; }
.pnl-cal .chip { font-size: 0.72rem; padding: 3px 10px; border-radius: 999px; background: var(--surface-2); border: 1px solid var(--border); color: var(--text-muted); }
.pnl-cal .chip b { color: var(--text); }
.pnl-cal .mid-stocks summary { cursor: pointer; list-style: none; font-size: 0.78rem; font-weight: 700; color: var(--accent); padding: 8px 0 6px; border-top: 1px solid var(--border); }
.pnl-cal .mid-stocks summary::-webkit-details-marker { display: none; }
.pnl-cal .mid-stocks summary::before { content: "▸ "; } .pnl-cal .mid-stocks[open] summary::before { content: "▾ "; }
.pnl-cal .cal-hint2 { margin: 6px 0 0; font-size: 0.7rem; color: var(--text-muted); }
.pnl-cal .bar { position: relative; height: 6px; background: var(--surface-2); border-radius: 3px; margin-top: 5px; }
.pnl-cal .bar i { position: absolute; top: 0; height: 6px; border-radius: 3px; }
.pnl-cal .bar .c { position: absolute; left: 50%; top: -2px; width: 1px; height: 10px; background: var(--text-muted); }
.pnl-cal .bar i.p { left: 50%; background: var(--win); } .pnl-cal .bar i.m { right: 50%; background: var(--loss); }
@media (min-width: 700px) { .pnl-cal .cal-table td { height: 64px; } .pnl-cal .cal-table .v { font-size: 0.9rem; } }
"""

CAL_SCRIPT = """
(function () {
  var root = document.getElementById('pnl-cal');
  if (!root) return;
  var months = Array.prototype.slice.call(root.querySelectorAll('.cal-month'));
  var now = new Date(Date.now() + 9 * 3600 * 1000);
  var cur = now.getUTCFullYear() + '-' + ('0' + (now.getUTCMonth() + 1)).slice(-2);
  var idx = months.findIndex(function (m) { return m.dataset.month === cur; });
  if (idx < 0) idx = months.length - 1;
  function show() { months.forEach(function (m, i) { m.classList.toggle('active', i === idx); }); }
  root.querySelector('.cal-prev').addEventListener('click', function () { if (idx > 0) { idx--; show(); } });
  root.querySelector('.cal-next').addEventListener('click', function () { if (idx < months.length - 1) { idx++; show(); } });
  show();
  // 日付のタップで、銘柄別の内訳を開閉する（JSがなければ内訳は全日ぶん開いたまま）
  root.classList.add('js');
  function toggle(td) {
    var month = td.closest('.cal-month');
    var date = td.getAttribute('data-date');
    var panel = month.querySelector('.day-detail[data-date="' + date + '"]');
    if (!panel) return;
    var opening = !panel.classList.contains('open');
    Array.prototype.forEach.call(month.querySelectorAll('.day-detail.open'), function (p) { p.classList.remove('open'); });
    Array.prototype.forEach.call(month.querySelectorAll('td.sel'), function (c) { c.classList.remove('sel'); c.setAttribute('aria-expanded', 'false'); });
    if (opening) { panel.classList.add('open'); td.classList.add('sel'); td.setAttribute('aria-expanded', 'true'); }
  }
  Array.prototype.forEach.call(root.querySelectorAll('td.tap'), function (td) {
    td.addEventListener('click', function () { toggle(td); });
    td.addEventListener('keydown', function (e) { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); toggle(td); } });
  });
})();
"""
