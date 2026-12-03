#!/usr/bin/env python3
"""mmerge —— 探测输入参数，给出合并方案，打印或执行 ffmpeg 命令。

两条流水线共用一个骨架（探测 -> 定档 -> 逐段落盘 -> concat 拼接）：

    视频  copy / encode-minor / normalize，看几何与视频编码
    音频  copy / encode-minor / normalize，看编码、采样率、声道数

默认只出方案，不动文件；`--run` 才执行。`--groups` 把有序输入切成若干区间
分别出片，配合「先看参数表，再决定合不合、怎么分组」的交互流程。

用法见 ``--help``。
"""

import argparse
import itertools
import json
import os
import shlex
import shutil
import subprocess
import sys
import unicodedata
from collections.abc import Callable, Hashable, Sequence
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path
from typing import TypeVar

FFMPEG = "ffmpeg"
FFPROBE = "ffprobe"

T = TypeVar("T", bound=Hashable)

#: 无损编码。源全是无损时目标也走无损，绝不降到有损。
LOSSLESS = frozenset({"flac", "alac", "wavpack", "ape", "truehd", "mlp"})

#: 目标编码 -> 推荐封装
CONTAINER = {
    "mp3": "mp3",
    "aac": "m4a",
    "alac": "m4a",
    "flac": "flac",
    "vorbis": "ogg",
    "opus": "opus",
    "ac3": "ac3",
    "eac3": "eac3",
    "mp2": "mp2",
}

#: 重编码时需要显式指定的编码器（编码器名不一定等于编码名）
ENCODER = {"mp3": "libmp3lame", "aac": "aac", "flac": "flac"}

#: 视频重编码编码器。目标编码由多数派决定，编码器必须跟着目标编码走；
#: 写死 libx264 会在多数派是 hevc 时产出 hevc+h264 混编码的坏片。
VIDEO_ENCODER = {"h264": "libx264", "hevc": "libx265"}

#: hevc 的 level（H.265 表里 93 = 3.1、120 = 4.0），按像素数取够用的一档。
#: H.265 与 H.264 的 level 数值体系不同，不能共用 guess_level 的 3.1 / 4.0。
HEVC_LEVELS = [
    (983_040, 93),   # 3.1，覆盖 1280x720
    (2_228_224, 120),  # 4.0，覆盖 1920x1080
    (8_912_896, 150),  # 5.0，覆盖 4K
]

#: 各编码默认的重编码 preset。hevc 的 slow 在 720p 上比实时慢 20 倍，
#: 直接用 skill 的 slow 默认值会把 23 分钟素材编成 8 小时。
VIDEO_PRESET = {"h264": "slow", "hevc": "veryfast"}

MP4_SUFFIX = frozenset({".mp4", ".m4a", ".m4v", ".mov"})

#: 档位缩写，只为在差异行里省宽度
_PROFILE_SHORT = {
    "Constrained Baseline": "C.Baseline",
    "Baseline": "Baseline",
    "Main": "Main",
    "High": "High",
    "High 10": "High10",
    "High 4:2:2": "High422",
    "High 4:4:4 Predictive": "High444",
}

WORK_DIR = ".mmerge-tmp"

#: 命令条数超过这个数就折叠，避免 34 段的方案刷屏
COMMAND_FOLD = 6


# --------------------------------------------------------------------------- #
# 探测
# --------------------------------------------------------------------------- #
@dataclass
class Info:
    """单个输入文件的探测结果。音频文件除时长与音频字段外均为占位值。"""

    path: Path
    kind: str
    vcodec: str
    profile: str
    width: int
    height: int
    fps: Fraction
    pix_fmt: str
    sar: str
    color: str
    tb_den: int
    frames: int
    duration: float
    size: int
    acodec: str
    abitrate: int
    sample_rate: int
    channels: int
    #: hvcC / avcC 的参数集字节指纹。hevc 的 VPS/SPS/PPS 只在容器头里出现，
    #: 不像 h264 那样随 IDR 在流内重复，所以 copy 拼接要求它逐字节一致。
    extradata_hash: str = ""

    @property
    def res(self) -> str:
        return f"{self.width}x{self.height}"

    @property
    def fps_text(self) -> str:
        """帧率的可读形式，整数帧率不带 /1。"""
        return _fps_text(self.fps)

    @property
    def has_audio(self) -> bool:
        return self.acodec != "-"

    @property
    def audio_key(self) -> tuple[str, int, int]:
        """音频签名的三元组，判定一致性的最小集合。"""
        return (self.acodec, self.sample_rate, self.channels)

    @property
    def audio_text(self) -> str:
        if not self.has_audio:
            return "无音轨"
        return f"{self.acodec} {self.sample_rate}/{self.channels}ch"

    @property
    def kbps_text(self) -> str:
        return f"{self.abitrate // 1000}" if self.abitrate else "?"

    @property
    def mb_text(self) -> str:
        megabytes = self.size / 1e6
        if megabytes < 1:
            return f"{megabytes:.2f}"
        return f"{megabytes:.1f}" if megabytes < 10 else f"{megabytes:.0f}"


def _fps_text(frac: Fraction) -> str:
    """整数帧率不带 /1。"""
    if frac.denominator == 1:
        return str(frac.numerator)
    return f"{frac.numerator}/{frac.denominator}"


def _profile_text(profile: str) -> str:
    """档位缩写。判档不看它，但混档时要一眼看见。"""
    if not profile or profile == "-":
        return "-"
    return _PROFILE_SHORT.get(profile, profile)


def _split_den(text: str, default: int = 1) -> int:
    """把 "1/15360" 拆成 15360；无法解析时返回默认值。

    不用 try/except 捕获元组，是因为 ruff formatter 在 target-version 为
    py314 时会按 PEP 758 去掉括号，产出旧解释器无法解析的语法。
    """
    parts = str(text).split("/")
    if len(parts) != 2 or not parts[1].isdigit():
        return default
    value = int(parts[1])
    return value if value > 0 else default


def _parse_fps(text: str) -> Fraction:
    """解析 "30/1" 形式的帧率；无法解析或分母为零时返回 0。"""
    num, _, den = str(text).partition("/")
    if not num.isdigit() or not den.isdigit() or int(den) == 0:
        return Fraction(0)
    return Fraction(int(num), int(den))


def _int(source: object, default: int = 0) -> int:
    """把 ffprobe 里的字符串或整数转成 int，转不动给默认值。"""
    if source is None:
        return default
    try:
        return int(str(source))
    except ValueError:
        return default


