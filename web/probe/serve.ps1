<#
.SYNOPSIS
    Serves the folder this script is in on http://localhost with cross-origin isolation headers.

.DESCRIPTION
    A small static file server for local use only. It answers GET and HEAD for files inside its
    own folder (the extensions listed in $MimeTypes; never .ps1), with no directory listing, and
    sends Cross-Origin-Opener-Policy, Cross-Origin-Embedder-Policy, Cross-Origin-Resource-Policy,
    the page's Content-Security-Policy and Cache-Control: no-store, so the page is
    cross-origin isolated. It uses System.Net.HttpListener on http://localhost:<port>/ and falls
    back to a TcpListener bound to 127.0.0.1 when HttpListener cannot start for any reason other
    than the port being in use. It needs no administrator rights, changes no system setting and
    writes no file. Stop it with Ctrl+C or
    by closing the window.

    Works in Windows PowerShell 5.1 and PowerShell 7.

.PARAMETER Port
    First port to try (default 8765). The next free port is used when it is busy.

.PARAMETER NoBrowser
    Do not open the default browser.

.PARAMETER UseTcpListener
    Skip HttpListener and use the TcpListener fallback directly (used to test the fallback).
#>
[CmdletBinding()]
param(
    [int]$Port = 8765,
    [switch]$NoBrowser,
    [switch]$UseTcpListener
)

Set-StrictMode -Version 2.0
$ErrorActionPreference = 'Stop'

function Write-Line([string]$Text) { Write-Host $Text }

function Wait-BeforeExit {
    # keep the window open after an error when started with a right-click, so the message can be read
    try {
        if (-not [Console]::IsInputRedirected) { [void](Read-Host '按回车键关闭此窗口') }
    } catch { }
}

if ($ExecutionContext.SessionState.LanguageMode -ne 'FullLanguage') {
    Write-Line 'PowerShell 当前处于受限语言模式（由 IT 策略设置），本脚本无法运行。'
    Write-Line '请联系 IT（IT 可以为本脚本签名后放行），或直接双击 index.html 以离线方式打开。'
    Wait-BeforeExit
    exit 1
}

if ([string]::IsNullOrEmpty($PSScriptRoot)) {
    Write-Line '请以脚本文件方式运行 serve.ps1（右键“使用 PowerShell 运行”，或在 PowerShell 窗口中输入 .\serve.ps1）。'
    exit 1
}

$Sep = [System.IO.Path]::DirectorySeparatorChar
$Root = [System.IO.Path]::GetFullPath($PSScriptRoot).TrimEnd($Sep)
$RootPrefix = $Root + $Sep
$OnWindows = [System.Environment]::OSVersion.Platform -eq [System.PlatformID]::Win32NT
if ($OnWindows) { $PathComparison = [System.StringComparison]::OrdinalIgnoreCase }
else { $PathComparison = [System.StringComparison]::Ordinal }

# Only these extensions are served; everything else (.ps1 included) is answered with 404.
$MimeTypes = @{
    '.html' = 'text/html; charset=utf-8'
    '.js'   = 'text/javascript; charset=utf-8'
    '.mjs'  = 'text/javascript; charset=utf-8'
    '.wasm' = 'application/wasm'
    '.json' = 'application/json; charset=utf-8'
    '.css'  = 'text/css; charset=utf-8'
    '.onnx' = 'application/octet-stream'
    '.txt'  = 'text/plain; charset=utf-8'
}

$Csp = "default-src 'none'; script-src 'self' blob: data: 'wasm-unsafe-eval' 'unsafe-eval'; " +
    "worker-src 'self' blob: data:; connect-src 'self' blob: data:; img-src 'self' blob: data:; " +
    "font-src 'self' blob: data:; style-src 'self' 'unsafe-inline'; base-uri 'none'; " +
    "form-action 'none'; frame-ancestors 'none'"
