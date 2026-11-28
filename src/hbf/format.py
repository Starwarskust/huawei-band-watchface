"""华为穿戴表盘载荷（.hwt）二进制格式的编码器。

目标屏幕：194 x 368（分辨率代码 HWHD07），适用于
华为手环 6/7/8/9/10。

格式依据为对公开 .hwt 包的二进制观测归纳所得的事实性结论，
不包含任何厂商源代码或规范原文。详见 docs/FORMAT.md。

载荷结构::

    +--------------+------------+---------+----------------------+
    | header 16 B  | protobuf  | FAT    | body (图片区)         |
    +--------------+------------+---------+----------------------+

header 小端布局 ``<HHHHII>``：

===========  ======  =========================================
偏移          长度    含义
===========  ======  =========================================
0            2      version，必须为 2
2            2      prolen，protobuf 段字节数
4            2      fatlen，FAT 段字节数（每项 8 字节）
6            2      保留，0
8            4      bodylen，图片区字节数
12           4      保留，0
===========  ======  =========================================

自洽条件：``16 + prolen + fatlen + bodylen == len(payload)``。
"""

from __future__ import annotations

import hashlib
import struct
import zipfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable, Sequence

from PIL import Image

__all__ = [
    "SCREEN_W",
    "SCREEN_H",
    "SCREEN_CODE",
    "RESOURCE_CAP",
    "WATCHFACE_BIN",
    "Resource",
    "FaceSpec",
    "encode_pixels",
    "build_payload",
    "assemble_hwt",
]

SCREEN_W = 194
SCREEN_H = 368
SCREEN_CODE = "HWHD07"

#: 资源槽位 001 固定留给表盘切换界面的缩略图，系统按此尺寸取用。
RESOURCE_CAP = (126, 238)

#: 表盘本体在 .hwt 包内的条目名。
WATCHFACE_BIN = "com.huawei.watchface"

#: 图片区块头。BGRA（4 字节/像素）。同格式下另有 RGB565 变体，本项目不用。
_IMAGE_MARK = b"\x45\x23\x88\x88"

#: 图片区起始签名。
_BODY_SIG = b"\x55\x55\x55\x55\x01\x00\x00\x01"

#: RLE 组标记。
_RLE_MARK = b"\x89\x67\x45\x23"


# --------------------------------------------------------------------------
# 图片区：BGRA 游程编码
# --------------------------------------------------------------------------
def encode_pixels(image: Image.Image) -> bytes:
    """把图片编码为 BGRA 游程流。

    连续 4 个及以上相同像素写成一个 RLE 组（标记 + BGRA 4 字节 + 计数），
    不足 4 个则原样逐像素写出——3 字节的开销会让短游程反而变长。
    """
    raw = image.convert("RGBA").tobytes()
    total = len(raw) // 4
    out = bytearray()
    i = 0
    while i < total:
        pixel = raw[i * 4:i * 4 + 4]
        run = 1
        while i + run < total and raw[(i + run) * 4:(i + run) * 4 + 4] == pixel:
            run += 1
        r, g, b, a = pixel
        wire = bytes((b, g, r, a))
        if run > 3:
            out += _RLE_MARK + wire + struct.pack("<I", run)
        else:
            out += wire * run
        i += run
    return bytes(out)


def _image_block(image: Image.Image) -> bytes:
    """单张资源的容器：块头 + 宽高 + 像素流。"""
    width, height = image.size
    return _IMAGE_MARK + struct.pack("<HH", width, height) + encode_pixels(image)


# --------------------------------------------------------------------------
# protobuf 编码原语
# --------------------------------------------------------------------------
def _varint(value: int) -> bytes:
    out = bytearray()
    while True:
        byte = value & 0x7F
        value >>= 7
        if value:
            out.append(byte | 0x80)
        else:
            out.append(byte)
            return bytes(out)


def _tag(field: int, wire: int) -> bytes:
    return _varint((field << 3) | wire)


def pb_var(field: int, value: int) -> bytes:
    """变长整数字段。"""
    return _tag(field, 0) + _varint(value)


def pb_bytes(field: int, data: bytes | str) -> bytes:
    """长度定界字段（字符串或子消息）。"""
    if isinstance(data, str):
        data = data.encode("utf-8")
    return _tag(field, 2) + _varint(len(data)) + data


def _point(x: int, y: int) -> bytes:
    return pb_var(1, x) + pb_var(2, y)


def _rect(x: int, y: int, w: int, h: int) -> bytes:
    return pb_var(1, x) + pb_var(2, y) + pb_var(3, w) + pb_var(4, h)


def _color(r: int, g: int, b: int, a: int = 255) -> bytes:
    return pb_var(1, r) + pb_var(2, g) + pb_var(3, b) + pb_var(4, a)


# --------------------------------------------------------------------------
# 图层模型
# --------------------------------------------------------------------------
#: 环境模式：0 仅常亮 / 1 仅息屏 / 2 两者都渲染。
AMBIENT_NORMAL_ONLY = 0
AMBIENT_ONLY = 1
AMBIENT_BOTH = 2

