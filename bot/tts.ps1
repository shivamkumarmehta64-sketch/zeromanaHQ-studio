# ZENKURO TTS — offline Windows System.Speech (David/Zira). No network, no API key.
# Doctrine chain is Gemini TTS -> kokoro-onnx; this is the zero-setup fallback that
# works today with no installs. Swap the engine later without touching callers.
# Usage: powershell -File bot/tts.ps1 -Text "..." -Out out/voice.wav [-Voice "Microsoft Zira"]
param(
  [Parameter(Mandatory=$true)][string]$Text,
  [Parameter(Mandatory=$true)][string]$Out,
  [string]$Voice = "Microsoft David"
)
Add-Type -AssemblyName System.Speech
$synth = New-Object System.Speech.Synthesis.SpeechSynthesizer
try { $synth.SelectVoice($Voice) } catch { Write-Warning "Voice '$Voice' not found, using default." }
$synth.Rate = 0
$synth.Volume = 100
$dir = Split-Path -Parent $Out
if ($dir -and -not (Test-Path -LiteralPath $dir)) { New-Item -ItemType Directory -Force -Path $dir | Out-Null }
$synth.SetOutputToWaveFile($Out)
$synth.Speak($Text)
$synth.Dispose()
Write-Output "TTS OK: $Out"