$CommonHeaders = [ordered]@{
    'Cross-Origin-Opener-Policy'   = 'same-origin'
    'Cross-Origin-Embedder-Policy' = 'require-corp'
    'Cross-Origin-Resource-Policy' = 'same-origin'
    'Content-Security-Policy'      = $Csp
    'Cache-Control'                = 'no-store'
    'X-Content-Type-Options'       = 'nosniff'
    'Referrer-Policy'              = 'no-referrer'
}
$Reasons = @{ 200 = 'OK'; 400 = 'Bad Request'; 403 = 'Forbidden'; 404 = 'Not Found'; 405 = 'Method Not Allowed' }

$script:ActivePort = 0

function Test-LocalHost([string]$HostHeader) {
    # accept only the loopback names, so a page on another site cannot reach this server by
    # pointing its own host name at 127.0.0.1
    if ([string]::IsNullOrEmpty($HostHeader)) { return $false }
    $h = $HostHeader.Trim().ToLowerInvariant()
    $p = [string]$script:ActivePort
    return ($h -eq ('localhost:' + $p)) -or ($h -eq ('127.0.0.1:' + $p)) -or ($h -eq ('[::1]:' + $p))
}

function Resolve-Target([string]$RawTarget) {
    # Map a raw request target to a file inside $Root, or to an error status.
    if ([string]::IsNullOrEmpty($RawTarget) -or -not $RawTarget.StartsWith('/', [System.StringComparison]::Ordinal)) { return @{ Status = 400 } }
    $t = $RawTarget
    $cut = $t.IndexOfAny([char[]]'?#')
    if ($cut -ge 0) { $t = $t.Substring(0, $cut) }
    if ($t -eq '/') { $t = '/index.html' }
    try { $decoded = [System.Uri]::UnescapeDataString($t) } catch { return @{ Status = 400 } }
    # a '%' left after one decoding pass is double encoding or an invalid escape
    if ($decoded.IndexOf([char]'%') -ge 0) { return @{ Status = 400 } }
    if ($decoded -match '[\\:*?"<>|\x00-\x1f\x7f]') { return @{ Status = 400 } }
    $segments = $decoded.Substring(1).Split([char]'/')
    foreach ($s in $segments) {
        if ($s.Length -eq 0 -or $s -eq '.' -or $s -eq '..' -or
            $s.EndsWith('.', [System.StringComparison]::Ordinal) -or
            $s.EndsWith(' ', [System.StringComparison]::Ordinal) -or
            $s.StartsWith(' ', [System.StringComparison]::Ordinal)) { return @{ Status = 400 } }
    }
    $ext = [System.IO.Path]::GetExtension($segments[$segments.Length - 1])
    if ([string]::IsNullOrEmpty($ext) -or -not $MimeTypes.ContainsKey($ext)) { return @{ Status = 404 } }
    # combine with the prefix: for a drive root, $Root is 'E:' and Combine('E:', 'x') is the
    # drive-relative 'E:x'
    $full = [System.IO.Path]::GetFullPath([System.IO.Path]::Combine($RootPrefix, ($segments -join $Sep)))
    if (-not $full.StartsWith($RootPrefix, $PathComparison)) { return @{ Status = 404 } }
    if (-not [System.IO.File]::Exists($full)) { return @{ Status = 404 } }
    # no symbolic link or junction between the folder and the file
    $p = $full
    while ($p.Length -gt $RootPrefix.Length) {
        $attr = [System.IO.File]::GetAttributes($p)
        if (($attr -band [System.IO.FileAttributes]::ReparsePoint) -ne 0) { return @{ Status = 404 } }
        $p = [System.IO.Path]::GetDirectoryName($p)
    }
    return @{ Status = 200; Path = $full; Type = $MimeTypes[$ext] }
}

function Get-Answer([string]$Method, [string]$Target, [string]$HostHeader, [bool]$IsLocal) {
    if (-not $IsLocal -or -not (Test-LocalHost $HostHeader)) { return @{ Status = 403 } }
    if ($Method -ne 'GET' -and $Method -ne 'HEAD') { return @{ Status = 405 } }
    return Resolve-Target $Target
}