#: Layer.draw_type
DRAW_TEXT = 0
DRAW_SINGLE = 1
DRAW_SELECTED = 2

#: 已观测到的数据项编号（value_type）。
DATA_STEPS = 0
DATA_CALORIES = 1
DATA_HEART_RATE = 2
DATA_TEMPERATURE = 4
DATA_BATTERY = 9
DATA_DAY = 17
DATA_MONTH = 51
DATA_HOUR_HIGH = 59
DATA_HOUR_LOW = 60
DATA_MINUTE_HIGH = 61
DATA_MINUTE_LOW = 62
DATA_SLEEP = 142
DATA_WEEKDAY = 231

#: 已观测到的固件字体编号（font_type）。
FONT_SMALL = 146
FONT_MEDIUM = 163
FONT_LARGE = 127


@dataclass
class Resource:
    """表盘中的一张图片资源。

    name 为三位数字字符串（"001"、"002"…），与 FAT 索引一一对应。
    """

    name: str
    image: Image.Image


@dataclass
class TextLayer:
    """由固件字体渲染的实时数据图层。

    实时数据必须挂在 :class:`Container` 内才会被渲染，
    直接挂在 Element 的 Layer 上会得到空白。
    """

    value_type: int
    rect: tuple[int, int, int, int]
    color: tuple[int, int, int] = (240, 244, 248)
    font_type: int = FONT_MEDIUM
    align: int = 1
    ambient_mode: int = AMBIENT_BOTH

    def to_bytes(self) -> bytes:
        body = pb_bytes(1, _rect(*self.rect))
        body += pb_bytes(2, _color(*self.color))
        body += pb_var(3, self.font_type)
        body += pb_var(4, self.align)
        body += pb_var(5, self.value_type)
        body += pb_var(7, self.ambient_mode)
        return body


@dataclass
class ImageLayer:
    """静态图片图层（背景、图标等）。"""

    resource: str
    x: int = 0
    y: int = 0
    ambient_mode: int = AMBIENT_BOTH

    def to_bytes(self) -> bytes:
        return pb_bytes(1, self.resource) + pb_bytes(2, _point(self.x, self.y)) + pb_var(5, self.ambient_mode)


@dataclass
class DigitLayer:
    """按数值选图的时间数字图层。

    只适合定长、取值域已知的数据。时间必须拆成
    高位/低位四个独立图层各配一套切片，否则真机只显示一位数字。
    """

    resources: Sequence[str]
    x: int
    y: int
    value_type: int
    ambient_mode: int = AMBIENT_BOTH

    def to_bytes(self) -> bytes:
        body = b"".join(pb_bytes(1, name) for name in self.resources)
        body += pb_bytes(2, _point(self.x, self.y))
        body += pb_var(3, self.value_type)
        body += pb_var(6, self.ambient_mode)
        return body


@dataclass
class Container:
    """实时数据容器。"""

    index: int
    rect: tuple[int, int, int, int]
    text: TextLayer

    def to_bytes(self) -> bytes:
        body = pb_var(1, self.index)
        body += pb_var(2, 0)
        body += pb_bytes(5, _rect(*self.rect))
        body += pb_bytes(6, self.text.to_bytes())
        body += pb_bytes(7, b"")
        body += pb_var(8, 10)
        return body


@dataclass
class Element:
    """表盘的一个功能分区。

    label 取值：0 背景 / 1 时间 / 3 数据容器。
    多个 Element 使用相同 label 会互相冲突，导致数据项不显示。
    """

    label: int
    layers: list[bytes] = field(default_factory=list)
    containers: list[Container] = field(default_factory=list)

    def to_bytes(self) -> bytes:
        body = pb_var(1, self.label) + pb_var(2, 0)
        for layer in self.layers:
            body += pb_bytes(5, layer)
        for container in self.containers:
            body += pb_bytes(8, container.to_bytes())
        return body


def _layer(index: int, draw_type: int, payload: bytes, field_no: int) -> bytes:
    return pb_var(1, index) + pb_var(2, draw_type) + pb_bytes(field_no, payload)


# --------------------------------------------------------------------------
# 载荷组装
# --------------------------------------------------------------------------
def build_payload(
    resources: Sequence[Resource],
    elements: Sequence[Element],
    title_en: str,
    title_cn: str,
) -> bytes:
    """把资源与图层组装成表盘本体载荷。"""
    proto = b"".join(pb_bytes(1, element.to_bytes()) for element in elements)
    proto += pb_bytes(2, title_en)
    proto += pb_bytes(3, title_cn)
    proto += pb_bytes(4, SCREEN_CODE)

    blocks: list[bytes] = []
    fat: list[tuple[int, int]] = []
    body = bytearray(_BODY_SIG)
    for resource in resources:
        block = _image_block(resource.image)
        fat.append((len(body), len(block)))
        body += block

    fat_bytes = b"".join(struct.pack("<II", offset, size) for offset, size in fat)
    header = struct.pack("<HHHHII", 2, len(proto), len(fat_bytes), 0, len(body), 0)
    payload = header + proto + fat_bytes + bytes(body)

    version, prolen, fatlen, _, bodylen, _ = struct.unpack_from("<HHHHII", payload, 0)
    assert 16 + prolen + fatlen + bodylen == len(payload), "载荷头部长度不自洽"
    assert version == 2, f"载荷版本应为 2，实为 {version}"
    return payload


