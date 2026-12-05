<# :
@echo off
title LoL Auto Accept
powershell -NoProfile -ExecutionPolicy Bypass -Command "iex ([IO.File]::ReadAllText('%~f0'))"
exit /b
#>
# Auto-accept League of Legends ready checks via the local LCU API.
Add-Type @'
using System.Net; using System.Security.Cryptography.X509Certificates;
public class TrustAll : ICertificatePolicy {
  public bool CheckValidationResult(ServicePoint s, X509Certificate c, WebRequest r, int p) { return true; }
}
'@
[Net.ServicePointManager]::CertificatePolicy = New-Object TrustAll
[Net.ServicePointManager]::SecurityProtocol = 'Tls12'

$base = $null; $hdr = $null; $last = $null; $lastErr = $null; $accepted = $false
try {
  while ($true) {
    try {
      if (-not $base) {
        # Port and token come from the LeagueClientUx.exe command line
        $cmd = (Get-CimInstance Win32_Process -Filter "Name='LeagueClientUx.exe'" | Select-Object -First 1).CommandLine
        if ($cmd -notmatch '--app-port=(\d+)') { throw 'Waiting for League client...' }
        $base = "https://127.0.0.1:$($Matches[1])"
        $null = $cmd -match '--remoting-auth-token=([^"\s]+)'
        $hdr = @{ Authorization = 'Basic ' + [Convert]::ToBase64String([Text.Encoding]::ASCII.GetBytes("riot:$($Matches[1])")) }
      }
      $state = (Invoke-RestMethod "$base/lol-lobby/v2/lobby/matchmaking/search-state" -Headers $hdr).searchState
      $lastErr = $null
      if ($state -ne $last) { Write-Host "State: $state"; $last = $state }
      if ($state -eq 'Found') {
        if (-not $accepted) {
          $null = Invoke-RestMethod "$base/lol-matchmaking/v1/ready-check/accept" -Method Post -Headers $hdr
          $accepted = $true; Write-Host 'Match accepted'
        }
      } else { $accepted = $false }
      Start-Sleep 3
    } catch {
      $msg = $_.Exception.Message
      if ($msg -ne $lastErr) { Write-Host $msg; $lastErr = $msg }
      $base = $null; $last = $null
      Start-Sleep 5
    }
  }
} finally { Write-Host 'Stopped' }
