$env:PYTHONPATH = "$PSScriptRoot;$env:PYTHONPATH"
& python -m graphloop.cli @args
exit $LASTEXITCODE