"""表盘渲染：把主题配置画成 194x368 的背景图与各切片素材。

设计策略：**把视觉放在背景图，动态数据交给图层**。

设备对背景图是逐像素显示的，而 TEXT / SelectedRes 图层受固件字体、
对齐方式、数据可用性影响。因此卡片、图标、波形、刻度尺、分割线等
全部绘制进背景图，只有真正需要变化的内容交给图层：

======================  ==========================================
元素                    实现方式
======================  ==========================================
卡片 / 线稿图标        背景图静态像素
ECG 波形 / 刻度尺       背景图静态像素
冒号 / 日期斜杠 / 度符   背景图静态像素
小时 / 分钟             两套数字切片（SelectedRes）
日期 心率 睡眠 天气      TEXT + Container
步数 千卡 电量           TEXT + Container
======================  ==========================================

这样预览图与真机必然一致，也不会因固件不支持某个装饰性图层而出现空白。
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from PIL import Image, ImageDraw

from .icons import ICON_SIZE, draw_icon
from .theme import CJK, SANS, SANS_B, Theme, load_font

__all__ = ["SCREEN_W", "SCREEN_H", "MetricSlot", "render_background", "render_digit", "render_aod"]

SCREEN_W = 194
SCREEN_H = 368

#: 背景超采样倍数。4 倍可让 1px 细线与圆角在缩小后依然干净。
SUPERSAMPLE = 4


@dataclass(frozen=True)
class MetricSlot:
    """一个数据卡片槽位。

    value_type 为固件数据项编号，见 format.py 中的 DATA_* 常量。
    """

    icon: str
    label: str
    value_type: int
    #: 数值下方是否带单位后缀（静态绘制在背景上）。
    suffix: str = ""


#: 第一行：心率、睡眠、天气。
ROW1_METRICS = (
    MetricSlot("heart", "心率", 2),
    MetricSlot("moon", "睡眠", 142),
    MetricSlot("sun", "天气", 4, "°"),
)

#: 第二行：步数、千卡、电量。
ROW2_METRICS = (
    MetricSlot("steps", "步数", 0),
    MetricSlot("flame", "千卡", 1),
    MetricSlot("battery", "电量", 9),
)


def _font(path: str, size: float, scale: int = SUPERSAMPLE) -> object:
    return load_font(path, max(1, int(round(size * scale))))


def _text_center(draw: ImageDraw.ImageDraw, cx: float, y: float, text: str, font, fill) -> None:
    """以 cx 为中心绘制文本，y 为文本顶部。"""
    bbox = draw.textbbox((0, 0), text, font=font)
    draw.text((cx - (bbox[2] - bbox[0]) / 2 - bbox[0], y - bbox[1]), text, font=font, fill=fill)


def render_background(theme: Theme) -> Image.Image:
    """绘制主背景图（194x368）。

    所有装饰元素都在这里完成，设备会逐像素原样显示。
    """
    palette = theme.palette
    scale = SUPERSAMPLE
    width = SCREEN_W * scale
    height = SCREEN_H * scale
    image = Image.new("RGB", (width, height), palette.background)
    draw = ImageDraw.Draw(image)

    hairline_px = max(1, scale // 2)

    def hline(x1: float, x2: float, y: float, color) -> None:
        draw.rectangle(
            [int(x1 * scale), int(y * scale), int(x2 * scale), int(y * scale) + hairline_px],
            fill=color,
        )

    # ---------------- 页眉：竖锚 + 日期 + 状态点 ----------------
    draw.rectangle([int(14 * scale), int(10 * scale), int(16 * scale), int(30 * scale)],
                   fill=palette.accent)
    for index, x in enumerate((164, 170, 176)):
        radius = 1.4
        color = palette.accent if index == 0 else palette.surface_edge
        draw.ellipse(
            [int((x - radius) * scale), int((22 - radius) * scale),
             int((x + radius) * scale), int((22 + radius) * scale)],
            fill=color,
        )
    # 日期分隔斜杠：落在「月」(右对齐至 74) 与「日」(左对齐自 80) 之间的缝隙里
    slash_font = _font(SANS_B, 13)
    draw.text((int(75 * scale), int(15 * scale)), "/", font=slash_font,
              fill=palette.text_secondary)
    hline(14, 180, 40, palette.hairline)
    draw.rectangle([int(14 * scale), int(39 * scale), int(44 * scale), int(41 * scale)],
                   fill=palette.accent)

    # ---------------- 时间上方的刻度尺 ----------------
    for index, x in enumerate(range(14, 181, 6)):
        if 94 <= x <= 106:
            color, length = palette.accent, 7
        elif index % 5 == 0:
            color, length = palette.text_secondary, 6
        else:
            color, length = palette.surface_edge, 3
        draw.rectangle(
            [int(x * scale), int(52 * scale), int(x * scale) + hairline_px, int((52 + length) * scale)],
            fill=color,
        )

    # ---------------- 冒号：落在 97..109 的数字间隙里 ----------------
    for cy in (90, 118):
        radius = 2.2
        draw.ellipse(
            [int((103 - radius) * scale), int((cy - radius) * scale),
             int((103 + radius) * scale), int((cy + radius) * scale)],
            fill=palette.accent,
        )

    # ---------------- 时间下方的分割线 ----------------
    hline(14, 180, 152, palette.hairline)
    draw.rectangle([int(14 * scale), int(151 * scale), int(44 * scale), int(153 * scale)],
                   fill=palette.accent)

    # ---------------- 中段：小标题 + ECG 波形 ----------------
    # 标题左对齐，避免居中导致左侧被视口裁切
    draw.text((int(14 * scale), int(159 * scale)), "今日概览",
              font=_font(CJK, 8), fill=palette.text_secondary)
    radius = 1.8
    draw.ellipse(
        [int((176 - radius) * scale), int((163 - radius) * scale),
         int((176 + radius) * scale), int((163 + radius) * scale)],
        fill=palette.accent,
    )
    waveform = [
        (14, 180), (46, 180), (53, 180), (58, 173), (63, 188), (68, 162), (73, 180),
        (96, 180), (103, 180), (108, 173), (113, 188), (118, 162), (123, 180), (180, 180),
    ]
    draw.line([(int(x * scale), int(y * scale)) for x, y in waveform],
              fill=palette.accent_dim, width=max(1, int(1.5 * scale)), joint="curve")
    for x, color in ((14, palette.accent), (180, palette.surface_edge)):
        radius = 1.8
        draw.ellipse(
            [int((x - radius) * scale), int((180 - radius) * scale),
             int((x + radius) * scale), int((180 + radius) * scale)],
            fill=color,
        )

    # ---------------- 数据卡片 ----------------
    _render_cards(image, draw, theme, scale)

    # ---------------- 底部：分段能量刻度 ----------------
    for index in range(20):
        x = 14 + index * 8.4
        if index < 8:
            color = palette.accent
        elif index < 12:
            color = palette.accent_dim
        else:
            color = (26, 28, 33)
        draw.rectangle([int(x * scale), int(344 * scale), int((x + 5) * scale), int(347 * scale)],
                       fill=color)

    return image.resize((SCREEN_W, SCREEN_H), Image.LANCZOS)


def _render_cards(image: Image.Image, draw: ImageDraw.ImageDraw, theme: Theme, scale: int) -> None:
    """绘制两行共六张数据卡片。

    布局要点：图标独立占卡片顶部一行，数值在中，标签在下。
    这样固件渲染的数值层不会与图标重叠——早期版本把图标放在数值
    同一行的左侧，图标会压住数值，且图标几何越界会啃掉顶部色条。
    """
    palette = theme.palette
    label_font = _font(CJK, 8.5)

    rows = (
        (theme.card1_y, theme.row1_label_y, ROW1_METRICS),
        (theme.card2_y, theme.row2_label_y, ROW2_METRICS),
    )

    for row_index, (card_y, label_y, metrics) in enumerate(rows):
        edge = (50, 54, 62) if row_index == 0 else palette.surface_edge
        value_y = theme.row1_value_y if row_index == 0 else theme.row2_value_y
        for col_index, (cx, metric) in enumerate(zip(theme.card_columns, metrics)):
            x0 = cx - theme.card_width // 2
            # 第一张卡（心率）作为视觉焦点
            focus = row_index == 0 and col_index == 0
            accent = palette.accent if focus else palette.icon

            draw.rounded_rectangle(
                [int(x0 * scale), int(card_y * scale),
                 int((x0 + theme.card_width) * scale), int((card_y + theme.card_height) * scale)],
                radius=int(6 * scale), fill=palette.surface, outline=edge, width=max(1, scale // 2),
            )
            # 顶部强调条：只覆盖卡片左侧一小段，不与图标区域重叠
            draw.rectangle(
                [int(x0 * scale), int(card_y * scale),
                 int((x0 + (16 if focus else 10)) * scale), int((card_y + 2) * scale)],
                fill=accent,
            )

            # 图标：独立一行，位于卡片顶部强调条下方
            icon_x = x0 + (theme.card_width - ICON_SIZE) // 2
            icon_y = card_y + 5
            draw_icon(image, metric.icon, icon_x * scale, icon_y * scale, accent,
                      size=ICON_SIZE * scale)

            # 数值由固件在 row_value_y 渲染，背景图此处留空
            # 标签
            label = metric.label
            _text_center(draw, cx * scale, label_y * scale, label, label_font,
                         palette.text_secondary)
            # 单位后缀：画在数值右侧，与数值基线对齐
            if metric.suffix:
                suffix_font = _font(SANS_B, 9)
                suffix_bbox = draw.textbbox((0, 0), metric.suffix, font=suffix_font)
                draw.text((int((cx + 11) * scale - suffix_bbox[0]),
                           int((value_y + 5) * scale)),
                          metric.suffix, font=suffix_font,
                          fill=palette.text_secondary)


def render_digit(character: str, theme: Theme, color: tuple[int, int, int]) -> Image.Image:
    """生成一个数字切片。

    切片是**不透明**图（纯底色 + 数字），底色必须与它所在位置的
    背景色一致，否则真机上会出现明显的方块。
    """
    scale = SUPERSAMPLE
    width = theme.digit_width * scale
    height = theme.digit_height * scale
    image = Image.new("RGB", (width, height), theme.palette.background)
    draw = ImageDraw.Draw(image)

    font = _font(SANS_B, 48)
    bbox = draw.textbbox((0, 0), character, font=font)
    draw.text(
        ((width - (bbox[2] - bbox[0])) / 2 - bbox[0],
         (height - (bbox[3] - bbox[1])) / 2 - bbox[1]),
        character, font=font, fill=color,
    )
    return image.resize((theme.digit_width, theme.digit_height), Image.LANCZOS)


def render_aod(theme: Theme) -> Image.Image:
    """渲染息屏简图（506x960）。

    息屏只用描边时间 + 日期，亮像素尽量少。息屏可用数据项有白名单：
    时间、月、日、星期、温度、电量——步数、卡路里、心率、睡眠不在其中。
    """
    palette = theme.palette
    scale = 3
    width = SCREEN_W * scale
    height = SCREEN_H * scale
    image = Image.new("RGB", (width, height), palette.background)
    draw = ImageDraw.Draw(image)

    font = _font(SANS_B, 46)
    left, right = "01", "38"
    bbox_l = draw.textbbox((0, 0), left, font=font)
    bbox_r = draw.textbbox((0, 0), right, font=font)
    gap = 12 * scale
    w_left = bbox_l[2] - bbox_l[0]
    w_right = bbox_r[2] - bbox_r[0]
    x0 = (width - (w_left + gap + w_right)) / 2
    y0 = 118 * scale
    stroke = max(1, int(0.8 * scale))
    draw.text((x0 - bbox_l[0], y0 - bbox_l[1]), left, font=font, fill=palette.background,
              stroke_width=stroke, stroke_fill=(226, 232, 238))
    draw.text((x0 + w_left + gap - bbox_r[0], y0 - bbox_r[1]), right, font=font,
              fill=palette.background, stroke_width=stroke, stroke_fill=palette.accent)

    colon_x = x0 + w_left + gap / 2
    for cy in (y0 + 15 * scale, y0 + 34 * scale):
        radius = 2 * scale
        draw.ellipse([colon_x - radius, cy - radius, colon_x + radius, cy + radius],
                     fill=palette.accent)

    date_font = _font(CJK, 11)
    _text_center(draw, width / 2, 186 * scale, "11 / 05   周三", date_font, (176, 184, 194))
    draw.rectangle([int(72 * scale), int(330 * scale), int(122 * scale), int(331 * scale)],
                   fill=palette.accent)

    return image.resize((506, 960), Image.LANCZOS)