def probe(path: Path) -> Info:
    """用 ffprobe 读一个文件的视频、音频与容器信息。"""
    try:
        result = subprocess.run(
            [
                FFPROBE,
                "-v",
                "error",
                "-print_format",
                "json",
                "-show_streams",
                "-show_format",
                "-show_data_hash",
                "sha256",
                str(path),
            ],
            capture_output=True,
            text=True,
            check=True,
        )
    except subprocess.CalledProcessError as exc:
        # capture_output=True 会把 ffprobe 的真正报错吞进 exc.stderr，不接住就只剩
        # 一坨 CalledProcessError traceback，用户看不到「到底是哪个文件、为什么读不了」。
        detail = (exc.stderr or "").strip() or f"ffprobe 退出码 {exc.returncode}"
        raise SystemExit(f"错误：ffprobe 无法读取 {path}\n{detail}") from None
    try:
        data = json.loads(result.stdout)
    except json.JSONDecodeError:
        raise SystemExit(f"错误：ffprobe 对 {path} 返回了无法解析的输出") from None
    streams = data.get("streams", [])

    # 封面图会以 mjpeg/png 视频流的形式挂在音频文件上，不能当真视频
    video = None
    for stream in streams:
        if stream.get("codec_type") != "video":
            continue
        disposition = stream.get("disposition") or {}
        if _int(disposition.get("attached_pic")) == 1:
            continue
        video = stream
        break
    audio = next((s for s in streams if s.get("codec_type") == "audio"), None)

    if video is None and audio is None:
        raise SystemExit(f"错误：{path} 既没有视频流也没有音频流")

    fmt = data.get("format", {})
    duration = 0.0
    carrier = video if video is not None else audio
    for source in (fmt.get("duration"), (carrier or {}).get("duration")):
        if source is None:
            continue
        try:
            duration = float(source)
        except ValueError:
            continue
        break

    if video is None:
        stream = audio or {}
        return Info(
            path=path,
            kind="audio",
            vcodec="-",
            profile="-",
            width=0,
            height=0,
            fps=Fraction(0),
            pix_fmt="-",
            sar="-",
            color="-",
            tb_den=_split_den(stream.get("time_base", "1/44100"), 44100),
            frames=0,
            duration=duration,
            size=_int(fmt.get("size")),
            acodec=str(stream.get("codec_name", "?")),
            abitrate=_int(stream.get("bit_rate")),
            sample_rate=_int(stream.get("sample_rate")),
            channels=_int(stream.get("channels")),
        )

    sar = video.get("sample_aspect_ratio") or "1:1"
    if sar == "N/A":
        sar = "1:1"

    return Info(
        path=path,
        kind="video",
        extradata_hash=str(video.get("extradata_hash", "")),
        vcodec=str(video.get("codec_name", "?")),
        profile=str(video.get("profile", "?")),
        width=_int(video.get("width")),
        height=_int(video.get("height")),
        fps=_parse_fps(video.get("r_frame_rate", "0/1")),
        pix_fmt=str(video.get("pix_fmt", "?")),
        sar=sar,
        color=str(video.get("color_space") or "unknown"),
        tb_den=_split_den(video.get("time_base", "1/15360")),
        frames=_int(video.get("nb_frames")),
        duration=duration,
        size=_int(fmt.get("size")),
        acodec=str(audio.get("codec_name", "-")) if audio else "-",
        abitrate=_int(audio.get("bit_rate")) if audio else 0,
        sample_rate=_int(audio.get("sample_rate")) if audio else 0,
        channels=_int(audio.get("channels")) if audio else 0,
    )


# --------------------------------------------------------------------------- #
# 通用小工具
# --------------------------------------------------------------------------- #
def hms(seconds: float) -> str:
    """秒数转 h:mm:ss.ss。"""
    hours, rest = divmod(seconds, 3600)
    minutes, secs = divmod(rest, 60)
    return f"{int(hours)}:{int(minutes):02d}:{secs:05.2f}"


def _uniq(values: list) -> list:
    """按首次出现顺序去重。"""
    seen = []
    for value in values:
        if value not in seen:
            seen.append(value)
    return seen


def _same(values: list) -> bool:
    """所有值是否一致。"""
    return len(_uniq(values)) == 1


def majority[T: Hashable](infos: list[Info], key: Callable[[Info], T]) -> T | None:
    """按累计时长占比选出主参数。"""
    totals: dict[T, float] = {}
    for info in infos:
        totals[key(info)] = totals.get(key(info), 0.0) + info.duration
    if not totals:
        return None
    return max(totals.items(), key=lambda kv: kv[1])[0]


def is_lossless(codec: str) -> bool:
    """是否无损编码；WAV 一类是 pcm_* 前缀。"""
    return codec in LOSSLESS or codec.startswith("pcm_")


def natural_container(codec: str) -> str:
    """按编码选一个能装的封装。未知编码退到 mka。"""
    if codec.startswith("pcm_"):
        return "wav"
    return CONTAINER.get(codec, "mka")


def guess_hevc_level(width: int, height: int) -> int:
    """按像素数估一个够用的 H.265 level（整数形式，93 = 3.1）。"""
    pixels = width * height
    for limit, level in HEVC_LEVELS:
        if pixels <= limit:
            return level
    return HEVC_LEVELS[-1][1]


def guess_level(width: int, height: int, fps: float) -> str:
    """按像素数与帧率估一个够用的 H.264 level。"""
    pixels = width * height
    if pixels <= 921_600 and fps <= 30:
        return "3.1"
    if pixels <= 2_073_600 and fps <= 30:
        return "4.0"
    if pixels <= 2_073_600:
        return "4.2"
    return "5.1"


def even(value: int) -> int:
    """yuv420p 要求偶数边长，奇数就补一。"""
    return value + (value % 2)


def _p(path: Path) -> str:
    """绝对路径的统一写法：正斜杠，Windows 与 POSIX 下都能直接喂给 ffmpeg。"""
    return path.resolve().as_posix()


def _temp_out(out: Path) -> Path:
    """最终输出的临时名：保留原扩展名，ffmpeg 才认得出封装。"""
    return out.with_name(f".{out.stem}.mmerge-tmp{out.suffix}")


def guard_output(out: Path, inputs: Sequence[Path]) -> None:
    """输出（含临时名）不得与任一输入同文件，否则 ffmpeg 的 -y 会毁掉源片。"""
    resolved_out = out.resolve()
    temp = _temp_out(resolved_out)
    for src in inputs:
        resolved_src = src.resolve()
        if resolved_out == resolved_src or temp == resolved_src:
            raise SystemExit(
                f"错误：输出 {out} 与输入 {src} 指向同一个文件，拒绝覆盖源片"
            )


def _parse_canvas(canvas: str) -> tuple[int, int]:
    """把 --canvas 的「宽x高」解析成两个正整数。

    原来直接 `(int(part) for part in canvas.lower().split("x"))`，遇到 "1080"、
    "1x2x3"、"a x b" 之类会抛未捕获的 ValueError 或解包数量错误——用户输入写错是
    最常见的失败路径，应该干净报错而不是甩 traceback。分词口径与原内联写法保持一致。
    """
    parts = canvas.lower().split("x")
    if len(parts) != 2:
        raise SystemExit(
            f"错误：--canvas 需要「宽x高」两个数，比如 1080x1920，收到的是 {canvas!r}"
        )
    try:
        width, height = int(parts[0]), int(parts[1])
    except ValueError:
        raise SystemExit(
            f"错误：--canvas 的宽高必须是整数，收到的是 {canvas!r}"
        ) from None
    if width <= 0 or height <= 0:
        raise SystemExit(f"错误：--canvas 的宽高必须是正整数，收到的是 {canvas!r}")
    return width, height


