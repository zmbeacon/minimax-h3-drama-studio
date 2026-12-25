# Starts the security-hardened official Google colab-mcp local bridge
$ErrorActionPreference = "Stop"
$env:PYTHONDONTWRITEBYTECODE = "1"
$RepoRoot = Split-Path -Parent $PSScriptRoot
$Script = Join-Path $PSScriptRoot "colab_mcp_bridge.py"
$Nb = "https://colab.research.google.com/notebooks/empty.ipynb"
$CfgPath = Join-Path $RepoRoot "config.json"
if (Test-Path $CfgPath) {
    $cfg = Get-Content $CfgPath -Raw | ConvertFrom-Json
    if ($cfg.colab.preferred_notebook_url -and ($cfg.colab.preferred_notebook_url -notmatch "<YOUR_")) {
        $Nb = $cfg.colab.preferred_notebook_url
    }
}
uvx --from "git+https://github.com/googlecolab/colab-mcp" python $Script --http-port 18765 --notebook-url $Nb --open
