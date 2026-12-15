# Run only on a disposable GitHub-hosted Windows VM. Nothing here ships in the bundle.
$ErrorActionPreference = 'Stop'
if ($env:GITHUB_ACTIONS -ne 'true' -or $env:RUNNER_ENVIRONMENT -ne 'github-hosted' -or
    $env:RUNNER_OS -ne 'Windows') {
    throw 'The packaged smoke check requires a fresh GitHub-hosted Windows runner.'
}

$exe = (Resolve-Path 'dist/DesignRequirementChecker/DesignRequirementChecker.exe').Path
$sample = Join-Path $env:RUNNER_TEMP 'synthetic-smoke.docx'
$revision = git rev-parse HEAD
if ($LASTEXITCODE -ne 0 -or $revision -ne $env:GITHUB_SHA) { throw 'Wrong build revision.' }
# Create one local market and DOCX using build dependencies only. Never write to an existing profile.
@'
import os
import platform
import tomllib
from importlib.metadata import version
from pathlib import Path

from docx import Document
from PySide6.QtCore import QCoreApplication
from design_requirement_checker import application, baseline_store
from design_requirement_checker.domain import CheckItem

dist = version('design-requirement-checker')
if dist != tomllib.loads(Path('pyproject.toml').read_text('utf-8'))['project']['version']:
    raise RuntimeError('Installed version differs from the checkout')
print('Distribution', dist, 'source', os.environ['GITHUB_SHA'])
print('Build environment', platform.platform(), platform.machine(), platform.python_version())
for name in ['pyinstaller', 'PySide6', 'python-docx', 'lxml']:
    print(name, version(name))
qt = QCoreApplication([])
qt.setApplicationName('Design Requirement Checker')
root = baseline_store.default_path().parent
expected = Path(os.environ['APPDATA']) / qt.applicationName()
if root.resolve() != expected or (root.exists() and any(root.iterdir())):
    raise RuntimeError('Refusing to modify existing or redirected application data')
application.save_market_baseline('UK', (CheckItem('smoke', 'PKG01', 'Alarm', 'SYNTHETIC'),))
doc = Document()
doc.add_paragraph('SYNTHETIC')
with (Path(os.environ['RUNNER_TEMP']) / 'synthetic-smoke.docx').open('xb') as stream:
    doc.save(stream)
'@ | python -
if ($LASTEXITCODE -ne 0) { throw 'Synthetic preparation failed.' }
$before = (Get-FileHash $sample -Algorithm SHA256).Hash

Add-Type -AssemblyName UIAutomationClient, UIAutomationTypes
$element = [System.Windows.Automation.AutomationElement]
$subtree = [System.Windows.Automation.TreeScope]::Descendants
$invoke = [System.Windows.Automation.InvokePattern]::Pattern
function Wait-SmokeControl($label, [scriptblock]$query) {
    Write-Host "Waiting for $label"
    $watch = [Diagnostics.Stopwatch]::StartNew()
    while ($watch.Elapsed.TotalSeconds -lt 20) {
        if ($app.HasExited) { throw "Application exited before $label" }
        try {
            $control = & $query
            if ($control -and $control.Current.IsEnabled) { return $control }
        } catch [System.Windows.Automation.ElementNotAvailableException] {
            # A window can be replaced between enumeration and inspection.
        }
        Start-Sleep -Milliseconds 150
    }
    $app.Refresh()
    throw "Timed out waiting for $label (main window '$($app.MainWindowTitle)')"
}
function Find-SmokeName($parent, $name) {
    $condition = [System.Windows.Automation.PropertyCondition]::new($element::NameProperty, $name)
    $parent.FindFirst($subtree, $condition)
}

# Windows Server can expose native file picker controls as generic UIA panes.
# Match both ID and class inside this application's dialog. The outer combo
# boxes share the edit's ID, and a file list item can share the Open button ID.
function Find-PickerControl($id, $className) {
    foreach ($control in $dialog.FindAll($subtree, $ownProcess)) {
        $item = $control.Current
        if ($item.AutomationId -eq $id -and $item.ClassName -eq $className -and
            $item.NativeWindowHandle -ne 0) { return $control }
    }
}
Add-Type -TypeDefinition @'
using System;
using System.Runtime.InteropServices;
public static class SmokePicker {
    [DllImport("user32.dll", CharSet = CharSet.Unicode)]
    static extern IntPtr SendMessageTimeout(IntPtr window, uint message, IntPtr wParam,
        string text, uint flags, uint timeout, out UIntPtr result);
    [DllImport("user32.dll", CharSet = CharSet.Unicode)]
    static extern bool PostMessage(IntPtr window, uint message, IntPtr wParam, IntPtr lParam);