# --------------------------------------------------------------------------
# .hwt 包组装
# --------------------------------------------------------------------------
#: ability.xml 为格式要求的固定声明常量（数据能力位图）。
#: 沿用已真机验证的取值；若按实际数据项重算，必须重新装机验证，
#: 否则可能出现数据项空白。
ABILITY_XML = (
    '<?xml version="1.0" encoding="UTF-8"?>\n        <attribute>\n'
    "            <dataType>00000000001000000000010001000000,"
    "00000000000000000000000000000000,0000000000000000000000</dataType>\n"
    "            <valueType>10001000000000000100000000000000,"
    "00000000000001000000011110000000,00000000000000000000000000000000,"
    "00000000000000000000000000000000,00001000000000000000000000000000,"
    "00000000000000000000000000000000,00000000000000000000000000000000,"
    "00000000000000000000000000000000,00000000000000000000000000000000,"
    "00000000000000000000000000000000,00000000000000000000000000000000,"
    "00000000000000000000000000000000,00000000000000000000000000000000,"
    "00000000000000000000000000000000,00000000000000000000000000000000,"
    "00000000000000000000000000000000,00000000000000000000000000000000,"
    "00000000000000000000000000000000,00000000000000000000000000000000,"
    "0000</valueType>\n"
    "            <xmlType>10101100000000000000000000000000,00</xmlType>\n"
    "        </attribute>"
)

#: hashCode 第 4 段为格式常量，在全部样本中仅有两种取值且与包内容无关。
HASH_TAIL = "A75D19EA7A43F155C52B564310E34E463A05BC2CC110326121290C645829106D"

_DESCRIPTION_TEMPLATE = """<?xml version="1.0" encoding="UTF-8"?>
<HwTheme>
    <title>{en}</title>
    <title-cn>{cn}</title-cn>
    <author>{author}</author>
    <designer>{designer}</designer>
    <screen>{screen}</screen>
    <version>{version}</version>
    <font>Default</font>
    <font-cn>默认</font-cn>
    <briefinfo>{{"zh_CN":"{brief}"}}</briefinfo>
</HwTheme>
"""


@dataclass
class FaceSpec:
    """一个 .hwt 表盘包的完整描述。"""

    title_en: str
    title_cn: str
    brief: str = "自定义表盘"
    author: str = "WZY"
    designer: str = "WZY"
    version: str = "2.2.1"


def assemble_hwt(
    payload: bytes,
    spec: FaceSpec,
    cover: bytes,
    icon_small: bytes,
    aod: bytes,
    out_path: str | Path,
) -> Path:
    """把载荷与预览图打包成可安装的 .hwt 文件。

    条目说明：

    * ``com.huawei.watchface`` —— 表盘本体
    * ``description.xml``     —— 标题、作者、屏幕标识、版本
    * ``ability.xml``         —— 数据能力位图声明
    * ``hashCode``            —— 四段大写 SHA-256，逗号分隔
    * ``preview/cover.jpg``   —— 完整表盘封面（506x960）
    * ``preview/icon_small.jpg`` —— 列表小图（206x390）
    * ``preview/aod.jpg``     —— 息屏简图（506x960），元素明显少于封面
    """
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)

    description = _DESCRIPTION_TEMPLATE.format(
        en=spec.title_en,
        cn=spec.title_cn,
        author=spec.author,
        designer=spec.designer,
        screen=SCREEN_CODE,
        version=spec.version,
        brief=spec.brief,
    ).encode("utf-8")
    ability = ABILITY_XML.encode("utf-8")

    hashes = [
        hashlib.sha256(description).hexdigest().upper(),
        hashlib.sha256(payload).hexdigest().upper(),
        hashlib.sha256(ability).hexdigest().upper(),
        HASH_TAIL,
    ]

    with zipfile.ZipFile(out_path, "w") as archive:
        archive.writestr("ability.xml", ability, compress_type=zipfile.ZIP_DEFLATED)
        archive.writestr(WATCHFACE_BIN, payload, compress_type=zipfile.ZIP_DEFLATED)
        archive.writestr("description.xml", description, compress_type=zipfile.ZIP_DEFLATED)
        archive.writestr("hashCode", ",".join(hashes).encode(), compress_type=zipfile.ZIP_DEFLATED)
        directory = zipfile.ZipInfo("preview/")
        directory.compress_type = zipfile.ZIP_STORED
        archive.writestr(directory, b"")
        archive.writestr("preview/cover.jpg", cover, compress_type=zipfile.ZIP_DEFLATED)
        archive.writestr("preview/aod.jpg", aod, compress_type=zipfile.ZIP_DEFLATED)
        archive.writestr("preview/icon_small.jpg", icon_small, compress_type=zipfile.ZIP_DEFLATED)

    return out_path


def resource_names(count: int, start: int = 1) -> list[str]:
    """生成从 ``start`` 起的连续三位资源名。"""
    return [f"{index + start:03d}" for index in range(count)]
