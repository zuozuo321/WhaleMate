from pathlib import PureWindowsPath

from app.paths import ROOT
from services.audio import model_base


def test_portable_audio_root():
    # 解压到短路径不能假设存在三层父目录，开发机上则继续沿用已安装的模型。
    for folder in (PureWindowsPath("F:/"), PureWindowsPath("F:/WhaleMate"), PureWindowsPath("F:/课程/演示/应用")):
        exe = folder / "WhaleMateV230.exe"
        assert model_base(exe, True) == folder
        assert model_base(exe, False) == ROOT
        assert model_base(folder / "dist" / "WhaleMateV230" / exe.name, True) == folder