function Write-Denied($Answer, [string]$Method, [string]$Target) {
    if ($Answer.Status -ne 200) {
        $shown = $Target
        if ($shown.Length -gt 120) { $shown = $shown.Substring(0, 120) + '...' }
        Write-Line ('  拒绝 ' + $Answer.Status + ' ' + $Method + ' ' + $shown)
    }
}

# ---------------------------------------------------------------- HttpListener
function Send-ListenerResponse($Context) {
    $req = $Context.Request
    $res = $Context.Response
    try {
        $ans = Get-Answer $req.HttpMethod $req.RawUrl $req.UserHostName $req.IsLocal
        Write-Denied $ans $req.HttpMethod $req.RawUrl
        foreach ($k in $CommonHeaders.Keys) { $res.Headers[$k] = $CommonHeaders[$k] }
        $res.StatusCode = $ans.Status
        if ($ans.Status -eq 405) { $res.Headers['Allow'] = 'GET, HEAD' }
        $isHead = $req.HttpMethod -eq 'HEAD'
        if ($ans.Status -eq 200) {
            $res.ContentType = $ans.Type
            $fs = [System.IO.File]::OpenRead($ans.Path)
            try {
                $res.ContentLength64 = $fs.Length
                if (-not $isHead) { $fs.CopyTo($res.OutputStream) }
            } finally { $fs.Dispose() }
        } else {
            $res.ContentType = 'text/plain; charset=utf-8'
            $body = [System.Text.Encoding]::ASCII.GetBytes([string]$ans.Status + ' ' + $Reasons[$ans.Status] + "`n")
            $res.ContentLength64 = $body.Length
            if (-not $isHead) { $res.OutputStream.Write($body, 0, $body.Length) }
        }
    } catch {
        # the browser closed the connection early; nothing to do
    } finally {
        try { $res.Close() } catch { }
    }
}

# HttpListener error codes that mean "this port is taken": ERROR_SHARING_VIOLATION (32) and
# ERROR_ALREADY_EXISTS (183) from http.sys on Windows; EADDRINUSE from the managed listener in
# PowerShell 7 elsewhere (98 on Linux, 48 on macOS; 10048 is the Windows socket code)
$BusyCodes = @(32, 183, 98, 48, 10048)

function Start-HttpListenerOn([int]$P) {
    # returns the started listener, 'busy' when the port is taken, or 'fallback' for any other
    # failure (access denied, HTTP service disabled or missing, ...), after which the
    # TcpListener is used
    $l = $null
    try {
        $l = New-Object System.Net.HttpListener
        $l.Prefixes.Add('http://localhost:' + $P + '/')
        $l.IgnoreWriteExceptions = $true
        $l.Start()
        return $l
    } catch [System.Net.HttpListenerException] {
        $code = $_.Exception.ErrorCode
        if ($null -ne $l) { try { $l.Close() } catch { } }
        if ($BusyCodes -contains $code) { return 'busy' }
        Write-Line ('HttpListener 无法启动（错误 ' + $code + '），改用备用方式。')
        return 'fallback'
    } catch {
        if ($null -ne $l) { try { $l.Close() } catch { } }
        Write-Line ('HttpListener 无法使用（' + $_.Exception.GetType().Name + '），改用备用方式。')
        return 'fallback'
    }
}

function Invoke-ListenerLoop($Listener) {
    $pending = $Listener.BeginGetContext($null, $null)
    while ($true) {
        # short waits keep Ctrl+C responsive
        if ($pending.AsyncWaitHandle.WaitOne(250)) {
            $ctx = $null
            try { $ctx = $Listener.EndGetContext($pending) } catch { $ctx = $null }
            $pending = $Listener.BeginGetContext($null, $null)
            if ($null -ne $ctx) { Send-ListenerResponse $ctx }
        }
    }
}

