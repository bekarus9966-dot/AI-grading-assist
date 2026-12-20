"""Excel report of an AI-GradeAnalytics analysis: summary with a chart, students, raw scores, support and goals."""
from __future__ import annotations

from datetime import datetime
from io import BytesIO

from openpyxl import Workbook
from openpyxl.chart import BarChart, LineChart, Reference
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

INK = "1C2233"
ACCENT = "3A4FD6"
HEAD_FILL = PatternFill("solid", fgColor="EEF0FB")
LEVEL_FILL = {"high": PatternFill("solid", fgColor="E2F5EC"), "medium": PatternFill("solid", fgColor="FCF1DC"),
              "low": PatternFill("solid", fgColor="FBE5E4")}
LEVEL_FONT = {"high": Font(color="146B49", bold=True), "medium": Font(color="8A5A07", bold=True),
              "low": Font(color="A12F2B", bold=True)}
LEVEL_RU = {"high": "высокий", "medium": "средний", "low": "низкий"}
THIN = Border(bottom=Side(style="thin", color="E4E2DC"))
GOAL_RU = {"open": "в работе", "met": "достигнута", "missed": "не достигнута"}


def _header(ws, row: int, values: list[str]) -> None:
    for i, v in enumerate(values, 1):
        c = ws.cell(row=row, column=i, value=v)
        c.font = Font(bold=True, color=INK)
        c.fill = HEAD_FILL
        c.alignment = Alignment(vertical="center", wrap_text=True)
    ws.row_dimensions[row].height = 30


def _widths(ws, widths: list[int]) -> None:
    for i, w in enumerate(widths, 1):
        ws.column_dimensions[get_column_letter(i)].width = w


def _title(ws, text: str, sub: str) -> None:
    ws["A1"] = text
    ws["A1"].font = Font(size=16, bold=True, color=INK)
    ws["A2"] = sub
    ws["A2"].font = Font(color="687385")


def _pct_cell(ws, row: int, col: int, value, level: str | None = None) -> None:
    c = ws.cell(row=row, column=col, value=value / 100 if isinstance(value, (int, float)) else (value or "—"))
    if isinstance(value, (int, float)):
        c.number_format = "0.0%"
    if level:
        c.fill, c.font = LEVEL_FILL[level], LEVEL_FONT[level]
    c.alignment = Alignment(horizontal="center")
    c.border = THIN


