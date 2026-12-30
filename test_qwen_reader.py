"""Run the production reply parser against synthetic UI Automation nodes."""
import json
import subprocess
import tempfile
from pathlib import Path

script = Path('qwen_desktop.ps1').read_text('utf-8-sig')
fixture = """
function Read-Qwen {
 $script:buttons = @()
 $script:items = @(
  @{Cached=@{Name='项目 A';ClassName='sidebar-project-toggle';ControlType=[ControlType]::Button}}
  @{Cached=@{Name='历史一';ClassName='qd-sidebar-item-button';ControlType=[ControlType]::Button}}
  @{Cached=@{Name='所有对话';ClassName='qd-sidebar-group';ControlType=[ControlType]::Group}}
  @{Cached=@{Name='历史二';ClassName='qd-sidebar-item-button active';ControlType=[ControlType]::Button}}
  @{Cached=@{Name='任务';ClassName='conversation-main';ControlType=[ControlType]::Group}}
  @{Cached=@{Name='[tag]';ControlType=[ControlType]::Text}}
  @{Cached=@{Name='复制';ControlType=[ControlType]::Button}}
  @{Cached=@{Name='test reply';ControlType=[ControlType]::Text}}
  @{Cached=@{Name='复制回答';ControlType=[ControlType]::Button}}
  @{Cached=@{Name='other';ControlType=[ControlType]::Text}}
 )
}
"""
with tempfile.TemporaryDirectory() as temp:
    path = Path(temp)/'mock.ps1'
    path.write_text(script[:script.index('function Read-Qwen')] + fixture +
                    script[script.index('function Get-QwenButton'):], 'utf-8-sig')
    for tag, expected in [('[tag]', 'test reply'), ('[other]', '')]:
        raw = subprocess.check_output(['powershell.exe','-NoProfile','-NonInteractive','-File',str(path)],
                    input=json.dumps(dict(action='poll',tag=tag)).encode())
        result = json.loads(raw)
        assert result['text'] == expected, result
    def read_history(**kwargs):
        return json.loads(subprocess.check_output(['powershell.exe','-NoProfile','-NonInteractive','-File',str(path)],
                    input=json.dumps(dict(action='sessions',**kwargs)).encode()))
    catalog = read_history()['catalog']
    assert [r['name'] for r in catalog]==['历史一','历史二'], catalog
    assert catalog[0]['project']=='项目 A' and catalog[1]['project']==''
    assert read_history(sid=catalog[1]['id'])['messages'][1]['text']=='test reply'
    assert 'messages' not in read_history(sid=catalog[0]['id'])
print('Qwen desktop reply reader and history PASS')
