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

$windows = [System.Windows.Automation.TreeScope]::Children
$button = [System.Windows.Automation.ControlType]::Button
$edit = [System.Windows.Automation.ControlType]::Edit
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
    $id = $element::AutomationIdProperty
    $file = Wait-SmokeControl 'file name' {
        $field = $dialog.FindFirst($subtree, [System.Windows.Automation.PropertyCondition]::new($id, '1148'))
        if ($field) {
            if ($field.Current.ControlType -ne $edit) {
                $child = $field.FindFirst($subtree, [System.Windows.Automation.PropertyCondition]::new($element::ControlTypeProperty, $edit))
                if ($child) { $field = $child }
            }
            if ($field.GetCurrentPropertyValue($element::IsValuePatternAvailableProperty)) { return $field }
        }
    }
    $file.GetCurrentPattern([System.Windows.Automation.ValuePattern]::Pattern).SetValue($sample)
    $open = Wait-SmokeControl 'open file' {
        $byId = [System.Windows.Automation.PropertyCondition]::new($id, '1')
        foreach ($control in $dialog.FindAll($subtree, $byId)) {
            if ($control.Current.ControlType -eq $button -and
                $control.GetCurrentPropertyValue($element::IsInvokePatternAvailableProperty)) { return $control }
        }
    }
    $open.GetCurrentPattern($invoke).Invoke()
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
