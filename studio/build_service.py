"""Toolchain discovery and native CMake build backend for LVGL Studio."""
from __future__ import annotations

import ctypes
import os
import shutil
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path
from threading import Event
from typing import Callable

from .settings_model import StudioSettings, FONT_KEYS, WIDGET_KEYS


class BuildError(RuntimeError):
    pass


@dataclass
class Toolchain:
    gcc: Path
    gxx: Path
    cmake: Path
    ninja: Path

    @property
    def path_env(self) -> str:
        dirs = [str(self.gcc.parent), str(self.ninja.parent)]
        dirs.append(os.environ.get("PATH", ""))
        return os.pathsep.join(dirs)


@dataclass
class BuildResult:
    success: bool
    output: str
    duration: float
    preview_exe: Path | None


def _find_executable(name: str, candidates: list[str | Path | None]) -> Path | None:
    found = shutil.which(name)
    if found:
        return Path(found)
    for candidate in candidates:
        if not candidate:
            continue
        p = Path(candidate)
        if p.is_file():
            return p.resolve()
    return None


def _pick(configured: str, name: str, candidates: list[str | Path | None]) -> Path | None:
    if configured:
        p = Path(configured)
        if p.is_file():
            return p.resolve()
    return _find_executable(name, candidates)


def short_path(path: Path | str) -> Path:
    """Return an ASCII 8.3 path when Windows can provide one.

    MinGW's linker cannot reliably handle non-ASCII installation paths. The
    8.3 alias is ASCII even when the real path contains Chinese characters.
    """
    p = Path(path)
    if os.name != "nt" or not p.exists():
        return p
    try:
        get_short = ctypes.windll.kernel32.GetShortPathNameW
        needed = get_short(str(p), None, 0)
        if not needed:
            return p
        buf = ctypes.create_unicode_buffer(needed + 1)
        if get_short(str(p), buf, needed + 1):
            return Path(buf.value)
    except Exception:
        pass
    return p


def _bundled_bin(engine_root: Path | None, name: str) -> Path | None:
    if engine_root is None:
        return None
    for base in (
        engine_root / "toolchain",
        engine_root / "toolchain" / "w64devkit",
        engine_root / "toolchain" / "mingw",
        engine_root / "toolchain" / "cmake",
        engine_root / "toolchain" / "ninja",
    ):
        candidate = base / "bin" / name
        if candidate.is_file():
            return candidate.resolve()
    return None


def detect_toolchain(settings: StudioSettings,
                     engine_root: Path | None = None) -> Toolchain:
    bundled_gcc = _bundled_bin(engine_root, "gcc.exe")
    bundled_gxx = _bundled_bin(engine_root, "g++.exe")
    bundled_cmake = _bundled_bin(engine_root, "cmake.exe")
    bundled_ninja = _bundled_bin(engine_root, "ninja.exe")

    gcc_candidates = [
        bundled_gcc,
        r"D:\CLion 2026.1.4\bin\mingw\bin\gcc.exe",
        r"C:\msys64\mingw64\bin\gcc.exe",
        r"D:\msys64\mingw64\bin\gcc.exe",
        r"C:\MinGW\bin\gcc.exe",
    ]
    gcc = _pick(settings.build.gcc, "gcc", gcc_candidates)
    if gcc is None:
        raise BuildError("找不到 gcc.exe；请在设置中指定 GCC 路径，或把 MinGW 加入 PATH。")

    gxx_path = Path(settings.build.gxx) if settings.build.gxx else (
        bundled_gxx if bundled_gxx is not None and gcc == bundled_gcc
        else gcc.parent / "g++.exe"
    )
    if not gxx_path.is_file():
        raise BuildError(f"找不到 g++.exe：{gxx_path}")

    cmake_candidates = [
        bundled_cmake,
        r"D:\STM32CubeCLT_1.22.0\CMake\bin\cmake.exe",
        r"C:\Program Files\CMake\bin\cmake.exe",
    ]
    cmake = _pick(settings.build.cmake, "cmake", cmake_candidates)
    if cmake is None:
        raise BuildError("找不到 cmake.exe；请在设置中指定 CMake 路径。")

    ninja_candidates = [
        bundled_ninja,
        r"D:\STM32CubeCLT_1.22.0\Ninja\bin\ninja.exe",
        r"C:\Program Files\Ninja\ninja.exe",
    ]
    ninja = _pick(settings.build.ninja, "ninja", ninja_candidates)
    if ninja is None:
        raise BuildError("找不到 ninja.exe；请在设置中指定 Ninja 路径。")

    return Toolchain(gcc=short_path(gcc), gxx=short_path(gxx_path),
                     cmake=short_path(cmake), ninja=short_path(ninja))


def _cmake_bool(value: bool) -> str:
    return "ON" if value else "OFF"