def _concat_line(entry: str) -> str:
    """拼出 concat 清单里的一行。

    普通路径（不含单引号）与旧写法逐字节一致；只有路径本身带 `'` 时才按 ffmpeg
    concat demuxer 的规则转义（`'` → `'\\''`），否则 `it's a clip.mp4` 这种合法
    文件名会把清单解析截断，产出静默错误的合并结果。
    """
    if "'" not in entry:
        return f"file '{entry}'"
    escaped = entry.replace("'", "'\\''")
    return f"file '{escaped}'"


# --------------------------------------------------------------------------- #
# 判定
# --------------------------------------------------------------------------- #
GEOMETRY_FIELDS = ("width", "height", "fps", "pix_fmt", "sar", "color")


def decide_video_mode(infos: list[Info]) -> str:
    """视频三档判定。

    音轨也必须一致：`-c copy` 拼接要求同一条轨道里编码相同。只差音轨时若让
    视频段直接 copy，成品会是一条混编码音轨，所以音轨差异一律走 normalize。

    hevc 还要看 hvcC 参数集：VPS/SPS/PPS 只在容器头里出现，不像 h264 那样
    随 IDR 在流内重复;不同来源的 hevc 即使编码名、分辨率、level 都一样，
    copy 拼接也会让解码器拿错参数集而报 cu_qp_delta 越界。所以 hevc 必须在
    extradata_hash 也一致时才允许 copy。
    """
    geometry_same = all(
        _same([getattr(info, field) for info in infos]) for field in GEOMETRY_FIELDS
    )
    audio_same = _same([info.audio_key for info in infos])
    target = majority(infos, lambda i: i.vcodec) or infos[0].vcodec
    hevc_hashes = [i.extradata_hash for i in infos if i.vcodec == "hevc"]
    # 目标编码是 hevc 且参数集不一致时，任何原样拷贝的 hevc 段都会和重编段
    # 拿不同的 SPS，必须整组重编到同一套参数，encode-minor 也不成立。
    hevc_mismatch = target == "hevc" and not _same(hevc_hashes)
    if geometry_same and audio_same and not hevc_mismatch:
        if _same([i.vcodec for i in infos]):
            return "copy"
        return "encode-minor"
    return "normalize"


def decide_audio_mode(infos: list[Info]) -> str:
    """音频三档：签名全同 copy；仅编码不同只重编少数；采样率或声道不同全重编。"""
    if _same([info.audio_key for info in infos]):
        return "copy"
    if _same([info.acodec for info in infos]):
        return "normalize"
    if _same([(info.sample_rate, info.channels) for info in infos]):
        return "encode-minor"
    return "normalize"


def _hits_canvas(infos: list[Info], width: int, height: int, fps: Fraction) -> bool:
    """素材是否已经就是目标画布与帧率。"""
    return all(
        (info.width, info.height) == (width, height) and info.fps == fps
        for info in infos
    )


def _x264_profile(info: Info) -> str:
    """把 ffprobe 的档位名映射成 libx264 认的取值。"""
    name = (info.profile or "").strip().lower()
    if not name:
        return "high"
    if name.startswith("constrained baseline"):
        return "baseline"
    if name.startswith("high"):
        return "high"
    if name.startswith("main"):
        return "main"
    if name.startswith("baseline"):
        return "baseline"
    return "high"


def _color_filter(color: str, codec: str) -> list[str]:
    """按源色彩空间补 VUI 标记。

    libx264 / libx265 的 -color_primaries / -color_trc 实测不写 VUI（输出仍是
    unknown），metadata 比特流滤镜才真的改 SPS，所以在编码这一步就挂上。
    只处理 bt709：Info 只探测到矩阵（color_space），BT.2020 的传输特性
    可能是 PQ 也可能是 HLG，猜错比不写更糟，所以其余情况原样留空。
    """
    if color != "bt709":
        return []
    if codec == "hevc":
        name = "hevc_metadata"
    elif codec == "h264":
        name = "h264_metadata"
    else:
        return []
    return [
        "-bsf:v",
        (
            f"{name}=colour_primaries=1:transfer_characteristics=1:"
            "matrix_coefficients=1"
        ),
    ]


# --------------------------------------------------------------------------- #
# 目标与计划
# --------------------------------------------------------------------------- #
@dataclass
class AudioTarget:
    """音频目标参数。encoder 为 None 表示流拷贝。"""

    codec: str
    encoder: str | None
    sample_rate: int
    channels: int
    bitrate_k: int | None
    lossless: bool

    @property
    def container(self) -> str:
        return natural_container(self.codec)

    @property
    def summary(self) -> str:
        if self.encoder is None:
            return f"{self.codec}（流拷贝）"
        if self.bitrate_k is None:
            return f"{self.codec}（{self.encoder}，无损）"
        return f"{self.codec}（{self.encoder}，{self.bitrate_k}k）"


@dataclass
class VideoTarget:
    """视频目标参数。"""

    codec: str
    canvas: tuple[int, int]
    fps: Fraction
    level: str
    preset: str
    crf: int
    tb_den: int
    pix_fmt: str
    audio: AudioTarget | None
    profile: str = "high"


def _conforms(info: Info, target: VideoTarget, vcodec: str) -> bool:
    """单段是否已与目标逐项相同，相同就能原样拷贝，不必重编。

    normalize 的初衷是「让所有段变成同一套参数」，但多数素材本来就等于目标
    （目标由最长段推导），重编它们只是白烧 CPU 并多压一代。只有真正偏离的段
    才需要过滤镜与编码。音轨按签名三元组比，档位（profile）不比：
    h264 的 SPS 随 IDR 在流内重复，混档位解码器能自行切换。
    """
    if info.vcodec != vcodec:
        return False
    if (info.width, info.height) != target.canvas:
        return False
    if info.fps != target.fps or str(info.pix_fmt) != target.pix_fmt:
        return False
    if info.sar not in ("1:1", "0:1"):
        return False
    if target.audio is None:
        return not info.has_audio
    if not info.has_audio:
        return False
    return info.audio_key == (
        str(target.audio.encoder),
        target.audio.sample_rate,
        target.audio.channels,
    )


@dataclass
class Plan:
    """判定结果与执行计划。"""

    kind: str
    mode: str
    out: Path
    reason: str
    duration: float
    target: VideoTarget | AudioTarget
    encodes: list[list[str]]
    concat: list[str]
    list_file: Path | None
    entries: list[str]
    work: Path
    label: str = ""


