# NOTE: run from the repository root.
# Sharded bench runner (local-only). Splits a goal file into N shards and runs
# N concurrent prover benches with staggered starts (avoids the isabelle-server
# cold-start race). Same protocol per goal; only concurrency changes.
# Usage: .\run_shards.ps1 -File <goals.txt> -Shards 4 -ExtraArgs "--reranker both --sledge --timeout 200"
param(
  [Parameter(Mandatory=$true)][string]$File,
  [int]$Shards = 4,
  [string]$ExtraArgs = "--reranker both --sledge --timeout 200",
  [string]$Session = "",     # e.g. MiniF2F_Base
  [string]$Dirs = "",        # e.g. /cygdrive/e/LGAT_2/datasets/mini_f2f
  [switch]$GateOff           # disable the premises relevance gate (control runs)
)
$py = ".\.venv\Scripts\python.exe"
$goals = Get-Content $File -Encoding UTF8 | Where-Object { $_.Trim() -ne "" }  # explicit: PS5.1 default is ANSI and mojibakes UTF-8 goals
$base = [IO.Path]::GetFileNameWithoutExtension($File)
$jobs = @()
for ($i = 0; $i -lt $Shards; $i++) {
  $shardGoals = @(); for ($j = $i; $j -lt $goals.Count; $j += $Shards) { $shardGoals += $goals[$j] }
  if ($shardGoals.Count -eq 0) { continue }
  $shardFile = ".\tmp\${base}_shard$i.txt"
  # BOM-free UTF-8 (PS5.1 'utf8' writes a BOM, which corrupts the first goal)
  [IO.File]::WriteAllLines($shardFile, $shardGoals, (New-Object System.Text.UTF8Encoding $false))
  $jobs += Start-Job -ScriptBlock {
    param($py, $shardFile, $extra, $session, $dirs, $delay, $gateOff)
    Start-Sleep -Seconds $delay
    Set-Location .
    $env:GEMINI_CLI_BIN = ".\.venv\Scripts\gemini-shim.exe"
    $env:PYTHONHASHSEED = "0"
    if ($gateOff) { $env:PREMISES_MIN_TOP_SCORE = "0"; $env:PREMISES_MIN_ITEM_SCORE = "0" }
    if ($session) { $env:ISABELLE_LOGIC = $session }
    if ($dirs) { $env:ISABELLE_DIRS = $dirs }
    $argList = @("-m", "prover.experiments", "bench", "--file", $shardFile, "--seed", "0", "--model", "gemini:gemini-3-flash-preview") + ($extra -split " ")
    & $py @argList 2>&1
  } -ArgumentList $py, $shardFile, $ExtraArgs, $Session, $Dirs, ($i * 35), $GateOff.IsPresent
}
Write-Host "launched $($jobs.Count) shard jobs for $base; waiting..."
$jobs | Wait-Job | Receive-Job | Select-String -Pattern "Benchmark Report|Success:|CSV" | ForEach-Object { $_.Line }
$jobs | Remove-Job