class BuildService:
    def __init__(self, settings: StudioSettings, engine_root: Path, workspace: Path):
        self.settings = settings
        self.engine_root = engine_root
        self.workspace = workspace
        self._process: subprocess.Popen[str] | None = None
        self._cancelled = False

    @property
    def build_dir(self) -> Path:
        return self.settings.build_directory(self.workspace)

    @property
    def preview_exe(self) -> Path:
        return self.build_dir / "bin" / "lvgl_preview.exe"

    def cancel(self) -> None:
        self._cancelled = True
        proc = self._process
        if proc and proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=2)
            except subprocess.TimeoutExpired:
                proc.kill()

    def _cmake_args(self, toolchain: Toolchain) -> list[str]:
        s = self.settings
        user_dir = short_path(s.user_source_dir(self.workspace))
        asset_dir = short_path(s.asset_directory(self.workspace))
        lvgl_dir = short_path(s.lvgl_source_dir(self.engine_root))
        conf_dir = s.advanced.lv_conf_dir
        if conf_dir:
            conf = Path(conf_dir)
            conf_dir = str(short_path(conf if conf.is_absolute() else self.workspace / conf))
        defines = ";".join(s.build.extra_defines)
        includes = ";".join(s.build.extra_include_dirs)
        log_level = f"LV_LOG_LEVEL_{s.lvgl.log_level}"
        default_font = f"&lv_font_{s.lvgl.default_font}"

        args = [
            str(short_path(toolchain.cmake)),
            "-S", str(short_path(self.engine_root)),
            "-B", str(short_path(self.build_dir)),
            "-G", "Ninja",
            f"-DCMAKE_BUILD_TYPE={s.build.build_type}",
            f"-DCMAKE_C_COMPILER={short_path(toolchain.gcc)}",
            f"-DCMAKE_CXX_COMPILER={short_path(toolchain.gxx)}",
            f"-DCMAKE_MAKE_PROGRAM={short_path(toolchain.ninja)}",
            f"-DSIM_USER_DIR={user_dir}",
            f"-DSIM_ASSET_DIR={asset_dir}",
            f"-DSIM_APP_ENTRY={s.build.entry}",
            f"-DSIM_BUILD_SAMPLE={_cmake_bool(s.build.sample)}",
            f"-DSIM_HAL_STUBS={_cmake_bool(s.build.hal_stubs)}",
            f"-DSIM_LVGL_DIR={lvgl_dir}",
            f"-DSIM_LV_CONF_DIR={conf_dir or ''}",
            f"-DSIM_EXTRA_DEFINES={defines}",
            f"-DSIM_EXTRA_INCLUDE_DIRS={includes}",
            f"-DSTUDIO_COLOR_DEPTH={s.display.color_depth}",
            f"-DSTUDIO_LV_MEM_KB={s.lvgl.mem_kb}",
            f"-DSTUDIO_LOG_ENABLE={_cmake_bool(s.lvgl.log_enabled)}",
            f"-DSTUDIO_LOG_LEVEL={log_level}",
            f"-DSTUDIO_DEFAULT_FONT={default_font}",
        ]
        for key in FONT_KEYS:
            args.append(f"-DSTUDIO_FONT_MONTSERRAT_{key}={_cmake_bool(s.lvgl.fonts.get(key, False))}")
        for key in WIDGET_KEYS:
            args.append(f"-DSTUDIO_USE_{key.upper()}={_cmake_bool(s.lvgl.widgets.get(key, False))}")
        return args

    def _run(self, args: list[str], output: list[str],
             on_line: Callable[[str], None] | None) -> int:
        self._cancelled = False
        env = os.environ.copy()
        toolchain = detect_toolchain(self.settings, self.engine_root)
        env["PATH"] = toolchain.path_env
        creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0
        line = " ".join(f'"{a}"' if " " in a else a for a in args)
        output.append(f"$ {line}\n")
        if on_line:
            on_line(f"$ {line}\n")

        self._process = subprocess.Popen(
            args,
            cwd=str(short_path(self.engine_root)),
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            bufsize=1,
            creationflags=creationflags,
        )
        assert self._process.stdout is not None
        for raw in self._process.stdout:
            output.append(raw)
            if on_line:
                on_line(raw)
        code = self._process.wait()
        self._process = None
        return code

    def build(self, on_line: Callable[[str], None] | None = None) -> BuildResult:
        started = time.time()
        output: list[str] = []
        try:
            toolchain = detect_toolchain(self.settings, self.engine_root)
            self.build_dir.mkdir(parents=True, exist_ok=True)
            configure_code = self._run(self._cmake_args(toolchain), output, on_line)
            if configure_code != 0:
                return BuildResult(False, "".join(output), time.time() - started, None)
            build_args = [
                str(toolchain.cmake),
                "--build", str(short_path(self.build_dir)),
                "--target", "lvgl_preview",
                "--parallel",
            ]
            build_code = self._run(build_args, output, on_line)
            success = build_code == 0 and self.preview_exe.is_file()
            if build_code == 0 and not self.preview_exe.is_file():
                output.append(f"[studio] build finished but executable is missing: {self.preview_exe}\n")
            return BuildResult(success, "".join(output), time.time() - started,
                               self.preview_exe if success else None)
        except BuildError as exc:
            output.append(f"[studio] {exc}\n")
            return BuildResult(False, "".join(output), time.time() - started, None)
        except OSError as exc:
            output.append(f"[studio] failed to start build: {exc}\n")
            return BuildResult(False, "".join(output), time.time() - started, None)

    def clean(self) -> None:
        import shutil as _shutil
        if self.build_dir.exists():
            _shutil.rmtree(self.build_dir, ignore_errors=True)