def _audio_bitrate(infos: list[Info], codec: str) -> int:
    """目标码率：跟住源码率并留 25% 余量，再夹到该编码的合理区间。

    只参考有损源——WAV 的 768 kbps 是 PCM 的裸速率，拿它定档会把 128k 的 mp3
    重编成 320k，白占体积又补不回信息。
    """
    lossy = [info.abitrate for info in infos if not is_lossless(info.acodec)]
    source = max(lossy, default=0) // 1000
    base = round(source * 1.25) if source else 192
    cap = 320 if codec == "mp3" else 256
    return min(max(base, 128), cap)


def _video_audio_target(infos: list[Info]) -> AudioTarget | None:
    """视频流水线的音轨目标：统一 AAC，采样率与声道取多数派。"""
    if any(not info.has_audio for info in infos):
        return None
    sample_rate = majority(infos, lambda i: i.sample_rate) or 44_100
    channels = majority(infos, lambda i: i.channels) or 2
    return AudioTarget(
        codec="aac",
        encoder="aac",
        sample_rate=sample_rate,
        channels=channels,
        bitrate_k=192,
        lossless=False,
    )


def _work_dir(out: Path, tag: str) -> Path:
    """中间目录；分组时按组分开，避免 list.txt 与分段互相覆盖。"""
    base = out.parent / WORK_DIR
    return base / tag if tag else base


def build_video_plan(
    infos: list[Info],
    out: Path,
    canvas: str | None,
    crf: int,
    preset: str | None,
    *,
    basis: list[Info] | None = None,
    label: str = "",
    work_tag: str = "",
) -> Plan:
    """按视频探测结果组装转码与拼接命令。

    ``basis`` 是「目标参数取谁为准」的集合：分组且要求组间一致时传全部输入，
    否则就是本组自己。判定始终只看本组，目标参数才看 basis。
    """
    basis_infos = basis or infos
    mode = decide_video_mode(infos)
    main = max(basis_infos, key=lambda i: i.duration)

    width, height = main.width, main.height
    if canvas:
        width, height = _parse_canvas(canvas)
    width, height = even(width), even(height)

    # 目标画布与素材对不上时，copy 与 encode-minor 都不成立（后者不过滤镜），
    # 只能整段归一化。指定 -c 或 --uniform 靠组间取齐时都会走到这里。
    forced = mode != "normalize" and not _hits_canvas(infos, width, height, main.fps)
    if forced:
        mode = "normalize"

    vcodec = majority(basis_infos, lambda i: i.vcodec) or main.vcodec
    track = [
        info
        for info in basis_infos
        if info.vcodec == vcodec and (info.width, info.height) == (width, height)
    ]
    tb_den = (track[0] if track else main).tb_den
    if vcodec == "hevc":
        level = str(guess_hevc_level(width, height))
        profile = "main"  # libx265 的 8-bit 4:2:0 档位，与源 Main 对齐
    else:
        level = guess_level(width, height, float(main.fps))
        profile = _x264_profile(main)
    # hevc 的 slow 在 720p 比实时慢 20 倍，走专门的快速默认；显式 -p 仍优先。
    if preset is None:
        preset = VIDEO_PRESET.get(vcodec, "slow")
    audio = _video_audio_target(basis_infos)
    vt = VideoTarget(
        codec=vcodec,
        canvas=(width, height),
        fps=main.fps,
        level=level,
        preset=preset,
        crf=crf,
        tb_den=tb_den,
        pix_fmt=str(main.pix_fmt),
        audio=audio,
        profile=profile,
    )

    if mode == "copy":
        reason = "参数一致，直接流拷贝，视频与音轨都原样保留"
    elif mode == "encode-minor":
        minor = [info for info in infos if info.vcodec != vcodec]
        codecs = "、".join(_uniq([info.vcodec for info in minor]))
        reason = f"仅视频编码不同 -> 重编 {len(minor)} 段（{codecs}），其余原样拷贝"
        if audio is None:
            reason += "；部分文件无音轨，输出改为纯视频（-an）"
    else:
        notes = []
        if forced:
            notes.append("目标画布或帧率与素材不一致，逐段归一化")
        if audio is None:
            notes.append("部分文件无音轨，输出改为纯视频（-an）")
        else:
            notes.append(f"音轨统一为 {audio.summary}")
        if vcodec == "hevc" and not _same(
            [i.extradata_hash for i in infos if i.vcodec == "hevc"]
        ):
            notes.append("hevc 参数集不一致，全部重编以统一 SPS")
        reason = "；".join(notes)

    work = _work_dir(out, work_tag)
    seg_dir = work / "segs"
    list_file = work / "list.txt"

    encodes: list[list[str]] = []
    entries: list[str] = []
    # hevc 参数集不一致时，没有任何一段能原样拷贝：拷贝段的 SPS 与重编段
    # 的不同，解码器会用错参数集。即使某段几何/音轨都等于目标也必须重编。
    hevc_must_reencode = (
        mode == "normalize"
        and vcodec == "hevc"
        and not _same([i.extradata_hash for i in infos if i.vcodec == "hevc"])
    )

    if mode == "copy":
        entries = [_p(info.path) for info in infos]
    else:
        vf = (
            f"scale={width}:{height}:force_original_aspect_ratio=decrease:"
            f"flags=bicubic,pad={width}:{height}:(ow-iw)/2:(oh-ih)/2:color=black,"
            f"setsar=1,fps={main.fps_text},format={main.pix_fmt}"
        )
        for info in infos:
            if mode == "encode-minor" and info.vcodec == vcodec:
                entries.append(_p(info.path))
                continue
            if (
                mode == "normalize"
                and _conforms(info, vt, vcodec)
                and not hevc_must_reencode
            ):
                # 这一段本来就等于目标，重编只会多压一代，直接原样进清单
                entries.append(_p(info.path))
                continue
            target = seg_dir / f"{info.path.stem}.mp4"
            guard_output(target, [info.path])
            cmd = [FFMPEG, "-y", "-i", _p(info.path)]
            if mode == "normalize":
                cmd += ["-vf", vf]
            cmd += [
                "-c:v",
                VIDEO_ENCODER.get(vcodec, "libx264"),
                "-preset",
                preset,
                "-crf",
                str(crf),
                "-pix_fmt",
                str(main.pix_fmt),
            ]
            if vcodec == "h264":
                cmd += ["-profile:v", vt.profile, "-level", level]
            else:
                # x265 用 -level 接受整数 level-idc（93 = 3.1）
                cmd += ["-level", level]
            cmd += _color_filter(str(main.color), vcodec)
            if audio is None:
                cmd += ["-an"]
            else:
                cmd += [
                    "-c:a",
                    str(audio.encoder),
                    "-b:a",
                    f"{audio.bitrate_k}k",
                    "-ar",
                    str(audio.sample_rate),
                    "-ac",
                    str(audio.channels),
                ]
            if target.suffix in MP4_SUFFIX:
                cmd += ["-video_track_timescale", str(tb_den)]
            cmd += [_p(target)]
            encodes.append(cmd)
            entries.append(_p(target))

    if mode == "normalize":
        kept = len(infos) - len(encodes)
        if kept:
            reason += f"；其中 {kept} 段本就与目标一致，直接拷贝"

    concat = [FFMPEG, "-y", "-f", "concat", "-safe", "0", "-i", _p(list_file)]
    concat += ["-c", "copy"]
    if out.suffix.lower() in MP4_SUFFIX:
        concat += ["-movflags", "+faststart", "-video_track_timescale", str(tb_den)]
    concat += [_p(out)]

    return Plan(
        kind="video",
        mode=mode,
        out=out,
        reason=reason,
        duration=sum(info.duration for info in infos),
        target=vt,
        encodes=encodes,
        concat=concat,
        list_file=list_file,
        entries=entries,
        work=work,
        label=label,
    )