# ---------------------------------------------------------------- TcpListener fallback
function Find-HeaderEnd([byte[]]$Buf, [int]$Len) {
    for ($i = 3; $i -lt $Len; $i++) {
        if ($Buf[$i] -eq 10 -and $Buf[$i - 1] -eq 13 -and $Buf[$i - 2] -eq 10 -and $Buf[$i - 3] -eq 13) { return $i + 1 }
    }
    return -1
}

function Send-TcpResponse($Stream, [string]$Method, $Answer) {
    $isHead = $Method -eq 'HEAD'
    $body = $null
    if ($Answer.Status -eq 200) {
        $type = $Answer.Type
        $length = (New-Object System.IO.FileInfo($Answer.Path)).Length
    } else {
        $type = 'text/plain; charset=utf-8'
        $body = [System.Text.Encoding]::ASCII.GetBytes([string]$Answer.Status + ' ' + $Reasons[$Answer.Status] + "`n")
        $length = $body.Length
    }
    $sb = New-Object System.Text.StringBuilder
    [void]$sb.Append('HTTP/1.1 ' + $Answer.Status + ' ' + $Reasons[$Answer.Status] + "`r`n")
    foreach ($k in $CommonHeaders.Keys) { [void]$sb.Append($k + ': ' + $CommonHeaders[$k] + "`r`n") }
    if ($Answer.Status -eq 405) { [void]$sb.Append("Allow: GET, HEAD`r`n") }
    [void]$sb.Append('Content-Type: ' + $type + "`r`n")
    [void]$sb.Append('Content-Length: ' + $length + "`r`n")
    [void]$sb.Append("Connection: close`r`n`r`n")
    $head = [System.Text.Encoding]::ASCII.GetBytes($sb.ToString())
    $Stream.Write($head, 0, $head.Length)
    if (-not $isHead) {
        if ($Answer.Status -eq 200) {
            $fs = [System.IO.File]::OpenRead($Answer.Path)
            try { $fs.CopyTo($Stream) } finally { $fs.Dispose() }
        } else {
            $Stream.Write($body, 0, $body.Length)
        }
    }
    $Stream.Flush()
}

function Invoke-TcpRequest($Entry) {
    # returns $true when the connection is finished with
    $client = $Entry.Client
    $stream = $client.GetStream()
    while ($client.Available -gt 0 -and $Entry.Got -lt $Entry.Buffer.Length) {
        $n = $stream.Read($Entry.Buffer, $Entry.Got, $Entry.Buffer.Length - $Entry.Got)
        if ($n -le 0) { return $true }
        $Entry.Got += $n
    }
    $end = Find-HeaderEnd $Entry.Buffer $Entry.Got
    if ($end -lt 0) {
        if ($Entry.Got -ge $Entry.Buffer.Length) {
            Send-TcpResponse $stream 'GET' @{ Status = 400 }
            return $true
        }
        if ($client.Client.Poll(0, [System.Net.Sockets.SelectMode]::SelectRead) -and $client.Available -eq 0) { return $true }
        return (([DateTime]::UtcNow - $Entry.Since).TotalSeconds -gt 30)
    }
    $text = [System.Text.Encoding]::ASCII.GetString($Entry.Buffer, 0, $end)
    $lines = $text.Split([string[]]@("`r`n"), [System.StringSplitOptions]::None)
    $parts = $lines[0].Split([char]' ')
    $hostHeader = ''
    for ($i = 1; $i -lt $lines.Length; $i++) {
        $line = $lines[$i]
        $colon = $line.IndexOf([char]':')
        if ($colon -gt 0 -and $line.Substring(0, $colon).Trim().ToLowerInvariant() -eq 'host') {
            $hostHeader = $line.Substring($colon + 1).Trim()
        }
    }
    if ($parts.Length -ne 3 -or -not $parts[2].StartsWith('HTTP/1.', [System.StringComparison]::Ordinal)) {
        Send-TcpResponse $stream 'GET' @{ Status = 400 }
        return $true
    }
    $remote = $client.Client.RemoteEndPoint.Address
    $ans = Get-Answer $parts[0] $parts[1] $hostHeader ([System.Net.IPAddress]::IsLoopback($remote))
    Write-Denied $ans $parts[0] $parts[1]
    Send-TcpResponse $stream $parts[0] $ans
    return $true
}

