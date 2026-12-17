# Staged separately to preserve the binaries of the transport experiment.
$ErrorActionPreference='Stop'
$root=[IO.Path]::GetFullPath($env:R11_HOME)
$cad=Join-Path $root 'cad-app'
$repo=[IO.Path]::GetFullPath((Join-Path $PSScriptRoot '../..'))
foreach($dir in @('checks','st_builder_backend')){
    [IO.Directory]::CreateDirectory((Join-Path $cad $dir))|Out-Null
}
foreach($dir in @('checks/step','trials','.local','st_builder_backend/node_modules')){
    $path=Join-Path $cad $dir
    $target=Join-Path $root $dir
    if(!(Test-Path -LiteralPath $path)){
        New-Item -ItemType Junction -Path $path -Target $target|Out-Null
    }
    $link=Get-Item -LiteralPath $path
    if($link.LinkType -ne 'Junction' -or [IO.Path]::GetFullPath(@($link.Target)[0]) -ne [IO.Path]::GetFullPath($target)){throw "Unexpected target in $path"}
}
$from=Join-Path $repo 'st_builder_backend'
$backend=Join-Path $cad 'st_builder_backend'
foreach($file in @('package.json','tsconfig.json','tsconfig.build.json','nest-cli.json')){
    Copy-Item -LiteralPath "$from/$file" -Destination "$backend/$file"
}
Get-ChildItem -LiteralPath "$from/src" -File -Recurse |ForEach-Object {
    $dest=Join-Path $backend $_.FullName.Substring($from.Length+1)
    [IO.Directory]::CreateDirectory([IO.Path]::GetDirectoryName($dest))|Out-Null
    Copy-Item -LiteralPath $_.FullName -Destination $dest
}
Push-Location $backend
try {
    node node_modules/@nestjs/cli/bin/nest.js build
    if($LASTEXITCODE){throw 'CAD build failed'}
    node "$PSScriptRoot/check-paths.cjs" "$backend/dist/engineering"
    if($LASTEXITCODE){throw 'Attachment mapping failed'}
} finally {Pop-Location}