def build_audio_plan(
    infos: list[Info],
    out: Path,
    bitrate_k: int | None,
    *,
    basis: list[Info] | None = None,
    label: str = "",
    work_tag: str = "",
) -> Plan:
    """按音频探测结果组装转码与拼接命令。"""
    missing = [info.path.name for info in infos if not info.has_audio]
    if missing:
        raise SystemExit(f"错误：以下文件没有音频流 -> {', '.join(missing)}")

    basis_infos = basis or infos
    mode = decide_audio_mode(infos)
    main = majority(basis_infos, lambda i: i.acodec) or infos[0].acodec
    sample_rate = max(info.sample_rate for info in basis_infos)
    channels = max(info.channels for info in basis_infos)

    # 目标签名不在本组既有签名里时不能流拷贝：拷贝出来的采样率/声道会与
    # 另一组的成品对不上，组间就接不起来。
    if mode == "encode-minor" and (sample_rate, channels) not in {
        (info.sample_rate, info.channels) for info in infos
    }:
        mode = "normalize"

    codec, encoder, bit = main, None, None
    if mode == "copy":
        reason = "音频参数一致，直接流拷贝"
    elif all(is_lossless(info.acodec) for info in infos):
        codec, encoder, bit = "flac", "flac", None
        reason = "源均为无损，目标保持无损（flac）"
    elif main == "mp3" and sample_rate <= 48_000:
        codec, encoder = "mp3", "libmp3lame"
        bit = bitrate_k or _audio_bitrate(infos, codec)
        reason = f"主编码为 mp3，重编码仍回到 mp3（{bit}k）"
    else:
        codec, encoder = "aac", "aac"
        bit = bitrate_k or _audio_bitrate(infos, codec)
        reason = f"重编码统一为 aac（{bit}k）"

    if bitrate_k is not None and encoder is not None:
        bit = bitrate_k
        reason = f"按指定码率重编码为 {codec}（{bit}k）"

    container = natural_container(codec)
    if out.suffix.lower().lstrip(".") != container:
        out = out.with_suffix(f".{container}")

    audio = AudioTarget(
        codec=codec,
        encoder=encoder,
        sample_rate=sample_rate,
        channels=channels,
        bitrate_k=bit,
        lossless=encoder == "flac",
    )

    work = _work_dir(out, work_tag)
    seg_dir = work / "segs"
    list_file = work / "list.txt"

    encodes: list[list[str]] = []
    entries: list[str] = []

    if mode == "copy":
        entries = [_p(info.path) for info in infos]
    else:
        for info in infos:
            if mode == "encode-minor" and info.acodec == codec:
                entries.append(_p(info.path))
                continue
            target = seg_dir / f"{info.path.stem}.{container}"
            guard_output(target, [info.path])
            cmd = [FFMPEG, "-y", "-i", _p(info.path)]
            cmd += ["-map", "0:a:0", "-c:a", str(encoder)]
            if bit is not None:
                cmd += ["-b:a", f"{bit}k"]
            if codec == "flac":
                cmd += ["-compression_level", "8"]
            cmd += [
                "-ar",
                str(sample_rate),
                "-ac",
                str(channels),
                "-af",
                "aresample=async=1:first_pts=0",
                _p(target),
            ]
            encodes.append(cmd)
            entries.append(_p(target))

    concat = [FFMPEG, "-y", "-f", "concat", "-safe", "0", "-i", _p(list_file)]
    concat += ["-c", "copy", "-map", "0:a:0"]
    if out.suffix.lower() in MP4_SUFFIX:
        concat += ["-movflags", "+faststart"]
    concat += [_p(out)]
    joined_by_filter = False

    # raw flac 封装不接受拼接后的比特流：-c copy 会把原文件 STREAMINFO 的块长套到
    # 后续数据上，解码器报 blocksize 越界，成品只认第一段。改走 concat 滤镜，
    # flac 对 flac 重编是无损的，代价可忽略。
    if codec == "flac":
        joined_by_filter = True
        graph = "".join(f"[{index}:a]" for index in range(len(entries)))
        graph += f"concat=n={len(entries)}:v=0:a=1[a]"
        concat = [FFMPEG, "-y"]
        for entry in entries:
            concat += ["-i", entry]
        concat += ["-filter_complex", graph, "-map", "[a]"]
        concat += ["-c:a", "flac", "-compression_level", "8", _p(out)]
        reason += "；拼接走 concat 滤镜（raw flac 无法 copy 拼接）"

    return Plan(
        kind="audio",
        mode=mode,
        out=out,
        reason=reason,
        duration=sum(info.duration for info in infos),
        target=audio,
        encodes=encodes,
        concat=concat,
        list_file=None if joined_by_filter else list_file,
        entries=entries,
        work=work,
        label=label,
    )


# --------------------------------------------------------------------------- #
# 表格：text 用于终端，md 给对话里直接贴
# --------------------------------------------------------------------------- #
def _display_width(text: str) -> int:
    """终端/等宽字体下的显示宽度：中日韩全角字符占两格。"""
    return sum(2 if unicodedata.east_asian_width(ch) in "WFA" else 1 for ch in text)


def _fit(text: str, width: int, right: bool) -> str:
    """按显示宽度补齐到指定列宽，right 为右对齐。"""
    gap = " " * max(0, width - _display_width(text))
    return gap + text if right else text + gap


def _short(name: str, limit: int = 34) -> str:
    """文件名过长时截断，避免个别长名把整张表撑歪。"""
    return name if len(name) <= limit else name[: limit - 3] + "..."