    public static void Choose(int edit, int open, string path) {
        const uint WM_SETTEXT = 0x000C, BM_CLICK = 0x00F5, SMTO_ABORTIFHUNG = 2;
        UIntPtr result;
        if (SendMessageTimeout(new IntPtr(edit), WM_SETTEXT, IntPtr.Zero, path,
                SMTO_ABORTIFHUNG, 5000, out result) == IntPtr.Zero || result == UIntPtr.Zero)
            throw new InvalidOperationException("Could not set the file name.");
        if (!PostMessage(new IntPtr(open), BM_CLICK, IntPtr.Zero, IntPtr.Zero))
            throw new InvalidOperationException("Could not request Open.");
    }
}
'@

$windows = [System.Windows.Automation.TreeScope]::Children
$app = Start-Process -FilePath $exe -WorkingDirectory $env:RUNNER_TEMP -PassThru
$ownProcess = [System.Windows.Automation.PropertyCondition]::new($element::ProcessIdProperty, $app.Id)
$picker = [PowerShell]::Create()
try {
    $main = Wait-SmokeControl 'main window' {
        $app.Refresh()
        if ($app.MainWindowHandle -ne [IntPtr]::Zero -and $app.MainWindowTitle -eq '设计开发要求核查工具') {
            $element::FromHandle($app.MainWindowHandle)
        }
    }
    Write-Host 'Packaged application started'
    $choose = Wait-SmokeControl 'import button' { Find-SmokeName $main '选择 DOCX 文件' }
    # An Invoke provider may wait for the modal picker to close.
    $null = $picker.AddScript('param($button) $button.Invoke()').AddArgument($choose.GetCurrentPattern($invoke))
    $pending = $picker.BeginInvoke()
    $dialog = Wait-SmokeControl 'file picker' {
        foreach ($window in $element::RootElement.FindAll($windows, $ownProcess)) {
            if ($window.Current.Name -eq '选择 DOCX 文件') { return $window }
        }
        # Some providers expose an owned dialog as a child of the main window.
        foreach ($window in $main.FindAll($windows, $ownProcess)) {
            if ($window.Current.Name -eq '选择 DOCX 文件' -and
                $window.Current.ControlType -eq [System.Windows.Automation.ControlType]::Window) {
                return $window
            }
        }
    }
    $file = Wait-SmokeControl 'file name' { Find-PickerControl '1148' 'Edit' }
    $open = Wait-SmokeControl 'open file' { Find-PickerControl '1' 'Button' }
    [SmokePicker]::Choose($file.Current.NativeWindowHandle, $open.Current.NativeWindowHandle, $sample)
    $run = Wait-SmokeControl 'enabled verification button' { Find-SmokeName $main '开始核查' }
    $null = $picker.EndInvoke($pending)
    if ($picker.HadErrors) { throw 'The packaged import command failed.' }
    Write-Host 'Synthetic DOCX imported'
    $run.GetCurrentPattern($invoke).Invoke()
    $null = Wait-SmokeControl 'completed verification' { Find-SmokeName $main '核查完成' }
    $null = Wait-SmokeControl 'configured result' { Find-SmokeName $main 'PKG01 · Alarm · 已配置' }
    $app.Refresh()
    $internal = Join-Path (Split-Path $exe) '_internal\'
    foreach ($library in 'python313.dll', 'Qt6Core.dll', 'Qt6Widgets.dll', 'qwindows.dll') {
        $loaded = @($app.Modules | Where-Object { $_.ModuleName -eq $library })
        if ($loaded.Count -ne 1 -or -not $loaded[0].FileName.StartsWith($internal, [StringComparison]::OrdinalIgnoreCase)) {
            throw "Missing bundled runtime module $library"
        }
        Write-Host "Loaded $($loaded[0].FileName)"
    }
    if (-not $app.CloseMainWindow() -or -not $app.WaitForExit(15000) -or $app.ExitCode -ne 0) {
        throw 'Packaged application failed to close cleanly.'
    }
    if ((Get-FileHash $sample -Algorithm SHA256).Hash -ne $before) { throw 'DOCX changed.' }
    Write-Host "Confirmed CONFIGURED, clean exit and unchanged DOCX $before"
    Get-FileHash $exe -Algorithm SHA256 | Format-List
} catch {
    $failure = $_
    # Report only the synthetic application's own windows and controls.
    try {
        $picker.Streams.Error | ForEach-Object { Write-Host $_ }
        foreach ($window in $element::RootElement.FindAll($windows, $ownProcess)) {
            Write-Host "App window: $($window.Current.Name)"
            $window.FindAll($subtree, $ownProcess) | Select-Object -First 100 | ForEach-Object {
                $c = $_.Current
                Write-Host "$($c.ControlType.ProgrammaticName) $($c.ClassName) id=$($c.AutomationId) enabled=$($c.IsEnabled) name=$($c.Name)"
            }
        }
    } catch { Write-Host 'The control tree is no longer available.' }
    throw $failure
} finally {
    if (-not $app.HasExited) { $app.Kill() }
    $app.Dispose()
    $picker.Dispose()
}
