param(
    [Parameter(Mandatory = $true)][string]$Root,
    [Parameter(Mandatory = $true)][string]$Source,
    [Parameter(Mandatory = $true)][string]$Target,
    [Parameter(Mandatory = $true)][string]$Nonce
)
$ErrorActionPreference = 'Stop'

function Check([bool]$Condition, [string]$Message) {
    if (-not $Condition) { throw $Message }
}

function CheckDirectories([IO.DirectoryInfo]$Folder) {
    for (; $null -ne $Folder; $Folder = $Folder.Parent) {
        Check ($Folder.Exists -and ($Folder.Attributes -band [IO.FileAttributes]::ReparsePoint) -eq 0) 'Unexpected directory or reparse point'
    }
}

$method = [IO.Path]::GetFileName($Root)
Check ($Root -ceq [IO.Path]::GetFullPath($Root) -and [IO.Path]::GetPathRoot($Root) -ceq 'D:\' -and
       $method -cin @('archive', 'chunked', 'dedup', 'incremental') -and
       $Nonce -cmatch '^[a-f0-9]{32}$') 'Invalid trial root or nonce'
Check ($Source -ceq [IO.Path]::GetFullPath($Source) -and $Target -ceq [IO.Path]::GetFullPath($Target)) 'Expected canonical paths'
$destinationParent = [IO.Directory]::GetParent($Target)
$stage = [IO.Directory]::GetParent($Source)
Check ($destinationParent.Name -ceq 'runs' -and $stage.Parent.FullName -ceq $destinationParent.FullName -and
       $stage.Name -cmatch '^\.fw-stage-[a-z0-9_]{8}$' -and [IO.Path]::GetFileName($Source) -ceq 'run' -and
       [IO.Path]::GetFileName($Target) -cmatch '^fw_routine-[a-f0-9]{32}$' -and
       $destinationParent.Parent.Parent.FullName -ceq (Join-Path $Root "variant-b19-warm-1-d-$method")) 'Unexpected stage or destination'
CheckDirectories ([IO.DirectoryInfo]$Source)
CheckDirectories $destinationParent
$marker = Get-Item -LiteralPath (Join-Path $Root '.fw-m9-public-storage-replay') -Force
$markerText = 'fw-m9-public-storage-replay-v1' + [char]10
Check (-not $marker.PSIsContainer -and ($marker.Attributes -band [IO.FileAttributes]::ReparsePoint) -eq 0 -and
       $marker.Length -eq $markerText.Length -and [IO.File]::ReadAllText($marker.FullName) -ceq $markerText -and
       (Get-Volume -DriveLetter D).FileSystem -eq 'exFAT') 'Invalid exFAT trial marker'

Add-Type -TypeDefinition @"
using System.Runtime.InteropServices;
public static class PublicStorageFinalizer {
    [DllImport("kernel32.dll", CharSet=CharSet.Unicode, ExactSpelling=true, SetLastError=true)]
    [return: MarshalAs(UnmanagedType.Bool)]
    private static extern bool MoveFileExW(string source, string target, uint flags);

    public static int Move(string source, string target) {
        return MoveFileExW(source, target, 0) ? 0 : Marshal.GetLastWin32Error();
    }
}
"@

$receipt = [ordered]@{ pid = $PID; started_ticks = [Diagnostics.Process]::GetCurrentProcess().StartTime.ToUniversalTime().Ticks; nonce = $Nonce }
$journal = Join-Path $destinationParent.FullName ".fw-winmove-$Nonce.jsonl"
$stream = [IO.File]::Open($journal, [IO.FileMode]::CreateNew, [IO.FileAccess]::Write, [IO.FileShare]::Read)
try {
    function Emit([string]$Phase) {
        $receipt['phase'] = $Phase
        $row = $receipt | ConvertTo-Json -Compress
        $bytes = [Text.Encoding]::UTF8.GetBytes($row + [char]10)
        $stream.Write($bytes, 0, $bytes.Length)
        $stream.Flush($true)
    }

    Emit 'started'
    CheckDirectories ([IO.DirectoryInfo]$Source)
    CheckDirectories $destinationParent
    $clock = [Diagnostics.Stopwatch]::StartNew()
    $winerror = [PublicStorageFinalizer]::Move($Source, $Target)
    $clock.Stop()
    $receipt['error'] = $winerror
    $receipt['call_ticks'] = $clock.ElapsedTicks
    $receipt['frequency'] = [Diagnostics.Stopwatch]::Frequency
    Emit 'returned'
} finally {
    $stream.Dispose()
}
$receipt | ConvertTo-Json -Compress