def render_table(
    head: list[str], rows: list[list[str]], numeric: set[int], fmt: str
) -> list[str]:
    """把表头与数据行渲染成 text 或 markdown 表格。"""
    widths = []
    for index, title in enumerate(head):
        cells = [_display_width(title)] + [_display_width(row[index]) for row in rows]
        # markdown 的分隔行至少要三个字符（:-- 或 --:），窄列也得撑到这个宽度
        widths.append(max(max(cells), 3))

    lines = []
    if fmt == "md":
        cells = [_fit(title, widths[i], i in numeric) for i, title in enumerate(head)]
        lines.append("| " + " | ".join(cells) + " |")
        marks = ["---:" if i in numeric else ":---" for i in range(len(head))]
        cells = [_fit(marks[i], widths[i], False) for i in range(len(head))]
        lines.append("| " + " | ".join(cells) + " |")
        for row in rows:
            cells = [_fit(row[i], widths[i], i in numeric) for i in range(len(head))]
            lines.append("| " + " | ".join(cells) + " |")
        return lines

    cells = [_fit(title, widths[i], i in numeric) for i, title in enumerate(head)]
    lines.append("  ".join(cells))
    lines.append("  ".join("-" * width for width in widths))
    for row in rows:
        cells = [_fit(row[i], widths[i], i in numeric) for i in range(len(head))]
        lines.append("  ".join(cells))
    return lines


VIDEO_HEAD = ["#", "文件", "编码", "分辨率", "帧率", "帧数", "时长", "音轨", "MB"]
VIDEO_NUMERIC = {0, 4, 5, 8}
AUDIO_HEAD = ["#", "文件", "编码", "采样率", "声道", "kbps", "时长", "MB"]
AUDIO_NUMERIC = {0, 3, 4, 5, 7}


def input_table(infos: list[Info], kind: str, fmt: str) -> list[str]:
    """输入参数表：一段一行，列是判定真正用到的那些。"""
    rows = []
    for index, info in enumerate(infos, 1):
        if kind == "video":
            rows.append(
                [
                    str(index),
                    _short(info.path.name),
                    info.vcodec,
                    info.res,
                    info.fps_text,
                    str(info.frames),
                    hms(info.duration),
                    info.audio_text,
                    info.mb_text,
                ]
            )
        else:
            rows.append(
                [
                    str(index),
                    _short(info.path.name),
                    info.acodec,
                    str(info.sample_rate),
                    str(info.channels),
                    info.kbps_text,
                    hms(info.duration),
                    info.mb_text,
                ]
            )
    if kind == "video":
        return render_table(VIDEO_HEAD, rows, VIDEO_NUMERIC, fmt)
    return render_table(AUDIO_HEAD, rows, AUDIO_NUMERIC, fmt)


def _diff_rows(infos: list[Info], kind: str) -> list[tuple[str, list, bool]]:
    """差异检测行：标签、取值列表、是否参与定档。"""
    if kind == "video":
        return [
            ("视频编码", [i.vcodec for i in infos], True),
            # 档位不参与定档：实测 h264 混 High / C.Baseline 走 copy
            # 仍逐帧像素一致（SPS 在流内随 IDR 重复）。但成品头里只有
            # 首段的档位，必须让人看见分歧，而不是替人判断能不能拼。
            ("档位", [_profile_text(i.profile) for i in infos], False),
            ("分辨率", [i.res for i in infos], True),
            ("帧率", [i.fps_text for i in infos], True),
            ("像素格式", [i.pix_fmt for i in infos], True),
            ("SAR", [i.sar for i in infos], True),
            ("色彩空间", [i.color for i in infos], True),
            # hevc 的 VPS/SPS/PPS 只在容器头，参数集不同时 copy 拼接必坏
            (
                "hevc参数集",
                [
                    i.extradata_hash[:12] or "-"
                    for i in infos
                    if i.vcodec == "hevc"
                ],
                any(i.vcodec == "hevc" for i in infos),
            ),
            ("音频编码", [i.acodec for i in infos], True),
            ("采样率", [i.sample_rate for i in infos], True),
            ("声道数", [i.channels for i in infos], True),
        ]
    return [
        ("音频编码", [i.acodec for i in infos], True),
        ("采样率", [i.sample_rate for i in infos], True),
        ("声道数", [i.channels for i in infos], True),
        ("码率", [i.kbps_text for i in infos], False),
    ]


def _diff_lines(infos: list[Info], kind: str) -> list[str]:
    rows = _diff_rows(infos, kind)
    width = max(_display_width(row[0]) for row in rows)
    lines = []
    for name, values, decisive in rows:
        unique = _uniq(values)
        flag = ("OK  " if len(unique) == 1 else "DIFF") if decisive else "info"
        shown = " | ".join(str(value) for value in unique)
        lines.append(f"  [{flag}] {_fit(name, width, False)}  {shown}")
    return lines


# --------------------------------------------------------------------------- #
# 方案描述
# --------------------------------------------------------------------------- #
def _target_text(plan: Plan) -> str:
    """一句话说清这个目标要产出什么参数。"""
    target = plan.target
    if isinstance(target, VideoTarget):
        width, height = target.canvas
        if plan.mode == "copy":
            return f"{width}x{height} 原样拷贝"
        codec_label = "H.264" if target.codec == "h264" else "H.265"
        return (
            f"{width}x{height} {_fps_text(target.fps)} fps "
            f"{codec_label} CRF{target.crf} {target.preset}"
        )
    text = f"{target.codec} {target.sample_rate}/{target.channels}ch"
    if target.bitrate_k:
        text += f" {target.bitrate_k}k"
    return text


def _target_key(plan: Plan) -> tuple:
    """组间可比的目标签名：只看画布/帧率或采样率/声道，不看模式。

    copy 与 normalize 的目标文本不同，但画布一致时两组仍能接起来，
    所以这里比的是参数字面值，而不是描述文字。
    """
    target = plan.target
    if isinstance(target, VideoTarget):
        return ("video", *target.canvas, target.fps)
    return ("audio", target.sample_rate, target.channels)


def _plan_lines(plan: Plan) -> list[str]:
    """判定结果的可读描述。"""
    lines: list[str] = []
    if plan.mode == "copy":
        lines.append("  模式        [copy] 参数一致 -> 流拷贝，零重编码")
        lines.append("  参数        -c copy")
    elif plan.mode == "encode-minor":
        lines.append("  模式        [encode-minor] 仅编码不同 -> 只重编少数段")
    else:
        scope = "几何或音轨" if plan.kind == "video" else "采样率或声道"
        lines.append(f"  模式        [normalize] {scope}不一致 -> 只重编不一致的段")

    target = plan.target
    if isinstance(target, VideoTarget):
        width, height = target.canvas
        encoder = VIDEO_ENCODER.get(target.codec, "libx264")
        encode = (
            f"-c:v {encoder} -preset {target.preset} -crf {target.crf} "
            f"-profile:v {target.profile} -level {target.level}"
        )
        if plan.mode == "copy":
            lines.append(f"  分辨率      {width}x{height}（原样）")
            lines.append(f"  帧率        {_fps_text(target.fps)} fps")
            lines.append("  音频        原样保留")
        else:
            lines.append(f"  画布        {width}x{height}（等比缩放 + 居中补黑边）")
            lines.append(f"  帧率        {_fps_text(target.fps)} fps CFR")
            lines.append(f"  编码参数    {encode}")
            audio = target.audio
            if audio is None:
                lines.append("  音频        无（-an）")
            else:
                lines.append(
                    f"  音频        {audio.summary} {audio.sample_rate}/{audio.channels}ch"
                )
        lines.append(f"  时间基      -video_track_timescale {target.tb_den}")
    else:
        lines.append(f"  编码        {target.summary}")
        lines.append(f"  采样率      {target.sample_rate}")
        lines.append(f"  声道        {target.channels}")
        lines.append(f"  封装        .{target.container}")
    lines.append(f"  说明        {plan.reason}")
    return lines


