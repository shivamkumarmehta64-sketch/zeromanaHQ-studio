# -*- mode: python ; coding: utf-8 -*-
from PyInstaller.utils.hooks import collect_all

datas = [('D:/youtubechannel/desktop_ui', 'desktop_ui'), ('D:/youtubechannel/STYLE refrence/video_watermark.png', 'STYLE refrence'), ('D:/youtubechannel/STYLE refrence/zeromanahq_custom_logo.png', 'STYLE refrence'), ('D:/youtubechannel/STYLE refrence/zeromanahq_logo.ico', 'STYLE refrence'), ('D:/youtubechannel/STYLE refrence/style_profile.json', 'STYLE refrence')]
binaries = []
hiddenimports = ['app_paths', 'copyright_guard', 'daily_copilot', 'drive_uploader', 'google_auth', 'hermes_agent', 'job_manager', 'manga_converter', 'media_pipeline', 'project_manager', 'quality_rater', 'setup_oauth', 'studio_mcp', 'style_analyzer', 'transformer_agent', 'youtube_uploader', 'yt_research_engine', 'yt_studio_ai', 'yt_studio_control', 'yt_dlp', 'edge_tts', 'gtts', 'av', 'cv2', 'librosa', 'scenedetect', 'fastapi', 'pydantic', 'starlette']
tmp_ret = collect_all('webview')
datas += tmp_ret[0]; binaries += tmp_ret[1]; hiddenimports += tmp_ret[2]
tmp_ret = collect_all('clr_loader')
datas += tmp_ret[0]; binaries += tmp_ret[1]; hiddenimports += tmp_ret[2]
tmp_ret = collect_all('pythonnet')
datas += tmp_ret[0]; binaries += tmp_ret[1]; hiddenimports += tmp_ret[2]
tmp_ret = collect_all('imageio_ffmpeg')
datas += tmp_ret[0]; binaries += tmp_ret[1]; hiddenimports += tmp_ret[2]
tmp_ret = collect_all('uvicorn')
datas += tmp_ret[0]; binaries += tmp_ret[1]; hiddenimports += tmp_ret[2]
tmp_ret = collect_all('faster_whisper')
datas += tmp_ret[0]; binaries += tmp_ret[1]; hiddenimports += tmp_ret[2]
tmp_ret = collect_all('ctranslate2')
datas += tmp_ret[0]; binaries += tmp_ret[1]; hiddenimports += tmp_ret[2]
tmp_ret = collect_all('onnxruntime')
datas += tmp_ret[0]; binaries += tmp_ret[1]; hiddenimports += tmp_ret[2]


a = Analysis(
    ['D:/youtubechannel/studio_desktop.py'],
    pathex=['D:/youtubechannel'],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=['gradio', 'tkinter'],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='ZeroManaHQ_Studio',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=['D:/youtubechannel/STYLE refrence/zeromanahq_logo.ico'],
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=True,
    upx_exclude=[],
    name='ZeroManaHQ_Studio',
)
