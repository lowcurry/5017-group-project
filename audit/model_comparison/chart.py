"""Draw the CNY API-and-review comparison from the scored experiment."""
from __future__ import annotations

import argparse
import json
from math import ceil
from pathlib import Path

from reportlab.graphics import renderSVG
from reportlab.graphics.shapes import Drawing, Line, Rect, String
from reportlab.lib import colors

LABELS = {'deepseek-flash': 'DeepSeek Flash', 'qwen3.8-flash': 'Qwen 3.8 Flash',
          'qwen3.8-max': 'Qwen 3.8 Max', 'gpt-6.2-sol': 'GPT-6.2 Sol'}
INK = colors.HexColor('#1E242B')
SLATE = colors.HexColor('#5A6577')
GRID = colors.HexColor('#DDE4EB')
API = colors.HexColor('#1B365D')
REVIEW = colors.HexColor('#8AAABB')


def chart(summary, width=495):
    data = [(LABELS[model], row['recovery']) for model, row in summary['models'].items()]
    maximum = max(float(row['api_list_plus_labor_estimate_cny']) for _, row in data)
    tick = next((step for step in (1, 2, 5, 10, 20, 40, 80, 160, 320, 640) if maximum / step <= 5),
                ceil(maximum / 5))
    end = max(tick, ceil(maximum / tick) * tick)
    left, right = 88, width - 120
    scale = (right - left) / end
    bar_area = 24 * len(data)
    drawing = Drawing(width, 47 + bar_area)
    for amount in range(0, end + 1, tick):
        x = left + amount * scale
        drawing.add(Line(x, 27, x, 26 + bar_area, strokeColor=GRID, strokeWidth=.5))
        drawing.add(String(x, 16, str(amount), textAnchor='middle', fontName='Helvetica', fontSize=8, fillColor=SLATE))
    drawing.add(String((left + right) / 2, 3, 'CNY per scheduled model cohort', textAnchor='middle',
                       fontName='Helvetica', fontSize=8, fillColor=SLATE))
    drawing.add(Rect(left, 35 + bar_area, 8, 8, fillColor=API, strokeColor=None))
    drawing.add(String(left + 12, 35 + bar_area, 'List-price API', fontName='Helvetica', fontSize=8, fillColor=INK))
    drawing.add(Rect(left + 84, 35 + bar_area, 8, 8, fillColor=REVIEW, strokeColor=None))
    drawing.add(String(left + 96, 35 + bar_area, 'Estimated human review', fontName='Helvetica', fontSize=8, fillColor=INK))
    for index, (label, row) in enumerate(data):
        y = 37 + (len(data) - index - 1) * 24
        api = float(row['api_list_cny_known_usage'])
        review = float(row['labor_estimate_cny'])
        drawing.add(String(0, y - 2, label, fontName='Helvetica', fontSize=8.5, fillColor=INK))
        if api:
            drawing.add(Rect(left, y - 5, api * scale, 10, fillColor=API, strokeColor=None))
        if review:
            drawing.add(Rect(left + api * scale, y - 5, review * scale, 10, fillColor=REVIEW, strokeColor=None))
        drawing.add(String(right + 9, y - 2, f'{api + review:.2f}  |  {row["published_correct"]} releases',
                           fontName='Helvetica', fontSize=8.5, fillColor=INK))
    return drawing


def review_cost_chart(summary, width=495):
    data = [(LABELS[name], summary['models'][name]) for name in summary['model_order']]
    end = max(50, ceil(max(float(item['labor_estimate_cny']) for _, item in data) / 50) * 50)
    left, right = 92, width - 125
    scale = (right - left) / end
    drawing = Drawing(width, 28 + 24 * len(data))
    for amount in range(0, end + 1, 50):
        x = left + amount * scale
        drawing.add(Line(x, 26, x, 27 + 24 * len(data), strokeColor=GRID, strokeWidth=.5))
        drawing.add(String(x, 15, str(amount), textAnchor='middle', fontName='Helvetica', fontSize=8, fillColor=SLATE))
    drawing.add(String((left + right) / 2, 3, 'Estimated review labor (CNY per 54 decisions)',
                       textAnchor='middle', fontName='Helvetica', fontSize=8, fillColor=SLATE))
    for index, (label, metrics) in enumerate(data):
        y = 36 + (len(data) - index - 1) * 24
        cost = float(metrics['labor_estimate_cny'])
        drawing.add(String(0, y - 2, label, fontName='Helvetica', fontSize=8.5, fillColor=INK))
        drawing.add(Rect(left, y - 5, cost * scale, 10, fillColor=REVIEW, strokeColor=None))
        drawing.add(String(right + 9, y - 2, f'{cost:.2f}  |  {metrics["referrals"]} referrals',
                           fontName='Helvetica', fontSize=8.5, fillColor=INK))
    return drawing


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('summary', type=Path)
    parser.add_argument('output', type=Path)
    parser.add_argument('--review-only', action='store_true', help='Draw review labor for the current model results')
    args = parser.parse_args()
    summary = json.loads(args.summary.read_text(encoding='utf-8'))
    drawing = review_cost_chart(summary) if args.review_only else chart(summary)
    renderSVG.drawToFile(drawing, str(args.output))


if __name__ == '__main__':
    main()