def _print_commands(plan: Plan, verbose: bool) -> None:
    """打印确切命令；条数多时折叠，避免几十段素材刷屏。"""
    if not verbose and len(plan.encodes) > COMMAND_FOLD:
        print(f"  {len(plan.encodes)} 条转码 + 1 条拼接（加 -v 展开）")
        return
    for cmd in plan.encodes:
        print("  " + shlex.join(cmd))
    if plan.encodes and plan.list_file is not None:
        print()
        print(f"  # concat 清单 -> {plan.list_file}")
        for entry in plan.entries:
            print(f"  {_concat_line(entry)}")
        print()
    print("  " + shlex.join(plan.concat))


def report_inputs(infos: list[Info], kind: str, fmt: str) -> None:
    """输入参数表 + 差异检测。交互流程的第一屏就是这两块。"""
    total = sum(info.duration for info in infos)
    label = "视频" if kind == "video" else "音频"
    print("=" * 78)
    print(f" 输入分析（{len(infos)} 段{label}，合计 {hms(total)}）")
    print("=" * 78)
    for line in input_table(infos, kind, fmt):
        print(line)
    print()
    print("-" * 78)
    print(" 差异检测")
    print("-" * 78)
    for line in _diff_lines(infos, kind):
        print(line)
    print()


def report_plan(plan: Plan, verbose: bool) -> None:
    """单份计划的判定与命令。"""
    label = "视频" if plan.kind == "video" else "音频"
    print("-" * 78)
    print(f" 方案判定（{label}，整段合并）")
    print("-" * 78)
    for line in _plan_lines(plan):
        print(line)
    print()
    print("-" * 78)
    print(" 生成命令")
    print("-" * 78)
    _print_commands(plan, verbose)
    print()
    print(f"  输出 -> {plan.out}")


def report_groups(
    jobs: list[tuple[list[Info], Plan]], verbose: bool, uniform: bool
) -> None:
    """分组方案总表：一组一行，外加每组一句说明。"""
    print("-" * 78)
    print(" 分组方案")
    print("-" * 78)
    head = ["组", "段数", "时长", "模式", "目标参数", "输出"]
    numeric = {1}
    rows = [
        [
            plan.label,
            str(len(subset)),
            hms(plan.duration),
            plan.mode,
            _target_text(plan),
            plan.out.name,
        ]
        for subset, plan in jobs
    ]
    for line in render_table(head, rows, numeric, "text"):
        print(line)
    print()
    for _, plan in jobs:
        print(f"  {plan.label}：{plan.reason}")
    canvases = _uniq([_target_key(plan) for _, plan in jobs])
    if len(canvases) > 1 and not uniform:
        print()
        print("  注意：各组目标参数不同。要组间一致（后续还能再拼接），加 --uniform。")
    if verbose:
        print()
        print("-" * 78)
        print(" 生成命令")
        print("-" * 78)
        for _, plan in jobs:
            print(f"  # 组 {plan.label} -> {plan.out.name}")
            _print_commands(plan, verbose)
            print()


# --------------------------------------------------------------------------- #
# 执行与校验
# --------------------------------------------------------------------------- #
def execute(plan: Plan) -> int:
    """执行计划：先逐段转码，再拼接。"""
    # segs/ 必须无条件建好：ffmpeg 打不开输出文件时返回 127，看起来像「找不到命令」，
    # 实际原因是父目录不存在，排查时极易误判。
    seg_dir = plan.work / "segs"
    seg_dir.mkdir(parents=True, exist_ok=True)
    if plan.list_file is not None:
        plan.list_file.write_text(
            "".join(f"{_concat_line(entry)}\n" for entry in plan.entries),
            encoding="utf-8",
        )
    # 拼接命令的末参在真正执行时才换成临时文件：预览里仍显示用户给的输出名，
    # 实际先落临时文件再原子替换，避免 -y 把目标写成半截或覆盖到输入源片。
    temp_out = _p(_temp_out(plan.out))
    final = len(plan.encodes)
    for index, cmd in enumerate([*plan.encodes, plan.concat]):
        if index == final:
            cmd = [*cmd[:-1], temp_out]
        shown = plan.out.name if index == final else Path(cmd[-1]).name
        print(f"[执行] {shown}")
        code = subprocess.run(cmd, check=False).returncode
        if code != 0:
            print(f"!! 失败（退出码 {code}）：{shlex.join(cmd)}", file=sys.stderr)
            return code
    os.replace(temp_out, plan.out)
    return 0


def verify(plan: Plan, out: Path) -> None:
    """拼接后读一遍输出，核对参数与时长。"""
    info = probe(out)
    size = out.stat().st_size / 1e6
    print()
    print("=" * 78)
    title = f" 结果校验（组 {plan.label}）" if plan.label else " 结果校验"
    print(title)
    print("=" * 78)
    if plan.kind == "video":
        print(
            f"  编码        {info.vcodec} {info.profile} {info.res} {info.fps_text} fps"
        )
        print(f"  帧数        {info.frames}")
    else:
        print(f"  编码        {info.acodec} {info.sample_rate}Hz {info.channels}ch")
    print(f"  时长        {hms(info.duration)}")
    print(f"  体积        {size:.1f} MB")
    print(f"  音轨        {info.audio_text}")

    drift = info.duration - plan.duration
    tolerance = max(0.25, plan.duration * 0.005)
    flag = "OK  " if abs(drift) <= tolerance else "WARN"
    print(f"  时长偏差    [{flag}] {drift:+.2f}s（源合计 {hms(plan.duration)}）")


# --------------------------------------------------------------------------- #
# 分组
# --------------------------------------------------------------------------- #
def parse_groups(text: str, total: int) -> list[tuple[int, int]]:
    """解析 "1-11,12-25,26-34" 这类区间；必须升序且互不重叠。"""
    groups: list[tuple[int, int]] = []
    for chunk in text.split(","):
        item = chunk.strip()
        if not item:
            continue
        left, _, right = item.partition("-")
        start = _int(left)
        end = _int(right) if right else start
        if start < 1 or end > total or start > end:
            raise SystemExit(f"错误：分组 {item} 超出 1..{total} 或起止颠倒")
        groups.append((start, end))
    if not groups:
        raise SystemExit("错误：--groups 没有解析出任何区间")
    for (_, prev_end), (start, _) in itertools.pairwise(groups):
        if start <= prev_end:
            raise SystemExit("错误：分组区间必须升序且不重叠")
    return groups


