param($job)
Add-Type -AssemblyName System.Speech
$d=Get-Content -LiteralPath $job -Raw -Encoding UTF8 | ConvertFrom-Json
$s=New-Object System.Speech.Synthesis.SpeechSynthesizer
try {
$s.SelectVoiceByHints([System.Speech.Synthesis.VoiceGender]::Female,[System.Speech.Synthesis.VoiceAge]::Adult,0,[Globalization.CultureInfo]'zh-CN')
$s.SetOutputToWaveFile($d.out)
$s.Speak([string]$d.text)
} finally {$s.Dispose()}
