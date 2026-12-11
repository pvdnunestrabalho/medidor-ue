<#
  Cria o atalho "Medidor UE" no Menu Iniciar e na área de trabalho. Com -ComWindows, também abre sozinho quando o Windows liga
  (só o mini widget). Usa o pythonw do Python oficial (assinado). -Remover apaga os dois atalhos.
#>
param([switch] $ComWindows, [switch] $Remover)
$ErrorActionPreference = "Stop"
$pasta = $PSScriptRoot
$menu = Join-Path ([Environment]::GetFolderPath('Programs')) 'Medidor UE.lnk'
$area = Join-Path ([Environment]::GetFolderPath('Desktop')) 'Medidor UE.lnk'
$inicio = Join-Path ([Environment]::GetFolderPath('Startup')) 'Medidor UE.lnk'

if ($Remover) {
  Remove-Item $menu, $area, $inicio -ErrorAction SilentlyContinue
  Write-Host "Atalhos removidos."
  return
}

$py = (& py -c "import sys; print(sys.executable)").Trim()
$pyw = Join-Path (Split-Path $py) 'pythonw.exe'
if (-not (Test-Path $pyw)) { throw "Não achei o pythonw.exe em $(Split-Path $py)." }

function Novo-Atalho($caminho, $argumentos) {
  $s = (New-Object -ComObject WScript.Shell).CreateShortcut($caminho)
  $s.TargetPath = $pyw
  $s.Arguments = $argumentos
  $s.WorkingDirectory = $pasta
  $s.Description = 'Medidor UE: uso do Claude Code em Unidades de Esforço'
  $s.Save()
}

Novo-Atalho $menu "`"$pasta\medidor-ue.pyw`""
Novo-Atalho $area "`"$pasta\medidor-ue.pyw`""
Write-Host "Atalho criado no Menu Iniciar e na área de trabalho: Medidor UE"
if ($ComWindows) {
  Novo-Atalho $inicio "`"$pasta\medidor-ue.pyw`" --so-widget"
  Write-Host "O mini widget vai abrir junto com o Windows."
}