def group_out(base: str | None, kind: str, start: int, end: int) -> Path:
    """分组输出名：<基名>-01-11.<扩展名>。"""
    suffix = f"-{start:02d}-{end:02d}"
    if base:
        path = Path(base)
        ext = path.suffix or (".mp4" if kind == "video" else ".mka")
        return path.with_name(f"{path.stem}{suffix}{ext}")
    default = "merged.mp4" if kind == "video" else "merged.mka"
    path = Path(default)
    return path.with_name(f"{path.stem}{suffix}{path.suffix}")


# --------------------------------------------------------------------------- #
# 入口
# --------------------------------------------------------------------------- #
def _crf(value: str) -> int:
    """argparse type: x264 CRF is an integer in 0-63 (lower = better quality)."""
    try:
        number = int(value)
    except ValueError:
        raise argparse.ArgumentTypeError("crf 必须是 0-63 的整数") from None
    if not 0 <= number <= 63:
        raise argparse.ArgumentTypeError(f"crf 必须是 0-63 的整数，收到 {value}")
    return number


def _bitrate(value: str) -> int:
    """argparse type: audio bitrate is a positive integer in kbps."""
    try:
        number = int(value)
    except ValueError:
        raise argparse.ArgumentTypeError("音频码率必须是正整数（kbps）") from None
    if number <= 0:
        raise argparse.ArgumentTypeError(f"音频码率必须是正整数（kbps），收到 {value}")
    return number


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="mmerge",
        description=(
            "探测帧率、分辨率或采样率，给出最省的 ffmpeg 拼接方案。"
            "默认只打印方案，加 --run 才执行。"
        ),
    )
    parser.add_argument("inputs", nargs="+", help="按播放顺序给出的输入文件")
    parser.add_argument("-o", "--out", default=None, help="输出文件，默认按类型推导")
    parser.add_argument(
        "-c", "--canvas", default=None, help="强制画布 WxH，如 1080x1920（仅视频）"
    )
    parser.add_argument(
        "-q", "--crf", type=_crf, default=18, help="视频 CRF（0-63），默认 18"
    )
    parser.add_argument(
        "-p",
        "--preset",
        default=None,
        help="视频 preset，默认 h264=slow、hevc=veryfast（hevc 的 slow 极慢）",
    )
    parser.add_argument(
        "-b",
        "--audio-bitrate",
        type=_bitrate,
        default=None,
        help="重编码音频码率（正整数 kbps），默认跟住源码率",
    )
    parser.add_argument(
        "--audio-only",
        action="store_true",
        help="只合并音轨；视频文件会先抽掉画面",
    )
    parser.add_argument(
        "--groups",
        default=None,
        help="按序号区间分组各自出片，如 1-11,12-25,26-34（升序、不重叠）",
    )
    parser.add_argument(
        "--uniform",
        action="store_true",
        help="分组时让各组共用一套目标参数（画布/帧率/音轨），便于后续再拼",
    )
    parser.add_argument(
        "-f",
        "--format",
        choices=("text", "md"),
        default="text",
        help="表格格式：text 给终端，md 用于在对话里直接贴",
    )
    parser.add_argument("-v", "--verbose", action="store_true", help="展开全部命令")
    parser.add_argument("--run", action="store_true", help="真正执行")
    args = parser.parse_args(argv)

    for tool in (FFMPEG, FFPROBE):
        if shutil.which(tool) is None:
            print(f"错误：找不到 {tool}，请先安装 ffmpeg", file=sys.stderr)
            return 127

    paths = [Path(name) for name in args.inputs]
    for path in paths:
        if not path.is_file():
            print(f"错误：文件不存在 -> {path}", file=sys.stderr)
            return 1

    infos = [probe(path) for path in paths]
    kinds = _uniq([info.kind for info in infos])
    if len(kinds) > 1 and not args.audio_only:
        mixed = "、".join(f"{i.path.name}({i.kind})" for i in infos)
        print(
            "错误：视频与纯音频文件不能拼进同一条轨道。\n"
            f"  探测结果：{mixed}\n"
            "  两条路：加 --audio-only 只合并音轨；或先给纯音频配上画面。",
            file=sys.stderr,
        )
        return 2

    kind = "audio" if args.audio_only else str(kinds[0])

    # -o 不带扩展名时 ffmpeg 猜不出封装，报 Unable to choose an output format；
    # 而且 suffix 为空会让 +faststart 与 video_track_timescale 一起被跳过。
    # 视频档没有可推导的目标编码（copy 档原样保留），只能补默认值；
    # 音频档后面会按自然容器改写，这里给的只是占位。
    if args.out and not Path(args.out).suffix:
        args.out = str(
            Path(args.out).with_suffix(".mp4" if kind == "video" else ".mka")
        )

    basis = infos if args.uniform else None

    jobs: list[tuple[list[Info], Plan]] = []
    if args.groups:
        for start, end in parse_groups(args.groups, len(infos)):
            subset = infos[start - 1 : end]
            label = f"{start:02d}-{end:02d}"
            out = group_out(args.out, kind, start, end)
            jobs.append(
                (
                    subset,
                    make_plan(kind, subset, out, args, basis, label),
                )
            )
    else:
        default = "merged.mp4" if kind == "video" else "merged.mka"
        out = Path(args.out) if args.out else Path(default)
        jobs.append((infos, make_plan(kind, infos, out, args, None, "")))

    for _, plan in jobs:
        guard_output(plan.out, [info.path for info in infos])

    report_inputs(infos, kind, args.format)
    if args.groups:
        report_groups(jobs, args.verbose, args.uniform)
        unused = len(infos) - sum(len(subset) for subset, _ in jobs)
        if unused:
            print(f"  含 {unused} 个未纳入分组的文件，不会被合并。")
    else:
        report_plan(jobs[0][1], args.verbose)

    if not args.run:
        print()
        print("  以上为预览。加 --run 实际执行：")
        parts = ["mmerge.py"]
        if args.out:
            parts += ["-o", args.out]
        if args.groups:
            parts += ["--groups", args.groups]
        if args.uniform:
            parts.append("--uniform")
        parts.append("--run")
        parts += args.inputs
        print("    " + " ".join(parts))
        return 0

    for subset, plan in jobs:
        if plan.label:
            print()
            print(f"### 组 {plan.label}（{len(subset)} 段 -> {plan.out.name}）")
        print()
        code = execute(plan)
        if code != 0:
            return code
        verify(plan, plan.out)
    return 0


def make_plan(
    kind: str,
    infos: list[Info],
    out: Path,
    args: argparse.Namespace,
    basis: list[Info] | None,
    label: str,
) -> Plan:
    """按类型分派到对应的计划构造器。"""
    if kind == "video":
        return build_video_plan(
            infos,
            out,
            args.canvas,
            args.crf,
            args.preset,
            basis=basis,
            label=label,
            work_tag=label,
        )
    return build_audio_plan(
        infos,
        out,
        args.audio_bitrate,
        basis=basis,
        label=label,
        work_tag=label,
    )


if __name__ == "__main__":
    sys.exit(main())