def workbook(a: dict, title: str, goals: list[dict]) -> bytes:
    th = a["thresholds"]
    wb = Workbook()
    stamp = datetime.now().strftime("%d.%m.%Y %H:%M")
    works = a["works"]

    # ---------------------------------------------------------------- summary
    ws = wb.active
    ws.title = "Сводка"
    _title(ws, f"AI-GradeAnalytics — {title}", f"Отчёт от {stamp}. Порог сдачи {th['pass']:g}%, высокий уровень от "
                                               f"{th['high']:g}%, правило падения {th['drop']:g} п.п.")
    ws["A4"] = "Требования к данным"
    ws["A4"].font = Font(bold=True, color=ACCENT)
    r = 5
    for req in a["requirements"]:
        ws.cell(row=r, column=1, value=req["name"])
        ws.cell(row=r, column=2, value=req["value"])
        c = ws.cell(row=r, column=3, value="выполнено" if req["ok"] else "не выполнено")
        c.font = LEVEL_FONT["high" if req["ok"] else "low"]
        r += 1
    r += 1
    ws.cell(row=r, column=1, value="Группа по работам").font = Font(bold=True, color=ACCENT)
    r += 1
    _header(ws, r, ["Работа", "Учтено", "Без оценки", "Средний", "Медиана", "Сдали", "Высокий", "Средний ур.", "Низкий"])
    chart_top = r
    for w in works:
        r += 1
        ws.cell(row=r, column=1, value=w["name"]).border = THIN
        ws.cell(row=r, column=2, value=f"{w['counted']} из {w['students']}").border = THIN
        ws.cell(row=r, column=3, value=w["empty"]).border = THIN
        _pct_cell(ws, r, 4, w["mean"], None)
        _pct_cell(ws, r, 5, w["median"], None)
        _pct_cell(ws, r, 6, w["pass_rate"], None)
        for i, lv in enumerate(("high", "medium", "low")):
            c = ws.cell(row=r, column=7 + i, value=w["levels"][lv])
            c.fill, c.font, c.border = LEVEL_FILL[lv], LEVEL_FONT[lv], THIN
            c.alignment = Alignment(horizontal="center")
    chart_bottom = r
    gc = a["group_change"]
    if gc:
        r += 2
        ws.cell(row=r, column=1, value="Изменение от первой работы к последней, п.п.").font = Font(bold=True, color=ACCENT)
        r += 1
        _header(ws, r, ["Показатель", "Первая", "Последняя", "Разница, п.п."])
        for row in [{"criterion": "Средний результат", **gc["mean"]}, *gc["criteria"]]:
            r += 1
            ws.cell(row=r, column=1, value=row["criterion"]).border = THIN
            _pct_cell(ws, r, 2, row["first"])
            _pct_cell(ws, r, 3, row["last"])
            c = ws.cell(row=r, column=4, value=row["delta"])
            if row["delta"] is not None:
                c.font = LEVEL_FONT["high" if row["delta"] > 0 else "low" if row["delta"] < 0 else "medium"]
            c.alignment, c.border = Alignment(horizontal="center"), THIN
    fc = a.get("forecast")
    if fc:
        r += 2
        ws.cell(row=r, column=1, value=f"Прогноз к работе № {fc['horizon']}").font = Font(bold=True, color=ACCENT)
        r += 1
        ws.cell(row=r, column=1, value="Средний прогноз группы")
        _pct_cell(ws, r, 2, fc["mean"])
        r += 1
        ws.cell(row=r, column=1, value="Рискуют не набрать порог")
        ws.cell(row=r, column=2, value=len(fc["risk"]))
        r += 1
        ws.cell(row=r, column=1, value=fc["note"]).font = Font(italic=True, color="687385")
    _widths(ws, [44, 14, 14, 12, 12, 12, 11, 12, 11])

    if works:
        ch = BarChart()
        ch.type, ch.grouping, ch.overlap = "col", "stacked", 100
        ch.title, ch.y_axis.title = "Уровни по работам", "Обучающихся"
        ch.add_data(Reference(ws, min_col=7, max_col=9, min_row=chart_top, max_row=chart_bottom), titles_from_data=True)
        ch.set_categories(Reference(ws, min_col=1, min_row=chart_top + 1, max_row=chart_bottom))
        for s, color in zip(ch.series, ("1C8F63", "D4932A", "CF4A45")):
            s.graphicalProperties.solidFill = color
            s.graphicalProperties.line.solidFill = color
        ch.height, ch.width = 8, 16
        ws.add_chart(ch, "K4")

        ln = LineChart()
        ln.title, ln.y_axis.title = "Средний результат, %", "%"
        ln.add_data(Reference(ws, min_col=4, min_row=chart_top, max_row=chart_bottom), titles_from_data=True)
        ln.set_categories(Reference(ws, min_col=1, min_row=chart_top + 1, max_row=chart_bottom))
        ln.series[0].graphicalProperties.line.solidFill = ACCENT
        ln.series[0].graphicalProperties.line.width = 28000
        ln.y_axis.number_format = "0%"
        ln.height, ln.width = 8, 16
        ws.add_chart(ln, "K22")

    # ---------------------------------------------------------------- students
    ws = wb.create_sheet("Обучающиеся")
    horizon = fc["horizon"] if fc else None
    head = ["Обучающийся", *[w["name"] for w in works], "Разница, п.п.", f"Прогноз (работа № {horizon})", "Правила"]
    _header(ws, 1, head)
    for i, s in enumerate(a["students"], 2):
        ws.cell(row=i, column=1, value=s["name"]).border = THIN
        for j, w in enumerate(works, 2):
            res = s["results"][w["key"]]
            if res["pct"] is None:
                c = ws.cell(row=i, column=j, value="нет оценки")
                c.font, c.alignment, c.border = Font(italic=True, color="9AA3AF"), Alignment(horizontal="center"), THIN
            else:
                _pct_cell(ws, i, j, res["pct"], res["level"])
        col = len(works) + 2
        c = ws.cell(row=i, column=col, value=s["delta"])
        if s["delta"] is not None:
            c.font = LEVEL_FONT["high" if s["delta"] > 0 else "low" if s["delta"] < 0 else "medium"]
        c.alignment, c.border = Alignment(horizontal="center"), THIN
        f = s.get("forecast")
        _pct_cell(ws, i, col + 1, f["value"] if f else None, f["level"] if f else None)
        ws.cell(row=i, column=col + 2, value="; ".join(h["text"] for h in s["support"])).border = THIN
    _widths(ws, [30, *[16] * len(works), 14, 18, 70])
    ws.freeze_panes = "B2"

    # ---------------------------------------------------------------- raw scores
    ws = wb.create_sheet("Баллы по критериям")
    _header(ws, 1, ["Обучающийся", "Работа", "Критерий", "Балл", "Макс", "Процент"])
    names = {w["key"]: w["name"] for w in works}
    row = 2
    for s in a["students"]:
        for wk, crits in a["raw"].get(s["key"], {}).items():
            for c, v in crits.items():
                ws.cell(row=row, column=1, value=s["name"])
                ws.cell(row=row, column=2, value=names.get(wk, wk))
                ws.cell(row=row, column=3, value=c)
                ws.cell(row=row, column=4, value=v["score"] if v["score"] is not None else "пусто")
                ws.cell(row=row, column=5, value=v["max"])
                if v["score"] is not None:
                    p = round(100 * v["score"] / v["max"], 1)
                    lv = "high" if p >= th["high"] else "medium" if p >= th["pass"] else "low"
                    _pct_cell(ws, row, 6, p, lv)
                row += 1
    _widths(ws, [30, 30, 22, 10, 8, 11])
    ws.freeze_panes = "A2"
    ws.auto_filter.ref = f"A1:F{max(1, row - 1)}"

    # ---------------------------------------------------------------- support & goals
    ws = wb.create_sheet("Поддержка")
    _header(ws, 1, ["Обучающийся", "Правило", "Описание", "Последняя работа", "Разница, п.п."])
    row = 2
    for s in a["support"]:
        for h in s["rules"]:
            ws.cell(row=row, column=1, value=s["name"])
            ws.cell(row=row, column=2, value=h["rule"]).font = Font(bold=True)
            ws.cell(row=row, column=3, value=h["text"])
            _pct_cell(ws, row, 4, s["last"])
            ws.cell(row=row, column=5, value=s["delta"])
            row += 1
    if fc and fc["risk"]:
        row += 1
        ws.cell(row=row, column=1, value=f"Риск по прогнозу (работа № {fc['horizon']})").font = Font(bold=True, color=ACCENT)
        row += 1
        for x in fc["risk"]:
            ws.cell(row=row, column=1, value=x["name"])
            ws.cell(row=row, column=2, value="Прогноз")
            ws.cell(row=row, column=3, value=f"тренд {x['slope']:+g} п.п. за работу" if x["slope"] is not None else "одна работа")
            _pct_cell(ws, row, 4, x["value"], x["level"])
            row += 1
    _widths(ws, [30, 10, 70, 18, 14])

    ws = wb.create_sheet("Цели")
    _header(ws, 1, ["Обучающийся", "Задание", "Критерий", "Было", "Цель", "Результат", "Статус", "Назначено"])
    for i, g in enumerate(goals, 2):
        ws.cell(row=i, column=1, value=g["student_name"])
        ws.cell(row=i, column=2, value=f"#{g['task_id']} {g.get('task_title') or ''}")
        ws.cell(row=i, column=3, value=g["criterion"])
        _pct_cell(ws, i, 4, g["baseline_pct"])
        _pct_cell(ws, i, 5, g["target_pct"])
        _pct_cell(ws, i, 6, g["result_pct"], {"met": "high", "missed": "low"}.get(g["status"]))
        ws.cell(row=i, column=7, value=GOAL_RU.get(g["status"], g["status"]))
        ws.cell(row=i, column=8, value=str(g["created_at"])[:16].replace("T", " "))
    _widths(ws, [30, 34, 22, 10, 10, 12, 16, 18])

    buf = BytesIO()
    wb.save(buf)
    return buf.getvalue()
