"""SBI証券の取引結果CSVから、日ごとの実現損益を集計する（損益カレンダー用）。

承認済み設計（2026-11-20）:
    日の損益 = その日（約定日）に約定した「信用返済」の行の「受渡金額・決済損益」の合計。
        SBI証券が出す値そのままで、手数料を引いた後の金額。新規建て（損益の値がない行）は含めない。
        日をまたいで持ち越した建玉は、返済した日に計上する。
    保存するのは日付・損益・返済の件数と、銘柄別の内訳（銘柄コード・銘柄名・向き・損益・返済の件数）。
        株数・単価・約定価格は保存しない。銘柄別の内訳は、2026-12-03にユーザーが公開を承認（案A）。
        銘柄別 = 日付 × 銘柄コード × 向きごとの合計。向き: 返済売=買い建玉の決済→「買い」、返済買=売り建玉の決済→「売り」。
        銘柄別の損益の合計は、その日の日計（pnl）と必ず一致する。並びは損益の大きい順（同値は銘柄コード順）。
    同じ日付が再び取り込まれたら、その日を置き換える（何度取り込んでも同じ結果）。
"""

import csv
import io
import json
import unicodedata
from datetime import date, datetime
from pathlib import Path

CODE_COL, NAME_COL, TYPE_COL, DATE_COL, FEE_COL, PNL_COL = 0, 1, 3, 6, 10, 12


def _decode(raw: bytes) -> str:
    for enc in ("utf-8-sig", "cp932"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    raise ValueError("CSVの文字コードを判別できません（UTF-8またはShift-JISのみ対応）")


def _num(s: str) -> int | None:
    s = s.replace(",", "").replace("，", "").replace("−", "-").replace("▲", "-").strip()
    if s in ("", "--", "-"):
        return None
    try:
        return int(round(float(s)))
    except ValueError:
        return None


def _side(trade_type: str) -> str:
    """返済売＝買い建玉の決済→「買い」、返済買＝売り建玉の決済→「売り」。"""
    if "返済売" in trade_type:
        return "買い"
    if "返済買" in trade_type:
        return "売り"
    return "その他"


def _norm(text: str) -> str:
    return unicodedata.normalize("NFKC", text).strip()


def parse_daily_pnl(raw: bytes | str) -> dict[str, dict]:
    """CSVの中身から {日付: {"pnl": 損益, "trades": 返済の件数, "stocks": [銘柄別の内訳]}} を作る。"""
    text = raw if isinstance(raw, str) else _decode(raw)
    rows = list(csv.reader(io.StringIO(text)))
    days: dict[str, dict] = {}
    by_stock: dict[tuple[str, str, str], dict] = {}
    for r in rows[1:]:
        if len(r) <= PNL_COL or "返済" not in r[TYPE_COL]:
            continue
        pnl = _num(r[PNL_COL])
        if pnl is None:
            continue
        try:
            d = datetime.strptime(r[DATE_COL].strip(), "%Y/%m/%d").date().isoformat()
        except ValueError:
            continue
        cur = days.setdefault(d, {"pnl": 0, "trades": 0})
        cur["pnl"] += pnl
        cur["trades"] += 1
        code, side = _norm(r[CODE_COL]), _side(r[TYPE_COL])
        st = by_stock.setdefault((d, code, side), {"code": code, "name": _norm(r[NAME_COL]), "side": side, "pnl": 0, "n": 0})
        st["pnl"] += pnl
        st["n"] += 1
    for (d, _code, _side_), st in by_stock.items():
        days[d].setdefault("stocks", []).append(st)
    for v in days.values():
        v["stocks"].sort(key=lambda x: (-x["pnl"], x["code"], x["side"]))
    return days


def _load_day(v: dict) -> dict:
    day = {"pnl": int(v["pnl"]), "trades": int(v.get("trades", 0))}
    stocks = v.get("stocks")
    if stocks:  # 内訳が無い古い日は、キー自体を持たない
        day["stocks"] = [
            {"code": str(x["code"]), "name": str(x["name"]), "side": str(x["side"]), "pnl": int(x["pnl"]), "n": int(x.get("n", 0))}
            for x in stocks
        ]
    return day


def load_daily_pnl(path: Path) -> dict[str, dict]:
    """無い・壊れている場合は空の辞書。"""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return {k: _load_day(v) for k, v in data.get("days", {}).items()}
    except (OSError, ValueError, TypeError, KeyError, AttributeError):
        return {}


def merge_daily_pnl(existing: dict[str, dict], new: dict[str, dict]) -> dict[str, dict]:
    """新しいCSVに含まれる日付は置き換え、含まれない日付は残す。"""
    merged = dict(existing)
    merged.update(new)
    return dict(sorted(merged.items()))


def save_daily_pnl(path: Path, days: dict[str, dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {"updated": date.today().isoformat(), "days": dict(sorted(days.items()))}
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8")
