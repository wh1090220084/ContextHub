using namespace System.Windows.Automation
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [Text.UTF8Encoding]::new($false)
$req = [Console]::In.ReadToEnd() | ConvertFrom-Json
Add-Type -AssemblyName UIAutomationClient,UIAutomationTypes
$phase = if ($req.action -eq 'send') {'unsent'} else {'waiting'}
function Finish-Qwen($problem='', $text='') {
    [Console]::WriteLine((@{status=$script:phase;problem=$problem;text=$text} | ConvertTo-Json -Compress))
    exit 0
}
function Read-Qwen {
    $path = Join-Path $env:LOCALAPPDATA 'Programs\Qwen\Qwen.exe'
    $apps = @(Get-Process -Name Qwen -ErrorAction SilentlyContinue | Where-Object {$_.MainWindowHandle -ne 0 -and $_.Path -eq $path})
    if ($apps.Count -ne 1) { Finish-Qwen '请打开唯一的 Qwen 桌面窗口并登录' }
    $root = [AutomationElement]::FromHandle($apps[0].MainWindowHandle)
    $filter = [PropertyCondition]::new([AutomationElement]::ControlTypeProperty,[ControlType]::Document)
    $docs = @($root.FindAll([TreeScope]::Descendants,$filter) | Where-Object {$_.Current.Name -eq 'Qwen'})
    if ($docs.Count -ne 1) { Finish-Qwen '无法识别 Qwen 窗口，请检查客户端可访问性' }
    $cache = [CacheRequest]::new()
    $cache.Add([AutomationElement]::ClassNameProperty)
    $cache.Add([AutomationElement]::NameProperty)
    $cache.Add([AutomationElement]::ControlTypeProperty)
    $cache.Push()
    try { $script:items = $docs[0].FindAll([TreeScope]::Descendants,[Condition]::TrueCondition) }
    finally { $cache.Pop() }
    $script:buttons = @($items | Where-Object {$_.Cached.ControlType -eq [ControlType]::Button})
    if ($buttons | Where-Object {$_.Cached.Name -match '^停止(生成|回答|执行|任务)?$'}) { Finish-Qwen 'Qwen 正在执行任务，请等待完成' }
}
function Get-QwenButton($name) {
    $found = @($buttons | Where-Object {$_.Cached.Name -ceq $name})
    if ($found.Count -ne 1 -or !$found[0].Current.IsEnabled) { Finish-Qwen "Qwen 的「$name」不可用，请检查模型和登录状态" }
    return $found[0]
}
function Get-QwenEditor {
    $fields = @($items | Where-Object {$_.Cached.ControlType -eq [ControlType]::Edit -and $_.Cached.Name -eq '发送给 Qwen 的消息'})
    if ($fields.Count -ne 1) { Finish-Qwen '未找到唯一的 Qwen 消息输入框' }
    return $fields[0].GetCurrentPattern([ValuePattern]::Pattern)
}
function Set-QwenField($name,$value) {
    $fields = @($items | Where-Object {$_.Cached.ControlType -eq [ControlType]::Edit -and $_.Cached.Name -ceq $name})
    if ($fields.Count -ne 1) { Finish-Qwen "未找到唯一的$name" }
    $field = $fields[0].GetCurrentPattern([ValuePattern]::Pattern)
    if ($field.Current.Value -and $field.Current.Value -cne $value) { Finish-Qwen "已有$name，未覆盖" }
    $field.SetValue($value)
    Start-Sleep -Milliseconds 350
    if ($field.Current.Value -cne $value) { Finish-Qwen "无法核对$name" }
}
function New-QwenProject {
    if (!($items | Where-Object {$_.Cached.Name -eq '新建本地项目'})) {
        (Get-QwenButton '新项目').GetCurrentPattern([ExpandCollapsePattern]::Pattern).Expand()
        Start-Sleep -Milliseconds 750
        Read-Qwen
    }
    if (!($items | Where-Object {$_.Cached.Name -eq '新建本地项目'})) { Finish-Qwen '请打开 Qwen 新建本地项目表单' }
    $folder = $req.folder
    if (!(Test-Path -LiteralPath $folder)) { $null = [IO.Directory]::CreateDirectory($folder) }
    if (Get-ChildItem -LiteralPath $folder -Force | Select-Object -First 1) { Finish-Qwen '新建项目目录已有内容，未自动授权' }
    Set-QwenField '项目名称' $req.project
    Set-QwenField '项目位置' $folder
    Read-Qwen
    (Get-QwenButton '确认').GetCurrentPattern([InvokePattern]::Pattern).Invoke()
    Start-Sleep -Milliseconds 1400
    Read-Qwen
}
function Test-QwenProject {
    return @($buttons | Where-Object {$_.Cached.ClassName -match '(^| )composer-project( |$)' -and $_.Cached.Name -ceq $req.project}).Count -eq 1
}
function Expand-QwenHistory {
    foreach ($class in @('sidebar-group-toggle','sidebar-project-toggle')) {
        $changed = $false
        foreach ($button in $buttons) {
            if ($button.Cached.ClassName -notmatch $class) { continue }
            if ($class -eq 'sidebar-group-toggle' -and $button.Cached.Name -notin '项目','所有对话') { continue }
            $pattern = $null
            if ($button.TryGetCurrentPattern([ExpandCollapsePattern]::Pattern,[ref]$pattern) -and $pattern.Current.ExpandCollapseState -eq [ExpandCollapseState]::Collapsed) {
                $pattern.Expand()
                $changed = $true
            }
        }
        if ($changed) { Start-Sleep -Milliseconds 700; Read-Qwen }
    }
    for ($page=0;$page -lt 25;$page++) {
        $more = @($buttons | Where-Object {$_.Cached.Name -match '^(加载更多|显示更多对话|加载更多对话)$' -and $_.Cached.ClassName -match 'sidebar'})
        if (!$more.Count) { break }
        $more[0].GetCurrentPattern([InvokePattern]::Pattern).Invoke()
        Start-Sleep -Milliseconds 700
        Read-Qwen
    }
}
function Select-QwenProject {
    if ($req.previous -or !$req.project) { return }
    if ($items | Where-Object {$_.Cached.Name -eq '新建本地项目'}) { Finish-Qwen '已有项目编辑窗口，请先完成或取消' }
    if (!($buttons | Where-Object {$_.Cached.ClassName -match 'sidebar-project-toggle'})) { Expand-QwenHistory }
    $projects = @($buttons | Where-Object {$_.Cached.ClassName -match 'sidebar-project-toggle' -and $_.Cached.Name -eq $req.project})
    if ($projects.Count -gt 1) { Finish-Qwen 'Qwen 同名项目不唯一，未发送' }
    if (!$projects.Count) {
        if (!($items | Where-Object {$_.Cached.Name -eq '暂无项目' -or $_.Cached.ClassName -match 'sidebar-project-toggle'})) { Finish-Qwen '请展开 Qwen 项目列表后重试' }
        New-QwenProject
    } elseif (!(Test-QwenProject) -or !($items | Where-Object {$_.Cached.ClassName -match 'conversation-main is-empty'})) {
        (Get-QwenButton ('在 '+$req.project+' 中新建对话')).GetCurrentPattern([InvokePattern]::Pattern).Invoke()
    }
    for ($i=0;$i -lt 12;$i++){
        Read-Qwen
        if ((Test-QwenProject) -and ($items | Where-Object {$_.Cached.ClassName -match 'conversation-main is-empty'})) { return }
        Start-Sleep -Milliseconds 350
    }
    Finish-Qwen '未核对到项目内的空白对话，未发送'
}
function Test-Target {
    if ($req.project -and !$req.previous -and !(Test-QwenProject)) { Finish-Qwen '项目已切换，未发送' }
    if ($req.previous) {
        $ids = @($items | Where-Object {$_.Cached.ControlType -eq [ControlType]::Text -and $_.Cached.Name.Contains($req.previous)})
        if ($ids.Count -ne 1) { Finish-Qwen '请打开上轮 Qwen 任务，或选择「改为新任务」' }
    } elseif (!($items | Where-Object {$_.Cached.Name -eq '我们一起完成什么任务？'})) {
        Finish-Qwen '请先打开 Qwen 空白任务'
    }
}
try {
    Read-Qwen
    if ($req.action -eq 'sessions') {
        if (!$req.sid -or $req.open) { Expand-QwenHistory }
        $owner = @($buttons | Where-Object {$_.Cached.Name -match '^账号菜单[:：]'} | ForEach-Object {$_.Cached.Name}) -join ''
        $catalog = @()
        $inHistory = $false
        $scope = ''
        foreach ($item in $items) {
            $cls = $item.Cached.ClassName
            $title = $item.Cached.Name
            if ($cls -match 'sidebar-project-toggle') { $scope=$title;continue }
            if ($cls -match 'qd-sidebar-group' -and $title -eq '所有对话') { $scope='';$inHistory=$true;continue }
            if ($cls -match 'conversation-main') { break }
            if ($item.Cached.ControlType -ne [ControlType]::Button -or !$title) { continue }
            if ($cls -match 'sidebar-new|sidebar-project|item-action|sidebar-refresh|sidebar-group-toggle') { continue }
            if ($cls -notmatch 'sidebar-(chat|session|conversation|thread|task)-|qd-sidebar-item-button' -or $title -in '新建任务','新建对话','我的创作','创作','Coder') { continue }
            if (!$scope -and !$inHistory) { continue }
            $key = [Convert]::ToBase64String([Text.Encoding]::UTF8.GetBytes($owner+[char]0+$scope+[char]0+$title))
            $sha = [Security.Cryptography.SHA256]::Create()
            $id = 'QwenUI:' + [BitConverter]::ToString($sha.ComputeHash([Text.Encoding]::UTF8.GetBytes($key))).Replace('-','').ToLowerInvariant()
            $sha.Dispose()
            $catalog += @{id=$id;name=$title;project=$scope;active=($cls -match 'active|selected');element=$item}
        }
        $entries = @($catalog | ForEach-Object {@{id=$_.id;name=$_.name;project=$_.project;active=$_.active}})
        if ($req.sid -like 'QwenUI:*') {
            $selected = @($catalog | Where-Object {$_.id -ceq $req.sid})
            if ($selected.Count -ne 1) { Finish-Qwen '未找到唯一的原会话，请展开项目或刷新列表' }
            if (!$selected[0].active) {
                if (!$req.open) { Finish-Qwen '请打开已关联的 Qwen 对话以继续同步' }
                if ((Get-QwenEditor).Current.Value) { Finish-Qwen '当前输入框有草稿，未切换会话' }
                $selected[0].element.GetCurrentPattern([InvokePattern]::Pattern).Invoke()
                Start-Sleep -Milliseconds 1200
                Read-Qwen
                $marked = @($buttons | Where-Object {$_.Cached.Name -ceq $selected[0].name -and $_.Cached.ClassName -match 'active|selected'})
                if ($marked.Count -ne 1) { Finish-Qwen '无法确认会话选中状态，未导入' }
            }
        }
        $messages = @()
        $lines = @()
        $inside = $false
        foreach ($item in $items) {
            if ($item.Cached.ClassName -match 'conversation-main') { $inside=$true;continue }
            if (!$inside) { continue }
            $name = $item.Cached.Name
            $kind = $item.Cached.ControlType
            if ($kind -eq [ControlType]::Edit -and $name -eq '发送给 Qwen 的消息') { break }
            if ($kind -eq [ControlType]::Text -and $name.Trim()) { $lines += $name }
            if ($kind -ne [ControlType]::Button -or $name -notmatch '^复制(消息|回答|回复|提问)?$') { continue }
            if (!$lines.Count) { continue }
            if ($messages.Count % 2 -eq 0) {
                if ($name -match '回答|回复') { $lines=@(); continue }
                $messages += @{role='user';text=$lines[-1]}
            } else {
                if ($name -match '消息|提问') { break }
                $messages += @{role='assistant';text=($lines -join [Environment]::NewLine)}
            }
            $lines = @()
        }
        if ($messages.Count -lt 2) { $messages=@() }
        if ($messages.Count % 2) { $messages=$messages[0..($messages.Count-2)] }
        [Console]::WriteLine((@{messages=$messages;catalog=$entries} | ConvertTo-Json -Depth 4 -Compress))
        exit 0
    }
    if ($req.action -eq 'poll') {
        $seen = $false
        $copies = 0
        $lines = @()
        foreach ($item in $items) {
            $name = $item.Cached.Name
            $kind = $item.Cached.ControlType
            if ($kind -eq [ControlType]::Text -and $name.Contains($req.tag)) {
                if ($seen) { Finish-Qwen '识别码重复，请人工核对回答' }
                $seen = $true
                continue
            }
            if (!$seen) { continue }
            if ($kind -eq [ControlType]::Edit) { break }
            if ($kind -eq [ControlType]::Button -and $name -match '^复制(消息|回答|回复)?$') {
                $copies++
                if ($copies -eq 2) { break }
            }
            if ($copies -eq 1 -and $kind -eq [ControlType]::Text -and $name.Trim()) { $lines += $name }
        }
        if ($copies -eq 2 -and $lines.Count) { Finish-Qwen '' ($lines -join [Environment]::NewLine) }
        Finish-Qwen '尚未核对到本轮完整回答，请保留目标任务'
    }
    if ((Get-QwenEditor).Current.Value) { Finish-Qwen 'Qwen 已有草稿，未覆盖' }
    Select-QwenProject
    if ($items | Where-Object {$_.Cached.Name -match '账号操作失败|重试模型连接'}) { Finish-Qwen 'Qwen 账号或模型连接失败，请检查登录和网络。未发送' }
    if ($items | Where-Object {$_.Cached.Name -eq '暂无可用模型'}) { Finish-Qwen 'Qwen 暂无可用模型，未发送，请检查账号或切换模型' }
    if ((Get-QwenEditor).Current.Value) { Finish-Qwen 'Qwen 已有草稿，未覆盖' }
    if (!$req.project -and !$req.previous -and !($items | Where-Object {$_.Cached.Name -eq '我们一起完成什么任务？'})) {
        (Get-QwenButton '新建任务').GetCurrentPattern([InvokePattern]::Pattern).Invoke()
        Start-Sleep -Milliseconds 900
        Read-Qwen
    }
    Test-Target
    $null = Get-QwenButton '模型选择'
    $editor = Get-QwenEditor
    if ($editor.Current.Value -or $editor.Current.IsReadOnly) { Finish-Qwen '输入框已有草稿或只读，未发送' }
    $body = $req.prompt + [Environment]::NewLine + [Environment]::NewLine + $req.tag
    $editor.SetValue($body)
    Start-Sleep -Milliseconds 650
    Read-Qwen
    Test-Target
    $send = Get-QwenButton '发送'
    if ((Get-QwenEditor).Current.Value.Replace([string][char]13,'') -cne $body.Replace([string][char]13,'')) { Finish-Qwen '输入内容不匹配，请检查 Qwen 草稿，未发送' }
    $phase = 'unknown'
    $send.GetCurrentPattern([InvokePattern]::Pattern).Invoke()
    $phase = 'submitted'
    Finish-Qwen
} catch {
    Finish-Qwen 'Qwen 控件不可用，请核对桌面任务和输入框。不会自动重发。'
}