function Invoke-TcpLoop($Tcp) {
    # one thread: accept, then serve each connection once its request header has arrived
    # (Connection: close), so an idle pre-opened connection never blocks the others
    $clients = New-Object System.Collections.ArrayList
    try {
        while ($true) {
            $active = $false
            while ($Tcp.Pending()) {
                $c = $Tcp.AcceptTcpClient()
                $c.NoDelay = $true
                $c.SendTimeout = 30000
                [void]$clients.Add(@{ Client = $c; Buffer = (New-Object byte[] 16384); Got = 0; Since = [DateTime]::UtcNow })
                $active = $true
            }
            for ($i = $clients.Count - 1; $i -ge 0; $i--) {
                $e = $clients[$i]
                $finished = $true
                try { $finished = Invoke-TcpRequest $e } catch { $finished = $true }
                if ($finished) {
                    try { $e.Client.Close() } catch { }
                    $clients.RemoveAt($i)
                    $active = $true
                }
            }
            if (-not $active) { Start-Sleep -Milliseconds 10 }
        }
    } finally {
        foreach ($e in $clients) { try { $e.Client.Close() } catch { } }
    }
}

function Test-PortFree([int]$P) {
    $t = $null
    try {
        $t = New-Object System.Net.Sockets.TcpListener([System.Net.IPAddress]::Loopback, $P)
        $t.Start()
        return $true
    } catch {
        return $false
    } finally {
        if ($null -ne $t) { try { $t.Stop() } catch { } }
    }
}

# ---------------------------------------------------------------- main
$listener = $null
$tcp = $null
$url = $null
try {
    $useTcp = [bool]$UseTcpListener
    for ($p = $Port; $p -lt $Port + 20; $p++) {
        if (-not (Test-PortFree $p)) { continue }
        if (-not $useTcp) {
            $r = Start-HttpListenerOn $p
            if ($r -is [System.Net.HttpListener]) {
                $listener = $r
                $script:ActivePort = $p
                $url = 'http://localhost:' + $p + '/index.html'
                break
            }
            if ($r -eq 'busy') { continue }
            $useTcp = $true
        }
        try {
            $tcp = New-Object System.Net.Sockets.TcpListener([System.Net.IPAddress]::Loopback, $p)
            $tcp.Start()
            $script:ActivePort = $p
            $url = 'http://127.0.0.1:' + $p + '/index.html'
            break
        } catch {
            $tcp = $null
        }
    }
    if ($null -eq $url) {
        Write-Line ('无法在端口 ' + $Port + '-' + ($Port + 19) + ' 上启动本机服务器（端口均被占用或被禁止）。')
        Write-Line '可以直接双击 index.html 以离线方式打开本页。'
        Wait-BeforeExit
        exit 1
    }

    Write-Line ('lcmsdeconv 本机服务器已启动：' + $url)
    Write-Line '只提供本文件夹中的网页文件，只有本机可以访问，不写入任何文件。'
    Write-Line '按 Ctrl+C 或关闭此窗口即停止。'
    if (-not $NoBrowser) {
        try { Start-Process $url } catch { Write-Line ('请在 Edge 或 Chrome 中打开：' + $url) }
    }
    if ($null -ne $listener) { Invoke-ListenerLoop $listener } else { Invoke-TcpLoop $tcp }
} finally {
    if ($null -ne $listener) { try { $listener.Stop(); $listener.Close() } catch { } }
    if ($null -ne $tcp) { try { $tcp.Stop() } catch { } }
    if ($null -ne $url) { Write-Line '本机服务器已停止。' }
}
