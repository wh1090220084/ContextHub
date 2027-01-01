using namespace System.Windows.Automation
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [Text.UTF8Encoding]::new($false)
Add-Type -AssemblyName UIAutomationClient,UIAutomationTypes
function Invoke-HubControl($req) {
try {
    $root = [AutomationElement]::FromHandle([IntPtr]::new([long]$req.target.hwnd))
    $outer = $root.Current.BoundingRectangle
    if ($root.Current.ProcessId -ne $req.target.pid -or $root.Current.Name -cne $req.target.title) { throw 'changed' }
    $filter = [PropertyCondition]::new([AutomationElement]::IsControlElementProperty,$true)
    $nodes = $root.FindAll([TreeScope]::Descendants,$filter)
    $rows = [Collections.Generic.List[object]]::new()
    foreach ($node in $nodes) {
        if ($rows.Count -ge 120) { break }
        $current = $node.Current
        if ($current.IsPassword -or $current.IsOffscreen) { continue }
        $kind = $current.ControlType.ProgrammaticName.Split('.')[-1]
        $name = $current.Name
        $op = ''
        $pattern = $null
        if ($current.IsEnabled) {
            if ($kind -eq 'Edit' -and $node.TryGetCurrentPattern([ValuePattern]::Pattern,[ref]$pattern) -and !$pattern.Current.IsReadOnly) {
                $op = 'fill'
            } elseif ($kind -in 'Button','Hyperlink','MenuItem' -and $node.TryGetCurrentPattern([InvokePattern]::Pattern,[ref]$pattern)) {
                $op = 'click'
            } elseif ($kind -in 'ListItem','TabItem','RadioButton' -and $node.TryGetCurrentPattern([SelectionItemPattern]::Pattern,[ref]$pattern)) {
                $op = 'select'
            }
        }
        if (!$name -and !$op) { continue }
        if ($name.Length -gt 200) { $name = $name.Substring(0,200); $op = '' }
        $identity = $node.GetRuntimeId() -join ','
        if (!$identity) { $op = '' }
        if ($null -ne $req.expected -and $rows.Count -eq $req.index) {
            $old = $req.expected
            if ($identity -cne $old.identity -or $op -cne $old.op -or $name -cne $old.name -or $kind -cne $old.kind -or
                $root.Current.Name -cne $req.target.title -or $node.Current.IsPassword) { throw 'changed' }
            switch ($op) {
                'fill' {
                    if ($req.emptyOnly -and $pattern.Current.Value.Length -gt 0) { throw 'occupied' }
                    $pattern.SetValue([string]$req.value)
                    if ($req.emptyOnly -and $pattern.Current.Value -cne $req.value) { throw 'unconfirmed' }
                }
                'click' { $pattern.Invoke() }
                'select' { $pattern.Select() }
                default { throw 'invalid' }
            }
            [Console]::WriteLine('{"submitted":true}')
            return
        }
        $box = $current.BoundingRectangle
        $rect = $null
        if (!$box.IsEmpty -and !$outer.IsEmpty -and $outer.Width -gt 0 -and $outer.Height -gt 0) {
            $rect = @( (($box.Left-$outer.Left)/$outer.Width), (($box.Top-$outer.Top)/$outer.Height),
                       ($box.Width/$outer.Width), ($box.Height/$outer.Height) )
        }
        $rows.Add(@{kind=$kind;name=$name;op=$op;identity=$identity;rect=$rect})
    }
    if ($null -ne $req.expected) { throw 'missing' }
    [Console]::WriteLine((@{rows=$rows.ToArray()} | ConvertTo-Json -Depth 4 -Compress))
} catch {
    [Console]::WriteLine('{"error":true}')
}
}

while ($null -ne ($line = [Console]::In.ReadLine())) {
    Invoke-HubControl ($line | ConvertFrom-Json)
    $line = $null
}
