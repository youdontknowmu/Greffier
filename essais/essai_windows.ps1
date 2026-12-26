# Installe Greffier sur un vrai Windows, télécharge la transcription, traite un enregistrement, met à jour et désinstalle.
$ErrorActionPreference = "Stop"
$setup = (Resolve-Path "Greffier-Installation.exe").Path
$prog  = "$env:LOCALAPPDATA\Programs\Greffier"
$data  = "$env:LOCALAPPDATA\Greffier"
$api   = "http://127.0.0.1:8765/api"
$h     = @{ "X-Greffier" = "1" }
$env:GREFFIER_SANS_FENETRE = "1"

function Installe { $p = Start-Process $setup -ArgumentList "/S" -Wait -PassThru; if ($p.ExitCode) { throw "Installation : code $($p.ExitCode)" } }
function Attends($quoi, $secondes, $test) {
  $t = Get-Date
  while (((Get-Date) - $t).TotalSeconds -lt $secondes) { try { if (& $test) { Write-Host "$quoi : $([int]((Get-Date)-$t).TotalSeconds) s"; return } } catch { if ("$_" -like "ECHEC*") { throw } }; Start-Sleep 2 }
  throw "$quoi : trop long"
}
try {
  Installe
  Start-Process "$([Environment]::GetFolderPath('Desktop'))\Greffier.lnk"
  Attends "Démarrage" 120 { Invoke-RestMethod "$api/installation" -TimeoutSec 5 }
  Write-Host "Conseil : $((Invoke-RestMethod "$api/conseil").texte)"

  Invoke-RestMethod "$api/installation/ecoute" -Method Post -Headers $h | Out-Null
  Attends "Téléchargement de la transcription" 900 { $e = Invoke-RestMethod "$api/installation" -TimeoutSec 5; if ($e.ecoute.erreur) { throw "ECHEC $($e.ecoute.erreur)" }; $e.ecoute_prete }

  $son = Get-ChildItem "$data\modeles" -Recurse -Filter fr.wav | Select-Object -First 1
  foreach ($n in 1..3) {
    $r = Invoke-RestMethod "$api/reunions" -Method Post -Headers $h -Form @{ fichier = $son; titre = "Essai $n" }
    Attends "Traitement $n" 300 { $s = Invoke-RestMethod "$api/reunions/$($r.id)/etat" -TimeoutSec 10; if ($s.etat -eq "erreur") { throw "ECHEC $($s.erreur)" }; $s.etat -eq "pret" }
    $m = Invoke-RestMethod "$api/reunions/$($r.id)"
    $texte = ($m.segments | ForEach-Object texte) -join " "
    Write-Host "  $($m.intervenants.Count) voix : $texte"
    if ($texte.Length -lt 20) { throw "Transcription vide" }
  }
  Invoke-WebRequest "$api/reunions/$($r.id)/export.docx" -OutFile essai.docx
  if ((Get-Item essai.docx).Length -lt 5000) { throw "Export Word vide" }

  # Mise à jour par-dessus un Greffier qui tourne : l'installateur doit le fermer lui-même.
  if (-not (Get-Process Greffier -ErrorAction SilentlyContinue)) { throw "Greffier.exe devrait tourner" }
  Installe
  if (Get-Process Greffier -ErrorAction SilentlyContinue) { throw "Greffier tourne encore après la mise à jour" }
  Write-Host "Mise à jour pendant que Greffier tourne : correcte"
  Start-Process "$([Environment]::GetFolderPath('Desktop'))\Greffier.lnk"
  Attends "Redémarrage" 120 { Invoke-RestMethod "$api/installation" -TimeoutSec 5 }
  if ((Invoke-RestMethod "$api/reunions").Count -ne 3) { throw "Des réunions ont disparu" }

  Invoke-RestMethod "$api/adieu" -Method Post -Headers $h | Out-Null
  Attends "Fermeture automatique" 150 { -not (Get-Process Greffier -ErrorAction SilentlyContinue) }
  # Un fichier retenu par un autre programme (antivirus, processus fantôme) ne doit pas bloquer la mise à jour.
  $verrou = [IO.File]::Open("$prog\programme\python\Greffier.exe", "Open", "Read", "None")
  try {
    Installe
    Start-Process "$([Environment]::GetFolderPath('Desktop'))\Greffier.lnk"
    Attends "Démarrage malgré un fichier bloqué" 120 { Invoke-RestMethod "$api/installation" -TimeoutSec 5 }
    Write-Host "  lancé depuis $((Get-Process Greffier).Path)"
  } finally { $verrou.Close() }
  Start-Process "$prog\Desinstaller.exe" -ArgumentList "/S" -Wait
  if (Get-Process Greffier -ErrorAction SilentlyContinue) { throw "Greffier tourne encore après la désinstallation" }
  Attends "Désinstallation" 60 { -not (Test-Path "$prog\programme*") }
  if (-not (Test-Path "$data\donnees\greffier.db")) { throw "Les réunions n'ont pas été conservées" }
  Write-Host "Tout est correct."
} finally {
  if (Test-Path "$data\journal.txt") { Write-Host "----- journal -----"; Get-Content "$data\journal.txt" -Encoding utf8 | Select-Object -Last 60 }
}
